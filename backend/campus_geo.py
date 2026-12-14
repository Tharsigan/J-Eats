"""Campus geography: boundary, restricted areas, gates, the path network and the router.

Data lives in versioned files (reviewed like code), loaded once per process and
reloaded when a file changes:

    backend/data/campus_boundary.geojson    campus outline (hides off-campus rider positions)
    backend/data/campus_restricted.geojson  areas riders may not enter (routes avoid them)
    backend/data/campus_gates.geojson       gates
    backend/data/campus_paths.geojson       roads and paths (OpenStreetMap) the router uses
    backend/data/campus_places.geojson      places with verification status (tools/campus-geo/)

Places used at run time come from the `campus_locations` table, and only rows
with coordinates (verified places) are used for routing, drop-off and geofences.
`python campus_geo.py --load` copies the verified places from campus_places.geojson
into the table; it never copies an unverified estimate.

Routing: A* over the path network, filtered by vehicle mode. The start and end
are joined to the nearest permitted path; a join longer than APPROX_JOIN_M is
marked approximate (drawn dotted). No path -> None ("route unavailable"); the
router never draws a straight canteen-to-customer line.
"""
from __future__ import annotations

import heapq
import json
import logging
import math
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

from geo import haversine_m, point_in_geometry, project

log = logging.getLogger("jeats.campus_geo")

DATA_DIR = Path(__file__).with_name("data")
FILES = ("campus_boundary.geojson", "campus_restricted.geojson", "campus_gates.geojson",
         "campus_paths.geojson", "campus_places.geojson")
MAX_JOIN_M = 250          # farther than this from any path: no route
APPROX_JOIN_M = 60        # joins longer than this are drawn as approximate
MODE_SPEED = {"walk": 1.3, "bicycle": 4.0, "motorbike": 6.0, "other": 1.3}
NO_MOTOR = {"footway", "path", "steps", "pedestrian", "cycleway"}
NO_BIKE = {"steps"}
ATTRIBUTION = "© OpenStreetMap contributors"


@dataclass
class Edge:
    a: int
    b: int
    length: float
    cls: str | None
    restricted: bool


@dataclass
class Campus:
    boundary: list = field(default_factory=list)     # GeoJSON geometries
    restricted: list = field(default_factory=list)
    gates: list = field(default_factory=list)
    nodes: list = field(default_factory=list)        # [(lat, lng)]
    edges: list = field(default_factory=list)        # [Edge]
    adj: dict = field(default_factory=dict)          # node -> [(edge index, other node)]
    places: list = field(default_factory=list)       # campus_places features
    paths: list = field(default_factory=list)        # path features as read (for drawing the map)
    meta: dict = field(default_factory=dict)

    # ------------------------------------------------------------ areas
    def on_campus(self, lat: float, lng: float) -> bool:
        """Inside the campus outline. Without an outline nothing counts as campus (privacy-safe)."""
        return any(point_in_geometry(lat, lng, g) for g in self.boundary)

    def in_restricted(self, lat: float, lng: float) -> bool:
        return any(point_in_geometry(lat, lng, g) for g in self.restricted)

    # ------------------------------------------------------------ network
    def _allowed(self, e: Edge, mode: str) -> bool:
        if e.restricted:
            return False
        if mode == "motorbike" and (e.cls or "") in NO_MOTOR:
            return False
        if mode == "bicycle" and (e.cls or "") in NO_BIKE:
            return False
        return True

    def snap(self, lat: float, lng: float, mode: str = "walk"):
        """Nearest point on a permitted edge: (edge index, t, lat, lng, distance m) or None."""
        best = None
        for i, e in enumerate(self.edges):
            if not self._allowed(e, mode):
                continue
            a, b = self.nodes[e.a], self.nodes[e.b]
            # cheap reject: both ends far away
            if min(abs(a[0] - lat), abs(b[0] - lat)) > 0.004 or min(abs(a[1] - lng), abs(b[1] - lng)) > 0.004:
                if not (min(a[0], b[0]) - 0.004 <= lat <= max(a[0], b[0]) + 0.004
                        and min(a[1], b[1]) - 0.004 <= lng <= max(a[1], b[1]) + 0.004):
                    continue
            t, plat, plng = project(lat, lng, a, b)
            d = haversine_m(lat, lng, plat, plng)
            if best is None or d < best[4]:
                best = (i, t, plat, plng, d)
        return best

    def route(self, start: tuple[float, float], end: tuple[float, float], mode: str = "walk") -> dict | None:
        """Shortest permitted route. Returns {coordinates [[lng, lat]...], distanceM, approximate} or None."""
        mode = mode if mode in MODE_SPEED else "walk"
        s, t = self.snap(*start, mode), self.snap(*end, mode)
        if not s or not t or s[4] > MAX_JOIN_M or t[4] > MAX_JOIN_M:
            return None
        S, T = -1, -2  # virtual nodes on the snapped edges
        pts = {S: (s[2], s[3]), T: (t[2], t[3])}

        def coord(n):
            return pts[n] if n < 0 else self.nodes[n]

        def neighbours(n):
            if n == S or n == T:
                snapped = s if n == S else t
                e = self.edges[snapped[0]]
                out = [(e.a, e.length * snapped[1]), (e.b, e.length * (1 - snapped[1]))]
                if s[0] == t[0] and n == S:
                    out.append((T, e.length * abs(t[1] - s[1])))
                return out
            out = []
            for ei, other in self.adj.get(n, ()):
                e = self.edges[ei]
                if self._allowed(e, mode):
                    out.append((other, e.length))
            for snapped, virt in ((s, S), (t, T)):
                e = self.edges[snapped[0]]
                if n == e.a:
                    out.append((virt, e.length * snapped[1]))
                elif n == e.b:
                    out.append((virt, e.length * (1 - snapped[1])))
            return out

        goal = coord(T)
        dist = {S: 0.0}
        prev: dict = {}
        heap = [(haversine_m(*coord(S), *goal), S)]
        seen = set()
        while heap:
            _, n = heapq.heappop(heap)
            if n in seen:
                continue
            if n == T:
                break
            seen.add(n)
            for m, w in neighbours(n):
                nd = dist[n] + w
                if nd < dist.get(m, math.inf):
                    dist[m] = nd
                    prev[m] = n
                    heapq.heappush(heap, (nd + haversine_m(*coord(m), *goal), m))
        if T not in dist:
            return None
        path, n = [T], T
        while n != S:
            n = prev[n]
            path.append(n)
        path.reverse()
        line = [[start[1], start[0]]] + [[coord(n)[1], coord(n)[0]] for n in path] + [[end[1], end[0]]]
        dedup = [line[0]] + [p for i, p in enumerate(line[1:], 1) if p != line[i - 1]]
        total = dist[T] + s[4] + t[4]
        return {"coordinates": [[round(x, 6), round(y, 6)] for x, y in dedup], "distanceM": int(round(total)),
                "approximate": bool(s[4] > APPROX_JOIN_M or t[4] > APPROX_JOIN_M),
                "joinM": [int(round(s[4])), int(round(t[4]))]}

    def progress(self, coords: list, lat: float, lng: float) -> tuple[float, float]:
        """(distance from the route m, remaining length m) for a position against a route line."""
        best = (math.inf, 0.0, 0)
        for i in range(len(coords) - 1):
            a, b = (coords[i][1], coords[i][0]), (coords[i + 1][1], coords[i + 1][0])
            tt, plat, plng = project(lat, lng, a, b)
            d = haversine_m(lat, lng, plat, plng)
            if d < best[0]:
                best = (d, tt, i)
        d, tt, i = best
        if i >= len(coords) - 1 or not math.isfinite(d):
            return d, 0.0
        a, b = (coords[i][1], coords[i][0]), (coords[i + 1][1], coords[i + 1][0])
        rest = haversine_m(*a, *b) * (1 - tt)
        rest += sum(haversine_m(coords[j][1], coords[j][0], coords[j + 1][1], coords[j + 1][0])
                    for j in range(i + 1, len(coords) - 1))
        return d, rest


# ------------------------------------------------------------------ loading
_cache: dict = {}
_lock = threading.Lock()


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"type": "FeatureCollection", "features": []}


def _build(folder: Path) -> Campus:
    c = Campus()
    c.boundary = [f["geometry"] for f in _read(folder / "campus_boundary.geojson")["features"] if f.get("geometry")]
    c.restricted = [f["geometry"] for f in _read(folder / "campus_restricted.geojson")["features"] if f.get("geometry")]
    c.gates = [f for f in _read(folder / "campus_gates.geojson")["features"] if f.get("geometry")]
    places = _read(folder / "campus_places.geojson")
    c.places, c.meta = places.get("features", []), places.get("metadata", {})
    index: dict = {}

    def node(lng: float, lat: float) -> int:
        key = (round(lat, 7), round(lng, 7))
        if key not in index:
            index[key] = len(c.nodes)
            c.nodes.append((lat, lng))
        return index[key]

    for f in _read(folder / "campus_paths.geojson")["features"]:
        g = f.get("geometry") or {}
        lines = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", []) if g.get("type") == "MultiLineString" else []
        props = f.get("properties") or {}
        if lines:
            c.paths.append({"type": "Feature", "properties": {"class": props.get("class")}, "geometry": g})
        for line in lines:
            for p, q in zip(line, line[1:]):
                a, b = node(p[0], p[1]), node(q[0], q[1])
                if a == b:
                    continue
                la, lb = c.nodes[a], c.nodes[b]
                mid = ((la[0] + lb[0]) / 2, (la[1] + lb[1]) / 2)
                restricted = props.get("access") == "restricted" or c.in_restricted(*mid)
                c.edges.append(Edge(a, b, haversine_m(*la, *lb), props.get("class"), restricted))
                ei = len(c.edges) - 1
                c.adj.setdefault(a, []).append((ei, b))
                c.adj.setdefault(b, []).append((ei, a))
    return c


def campus(folder: str | Path | None = None) -> Campus:
    """The campus data for `folder` (default backend/data, or CAMPUS_DATA_DIR), reloaded when a file changes."""
    if folder is None:
        try:
            from flask import current_app
            folder = current_app.config.get("CAMPUS_DATA_DIR") or DATA_DIR
        except RuntimeError:
            folder = os.getenv("CAMPUS_DATA_DIR") or DATA_DIR
    folder = Path(folder)
    stamp = tuple((folder / f).stat().st_mtime_ns if (folder / f).exists() else 0 for f in FILES)
    with _lock:
        hit = _cache.get(str(folder))
        if hit and hit[0] == stamp:
            return hit[1]
        built = _build(folder)
        _cache[str(folder)] = (stamp, built)
        return built


# ------------------------------------------------------------------ places in the database
def point_of(row: dict | None) -> tuple[float, float] | None:
    """Where a rider goes for a campus_locations row: its entrance, else its point. None when unverified."""
    if not row:
        return None
    if row.get("entrance_lat") is not None and row.get("entrance_lng") is not None:
        return float(row["entrance_lat"]), float(row["entrance_lng"])
    if row.get("lat") is not None and row.get("lng") is not None:
        return float(row["lat"]), float(row["lng"])
    return None


def vendor_location(q, vendor_id: str) -> dict | None:
    """The canteen's campus_locations row (with coordinates or not)."""
    return q("""SELECT * FROM campus_locations WHERE vendor_id = %s AND kind = 'cafeteria' AND active = TRUE
                ORDER BY (lat IS NULL), sort_order LIMIT 1""", (vendor_id,))


def map_point(place: dict) -> tuple[float, float, bool] | None:
    """Where a campus_places feature is: (lat, lng, from_campus_map).

    Places matched to OpenStreetMap use that point. The others use their spot on the university's
    own campus map, converted to coordinates by the georeference (owner-confirmed as the true
    locations, 13 Dec 2026).
    """
    g = place.get("geometry")
    if g and g.get("type") == "Point":
        return g["coordinates"][1], g["coordinates"][0], False
    est = (place.get("properties") or {}).get("georeferenced_estimate")
    if est and est.get("lat") is not None and est.get("lng") is not None:
        return float(est["lat"]), float(est["lng"]), True
    return None


def nearest_place_name(lat: float, lng: float, within: float = 150) -> str | None:
    """The name of the campus place closest to a point, within `within` metres; None when nothing is near.

    Every named place counts, verified or placed from the campus map (map_point): with only the
    verified ones, a spot beside the New FMSC Building was named after Bandaranayake Hall, 150 m away.
    """
    best = None
    for f in campus().places:
        pt = map_point(f)
        name = (f.get("properties") or {}).get("name")
        if not pt or not name:
            continue
        d = haversine_m(float(lat), float(lng), pt[0], pt[1])
        if best is None or d < best[0]:
            best = (d, name)
    return best[1] if best and best[0] <= within else None


def vendor_map_point(vendor_id: str | None, c: "Campus | None" = None) -> tuple[float, float, bool] | None:
    """The canteen's spot on the campus map (verified or estimated), by vendor id."""
    if not vendor_id:
        return None
    for f in (c or campus()).places:
        p = f.get("properties") or {}
        if p.get("category") == "canteen" and p.get("vendorId") == vendor_id:
            return map_point(f)
    return None


def order_dropoff(order: dict) -> tuple[float, float] | None:
    if order.get("drop_lat") is not None and order.get("drop_lng") is not None:
        return float(order["drop_lat"]), float(order["drop_lng"])
    return None


def load_verified_places(tx, folder: str | Path | None = None, actor_id: str | None = None) -> dict:
    """Copy VERIFIED places from campus_places.geojson into campus_locations. Never copies estimates.

    Canteens are matched by vendor id (rows for missing canteens are created), other places by place_key.
    Returns counts. Places not verified are left as they are (an admin may have set them by hand).
    """
    from common import utcnow
    data = _read(Path(folder or DATA_DIR) / "campus_places.geojson")
    counts = {"updated": 0, "created": 0, "skipped_unverified": 0}
    for f in data.get("features", []):
        p = f.get("properties") or {}
        g = f.get("geometry")
        if p.get("status") != "verified" or not g or g.get("type") != "Point":
            counts["skipped_unverified"] += 1
            continue
        lng, lat = g["coordinates"]
        vendor = p.get("vendorId")
        row = (tx.query_one("SELECT id FROM campus_locations WHERE vendor_id = %s AND kind = 'cafeteria' ORDER BY sort_order LIMIT 1",
                            (vendor,)) if vendor else None) or tx.query_one(
            "SELECT id FROM campus_locations WHERE place_key = %s", (p["id"],))
        if row:
            tx.execute("""UPDATE campus_locations SET lat = %s, lng = %s, place_key = %s, geo_source = 'osm',
                                 geo_updated_by = %s, geo_updated_at = %s WHERE id = %s""",
                       (lat, lng, p["id"], actor_id, utcnow(), row["id"]))
            counts["updated"] += 1
        else:
            if vendor and not tx.query_one("SELECT 1 FROM vendors WHERE id = %s", (vendor,)):
                vendor = None
            tx.execute("""INSERT INTO campus_locations (id, name, kind, x, y, vendor_id, show_on_map, sort_order,
                                 match_priority, lat, lng, place_key, geo_source, geo_updated_by, geo_updated_at)
                          VALUES (%s, %s, %s, 0, 0, %s, FALSE, 300, 300, %s, %s, %s, 'osm', %s, %s)""",
                       (("g_" + p["id"])[:40], p["name"][:120], "cafeteria" if p.get("category") == "canteen" else "pickup",
                        vendor, lat, lng, p["id"], actor_id, utcnow()))
            counts["created"] += 1
    return counts


def public_geo(c: "Campus") -> dict:
    """The parts of /api/campus/geo that need no database: outline, restricted areas, gates,
    paths, and a label for EVERY place on the university's campus map: OpenStreetMap-matched places
    at that point (source "osm"), the rest at their spot on the campus map (source "campus_map"). Shared by the API route and the
    static copy the browser demo uses (frontend public/campus-geo.json)."""
    props = lambda f: f.get("properties") or {}  # noqa: E731
    return {
        "boundary": c.boundary, "restricted": c.restricted,
        "gates": [{"name": props(g).get("name"), "lng": g["geometry"]["coordinates"][0], "lat": g["geometry"]["coordinates"][1]}
                  for g in c.gates if g["geometry"]["type"] == "Point"],
        "labels": [{"id": props(f)["id"], "name": props(f)["name"], "category": props(f)["category"],
                    "vendorId": props(f).get("vendorId"), "lat": pt[0], "lng": pt[1], "source": "campus_map" if pt[2] else "osm"}
                   for f in c.places if props(f).get("category") != "area" and (pt := map_point(f))],
        "areas": [{"id": props(f)["id"], "name": props(f)["name"], "geometry": f["geometry"],
                   "labelPoint": props(f).get("label_point")}
                  for f in c.places if props(f).get("category") == "area" and f.get("geometry")],
        "paths": {"type": "FeatureCollection", "features": c.paths},
        "unverifiedPlaces": [props(f)["name"] for f in c.places
                             if props(f).get("status") != "verified" and props(f).get("category") != "area"],
        "attribution": ATTRIBUTION,
    }


def static_geo(folder: str | Path | None = None) -> dict:
    """public_geo() plus the canteens and places that are VERIFIED in campus_places.geojson, in the
    /api/campus/geo shape. No drop-off points: those are chosen by admins in the database."""
    c = campus(folder or DATA_DIR)
    out = public_geo(c)
    locations = []
    for f in c.places:
        p = f.get("properties") or {}
        g = f.get("geometry")
        if p.get("status") != "verified" or not g or g.get("type") != "Point":
            continue
        lng, lat = g["coordinates"]
        locations.append({"id": "g_" + p["id"], "name": p["name"], "kind": "cafeteria" if p.get("category") == "canteen" else "pickup",
                          "placeKey": p["id"], "vendorId": p.get("vendorId"), "isDropoff": False, "lat": lat, "lng": lng,
                          "entrance": {"lat": lat, "lng": lng}, "geofenceM": 40, "verified": True, "source": "osm"})
    out["locations"] = locations
    out["dropoffs"] = []
    return out


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Campus geography tools.")
    parser.add_argument("--load", action="store_true", help="copy verified places from data/campus_places.geojson into the database")
    parser.add_argument("--route", nargs=4, type=float, metavar=("LAT1", "LNG1", "LAT2", "LNG2"), help="print a route")
    parser.add_argument("--export-public", metavar="PATH", help="write the static campus map JSON the browser demo uses")
    args = parser.parse_args(argv)
    if args.export_public:
        Path(args.export_public).write_text(json.dumps(static_geo(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return 0
    if args.route:
        r = campus(DATA_DIR).route((args.route[0], args.route[1]), (args.route[2], args.route[3]))
        print(json.dumps(r and {k: v for k, v in r.items() if k != "coordinates"} | {"points": len(r["coordinates"])}))
        return 0
    if args.load:
        from app import create_app
        from config import Config
        from db import transaction

        class CliConfig(Config):
            EMAIL_WORKER = False
            BACKGROUND_JOBS = False

        with create_app(CliConfig).app_context():
            with transaction() as tx:
                print(load_verified_places(tx))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
