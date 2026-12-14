"""Wallet, card payments and fundraising stalls.

GET  /api/wallet                    -> {userId, balance, txns}
POST /api/wallet/topup              {amount, method?} -> {ok, amount, ref, balance, pending?, checkout?}
GET  /api/payments/<ref>            one of my card payments or top-ups (status after the gateway)
POST /api/payments/payhere/notify   PayHere's server-to-server payment notification (form post)
GET  /api/stalls                    -> open fundraising stalls (admins run them in routes/stalls_admin.py)
POST /api/stalls/<id>/support       {amount} -> the stall (paid from the wallet); refused once it is closed

GET  /api/payments/config           {mode, available}: whether online payments can be used

With PAYMENT_GATEWAY=unavailable (default) online top-ups are refused (503).
With simulated (tests only) a top-up is credited at once. With
payhere the top-up is `pending` and the answer carries `checkout`, the form
the browser posts to PayHere; the wallet is credited when PayHere notifies.
"""
from flask import Blueprint, jsonify, request

from auth import current_user, require_auth, require_role
import finance
import payments
import rider_fee
from common import (
    InsufficientFunds,
    error,
    local_now,
    log_event,
    money,
    notify,
    rs,
    lock_wallet,
    short_ref,
    utcnow,
)
from db import query, query_one, transaction

from .stalls_admin import stall_open
from order_flow import SYSTEM, FlowError, change_status
from serializers import iso
from wallet_views import txn_json, wallet_json

bp = Blueprint("wallet", __name__)

TOPUP_MIN = 100
TOPUP_MAX = 50_000


def stall_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "faculty": row["faculty"],
        "cause": row["cause"],
        "raised": money(row["raised"]),
        "goal": money(row["goal"]),
        **({"endsOn": row["ends_on"].isoformat()} if row.get("ends_on") else {}),
    }


def _amount(body):
    """The request's amount as Decimal; None if missing, not a number, or more than 2 decimal places."""
    return finance.parse_amount(body.get("amount"))


@bp.get("/wallet")
@require_auth
def get_wallet():
    return jsonify(wallet_json(current_user()["id"]))


@bp.post("/wallet/topup")
@require_role("customer")
def top_up():
    body = request.get_json(silent=True) or {}
    amount = _amount(body)
    if amount is None or amount < TOPUP_MIN or amount > TOPUP_MAX:
        return error(400, f"Top-ups must be between {rs(TOPUP_MIN)} and {rs(TOPUP_MAX)}.")
    method = str(body.get("method") or "Demo gateway").strip()[:60] or "Demo gateway"
    user = current_user()
    import security
    blocked = security.consume(
        ("wallet_topup_user", user["id"]),
        message="Too many top-up attempts. Please wait before trying again.",
        actor_id=user["id"], actor_role="customer", target_type="wallet",
    )
    if blocked:
        return blocked
    ref = short_ref("TU")
    with transaction() as tx:
        pay = payments.create(tx, ref=ref, purpose="topup", user_id=user["id"], amount=amount)
        if pay["status"] == "paid":
            balance = _credit_topup(tx, user, pay, method)
        else:
            balance = float(lock_wallet(tx, user["id"])["balance"])
            checkout = payments.checkout(pay, user, items=f"J Eats wallet top-up {ref}", return_path="/customer/wallet")
            log_event(tx, "info", f"Wallet top-up {rs(amount)} for {user['name']} waiting for the card payment ({ref})")
    out = dict(ok=True, amount=money(amount), ref=ref, balance=money(balance))
    if pay["status"] == "pending":
        out.update(pending=True, checkout=checkout)
    return jsonify(out)


def _credit_topup(tx, user: dict, pay: dict, method: str) -> float:
    """Credit the wallet for a paid top-up. Idempotent via journal key topup:<ref> (Campus Shield D-04)."""
    import security_audit

    amount = float(pay["amount"])
    external = method if pay["provider"] == "simulated" else "PayHere"
    # Defense in depth on top of payments.status: the same payment ref can never credit twice.
    try:
        with finance.journal(tx, f"topup:{pay['ref']}", "topup", created_by=user["id"]):
            balance = finance.wallet(tx, user["id"], "credit", amount, label=f"Top-up · {external}", kind="topup",
                                     ref=pay["ref"], external=True, method="card", ledger_type="topup",
                                     party=user["name"])
    except finance.DuplicateJournal:
        # A concurrent or replayed notify already posted this top-up; return the live balance.
        row = tx.query_one("SELECT balance FROM wallets WHERE user_id = %s", (user["id"],))
        return float(row["balance"] if row else 0)
    notify(tx, user_id=user["id"], title="Wallet topped up", body=f"{rs(amount)} added · {pay['ref']}",
           href="/customer/wallet", type="topup")
    log_event(tx, "ok", f"Wallet top-up {rs(amount)} settled for {user['name']} ({pay['ref']})")
    security_audit.record(tx, action="wallet.topup_credited", outcome="success", actor_type="user",
                          actor_id=user["id"], actor_role=user.get("role") or "customer",
                          target_type="payment", target_id=pay["ref"],
                          meta={"amount": money(amount), "provider": pay.get("provider")})
    return balance


@bp.get("/payments/config")
@require_auth
def payments_config():
    """Whether customers can pay online. Holds no secrets."""
    mode = payments.gateway()
    return jsonify(mode=mode, available=mode != "unavailable",
                   message=None if mode != "unavailable" else payments.UNAVAILABLE_MESSAGE)


@bp.get("/payments/<ref>")
@require_auth
def get_payment(ref: str):
    row = query_one("SELECT * FROM payments WHERE ref = %s", (ref,))
    user = current_user()
    if not row or (row["user_id"] != user["id"] and user["role"] != "admin"):
        return error(404, "Payment not found.")
    return jsonify(payments.payment_json(row))


@bp.post("/payments/payhere/notify")
def payhere_notify():
    """PayHere calls this (form-encoded) after every payment attempt. No sign-in: the md5sig is the proof."""
    form = request.form
    if not payments.is_live() or not payments.verify_notify(form):
        return error(400, "Invalid payment notification.")
    status = payments.PAYHERE_STATUS.get(str(form.get("status_code")), "failed")
    with transaction() as tx:
        # Orders first, then the payment: the same order as a cancel, so the two can't deadlock.
        tx.query("SELECT id FROM orders WHERE payment_ref = %s ORDER BY id FOR UPDATE", (form.get("order_id"),))
        pay = tx.query_one("SELECT * FROM payments WHERE ref = %s FOR UPDATE", (form.get("order_id"),))
        if not pay:
            return error(404, "Payment not found.")
        if (form.get("payhere_currency") != pay["currency"]
                or finance.dec(form.get("payhere_amount")) != finance.dec(pay["amount"])):
            log_event(tx, "warn", f"PayHere notification for {pay['ref']} with the wrong amount or currency ignored")
            return error(400, "Amount or currency does not match.")
        if pay["status"] != "pending" or status == "pending":
            return jsonify(ok=True)  # already handled, or nothing new
        user = tx.query_one("SELECT * FROM users WHERE id = %s", (pay["user_id"],))
        tx.execute(
            """UPDATE payments SET status = %s, provider_payment_id = %s, status_message = %s, paid_at = %s
               WHERE id = %s""",
            (status if status != "refunded" else "failed", (form.get("payment_id") or "")[:64] or None,
             (form.get("status_message") or "")[:255] or None, utcnow() if status == "paid" else None, pay["id"]),
        )
        if pay["purpose"] == "topup":
            if status == "paid":
                _credit_topup(tx, user, pay, "PayHere")
            else:
                notify(tx, user_id=user["id"], title="Top-up not completed",
                       body=f"The card payment for {pay['ref']} did not go through. Nothing was charged.",
                       href="/customer/wallet", type="topup_failed")
        else:
            _settle_card_order(tx, pay, user, status == "paid")
    return jsonify(ok=True)


def _settle_card_order(tx, pay: dict, user: dict, paid: bool) -> None:
    from common import notify_vendor

    orders = tx.query("SELECT * FROM orders WHERE payment_ref = %s ORDER BY id FOR UPDATE", (pay["ref"],))
    ids = ", ".join(o["id"] for o in orders)
    for order in orders:
        if order["payment_status"] != "pending":
            continue
        if order["status"] == "cancelled":
            if paid:  # cancelled while the customer was still paying: take the money in and refund it
                finance.order_paid(tx, order, party=user["name"])
                live = finance.refund_order(tx, order)
                tx.execute("UPDATE orders SET payment_status = %s WHERE id = %s",
                           ("refund_pending" if live else "refunded", order["id"]))
            continue
        if paid:
            tx.execute("UPDATE orders SET payment_status = 'paid' WHERE id = %s", (order["id"],))
            finance.order_paid(tx, {**order, "payment_status": "paid"}, party=user["name"])
            notify_vendor(tx, order["vendor_id"], f"New order {order['id']}",
                          f"{user['name']} · paid by card · {order['fulfillment']}", "/cafeteria/orders", type="kitchen_order")
        else:
            try:
                change_status(tx, order, "cancelled", SYSTEM, reason="Card payment did not go through",
                              note="Card payment failed")
            except FlowError:
                pass
    if paid:
        notify(tx, user_id=user["id"], title="Payment received", body=f"{ids} · {rs(pay['amount'])} · card",
               href=f"/customer/track?id={orders[0]['id']}" if orders else "/customer/orders", type="payment_received")
        log_event(tx, "ok", f"Card payment {pay['ref']} {rs(pay['amount'])} received for {ids}")
    else:
        notify(tx, user_id=user["id"], title="Payment not completed",
               body=f"The card payment for {ids} did not go through, so the order was cancelled.",
               href="/customer/orders", type="payment_failed")
        log_event(tx, "warn", f"Card payment {pay['ref']} failed; cancelled {ids}")


@bp.get("/stalls")
def list_stalls():
    today = local_now().date()
    return jsonify([stall_json(r) for r in query("SELECT * FROM stalls ORDER BY name") if stall_open(r, today)])


@bp.post("/stalls/<stall_id>/support")
@require_role("customer")
def support_stall(stall_id: str):
    amount = _amount(request.get_json(silent=True) or {})
    if amount is None or amount < 50:
        return error(400, "Minimum contribution is Rs. 50.")
    if amount > TOPUP_MAX:
        return error(400, f"Contributions can be up to {rs(TOPUP_MAX)}.")
    user = current_user()
    try:
        with transaction() as tx:
            stall = tx.query_one("SELECT * FROM stalls WHERE id = %s FOR UPDATE", (stall_id,))
            if not stall:
                return error(404, "Stall not found.")
            if not stall_open(stall, local_now().date()):
                return error(409, f"{stall['name']} is closed and no longer takes contributions.")
            # Lock the wallet BEFORE reading what it holds for rider fees: an order placed in
            # between waits for this lock, so the hold we read can't go stale (audit, 11 Dec 2026).
            bal = finance.dec(lock_wallet(tx, user["id"])["balance"])
            held = rider_fee.reserved(tx.query_one, user["id"], utcnow())
            if bal - held < amount:
                if held:
                    return error(402, f"{rs(held)} of your wallet is set aside for rider fees on your deliveries. "
                                      "Top up or wait until those orders are done.")
                raise InsufficientFunds()
            link = dict(user_id=user["id"], stall_id=stall["id"], method="wallet")
            finance.wallet(tx, user["id"], "debit", amount, label=f"Stall support · {stall['name']}", kind="donation",
                           ref=stall["id"], **link)
            finance.move(tx, "stall", stall["id"], "credit", amount, kind="donation", ledger_type="donation",
                         party=user["name"], ref=stall["id"].upper(), label=f"Support from {user['name']}", **link)
            log_event(tx, "ok", f"{user['name']} supported {stall['name']} with {rs(amount)}")
            row = tx.query_one("SELECT * FROM stalls WHERE id = %s", (stall_id,))
    except InsufficientFunds:
        return error(402, "Wallet balance is too low. Top up first.")
    return jsonify(stall_json(row))
