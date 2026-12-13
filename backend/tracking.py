"""Live delivery tracking: sessions, GPS validation, stages, routes, ETAs and views.

Rules this module keeps (docs/live-tracking/LIVE_TRACKING_FINAL_SPEC.md):

* GPS never decides payment, delivery, refunds or settlement. Nothing here
  changes an order's status or money; order_flow calls `on_order_status` only
  to follow a change that already happened.
* Only the assigned rider's own device posts positions (no simulated GPS).
* Freshness uses SERVER receive time; the device clock only orders fixes.
* Positions outside the campus outline are never stored or shown to anyone but
  the rider (`approaching_campus`).
* A single bad fix can't move the marker, and a bad anchor can't freeze it:
  three mutually consistent fixes re-anchor it.
* Geofences only set the tracking stage ("at the counter"); they never change
  the order.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import campus_geo
from common import new_id, notify, notify_vendor
from geo import haversine_m, valid_lat_lng

STAGES = ("to_pickup", "at_pickup", "to_dropoff", "at_dropoff", "ended")
DEFAULTS = {
    "tracking_interval_moving_s": 5, "tracking_interval_idle_s": 15, "tracking_stale_s": 30,
    "tracking_lost_s": 120, "tracking_good_accuracy_m": 30, "tracking_max_accuracy_m": 100,
    "tracking_max_speed_mps": 15.0, "location_retention_days": 7, "chat_retention_days": 30,
    "tracking_consent_version": "2026-12-v1", "require_rider_phone": True, "job_open_status": "preparing",
    "no_rider_alert_minutes": 10,
}
LATE_S = 120            # a fix older than this (server time) never moves the marker
SKEW_FLAG_MS = 60_000
OFF_ROUTE_M = 35
REROUTE_EVERY_S = 20
POINT_EVERY_M, POINT_EVERY_S = 10, 15
MANUAL_ARRIVAL_M = 150
COUNTER_S, HANDOVER_S = 60, 60


class TrackingError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status, self.code = status, code


def now_ms() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def cfg(row: dict | None) -> dict:
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        if row and row.get(k) is not None:
            out[k] = row[k]
    return out


def settings_of(q) -> dict:
    return cfg(q("SELECT * FROM platform_settings WHERE id = 1"))


def _iso(dt: datetime | None) -> str | None:
    return dt.replace(microsecond=(dt.microsecond // 1000) * 1000).isoformat(timespec="milliseconds") + "Z" if dt else None


def _flags(row: dict) -> set:
    v = row.get("flags") or ""
    return set(v) if isinstance(v, set) else {f for f in str(v).split(",") if f}


def _bump_after_commit(tx) -> None:
    import live_hub
    tx.after_commit(live_hub.poke)


# ------------------------------------------------------------------ assignments and sessions
def assignment_no(q, job_id: str) -> int:
    """1 for the first rider who accepted the job, 2 after a reassignment, ..."""
    row = q("SELECT COUNT(*) AS n FROM job_offers WHERE job_id = %s AND response IN ('accepted', 'assigned')", (job_id,))
    return max(1, int(row["n"] if row else 1))


def active_session(q, order_id: str) -> dict | None:
    return q("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' LIMIT 1", (order_id,))


def latest_session(q, order_id: str) -> dict | None:
    return q("SELECT * FROM tracking_sessions WHERE order_id = %s ORDER BY created_at DESC, assignment_no DESC LIMIT 1",
             (order_id,))


def start(tx, job: dict, order: dict, rider: dict, consent_version: str) -> dict:
    """Start (or return) the session for the rider's current job. The caller holds the job row."""
    s = settings_of(tx.query_one)
    if str(consent_version or "") != str(s["tracking_consent_version"]):
        raise TrackingError(409, "Please read and accept the location notice first.", "stale_consent")
    if not job or job["courier_id"] != rider["id"] or job["status"] not in ("accepted", "picked"):
        raise TrackingError(404, "This delivery isn't yours right now.", "job_not_active")
    existing = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE",
                            (order["id"],))
    if existing and existing["courier_id"] == rider["id"]:
        if existing["status"] == "paused":
            tx.execute("UPDATE tracking_sessions SET status = 'active', seq = seq + 1 WHERE id = %s", (existing["id"],))
            _bump_after_commit(tx)
        return tx.query_one("SELECT * FROM tracking_sessions WHERE id = %s", (existing["id"],))
    if existing:  # left over from an earlier rider: that assignment is over
        end_session(tx, existing, "job_lost")
    now = now_ms()
    sid = new_id("trk")
    stage = "to_dropoff" if job["status"] == "picked" else "to_pickup"
    tx.execute(
        """INSERT INTO tracking_sessions (id, order_id, job_id, courier_id, assignment_no, status, stage, consent_at,
                                          consent_version, started_at, route_target, seq)
           VALUES (%s, %s, %s, %s, %s, 'active', %s, %s, %s, %s, %s, 1)""",
        (sid, order["id"], job["id"], rider["id"], assignment_no(tx.query_one, job["id"]), stage, now.replace(microsecond=0),
         str(consent_version), now.replace(microsecond=0), "dropoff" if stage == "to_dropoff" else "pickup"),
    )
    _bump_after_commit(tx)
    tx.after_commit(lambda: recompute_route(sid))
    return tx.query_one("SELECT * FROM tracking_sessions WHERE id = %s", (sid,))


def end_session(tx, session: dict, reason: str) -> None:
    """End a session and forget every live position in it (summary fields stay)."""
    if not session or session["status"] == "ended":
        return
    tx.execute(
        """UPDATE tracking_sessions SET status = 'ended', stage = 'ended', ended_at = %s, end_reason = %s,
                  last_lat = NULL, last_lng = NULL, last_accuracy_m = NULL, last_heading = NULL, last_speed_mps = NULL,
                  anchor_lat = NULL, anchor_lng = NULL, anchor_accuracy_m = NULL, candidates = NULL,
                  cust_lat = NULL, cust_lng = NULL, cust_accuracy_m = NULL, cust_received_at = NULL, cust_shared_until = NULL,
                  route_geojson = NULL, seq = seq + 1
           WHERE id = %s""",
        (now_ms().replace(microsecond=0), reason, session["id"]),
    )
    _bump_after_commit(tx)


def end_for_order(tx, order_id: str, reason: str) -> None:
    s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order_id,))
    if s:
        end_session(tx, s, reason)


def on_order_status(tx, order: dict, target: str) -> None:
    """Follow an order status change that order_flow has just made (same transaction). Never blocks it."""
    if not _tables_ready(tx):
        return
    if target in ("delivered", "cancelled"):
        end_for_order(tx, order["id"], target)
        return
    if target == "out_for_delivery":
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order["id"],))
        if s:
            tx.execute("""UPDATE tracking_sessions SET stage = 'to_dropoff', route_target = 'dropoff', geofence_hits = NULL,
                                 off_route_count = 0, seq = seq + 1 WHERE id = %s""", (s["id"],))
            _bump_after_commit(tx)
            tx.after_commit(lambda: recompute_route(s["id"]))
    elif target in ("ready", "preparing"):
        s = tx.query_one("SELECT id FROM tracking_sessions WHERE order_id = %s AND status <> 'ended'", (order["id"],))
        if s:
            tx.execute("UPDATE tracking_sessions SET seq = seq + 1 WHERE id = %s", (s["id"],))
            _bump_after_commit(tx)


def _tables_ready(tx) -> bool:
    from common import has_column
    return has_column("tracking_sessions", "seq")


def set_state(tx, session: dict, rider: dict, state: str) -> dict:
    if not session or session["courier_id"] != rider["id"] or session["status"] == "ended":
        raise TrackingError(409, "Location sharing isn't active for this delivery.", "session_not_active")
    if state == "paused":
        tx.execute("""UPDATE tracking_sessions SET status = 'paused', last_lat = NULL, last_lng = NULL, seq = seq + 1
                      WHERE id = %s""", (session["id"],))
    elif state == "active":
        tx.execute("UPDATE tracking_sessions SET status = 'active', seq = seq + 1 WHERE id = %s", (session["id"],))
    elif state == "stopped":
        end_session(tx, session, "rider_stopped")
    else:
        raise TrackingError(400, "State must be active, paused or stopped.")
    _bump_after_commit(tx)
    return tx.query_one("SELECT * FROM tracking_sessions WHERE id = %s", (session["id"],))


# ------------------------------------------------------------------ targets, routes, ETA
def targets(q, order: dict) -> dict:
    """{'pickup': row|None, 'pickupPoint': (lat,lng)|None, 'pickupShown': (lat,lng)|None, 'pickupFromMap': bool,
    'dropoff': (lat,lng)|None, 'dropRow': row|None}.

    The canteen's point is the one set in campus_locations, else its spot on the university's campus
    map (the owner confirmed those spots are the real locations). pickupShown is kept as an alias.
    """
    pick = campus_geo.vendor_location(q, order["vendor_id"])
    drop_row = q("SELECT * FROM campus_locations WHERE id = %s", (order["drop_location_id"],)) if order.get("drop_location_id") else None
    point, from_map = campus_geo.point_of(pick), False
    if point is None:
        spot = campus_geo.vendor_map_point(order.get("vendor_id"))
        if spot:
            point, from_map = (spot[0], spot[1]), True
    return {"pickup": pick, "pickupPoint": point, "pickupShown": point, "pickupFromMap": from_map, "dropRow": drop_row,
            "dropoff": campus_geo.order_dropoff(order)}


@lru_cache(maxsize=256)
def _leg(start: tuple[float, float], end: tuple[float, float], mode: str) -> dict | None:
    return campus_geo.campus().route(start, end, mode)


def next_leg(t: dict, mode: str | None) -> dict | None:
    """The canteen-to-customer route, shown faintly before pickup so everyone sees the whole trip."""
    a, b = t.get("pickupShown"), t.get("dropoff")
    if not a or not b:
        return None
    r = _leg((round(a[0], 6), round(a[1], 6)), (round(b[0], 6), round(b[1], 6)), mode or "walk")
    if not r:
        return None
    return {"coordinates": r["coordinates"], "distanceM": r["distanceM"],
            "approximate": bool(r.get("approximate"))}


def recompute_route(session_id: str, from_point: tuple[float, float] | None = None) -> None:
    """Compute the route for the session's current leg in its own short transaction (after commit)."""
    from db import transaction
    with transaction() as tx:
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE id = %s FOR UPDATE", (session_id,))
        if not s or s["status"] == "ended":
            return
        order = tx.query_one("SELECT * FROM orders WHERE id = %s", (s["order_id"],))
        rider = tx.query_one("SELECT vehicle_mode FROM users WHERE id = %s", (s["courier_id"],)) or {}
        t = targets(tx.query_one, order)
        mode = rider.get("vehicle_mode") or "walk"
        to_pickup = s["stage"] in ("to_pickup", "at_pickup")
        leg_end = t["pickupShown"] if to_pickup else t["dropoff"]
        start = from_point or ((float(s["last_lat"]), float(s["last_lng"])) if s["last_lat"] is not None else None)
        if start is None and s["stage"] in ("to_dropoff", "at_dropoff"):
            start = t["pickupShown"]
        route = campus_geo.campus().route(start, leg_end, mode) if (start and leg_end) else None
        tx.execute("""UPDATE tracking_sessions SET route_geojson = %s, route_distance_m = %s, route_version = route_version + 1,
                             rerouted_at = %s, off_route_count = 0, remaining_m = %s, seq = seq + 1 WHERE id = %s""",
                   (json.dumps(route) if route else None, route["distanceM"] if route else None,
                    now_ms().replace(microsecond=0), route["distanceM"] if route else None, s["id"]))
        _bump_after_commit(tx)


def _speed(mode: str | None) -> float:
    return campus_geo.MODE_SPEED.get(mode or "walk", 1.3)


def eta(s: dict, job: dict | None, mode: str | None, now: datetime) -> datetime | None:
    if s.get("remaining_m") is None:
        return None
    v = _speed(mode)
    secs = s["remaining_m"] / v
    if s["stage"] in ("to_pickup", "at_pickup"):
        drop_leg = (job or {}).get("route_distance_m")
        if drop_leg is None:
            return None
        secs += COUNTER_S + drop_leg / v + HANDOVER_S
    else:
        secs += HANDOVER_S
    return (now + timedelta(seconds=secs)).replace(microsecond=0)


# ------------------------------------------------------------------ ingesting fixes
def _parse_fix(f) -> dict | None:
    if not isinstance(f, dict) or not valid_lat_lng(f.get("lat"), f.get("lng")):
        return None
    try:
        acc = float(f.get("accuracy"))
        t = int(f.get("t"))
    except (TypeError, ValueError):
        return None
    if not (0 <= acc <= 5000) or t <= 0:
        return None
    heading = f.get("heading")
    speed = f.get("speed")
    try:
        heading = None if heading in (None, "") else int(float(heading)) % 360
        speed = None if speed in (None, "") else max(0.0, min(99.0, float(speed)))
    except (TypeError, ValueError):
        heading = speed = None
    return {"lat": float(f["lat"]), "lng": float(f["lng"]), "acc": acc, "t": t, "heading": heading, "speed": speed}


def ingest(tx, session: dict, rider: dict, raw_fixes: list) -> dict:
    """Validate and store a batch of fixes (device-time order). Returns {accepted, ignored, gpsState, stage}.

    The caller has locked the session row (FOR UPDATE). Never locks the order.
    """
    if not session or session["courier_id"] != rider["id"] or session["status"] == "ended":
        raise TrackingError(409, "Location sharing isn't active for this delivery.", "session_not_active")
    if session["status"] == "paused":
        return {"accepted": 0, "ignored": len(raw_fixes or []), "gpsState": "paused", "stage": session["stage"]}
    if not isinstance(raw_fixes, list) or not 1 <= len(raw_fixes) <= 10:
        raise TrackingError(400, "Send 1 to 10 positions.")
    fixes = [_parse_fix(f) for f in raw_fixes]
    if any(f is None for f in fixes):
        raise TrackingError(400, "A position is malformed.")
    fixes.sort(key=lambda f: f["t"])

    s = dict(session)
    conf = settings_of(tx.query_one)
    c = campus_geo.campus()
    order = tx.query_one("SELECT * FROM orders WHERE id = %s", (s["order_id"],))
    job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s", (s["job_id"],))
    t = targets(tx.query_one, order)
    flags = _flags(s)
    received = now_ms()
    candidates = json.loads(s["candidates"]) if s.get("candidates") else []
    accepted = ignored = 0
    reroute_from = None
    points = []
    stage_before = s["stage"]
    visible_before = (s.get("last_lat"), s.get("last_lng"), s.get("on_campus"))

    for f in fixes:
        # 2. clock offset: average of the first 3 samples, then refreshed gently every 20 fixes
        sample = int((received - datetime(1970, 1, 1)).total_seconds() * 1000) - f["t"]
        n = int(s.get("offset_samples") or 0)
        if s.get("clock_offset_ms") is None:
            s["clock_offset_ms"] = sample
        elif n < 3:
            s["clock_offset_ms"] = int((s["clock_offset_ms"] * n + sample) / (n + 1))
        elif n % 20 == 0:
            s["clock_offset_ms"] = int((s["clock_offset_ms"] + sample) / 2)
        s["offset_samples"] = min(n + 1, 60000)
        if abs(s["clock_offset_ms"]) > SKEW_FLAG_MS:
            flags.add("clock_skew")
        corrected = datetime(1970, 1, 1) + timedelta(milliseconds=f["t"] + s["clock_offset_ms"])
        # 3. freshness by server time, then order
        if corrected < received - timedelta(seconds=LATE_S):
            flags.add("late_fix")
            ignored += 1
            continue
        if s.get("last_fix_at") and corrected <= s["last_fix_at"]:
            ignored += 1
            continue
        s["last_fix_at"] = corrected
        s["last_received_at"] = received
        # 4. campus clipping
        if not c.on_campus(f["lat"], f["lng"]):
            flags.add("outside_campus")
            s.update(on_campus=False, last_lat=None, last_lng=None, last_accuracy_m=None, last_heading=None, last_speed_mps=None)
            ignored += 1
            continue
        # 5. accuracy
        if f["acc"] > float(conf["tracking_max_accuracy_m"]):
            flags.add("low_accuracy")
            ignored += 1
            continue
        # 6. plausibility against the anchor, with re-anchoring
        ok = True
        if s.get("anchor_lat") is not None and s.get("anchor_at"):
            dt = max(1.0, (corrected - s["anchor_at"]).total_seconds())
            d = max(0.0, haversine_m(f["lat"], f["lng"], float(s["anchor_lat"]), float(s["anchor_lng"]))
                    - f["acc"] - float(s["anchor_accuracy_m"] or 0))
            if d / dt > float(conf["tracking_max_speed_mps"]):
                ok = False
                flags.add("speed_jump")
                candidates.append({"lat": f["lat"], "lng": f["lng"], "acc": f["acc"], "t": corrected.isoformat()})
                candidates = candidates[-3:]
                if len(candidates) == 3 and _consistent(candidates, float(conf["tracking_max_speed_mps"])):
                    ok = True
                    s["reanchor_count"] = int(s.get("reanchor_count") or 0) + 1
        if not ok:
            ignored += 1
            continue
        candidates = []
        prev = (float(s["last_lat"]), float(s["last_lng"])) if s.get("last_lat") is not None else None
        if prev and f["acc"] <= float(conf["tracking_good_accuracy_m"]):
            s["travelled_m"] = int(s.get("travelled_m") or 0) + int(haversine_m(*prev, f["lat"], f["lng"]))
        s.update(last_lat=round(f["lat"], 6), last_lng=round(f["lng"], 6), last_accuracy_m=int(round(f["acc"])),
                 last_heading=f["heading"], last_speed_mps=f["speed"], last_good_at=received, on_campus=True)
        if f["acc"] <= float(conf["tracking_good_accuracy_m"]):
            s.update(anchor_lat=s["last_lat"], anchor_lng=s["last_lng"], anchor_accuracy_m=s["last_accuracy_m"], anchor_at=corrected)
        accepted += 1
        last_pt = points[-1] if points else s.get("_last_point")
        if (not last_pt or haversine_m(last_pt["lat"], last_pt["lng"], f["lat"], f["lng"]) >= POINT_EVERY_M
                or (corrected - last_pt["fix_at"]).total_seconds() >= POINT_EVERY_S):
            points.append({"lat": s["last_lat"], "lng": s["last_lng"], "acc": s["last_accuracy_m"], "speed": f["speed"],
                           "heading": f["heading"], "fix_at": corrected, "stage": s["stage"] if s["stage"] != "ended" else "to_dropoff"})
        # 7. geofence (informational: never changes the order)
        _geofence(tx, s, t, f, corrected, order, conf)
        # 8. route progress
        if s.get("route_geojson"):
            route = json.loads(s["route_geojson"])
            off, remaining = c.progress(route["coordinates"], f["lat"], f["lng"])
            s["remaining_m"] = int(remaining)
            if off > OFF_ROUTE_M and f["acc"] <= float(conf["tracking_good_accuracy_m"]):
                s["off_route_count"] = int(s.get("off_route_count") or 0) + 1
                if s["off_route_count"] >= 3 and (not s.get("rerouted_at")
                                                  or (received - s["rerouted_at"]).total_seconds() >= REROUTE_EVERY_S):
                    reroute_from = (f["lat"], f["lng"])
            else:
                s["off_route_count"] = 0
        elif s["stage"] in ("to_pickup", "to_dropoff") and not s.get("rerouted_at"):
            reroute_from = (f["lat"], f["lng"])  # first good fix: route from here

    if s.get("reanchor_count", 0) >= 5 and "manual_arrival" not in flags:
        pass  # surfaced to admins through the flags column; see /api/health/live and admin tools
    mode = (tx.query_one("SELECT vehicle_mode FROM users WHERE id = %s", (rider["id"],)) or {}).get("vehicle_mode")
    s["eta_at"] = eta(s, job, mode, received)
    visible_after = (s.get("last_lat"), s.get("last_lng"), s.get("on_campus"))
    changed = visible_after != visible_before or s["stage"] != stage_before or accepted
    tx.execute(
        """UPDATE tracking_sessions SET last_lat = %s, last_lng = %s, last_accuracy_m = %s, last_heading = %s,
                  last_speed_mps = %s, last_fix_at = %s, last_received_at = %s, last_good_at = %s, on_campus = %s,
                  clock_offset_ms = %s, offset_samples = %s, anchor_lat = %s, anchor_lng = %s, anchor_accuracy_m = %s,
                  anchor_at = %s, candidates = %s, reanchor_count = %s, geofence_hits = %s, stage = %s,
                  arrived_pickup_at = %s, arrived_dropoff_at = %s, travelled_m = %s, remaining_m = %s, eta_at = %s,
                  off_route_count = %s, flags = %s, seq = seq + %s
           WHERE id = %s AND status = 'active'""",
        (s.get("last_lat"), s.get("last_lng"), s.get("last_accuracy_m"), s.get("last_heading"), s.get("last_speed_mps"),
         s.get("last_fix_at"), s.get("last_received_at"), s.get("last_good_at"), bool(s.get("on_campus")),
         s.get("clock_offset_ms"), s.get("offset_samples") or 0, s.get("anchor_lat"), s.get("anchor_lng"),
         s.get("anchor_accuracy_m"), s.get("anchor_at"), json.dumps(candidates) if candidates else None,
         s.get("reanchor_count") or 0, s.get("geofence_hits"), s["stage"], s.get("arrived_pickup_at"),
         s.get("arrived_dropoff_at"), s.get("travelled_m") or 0, s.get("remaining_m"), s.get("eta_at"),
         s.get("off_route_count") or 0, ",".join(sorted(flags)), 1 if changed else 0, s["id"]),
    )
    if points:
        tx.executemany(
            """INSERT INTO tracking_points (session_id, lat, lng, accuracy_m, speed_mps, heading, fix_at, received_at, stage, flags)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, '')""",
            [(s["id"], p["lat"], p["lng"], p["acc"], p["speed"], p["heading"], p["fix_at"], received, p["stage"]) for p in points],
        )
    if changed:
        _bump_after_commit(tx)
    if reroute_from:
        sid = s["id"]
        tx.after_commit(lambda: recompute_route(sid, reroute_from))
    return {"accepted": accepted, "ignored": ignored, "gpsState": gps_state(s, conf, received), "stage": s["stage"]}


def _consistent(cands: list, vmax: float) -> bool:
    for a, b in zip(cands, cands[1:]):
        ta, tb = datetime.fromisoformat(a["t"]), datetime.fromisoformat(b["t"])
        dt = max(1.0, (tb - ta).total_seconds())
        d = max(0.0, haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) - a["acc"] - b["acc"])
        if d / dt > vmax:
            return False
    return True


def _geofence(tx, s: dict, t: dict, f: dict, corrected: datetime, order: dict, conf: dict) -> None:
    if s["stage"] == "to_pickup":
        point, row, nxt, col = t["pickupPoint"], t["pickup"], "at_pickup", "arrived_pickup_at"
    elif s["stage"] == "to_dropoff":
        point, row, nxt, col = t["dropoff"], t["dropRow"], "at_dropoff", "arrived_dropoff_at"
    else:
        return
    if not point or f["acc"] > float(conf["tracking_good_accuracy_m"]):
        return
    radius = int((row or {}).get("geofence_m") or 40)
    if haversine_m(f["lat"], f["lng"], *point) > radius:
        s["geofence_hits"] = None
        return
    hits = json.loads(s["geofence_hits"]) if s.get("geofence_hits") else None
    if not hits or hits.get("stage") != s["stage"]:
        s["geofence_hits"] = json.dumps({"stage": s["stage"], "first": corrected.isoformat()})
        return
    if (corrected - datetime.fromisoformat(hits["first"])).total_seconds() >= 5:
        _arrive(tx, s, nxt, col, order)


def _arrive(tx, s: dict, nxt: str, col: str, order: dict) -> None:
    s["stage"] = nxt
    s[col] = now_ms().replace(microsecond=0)
    s["geofence_hits"] = None
    if nxt == "at_pickup":
        rider = tx.query_one("SELECT name FROM users WHERE id = %s", (s["courier_id"],)) or {"name": "Your rider"}
        notify_vendor(tx, order["vendor_id"], f"Rider at the counter · {order['id']}",
                      f"{rider['name'].split(' ')[0]} is at the counter for {order['id']}.", "/cafeteria/orders",
                      type="kitchen_rider_arrived")
    else:
        notify(tx, user_id=order["customer_id"], title=f"Your rider has arrived · {order['id']}",
               body="Meet them at your drop-off point and show your handover code.",
               href=f"/customer/track?id={order['id']}", type="rider_arrived")


def manual_arrival(tx, session: dict, rider: dict, near: dict | None) -> dict:
    """"I'm at the counter" / "I've arrived": allowed within 150 m, or anywhere when GPS is weak."""
    if not session or session["courier_id"] != rider["id"] or session["status"] == "ended":
        raise TrackingError(409, "Location sharing isn't active for this delivery.", "session_not_active")
    if session["stage"] not in ("to_pickup", "to_dropoff"):
        return session
    order = tx.query_one("SELECT * FROM orders WHERE id = %s", (session["order_id"],))
    t = targets(tx.query_one, order)
    point = t["pickupPoint"] if session["stage"] == "to_pickup" else t["dropoff"]
    weak = not near or not valid_lat_lng(near.get("lat"), near.get("lng")) or float(near.get("accuracy") or 999) > 50
    if point and not weak and haversine_m(float(near["lat"]), float(near["lng"]), *point) > MANUAL_ARRIVAL_M:
        raise TrackingError(409, "You seem to be more than 150 m away. Try again when you're there.", "too_far")
    s = dict(session)
    nxt, col = ("at_pickup", "arrived_pickup_at") if s["stage"] == "to_pickup" else ("at_dropoff", "arrived_dropoff_at")
    _arrive(tx, s, nxt, col, order)
    flags = _flags(session) | {"manual_arrival"}
    tx.execute(f"UPDATE tracking_sessions SET stage = %s, {col} = %s, geofence_hits = NULL, flags = %s, seq = seq + 1 WHERE id = %s",
               (nxt, s[col], ",".join(sorted(flags)), s["id"]))
    _bump_after_commit(tx)
    return tx.query_one("SELECT * FROM tracking_sessions WHERE id = %s", (s["id"],))


# ------------------------------------------------------------------ customer location sharing
def share_customer_location(tx, session: dict, lat, lng, accuracy, minutes: int | None) -> dict:
    if not session or session["status"] == "ended":
        raise TrackingError(409, "There is no rider on this delivery right now.", "no_active_rider")
    if not valid_lat_lng(lat, lng):
        raise TrackingError(400, "That position is malformed.")
    if not campus_geo.campus().on_campus(float(lat), float(lng)):
        raise TrackingError(422, "You can share your location only while you're on campus.", "outside_campus")
    now = now_ms()
    until = session.get("cust_shared_until")
    if minutes is not None:
        if int(minutes) not in (5, 15, 30):
            raise TrackingError(400, "Share for 5, 15 or 30 minutes.")
        until = (now + timedelta(minutes=int(minutes))).replace(microsecond=0)
    elif not until or until <= now:
        raise TrackingError(400, "Choose how long to share your location for.")
    try:
        acc = max(0, min(5000, int(float(accuracy or 0))))
    except (TypeError, ValueError):
        acc = None
    tx.execute("""UPDATE tracking_sessions SET cust_lat = %s, cust_lng = %s, cust_accuracy_m = %s, cust_received_at = %s,
                         cust_shared_until = %s, seq = seq + 1 WHERE id = %s""",
               (round(float(lat), 6), round(float(lng), 6), acc, now, until, session["id"]))
    _bump_after_commit(tx)
    return {"sharedUntil": _iso(until), "visibleTo": "rider"}


def stop_customer_location(tx, session: dict | None) -> None:
    if session:
        tx.execute("""UPDATE tracking_sessions SET cust_lat = NULL, cust_lng = NULL, cust_accuracy_m = NULL,
                             cust_received_at = NULL, cust_shared_until = NULL, seq = seq + 1 WHERE id = %s""", (session["id"],))
        _bump_after_commit(tx)


# ------------------------------------------------------------------ views
def gps_state(s: dict | None, conf: dict, now: datetime) -> str:
    if not s:
        return "not_started"
    if s["status"] == "ended":
        return "ended"
    if s["status"] == "paused":
        return "paused"
    if s.get("last_received_at") and not s.get("on_campus"):
        return "approaching_campus"
    good = s.get("last_good_at")
    if not good:
        return "not_started" if not s.get("last_received_at") else "lost"
    age = (now - good).total_seconds()
    if age <= float(conf["tracking_stale_s"]):
        return "live"
    if age <= float(conf["tracking_lost_s"]):
        return "delayed"
    return "lost"


def _nearest_place_name(lat, lng) -> str | None:
    best = None
    for f in campus_geo.campus().places:
        g = f.get("geometry")
        if not g or g.get("type") != "Point":
            continue
        d = haversine_m(float(lat), float(lng), g["coordinates"][1], g["coordinates"][0])
        if best is None or d < best[0]:
            best = (d, f["properties"]["name"])
    return best[1] if best and best[0] < 250 else None


def _place(row: dict | None, point, name_fallback: str | None) -> dict | None:
    if not row and not point and not name_fallback:
        return None
    return {"name": (row or {}).get("name") or name_fallback, "lat": point[0] if point else None,
            "lng": point[1] if point else None, "geofenceM": int((row or {}).get("geofence_m") or 40)}


def view(q, order: dict, role: str, session: dict | None = None, job: dict | None = None) -> dict:
    """What `role` may see of the order's tracking. Filtering happens here, for REST and the stream alike."""
    conf = settings_of(q)
    now = now_ms()
    job = job or q("SELECT * FROM courier_jobs WHERE order_id = %s", (order["id"],))
    s = session if session is not None else (active_session(q, order["id"]) or latest_session(q, order["id"]))
    if s and job and role != "admin" and s["courier_id"] != job.get("courier_id") and s["status"] != "ended":
        s = None  # a session that doesn't belong to the current assignment shows nothing
    state = gps_state(s, conf, now) if s else ("not_started" if job and job.get("courier_id") else "no_rider")
    stage = s["stage"] if s else ("to_dropoff" if job and job["status"] == "picked" else None)
    rider_row = q("SELECT id, name, vehicle_mode FROM users WHERE id = %s", (job["courier_id"],)) if job and job.get("courier_id") else None
    t = targets(q, order)
    before_pickup = stage in (None, "to_pickup", "at_pickup") and (not job or job["status"] != "picked")
    position = None
    if s and s["status"] == "active" and state in ("live", "delayed") and s.get("on_campus") and s.get("last_lat") is not None:
        position = {"lat": float(s["last_lat"]), "lng": float(s["last_lng"]), "accuracyM": s.get("last_accuracy_m"),
                    "heading": s.get("last_heading"), "receivedAt": _iso(s.get("last_good_at"))}
    route = json.loads(s["route_geojson"]) if s and s.get("route_geojson") else None
    out = {
        "orderId": order["id"], "orderStatus": order["status"], "stage": stage, "gpsState": state,
        "seq": int(s["seq"]) if s else 0, "sessionId": s["id"] if s and role in ("rider", "admin") else None,
        "assignmentNo": int(s["assignment_no"]) if s else None,
        "rider": ({"name": rider_row["name"], "initials": "".join(w[0] for w in rider_row["name"].split()[:2]).upper(),
                   "vehicleMode": rider_row.get("vehicle_mode")} if rider_row else None),
        "riderPosition": position,
        "lastSeenNear": (_nearest_place_name(s["anchor_lat"], s["anchor_lng"]) if s and state == "lost" and s.get("anchor_lat") is not None else None),
        "pickup": _place(t["pickup"], t["pickupShown"], job["pickup_from"] if job else None),
        "remainingM": s.get("remaining_m") if s else None,
        "etaAt": _iso(s.get("eta_at")) if s and state in ("live", "delayed", "approaching_campus") else None,
        "serverTime": _iso(now),
    }
    if out["etaAt"]:
        out["etaMinutes"] = max(1, math.ceil((s["eta_at"] - now).total_seconds() / 60))
    if role in ("customer", "rider", "admin"):
        drop_name = (t["dropRow"] or {}).get("name") or order.get("destination")
        out["dropoff"] = {"name": drop_name, "lat": t["dropoff"][0] if t["dropoff"] else None,
                          "lng": t["dropoff"][1] if t["dropoff"] else None}
        out["route"] = ({"version": int(s["route_version"]), "coordinates": route["coordinates"], "distanceM": route["distanceM"],
                         "approximate": route.get("approximate", False)} if route else None)
        out["routeAvailable"] = bool(route)
        # Before pickup, the next leg (canteen -> customer) too, drawn faint: the whole trip at a glance.
        out["nextRoute"] = next_leg(t, (rider_row or {}).get("vehicle_mode")) if before_pickup else None
    if role == "customer":
        _batch_for_customer(out, order, job, now)
        out["canCall"] = bool(job and job.get("courier_id") and job["status"] in ("accepted", "picked"))
        out["myLocationShare"] = {"until": _iso(s["cust_shared_until"]) if s and s.get("cust_shared_until") and s["cust_shared_until"] > now else None}
    if role == "rider":
        out["dropoff"]["note"] = order.get("drop_note")
        shared = None
        if s and s.get("cust_lat") is not None and s.get("cust_shared_until") and s["cust_shared_until"] > now:
            shared = {"lat": float(s["cust_lat"]), "lng": float(s["cust_lng"]), "accuracyM": s.get("cust_accuracy_m"),
                      "receivedAt": _iso(s.get("cust_received_at")), "until": _iso(s["cust_shared_until"])}
        out["customerShared"] = shared
        out["settings"] = {"intervalMovingS": int(conf["tracking_interval_moving_s"]),
                           "intervalIdleS": int(conf["tracking_interval_idle_s"]),
                           "consentVersion": str(conf["tracking_consent_version"])}
        out["status"] = s["status"] if s else None
        out["flags"] = sorted(_flags(s)) if s else []
    if role == "cafeteria":
        # Never the destination, the customer, or anything after pickup.
        out.pop("remainingM", None)
        out["etaAt"] = None
        out.pop("etaMinutes", None)
        if not before_pickup:
            out["riderPosition"] = None
        if before_pickup and s and s.get("remaining_m") is not None and state in ("live", "delayed"):
            v = _speed((rider_row or {}).get("vehicle_mode"))
            out["etaMinutes"] = max(1, math.ceil(s["remaining_m"] / v / 60))  # to the counter, not the customer
        out["destinationName"] = (t["dropRow"] or {}).get("name")
    return out


# ------------------------------------------------------------------ several deliveries at once
def share_with_other_jobs(rider: dict, posted_job_id: str, fixes: list, consent_version) -> int:
    """Feed the fixes the rider just sent for one delivery to their other live deliveries.

    The rider agreed to location sharing (same notice version) for the delivery they are sharing
    from, so their other live deliveries start sharing too. Each one runs in its own transaction:
    a failure on one (ended meanwhile, cancelled, a bad state) is skipped and changes nothing else.
    Returns how many other deliveries took the fixes."""
    from db import query, transaction
    others = query("""SELECT id FROM courier_jobs WHERE courier_id = %s AND status IN ('accepted', 'picked')
                      AND id <> %s ORDER BY accepted_at, id""", (rider["id"], posted_job_id))
    done = 0
    for row in others:
        try:
            with transaction() as tx:
                job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s FOR UPDATE", (row["id"],))
                if not job or job["courier_id"] != rider["id"] or job["status"] not in ("accepted", "picked"):
                    continue
                order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],))
                s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE",
                                 (order["id"],))
                if not s or s["courier_id"] != rider["id"]:
                    stopped = tx.query_one(
                        """SELECT 1 FROM tracking_sessions WHERE order_id = %s AND courier_id = %s
                           AND end_reason = 'rider_stopped' AND assignment_no = %s""",
                        (order["id"], rider["id"], assignment_no(tx.query_one, job["id"])))
                    if stopped:
                        continue  # the rider stopped sharing for this delivery: respect it
                    s = start(tx, job, order, rider, consent_version)
                if s["status"] != "active":
                    continue  # the rider paused or stopped sharing for this one
                ingest(tx, s, rider, fixes)
                done += 1
        except TrackingError:
            continue
    return done


def _batch_for_customer(out: dict, order: dict, job: dict | None, now: datetime) -> None:
    """The rider holds other deliveries too: say how many stops come first and when they should reach
    this customer. While the rider's next stop is another customer's door, the rider's position and
    route are hidden, so nobody can work out where another customer is."""
    out["batch"] = None
    if not job or not job.get("courier_id") or job["status"] not in ("accepted", "picked"):
        return
    try:
        import batching
        from db import query
        b = batching.customer_batch_view(query, order["id"], job["courier_id"], now.replace(microsecond=0))
    except Exception:  # noqa: BLE001 - the batch line is extra; never break the customer's tracking
        b = None
    if not b:
        return
    out["batch"] = {"stopsBefore": b["stopsBefore"], "deliveriesBefore": b["deliveriesBefore"],
                    "nextIsYours": b["nextIsYours"], "approximate": True,
                    "arriveAt": _iso(b["arriveAt"]) if b.get("arriveAt") else None}
    if b["busyElsewhere"]:
        out["riderPosition"] = None
        out["route"] = None
        out["routeAvailable"] = False
        out["lastSeenNear"] = None
    arrive = b.get("arriveAt")
    if arrive and arrive > now and not (b["nextIsYours"] and out.get("etaAt")):
        out["etaAt"] = _iso(arrive)
        out["etaMinutes"] = max(1, math.ceil((arrive - now.replace(tzinfo=None)).total_seconds() / 60))
