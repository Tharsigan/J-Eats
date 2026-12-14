"""Money for admins and cafeterias: summary, reconciliation, payouts, settlements, promo codes.

GET   /api/admin/finance/summary?range=today|week|month|all
GET   /api/admin/finance/reconcile                   every balance checked against the ledger
GET   /api/admin/finance/transactions?accountType=&accountId=&kind=&orderId=&before=&limit=&from=&to=&format=csv
GET   /api/admin/payouts?status=pending|approved|rejected   (+ date filters, ?limit=&offset=, ?format=csv)
POST  /api/admin/payouts/<id>/approve                {reference?}  money leaves the rider's wallet
POST  /api/admin/payouts/<id>/reject                 {reason}
GET   /api/admin/vendors/finance                     each cafeteria's balance, earnings, commission
PATCH /api/admin/vendors/<id>/commission             {rate}  percent, for orders placed from now on
POST  /api/admin/vendors/<id>/settlements            {amount?, reference?, method?, note?}  pay a cafeteria
GET   /api/admin/settlements?vendorId=           (+ date filters, ?limit=&offset=, ?format=csv)
GET   /api/admin/promos
POST  /api/admin/promos                              refused (409): J Eats offers no promo codes
PATCH /api/admin/promos/<code>                       {active?, description?, value?, ...}
GET   /api/promos                                    public: cafeterias' codes customers can use right now
GET   /api/cafeteria/promos                          my cafeteria's codes (it pays for their discounts)
POST  /api/cafeteria/promos                          {code, description, kind: percent|fixed, value, ...}
PATCH /api/cafeteria/promos/<code>                   {active?, description?, value?, ...}
GET   /api/cafeteria/finance                         my cafeteria's balance, earnings and settlements

The ledger itself is written by finance.py; see the top of that file for how
an order's money moves.
"""
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

import finance
import notifier
from auth import current_user, require_role
from sessions import require_recent_auth
from common import error, log_event, money, new_id, notify, notify_vendor, rs, settings, utcnow
from db import query, query_one, transaction
from listing import CSV_MAX, csv_response, limit_sql, list_response, local_text, paging, period, wants_csv
from serializers import iso

from courier_views import payout_json

from .orders import range_start_utc

bp = Blueprint("finance", __name__)

ACCOUNT_TYPES = ("wallet", "vendor", "platform", "stall", "legacy")
KINDS = ("opening", "sale", "cash_sale", "payment", "refund", "topup", "rider_earning", "withdrawal", "donation",
         "vendor_earning", "platform_fee", "settlement", "legacy", "cancel_retention",
         "rider_compensation")
PROMO_KINDS = ("percent", "fixed", "free_delivery")


def _range():
    rng = request.args.get("range", "month")
    rng = rng if rng in ("today", "week", "month", "all") else "month"
    return rng, (None if rng == "all" else range_start_utc(rng))


def txn_json(r: dict) -> dict:
    out = {
        "id": r["id"],
        "accountType": r["account_type"],
        "accountId": r["account_id"],
        "kind": r["kind"],
        "direction": r["direction"],
        "amount": money(r["amount"]),
        "balanceAfter": money(r["balance_after"]) if r["balance_after"] is not None else None,
        "external": bool(r["external"]),
        "method": r["method"],
        "userId": r["user_id"],
        "vendorId": r["vendor_id"],
        "orderId": r["order_id"],
        "stallId": r["stall_id"],
        "ledgerType": r["ledger_type"],
        "party": r["party"],
        "ref": r["ref"],
        "label": r["label"],
        "createdAt": iso(r["created_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


def _sum(sql: str, params=()) -> float:
    row = query_one(sql, params)
    return money(row["n"] if row and row["n"] is not None else 0)


# ------------------------------------------------------------ summary
@bp.get("/admin/finance/summary")
@require_role("admin")
def summary():
    rng, start = _range()
    since = "AND created_at >= %s" if start else ""
    p = (start,) if start else ()

    def kind_sum(account_type: str, kind: str, direction: str) -> float:
        return _sum(
            f"""SELECT SUM(amount) AS n FROM financial_transactions
                WHERE account_type = %s AND kind = %s AND direction = %s {since}""",
            (account_type, kind, direction, *p),
        )

    # Simulated (test) card payments and top-ups are not real money: report them apart.
    test_card_sales = _sum(
        f"""SELECT SUM(t.amount) AS n FROM financial_transactions t
            JOIN orders o ON o.id = t.order_id
            JOIN payments p ON p.ref = o.payment_ref AND p.provider = 'simulated'
            WHERE t.account_type = 'platform' AND t.kind = 'sale' AND t.direction = 'credit'
              {since.replace('created_at', 't.created_at')}""", p)
    test_topups = _sum(
        f"""SELECT SUM(t.amount) AS n FROM financial_transactions t
            JOIN payments p ON p.ref = t.ref AND p.provider = 'simulated' AND p.purpose = 'topup'
            WHERE t.account_type = 'wallet' AND t.kind = 'topup' AND t.direction = 'credit'
              {since.replace('created_at', 't.created_at')}""", p)
    online = money(kind_sum("platform", "sale", "credit") - test_card_sales)
    cash = kind_sum("platform", "cash_sale", "credit")
    commission = kind_sum("platform", "platform_fee", "credit")
    rider = kind_sum("platform", "rider_earning", "debit")
    settled_since = "AND settled_at >= %s" if start else ""
    # v1 (older orders): J Eats collected the delivery fee and funded discounts.
    # v2 (from 11 Dec 2026): the fee is the rider's cash and discounts are the cafeteria's own.
    delivered = query_one(
        f"""SELECT COUNT(*) AS n,
                   COALESCE(SUM(CASE WHEN money_model = 'v2' THEN 0 ELSE delivery_fee END), 0) AS fees,
                   COALESCE(SUM(CASE WHEN money_model = 'v2' THEN 0 ELSE discount END), 0) AS discounts,
                   COALESCE(SUM(CASE WHEN money_model = 'v2' AND fulfillment = 'delivery' THEN delivery_fee ELSE 0 END), 0) AS cash_fees,
                   COALESCE(SUM(CASE WHEN money_model = 'v2' THEN discount ELSE 0 END), 0) AS vendor_discounts
            FROM orders WHERE settled_at IS NOT NULL {settled_since}""",
        p,
    )
    fees, discounts = money(delivered["fees"]), money(delivered["discounts"])
    pending = query_one("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM payout_requests WHERE status = 'pending'")
    cards = query_one("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM payments WHERE status = 'pending'")
    with transaction() as tx:
        check = finance.reconcile(tx)
    return jsonify(
        range=rng,
        since=iso(start),
        sales={"online": online, "cash": cash, "total": money(online + cash), "deliveredOrders": int(delivered["n"])},
        refunds=kind_sum("platform", "refund", "debit"),
        topups=money(kind_sum("wallet", "topup", "credit") - test_topups),
        testMoney={"cardSales": test_card_sales, "topups": test_topups},
        donations=kind_sum("stall", "donation", "credit"),
        riderEarnings=rider,
        withdrawals=kind_sum("wallet", "withdrawal", "debit"),
        vendorEarnings=kind_sum("vendor", "vendor_earning", "credit"),
        commission=commission,
        deliveryFees=fees,
        discounts=discounts,
        # Not J Eats money, shown for reference: rider fees customers paid riders in cash,
        # and discounts cafeterias gave on their own promo codes.
        riderFeesCash=money(delivered["cash_fees"]),
        cafeteriaDiscounts=money(delivered["vendor_discounts"]),
        settlements=kind_sum("vendor", "settlement", "debit"),
        # J Eats' own income: commission only (0 while commission is off). Delivery fees
        # are collected for riders, so they are not J Eats revenue.
        platformRevenue=commission,
        commissionEnabled=finance.commission_enabled(settings()),
        # What J Eats is left with on the orders delivered in this range, after paying
        # riders and funding discounts. Below 0 means J Eats paid more than it collected.
        platformNet=money(commission + fees - discounts - rider),
        balances={
            "customerWallets": _sum("SELECT SUM(w.balance) AS n FROM wallets w JOIN users u ON u.id = w.user_id WHERE u.role = 'customer'"),
            "riderWallets": _sum("SELECT SUM(w.balance) AS n FROM wallets w JOIN users u ON u.id = w.user_id WHERE u.role = 'courier'"),
            "owedToCafeterias": _sum("SELECT SUM(balance) AS n FROM finance_accounts WHERE kind = 'vendor' AND balance > 0"),
            "owedByCafeterias": money(-_sum("SELECT SUM(balance) AS n FROM finance_accounts WHERE kind = 'vendor' AND balance < 0")),
            "platform": _sum("SELECT balance AS n FROM finance_accounts WHERE id = 'platform'"),
            "stalls": _sum("SELECT SUM(raised) AS n FROM stalls"),
        },
        pending={
            "payoutRequests": int(pending["n"]), "payoutAmount": money(pending["total"]),
            "cardPayments": int(cards["n"]), "cardAmount": money(cards["total"]),
        },
        reconciliation={"ok": check["ok"], "checked": check["checked"], "problems": len(check["problems"])},
    )


@bp.get("/admin/finance/reconcile")
@require_role("admin")
def reconcile():
    with transaction() as tx:
        out = finance.reconcile(tx)
    return jsonify(checkedAt=iso(utcnow()), **out)


@bp.get("/admin/finance/transactions")
@require_role("admin")
def transactions():
    args = request.args
    where, params = [], []
    if args.get("accountType") in ACCOUNT_TYPES:
        where.append("account_type = %s")
        params.append(args["accountType"])
    if args.get("accountId"):
        where.append("account_id = %s")
        params.append(args["accountId"][:48])
    if args.get("kind") in KINDS:
        where.append("kind = %s")
        params.append(args["kind"])
    if args.get("orderId"):
        where.append("order_id = %s")
        params.append(args["orderId"][:12])
    if args.get("before", "").isdigit():
        where.append("id < %s")
        params.append(int(args["before"]))
    when, when_params = period("all").where("created_at")
    where.append(when)
    params.extend(when_params)
    if wants_csv():
        rows = query(f"SELECT * FROM financial_transactions WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %s",
                     (*params, CSV_MAX))
        return csv_response([{**txn_json(r), "time": local_text(r["created_at"])} for r in rows], TXN_CSV, "transactions")
    try:
        limit = max(1, min(int(args.get("limit", 100)), 500))
    except ValueError:
        limit = 100
    rows = query(
        f"SELECT * FROM financial_transactions {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY id DESC LIMIT %s",
        (*params, limit),
    )
    return jsonify(transactions=[txn_json(r) for r in rows],
                   nextBefore=rows[-1]["id"] if len(rows) == limit else None)


TXN_CSV = [("id", "Id"), ("time", "Time (campus)"), ("accountType", "Account type"), ("accountId", "Account"),
           ("kind", "Kind"), ("direction", "Direction"), ("amount", "Amount (Rs)"), ("balanceAfter", "Balance after (Rs)"),
           ("method", "Method"), ("external", "External"), ("orderId", "Order"), ("userId", "User"), ("vendorId", "Cafeteria"),
           ("party", "Party"), ("label", "Label")]


# ------------------------------------------------------------ payouts
@bp.get("/admin/payouts")
@require_role("admin")
def list_payouts():
    status = request.args.get("status")
    sql = """SELECT p.*, u.name AS courier_name, COALESCE(w.balance, 0) AS balance FROM payout_requests p
             JOIN users u ON u.id = p.courier_id LEFT JOIN wallets w ON w.user_id = p.courier_id"""
    cond, params = period("all").where("p.requested_at")
    if status in ("pending", "approved", "rejected"):
        cond += " AND p.status = %s"
        params += (status,)
    # One status: oldest first, all of them (as before Phase 6). Every status: newest first, 500 by default.
    limit, offset = paging(None if status in ("pending", "approved", "rejected") else 500)
    total = query_one(f"SELECT COUNT(*) AS n FROM payout_requests p WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    order = "p.seq" if status in ("pending", "approved", "rejected") else "p.seq DESC"
    rows = query(f"{sql} WHERE {cond} ORDER BY {order}{page}", (*params, *page_params))
    items = [{**payout_json(r), "walletBalance": money(r["balance"])} for r in rows]
    return list_response(items, total, limit, offset, filename="payouts", columns=PAYOUT_CSV,
                         csv_rows=[{**i, "requested": local_text(r["requested_at"]), "decided": local_text(r["decided_at"])}
                                   for i, r in zip(items, rows)])


PAYOUT_CSV = [("id", "Request"), ("requested", "Requested (campus time)"), ("courierName", "Rider"), ("amount", "Amount (Rs)"),
              ("status", "Status"), ("decided", "Decided (campus time)"), ("bankReference", "Bank reference"),
              ("rejectReason", "Reason not approved")]


def _locked_request(tx, payout_id: str):
    row = tx.query_one("SELECT * FROM payout_requests WHERE id = %s FOR UPDATE", (payout_id,))
    if not row:
        return None, error(404, "Payout request not found.")
    if row["status"] != "pending":
        return None, error(409, f"This payout request was already {row['status']}.")
    return row, None


@bp.post("/admin/payouts/<payout_id>/approve")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def approve_payout(payout_id: str):
    reference = str((request.get_json(silent=True) or {}).get("reference") or "").strip()[:80] or None
    admin = current_user()
    with transaction() as tx:
        row, refusal = _locked_request(tx, payout_id)
        if refusal:
            return refusal
        rider = tx.query_one("SELECT id, name FROM users WHERE id = %s", (row["courier_id"],))
        wallet = tx.query_one("SELECT balance FROM wallets WHERE user_id = %s FOR UPDATE", (rider["id"],))
        if not wallet or finance.dec(wallet["balance"]) < finance.dec(row["amount"]):
            return error(409, f"{rider['name']}'s wallet holds {rs(wallet['balance'] if wallet else 0)}, less than "
                              f"the {rs(row['amount'])} requested. Reject the request instead.")
        finance.wallet(tx, rider["id"], "debit", row["amount"], label="Withdrawal · bank transfer", kind="withdrawal",
                       ref=payout_id[:40], external=True, method="bank", ledger_type="payout", party=rider["name"],
                       created_by=admin["id"])
        tx.execute(
            """UPDATE payout_requests SET status = 'approved', bank_reference = %s, decided_at = %s, decided_by = %s
               WHERE id = %s""",
            (reference, utcnow(), admin["id"], payout_id),
        )
        notify(tx, user_id=rider["id"], title="Payout approved",
               body=f"{rs(row['amount'])} is on its way to your bank account.", href="/courier/earnings", type="payout_approved")
        notifier.email_payout(tx, rider["id"], row["amount"], approved=True, reference=reference)
        log_event(tx, "ok", f"Admin {admin['name']} approved {rs(row['amount'])} payout for {rider['name']}"
                            f"{' · ' + reference if reference else ''}")
        import security_audit
        security_audit.record(tx, action="payout.approved", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="payout", target_id=payout_id,
                              meta={"amount": money(row["amount"]), "courierId": rider["id"]})
        out = tx.query_one("SELECT * FROM payout_requests WHERE id = %s", (payout_id,))
    return jsonify(payout_json(out))


@bp.post("/admin/payouts/<payout_id>/reject")
@require_role("admin")
@require_recent_auth  # Campus Shield D-03: decides a withdrawal request (money stays, but liability changes)
def reject_payout(payout_id: str):
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:255]
    if not reason:
        return error(400, "Give a reason for rejecting the payout.")
    admin = current_user()
    with transaction() as tx:
        row, refusal = _locked_request(tx, payout_id)
        if refusal:
            return refusal
        tx.execute(
            """UPDATE payout_requests SET status = 'rejected', reject_reason = %s, decided_at = %s, decided_by = %s
               WHERE id = %s""",
            (reason, utcnow(), admin["id"], payout_id),
        )
        notify(tx, user_id=row["courier_id"], title="Payout not approved",
               body=f"{rs(row['amount'])}: {reason}. The money is still in your wallet.", href="/courier/earnings", type="payout_rejected")
        notifier.email_payout(tx, row["courier_id"], row["amount"], approved=False, reason=reason)
        log_event(tx, "warn", f"Admin {admin['name']} rejected payout {payout_id}: {reason}")
        import security_audit
        security_audit.record(tx, action="payout.rejected", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="payout", target_id=payout_id,
                              meta={"courierId": row["courier_id"]})
        out = tx.query_one("SELECT * FROM payout_requests WHERE id = %s", (payout_id,))
    return jsonify(payout_json(out))


# ------------------------------------------------------------ refunds
def refund_json(r: dict) -> dict:
    out = {"id": r["id"], "orderId": r["order_id"], "customerId": r["customer_id"], "customerName": r.get("customer_name"),
           "source": r["source"], "destination": r["destination"], "amount": money(r["amount"]), "status": r["status"],
           "paymentRef": r["payment_ref"], "reference": r["reference"], "failureReason": r["failure_reason"],
           "createdAt": iso(r["created_at"]), "resolvedAt": iso(r["resolved_at"]),
           # cancellation (settlement.py) or complaint (complaints.py, migration 028)
           "kind": r.get("kind"), "complaintId": r.get("complaint_id")}
    return {k: v for k, v in out.items() if v is not None}


_REFUND_SQL = "SELECT r.*, u.name AS customer_name FROM refunds r JOIN users u ON u.id = r.customer_id"


@bp.get("/admin/refunds")
@require_role("admin")
def list_refunds():
    status = request.args.get("status")
    if status in ("pending", "completed", "failed"):
        rows = query(_REFUND_SQL + " WHERE r.status = %s ORDER BY r.seq DESC LIMIT 500", (status,))
    else:
        rows = query(_REFUND_SQL + " ORDER BY r.status = 'completed', r.seq DESC LIMIT 500")
    return jsonify([refund_json(r) for r in rows])


def _open_refund(tx, refund_id: str):
    row = tx.query_one("SELECT * FROM refunds WHERE id = %s FOR UPDATE", (refund_id,))
    if not row:
        return None, error(404, "Refund not found.")
    if row["status"] == "completed":
        return None, error(409, "This refund is already completed.")
    if row["source"] != "online":
        # Wallet refunds complete at once; a counter-paid refund is the cafeteria's to hand back in cash.
        return None, error(409, "Only card refunds are sent from here. The cafeteria records cash refunds it hands back.")
    return row, None


@bp.post("/admin/refunds/<refund_id>/sent")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def refund_sent(refund_id: str):
    """Staff sent a card refund from the gateway's merchant portal: record its reference."""
    import payments

    reference = str((request.get_json(silent=True) or {}).get("reference") or "").strip()[:80]
    if len(reference) < 3:
        return error(400, "Enter the gateway's refund reference.")
    admin = current_user()
    with transaction() as tx:
        row, refusal = _open_refund(tx, refund_id)
        if refusal:
            return refusal
        payments.refund_sent(tx, row["payment_ref"], row["amount"])
        tx.execute("""UPDATE refunds SET status = 'completed', reference = %s, failure_reason = NULL, resolved_at = %s,
                      resolved_by = %s WHERE id = %s""", (reference, utcnow(), admin["id"], refund_id))
        order = tx.query_one("SELECT payment_status FROM orders WHERE id = %s FOR UPDATE", (row["order_id"],))
        if order and order["payment_status"] == "refund_pending":
            kept = tx.query_one("SELECT cafeteria_kept FROM cancellation_settlements WHERE order_id = %s", (row["order_id"],))
            part = kept and finance.dec(kept["cafeteria_kept"]) > 0
            tx.execute("UPDATE orders SET payment_status = %s WHERE id = %s",
                       ("part_refunded" if part else "refunded", row["order_id"]))
        notify(tx, user_id=row["customer_id"], title=f"Card refund sent · {row['order_id']}",
               body=f"{rs(row['amount'])} was refunded to your card (ref {reference}). Banks can take a few days to show it.",
               href="/customer/orders", type="refund")
        log_event(tx, "ok", f"Admin {admin['name']} sent the {rs(row['amount'])} card refund for {row['order_id']} ({reference})")
        import security_audit
        security_audit.record(tx, action="refund.sent", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="refund", target_id=refund_id,
                              meta={"orderId": row["order_id"], "amount": money(row["amount"])})
        out = tx.query_one(_REFUND_SQL + " WHERE r.id = %s", (refund_id,))
    return jsonify(refund_json(out))


@bp.post("/admin/refunds/<refund_id>/failed")
@require_role("admin")
@require_recent_auth  # Campus Shield D-03: marks a card refund failed (ops follow-up)
def refund_failed(refund_id: str):
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:255]
    if not reason:
        return error(400, "Say why the refund failed.")
    admin = current_user()
    with transaction() as tx:
        row, refusal = _open_refund(tx, refund_id)
        if refusal:
            return refusal
        tx.execute("""UPDATE refunds SET status = 'failed', failure_reason = %s, resolved_at = %s, resolved_by = %s
                      WHERE id = %s""", (reason, utcnow(), admin["id"], refund_id))
        notify(tx, role="admin", title=f"Card refund failed · {row['order_id']}", body=f"{rs(row['amount'])}: {reason}. "
               "Retry it in the merchant portal and mark it sent.", href="/admin/refunds", type="refund_to_send")
        log_event(tx, "warn", f"Admin {admin['name']} marked the card refund for {row['order_id']} failed: {reason}")
        import security_audit
        security_audit.record(tx, action="refund.failed", outcome="failure", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="refund", target_id=refund_id,
                              reason_code="refund_marked_failed", meta={"orderId": row["order_id"]})
        out = tx.query_one(_REFUND_SQL + " WHERE r.id = %s", (refund_id,))
    return jsonify(refund_json(out))


# -------------------------------------------------------- cafeterias
def _vendor_finance(vendor_id: str | None = None) -> list[dict]:
    rows = query(
        f"""SELECT v.id, v.name, v.commission_rate, COALESCE(a.balance, 0) AS balance,
                   COALESCE(SUM(IF(f.kind = 'vendor_earning', f.amount, 0)), 0) AS earned,
                   COALESCE(SUM(IF(f.kind = 'platform_fee', f.amount, 0)), 0) AS commission,
                   COALESCE(SUM(IF(f.kind = 'cash_sale', f.amount, 0)), 0) AS cash,
                   COALESCE(SUM(IF(f.kind = 'settlement', f.amount, 0)), 0) AS settled,
                   COUNT(DISTINCT IF(f.kind = 'vendor_earning', f.order_id, NULL)) AS orders
            FROM vendors v
            LEFT JOIN finance_accounts a ON a.vendor_id = v.id
            LEFT JOIN financial_transactions f ON f.account_type = 'vendor' AND f.account_id = CONCAT('vendor:', v.id)
            {'WHERE v.id = %s' if vendor_id else ''}
            GROUP BY v.id, v.name, v.commission_rate, a.balance ORDER BY v.name""",
        (vendor_id,) if vendor_id else None,
    )
    enabled = finance.commission_enabled(settings())
    return [
        # commissionRate is what new orders are charged (0 while commission is off);
        # configuredRate is the rate kept on file for if commission is ever turned on.
        {"vendorId": r["id"], "vendorName": r["name"],
         "commissionRate": money(r["commission_rate"]) if enabled else 0.0,
         "configuredRate": money(r["commission_rate"]), "commissionEnabled": enabled,
         "balance": money(r["balance"]), "earned": money(r["earned"]), "commission": money(r["commission"]),
         "cashCollected": money(r["cash"]), "settled": money(r["settled"]), "deliveredOrders": int(r["orders"])}
        for r in rows
    ]


def settlement_json(r: dict) -> dict:
    out = {"id": r["id"], "vendorId": r["vendor_id"], "vendorName": r.get("vendor_name"), "amount": money(r["amount"]),
           "method": r["method"], "reference": r["reference"], "note": r["note"], "createdAt": iso(r["created_at"])}
    return {k: v for k, v in out.items() if v is not None}


@bp.get("/admin/vendors/finance")
@require_role("admin")
def vendors_finance():
    return jsonify(_vendor_finance())


@bp.patch("/admin/vendors/<vendor_id>/commission")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def set_commission(vendor_id: str):
    try:
        rate = round(float((request.get_json(silent=True) or {}).get("rate")), 2)
    except (TypeError, ValueError):
        return error(400, "Enter the commission as a percent, for example 10.")
    if not 0 <= rate <= 50:
        return error(400, "Commission must be between 0% and 50%.")
    admin = current_user()
    with transaction() as tx:
        if not finance.commission_enabled(settings(tx)):
            return error(409, "Commission is turned off: J Eats charges cafeterias 0%. "
                              "Turning it on is a business decision that has not been made.")
        vendor = tx.query_one("SELECT id, name, commission_rate FROM vendors WHERE id = %s FOR UPDATE", (vendor_id,))
        if not vendor:
            return error(404, "Cafeteria not found.")
        tx.execute("UPDATE vendors SET commission_rate = %s WHERE id = %s", (rate, vendor_id))
        notify_vendor(tx, vendor_id, "Commission updated",
                      f"J Eats commission is now {rate:g}% on orders placed from now on.", "/cafeteria", type="commission_updated")
        log_event(tx, "ok", f"Admin {admin['name']} set {vendor['name']} commission "
                            f"{float(vendor['commission_rate']):g}% → {rate:g}%")
    return jsonify(_vendor_finance(vendor_id)[0])


@bp.post("/admin/vendors/<vendor_id>/settlements")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def settle_vendor(vendor_id: str):
    body = request.get_json(silent=True) or {}
    method = body.get("method") if body.get("method") in ("bank", "cash") else "bank"
    reference = str(body.get("reference") or "").strip()[:80] or None
    note = str(body.get("note") or "").strip()[:255] or None
    admin = current_user()
    with transaction() as tx:
        vendor = tx.query_one("SELECT id, name FROM vendors WHERE id = %s", (vendor_id,))
        if not vendor:
            return error(404, "Cafeteria not found.")
        acct = finance.vendor_account(vendor_id)
        tx.execute("INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance) VALUES (%s, 'vendor', %s, 0)",
                   (acct, vendor_id))
        balance = finance.dec(tx.query_one("SELECT balance FROM finance_accounts WHERE id = %s FOR UPDATE", (acct,))["balance"])
        if balance <= 0:
            return error(409, f"J Eats owes {vendor['name']} nothing right now.")
        amount = balance
        if body.get("amount") not in (None, ""):
            try:
                amount = finance.dec(body["amount"])
            except Exception:  # noqa: BLE001 - any unparsable number
                return error(400, "Enter the amount paid.")
        if not 0 < amount <= balance:
            return error(400, f"Pay between Rs. 0.01 and {rs(balance)} (what {vendor['name']} is owed).")
        sid = new_id("set")
        now = utcnow()
        tx.execute(
            """INSERT INTO vendor_settlements (id, vendor_id, amount, method, reference, note, created_by, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (sid, vendor_id, amount, method, reference, note, admin["id"], now),
        )
        finance.move(tx, "vendor", acct, "debit", amount, kind="settlement", external=True, method=method,
                     ledger_type="payout", party=vendor["name"], ref=sid[:40],
                     label=f"Settlement · {reference or method}", created_by=admin["id"])
        notify_vendor(tx, vendor_id, "Payment sent", f"J Eats paid you {rs(amount)}"
                                                     f"{' · ref ' + reference if reference else ''}.", "/cafeteria", type="settlement_paid")
        notifier.email_settlement(tx, vendor_id, amount, reference, method)
        log_event(tx, "ok", f"Admin {admin['name']} paid {vendor['name']} {rs(amount)} ({method}"
                            f"{' · ' + reference if reference else ''})")
        import security_audit
        security_audit.record(tx, action="vendor.settlement_created", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="settlement", target_id=sid,
                              meta={"vendorId": vendor_id, "amount": money(amount), "method": method})
        row = tx.query_one("SELECT s.*, v.name AS vendor_name FROM vendor_settlements s JOIN vendors v ON v.id = s.vendor_id "
                           "WHERE s.id = %s", (sid,))
    return jsonify(settlement_json(row)), 201


@bp.get("/admin/settlements")
@require_role("admin")
def list_settlements():
    vendor_id = request.args.get("vendorId")
    sql = "SELECT s.*, v.name AS vendor_name FROM vendor_settlements s JOIN vendors v ON v.id = s.vendor_id"
    cond, params = period("all").where("s.created_at")
    if vendor_id:
        cond += " AND s.vendor_id = %s"
        params += (vendor_id,)
    limit, offset = paging(None if vendor_id else 500)
    total = query_one(f"SELECT COUNT(*) AS n FROM vendor_settlements s WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(f"{sql} WHERE {cond} ORDER BY s.seq DESC{page}", (*params, *page_params))
    items = [settlement_json(r) for r in rows]
    return list_response(items, total, limit, offset, filename="settlements",
                         columns=[("paid", "Paid (campus time)"), ("vendorName", "Cafeteria"), ("amount", "Amount (Rs)"),
                                  ("method", "Method"), ("reference", "Reference"), ("note", "Note")],
                         csv_rows=[{**i, "paid": local_text(r["created_at"])} for i, r in zip(items, rows)])


@bp.get("/cafeteria/finance")
@require_role("cafeteria")
def my_finance():
    vendor_id = current_user()["vendor_id"]
    if not vendor_id:
        return error(404, "No cafeteria is linked to this account.")
    found = _vendor_finance(vendor_id)
    if not found:
        return error(404, "No cafeteria is linked to this account.")
    rows = query("""SELECT * FROM financial_transactions WHERE account_type = 'vendor' AND account_id = %s
                    ORDER BY id DESC LIMIT 100""", (finance.vendor_account(vendor_id),))
    settlements = query("SELECT * FROM vendor_settlements WHERE vendor_id = %s ORDER BY seq DESC",
                        (vendor_id,))
    return jsonify(**found[0], transactions=[txn_json(r) for r in rows],
                   settlements=[settlement_json(s) for s in settlements])


# ------------------------------------------------------------ promos
def promo_json(r: dict, uses: int = 0) -> dict:
    out = {
        "code": r["code"], "description": r["description"], "kind": r["kind"], "value": money(r["value"]),
        "maxDiscount": money(r["max_discount"]) if r["max_discount"] is not None else None,
        "minSubtotal": money(r["min_subtotal"]), "firstOrderOnly": bool(r["first_order_only"]),
        "perUserLimit": r["per_user_limit"], "maxUses": r["max_uses"], "startsAt": iso(r["starts_at"]),
        "endsAt": iso(r["ends_at"]), "active": bool(r["active"]), "uses": uses,
        # The cafeteria that runs and pays for the code. None: an old J Eats code, no longer accepted.
        "vendorId": r.get("vendor_id"),
    }
    return {k: v for k, v in out.items() if v is not None}


def _promo_uses() -> dict[str, int]:
    rows = query("""SELECT promo_code, COUNT(DISTINCT payment_ref) AS n FROM orders
                    WHERE promo_code IS NOT NULL AND status <> 'cancelled' GROUP BY promo_code""")
    return {r["promo_code"]: int(r["n"]) for r in rows}


PROMO_FIELDS = {  # JSON name -> column
    "description": "description", "kind": "kind", "value": "value", "maxDiscount": "max_discount",
    "minSubtotal": "min_subtotal", "firstOrderOnly": "first_order_only", "perUserLimit": "per_user_limit",
    "maxUses": "max_uses", "startsAt": "starts_at", "endsAt": "ends_at", "active": "active",
}


def _promo_values(body: dict, current: dict | None) -> tuple[dict | None, str | None]:
    """Validated column values from the JSON body (only the fields given, for a PATCH)."""
    out: dict = {}
    for name, col in PROMO_FIELDS.items():
        if name not in body:
            continue
        v = body[name]
        if col == "description":
            v = str(v or "").strip()[:160]
            if not v:
                return None, "Add a short description customers will see."
        elif col == "kind":
            if v not in PROMO_KINDS:
                return None, "Kind must be percent, fixed or free_delivery."
        elif col in ("value", "max_discount", "min_subtotal"):
            if v in (None, "") and col == "max_discount":
                v = None
            else:
                try:
                    v = round(float(v), 2)
                except (TypeError, ValueError):
                    return None, f"{name} must be a number."
                if v < 0 or v != v or v > 1_000_000:
                    return None, f"{name} must be 0 or more."
        elif col in ("per_user_limit", "max_uses"):
            if v in (None, ""):
                v = None
            else:
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    return None, f"{name} must be a whole number."
                if v < 1:
                    return None, f"{name} must be at least 1, or empty for no limit."
        elif col in ("starts_at", "ends_at"):
            if v in (None, ""):
                v = None
            else:
                try:
                    v = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
                except ValueError:
                    return None, f"{name} must be a date and time, e.g. 2026-12-01T00:00:00Z."
                if v.tzinfo:
                    v = v.astimezone(timezone.utc).replace(tzinfo=None)
        elif col in ("first_order_only", "active"):
            v = bool(v)
        out[col] = v
    merged = {**(current or {}), **out}
    if merged.get("kind") == "percent" and float(merged.get("value") or 0) > 100:
        return None, "A percent discount can be at most 100."
    if merged.get("kind") in ("percent", "fixed") and float(merged.get("value") or 0) <= 0:
        return None, "Give the discount value."
    if merged.get("starts_at") and merged.get("ends_at") and merged["ends_at"] <= merged["starts_at"]:
        return None, "endsAt must be after startsAt."
    return out, None


@bp.get("/admin/promos")
@require_role("admin")
def list_promos():
    uses = _promo_uses()
    rows = query("SELECT p.*, v.name AS vendor_name FROM promo_codes p LEFT JOIN vendors v ON v.id = p.vendor_id ORDER BY p.code")
    return jsonify([{**promo_json(r, uses.get(r["code"], 0)), **({"vendorName": r["vendor_name"]} if r["vendor_name"] else {})}
                    for r in rows])


@bp.get("/promos")
def public_promos():
    """Cafeteria codes a customer can use right now, for the Home page offers.

    Only codes a cafeteria created (vendor_id set), active, inside their dates and not
    fully used. Old J Eats codes (no vendor) never show: they no longer work.
    """
    now = utcnow()
    uses = _promo_uses()
    rows = query(
        """SELECT p.*, v.name AS vendor_name FROM promo_codes p JOIN vendors v ON v.id = p.vendor_id
           WHERE p.active AND p.kind IN ('percent', 'fixed')
             AND (p.starts_at IS NULL OR p.starts_at <= %s) AND (p.ends_at IS NULL OR p.ends_at > %s)
           ORDER BY p.created_at DESC, p.code""",
        (now, now),
    )
    out = []
    for r in rows:
        used = uses.get(r["code"], 0)
        if r["max_uses"] is not None and used >= r["max_uses"]:
            continue
        j = promo_json(r)
        for private in ("uses", "maxUses", "perUserLimit", "active"):
            j.pop(private, None)
        out.append({**j, "vendorName": r["vendor_name"]})
    return jsonify(out)


@bp.post("/admin/promos")
@require_role("admin")
def create_promo():
    # 11 Dec 2026: J Eats funds no discounts. Cafeterias create their own codes (POST /cafeteria/promos).
    return error(409, "J Eats doesn't offer promo codes. Each cafeteria creates its own on its Promos page.")


def _create_promo(body: dict, vendor_id: str, who: str):
    code = str(body.get("code") or "").strip().upper()
    if not code or len(code) > 20 or not code.isalnum():
        return error(400, "Codes are 1 to 20 letters and numbers.")
    if "description" not in body or "kind" not in body:
        return error(400, "Give a description and a kind (percent or fixed).")
    if body.get("kind") not in ("percent", "fixed"):
        return error(400, "Cafeteria codes take a percent or a fixed amount off food. The rider fee is the rider's cash.")
    values, problem = _promo_values(body, {"value": 0})
    if problem:
        return error(400, problem)
    with transaction() as tx:
        if tx.query_one("SELECT 1 FROM promo_codes WHERE code = %s", (code,)):
            return error(409, f"{code} already exists. Choose another code.")
        cols = ["code", "vendor_id", *values]
        tx.execute(f"INSERT INTO promo_codes ({', '.join(cols)}, created_at) VALUES ({', '.join(['%s'] * len(cols))}, %s)",
                   (code, vendor_id, *values.values(), utcnow()))
        log_event(tx, "ok", f"{who} created promo code {code}")
        row = tx.query_one("SELECT * FROM promo_codes WHERE code = %s", (code,))
    return jsonify(promo_json(row)), 201


def _my_vendor():
    vid = current_user().get("vendor_id")
    return vid


@bp.get("/cafeteria/promos")
@require_role("cafeteria")
def my_promos():
    vid = _my_vendor()
    if not vid:
        return error(404, "No cafeteria is linked to this account yet.")
    uses = _promo_uses()
    rows = query("SELECT * FROM promo_codes WHERE vendor_id = %s ORDER BY created_at DESC, code", (vid,))
    return jsonify([promo_json(r, uses.get(r["code"], 0)) for r in rows])


@bp.post("/cafeteria/promos")
@require_role("cafeteria")
def create_my_promo():
    vid = _my_vendor()
    if not vid:
        return error(404, "No cafeteria is linked to this account yet.")
    vendor = query_one("SELECT name FROM vendors WHERE id = %s", (vid,)) or {"name": "Cafeteria"}
    return _create_promo(request.get_json(silent=True) or {}, vid, f"{vendor['name']} ({current_user()['name']})")


@bp.patch("/cafeteria/promos/<code>")
@require_role("cafeteria")
def update_my_promo(code: str):
    vid = _my_vendor()
    body = request.get_json(silent=True) or {}
    if body.get("kind") == "free_delivery":
        return error(400, "Cafeteria codes take a percent or a fixed amount off food.")
    with transaction() as tx:
        current = tx.query_one("SELECT * FROM promo_codes WHERE code = %s AND vendor_id = %s FOR UPDATE",
                               (code.upper()[:20], vid))
        if not current:
            return error(404, "Promo code not found.")
        values, problem = _promo_values(body, current)
        if problem:
            return error(400, problem)
        if values:
            tx.execute(f"UPDATE promo_codes SET {', '.join(f'{c} = %s' for c in values)} WHERE code = %s",
                       (*values.values(), current["code"]))
            log_event(tx, "ok", f"{current_user()['name']} updated promo code {current['code']}: {', '.join(values)}")
        row = tx.query_one("SELECT * FROM promo_codes WHERE code = %s", (current["code"],))
    return jsonify(promo_json(row, _promo_uses().get(row["code"], 0)))


@bp.patch("/admin/promos/<code>")
@require_role("admin")
def update_promo(code: str):
    body = request.get_json(silent=True) or {}
    admin = current_user()
    with transaction() as tx:
        current = tx.query_one("SELECT * FROM promo_codes WHERE code = %s FOR UPDATE", (code.upper()[:20],))
        if not current:
            return error(404, "Promo code not found.")
        values, problem = _promo_values(body, current)
        if problem:
            return error(400, problem)
        if values:
            tx.execute(f"UPDATE promo_codes SET {', '.join(f'{c} = %s' for c in values)} WHERE code = %s",
                       (*values.values(), current["code"]))
            log_event(tx, "ok", f"Admin {admin['name']} updated promo code {current['code']}: {', '.join(values)}")
        row = tx.query_one("SELECT * FROM promo_codes WHERE code = %s", (current["code"],))
    return jsonify(promo_json(row, _promo_uses().get(row["code"], 0)))
