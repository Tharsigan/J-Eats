"""Rider assignment for admins: watch automatic offers and assign a rider by hand (fallback).

GET  /api/admin/dispatch                    open and offered delivery jobs, with who has the offer and
                                            until when, plus the dispatch settings
GET  /api/admin/jobs/<id>/candidates        every online approved rider for that job: distance to the
                                            canteen (when their location is fresh), active jobs,
                                            eligible for an automatic offer or why not
POST /api/admin/jobs/<id>/assign            {courierId}  give an open job straight to a rider. Same checks
                                            as a rider accepting (online, approved, phone, below the
                                            active-job limit); the rider, customer and cafeteria are told.
PUT  /api/admin/dispatch/settings           {autoDispatch, offerSeconds, maxOffers, presenceFreshSeconds, radiusM}

Moves no money: a rider's pay follows the order as before (order_flow.py, settlement.py).
"""
from flask import Blueprint, jsonify, request

import dispatch
import phone as phones
from auth import current_user, require_role
from common import error, log_event, notify, notify_vendor, utcnow
from courier_views import jobs_json
from db import query, transaction
from serializers import iso

bp = Blueprint("dispatch_admin", __name__)

LIMITS = {  # JSON name -> (column, lowest, highest)
    "offerSeconds": ("dispatch_offer_seconds", 15, 600),
    "maxOffers": ("dispatch_max_offers", 1, 20),
    "presenceFreshSeconds": ("dispatch_presence_fresh_s", 30, 1800),
    "radiusM": ("dispatch_radius_m", 100, 20000),
}


def _settings_json(cfg: dict) -> dict:
    return {"autoDispatch": bool(cfg["auto_dispatch_enabled"]),
            **{name: int(cfg[col]) for name, (col, _lo, _hi) in LIMITS.items()}}


def _not_ready():
    return error(503, "Automatic rider assignment needs migration 027. Run python migrate.py first.")


@bp.get("/admin/dispatch")
@require_role("admin")
def overview():
    if not dispatch.ready_for_auto():
        return _not_ready()
    dispatch.expire_offers(transaction, utcnow())
    rows = query("""SELECT * FROM courier_jobs WHERE status IN ('open', 'accepted')
                    ORDER BY created_at DESC, id DESC LIMIT 200""")
    names = {r["id"]: r["name"] for r in query("SELECT id, name FROM users WHERE role = 'courier'")}
    jobs = []
    for j in jobs_json(rows):
        j.pop("order", None)
        if j.get("offeredTo"):
            j["offeredToName"] = names.get(j["offeredTo"])
        if j.get("courierId"):
            j["courierName"] = names.get(j["courierId"])
        jobs.append(j)
    with transaction() as tx:
        cfg = dispatch.dispatch_cfg(tx)
    return jsonify(settings=_settings_json(cfg), jobs=jobs)


@bp.get("/admin/jobs/<job_id>/candidates")
@require_role("admin")
def candidates(job_id: str):
    with transaction() as tx:
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s", (job_id,))
        if not job:
            return error(404, "Job not found.")
        order = tx.query_one("SELECT vendor_id FROM orders WHERE id = %s", (job["order_id"],))
        riders = dispatch.riders_near(tx, job, order["vendor_id"], utcnow(), for_offer=False)
    for r in riders:
        r["locationAt"] = iso(r["locationAt"])
    return jsonify(riders)


@bp.post("/admin/jobs/<job_id>/assign")
@require_role("admin")
def assign(job_id: str):
    admin = current_user()
    rider_id = str((request.get_json(silent=True) or {}).get("courierId") or "")[:36]
    if not rider_id:
        return error(400, "Choose a rider.")
    now = utcnow()
    with transaction() as tx:
        # The rider's row first, then the order and the job: the order a rider's own accept uses.
        rider = tx.query_one("SELECT * FROM users WHERE id = %s FOR UPDATE", (rider_id,))
        if not rider or rider["role"] != "courier":
            return error(404, "Rider not found.")
        if rider["status"] != "active" or rider["verification_status"] != "approved":
            return error(409, "That rider's account isn't approved and active.")
        if not rider.get("is_online", True):
            return error(409, f"{rider['name']} is offline.")
        cfg = dispatch.dispatch_cfg(tx)
        if cfg["require_rider_phone"] and not phones.is_valid(rider["phone"]):
            return error(409, f"{rider['name']} hasn't saved a valid mobile number yet.")
        active = tx.query_one("SELECT COUNT(*) AS n FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked')",
                              (rider_id,))["n"]
        if active >= cfg["max_active_jobs_per_rider"]:
            return error(409, f"{rider['name']} already has the most active deliveries allowed.")
        peek = tx.query_one("SELECT order_id FROM courier_jobs WHERE id = %s", (job_id,))
        if not peek:
            return error(404, "Job not found.")
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (peek["order_id"],))
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (job_id,))
        if job["status"] != "open":
            return error(409, "Only a job no rider has taken yet can be assigned.")
        if order["status"] not in ("accepted", "preparing", "ready"):
            return error(409, "This order can no longer be assigned to a rider.")
        tx.execute("""UPDATE courier_jobs SET status = 'accepted', courier_id = %s, accepted_at = %s,
                             offered_to = NULL, offer_expires_at = NULL WHERE id = %s""", (rider_id, now, job_id))
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'assigned', %s)",
                   (job_id, rider_id, now))
        tx.execute("UPDATE orders SET courier_id = %s WHERE id = %s", (rider_id, order["id"]))
        notify(tx, user_id=rider_id, title=f"Delivery assigned to you · {order['id']}",
               body=f"J Eats assigned you {job['pickup_from']} → {job['drop_to']}. Open it to start.",
               href="/courier/navigate", type="job_assigned")
        notify(tx, user_id=order["customer_id"], title=f"Rider assigned · {order['id']}",
               body=f"{rider['name']} is heading to {job['pickup_from']}.", href=f"/customer/track?id={order['id']}",
               type="rider_assigned")
        notify_vendor(tx, order["vendor_id"], f"Rider for {order['id']}",
                      f"{rider['name']} was assigned the delivery and is on the way.", "/cafeteria/orders", type="kitchen_rider")
        log_event(tx, "info", f"Admin {admin['name']} assigned {job_id} ({order['id']}) to rider {rider['name']}")
        out = jobs_json(tx.query("SELECT * FROM courier_jobs WHERE id = %s", (job_id,)), tx.query)[0]
    out.pop("order", None)
    return jsonify(out)


@bp.put("/admin/dispatch/settings")
@require_role("admin")
def save_settings():
    if not dispatch.ready_for_auto():
        return _not_ready()
    body = request.get_json(silent=True) or {}
    sets, params = [], []
    if "autoDispatch" in body:
        if not isinstance(body["autoDispatch"], bool):
            return error(400, "autoDispatch must be true or false.")
        sets.append("auto_dispatch_enabled = %s")
        params.append(body["autoDispatch"])
    for name, (col, lo, hi) in LIMITS.items():
        if body.get(name) is None:
            continue
        try:
            value = int(body[name])
        except (TypeError, ValueError):
            return error(400, f"{name} must be a whole number.")
        if not lo <= value <= hi:
            return error(400, f"{name} must be between {lo} and {hi}.")
        sets.append(f"{col} = %s")
        params.append(value)
    if not sets:
        return error(400, "Nothing to change.")
    with transaction() as tx:
        tx.execute(f"UPDATE platform_settings SET {', '.join(sets)} WHERE id = 1", tuple(params))
        log_event(tx, "info", f"Admin {current_user()['name']} changed rider assignment settings")
        cfg = dispatch.dispatch_cfg(tx)
    return jsonify(_settings_json(cfg))
