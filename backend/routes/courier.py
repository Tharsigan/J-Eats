"""Riders: delivery jobs, the Online switch, earnings and payout requests.

GET  /api/courier/jobs                 open jobs I haven't declined (when online) + my own jobs
GET  /api/courier/jobs/active          my accepted/picked job, or null
POST /api/courier/jobs/<id>/accept
POST /api/courier/jobs/<id>/decline
POST /api/courier/jobs/<id>/pickup     order -> out_for_delivery
POST /api/courier/jobs/<id>/complete   {code}  order -> delivered, payout to my wallet.
                                       `code` is the 4-digit handover code the customer shows.
GET  /api/courier/status               true/false
POST /api/courier/status               {online}
GET  /api/courier/stats                {today, todayCount, week, weekCount, balance, pendingPayout, deliveryRating, deliveryRatingCount, history}
POST /api/courier/withdraw             {amount?} ask for a payout (default: the whole balance)
                                       -> {id, amount, status: "pending"}. An admin approves it and the
                                       money leaves the wallet then (routes/finance.py).
GET  /api/courier/payouts              my payout requests, newest first

Accepting, declining and losing a job (background.py) each write a job_offers row,
which GET /api/courier/performance (routes/analytics.py) turns into an acceptance rate.
"""
import secrets
from datetime import datetime, time, timedelta, timezone

from flask import jsonify, request, Blueprint

from auth import current_user, require_role
from common import (
    error,
    has_column,
    local_now,
    lock_wallet,
    log_event,
    money,
    notify,
    notify_vendor,
    rs,
    settings,
    new_id,
    utcnow,
)
from db import query, query_one, transaction
from order_flow import change_status
from serializers import iso

from .customer import courier_rating
from .orders import actor_of, orders_json

bp = Blueprint("courier", __name__)

ACTIVE_JOB = ("accepted", "picked")
MAX_HANDOVER_ATTEMPTS = 5


def jobs_json(rows: list[dict], q=query) -> list[dict]:
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    marks = ", ".join(["%s"] * len(ids))
    declined: dict[str, list[str]] = {}
    for d in q(f"SELECT job_id, courier_id FROM job_declines WHERE job_id IN ({marks})", tuple(ids)):
        declined.setdefault(d["job_id"], []).append(d["courier_id"])
    order_ids = tuple({r["order_id"] for r in rows})
    omarks = ", ".join(["%s"] * len(order_ids))
    orders = {o["id"]: o for o in orders_json(q(f"SELECT * FROM orders WHERE id IN ({omarks})", order_ids), q)}
    out = []
    for r in rows:
        order = orders.get(r["order_id"])
        job = {
            "id": r["id"],
            "from": r["pickup_from"],
            "to": r["drop_to"],
            "payout": money(r["payout"]),
            "distanceM": r["distance_m"],
            "items": r["items"],
            "status": r["status"],
            "orderId": r["order_id"],
            "courierId": r["courier_id"],
            "declinedBy": declined.get(r["id"], []),
            "createdAt": iso(r["created_at"]),
            "completedAt": iso(r["completed_at"]),
            "customerName": order["customerName"] if order else None,
            "order": order,
        }
        out.append({k: v for k, v in job.items() if v is not None})
    return out


def _is_online(user_id: str, q=query_one) -> bool:
    if not has_column("users", "is_online"):
        return True
    row = q("SELECT is_online FROM users WHERE id = %s", (user_id,))
    return bool(row["is_online"]) if row else True


@bp.get("/courier/jobs")
@require_role("courier")
def list_jobs():
    me = current_user()["id"]
    rows = query(
        """SELECT * FROM courier_jobs j
           WHERE j.courier_id = %s
              OR (%s AND j.status = 'open'
                  AND NOT EXISTS (SELECT 1 FROM job_declines d WHERE d.job_id = j.id AND d.courier_id = %s))
           ORDER BY j.created_at DESC, j.id DESC""",
        (me, _is_online(me), me),
    )
    return jsonify(jobs_json(rows))


@bp.get("/courier/jobs/active")
@require_role("courier")
def active_job():
    rows = query(
        "SELECT * FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked') ORDER BY created_at LIMIT 1",
        (current_user()["id"],),
    )
    return jsonify(jobs_json(rows)[0] if rows else None)


def _job_out(tx, job_id: str) -> dict:
    # The plain job (no order) is what the mock returns from accept/pickup/complete.
    job = jobs_json(tx.query("SELECT * FROM courier_jobs WHERE id = %s", (job_id,)), tx.query)[0]
    job.pop("order", None)
    return job


@bp.post("/courier/jobs/<job_id>/accept")
@require_role("courier")
def accept_job(job_id: str):
    rider = current_user()
    with transaction() as tx:
        # Lock my own row first so two accepts from the same rider can't both pass the limit.
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (rider["id"],))
        if not _is_online(rider["id"], tx.query_one):
            return error(409, "Go online before accepting jobs.")
        active = tx.query_one(
            "SELECT COUNT(*) AS n FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked')", (rider["id"],)
        )["n"]
        if active >= settings(tx)["max_active_jobs_per_rider"]:
            return error(409, "Finish your active delivery before accepting another job.")
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (job_id,))
        if not job or job["status"] != "open":
            return error(409, "This job was already taken by another rider.")
        now = utcnow()
        tx.execute("UPDATE courier_jobs SET status = 'accepted', courier_id = %s, accepted_at = %s WHERE id = %s",
                   (rider["id"], now, job_id))
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'accepted', %s)",
                   (job_id, rider["id"], now))
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (job["order_id"],))
        if order:
            tx.execute("UPDATE orders SET courier_id = %s WHERE id = %s", (rider["id"], order["id"]))
            notify(tx, user_id=order["customer_id"], title=f"Rider assigned · {order['id']}",
                   body=f"{rider['name']} is heading to {job['pickup_from']}.", href=f"/customer/track?id={order['id']}", type="rider_assigned")
            notify_vendor(tx, order["vendor_id"], f"Rider for {order['id']}",
                          f"{rider['name']} accepted the delivery and is on the way.", "/cafeteria/orders", type="kitchen_rider")
        log_event(tx, "info", f"Rider {rider['name']} accepted {job_id} ({job['order_id']})")
        out = _job_out(tx, job_id)
    return jsonify(out)


@bp.post("/courier/jobs/<job_id>/decline")
@require_role("courier")
def decline_job(job_id: str):
    rider = current_user()
    with transaction() as tx:
        if not tx.query_one("SELECT id FROM courier_jobs WHERE id = %s", (job_id,)):
            return error(404, "Job not found.")
        first = not tx.query_one("SELECT 1 FROM job_declines WHERE job_id = %s AND courier_id = %s FOR UPDATE",
                                 (job_id, rider["id"]))
        tx.execute("INSERT IGNORE INTO job_declines (job_id, courier_id) VALUES (%s, %s)", (job_id, rider["id"]))
        if first:  # declining the same job twice counts once
            tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'declined', %s)",
                       (job_id, rider["id"], utcnow()))
        log_event(tx, "info", f"Rider {rider['name']} declined {job_id}")
    return jsonify(ok=True)


@bp.post("/courier/jobs/<job_id>/pickup")
@require_role("courier")
def pick_up(job_id: str):
    rider = current_user()
    with transaction() as tx:
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s AND courier_id = %s FOR UPDATE", (job_id, rider["id"]))
        if not job or job["status"] != "accepted":
            return error(409, "Accept the job before picking it up.")
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (job["order_id"],))
        if order:
            change_status(tx, order, "out_for_delivery", actor_of(rider),
                          denied="Wait for the kitchen to mark the order ready.")
            notify(tx, user_id=order["customer_id"], title=f"On the way · {order['id']}",
                   body=f"{rider['name']} collected your food from {job['pickup_from']}.", href=f"/customer/track?id={order['id']}", type="order_on_the_way")
        log_event(tx, "info", f"Order {job['order_id']} collected by {rider['name']}")
        out = _job_out(tx, job_id)
    return jsonify(out)


def _check_handover(tx, job: dict, order: dict, code: str, rider: dict):
    """None when the code matches, else (status, message). Wrong codes are counted."""
    if job["handover_attempts"] >= MAX_HANDOVER_ATTEMPTS:
        return 429, "Too many wrong codes. Contact J Eats support to finish this delivery."
    if not code:
        return 400, "Enter the 4-digit handover code the customer shows you."
    if secrets.compare_digest(code, order["handover_code"]):
        return None
    tx.execute("UPDATE courier_jobs SET handover_attempts = handover_attempts + 1 WHERE id = %s", (job["id"],))
    log_event(tx, "warn", f"Wrong handover code for {order['id']} from {rider['name']}")
    left = MAX_HANDOVER_ATTEMPTS - job["handover_attempts"] - 1
    if left <= 0:
        notify(tx, role="admin", title=f"Handover locked · {order['id']}",
               body=f"{rider['name']} entered {MAX_HANDOVER_ATTEMPTS} wrong codes. Check with the customer.",
               href="/admin", type="handover_locked")
        return 429, "Too many wrong codes. Contact J Eats support to finish this delivery."
    return 400, f"That handover code is wrong. {left} {'try' if left == 1 else 'tries'} left."


@bp.post("/courier/jobs/<job_id>/complete")
@require_role("courier")
def complete(job_id: str):
    rider = current_user()
    code = str((request.get_json(silent=True) or {}).get("code") or "").strip()
    with transaction() as tx:
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s AND courier_id = %s FOR UPDATE", (job_id, rider["id"]))
        if not job or job["status"] != "picked":
            return error(409, "Pick up the order before marking it delivered.")
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (job["order_id"],))
        refusal = _check_handover(tx, job, order, code, rider) if order and order["handover_code"] else None
        if refusal is None and order:
            change_status(tx, order, "delivered", actor_of(rider))
            notify(tx, user_id=order["customer_id"], title=f"Delivered · {order['id']}",
                   body="Enjoy your meal! Tap to rate your food.", href="/customer/profile", type="order_delivered")
            notify_vendor(tx, order["vendor_id"], f"Delivered · {order['id']}", f"{rider['name']} completed the drop-off.",
                          "/cafeteria/orders", type="kitchen_delivered")
            log_event(tx, "ok", f"Order {job['order_id']} delivered by {rider['name']} · payout {rs(job['payout'])}")
        out = _job_out(tx, job_id) if refusal is None else None
    # A wrong code is refused only after the transaction commits, so the attempt is counted.
    if refusal is not None:
        return error(*refusal)
    return jsonify(out)


@bp.get("/courier/status")
@require_role("courier")
def get_status():
    return jsonify(_is_online(current_user()["id"]))


@bp.post("/courier/status")
@require_role("courier")
def set_status():
    if not has_column("users", "is_online"):
        return error(503, "Run database/migrations/001_menu_tags_featured_rider_online.sql to save the Online switch.")
    online = bool((request.get_json(silent=True) or {}).get("online"))
    rider = current_user()
    with transaction() as tx:
        tx.execute("UPDATE users SET is_online = %s WHERE id = %s", (online, rider["id"]))
        log_event(tx, "info", f"Rider {rider['name']} is {'online' if online else 'offline'}")
    return jsonify(online)


def _local_midnight_utc(days_back: int = 0) -> datetime:
    now = local_now()
    start = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo) - timedelta(days=days_back)
    return start.astimezone(timezone.utc).replace(tzinfo=None)


@bp.get("/courier/stats")
@require_role("courier")
def stats():
    me = current_user()["id"]
    today_start, week_start = _local_midnight_utc(), _local_midnight_utc(6)
    done = query_one(
        """SELECT COALESCE(SUM(CASE WHEN completed_at >= %s THEN payout END), 0) AS today,
                  COUNT(CASE WHEN completed_at >= %s THEN 1 END) AS today_n,
                  COALESCE(SUM(payout), 0) AS week, COUNT(*) AS week_n
           FROM courier_jobs WHERE courier_id = %s AND status = 'delivered' AND completed_at >= %s""",
        (today_start, today_start, me, week_start),
    )
    wallet = query_one("SELECT balance FROM wallets WHERE user_id = %s", (me,))
    pending = query_one("SELECT COALESCE(SUM(amount), 0) AS n FROM payout_requests WHERE courier_id = %s AND status = 'pending'",
                        (me,))["n"]
    history = jobs_json(query(
        """SELECT * FROM courier_jobs j
           WHERE j.courier_id = %s OR EXISTS (SELECT 1 FROM job_declines d WHERE d.job_id = j.id AND d.courier_id = %s)
           ORDER BY COALESCE(j.completed_at, j.created_at) DESC, j.id DESC""",
        (me, me),
    ))
    return jsonify(
        today=money(done["today"]),
        todayCount=int(done["today_n"]),
        week=money(done["week"]),
        weekCount=int(done["week_n"]),
        balance=money(wallet["balance"]) if wallet else 0,
        pendingPayout=money(pending),
        **courier_rating(query, me),
        history=history,
    )


def payout_json(row: dict) -> dict:
    out = {
        "id": row["id"],
        "courierId": row["courier_id"],
        "courierName": row.get("courier_name"),
        "amount": money(row["amount"]),
        "status": row["status"],
        "bankReference": row["bank_reference"],
        "rejectReason": row["reject_reason"],
        "requestedAt": iso(row["requested_at"]),
        "decidedAt": iso(row["decided_at"]),
    }
    return {k: v for k, v in out.items() if v is not None}


@bp.post("/courier/withdraw")
@require_role("courier")
def withdraw():
    """Ask for a payout. Nothing leaves the wallet until an admin approves it."""
    rider = current_user()
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        balance = float(lock_wallet(tx, rider["id"])["balance"])  # the lock keeps two requests from racing
        if tx.query_one("SELECT 1 FROM payout_requests WHERE courier_id = %s AND status = 'pending'", (rider["id"],)):
            return error(409, "You already have a payout request waiting for approval.")
        amount = balance
        if body.get("amount") not in (None, ""):
            try:
                amount = round(float(body["amount"]), 2)
            except (TypeError, ValueError):
                return error(400, "Enter the amount to withdraw.")
        if balance <= 0:
            return error(400, "No earnings available to withdraw.")
        if not (0 < amount <= balance) or amount != amount:
            return error(400, f"You can withdraw up to {rs(balance)}.")
        pid = new_id("po")
        tx.execute(
            "INSERT INTO payout_requests (id, courier_id, amount, status, requested_at) VALUES (%s, %s, %s, 'pending', %s)",
            (pid, rider["id"], amount, utcnow()),
        )
        notify(tx, role="admin", title="Rider payout request", body=f"{rider['name']} asked for {rs(amount)}.",
               href="/admin/ledger", type="payout_request")
        log_event(tx, "info", f"Rider {rider['name']} asked for a payout of {rs(amount)} ({pid})")
    return jsonify(id=pid, amount=money(amount), status="pending")


@bp.get("/courier/payouts")
@require_role("courier")
def my_payouts():
    rows = query("SELECT * FROM payout_requests WHERE courier_id = %s ORDER BY seq DESC",
                 (current_user()["id"],))
    return jsonify([payout_json(r) for r in rows])
