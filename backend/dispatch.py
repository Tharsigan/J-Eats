"""Taking a job away from a rider before pickup, and the no-rider alert.

Used by the rider's own "Release this job" button (routes/courier.py) and by the
background worker (background.py) when a rider doesn't collect in time. Moves no
money: before pickup the rider has not been paid and the customer's cash fee is
not due. Live tracking for that rider ends at once and the chat shows a neutral
"Your rider changed" line; the next rider starts a fresh conversation.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from common import has_column, log_event, notify, notify_vendor, rs


def release(tx, order: dict | None, job: dict, now: datetime, *, by_rider: bool, minutes: int | None = None) -> None:
    """Put an accepted (not picked) job back on the board. Caller holds the order and job locks."""
    rider_id = job["courier_id"]
    tx.execute("UPDATE courier_jobs SET status = 'open', courier_id = NULL, accepted_at = NULL WHERE id = %s", (job["id"],))
    if ready_for_auto():
        tx.execute("UPDATE courier_jobs SET offered_to = NULL, offer_expires_at = NULL WHERE id = %s", (job["id"],))
    # The rider who let it go is not offered the same job again.
    tx.execute("INSERT IGNORE INTO job_declines (job_id, courier_id) VALUES (%s, %s)", (job["id"], rider_id))
    if rider_id:
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'released', %s)",
                   (job["id"], rider_id, now))
    if order:
        tx.execute("UPDATE orders SET courier_id = NULL WHERE id = %s", (order["id"],))
        notify(tx, user_id=order["customer_id"], title=f"Finding a new rider · {order['id']}",
               body=("Your rider had to drop this delivery, so it's been offered to other riders." if by_rider else
                     "Your rider couldn't collect the order, so it's been offered to other riders."),
               href=f"/customer/track?id={order['id']}", type="finding_rider")
        if has_column("tracking_sessions", "seq"):
            import chat
            import tracking
            tracking.end_for_order(tx, order["id"], "job_lost")
            if tx.query_one("SELECT 1 FROM order_messages WHERE order_id = %s LIMIT 1", (order["id"],)):
                chat.system_line(tx, order["id"], "Your rider changed. A new rider will pick up from here.")
        if has_column("courier_jobs", "no_rider_alerted_at"):
            tx.execute("UPDATE courier_jobs SET no_rider_alerted_at = NULL WHERE id = %s", (job["id"],))
    if rider_id and not by_rider:
        notify(tx, user_id=rider_id, title=f"Job released · {job['order_id']}",
               body=f"You didn't collect it within {minutes} minutes, so it went back to other riders.",
               href="/courier/jobs", type="job_released")
    if not (order and offer_next(tx, order, job, now)):
        notify(tx, role="courier", title="Delivery job available again",
               body=f"{job['pickup_from']} → {job['drop_to']} · earn {rs(job['payout'])}", href="/courier/jobs",
               type="job_available")
    log_event(tx, "warn" if not by_rider else "info",
              f"Job {job['id']} ({job['order_id']}) " + ("released by the rider" if by_rider else
                                                         f"reopened: not collected within {minutes} minutes"))


def ready_at(tx, order_id: str) -> datetime | None:
    row = tx.query_one("SELECT MAX(at) AS at FROM order_status_history WHERE order_id = %s AND status = 'ready'", (order_id,))
    return row["at"] if row else None


def pickup_deadline(tx, order: dict, job: dict, minutes: int) -> datetime | None:
    """When an accepted job is taken back: `minutes` after the food could be collected.

    The clock starts at the later of "accepted" and "ready". While the kitchen is still
    preparing (early dispatch) there is no deadline: the rider is waiting for the food.
    A rider standing at the counter (tracking says at_pickup) is never released.
    """
    if not job.get("accepted_at") or order["status"] != "ready":
        return None
    if has_column("tracking_sessions", "stage") and tx.query_one(
            "SELECT 1 FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' AND stage = 'at_pickup'", (order["id"],)):
        return None
    start = max(job["accepted_at"], ready_at(tx, order["id"]) or job["accepted_at"])
    return start + timedelta(minutes=minutes)


def no_rider_alerts(tx_factory, now: datetime, minutes: int) -> list[str]:
    """Ready delivery orders still without a rider after `minutes`: tell the canteen and the admins once."""
    from db import query
    if not has_column("courier_jobs", "no_rider_alerted_at"):
        return []
    rows = query("""SELECT j.id FROM courier_jobs j JOIN orders o ON o.id = j.order_id
                    WHERE j.status = 'open' AND j.no_rider_alerted_at IS NULL AND o.status = 'ready'""")
    out = []
    for r in rows:
        with tx_factory() as tx:
            job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (r["id"],))
            if not job or job["status"] != "open" or job["no_rider_alerted_at"]:
                continue
            order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],))
            ready = ready_at(tx, order["id"])
            if order["status"] != "ready" or not ready or ready > now - timedelta(minutes=minutes):
                continue
            tx.execute("UPDATE courier_jobs SET no_rider_alerted_at = %s WHERE id = %s", (now, job["id"]))
            notify_vendor(tx, order["vendor_id"], f"No rider yet · {order['id']}",
                          f"Nobody has taken this delivery for {minutes} minutes. J Eats has been told.",
                          "/cafeteria/orders", type="kitchen_no_rider")
            notify(tx, role="admin", title=f"No rider for {order['id']}",
                   body=f"{job['pickup_from']} → {job['drop_to']} has been ready for {minutes}+ minutes without a rider.",
                   href="/admin", type="no_rider_alert")
            out.append(job["id"])
    return out


# ------------------------------------------------------------------ automatic assignment
# Rule-based, no learning: when a delivery job opens, the nearest eligible rider who shares a
# fresh on-campus location gets it as a personal offer for dispatch_offer_seconds. A decline,
# a timeout or going offline passes it to the next rider; after dispatch_max_offers riders (or
# when nobody eligible has a fresh location) the job goes to the open job board as before, and
# an admin can still assign it by hand. Offers never move money.
#
# Eligible: an approved, active, online rider with a location received in the last
# dispatch_presence_fresh_s seconds, inside the campus outline and within dispatch_radius_m of
# the canteen, below max_active_jobs_per_rider (at most 10), not carrying a collected order, not holding
# another live offer, who hasn't declined, released or already been offered this job, and who
# has a valid phone when require_rider_phone is on.
# Ranked by: distance along campus paths to the canteen (straight line when no route), plus
# WORKLOAD_PENALTY_M per delivery already accepted, less SAME_CANTEEN_BONUS_M for a rider already
# collecting from this canteen, then the freshest location. A rider holding deliveries is eligible
# only when the new job fits their batch (batching.fit: nearby canteen, food ready together, small
# detour); otherwise the reason is 'batch_mismatch'.
DISPATCH_DEFAULTS = {"auto_dispatch_enabled": True, "dispatch_offer_seconds": 60, "dispatch_max_offers": 3,
                     "dispatch_presence_fresh_s": 120, "dispatch_radius_m": 3000}
WORKLOAD_PENALTY_M = 500
PRESENCE_KEEP = timedelta(hours=1)


def settings_row(tx) -> dict:
    from common import settings
    return settings(tx)


def dispatch_cfg(tx) -> dict:
    from common import settings
    row = settings(tx)
    out = dict(DISPATCH_DEFAULTS)
    for k in DISPATCH_DEFAULTS:
        if row.get(k) is not None:
            out[k] = row[k]
    import batching
    out["max_active_jobs_per_rider"] = batching.capacity(row)  # the admin's setting, never above 10
    out["require_rider_phone"] = bool(row.get("require_rider_phone", True))
    return out


def ready_for_auto() -> bool:
    return has_column("courier_jobs", "offered_to")


def enabled(tx) -> bool:
    return ready_for_auto() and bool(dispatch_cfg(tx)["auto_dispatch_enabled"])


def pickup_point(q, vendor_id: str) -> tuple[float, float] | None:
    import campus_geo
    try:
        point = campus_geo.point_of(campus_geo.vendor_location(q, vendor_id))
        if point is None:
            spot = campus_geo.vendor_map_point(vendor_id)
            point = (spot[0], spot[1]) if spot else None
        return point
    except Exception:  # noqa: BLE001 - a missing map file must never block dispatch
        return None


def _distance_to(start: tuple[float, float], end: tuple[float, float], mode: str | None) -> tuple[float, bool]:
    """(metres, along_paths). Campus path distance when the router finds one, else the straight line."""
    import campus_geo
    from geo import haversine_m
    try:
        r = campus_geo.campus().route(start, end, mode or "walk")
    except Exception:  # noqa: BLE001
        r = None
    if r and r.get("distanceM") is not None and not r.get("approximate"):
        return float(r["distanceM"]), True
    return haversine_m(start[0], start[1], end[0], end[1]), False


def riders_near(tx, job: dict, vendor_id: str, now: datetime, *, for_offer: bool = True) -> list[dict]:
    """Riders who could take `job`, best first, each with distanceM, activeJobs and why not (if not eligible).

    for_offer=True returns only riders eligible for an automatic offer. False (the admin's list) returns
    every online approved rider, with `eligible` and `reason`."""
    import batching
    import campus_geo
    import phone as phones
    from geo import haversine_m
    cfg = dispatch_cfg(tx)
    new_order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],)) if job.get("order_id") else None
    target_minutes = int(settings_row(tx).get("delivery_target_minutes") or 30)
    pick = pickup_point(tx.query_one, vendor_id)
    fresh_after = now - timedelta(seconds=int(cfg["dispatch_presence_fresh_s"]))
    has_presence = ready_for_auto()
    rows = tx.query(
        f"""SELECT u.id, u.name, u.phone, u.vehicle_mode,
                   {'p.lat, p.lng, p.received_at,' if has_presence else 'NULL AS lat, NULL AS lng, NULL AS received_at,'}
                   (SELECT COUNT(*) FROM courier_jobs a WHERE a.courier_id = u.id AND a.status IN ('accepted', 'picked')) AS active,
                   (SELECT COUNT(*) FROM courier_jobs a WHERE a.courier_id = u.id AND a.status = 'picked') AS carrying,
                   EXISTS (SELECT 1 FROM job_declines d WHERE d.job_id = %s AND d.courier_id = u.id) AS declined,
                   {'''EXISTS (SELECT 1 FROM job_offers o WHERE o.job_id = %s AND o.courier_id = u.id AND o.response = 'offered') AS was_offered,
                   EXISTS (SELECT 1 FROM courier_jobs c WHERE c.live_offer_courier = u.id AND c.id <> %s) AS busy_offer'''
                     if has_presence else '0 AS was_offered, 0 AS busy_offer'}
            FROM users u {'LEFT JOIN rider_presence p ON p.courier_id = u.id' if has_presence else ''}
            WHERE u.role = 'courier' AND u.status = 'active' AND u.verification_status = 'approved' AND u.is_online
            ORDER BY u.id""",
        (job["id"], job["id"], job["id"]) if has_presence else (job["id"],),
    )
    c = None
    try:
        c = campus_geo.campus()
    except Exception:  # noqa: BLE001
        pass
    out = []
    for r in rows:
        reason = None
        fresh = r["received_at"] is not None and r["received_at"] >= fresh_after
        lat = float(r["lat"]) if r["lat"] is not None else None
        lng = float(r["lng"]) if r["lng"] is not None else None
        if int(r["active"]) >= cfg["max_active_jobs_per_rider"]:
            reason = "busy"
        elif int(r["carrying"]):
            reason = "carrying_order"
        elif r["declined"]:
            reason = "declined"
        elif cfg["require_rider_phone"] and not phones.is_valid(r["phone"]):
            reason = "no_phone"
        elif r["busy_offer"]:
            reason = "has_offer"
        elif lat is None:
            reason = "no_location"
        elif not fresh:
            reason = "stale_location"
        elif c is not None and not c.on_campus(lat, lng):
            reason = "off_campus"
        elif pick is None:
            reason = "no_pickup_point"
        elif job.get("offered_to") == r["id"] and job.get("status") == "open":
            reason = "offered_now"
        elif r["was_offered"]:
            reason = "already_offered"
        distance, along = (None, False)
        if lat is not None and pick is not None and fresh:
            straight = haversine_m(lat, lng, pick[0], pick[1])
            if straight > int(cfg["dispatch_radius_m"]):
                reason = reason or "too_far"
                distance = straight
            else:
                distance, along = _distance_to((lat, lng), pick, r["vehicle_mode"])
        # A rider who already holds deliveries gets this one only if it belongs in the same batch:
        # the same or a nearby canteen, food ready about together, a small detour (batching.py).
        bonus, batch = 0.0, None
        if int(r["active"]) and reason is None and new_order is not None:
            batch = batching.fit(tx.query, batching.active_jobs(tx.query, r["id"]), vendor_id, new_order, now,
                                 r["vehicle_mode"], target_minutes)
            if not batch["ok"]:
                reason = "batch_mismatch"
            elif batch["sameCanteen"]:
                bonus = batching.SAME_CANTEEN_BONUS_M
        if for_offer and reason:
            continue
        out.append({"courierId": r["id"], "name": r["name"], "activeJobs": int(r["active"]),
                    "distanceM": int(round(distance)) if distance is not None else None, "alongPaths": along,
                    "locationAt": r["received_at"], "eligible": reason is None, "reason": reason,
                    "batch": ({"sameCanteen": batch["sameCanteen"], "detourS": batch["detourS"],
                               "why": batch["reason"]} if batch else None),
                    "_score": (distance if distance is not None else 1e9) + WORKLOAD_PENALTY_M * int(r["active"]) - bonus})
    out.sort(key=lambda x: (not x["eligible"], x["_score"], -(x["locationAt"].timestamp() if x["locationAt"] else 0),
                            x["courierId"]))
    for x in out:
        x.pop("_score")
    return out


def offer_next(tx, order: dict, job: dict, now: datetime) -> str | None:
    """Offer an open job to the best eligible rider. Caller holds the order and job locks.

    Returns the rider's id, or None when automatic assignment is off, the job has been offered to
    dispatch_max_offers riders already, or nobody eligible is near (the job stays on the board)."""
    import pymysql
    if not order or not enabled(tx):
        return None
    job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s", (job["id"],))
    if not job or job["status"] != "open":
        return None
    cfg = dispatch_cfg(tx)
    if int(job.get("offer_count") or 0) >= int(cfg["dispatch_max_offers"]):
        return None
    until = now + timedelta(seconds=int(cfg["dispatch_offer_seconds"]))
    for cand in riders_near(tx, job, order["vendor_id"], now):
        try:
            with tx.conn.cursor() as cur:
                changed = cur.execute(
                    """UPDATE courier_jobs SET offered_to = %s, offer_expires_at = %s, offer_count = offer_count + 1
                       WHERE id = %s AND status = 'open'""", (cand["courierId"], until, job["id"]))
        except pymysql.err.IntegrityError:
            continue  # that rider got another job's offer a moment ago: try the next one
        if not changed:
            return None
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, 'offered', %s)",
                   (job["id"], cand["courierId"], now))
        far = f" · {cand['distanceM']} m from the counter" if cand["distanceM"] is not None else ""
        notify(tx, user_id=cand["courierId"], title="Delivery request for you",
               body=f"{job['pickup_from']} → {job['drop_to']}{far}. Accept within {int(cfg['dispatch_offer_seconds'])} "
                    "seconds or it goes to the next rider.", href="/courier", type="job_offer")
        log_event(tx, "info", f"Job {job['id']} ({job['order_id']}) offered to rider {cand['name']}"
                  + (f" ({cand['distanceM']} m away)" if cand["distanceM"] is not None else ""))
        return cand["courierId"]
    return None


def to_board(tx, order: dict | None, job: dict, *, announce: bool = True) -> None:
    """Stop offering a job to one rider: it is open to every online rider (the job board)."""
    if ready_for_auto():
        tx.execute("UPDATE courier_jobs SET offered_to = NULL, offer_expires_at = NULL WHERE id = %s", (job["id"],))
    if announce:
        notify(tx, role="courier", title="Delivery job available",
               body=f"{job['pickup_from']} → {job['drop_to']} · {rs(job['payout'])}", href="/courier/jobs",
               type="job_available")


def pass_on(tx, order: dict | None, job: dict, now: datetime, response: str | None) -> str | None:
    """The offered rider declined, didn't answer (expired) or went offline: record it and offer the
    job to the next rider, or put it on the board. Caller holds the order and job locks."""
    rider = job.get("offered_to")
    if rider and response:
        tx.execute("INSERT INTO job_offers (job_id, courier_id, response, created_at) VALUES (%s, %s, %s, %s)",
                   (job["id"], rider, response, now))
    tx.execute("UPDATE courier_jobs SET offered_to = NULL, offer_expires_at = NULL WHERE id = %s", (job["id"],))
    nxt = offer_next(tx, order, job, now) if order else None
    if not nxt:
        to_board(tx, order, job)
    return nxt


def expire_offers(tx_factory, now: datetime) -> list[str]:
    """Offers nobody answered in time go to the next rider (background pass, and lazily on reads)."""
    from db import query
    if not ready_for_auto():
        return []
    rows = query("""SELECT id FROM courier_jobs WHERE status = 'open' AND offered_to IS NOT NULL
                    AND offer_expires_at <= %s""", (now,))
    out = []
    for r in rows:
        with tx_factory() as tx:
            peek = tx.query_one("SELECT order_id FROM courier_jobs WHERE id = %s", (r["id"],))
            order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (peek["order_id"],)) if peek else None
            job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (r["id"],))
            if not job or job["status"] != "open" or not job["offered_to"] or job["offer_expires_at"] > now:
                continue
            pass_on(tx, order, job, now, "expired")
        out.append(r["id"])
    return out


def withdraw_offers_of(tx, rider_id: str, now: datetime) -> None:
    """The rider went offline: any live offer moves on to the next rider."""
    if not ready_for_auto():
        return
    for r in tx.query("SELECT id, order_id FROM courier_jobs WHERE live_offer_courier = %s", (rider_id,)):
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (r["order_id"],))
        job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (r["id"],))
        if job and job["status"] == "open" and job["offered_to"] == rider_id:
            pass_on(tx, order, job, now, "expired")


def clean_presence(tx_factory, now: datetime) -> int:
    """Forget rider locations nobody has refreshed for an hour (privacy: only the latest is ever kept)."""
    if not ready_for_auto():
        return 0
    with tx_factory() as tx:
        with tx.conn.cursor() as cur:
            return cur.execute("DELETE FROM rider_presence WHERE received_at < %s", (now - PRESENCE_KEEP,))
