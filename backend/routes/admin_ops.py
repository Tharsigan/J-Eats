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
                            weatherMode? ("normal" | "rainy": picks the rider fee column)
                            riderFees? [{category, normal, rainy}] whole rupees, 0 <= normal <= rainy <= 100
                            (migration 017). Every changed rate and every weather switch is recorded in
                            pricing_changes with the admin; orders already placed keep their fee.
GET  /api/admin/pricing-changes?limit=   that history, newest first
GET  /api/admin/delivery-problems?status=open|resolved|cancelled|all   riders' delivery-problem reports
POST /api/admin/delivery-problems/<id>/retry  {note}  tell the rider to try again (no money moves).
                            To give up, cancel the order (POST /api/admin/orders/<id>/cancel): that
                            closes the report and settles the order by fault.
GET  /api/admin/rider-compensations             every cancel that owed a rider: fee, 100% compensation, cafeteria
                                                debit and rider credit status, reason, transaction reference, time
GET  /api/admin/rider-fee-claims?status=open|approved|rejected   what customers owe riders: unpaid cash fees and
                                                cancellation charges (charges.py), with totals and each one's history
POST /api/admin/rider-fee-claims/<id>/confirm  {note?}  the charge is owed: new orders pause until it is settled
POST /api/admin/rider-fee-claims/<id>/approve  {via: cash|wallet|cafeteria, reference?, note?}  record how it was
                                                collected and pay the rider (cash needs a reference)
POST /api/admin/rider-fee-claims/<id>/reject   {note}   nothing is owed; nothing moves
POST /api/admin/reset      refused: the browser demo reset never touches MariaDB

The lists (ledger, logs, orders) take the date filters, paging (?limit=&offset=,
X-Total-Count header) and ?format=csv described in listing.py.
"""
import re

from flask import Blueprint, jsonify, request

from auth import current_user, require_auth, require_role
from sessions import require_recent_auth
from common import InsufficientFunds, error, has_column, log_event, money, new_id, notify, notify_vendor, rs, settings, utcnow
import analytics
import finance
import payments
import charges
import rider_fee
import settlement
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
        # Rider fee (11 Dec 2026): paid by the customer to the rider in cash; J Eats takes nothing.
        "weatherMode": rider_fee.weather(row),
        "riderFees": rider_fee.table(),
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


@bp.get("/admin/security-audit")
@require_role("admin")
def security_audit_list():
    """Campus Shield D-4: read-only structured security events (foundation for Phase F).

    Filters: action, actorId, targetType, targetId, outcome, plus the usual date period.
    No edit/delete routes exist; the table is append-only.
    """
    import security_audit

    if not security_audit.ready():
        return error(503, "Security audit needs database migration 036.")
    cond, params = period("all").where("occurred_at")
    action = (request.args.get("action") or "").strip()
    if action:
        if action not in security_audit.ACTIONS:
            return error(400, "Unknown action filter.")
        cond += " AND action = %s"
        params += (action,)
    actor_id = (request.args.get("actorId") or "").strip()[:36]
    if actor_id:
        cond += " AND actor_id = %s"
        params += (actor_id,)
    target_type = (request.args.get("targetType") or "").strip()[:32]
    if target_type:
        cond += " AND target_type = %s"
        params += (target_type,)
    target_id = (request.args.get("targetId") or "").strip()[:64]
    if target_id:
        cond += " AND target_id = %s"
        params += (target_id,)
    outcome = (request.args.get("outcome") or "").strip()
    if outcome:
        if outcome not in security_audit.OUTCOMES:
            return error(400, "Outcome must be success, failure, denied or rate_limited.")
        cond += " AND outcome = %s"
        params += (outcome,)
    limit, offset = paging(100)
    if limit is not None and limit > 200:
        return error(400, "Page size can be at most 200.")
    total = query_one(f"SELECT COUNT(*) AS n FROM security_audit_events WHERE {cond}", params)["n"]
    page, page_params = limit_sql(limit, offset)
    rows = query(
        f"SELECT * FROM security_audit_events WHERE {cond} ORDER BY occurred_at DESC, id DESC{page}",
        (*params, *page_params),
    )
    items = [security_audit.event_json(r) for r in rows]
    return list_response(items, total, limit, offset)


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
@require_recent_auth  # Campus Shield D-03: status override can settle money (e.g. delivered)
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
        from_status = order["status"]
        change_status(tx, order, target, actor_of(admin), note=f"Admin: {note}" if note else "Admin override")
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id}",
               body=f"Your order {STATUS_COPY[target]} (updated by J Eats support).", href=f"/customer/track?id={order_id}", type="order_update")
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} updated",
                      f"J Eats support moved it to {target.replace('_', ' ')}.", "/cafeteria/orders", type="kitchen_order_updated")
        log_event(tx, "warn", f"Admin {admin['name']} moved {order_id} {from_status} → {target}"
                              f"{': ' + note if note else ''}")
        import security_audit
        security_audit.record(tx, action="order.status_override", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="order", target_id=order_id,
                              meta={"from": from_status, "to": target})
        out = orders_json(tx.query("SELECT * FROM orders WHERE id = %s", (order_id,)), tx.query, show_code=True)[0]
    return jsonify(out)


@bp.post("/admin/orders/<order_id>/cancel")
@require_role("admin")
@require_recent_auth  # Campus Shield D-03: cancel triggers refunds and rider compensation
def admin_cancel(order_id: str):
    body = request.get_json(silent=True) or {}
    reason = str(body.get("reason") or "").strip()[:200]
    if not reason:
        return error(400, "Give a reason for cancelling the order.")
    fault = body.get("fault")
    if fault not in ("customer", "cafeteria", "system"):
        fault = "invalid"  # change_status refuses it, after its 409 for orders that can't be cancelled
    admin = current_user()
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        if not order:
            return error(404, "Order not found.")
        change_status(tx, order, "cancelled", actor_of(admin), reason=reason, note=f"Admin ({fault}): {reason}",
                      denied="Only active orders can be cancelled.", fault=fault)
        notify(tx, user_id=order["customer_id"], title=f"Order {order_id} cancelled",
               body=f"J Eats support cancelled it: {reason}. {settlement.customer_note(tx, order)}", href="/customer/orders", type="order_cancelled")
        notify_vendor(tx, order["vendor_id"], f"Order {order_id} cancelled", f"J Eats support: {reason}", "/cafeteria/orders", type="kitchen_order_cancelled")
        log_event(tx, "warn", f"Admin {admin['name']} cancelled {order_id}: {reason}")
        import security_audit
        security_audit.record(tx, action="order.admin_cancel", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="order", target_id=order_id,
                              meta={"fault": fault if fault in ("customer", "cafeteria", "system") else None})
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
    # Read-only for every signed-in user: checkout shows the rider fee and cash cutoff.
    out = settings_json(settings())
    user = current_user()
    if user and user["role"] == "customer":
        fee = rider_fee.quote(user, settings())
        out["myRiderFee"] = money(fee["final"])
        out["myRiderFeeParts"] = {"category": fee["category"], "weather": fee["weather"], "normal": money(fee["normal"]),
                                  "rainSurcharge": money(fee["surcharge"]), "final": money(fee["final"])}
    return jsonify(out)


@bp.put("/admin/settings")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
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
    weather = body.get("weatherMode")
    if weather is not None and weather not in rider_fee.WEATHER:
        return error(400, "Weather must be normal or rainy.")
    new_rates = None
    if body.get("riderFees") is not None:
        new_rates, problem = _read_rates(body.get("riderFees"))
        if problem:
            return error(400, problem)
        if not rider_fee.ready():
            if new_rates != {c: rider_fee.DEFAULT_FEES[c] for c in new_rates}:
                return error(409, "Editable delivery fees need migration 017. Run python migrate.py first.")
            new_rates = None  # the unchanged table the screen sends back: nothing to save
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
        admin = current_user()
        if weather is not None:
            tx.execute("UPDATE platform_settings SET weather_mode = %s WHERE id = 1", (weather,))
            was = rider_fee.weather(before)
            if not before or was != weather:
                _pricing_change(tx, admin, "weather_mode", None, None, was if before else None, weather)
                log_event(tx, "ok", f"{admin['name']} switched delivery fees to {weather} rates")
        if new_rates is not None:
            _save_rates(tx, admin, new_rates)
        if timings:
            tx.execute(f"UPDATE platform_settings SET {', '.join(f'{c} = %s' for c in timings)} WHERE id = 1",
                       tuple(timings.values()))
        was_open = bool(before["ordering_open"]) if before else True
        if was_open != open_now:
            notify(tx, role="customer", title="Ordering is open" if open_now else "Ordering paused",
                   body="Campus kitchens are taking orders again." if open_now else "New orders are paused by campus operations.", type="ordering_status")
        import security_audit
        security_audit.record(tx, action="settings.changed", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="settings",
                              target_id="platform", meta={"orderingOpen": open_now})
        log_event(tx, "ok", f"Settings saved · delivery {rs(fee)} · rider payout {rs(payout)} · cash until {cutoff}:00 · "
                            f"ordering {'open' if open_now else 'paused'}")
        row = tx.query_one("SELECT * FROM platform_settings WHERE id = 1")
    return jsonify(settings_json(row))


def _read_rates(raw) -> tuple[dict | None, str | None]:
    """[{category, normal, rainy}] from the request -> ({category: (normal, rainy)}, None) or (None, why)."""
    if not isinstance(raw, list) or not raw:
        return None, "Send the delivery fees as a list of {category, normal, rainy}."
    out: dict = {}
    for row in raw:
        cat = (row or {}).get("category") if isinstance(row, dict) else None
        if cat not in rider_fee.CATEGORIES:
            return None, "Unknown customer category in the delivery fees."
        if cat in out:
            return None, f"{rider_fee.CATEGORY_LABELS[cat]} appears twice in the delivery fees."
        try:
            normal, rainy = finance.dec(row["normal"]), finance.dec(row["rainy"])
        except Exception:  # noqa: BLE001 - missing or unreadable
            return None, "Enter a normal and a rainy fee for every category."
        problem = rider_fee.check_rate(normal, rainy)
        if problem:
            return None, f"{rider_fee.CATEGORY_LABELS[cat]}: {problem}"
        out[cat] = (normal, rainy)
    return out, None


def _pricing_change(tx, admin: dict, field: str, category, column, old, new, note=None) -> None:
    tx.execute(
        """INSERT INTO pricing_changes (changed_at, changed_by, field, category, rate_column, old_value, new_value, note)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (utcnow(), admin["id"], field, category, column, None if old is None else str(old), str(new), note),
    )


def _save_rates(tx, admin: dict, new_rates: dict) -> None:
    """Change the rates that differ, recording each changed value (who, old, new, when). New orders use
    them from now on; existing orders keep the fee and parts they were placed with."""
    current = {r["category"]: r for r in tx.query("SELECT * FROM delivery_fee_rates FOR UPDATE")}
    changed = []
    for cat, (normal, rainy) in new_rates.items():
        row = current.get(cat)
        old_n = finance.dec(row["normal_fee"]) if row else None
        old_r = finance.dec(row["rainy_fee"]) if row else None
        if old_n == normal and old_r == rainy:
            continue
        tx.execute(
            """INSERT INTO delivery_fee_rates (category, normal_fee, rainy_fee, updated_by, updated_at)
               VALUES (%s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE normal_fee = VALUES(normal_fee), rainy_fee = VALUES(rainy_fee),
                 updated_by = VALUES(updated_by), updated_at = VALUES(updated_at)""",
            (cat, normal, rainy, admin["id"], utcnow()),
        )
        for column, old, new in (("normal", old_n, normal), ("rainy", old_r, rainy)):
            if old != new:
                _pricing_change(tx, admin, "rate", cat, column, old, new)
                changed.append(f"{rider_fee.CATEGORY_LABELS[cat]} {column} {rs(old) if old is not None else '-'} → {rs(new)}")
    if changed:
        log_event(tx, "ok", f"{admin['name']} changed delivery fees: {'; '.join(changed)}")


@bp.get("/admin/pricing-changes")
@require_role("admin")
def pricing_changes():
    """Every change to the delivery fee rates and the rain switch, newest first."""
    if not rider_fee.ready():
        return jsonify([])
    try:
        limit = max(1, min(500, int(request.args.get("limit", 100))))
    except ValueError:
        limit = 100
    rows = query("""SELECT p.*, u.name AS admin_name FROM pricing_changes p LEFT JOIN users u ON u.id = p.changed_by
                    ORDER BY p.changed_at DESC, p.id DESC LIMIT %s""", (limit,))
    return jsonify([{
        "id": r["id"], "changedAt": iso(r["changed_at"]), "changedBy": r["changed_by"], "adminName": r["admin_name"],
        "field": r["field"], "category": r["category"], "column": r["rate_column"],
        "oldValue": r["old_value"], "newValue": r["new_value"], "note": r["note"],
    } for r in rows])


# ---------------------------------------------------------------- delivery problems
def problem_json(r: dict) -> dict:
    return {
        "id": r["id"], "orderId": r["order_id"], "jobId": r["job_id"], "courierId": r["courier_id"],
        "courierName": r.get("courier_name"), "customerName": r.get("customer_name"),
        "destination": r.get("destination"), "orderStatus": r.get("order_status"),
        "reason": r["reason"], "note": r["note"], "status": r["status"], "createdAt": iso(r["created_at"]),
        "resolvedAt": iso(r["resolved_at"]), "resolveNote": r["resolve_note"],
    }


_PROBLEM_SQL = """SELECT p.*, r.name AS courier_name, u.name AS customer_name, o.destination, o.status AS order_status
                    FROM delivery_problems p
                    LEFT JOIN users r ON r.id = p.courier_id
                    LEFT JOIN orders o ON o.id = p.order_id
                    LEFT JOIN users u ON u.id = o.customer_id"""


@bp.get("/admin/delivery-problems")
@require_role("admin")
def delivery_problems():
    """Riders' delivery-problem reports, open first. ?status=open|resolved|cancelled|all (default open)."""
    if not has_column("delivery_problems", "reason"):
        return jsonify([])
    status = request.args.get("status", "open")
    where, args = ("", ()) if status == "all" else (" WHERE p.status = %s", (status,))
    rows = query(_PROBLEM_SQL + where + " ORDER BY p.status = 'open' DESC, p.created_at DESC LIMIT 200", args)
    return jsonify([problem_json(r) for r in rows])


@bp.post("/admin/delivery-problems/<problem_id>/retry")
@require_role("admin")
def retry_delivery(problem_id: str):
    """Answer a report by telling the rider to try again (after reaching the customer). {note} is sent to
    the rider. Moves no money. To give up instead, cancel the order with POST /admin/orders/<id>/cancel,
    which closes the report and settles the order by fault."""
    note = re.sub(r"\s+", " ", str((request.get_json(silent=True) or {}).get("note") or "")).strip()[:200]
    if not note:
        return error(400, "Tell the rider what to do, for example \"Customer is coming down, wait 5 minutes\".")
    admin = current_user()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM delivery_problems WHERE id = %s FOR UPDATE", (problem_id,))
        if not row:
            return error(404, "Report not found.")
        if row["status"] != "open":
            return error(409, "This report is already answered.")
        tx.execute("""UPDATE delivery_problems SET status = 'resolved', resolved_by = %s, resolved_at = %s,
                      resolve_note = %s WHERE id = %s""", (admin["id"], utcnow(), note, problem_id))
        notify(tx, user_id=row["courier_id"], title=f"Try again · {row['order_id']}",
               body=f"J Eats support: {note}", href="/courier/navigate", type="delivery_problem_resolved")
        log_event(tx, "ok", f"Admin {admin['name']} told the rider to retry {row['order_id']}: {note}")
        out = problem_json(tx.query_one(_PROBLEM_SQL + " WHERE p.id = %s", (problem_id,)))
    return jsonify(out)


# ---------------------------------------------------------------- rider charges (charges.py)
def claim_json(row: dict, actions: list[dict] | None = None) -> dict:
    out = {
        "id": row["id"], "orderId": row["order_id"], "amount": money(row["amount"]), "status": row["status"],
        "note": row["note"], "courierId": row["courier_id"], "courierName": row.get("courier_name"),
        "customerId": row["customer_id"], "customerName": row.get("customer_name"),
        "customerBalance": money(row["customer_balance"]) if row.get("customer_balance") is not None else None,
        "createdAt": iso(row["created_at"]), "resolvedAt": iso(row["resolved_at"]), "resolveNote": row["resolve_note"],
        "origin": row.get("origin") or "unpaid_cash", "payer": row.get("payer_type") or "customer",
        "payerVendorId": row.get("payer_vendor_id"), "feeBasis": money(row["fee_basis"]) if row.get("fee_basis") is not None else None,
        "confirmedAt": iso(row.get("confirmed_at")), "settledVia": row.get("settled_via"),
        "settleReference": row.get("settle_reference"), "resolvedBy": row.get("resolved_by"),
    }
    if actions is not None:
        out["history"] = charges.actions_json(actions)
    return {k: v for k, v in out.items() if v is not None}


_CLAIM_SQL = """SELECT c.*, r.name AS courier_name, u.name AS customer_name, w.balance AS customer_balance
                  FROM rider_fee_claims c
                  LEFT JOIN users r ON r.id = c.courier_id
                  LEFT JOIN users u ON u.id = c.customer_id
                  LEFT JOIN wallets w ON w.user_id = c.customer_id"""


def _claims_out(rows: list[dict], q=query) -> list[dict]:
    hist: dict[str, list[dict]] = {}
    if rows and charges.ready():
        marks = ", ".join(["%s"] * len(rows))
        for a in q(f"SELECT * FROM rider_fee_claim_actions WHERE claim_id IN ({marks}) ORDER BY id",
                   tuple(r["id"] for r in rows)):
            hist.setdefault(a["claim_id"], []).append(a)
    return [claim_json(r, hist.get(r["id"], [])) for r in rows]


@bp.get("/admin/rider-fee-claims")
@require_role("admin")
def rider_fee_claims():
    status = request.args.get("status")
    if status in ("open", "approved", "rejected"):
        rows = query(_CLAIM_SQL + " WHERE c.status = %s ORDER BY c.created_at DESC", (status,))
    else:
        rows = query(_CLAIM_SQL + " ORDER BY c.status = 'open' DESC, c.created_at DESC")
    return jsonify(_claims_out(rows))


@bp.get("/admin/rider-compensations")
@require_role("admin")
def rider_compensations():
    """Every cancel that owed a rider compensation: order, cafeteria, rider, delivery fee, compensation (100%),
    who pays, whether the cafeteria was debited and the rider credited, reason, transaction reference, time."""
    rows = query("""SELECT s.order_id, s.fault, s.rider_fee, s.rider_paid, s.rider_payer, s.cancelled_role, s.created_at,
                           o.cancel_reason, o.delivery_fee, o.vendor_id, v.name AS vendor_name, s.rider_id,
                           r.name AS rider_name, c.id AS claim_id, c.status AS claim_status, c.settled_via,
                           c.settle_reference, c.resolved_at, c.payer_type
                      FROM cancellation_settlements s
                      JOIN orders o ON o.id = s.order_id
                      LEFT JOIN vendors v ON v.id = o.vendor_id
                      LEFT JOIN users r ON r.id = s.rider_id
                      LEFT JOIN rider_fee_claims c ON c.order_id = s.order_id
                     WHERE s.rider_fee > 0
                     ORDER BY s.created_at DESC LIMIT 500""") if charges.ready() else []
    out = []
    for r in rows:
        paid_now = finance.dec(r["rider_paid"]) > 0 and not r["claim_id"]
        settled = r["claim_status"] == "approved"
        credited = paid_now or settled
        cafeteria_debited = (paid_now and r["rider_payer"] == "cafeteria") or (settled and r["settled_via"] == "cafeteria")
        out.append({k: v for k, v in {
            "orderId": r["order_id"], "cafeteriaId": r["vendor_id"], "cafeteria": r["vendor_name"],
            "riderId": r["rider_id"], "rider": r["rider_name"], "deliveryFee": money(r["delivery_fee"]),
            "compensation": money(r["rider_fee"]), "payer": r["rider_payer"], "cancelledBy": r["cancelled_role"],
            "cafeteriaDebit": "debited" if cafeteria_debited else (
                "pending" if r["rider_payer"] == "cafeteria" and r["claim_status"] == "open" else
                "settled in cash" if settled and r["settled_via"] == "cash" and r["payer_type"] == "cafeteria" else
                "not charged"),
            "riderCredit": "credited" if credited else ("rejected" if r["claim_status"] == "rejected" else "pending"),
            "reason": r["cancel_reason"],
            "reference": f"cancel:{r['order_id']}" if paid_now else (f"rider-fee-claim:{r['order_id']}" if settled else None),
            "settleReference": r["settle_reference"], "claimId": r["claim_id"],
            "at": iso(r["created_at"]), "settledAt": iso(r["resolved_at"]) if settled else (iso(r["created_at"]) if paid_now else None),
        }.items() if v is not None})
    return jsonify(out)


@bp.get("/admin/rider-fee-claims/summary")
@require_role("admin")
def rider_fee_claims_summary():
    """Totals for the admin: cancellation charges and unpaid cash fees, outstanding, collected and rejected."""
    out = {}
    for origin in ("cancellation", "unpaid_cash"):
        rows = query("""SELECT status, (confirmed_at IS NOT NULL) AS confirmed, COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total
                          FROM rider_fee_claims WHERE origin = %s GROUP BY status, confirmed""", (origin,)) \
            if charges.ready() else []
        def pick(status, confirmed=None):  # noqa: E306
            sel = [r for r in rows if r["status"] == status and (confirmed is None or bool(r["confirmed"]) == confirmed)]
            return {"count": int(sum(r["n"] for r in sel)), "amount": money(sum(r["total"] for r in sel))}
        out[origin] = {"pendingReview": pick("open", False), "outstanding": pick("open", True),
                       "riderPaid": pick("approved"), "rejected": pick("rejected")}
    return jsonify(out)


def _open_claim(tx, claim_id: str):
    claim = tx.query_one("SELECT * FROM rider_fee_claims WHERE id = %s FOR UPDATE", (claim_id,))
    if not claim:
        return None, error(404, "Report not found.")
    if claim["status"] != "open":
        return None, error(409, f"This report was already {claim['status']}.")
    return claim, None


def _claim_out(tx, claim_id: str) -> dict:
    return _claims_out([tx.query_one(_CLAIM_SQL + " WHERE c.id = %s", (claim_id,))], tx.query)[0]


@bp.post("/admin/rider-fee-claims/<claim_id>/confirm")
@require_role("admin")
@require_recent_auth  # Campus Shield D-03: confirmed charges pause the customer's new orders
def confirm_rider_fee_claim(claim_id: str):
    """The admin confirms the customer owes this charge. New orders pause until it is settled."""
    admin = current_user()
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:300] or None
    with transaction() as tx:
        claim, refusal = _open_claim(tx, claim_id)
        if refusal:
            return refusal
        if claim.get("confirmed_at"):
            return error(409, "This charge is already confirmed.")
        charges.confirm(tx, claim, admin, note)
        log_event(tx, "warn", f"Admin {admin['name']} confirmed charge {claim_id}: {rs(claim['amount'])} "
                              f"for {claim['order_id']}")
        import security_audit
        security_audit.record(tx, action="rider_fee_claim.confirmed", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="rider_fee_claim",
                              target_id=claim_id, meta={"orderId": claim["order_id"]})
        out = _claim_out(tx, claim_id)
    return jsonify(out)


@bp.post("/admin/rider-fee-claims/<claim_id>/approve")
@require_role("admin")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def approve_rider_fee_claim(claim_id: str):
    """Record how the charge was collected and pay the rider, once (journal rider-fee-claim:<order>).

    via cash: the customer paid J Eats in cash (reference required). wallet: from money already in the
    customer's wallet, never more (409 otherwise; the wallet is never made negative). cafeteria: charged to the
    cafeteria's J Eats balance instead."""
    admin = current_user()
    body = request.get_json(silent=True) or {}
    via = str(body.get("via") or "wallet")
    reference = str(body.get("reference") or "").strip()[:80] or None
    note = str(body.get("note") or "").strip()[:300] or None
    if via not in charges.VIA:
        return error(400, "Say how it was collected: cash, wallet or cafeteria.")
    if via == "cash" and not reference:
        return error(400, "Enter the receipt number or reference for the cash payment.")
    try:
        with transaction() as tx:
            claim, refusal = _open_claim(tx, claim_id)
            if refusal:
                return refusal
            if via == "wallet" and claim.get("payer_type") == "cafeteria":
                return error(400, "The cafeteria owes this compensation: settle it from the cafeteria's balance or "
                                  "record its cash payment. The customer is never charged for it.")
            charges.collect(tx, claim, admin, via, reference, note)
            log_event(tx, "warn", f"Admin {admin['name']} settled charge {claim_id} via {via}: {rs(claim['amount'])} "
                                  f"for {claim['order_id']}")
            import security_audit
            security_audit.record(tx, action="rider_fee_claim.approved", outcome="success", actor_type="user",
                                  actor_id=admin["id"], actor_role="admin", target_type="rider_fee_claim",
                                  target_id=claim_id, meta={"orderId": claim["order_id"], "via": via})
            out = _claim_out(tx, claim_id)
    except InsufficientFunds:
        if via == "cafeteria":
            return error(409, "The cafeteria's J Eats balance doesn't cover this amount. Nothing moved; record a cash "
                              "payment from the cafeteria instead, or leave it outstanding.")
        return error(409, "The customer's wallet doesn't hold this amount. Record a cash payment instead, or leave "
                          "it outstanding.")
    return jsonify(out)


@bp.post("/admin/rider-fee-claims/<claim_id>/reject")
@require_role("admin")
@require_recent_auth  # Campus Shield D-03: closes an outstanding rider/customer liability
def reject_rider_fee_claim(claim_id: str):
    admin = current_user()
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:300]
    if not note:
        return error(400, "Say why the report is rejected.")
    with transaction() as tx:
        claim, refusal = _open_claim(tx, claim_id)
        if refusal:
            return refusal
        charges.reject(tx, claim, admin, note)
        notify(tx, user_id=claim["courier_id"], title=f"Fee report declined · {claim['order_id']}",
               body=f"J Eats admin: {note}", href="/courier/jobs", type="rider_fee_claim")
        notify(tx, user_id=claim["customer_id"], title=f"Charge closed · {claim['order_id']}",
               body="Nothing is owed and nothing was taken from your wallet.", href="/customer/orders",
               type="rider_fee_claim")
        log_event(tx, "info", f"Admin {admin['name']} rejected rider fee report {claim_id}: {note}")
        import security_audit
        security_audit.record(tx, action="rider_fee_claim.rejected", outcome="success", actor_type="user",
                              actor_id=admin["id"], actor_role="admin", target_type="rider_fee_claim",
                              target_id=claim_id, meta={"orderId": claim["order_id"]})
        out = _claim_out(tx, claim_id)
    return jsonify(out)


@bp.post("/admin/reset")
@require_role("admin")
def reset():
    return error(403, "Reset demo data only clears this browser's demo copy. It is turned off while the app uses MariaDB.")
