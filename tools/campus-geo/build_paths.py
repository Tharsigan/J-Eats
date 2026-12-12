import json
from shapely.geometry import shape, mapping, MultiPoint, Point
from shapely.ops import unary_union
places = json.load(open("/home/user/jeats/backend/data/campus_places.geojson"))
pts = []
for f in places["features"]:
    p = f["properties"]
    if f["geometry"] and f["geometry"]["type"] == "Point": pts.append(Point(f["geometry"]["coordinates"]))
    elif f["geometry"]: pts.extend(Point(c) for c in shape(f["geometry"]).exterior.coords)
    e = p.get("georeferenced_estimate")
    if e: pts.append(Point(e["lng"], e["lat"]))
hull = MultiPoint(pts).convex_hull.buffer(0.0004).simplify(0.00005)   # ~44 m buffer
boundary = {"type": "FeatureCollection", "metadata": {
    "status": "derived", "verification": "Location not verified",
    "method": "Convex hull of every campus place (verified OSM features and georeferenced map estimates) buffered by ~44 m. "
              "OpenStreetMap/Overture has no university boundary polygon for this campus. Used only to hide off-campus rider "
              "positions (it errs on the large side); replace with the official boundary when available.",
    "attribution": "Derived from © OpenStreetMap contributors data and the J-Eats campus map"},
    "features": [{"type": "Feature", "geometry": mapping(hull), "properties": {"name": "University of Sri Jayewardenepura (approximate)"}}]}
json.dump(boundary, open("/home/user/jeats/backend/data/campus_boundary.geojson", "w"), indent=1)
area = hull.buffer(0.0025)  # include roads ~275 m around campus for routing in from outside
segs = json.load(open("/tmp/geodata/segments.json"))
feats = []
for r in segs:
    if r["subtype"] != "road": continue
    g = shape(r["geometry"])
    if not g.intersects(area): continue
    flags = r.get("road_flags") or []
    feats.append({"type": "Feature", "geometry": mapping(g), "properties": {
        "id": r["id"], "class": r["class"], "name": (r["names"] or {}).get("primary"),
        "access": "restricted" if r.get("access_restrictions") and any((a or {}).get("access_type") == "denied" for a in r["access_restrictions"]) else None}})
paths = {"type": "FeatureCollection", "metadata": {
    "source": "OpenStreetMap roads, service roads, footways and paths via Overture Maps transportation 2026-11-18.0",
    "attribution": "© OpenStreetMap contributors (ODbL), via Overture Maps Foundation",
    "coverage_note": "OSM has few campus footpaths; routes follow roads and service roads until surveyed paths are added."},
    "features": feats}
json.dump(paths, open("/home/user/jeats/backend/data/campus_paths.geojson", "w"))
infra = json.load(open("/tmp/geodata/infra.json"))
gates = [{"type": "Feature", "geometry": r["geometry"], "properties": {"id": r["id"], "name": (r["names"] or {}).get("primary"),
          "hours": None, "status": "verified position (OSM); opening hours not verified"}}
         for r in infra if r["class"] == "gate" and shape(r["geometry"]).within(hull.buffer(0.001))]
json.dump({"type": "FeatureCollection", "metadata": {"attribution": "© OpenStreetMap contributors via Overture"}, "features": gates},
          open("/home/user/jeats/backend/data/campus_gates.geojson", "w"), indent=1)
json.dump({"type": "FeatureCollection", "metadata": {"note": "No restricted areas confirmed yet (decision D-6). Add hostel premises and closed areas here."}, "features": []},
          open("/home/user/jeats/backend/data/campus_restricted.geojson", "w"), indent=1)
print(len(feats), "road segments;", len(gates), "gates; boundary area m2", round(hull.area*1.2e10))
