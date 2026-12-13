"""Build public/campus-basemap.json: the building footprints and water the live tracking
map draws under the roads, so it reads like a real street map without any tile server.

Input: Overture Maps rows fetched with overture.py into /tmp/geodata (buildings.json, water.json),
for the bbox (79.896, 6.848, 79.910, 6.8585). Kept: everything within ~275 m of the campus outline
(the same area campus_paths.geojson covers). Geometry only, simplified to ~0.5 m, 6 decimals.
"""
import json
import sys
from pathlib import Path

from shapely.geometry import mapping, shape

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/geodata")
hull = shape(json.loads((ROOT / "backend/data/campus_boundary.geojson").read_text())["features"][0]["geometry"])
area = hull.buffer(0.0025)


def r6(geom):
    def walk(c):
        return [walk(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], 6), round(c[1], 6)]
    g = mapping(geom)
    return {"type": g["type"], "coordinates": walk(g["coordinates"])}


feats = []
for row in json.loads((SRC / "buildings.json").read_text()):
    g = shape(row["geometry"])
    if not g.is_valid:
        g = g.buffer(0)
    if g.is_empty or not g.intersects(area) or g.area < 2e-10:  # ~2.5 m2
        continue
    on = g.intersects(hull)
    feats.append({"type": "Feature", "properties": {"kind": "building", "campus": on},
                  "geometry": r6(g.simplify(0.000005, preserve_topology=True))})
for row in json.loads((SRC / "water.json").read_text()):
    if row["class"] in ("ocean", "sea"):
        continue
    g = shape(row["geometry"])
    if g.geom_type == "Point" or not g.intersects(area):
        continue
    g = g.intersection(area)
    if g.is_empty:
        continue
    kind = "waterway" if g.geom_type in ("LineString", "MultiLineString") else "water"
    feats.append({"type": "Feature", "properties": {"kind": kind}, "geometry": r6(g.simplify(0.000005))})

out = {"type": "FeatureCollection", "metadata": {
    "source": "Building footprints and water from OpenStreetMap via Overture Maps 2026-11-18.0 (buildings, base/water)",
    "attribution": "© OpenStreetMap contributors (ODbL), via Overture Maps Foundation",
    "use": "Drawing only (live tracking basemap). Never used for routing, geofences or drop-off."}, "features": feats}
(ROOT / "public/campus-basemap.json").write_text(json.dumps(out, separators=(",", ":")) + "\n")
print(len(feats), "features", sum(f["properties"]["kind"] == "building" for f in feats), "buildings")
