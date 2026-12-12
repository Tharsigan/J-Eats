"""Small geometry helpers for campus-scale distances (a few km).

Coordinates are (lat, lng) in degrees. Distances are metres. An equirectangular
projection around the point of interest is accurate to well under a metre at
campus scale, which is all the tracking code needs.
"""
from __future__ import annotations

import math

R = 6_371_008.8


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def _xy(lat: float, lng: float, lat0: float) -> tuple[float, float]:
    k = math.pi / 180 * R
    return lng * k * math.cos(math.radians(lat0)), lat * k


def project(lat: float, lng: float, a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float, float]:
    """Closest point to (lat, lng) on segment a-b (each (lat, lng)). Returns (t 0..1, lat, lng)."""
    lat0 = (a[0] + b[0]) / 2
    px, py = _xy(lat, lng, lat0)
    ax, ay = _xy(a[0], a[1], lat0)
    bx, by = _xy(b[0], b[1], lat0)
    dx, dy = bx - ax, by - ay
    seg = dx * dx + dy * dy
    t = 0.0 if seg == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg))
    return t, a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def point_in_ring(lat: float, lng: float, ring: list) -> bool:
    """Ray casting. `ring` is a GeoJSON ring: [[lng, lat], ...]."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-300) + xi:
            inside = not inside
        j = i
    return inside


def point_in_geometry(lat: float, lng: float, geom: dict | None) -> bool:
    """True when the point is inside a GeoJSON Polygon or MultiPolygon (holes respected)."""
    if not geom:
        return False
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"] if geom["type"] == "MultiPolygon" else []
    for rings in polys:
        if rings and point_in_ring(lat, lng, rings[0]) and not any(point_in_ring(lat, lng, h) for h in rings[1:]):
            return True
    return False


def line_length_m(coords: list) -> float:
    """Length of a GeoJSON LineString coordinate list ([[lng, lat], ...])."""
    return sum(haversine_m(a[1], a[0], b[1], b[0]) for a, b in zip(coords, coords[1:]))


def valid_lat_lng(lat, lng) -> bool:
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    return (math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180
            and not (lat == 0 and lng == 0))
