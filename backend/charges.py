"""Rider cancellation compensation and outstanding rider charges (owner's decisions, 13 Dec 2026).

The wallet is optional. Nothing here ever takes money from a wallet on its own, and no wallet goes
below zero (common.wallet_txn refuses before writing anything).

Rider progress when an order is cancelled (rider_stage):
    none        no rider yet, or the job is back on the board
    assigned    offered to one rider (automatic dispatch) who hasn't accepted yet
    accepted    the rider accepted; live tracking doesn't show them moving yet
    to_pickup   travelling to the cafeteria (live tracking shows distance covered)
    at_pickup   at the cafeteria counter
    picked      food collected, travelling to the customer
    at_dropoff  at the drop-off point
The rider is owed a share of the order's own delivery fee by stage (config.RIDER_CANCEL_COMPENSATION_PCT).

Who pays (decided by the cancel's fault, settlement.py):
    cafeteria   from the cafeteria's J Eats balance, at once (the rider is credited in the same journal)
    customer    a cancellation charge: an outstanding charge on the customer (rider_fee_claims, origin
                cancellation). The rider's compensation is pending until it is collected.
    system      nobody (system cancels happen before any rider has the job)
Since 13 Dec 2026 a customer can cancel only before preparation, and riders get the job only once
preparation starts, so a customer's own cancel never owes a rider anything. A customer-fault charge
comes from an admin cancel (e.g. the customer refused the food or couldn't be reached).

The same outstanding record carries a rider's unpaid cash fee at the door (origin unpaid_cash).

An admin reviews each charge (routes/admin_ops.py):
    confirm     the amount is owed. From then until it is settled, the customer can't order (ordering_block).
    collect     via cash (paid to J Eats, with a reference), wallet (only money already in the wallet,
                when the customer agrees) or cafeteria (charged to the cafeteria's J Eats balance
                instead). The rider is credited in one balanced journal rider-fee-claim:<order>, so it
                can happen once only.
    reject      nothing is owed; the rider isn't paid from this charge.
Every step writes rider_fee_claim_actions: who, what, how much, why, and the status before and after.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import finance
from common import has_column, new_id, notify, notify_vendor, rs, utcnow
from config import RIDER_CANCEL_COMPENSATION_PCT

ZERO = Decimal("0.00")
VIA = ("cash", "wallet", "cafeteria")
STAGE_LABELS = {
    "none": "no rider yet", "assigned": "offered to a rider", "accepted": "rider accepted",
    "to_pickup": "rider on the way to the cafeteria", "at_pickup": "rider at the cafeteria",
    "picked": "food collected", "at_dropoff": "rider at the drop-off",
}


def ready() -> bool:
    """True once migration 031 has run."""
    return has_column("rider_fee_claims", "rider_stage")


def rider_stage(query_one, job: dict | None) -> str:
    """How far the rider had got on this job (see the module docstring)."""
    if not job or job.get("status") in ("cancelled", "delivered"):
        return "none"
    if job["status"] == "open":
        return "assigned" if job.get("offered_to") else "none"
    session = None
    try:
        session = query_one("""SELECT stage, travelled_m, arrived_pickup_at, arrived_dropoff_at FROM tracking_sessions
                               WHERE job_id = %s ORDER BY started_at DESC LIMIT 1""", (job["id"],))
    except Exception:  # noqa: BLE001 - no tracking table yet: judge by the job alone
        session = None
    if job["status"] == "picked":
        return "at_dropoff" if session and (session["stage"] == "at_dropoff" or session.get("arrived_dropoff_at")) \
            else "picked"
    if session and (session["stage"] == "at_pickup" or session.get("arrived_pickup_at")):
        return "at_pickup"
    if session and (session.get("travelled_m") or 0) > 0:
        return "to_pickup"
    return "accepted"


def compensation(fee, stage: str) -> Decimal:
    pct = Decimal(RIDER_CANCEL_COMPENSATION_PCT.get(stage, 0))
    return (finance.dec(fee) * pct / Decimal(100)).quantize(finance.CENT, rounding=ROUND_HALF_UP)


def log_action(tx, claim: dict, action: str, actor_id: str | None, *, from_status: str | None, to_status: str,
               via: str | None = None, reason: str | None = None) -> None:
    if not ready():
        return
    tx.execute("""INSERT INTO rider_fee_claim_actions (claim_id, order_id, actor_id, action, amount, via, reason,
                                                     from_status, to_status, created_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
               (claim["id"], claim["order_id"], actor_id, action, claim["amount"], via, (reason or None) and reason[:300],
                from_status, to_status, utcnow()))


def open_charge(tx, order: dict, rider_id: str, amount: Decimal, *, origin: str, stage: str | None = None,
                note: str) -> str | None:
    """Record what the customer owes the rider. One per order (unique key); returns its id, or None
    when one already exists. Moves no money."""
    if amount <= 0 or tx.query_one("SELECT 1 FROM rider_fee_claims WHERE order_id = %s", (order["id"],)):
        return None
    cid = new_id("rfc")
    now = utcnow()
    tx.execute(
        """INSERT INTO rider_fee_claims (id, order_id, courier_id, customer_id, amount, note, status, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, 'open', %s)""",
        (cid, order["id"], rider_id, order["customer_id"], amount, note[:300], now),
    )
    if has_column("rider_fee_claims", "origin"):
        tx.execute("UPDATE rider_fee_claims SET origin = %s WHERE id = %s", (origin, cid))
    if ready():
        tx.execute("UPDATE rider_fee_claims SET rider_stage = %s, fee_basis = %s WHERE id = %s",
                   (stage, finance.dec(order["delivery_fee"]), cid))
    claim = tx.query_one("SELECT * FROM rider_fee_claims WHERE id = %s", (cid,))
    log_action(tx, claim, "opened", None, from_status=None, to_status="open", reason=note)
    return cid


def outstanding(query_one, customer_id: str) -> dict | None:
    """The customer's oldest confirmed, unsettled charge, or None."""
    if not ready():
        return None
    return query_one("""SELECT * FROM rider_fee_claims WHERE customer_id = %s AND status = 'open'
                        AND confirmed_at IS NOT NULL AND payer_type = 'customer'
                        ORDER BY confirmed_at LIMIT 1""", (customer_id,))


def ordering_block(query_one, customer_id: str) -> str | None:
    """Why this customer can't place an order now, or None. Only a charge an admin confirmed blocks."""
    c = outstanding(query_one, customer_id)
    if not c:
        return None
    return (f"You have an unpaid charge of {rs(c['amount'])} for {c['order_id']} (the rider's compensation). "
            "Pay it at the J Eats help desk, then you can order again.")


def confirm(tx, claim: dict, admin: dict, note: str | None) -> None:
    tx.execute("UPDATE rider_fee_claims SET confirmed_at = %s, confirmed_by = %s WHERE id = %s",
               (utcnow(), admin["id"], claim["id"]))
    log_action(tx, claim, "confirmed", admin["id"], from_status="open", to_status="confirmed", reason=note)
    notify(tx, user_id=claim["customer_id"], title=f"Unpaid charge · {claim['order_id']}",
           body=f"J Eats confirmed you owe {rs(claim['amount'])} for {claim['order_id']} (the rider's compensation). "
                "Pay it at the J Eats help desk. New orders are paused until it is paid.",
           href="/customer/orders", type="rider_fee_claim")


def collect(tx, claim: dict, admin: dict, via: str, reference: str | None, note: str | None) -> None:
    """Pay the rider and close the charge, in one journal. Raises common.InsufficientFunds (nothing
    written) when `via` is wallet and the customer's wallet doesn't hold the amount."""
    amount, oid = finance.dec(claim["amount"]), claim["order_id"]
    order = tx.query_one("SELECT vendor_id, customer_id FROM orders WHERE id = %s", (oid,)) or {}
    names = finance._names(tx, claim["customer_id"], claim["courier_id"])
    cust, rider = names.get(claim["customer_id"], "Customer"), names.get(claim["courier_id"], "Rider")
    link = dict(vendor_id=order.get("vendor_id"), order_id=oid, ref=oid)
    cancellation = (claim.get("origin") or "unpaid_cash") == "cancellation"
    kind = "rider_compensation" if cancellation else "rider_earning"
    wallet_kind = "compensation" if cancellation else "earning"
    what = "Cancellation compensation" if cancellation else "Unpaid cash fee recovered"
    with finance.journal(tx, f"rider-fee-claim:{oid}", "rider_fee_claim", order_id=oid, created_by=admin["id"]):
        # Lock order: wallets (customer, then rider) -> platform -> cafeteria, as in finance.py.
        if via == "wallet":
            finance.wallet(tx, claim["customer_id"], "debit", amount, label=f"{what} for your rider · {oid}",
                           kind="payment", user_id=claim["customer_id"], method="internal", party=rider, **link)
        finance.wallet(tx, claim["courier_id"], "credit", amount, label=f"{what} · {oid}", kind=kind,
                       wallet_kind=wallet_kind, ledger_type="payout", user_id=claim["courier_id"], method="internal",
                       party=cust if via != "cafeteria" else "Cafeteria", **link)
        if via == "cash":
            # Paid to J Eats in cash: J Eats now owes it to the rider (it sits in the rider's earnings).
            finance.move(tx, "platform", finance.PLATFORM, "debit", amount, kind="payment", method="cash",
                         user_id=claim["customer_id"], party=cust,
                         label=f"{what} paid in cash · {oid}{f' · {reference}' if reference else ''}", **link)
        elif via == "cafeteria":
            finance.move(tx, "vendor", finance.vendor_account(order["vendor_id"]), "debit", amount,
                         kind="rider_compensation", method="internal", label=f"Rider compensation · {oid}", **link)
    extra = ""
    params = [utcnow(), admin["id"], note]
    if ready():
        extra = ", settled_via = %s, settle_reference = %s"
        params += [via, (reference or None) and reference[:80]]
    if via == "cafeteria" and has_column("rider_fee_claims", "payer_vendor_id"):
        extra += ", payer_type = 'cafeteria', payer_vendor_id = %s"
        params.append(order["vendor_id"])
    tx.execute(f"""UPDATE rider_fee_claims SET status = 'approved', resolved_at = %s, resolved_by = %s,
                   resolve_note = %s{extra} WHERE id = %s""", (*params, claim["id"]))
    if has_column("cancellation_settlements", "rider_status"):
        tx.execute("""UPDATE cancellation_settlements SET rider_paid = %s, rider_status = 'paid'
                      WHERE order_id = %s""", (amount, oid))
    before = "confirmed" if claim.get("confirmed_at") else "open"
    log_action(tx, claim, "collected", admin["id"], from_status=before, to_status="approved", via=via,
               reason=" · ".join(x for x in (reference, note) if x) or None)
    notify(tx, user_id=claim["courier_id"], title=f"{what} paid · {oid}",
           body=f"{rs(amount)} for {oid} is now in your earnings.", href="/courier/earnings", type="rider_fee_claim")
    how = {"wallet": "from your wallet", "cash": "in cash", "cafeteria": "by the cafeteria"}[via]
    notify(tx, user_id=claim["customer_id"], title=f"Charge settled · {oid}",
           body=f"The {rs(amount)} charge for {oid} was settled {how}. Thank you.", href="/customer/orders",
           type="rider_fee_claim")
    if via == "cafeteria":
        notify_vendor(tx, order["vendor_id"], f"Rider compensation charged · {oid}",
                      f"J Eats charged {rs(amount)} for the rider of {oid} to your J Eats balance.",
                      "/cafeteria/earnings", type="kitchen_order_cancelled")


def reject(tx, claim: dict, admin: dict, note: str) -> None:
    tx.execute("""UPDATE rider_fee_claims SET status = 'rejected', resolved_at = %s, resolved_by = %s,
                  resolve_note = %s WHERE id = %s""", (utcnow(), admin["id"], note, claim["id"]))
    if has_column("cancellation_settlements", "rider_status"):
        tx.execute("UPDATE cancellation_settlements SET rider_status = 'none' WHERE order_id = %s AND rider_paid = 0",
                   (claim["order_id"],))
    before = "confirmed" if claim.get("confirmed_at") else "open"
    log_action(tx, claim, "rejected", admin["id"], from_status=before, to_status="rejected", reason=note)


def actions_json(rows: list[dict]) -> list[dict]:
    from common import money
    from serializers import iso

    return [{k: v for k, v in {"action": r["action"], "by": r["actor_id"], "amount": money(r["amount"]), "via": r["via"],
                               "reason": r["reason"], "from": r["from_status"], "to": r["to_status"],
                               "at": iso(r["created_at"])}.items() if v is not None} for r in rows]
