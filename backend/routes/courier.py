"""Riders: delivery jobs, the Online switch, earnings and payout requests.

GET  /api/courier/jobs                 open jobs I haven't declined (when online) + my own jobs
GET  /api/courier/jobs/active          my first accepted/picked job, or null (kept for older screens)
GET  /api/courier/deliveries           all my live deliveries at once: count, capacity, batches and the
                                       recommended order of stops with times (RiderDeliveries)
POST /api/courier/jobs/<id>/accept     409 phone_required until I've saved a valid mobile number
POST /api/courier/jobs/<id>/decline
POST /api/courier/jobs/<id>/release    I can't do it after all (accepted, not picked up): back to other riders
POST /api/courier/jobs/<id>/pickup     {pickupToken?} order -> out_for_delivery. When I hold two or more
                                       orders from the same counter, the counter number on the bag must
                                       be entered, so the right bag goes with the right order.
POST /api/courier/jobs/<id>/complete   {code}  order -> delivered, payout to my wallet.
                                       `code` is the 4-digit handover code the customer shows.
GET  /api/courier/status               true/false
POST /api/courier/status               {online}
GET  /api/courier/stats                {today, todayCount, week, weekCount, balance, pendingPayout, deliveryRating, deliveryRatingCount, history}
POST /api/courier/withdraw             {amount?} ask for a payout (default: the whole balance)
                                       -> {id, amount, status: "pending"}. An admin approves it and the
                                       money leaves the wallet then (routes/finance.py).
GET  /api/courier/payouts              my payout requests, newest first
POST /api/courier/jobs/<id>/fee-claim  {note?} the customer didn't pay my cash fee (within 24 hours of
                                       delivery). A J Eats admin decides (routes/admin_ops.py).
POST /api/courier/jobs/<id>/problem    {reason, note?} I can't complete this delivery (reason: no_answer,
                                       address, refused or other). Moves no money: a J Eats admin answers
                                       (tell me to retry, or cancel the order with the usual rules).

Accepting, declining and losing a job (background.py) each write a job_offers row,
which GET /api/courier/performance (routes/analytics.py) turns into an acceptance rate.
"""
import re
import secrets
from datetime import datetime, time, timedelta, timezone

from flask import jsonify, request, Blueprint

from auth import current_user, require_role
from sessions import require_recent_auth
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
import batching
import dispatch
import charges
import finance
import phone as phones
import rider_fee
from db import query, query_one, transaction
from order_flow import change_status
from serializers import iso

from courier_views import courier_stats, jobs_json, payout_json
from order_views import courier_rating

from .orders import actor_of

bp = Blueprint("courier", __name__)

ACTIVE_JOB = ("accepted", "picked")
MAX_HANDOVER_ATTEMPTS = 5


def _is_online(user_id: str, q=query_one) -> bool:
    if not has_column("users", "is_online"):
        return True
    row = q("SELECT is_online FROM users WHERE id = %s", (user_id,))
    return bool(row["is_online"]) if row else True


def _lock_job_and_order(tx, job_id: str, courier_id: str | None = None):
    """Lock the job's order, then the job: the same order a cancel uses (orders -> courier_jobs),
    so a rider and a kitchen acting at once wait for each other instead of deadlocking."""
    peek = tx.query_one("SELECT order_id FROM courier_jobs WHERE id = %s", (job_id,))
    order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (peek["order_id"],)) if peek else None
    sql = "SELECT * FROM courier_jobs WHERE id = %s" + (" AND courier_id = %s" if courier_id else "") + " FOR UPDATE"
    job = tx.query_one(sql, (job_id, courier_id) if courier_id else (job_id,))
    return job, order


@bp.get("/courier/jobs")
@require_role("courier")
def list_jobs():
    me = current_user()["id"]
    offers = dispatch.ready_for_auto()
    if offers:
        dispatch.expire_offers(transaction, utcnow())  # an unanswered request moves on before anyone looks
    # A job offered to one rider (automatic assignment) is shown only to that rider until the offer ends.
    reserved = ("AND (j.offered_to IS NULL OR j.offered_to = %s OR j.offer_expires_at <= %s)" if offers else "")
    rows = query(
        f"""SELECT * FROM courier_jobs j
           WHERE j.courier_id = %s
              OR (%s AND j.status = 'open'
                  AND NOT EXISTS (SELECT 1 FROM job_declines d WHERE d.job_id = j.id AND d.courier_id = %s)
                  {reserved})
           ORDER BY j.created_at DESC, j.id DESC""",
        (me, _is_online(me), me, *((me, utcnow()) if offers else ())),
    )
    out = [_board_view(j, me) for j in jobs_json(rows)]
    # How an open job fits what I already hold: the same canteen, a nearby one, or elsewhere.
    mine = [r for r in rows if r["courier_id"] == me and r["status"] in ACTIVE_JOB]
    if mine and any(j["status"] == "open" for j in out):
        my_vendors = {o["vendor_id"] for o in query(
            f"SELECT vendor_id FROM orders WHERE id IN ({', '.join(['%s'] * len(mine))})", tuple(r["order_id"] for r in mine))}
        open_ids = [j["orderId"] for j in out if j["status"] == "open" and j.get("orderId")]
        vendors = {o["id"]: o["vendor_id"] for o in query(
            f"SELECT id, vendor_id FROM orders WHERE id IN ({', '.join(['%s'] * len(open_ids))})", tuple(open_ids))} if open_ids else {}
        points = {v: batching.pickup_point(query_one, v) for v in set(vendors.values()) | my_vendors}
        for j in out:
            v = vendors.get(j.get("orderId"))
            if j["status"] != "open" or not v:
                continue
            if v in my_vendors:
                j["batchHint"] = "same_pickup"
            elif points.get(v) and any(points.get(m) and batching._haversine(points[v], points[m]) <= batching.BATCH_PICKUP_RADIUS_M
                                       for m in my_vendors):
                j["batchHint"] = "nearby_pickup"
            else:
                j["batchHint"] = "elsewhere"
    return jsonify(out)


# An open job on the board is a preview: riders who haven't accepted it don't see who
# ordered it, the customer's notes or payment references (they see food, places and fee).
_PRIVATE_ORDER_KEYS = ("customerId", "customerName", "notes", "paymentRef", "pickupToken", "promoCode",
                       "handoverCode", "timeline", "refunds", "counterPayment", "cancelQuote", "dropoff")


def _board_view(job: dict, me: str) -> dict:
    if job.get("courierId") == me:
        return job
    if job.get("offeredTo") != me:  # whom a job is offered to is nobody else's business
        job = {k: v for k, v in job.items() if k not in ("offeredTo", "offerExpiresAt")}
    job = {k: v for k, v in job.items() if k != "customerName"}
    if job.get("order"):
        order = {k: v for k, v in job["order"].items() if k not in _PRIVATE_ORDER_KEYS}
        order["lines"] = [{k: v for k, v in line.items() if k != "notes"} for line in order.get("lines", [])]
        job["order"] = order
    return job


@bp.get("/courier/jobs/active")
@require_role("courier")
def active_job():
    rows = query(
        "SELECT * FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked') ORDER BY created_at LIMIT 1",
        (current_user()["id"],),
    )
    return jsonify(jobs_json(rows)[0] if rows else None)


@bp.get("/courier/deliveries")
@require_role("courier")
def my_deliveries():
    """Every live delivery I hold, grouped into batches, with the recommended order of stops."""
    me = current_user()["id"]
    now = utcnow()
    cfg = settings()
    cap = batching.capacity(cfg)
    with transaction() as tx:
        jobs = batching.active_jobs(tx.query, me)
        rows = tx.query(
            "SELECT * FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked') ORDER BY accepted_at, created_at, id",
            (me,)) if jobs else []
        views = {j["id"]: j for j in jobs_json(rows, tx.query)} if rows else {}
        mode = (tx.query_one("SELECT vehicle_mode FROM users WHERE id = %s", (me,)) or {}).get("vehicle_mode") \
            if has_column("users", "vehicle_mode") else None
        start = batching.rider_start(tx.query, me, jobs)
        target = int(cfg.get("delivery_target_minutes") or 30)
        p = batching.plan(tx.query, me, now, jobs=jobs, mode=mode, start=start, target_minutes=target,
                          previous=batching.stored_plan(tx, me))
        if p["changed"] or not jobs:
            batching.save_plan(tx, me, p["keys"], now)
        groups = batching.batches(tx.query, jobs)
    info = p.get("info", {})
    deliveries = []
    for j in jobs:
        v = views.get(j["id"])
        if not v:
            continue
        drop = next((s for s in p["stops"] if s["kind"] == "dropoff" and s.get("jobId") == j["id"]), None)
        pick = next((s for s in p["stops"] if s["kind"] == "pickup" and j["id"] in s.get("jobIds", [])), None)
        same_counter = sum(1 for x in jobs if x["vendor_id"] == j["vendor_id"] and x["status"] == "accepted")
        deliveries.append({
            **v,
            "batchId": next((g["id"] for g in groups if j["id"] in g["jobIds"]), None),
            "readyAt": iso(info.get(j["id"], {}).get("ready")),
            "dueAt": iso(info.get(j["id"], {}).get("due")),
            "pickupEta": iso(pick["arriveAt"]) if pick else None,
            "dropoffEta": iso(drop["arriveAt"]) if drop else None,
            "stopSeq": drop["seq"] if drop else None,
            "late": bool(drop and drop.get("late")),
            # The counter number must be typed at pickup when several bags come from one counter.
            "pickupCheck": j["status"] == "accepted" and same_counter > 1,
        })
    deliveries.sort(key=lambda d: (d["stopSeq"] or 99, d["id"]))
    return jsonify(
        active=len(deliveries), capacity=cap, remaining=max(0, cap - len(deliveries)),
        deliveries=deliveries, batches=groups, route=batching.iso_plan(p),
        routeApproximate=True, routeChanged=bool(p["changed"] and len(p["keys"]) > 1),
        serverTime=iso(now),
    )


def _job_out(tx, job_id: str) -> dict:
    # The plain job (no order) is what the mock returns from accept/pickup/complete.
    job = jobs_json(tx.query("SELECT * FROM courier_jobs WHERE id = %s", (job_id,)), tx.query)[0]
    job.pop("order", None)
    return job


@bp.post("/courier/jobs/<job_id>/accept")
@require_role("courier")
def accept_job(job_id: str):
    rider = current_user()
    import security
    blocked = security.consume(
        ("job_accept_user", rider["id"]),
        message="Too many job accepts. Slow down a little.",
        actor_id=rider["id"], actor_role="courier", target_type="courier_job", target_id=job_id,
    )
    if blocked:
        return blocked
    with transaction() as tx:
        # Lock my own row first so two accepts from the same rider can't both pass the limit.
        tx.query_one("SELECT id FROM users WHERE id = %s FOR UPDATE", (rider["id"],))
        if not _is_online(rider["id"], tx.query_one):
            return error(409, "Go online before accepting jobs.")
        cfg = settings(tx)
        # Counted under the lock on my own row, so two accepts at once can't both slip under the limit.
        active = tx.query_one(
            "SELECT COUNT(*) AS n FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked')", (rider["id"],)
        )["n"]
        cap = batching.capacity(cfg)
        if active >= cap:
            if cap == 1:
                return error(409, "Finish your active delivery before accepting another job.")
            return jsonify(error=f"You already have {active} of {cap} deliveries. Finish one before accepting another.",
                           code="capacity_full"), 409
        if cfg.get("require_rider_phone") and not phones.is_valid(tx.query_one(
                "SELECT phone FROM users WHERE id = %s", (rider["id"],))["phone"]):
            return jsonify(error="Add your mobile number in your profile before accepting deliveries, so the "
                                 "customer and J Eats can reach you.", code="phone_required"), 409
        job, order = _lock_job_and_order(tx, job_id)
        if not job or job["status"] != "open":
            return error(409, "This job was already taken by another rider.")
        now = utcnow()
        if (job.get("offered_to") and job["offered_to"] != rider["id"] and job.get("offer_expires_at")
                and job["offer_expires_at"] > now):
            return error(409, "This job is being offered to another rider right now.")
        tx.execute("UPDATE courier_jobs SET status = 'accepted', courier_id = %s, accepted_at = %s WHERE id = %s",
                   (rider["id"], now, job_id))
        if dispatch.ready_for_auto():
            tx.execute("UPDATE courier_jobs SET offered_to = NULL, offer_expires_at = NULL WHERE id = %s", (job_id,))
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'accepted', %s)",
                   (job_id, rider["id"], now))
        if order:
            tx.execute("UPDATE orders SET courier_id = %s WHERE id = %s", (rider["id"], order["id"]))
            notify(tx, user_id=order["customer_id"], title=f"Rider assigned · {order['id']}",
                   body=f"{rider['name']} is heading to {job['pickup_from']}.", href=f"/customer/track?id={order['id']}", type="rider_assigned")
            notify_vendor(tx, order["vendor_id"], f"Rider for {order['id']}",
                          f"{rider['name']} accepted the delivery and is on the way.", "/cafeteria/orders", type="kitchen_rider")
        log_event(tx, "info", f"Rider {rider['name']} accepted {job_id} ({job['order_id']})")
        out = _job_out(tx, job_id)
    return jsonify(out)


@bp.post("/courier/jobs/<job_id>/release")
@require_role("courier")
def release_job(job_id: str):
    """I can't do this delivery after all (before pickup only). It goes back to the other riders."""
    rider = current_user()
    with transaction() as tx:
        job, order = _lock_job_and_order(tx, job_id, rider["id"])
        if not job or job["status"] not in ACTIVE_JOB:
            return error(404, "This delivery isn't yours right now.")
        if job["status"] != "accepted":
            return error(409, "You've already collected this order. Deliver it, or report a problem from the job.")
        dispatch.release(tx, order, job, utcnow(), by_rider=True)
    return jsonify(ok=True)


@bp.post("/courier/jobs/<job_id>/decline")
@require_role("courier")
def decline_job(job_id: str):
    rider = current_user()
    with transaction() as tx:
        job, order = _lock_job_and_order(tx, job_id)
        if not job:
            return error(404, "Job not found.")
        first = not tx.query_one("SELECT 1 FROM job_declines WHERE job_id = %s AND courier_id = %s FOR UPDATE",
                                 (job_id, rider["id"]))
        tx.execute("INSERT IGNORE INTO job_declines (job_id, courier_id) VALUES (%s, %s)", (job_id, rider["id"]))
        if first:  # declining the same job twice counts once
            tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'declined', %s)",
                       (job_id, rider["id"], utcnow()))
        log_event(tx, "info", f"Rider {rider['name']} declined {job_id}")
        if job["status"] == "open" and job.get("offered_to") == rider["id"]:
            # A delivery request for me: it goes straight to the next nearest rider.
            dispatch.pass_on(tx, order, job, utcnow(), None)  # the decline is logged above
    return jsonify(ok=True)


@bp.post("/courier/jobs/<job_id>/pickup")
@require_role("courier")
def pick_up(job_id: str):
    rider = current_user()
    with transaction() as tx:
        job, order = _lock_job_and_order(tx, job_id, rider["id"])
        if not job or job["status"] != "accepted":
            return error(409, "Accept the job before picking it up.")
        if order and order.get("pickup_token") is not None:
            # Several bags from one counter: the counter number on the bag must match this order.
            same_counter = tx.query_one(
                """SELECT COUNT(*) AS n FROM courier_jobs j JOIN orders o ON o.id = j.order_id
                   WHERE j.courier_id = %s AND j.status = 'accepted' AND o.vendor_id = %s""",
                (rider["id"], order["vendor_id"]))["n"]
            if same_counter > 1:
                given = str((request.get_json(silent=True) or {}).get("pickupToken") or "").strip().lstrip("#")
                if not given:
                    return jsonify(error=f"You're collecting {same_counter} orders here. Enter the counter number on "
                                         f"the bag for {order['id']}.", code="pickup_token_required"), 400
                if given != str(order["pickup_token"]):
                    log_event(tx, "warn", f"Rider {rider['name']} entered the wrong counter number for {order['id']}")
                    return jsonify(error=f"That counter number isn't {order['id']}'s. Check the bag and try again.",
                                   code="pickup_token_wrong"), 400
        if order:
            change_status(tx, order, "out_for_delivery", actor_of(rider),
                          denied="Wait for the kitchen to mark the order ready.")
            notify(tx, user_id=order["customer_id"], title=f"On the way · {order['id']}",
                   body=f"{rider['name']} collected your food from {job['pickup_from']}.", href=f"/customer/track?id={order['id']}", type="order_on_the_way")
        log_event(tx, "info", f"Order {job['order_id']} collected by {rider['name']}")
        out = _job_out(tx, job_id)
    return jsonify(out)


_HANDOVER_PIN = re.compile(r"[0-9]{4}")  # ASCII digits only; do not use \d (Unicode digits)


def _fail_handover(tx, job: dict, order: dict, rider: dict, *, reason_code: str, message: str):
    """Count one failed attempt and return (status, message). Never raises."""
    import security_audit

    tx.execute("UPDATE courier_jobs SET handover_attempts = handover_attempts + 1 WHERE id = %s", (job["id"],))
    log_event(tx, "warn", f"Wrong handover code for {order['id']} from {rider['name']}")
    attempts = int(job["handover_attempts"]) + 1
    left = MAX_HANDOVER_ATTEMPTS - attempts
    security_audit.record(tx, action="handover.failed", outcome="failure", actor_type="user",
                          actor_id=rider["id"], actor_role="courier", target_type="order",
                          target_id=order["id"], reason_code=reason_code,
                          meta={"attempts": attempts})
    if left <= 0:
        notify(tx, role="admin", title=f"Handover locked · {order['id']}",
               body=f"{rider['name']} entered {MAX_HANDOVER_ATTEMPTS} wrong codes. Check with the customer.",
               href="/admin", type="handover_locked")
        security_audit.record(tx, action="handover.locked", outcome="denied", actor_type="user",
                              actor_id=rider["id"], actor_role="courier", target_type="order",
                              target_id=order["id"], reason_code="handover_locked",
                              meta={"attempts": attempts})
        return 429, "Too many wrong codes. Contact J Eats support to finish this delivery."
    if reason_code == "invalid_handover_format":
        return 400, message
    return 400, f"That handover code is wrong. {left} {'try' if left == 1 else 'tries'} left."


def _check_handover(tx, job: dict, order: dict, code: str, rider: dict):
    """None when the code matches, else (status, message). Every failed try is counted.

    Campus Shield D-01: only ASCII [0-9]{4} is compared. Malformed input (empty, wrong length,
    Unicode digits, emoji) never reaches secrets.compare_digest, never raises, and still
    increments handover_attempts toward the five-try lockout.
    """
    if job["handover_attempts"] >= MAX_HANDOVER_ATTEMPTS:
        return 429, "Too many wrong codes. Contact J Eats support to finish this delivery."
    if not code or not _HANDOVER_PIN.fullmatch(code):
        return _fail_handover(
            tx, job, order, rider, reason_code="invalid_handover_format",
            message="Enter the 4-digit handover code the customer shows you.",
        )
    # Both sides are 4 ASCII digits (generated codes are too); compare_digest stays constant-time.
    if secrets.compare_digest(code, order["handover_code"] or ""):
        return None
    return _fail_handover(tx, job, order, rider, reason_code="invalid_handover_code",
                          message="")


@bp.post("/courier/jobs/<job_id>/complete")
@require_role("courier")
def complete(job_id: str):
    rider = current_user()
    code = str((request.get_json(silent=True) or {}).get("code") or "").strip()
    with transaction() as tx:
        job, order = _lock_job_and_order(tx, job_id, rider["id"])
        if not job or job["status"] != "picked":
            return error(409, "Pick up the order before marking it delivered.")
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
        if not online and dispatch.ready_for_auto():
            # Offline: my location is forgotten and any delivery request moves to the next rider.
            tx.execute("DELETE FROM rider_presence WHERE courier_id = %s", (rider["id"],))
            dispatch.withdraw_offers_of(tx, rider["id"], utcnow())
        log_event(tx, "info", f"Rider {rider['name']} is {'online' if online else 'offline'}")
    return jsonify(online)


@bp.get("/courier/stats")
@require_role("courier")
def stats():
    me = current_user()["id"]
    history = jobs_json(query(
        """SELECT * FROM courier_jobs j
           WHERE j.courier_id = %s OR EXISTS (SELECT 1 FROM job_declines d WHERE d.job_id = j.id AND d.courier_id = %s)
           ORDER BY COALESCE(j.completed_at, j.created_at) DESC, j.id DESC""",
        (me, me),
    ))
    return jsonify(**courier_stats(me), **courier_rating(query, me), history=history)


@bp.post("/courier/withdraw")
@require_role("courier")
@require_recent_auth  # Campus Shield: password again for this sensitive action
def withdraw():
    """Ask for a payout. Nothing leaves the wallet until an admin approves it."""
    rider = current_user()
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        balance = finance.dec(lock_wallet(tx, rider["id"])["balance"])  # the lock keeps two requests from racing
        if tx.query_one("SELECT 1 FROM payout_requests WHERE courier_id = %s AND status = 'pending'", (rider["id"],)):
            return error(409, "You already have a payout request waiting for approval.")
        amount = balance
        if body.get("amount") not in (None, ""):
            amount = finance.parse_amount(body["amount"])
            if amount is None:
                return error(400, "Enter the amount to withdraw, in rupees and cents (at most 2 decimals).")
        if balance <= 0:
            return error(400, "No earnings available to withdraw.")
        if not (0 < amount <= balance):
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


@bp.post("/courier/jobs/<job_id>/fee-claim")
@require_role("courier")
def fee_claim(job_id: str):
    """The customer didn't pay the rider's cash fee: an outstanding charge J Eats collects (charges.py)."""
    rider = current_user()
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()[:300] or None
    with transaction() as tx:
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s AND courier_id = %s FOR UPDATE", (job_id, rider["id"]))
        if not job or job["status"] != "delivered":
            return error(409, "You can report an unpaid fee only for a job you delivered.")
        order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],))
        if not order or not finance.is_v2(order) or finance.dec(order["delivery_fee"]) <= 0:
            return error(409, "This delivery has no cash fee to report.")
        if job["completed_at"] and utcnow() > job["completed_at"] + rider_fee.CLAIM_WINDOW:
            return error(409, "Unpaid fees must be reported within 24 hours of delivery.")
        if tx.query_one("SELECT 1 FROM rider_fee_claims WHERE order_id = %s", (order["id"],)):
            return error(409, "You have already reported this delivery.")
        cid = charges.open_charge(tx, order, rider["id"], finance.dec(order["delivery_fee"]), origin="unpaid_cash",
                                  note=note or "The customer didn't pay the cash fee at the door.")
        fee = rs(order["delivery_fee"])
        notify(tx, role="admin", title="Rider fee not paid",
               body=f"{rider['name']} says the customer of {order['id']} didn't pay the {fee} cash fee.",
               href="/admin/rider-fees", type="rider_fee_claim")
        notify(tx, user_id=order["customer_id"], title=f"Rider fee for {order['id']}",
               body=f"Your rider reported that the {fee} delivery fee wasn't paid in cash. A J Eats admin will "
                    "review it and contact you to settle it. Nothing is taken from your wallet automatically.",
               href="/customer/orders", type="rider_fee_claim")
        log_event(tx, "warn", f"Rider {rider['name']} reported an unpaid {fee} fee on {order['id']} ({cid})")
        out = _job_out(tx, job_id)
    return jsonify(out), 201


PROBLEM_REASONS = {
    "no_answer": "the customer isn't answering",
    "address": "the address is wrong or can't be reached",
    "refused": "the customer refused the order",
    "other": "another problem",
}


@bp.post("/courier/jobs/<job_id>/problem")
@require_role("courier")
def report_problem(job_id: str):
    """The rider can't complete a delivery they picked up. Records the report and tells the admins and
    the customer. No money moves and the job stays picked: an admin tells the rider to retry, or cancels
    the order through the existing admin cancel (which settles it by fault). Plan revision 4, A2."""
    rider = current_user()
    body = request.get_json(silent=True) or {}
    reason = body.get("reason")
    if reason not in PROBLEM_REASONS:
        return error(400, "Choose what went wrong: no answer, address, refused or other.")
    note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()[:200] or None
    if reason == "other" and not note:
        return error(400, "Say briefly what went wrong.")
    if not has_column("delivery_problems", "reason"):
        return error(409, "Delivery problem reports need migration 017.")
    with transaction() as tx:
        job, order = _lock_job_and_order(tx, job_id, rider["id"])
        if not job or job["status"] != "picked" or not order:
            return error(409, "You can report a problem only for a delivery you have picked up.")
        if tx.query_one("SELECT 1 FROM delivery_problems WHERE job_id = %s AND status = 'open'", (job_id,)):
            return error(409, "You have already reported this delivery. A J Eats admin will get back to you.")
        pid = new_id("dp")
        tx.execute(
            """INSERT INTO delivery_problems (id, order_id, job_id, courier_id, reason, note, status, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, 'open', %s)""",
            (pid, order["id"], job_id, rider["id"], reason, note, utcnow()),
        )
        what = PROBLEM_REASONS[reason]
        notify(tx, role="admin", title=f"Delivery problem · {order['id']}",
               body=f"{rider['name']} reports {what}{f': {note}' if note else ''}. Tell the rider to retry, or cancel "
                    "the order.", href="/admin/delivery-problems", type="delivery_problem_report")
        notify(tx, user_id=order["customer_id"], title=f"Your rider needs you · {order['id']}",
               body=f"{rider['name']} can't complete your delivery: {what}. Please be at {order['destination']} "
                    "and keep your phone on.", href=f"/customer/track?id={order['id']}", type="delivery_problem")
        log_event(tx, "warn", f"Rider {rider['name']} reported a delivery problem on {order['id']}: {reason} ({pid})")
        out = _job_out(tx, job_id)
    return jsonify(out), 201


# ---------------------------------------------------------------- location while waiting for jobs
@bp.post("/courier/presence")
@require_role("courier")
def post_presence():
    """{lat, lng, accuracy, t?} my latest position while online, so the nearest rider gets new jobs first.

    Only the latest fix is kept (no history); it is used only to choose riders and is never shown to
    customers or cafeterias. Positions outside the campus, too inaccurate or sent while offline are
    not stored. -> {used, reason?}"""
    import campus_geo
    import tracking
    from geo import valid_lat_lng
    from .tracking import _limited

    rider = current_user()
    limited = _limited(f"presence:{rider['id']}", 12, 60)
    if limited:
        return limited
    if not dispatch.ready_for_auto():
        return jsonify(used=False, reason="not_available")
    body = request.get_json(silent=True) or {}
    if body.get("simulated") or body.get("source") == "simulated":
        # The browser demo's simulated GPS never counts as a real position.
        return error(400, "Simulated positions are never accepted.")
    lat, lng = body.get("lat"), body.get("lng")
    if not valid_lat_lng(lat, lng):
        return error(400, "A valid latitude and longitude are required.")
    try:
        acc = float(body.get("accuracy"))
    except (TypeError, ValueError):
        return error(400, "accuracy (metres) is required.")
    if not 0 <= acc <= 5000:
        return error(400, "accuracy must be between 0 and 5000 metres.")
    fix_at = None
    try:
        t = int(body.get("t") or 0)
        if t > 0:
            fix_at = datetime.fromtimestamp(t / 1000, tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        fix_at = None
    now = utcnow()
    with transaction() as tx:
        if not _is_online(rider["id"], tx.query_one):
            tx.execute("DELETE FROM rider_presence WHERE courier_id = %s", (rider["id"],))
            return jsonify(used=False, reason="offline")
        limit = float(tracking.settings_of(tx.query_one)["tracking_max_accuracy_m"])
        reason = None
        if acc > limit:
            reason = "low_accuracy"
        else:
            try:
                if not campus_geo.campus().on_campus(float(lat), float(lng)):
                    reason = "outside_campus"
            except Exception:  # noqa: BLE001 - no campus outline: accept the fix
                pass
        if reason:
            # A position we can't use must not keep an old one alive.
            tx.execute("DELETE FROM rider_presence WHERE courier_id = %s", (rider["id"],))
            return jsonify(used=False, reason=reason)
        tx.execute(
            """INSERT INTO rider_presence (courier_id, lat, lng, accuracy_m, fix_at, received_at)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE lat = VALUES(lat), lng = VALUES(lng), accuracy_m = VALUES(accuracy_m),
                                       fix_at = VALUES(fix_at), received_at = VALUES(received_at)""",
            (rider["id"], round(float(lat), 6), round(float(lng), 6), int(round(acc)), fix_at, now),
        )
    return jsonify(used=True)


@bp.delete("/courier/presence")
@require_role("courier")
def delete_presence():
    """Stop using my location for job offers (location permission turned off)."""
    if dispatch.ready_for_auto():
        with transaction() as tx:
            tx.execute("DELETE FROM rider_presence WHERE courier_id = %s", (current_user()["id"],))
    return jsonify(ok=True)
