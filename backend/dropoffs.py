"""Where a delivery is dropped: a verified drop-off point or a pin the customer placed.

Three ways the customer chooses (checkout and "change drop-off"):
  * their current location (the default)  -> a pin
  * a spot they set on the map            -> a pin
  * a place they searched for             -> a drop-off point, or a pin on that place

A pin becomes a drop-off point when one is within SNAP_DROPOFF_M. Otherwise it is
moved onto the nearest campus path (at most SNAP_PATH_M away), so a rider is never
sent somewhere they can't walk or ride to. Pins must be on campus and outside
restricted areas. The server always resolves again: a position from the browser
is never stored as sent.
"""
from __future__ import annotations

import campus_geo
from db import query, query_one
from geo import haversine_m, valid_lat_lng

SNAP_DROPOFF_M = 60
SNAP_PATH_M = 60
SNAP_PLACE_M = 150   # a searched building: its centre can sit far from the nearest mapped path


class DropoffError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def nearest_place_name(lat: float, lng: float, within: float = 150) -> str | None:
    best = None
    for f in campus_geo.campus().places:
        g = f.get("geometry")
        if not g or g.get("type") != "Point":
            continue
        d = haversine_m(lat, lng, g["coordinates"][1], g["coordinates"][0])
        if best is None or d < best[0]:
            best = (d, f["properties"]["name"])
    return best[1] if best and best[0] <= within else None


def point(loc_id: str) -> dict:
    """A named drop-off point with verified coordinates."""
    row = query_one("SELECT * FROM campus_locations WHERE id = %s AND active = TRUE AND is_dropoff = TRUE", (loc_id,))
    p = campus_geo.point_of(row)
    if not p:
        raise DropoffError("unknown_dropoff", "That drop-off point isn't available. Choose another.")
    return {"kind": "dropoff", "locationId": row["id"], "name": row["name"], "lat": p[0], "lng": p[1]}


def pin(lat, lng, place: bool = False) -> dict:
    """Resolve a pin: the nearest drop-off point within 60 m, else the nearest path point within 60 m
    (150 m for a building chosen from search, whose point is its centre)."""
    if not valid_lat_lng(lat, lng):
        raise DropoffError("bad_position", "That position is malformed.")
    lat, lng = float(lat), float(lng)
    c = campus_geo.campus()
    if not c.on_campus(lat, lng):
        raise DropoffError("outside_campus", "That spot isn't on campus. Deliveries are inside the university only.")
    if c.in_restricted(lat, lng):
        raise DropoffError("restricted_area", "Riders can't go there. Choose a spot outside this area.")
    best = None
    for r in query("SELECT * FROM campus_locations WHERE active = TRUE AND is_dropoff = TRUE AND lat IS NOT NULL"):
        p = campus_geo.point_of(r)
        d = haversine_m(lat, lng, *p)
        if best is None or d < best[0]:
            best = (d, r, p)
    if best and best[0] <= SNAP_DROPOFF_M:
        return {"kind": "dropoff", "locationId": best[1]["id"], "name": best[1]["name"], "lat": best[2][0],
                "lng": best[2][1], "movedM": int(best[0])}
    snapped = c.snap(lat, lng, "walk")
    if not snapped or snapped[4] > (SNAP_PLACE_M if place else SNAP_PATH_M):
        raise DropoffError("no_access_point", "That spot is too far from any path a rider can use. Move the pin closer to a road or walkway.")
    near = nearest_place_name(lat, lng) if place else nearest_place_name(snapped[2], snapped[3])
    return {"kind": "pin", "locationId": None, "name": f"Near {near}" if near else "Pin on the campus map",
            "lat": round(snapped[2], 6), "lng": round(snapped[3], 6), "movedM": int(snapped[4])}


def from_body(body: dict) -> dict | None:
    """{dropLocationId} or {dropPin: {lat, lng}} -> resolved drop-off, None when neither was sent."""
    if body.get("dropLocationId"):
        return point(str(body["dropLocationId"]))
    p = body.get("dropPin")
    if isinstance(p, dict):
        return pin(p.get("lat"), p.get("lng"), bool(p.get("place")))
    return None
