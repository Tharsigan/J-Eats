"""Admin dashboards: ledger, logs, peak hours, platform stats, settings, all orders.

GET  /api/admin/ledger?type=sale|payout|topup|refund|donation   (from financial_transactions)
GET  /api/admin/logs
GET  /api/admin/analytics/peak?range=today|week|month
GET  /api/admin/orders
POST /api/admin/orders/<id>/status  {status, note?}   override: one allowed step (see order_flow.TRANSITIONS)
POST /api/admin/orders/<id>/cancel  {reason}          cancel any active order, refund if paid
GET  /api/admin/stats?range=today|week|month
GET  /api/admin/settings   (any signed-in user: checkout needs the fee and cash cutoff)
PUT  /api/admin/settings   {deliveryFee, riderPayout, cashCutoffHour, orderingOpen, maxActiveJobsPerRider,
                            acceptTimeoutMinutes?, jobAbandonMinutes?, preorderReminderMinutes?}
POST /api/admin/reset      refused: the browser demo reset never touches MariaDB
"""
from flask import Blueprint, jsonify, request

from auth import current_user, require_auth, require_role
from common import error, has_column, log_event, money, notify, notify_vendor, rs, settings
from db import query, transaction
from order_flow import ACTIVE, STATUSES, change_status
from serializers import iso

from .orders import actor_of, hour_buckets, orders_json, range_start_utc

bp = Blueprint("admin_ops", __name__)

LEDGER_TYPES = ("sale", "payout", "topup", "refund", "donation")
TIMINGS = {  # JSON name -> (column, default, lowest, highest) in minutes
    "acceptTimeoutMinutes": ("accept_timeout_minutes", 20, 5, 240),
    "jobAbandonMinutes": ("job_abandon_minutes", 15, 5, 240),
    "preorderReminderMinutes": ("preorder_reminder_minutes", 30, 5, 240),
}


def _range() -> str:
    rng = request.args.get("range", "today")
    return rng if rng in ("today", "week", "month") else "today"


def settings_json(row: dict) -> dict:
    return {
        "deliveryFee": money(row["delivery_fee"]),
        "riderPayout": money(row["rider_payout"]),
        "cashCutoffHour": int(row["cash_cutoff_hour"]),
        "orderingOpen": bool(row["ordering_open"]),
        "maxActiveJobsPerRider": int(row["max_active_jobs_per_rider"]),
        **{name: int(row.get(col, default)) for name, (col, default, _lo, _hi) in TIMINGS.items()},
    }


@bp.get("/admin/ledger")
@require_role("admin")
def ledger():
    """The Ledger page: one row per money event (financial_transactions rows with a ledger_type).

    Exactly the shape it had before Phase 3. /admin/finance/transactions has the detail.
    """
    kind = request.args.get("type")
    sql = "SELECT * FROM financial_transactions WHERE ledger_type IS NOT NULL"
    if kind in LEDGER_TYPES:
        rows = query(sql + " AND ledger_type = %s ORDER BY created_at DESC, id DESC LIMIT 500", (kind,))
    else:
        rows = query(sql + " ORDER BY created_at DESC, id DESC LIMIT 500")
    return jsonify([
        {"id": r["legacy_id"] or f"ft_{r['id']}", "ref": r["ref"] or "", "party": r["party"] or "",
         "amount": money(r["amount"]), "type": r["ledger_type"], "at": iso(r["created_at"]),
         "createdAt": iso(r["created_at"])}
        for r in rows
    ])


@bp.get("/admin/logs")
@require_role("admin")
def logs():
    rows = query("SELECT * FROM system_logs ORDER BY created_at DESC, id DESC LIMIT 200")
    return jsonify([
        {"id": r["id"], "level": r["level"], "msg": r["message"], "at": iso(r["created_at"]), "createdAt": iso(r["created_at"])}
        for r in rows
    ])


@bp.get("/admin/analytics/peak")
@require_role("admin")
def peak_hours():
    rng = request.args.get("range", "week")
    rng = rng if rng in ("today", "week", "month") else "week"
    return jsonify(hour_buckets(query("SELECT created_at FROM orders WHERE created_at >= %s", (range_start_utc(rng),))))


@bp.get("/admin/orders")
@require_role("admin")
def all_orders():
    return jsonify(orders_json(query("SELECT * FROM orders ORDER BY created_at DESC, id DESC"), show_code=True))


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
    start = range_start_utc(_range())
    orders = query("SELECT id, vendor_id, status, total, created_at FROM orders WHERE created_at >= %s", (start,))
    active_all = query("SELECT COUNT(*) AS n FROM orders WHERE status IN (%s, %s, %s, %s, %s)", ACTIVE)[0]["n"]
    users = query("SELECT * FROM users")

    def count(role, status=None):
        return sum(1 for u in users if u["role"] == role and (not status or u["verification_status"] == status))

    customers = [u for u in users if u["role"] == "customer" and u["verification_status"] == "approved"]
    online_col = has_column("users", "is_online")
    # Same rule as the approvals list: only applicants who confirmed their email.
    pending = query(
        """SELECT a.role, COUNT(*) AS n FROM verification_applications a JOIN users u ON u.id = a.user_id
           WHERE a.verification_status = 'pending' AND u.email_verified_at IS NOT NULL GROUP BY a.role"""
    )
    pending_by = {p["role"]: p["n"] for p in pending}
    vendors = query("SELECT id, name FROM vendors")
    live = [o for o in orders if o["status"] != "cancelled"]
    by_vendor = sorted(
        (
            {"name": v["name"], "revenue": money(sum(float(o["total"]) for o in live if o["vendor_id"] == v["id"])),
             "orders": sum(1 for o in live if o["vendor_id"] == v["id"])}
            for v in vendors
        ),
        key=lambda x: -x["revenue"],
    )
    active_jobs = query("SELECT COUNT(*) AS n FROM courier_jobs WHERE status IN ('accepted', 'picked')")[0]["n"]
    return jsonify(
        customers={
            "total": len(customers),
            "student": sum(1 for u in customers if u["customer_sub_role"] == "student"),
            "academic": sum(1 for u in customers if u["customer_sub_role"] == "academic"),
            "nonAcademic": sum(1 for u in customers if u["customer_sub_role"] == "non-academic"),
        },
        riders={
            "approved": count("courier", "approved"),
            "pending": count("courier", "pending"),
            "online": sum(1 for u in users if u["role"] == "courier" and u["verification_status"] == "approved"
                          and (not online_col or u["is_online"])),
        },
        cafeterias={"approved": count("cafeteria", "approved"), "pending": count("cafeteria", "pending")},
        orders={
            "total": len(orders),
            "completed": sum(1 for o in orders if o["status"] == "delivered"),
            "active": active_all,
            "cancelled": sum(1 for o in orders if o["status"] == "cancelled"),
        },
        volume=money(sum(float(o["total"]) for o in live)),
        activeDeliveries=active_jobs,
        pendingApplications={
            "courier": pending_by.get("courier", 0),
            "cafeteria": pending_by.get("cafeteria", 0),
            "customer": pending_by.get("customer", 0),
        },
        byHour=hour_buckets(orders),
        byVendor=by_vendor,
        byStatus=[{"status": s, "count": sum(1 for o in orders if o["status"] == s)} for s in STATUSES],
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
