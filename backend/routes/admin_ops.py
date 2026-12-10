"""Admin dashboards: ledger, logs, peak hours, platform stats, settings, all orders.

GET  /api/admin/ledger?type=sale|payout|topup|refund|donation   (from financial_transactions)
GET  /api/admin/logs?level=
GET  /api/admin/analytics/peak?range=today|week|month
GET  /api/admin/orders?status=&vendorId=&courierId=&customerId=
POST /api/admin/orders/<id>/status  {status, note?}   override: one allowed step (see order_flow.TRANSITIONS)
POST /api/admin/orders/<id>/cancel  {reason}          cancel any active order, refund if paid
GET  /api/admin/stats?range=today|week|month
GET  /api/admin/settings   (any signed-in user: checkout needs the fee and cash cutoff)
PUT  /api/admin/settings   {deliveryFee, riderPayout, cashCutoffHour, orderingOpen, maxActiveJobsPerRider,
                            acceptTimeoutMinutes?, jobAbandonMinutes?, preorderReminderMinutes?,
                            deliveryTargetMinutes?}
POST /api/admin/reset      refused: the browser demo reset never touches MariaDB

The lists (ledger, logs, orders) take the date filters, paging (?limit=&offset=,
X-Total-Count header) and ?format=csv described in listing.py.
"""
from flask import Blueprint, jsonify, request

from auth import current_user, require_auth, require_role
from common import error, has_column, log_event, money, notify, notify_vendor, rs, settings
import analytics
import payments
from db import query, query_one, transaction
from listing import csv_response, limit_sql, list_response, local_text, paging, period, wants_csv
from order_flow import ACTIVE, STATUSES, change_status
from serializers import iso

from order_views import orders_json

from .orders import actor_of

bp = Blueprint("admin_ops", __name__)

LEDGER_TYPES = ("sale", "payout", "topup", "refund", "donation")
TIMINGS = {  # JSON name -> (column, default, lowest, highest) in minutes
    "acceptTimeoutMinutes": ("accept_timeout_minutes", 20, 5, 240),
    "jobAbandonMinutes": ("job_abandon_minutes", 15, 5, 240),
    "preorderReminderMinutes": ("preorder_reminder_minutes", 30, 5, 240),
    "deliveryTargetMinutes": ("delivery_target_minutes", 30, 5, 240),  # on time = delivered within this of accepting
}


def settings_json(row: dict) -> dict:
    return {
        "deliveryFee": money(row["delivery_fee"]),
        "riderPayout": money(row["rider_payout"]),
        "cashCutoffHour": int(row["cash_cutoff_hour"]),
        "orderingOpen": bool(row["ordering_open"]),
        "maxActiveJobsPerRider": int(row["max_active_jobs_per_rider"]),
        **{name: int(row.get(col, default)) for name, (col, default, _lo, _hi) in TIMINGS.items()},
        # Read-only: how card payments and top-ups are taken (set by PAYMENT_GATEWAY in backend/.env).
        "paymentGateway": payments.gateway(),
    }


@bp.get("/admin/ledger")
@require_role("admin")
def ledger():
    """The Ledger page: one row per money event (financial_transactions rows with a ledger_type).

    Exactly the shape it had before Phase 3. /admin/finance/transactions has the detail.
    """
    kind = request.args.get("type")
    cond, params = period("all").where("created_at")
    cond += " AND ledger_type IS NOT NULL"
    if kind in LEDGER_TYPES:
        cond += " AND ledger_type = %s"
        params += (kind,)
    limit, offset = paging(500)
    total = query_one(f"SELECT COUNT(*) AS n FROM financial_transactions WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(f"SELECT * FROM financial_transactions WHERE {cond} ORDER BY created_at DESC, id DESC{page}",
                 (*params, *page_params))
    items = [
        {"id": r["legacy_id"] or f"ft_{r['id']}", "ref": r["ref"] or "", "party": r["party"] or "",
         "amount": money(r["amount"]), "type": r["ledger_type"], "at": iso(r["created_at"]),
         "createdAt": iso(r["created_at"])}
        for r in rows
    ]
    return list_response(items, total, limit, offset, filename="ledger",
                         columns=[("time", "Time (campus)"), ("type", "Type"), ("ref", "Reference"), ("party", "Party"),
                                  ("amount", "Amount (Rs)")],
                         csv_rows=[{**i, "time": local_text(r["created_at"])} for i, r in zip(items, rows)])


@bp.get("/admin/logs")
@require_role("admin")
def logs():
    """System log, newest first (200 by default). Filters: level, date filters; paging; CSV."""
    cond, params = period("all").where("created_at")
    if request.args.get("level") in ("info", "warn", "ok", "error"):
        cond += " AND level = %s"
        params += (request.args["level"],)
    limit, offset = paging(200)
    total = query_one(f"SELECT COUNT(*) AS n FROM system_logs WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(f"SELECT * FROM system_logs WHERE {cond} ORDER BY created_at DESC, id DESC{page}", (*params, *page_params))
    items = [{"id": r["id"], "level": r["level"], "msg": r["message"], "at": iso(r["created_at"]),
              "createdAt": iso(r["created_at"])} for r in rows]
    return list_response(items, total, limit, offset, columns=[("time", "Time (campus)"), ("level", "Level"), ("msg", "Message")],
                         filename="system-log", csv_rows=[{**i, "time": local_text(r["created_at"])} for i, r in zip(items, rows)])


@bp.get("/admin/analytics/peak")
@require_role("admin")
def peak_hours():
    return jsonify(analytics.by_hour(query, period("week")))


ORDER_CSV = [
    ("id", "Order"), ("placed", "Placed (campus time)"), ("status", "Status"), ("customer", "Customer"),
    ("vendor", "Cafeteria"), ("rider", "Rider"), ("fulfillment", "Fulfillment"), ("payment_method", "Payment"),
    ("payment_status", "Payment status"), ("subtotal", "Food (Rs)"), ("delivery_fee", "Delivery fee (Rs)"),
    ("discount", "Discount (Rs)"), ("total", "Total (Rs)"), ("promo_code", "Promo"), ("cancel_reason", "Cancel reason"),
]


@bp.get("/admin/orders")
@require_role("admin")
def all_orders():
    """Every order, newest first. Filters: status, vendorId, courierId, customerId, date filters; paging; CSV."""
    args = request.args
    first, first_params = period("all").where("o.created_at")
    where, params = [first], list(first_params)
    if args.get("status") in STATUSES:
        where.append("o.status = %s")
        params.append(args["status"])
    for name, col in (("vendorId", "o.vendor_id"), ("courierId", "o.courier_id"), ("customerId", "o.customer_id")):
        if args.get(name):
            where.append(f"{col} = %s")
            params.append(args[name][:36])
    cond = " AND ".join(where)
    limit, offset = paging()
    total = query_one(f"SELECT COUNT(*) AS n FROM orders o WHERE {cond}", tuple(params))["n"] if limit or offset else None
    page, page_params = limit_sql(limit, offset)
    if wants_csv():
        rows = query(f"""SELECT o.*, c.name AS customer, v.name AS vendor, r.name AS rider FROM orders o
                         JOIN users c ON c.id = o.customer_id JOIN vendors v ON v.id = o.vendor_id
                         LEFT JOIN users r ON r.id = o.courier_id
                         WHERE {cond} ORDER BY o.created_at DESC, o.id DESC{page}""", (*params, *page_params))
        flat = [{**r, "placed": local_text(r["created_at"]), "total": money(r["total"]),
                 "delivery_fee": money(r["delivery_fee"]), "discount": money(r["discount"]),
                 "subtotal": money(float(r["total"]) - float(r["delivery_fee"]) + float(r["discount"]))} for r in rows]
        return csv_response(flat, ORDER_CSV, "orders")
    rows = query(f"SELECT o.* FROM orders o WHERE {cond} ORDER BY o.created_at DESC, o.id DESC{page}", (*params, *page_params))
    return list_response(orders_json(rows, show_code=True), total, limit, offset)


STATUS_COPY = {
    "accepted": "was accepted",
    "preparing": "is being prepared",
    "ready": "is ready",
    "out_for_delivery": "is on the way",
    "delivered": "was marked delivered",
}


@bp.post("/admin/orders/<order_id>/status")
@require_role("admin")
def override_status(order_id: str):
    body = request.get_json(silent=True) or {}
    target = str(body.get("status") or "")
    note = str(body.get("note") or "").strip()[:200] or None
    if target not in STATUSES:
        return error(400, "Choose a valid order status.")
    if target == "cancelled":
        return error(400, "Use the cancel action to cancel an order, so a reason is recorded.")
    admin = current_user()
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        if not order:
            return error(404, "Order not found.")
        change_status(tx, order, target, actor_of(admin), note=f"Admin: {note}" if note else "Admin override")
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id}",
               body=f"Your order {STATUS_COPY[target]} (updated by J Eats support).", href=f"/customer/track?id={order_id}", type="order_update")
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} updated",
                      f"J Eats support moved it to {target.replace('_', ' ')}.", "/cafeteria/orders", type="kitchen_order_updated")
        log_event(tx, "warn", f"Admin {admin['name']} moved {order_id} {order['status']} → {target}"
                              f"{': ' + note if note else ''}")
        out = orders_json(tx.query("SELECT * FROM orders WHERE id = %s", (order_id,)), tx.query, show_code=True)[0]
    return jsonify(out)


@bp.post("/admin/orders/<order_id>/cancel")
@require_role("admin")
def admin_cancel(order_id: str):
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:200]
    if not reason:
        return error(400, "Give a reason for cancelling the order.")
    admin = current_user()
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        if not order:
            return error(404, "Order not found.")
        updated = change_status(tx, order, "cancelled", actor_of(admin), reason=reason, note=f"Admin: {reason}",
                                denied="Only active orders can be cancelled.")
        refund = f" {rs(order['total'])} refunded to your {order['payment_method']}." if updated["payment_status"] == "refunded" else ""
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id} cancelled",
               body=f"J Eats support cancelled it: {reason}.{refund}", href="/customer/orders", type="order_cancelled")
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} cancelled", f"J Eats support: {reason}", "/cafeteria/orders", type="kitchen_order_cancelled")
        log_event(tx, "warn", f"Admin {admin['name']} cancelled {order_id}: {reason}")
        out = orders_json(tx.query("SELECT * FROM orders WHERE id = %s", (order_id,)), tx.query, show_code=True)[0]
    return jsonify(out)


@bp.get("/admin/stats")
@require_role("admin")
def stats():
    """The Admin overview and Reports cards. Counted in MariaDB (Phase 6); same shape as before."""
    p = period("today")
    t = analytics.totals(query, p)
    where, params = p.where("created_at")
    by_status = {r["status"]: int(r["n"]) for r in query(
        f"SELECT status, COUNT(*) AS n FROM orders WHERE {where} GROUP BY status", params)}
    active_all = query_one("SELECT COUNT(*) AS n FROM orders WHERE status IN (%s, %s, %s, %s, %s)", ACTIVE)["n"]
    online_col = has_column("users", "is_online")
    people = query_one(
        f"""SELECT SUM(role = 'customer' AND verification_status = 'approved') AS customers,
                   SUM(role = 'customer' AND verification_status = 'approved' AND customer_sub_role = 'student') AS student,
                   SUM(role = 'customer' AND verification_status = 'approved' AND customer_sub_role = 'academic') AS academic,
                   SUM(role = 'customer' AND verification_status = 'approved' AND customer_sub_role = 'non-academic') AS non_academic,
                   SUM(role = 'courier' AND verification_status = 'approved') AS riders,
                   SUM(role = 'courier' AND verification_status = 'pending') AS riders_pending,
                   SUM(role = 'courier' AND verification_status = 'approved' AND {'is_online' if online_col else 'TRUE'}) AS online,
                   SUM(role = 'cafeteria' AND verification_status = 'approved') AS cafeterias,
                   SUM(role = 'cafeteria' AND verification_status = 'pending') AS cafeterias_pending
            FROM users""")
    n = {k: int(v or 0) for k, v in people.items()}
    # Ready for review = pending and the applicant confirmed their email (only those can be approved).
    # Pending applicants still waiting to confirm are counted apart, in awaitingEmail.
    pending = query(
        """SELECT a.role, (u.email_verified_at IS NOT NULL) AS verified, COUNT(*) AS n
           FROM verification_applications a JOIN users u ON u.id = a.user_id
           WHERE a.verification_status = 'pending' GROUP BY a.role, verified"""
    )
    pending_by = {p_["role"]: int(p_["n"]) for p_ in pending if p_["verified"]}
    awaiting_email = sum(int(p_["n"]) for p_ in pending if not p_["verified"])
    active_jobs = query_one("SELECT COUNT(*) AS n FROM courier_jobs WHERE status IN ('accepted', 'picked')")["n"]
    return jsonify(
        customers={"total": n["customers"], "student": n["student"], "academic": n["academic"],
                   "nonAcademic": n["non_academic"]},
        riders={"approved": n["riders"], "pending": n["riders_pending"], "online": n["online"]},
        cafeterias={"approved": n["cafeterias"], "pending": n["cafeterias_pending"]},
        orders={"total": t["orders"], "completed": t["delivered"], "active": active_all, "cancelled": t["cancelled"]},
        volume=t["revenue"],
        activeDeliveries=active_jobs,
        pendingApplications={
            "courier": pending_by.get("courier", 0),
            "cafeteria": pending_by.get("cafeteria", 0),
            "customer": pending_by.get("customer", 0),
            "awaitingEmail": awaiting_email,
        },
        byHour=analytics.by_hour(query, p),
        byVendor=analytics.by_vendor(query, p),
        byStatus=[{"status": s_, "count": by_status.get(s_, 0)} for s_ in STATUSES],
    )


@bp.get("/admin/settings")
@require_auth
def get_settings():
    # Read-only for every signed-in user: checkout shows the delivery fee and cash cutoff.
    return jsonify(settings_json(settings()))


@bp.put("/admin/settings")
@require_role("admin")
def save_settings():
    body = request.get_json(silent=True) or {}
    try:
        fee = round(float(body["deliveryFee"]), 2)
        payout = round(float(body["riderPayout"]), 2)
        cutoff = int(body["cashCutoffHour"])
        max_jobs = max(1, min(10, round(float(body["maxActiveJobsPerRider"]))))
    except (KeyError, TypeError, ValueError):
        return error(400, "Fill in every setting.")
    if fee < 0 or payout < 0 or fee != fee or payout != payout:
        return error(400, "Fees cannot be negative.")
    if fee > 10_000 or payout > 10_000:
        return error(400, "Fees can be up to Rs. 10,000.")
    if not 0 <= cutoff <= 23:
        return error(400, "Cash cutoff must be an hour between 0 and 23.")
    open_now = bool(body.get("orderingOpen"))
    timings = {}
    for name, (col, _default, lo, hi) in TIMINGS.items():
        if body.get(name) is None:
            continue
        try:
            minutes = int(body[name])
        except (TypeError, ValueError):
            return error(400, "Timings must be whole minutes.")
        if not lo <= minutes <= hi:
            return error(400, f"Timings must be between {lo} and {hi} minutes.")
        timings[col] = minutes
    with transaction() as tx:
        before = tx.query_one("SELECT * FROM platform_settings WHERE id = 1 FOR UPDATE")
        tx.execute(
            """INSERT INTO platform_settings (id, delivery_fee, rider_payout, cash_cutoff_hour, ordering_open, max_active_jobs_per_rider)
               VALUES (1, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE delivery_fee = VALUES(delivery_fee), rider_payout = VALUES(rider_payout),
                 cash_cutoff_hour = VALUES(cash_cutoff_hour), ordering_open = VALUES(ordering_open),
                 max_active_jobs_per_rider = VALUES(max_active_jobs_per_rider)""",
            (fee, payout, cutoff, open_now, max_jobs),
        )
        if timings:
            tx.execute(f"UPDATE platform_settings SET {', '.join(f'{c} = %s' for c in timings)} WHERE id = 1",
                       tuple(timings.values()))
        was_open = bool(before["ordering_open"]) if before else True
        if was_open != open_now:
            notify(tx, role="customer", title="Ordering is open" if open_now else "Ordering paused",
                   body="Campus kitchens are taking orders again." if open_now else "New orders are paused by campus operations.", type="ordering_status")
        log_event(tx, "ok", f"Settings saved · delivery {rs(fee)} · rider payout {rs(payout)} · cash until {cutoff}:00 · "
                            f"ordering {'open' if open_now else 'paused'}")
        row = tx.query_one("SELECT * FROM platform_settings WHERE id = 1")
    return jsonify(settings_json(row))


@bp.post("/admin/reset")
@require_role("admin")
def reset():
    return error(403, "Reset demo data only clears this browser's demo copy. It is turned off while the app uses MariaDB.")
