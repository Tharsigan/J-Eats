"""Live delivery tracking, campus geography and rider contact.

Campus
GET  /api/campus/geo                         public: outline, verified places, drop-off points, gates, attribution
GET  /api/campus/dropoffs                    signed in: drop-off points with coordinates
POST /api/campus/dropoff/resolve             customer {lat, lng} -> the drop-off point a pin snaps to (60 m)
PUT  /api/admin/campus/locations/<id>/geo    admin {lat, lng, entranceLat?, entranceLng?, isDropoff?, geofenceM?, name?}
POST /api/admin/campus/locations             admin {name, lat, lng, isDropoff} a new drop-off point
POST /api/admin/campus/load                  admin: copy VERIFIED places from backend/data/campus_places.geojson

Rider (the rider who holds the job now)
GET   /api/courier/jobs/<id>/tracking                 my tracking view (drop-off only after accepting)
POST  /api/courier/jobs/<id>/tracking/start           {consentVersion} start sharing (idempotent)
PATCH /api/courier/jobs/<id>/tracking                 {state: active|paused|stopped}
POST  /api/courier/jobs/<id>/tracking/locations       {fixes: [{lat, lng, accuracy, t, heading?, speed?}]} 1-10
POST  /api/courier/jobs/<id>/tracking/arrived         {lat?, lng?, accuracy?} "I'm at the counter" / "I've arrived"

Customer (own order)
GET    /api/orders/<id>/tracking                      what I may see (position only on campus and fresh)
PUT    /api/orders/<id>/dropoff                       {dropLocationId, dropNote?} change it before pickup
GET    /api/orders/<id>/rider-contact                 the current rider's phone (logged); 404 when none
PUT    /api/orders/<id>/my-location                   {lat, lng, accuracy, minutes?: 5|15|30} share with my rider
DELETE /api/orders/<id>/my-location                   stop sharing

Cafeteria
GET /api/cafeteria/riders/approaching                 riders coming to my counter (never destinations)

Nothing here changes an order's status or money. Not yours -> 404.
"""
from __future__ import annotations

import threading
import time

from flask import Blueprint, jsonify, request

import campus_geo
import phone as phones
import tracking
from auth import current_user, require_auth, require_role
from common import error, log_event, utcnow
from db import query, query_one, transaction
from geo import haversine_m, valid_lat_lng
from order_access import access
from tracking import TrackingError

bp = Blueprint("tracking", __name__)
SNAP_DROPOFF_M = 60


# ------------------------------------------------------------------ small in-memory rate limiter
class _Bucket:
    def __init__(self):
        self.lock = threading.Lock()
        self.hits: dict[str, list[float]] = {}

    def allow(self, key: str, limit: int, window: float) -> bool:
        now = time.monotonic()
        with self.lock:
            q = [t for t in self.hits.get(key, []) if now - t < window]
            if len(q) >= limit:
                self.hits[key] = q
                return False
            q.append(now)
            self.hits[key] = q
            if len(self.hits) > 20000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < 600}
            return True


def _limited(key: str, limit: int, window: float):
    """Per-process limiter for the busy live endpoints (one bucket set per app)."""
    from flask import current_app
    if not current_app.config.get("RATE_LIMITS_ENABLED", True):
        return None
    limits = current_app.extensions.setdefault("jeats_live_limits", _Bucket())
    if not limits.allow(key, limit, window):
        res = jsonify(error="Too many requests. Slow down a little.", code="rate_limited")
        res.headers["Retry-After"] = str(int(window))
        return res, 429
    return None


def _tracking_error(exc: TrackingError):
    body = {"error": str(exc)}
    if exc.code:
        body["code"] = exc.code
    return jsonify(body), exc.status


bp.register_error_handler(TrackingError, _tracking_error)


# ------------------------------------------------------------------ campus
def _location_json(r: dict) -> dict:
    point = campus_geo.point_of(r)
    return {"id": r["id"], "name": r["name"], "kind": r["kind"], "placeKey": r.get("place_key"),
            "vendorId": r.get("vendor_id"), "isDropoff": bool(r.get("is_dropoff")),
            "lat": float(r["lat"]) if r.get("lat") is not None else None,
            "lng": float(r["lng"]) if r.get("lng") is not None else None,
            "entrance": {"lat": point[0], "lng": point[1]} if point else None,
            "geofenceM": int(r.get("geofence_m") or 40), "verified": point is not None,
            "source": r.get("geo_source")}


@bp.get("/campus/geo")
def campus_geo_info():
    c = campus_geo.campus()
    rows = query("SELECT * FROM campus_locations WHERE active = TRUE AND lat IS NOT NULL ORDER BY sort_order, name")
    unverified = [f["properties"]["name"] for f in c.places
                  if (f.get("properties") or {}).get("status") != "verified" and (f.get("properties") or {}).get("category") != "area"]
    areas = [{"id": f["properties"]["id"], "name": f["properties"]["name"], "geometry": f["geometry"],
              "labelPoint": f["properties"].get("label_point")}
             for f in c.places if (f.get("properties") or {}).get("category") == "area" and f.get("geometry")]
    labels = [{"id": f["properties"]["id"], "name": f["properties"]["name"], "category": f["properties"]["category"],
               "lng": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]}
              for f in c.places if f.get("geometry") and f["geometry"]["type"] == "Point"]
    res = jsonify(
        boundary=c.boundary, restricted=c.restricted,
        gates=[{"name": g["properties"].get("name"), "lng": g["geometry"]["coordinates"][0], "lat": g["geometry"]["coordinates"][1]}
               for g in c.gates if g["geometry"]["type"] == "Point"],
        locations=[_location_json(r) for r in rows], labels=labels, areas=areas,
        dropoffs=[_location_json(r) for r in rows if r.get("is_dropoff")],
        paths={"type": "FeatureCollection", "features": c.paths},
        unverifiedPlaces=unverified, attribution=campus_geo.ATTRIBUTION,
    )
    res.headers["Cache-Control"] = "public, max-age=300"
    return res


@bp.get("/campus/dropoffs")
@require_auth
def dropoffs():
    rows = query("""SELECT * FROM campus_locations WHERE active = TRUE AND is_dropoff = TRUE AND lat IS NOT NULL
                    ORDER BY sort_order, name""")
    return jsonify([_location_json(r) for r in rows])


def resolve_pin(lat, lng) -> tuple[dict | None, str | None, str | None]:
    """(drop-off row, error code, message) for a customer's pin."""
    if not valid_lat_lng(lat, lng):
        return None, "bad_position", "That position is malformed."
    lat, lng = float(lat), float(lng)
    c = campus_geo.campus()
    if not c.on_campus(lat, lng):
        return None, "outside_campus", "Drop-off pins must be on campus."
    if c.in_restricted(lat, lng):
        return None, "restricted_area", "Riders can't go there. Choose a point outside this area."
    rows = query("SELECT * FROM campus_locations WHERE active = TRUE AND is_dropoff = TRUE AND lat IS NOT NULL")
    best = None
    for r in rows:
        p = campus_geo.point_of(r)
        d = haversine_m(lat, lng, *p)
        if best is None or d < best[0]:
            best = (d, r)
    if not best or best[0] > SNAP_DROPOFF_M:
        return None, "no_access_point", "Pins must be within 60 m of a drop-off point. Choose one from the list."
    return best[1], None, None


@bp.post("/campus/dropoff/resolve")
@require_role("customer")
def dropoff_resolve():
    hit = _limited(f"resolve:{current_user()['id']}", 30, 600)
    if hit:
        return hit
    body = request.get_json(silent=True) or {}
    row, code, msg = resolve_pin(body.get("lat"), body.get("lng"))
    if not row:
        return jsonify(error=msg, code=code), (400 if code == "bad_position" else 422)
    return jsonify(_location_json(row))


def _geo_body(body: dict) -> tuple[dict | None, str | None]:
    out = {}
    for key, col in (("lat", "lat"), ("lng", "lng"), ("entranceLat", "entrance_lat"), ("entranceLng", "entrance_lng")):
        if key in body:
            out[col] = body[key] if body[key] not in ("", None) else None
    if ("lat" in out) != ("lng" in out) or ("entrance_lat" in out) != ("entrance_lng" in out):
        return None, "Send latitude and longitude together."
    for a, b in (("lat", "lng"), ("entrance_lat", "entrance_lng")):
        if out.get(a) is not None and not valid_lat_lng(out[a], out[b]):
            return None, "Coordinates are out of range."
    if out.get("lat") is not None and not campus_geo.campus().on_campus(float(out["lat"]), float(out["lng"])) \
            and campus_geo.campus().boundary:
        return None, "That point is outside the campus outline."
    if "isDropoff" in body:
        out["is_dropoff"] = bool(body["isDropoff"])
    if "geofenceM" in body:
        try:
            g = int(body["geofenceM"])
        except (TypeError, ValueError):
            return None, "Geofence radius must be a whole number of metres."
        if not 15 <= g <= 150:
            return None, "Geofence radius must be 15 to 150 m."
        out["geofence_m"] = g
    if "name" in body:
        name = str(body.get("name") or "").strip()
        if not 1 <= len(name) <= 120:
            return None, "Name must be 1 to 120 characters."
        out["name"] = name
    if "active" in body:
        out["active"] = bool(body["active"])
    return out, None


@bp.put("/admin/campus/locations/<loc_id>/geo")
@require_role("admin")
def admin_set_geo(loc_id: str):
    admin = current_user()
    fields, err = _geo_body(request.get_json(silent=True) or {})
    if err:
        return error(400, err)
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM campus_locations WHERE id = %s FOR UPDATE", (loc_id,))
        if not row:
            return error(404, "Location not found.")
        if fields:
            if any(k in fields for k in ("lat", "lng", "entrance_lat", "entrance_lng")):
                fields.update(geo_source="surveyed", geo_updated_by=admin["id"], geo_updated_at=utcnow())
            sets = ", ".join(f"{k} = %s" for k in fields)
            tx.execute(f"UPDATE campus_locations SET {sets} WHERE id = %s", (*fields.values(), loc_id))
            log_event(tx, "info", f"Admin {admin['name']} updated campus location {loc_id}: {', '.join(sorted(fields))}")
        out = _location_json(tx.query_one("SELECT * FROM campus_locations WHERE id = %s", (loc_id,)))
    return jsonify(out)


@bp.post("/admin/campus/locations")
@require_role("admin")
def admin_add_location():
    from common import new_id
    admin = current_user()
    body = request.get_json(silent=True) or {}
    fields, err = _geo_body(body)
    if err:
        return error(400, err)
    if not fields.get("name") or fields.get("lat") is None:
        return error(400, "A drop-off point needs a name and its coordinates.")
    loc_id = new_id("loc")[:40]
    with transaction() as tx:
        tx.execute("""INSERT INTO campus_locations (id, name, kind, x, y, show_on_map, sort_order, match_priority, lat, lng,
                                                    entrance_lat, entrance_lng, is_dropoff, geofence_m, geo_source,
                                                    geo_updated_by, geo_updated_at)
                      VALUES (%s, %s, 'pickup', 0, 0, FALSE, 500, 500, %s, %s, %s, %s, %s, %s, 'surveyed', %s, %s)""",
                   (loc_id, fields["name"], fields["lat"], fields["lng"], fields.get("entrance_lat"), fields.get("entrance_lng"),
                    fields.get("is_dropoff", True), fields.get("geofence_m", 40), admin["id"], utcnow()))
        log_event(tx, "info", f"Admin {admin['name']} added campus location {loc_id} ({fields['name']})")
        out = _location_json(tx.query_one("SELECT * FROM campus_locations WHERE id = %s", (loc_id,)))
    return jsonify(out), 201


@bp.post("/admin/campus/load")
@require_role("admin")
def admin_load_places():
    admin = current_user()
    with transaction() as tx:
        counts = campus_geo.load_verified_places(tx, actor_id=admin["id"])
        log_event(tx, "info", f"Admin {admin['name']} loaded verified campus places: {counts}")
    return jsonify(counts)


# ------------------------------------------------------------------ rider
def _rider_job(tx, job_id: str, rider: dict, lock: bool = False):
    job = tx.query_one("SELECT * FROM courier_jobs WHERE id = %s" + (" FOR UPDATE" if lock else ""), (job_id,))
    if not job or job["courier_id"] != rider["id"] or job["status"] not in ("accepted", "picked"):
        return None, None
    order = tx.query_one("SELECT * FROM orders WHERE id = %s", (job["order_id"],))
    return job, order


@bp.get("/courier/jobs/<job_id>/tracking")
@require_role("courier")
def rider_view(job_id: str):
    rider = current_user()
    with transaction() as tx:
        job, order = _rider_job(tx, job_id, rider)
        if not job:
            return error(404, "This delivery isn't yours right now.")
        out = tracking.view(tx.query_one, order, "rider", job=job)
    return jsonify(out)


@bp.post("/courier/jobs/<job_id>/tracking/start")
@require_role("courier")
def rider_start(job_id: str):
    rider = current_user()
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        job, order = _rider_job(tx, job_id, rider, lock=True)
        if not job:
            return error(404, "This delivery isn't yours right now.")
        mode = body.get("vehicleMode")
        if mode in ("walk", "bicycle", "motorbike", "other"):
            tx.execute("UPDATE users SET vehicle_mode = %s WHERE id = %s", (mode, rider["id"]))
        session = tracking.start(tx, job, order, rider, body.get("consentVersion"))
        log_event(tx, "info", f"Rider {rider['name']} started location sharing for {order['id']}")
        out = tracking.view(tx.query_one, order, "rider", session=session, job=job)
    return jsonify(out)


@bp.patch("/courier/jobs/<job_id>/tracking")
@require_role("courier")
def rider_state(job_id: str):
    rider = current_user()
    state = (request.get_json(silent=True) or {}).get("state")
    with transaction() as tx:
        job, order = _rider_job(tx, job_id, rider)
        if not job:
            return error(404, "This delivery isn't yours right now.")
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order["id"],))
        s = tracking.set_state(tx, s, rider, state)
        log_event(tx, "info", f"Rider {rider['name']} set location sharing to {state} for {order['id']}")
        out = tracking.view(tx.query_one, order, "rider", session=s, job=job)
    return jsonify(out)


@bp.post("/courier/jobs/<job_id>/tracking/locations")
@require_role("courier")
def rider_locations(job_id: str):
    rider = current_user()
    hit = _limited(f"loc:{rider['id']}", 3, 6)  # about one post every 2 s, burst 3
    if hit:
        return hit
    fixes = (request.get_json(silent=True) or {}).get("fixes")
    with transaction() as tx:
        job, order = _rider_job(tx, job_id, rider)
        if not job:
            return error(404, "This delivery isn't yours right now.")
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order["id"],))
        result = tracking.ingest(tx, s, rider, fixes)
    return jsonify(result)


@bp.post("/courier/jobs/<job_id>/tracking/arrived")
@require_role("courier")
def rider_arrived(job_id: str):
    rider = current_user()
    with transaction() as tx:
        job, order = _rider_job(tx, job_id, rider)
        if not job:
            return error(404, "This delivery isn't yours right now.")
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order["id"],))
        s = tracking.manual_arrival(tx, s, rider, request.get_json(silent=True) or {})
        out = tracking.view(tx.query_one, order, "rider", session=s, job=job)
    return jsonify(out)


# ------------------------------------------------------------------ customer
def _own_order(order_id: str, user: dict):
    order = query_one("SELECT * FROM orders WHERE id = %s", (order_id,))
    return order if access(user, order) == "customer" else None


@bp.get("/orders/<order_id>/tracking")
@require_role("customer")
def customer_view(order_id: str):
    user = current_user()
    order = _own_order(order_id, user)
    if not order:
        return error(404, "Order not found.")
    return jsonify(tracking.view(query_one, order, "customer"))


@bp.put("/orders/<order_id>/dropoff")
@require_role("customer")
def change_dropoff(order_id: str):
    """{dropLocationId, dropNote?} Change the drop-off point before the rider collects the food."""
    from routes.orders import _dropoff_point
    import order_flow
    user = current_user()
    body = request.get_json(silent=True) or {}
    drop = _dropoff_point(str(body.get("dropLocationId") or ""))
    if not drop:
        return error(400, "That drop-off point isn't available. Choose another from the list.")
    note = str(body.get("dropNote") or "").strip()[:120] or None
    with transaction() as tx:
        order = tx.query_one("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        if access(user, order, tx.query_one) != "customer" or order["fulfillment"] != "delivery":
            return error(404, "Order not found.")
        if order["status"] not in ("placed", "accepted", "preparing", "ready"):
            return error(409, "Your rider already has the food. Message them instead.")
        lat, lng = drop["point"]
        tx.execute("""UPDATE orders SET drop_location_id = %s, drop_lat = %s, drop_lng = %s, drop_note = %s,
                             destination = %s WHERE id = %s""", (drop["id"], lat, lng, note, drop["name"][:160], order_id))
        order = tx.query_one("SELECT * FROM orders WHERE id = %s", (order_id,))
        job = tx.query_one("SELECT * FROM courier_jobs WHERE order_id = %s FOR UPDATE", (order_id,))
        if job and job["status"] in ("open", "accepted"):
            distance = order_flow.route_distance_m(tx, order)
            tx.execute("UPDATE courier_jobs SET drop_to = %s, distance_m = %s, route_distance_m = %s WHERE id = %s",
                       (drop["name"][:160], distance or 0, distance, job["id"]))
            if job["courier_id"]:
                from common import notify
                notify(tx, user_id=job["courier_id"], title=f"Drop-off changed · {order_id}",
                       body=f"The customer now wants it at {drop['name']}.", href="/courier/navigate", type="job_updated")
        log_event(tx, "info", f"Customer changed the drop-off of {order_id} to {drop['name']}")
    return jsonify(tracking.view(query_one, order, "customer"))


@bp.get("/orders/<order_id>/rider-contact")
@require_role("customer")
def rider_contact(order_id: str):
    user = current_user()
    hit = _limited(f"contact:{user['id']}", 10, 3600)
    if hit:
        return hit
    order = _own_order(order_id, user)
    job = query_one("SELECT * FROM courier_jobs WHERE order_id = %s", (order_id,)) if order else None
    if not order or not job or not job["courier_id"] or job["status"] not in ("accepted", "picked"):
        return error(404, "There is no rider on this order right now.")
    rider = query_one("SELECT name, phone FROM users WHERE id = %s", (job["courier_id"],))
    e164 = phones.normalize(rider and rider["phone"])
    if not e164:
        return error(404, "Your rider hasn't added a phone number. Use the chat instead.")
    with transaction() as tx:
        log_event(tx, "info", f"Customer {user['id']} viewed the rider phone for {order_id} ({phones.masked(e164)})")
    return jsonify(name=rider["name"], phone=e164, tel=f"tel:{e164}")


@bp.put("/orders/<order_id>/my-location")
@require_role("customer")
def share_my_location(order_id: str):
    user = current_user()
    hit = _limited(f"myloc:{user['id']}", 1, 9)
    if hit:
        return hit
    order = _own_order(order_id, user)
    if not order:
        return error(404, "Order not found.")
    body = request.get_json(silent=True) or {}
    with transaction() as tx:
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order_id,))
        job = tx.query_one("SELECT * FROM courier_jobs WHERE order_id = %s", (order_id,))
        if s and (not job or s["courier_id"] != job["courier_id"]):
            s = None
        out = tracking.share_customer_location(tx, s, body.get("lat"), body.get("lng"), body.get("accuracy"),
                                               body.get("minutes"))
    return jsonify(out)


@bp.delete("/orders/<order_id>/my-location")
@require_role("customer")
def stop_my_location(order_id: str):
    user = current_user()
    order = _own_order(order_id, user)
    if not order:
        return error(404, "Order not found.")
    with transaction() as tx:
        s = tx.query_one("SELECT * FROM tracking_sessions WHERE order_id = %s AND status <> 'ended' FOR UPDATE", (order_id,))
        tracking.stop_customer_location(tx, s)
    return jsonify(ok=True)


# ------------------------------------------------------------------ cafeteria
@bp.get("/cafeteria/riders/approaching")
@require_role("cafeteria")
def riders_approaching():
    user = current_user()
    if not user.get("vendor_id"):
        return jsonify([])
    rows = query(
        """SELECT o.* FROM orders o JOIN courier_jobs j ON j.order_id = o.id
           WHERE o.vendor_id = %s AND j.status IN ('accepted', 'picked') AND o.status IN ('accepted', 'preparing', 'ready', 'out_for_delivery')
           ORDER BY j.accepted_at""", (user["vendor_id"],))
    out = []
    for o in rows:
        v = tracking.view(query_one, o, "cafeteria")
        items = query_one("SELECT COALESCE(SUM(qty), 0) AS n FROM order_lines WHERE order_id = %s", (o["id"],))["n"]
        v["items"] = int(items)
        picked = query_one("SELECT picked_at FROM courier_jobs WHERE order_id = %s", (o["id"],))
        v["pickedUpAt"] = picked["picked_at"].isoformat() + "Z" if picked and picked.get("picked_at") else None
        out.append(v)
    return jsonify(out)
