import json, math, numpy as np
from shapely.geometry import shape, mapping
M_LAT = 110574.0; M_LON = 111320.0*math.cos(math.radians(6.853))
pred = {p["id"]: p for p in json.load(open("/tmp/geodata/predicted.json"))}
fit = json.load(open("/tmp/geodata/fit.json"))
core, loo = fit["core"], fit["loo"]
def d(a, b): return math.hypot((a[0]-b[0])*M_LAT, (a[1]-b[1])*M_LON)
OSM = "OpenStreetMap (via Overture Maps 2026-11-18.0)"
OVP = "Overture Maps places 2026-11-18.0 (crowd/business POI)"
# id -> (status, lat, lon, matched feature name, source, note)
MATCH = {
 "main-library":   ("verified", 6.85255, 79.90528, "Main Library", OSM, None),
 "administration": ("verified", 6.85208, 79.90503, "Administration Building", OSM, None),
 "basha":          ("verified", 6.85255, 79.90197, "Bandaranayke Hall BASHA", OSM, None),
 "chemistry":      ("verified", 6.85510, 79.90519, "Department of Chemistry", OSM, None),
 "sumangala":      ("verified", 6.85412, 79.90548, "Sumangamala Building", OSM,
                    "OSM spells it 'Sumangamala'. An Overture POI named 'Sumangala Building' sits ~106 m north; the OSM footprint agrees with the map, the POI does not."),
 "wimaladharma":   ("verified", 6.85389, 79.90299, "Wimaladharma Building", OSM, None),
 "botany":         ("verified", 6.85455, 79.90436, "Department of Botany", OSM,
                    "OSM has two buildings named 'Department of Botany'; this is the one the map points at (the other is ~45 m north-west)."),
 "zoology":        ("verified", 6.85493, 79.90449, "Department of Zoology", OSM,
                    "The illustrated map places it ~46 m east of the OSM footprint; the OSM building is used."),
 "cultural-center":("verified", 6.85334, 79.90537, "Cultural Center", OSM,
                    "The illustrated map places it ~33 m east of the OSM footprint; the OSM building is used."),
 "main-gate":      ("verified", 6.85362, 79.90614, "Main Gate Entrance", OSM + " barrier=gate", None),
 "campus-ground":  ("verified", 6.85222, 79.89997, "Sri Jayewardenepura Campus Ground", OSM + " pitch", None),
 # Probable: needs a quick confirmation
 "wala-canteen":   ("probable", 6.85466, 79.90499, "Applied canteen", OSM,
                    "Map position is 6 m from an OSM building named 'Applied canteen'. Confirm that Wala Canteen is the canteen OSM calls 'Applied canteen'."),
 "applied-science":("probable", 6.85493, 79.90365, "New Faculty Complex", OSM + " + " + OVP,
                    "Map position falls in OSM 'New Faculty Complex' (10 m) and 16 m from the POI 'Faculty of Applied Sciences', but a different OSM building is named 'Faculty of Applied Science' (~150 m east). Confirm which building the map means."),
 "science-auditorium": ("probable", 6.85509, 79.90465, "Science Auditorium", OSM,
                    "OSM building with the same name is ~59 m from the map position, more than the 50 m the georeference can explain. Confirm."),
 "open-canteen":   ("probable", 6.85338, 79.90455, "Open Canteen", OVP,
                    "Only a crowd-sourced POI (confidence 0.77), ~34 m from the map position; no OSM building has this name. Confirm the entrance."),
 # Conflicts / no reliable reference
 "fmsc":           ("not_verified", None, None, "Faculty of Management Studies and Commerce", OVP,
                    "Only a POI, ~54 m from the map position; no OSM footprint has this name."),
 "soratha-hostel": ("not_verified", None, None, "Soratha Mandiraya", OSM,
                    "The OSM building 'Soratha Mandiraya' is ~159 m from the map's Soratha Girls Hostel, so it is probably a different building."),
 "faculty-of-computing": ("not_verified", None, None, "Faculty of Humanities and Social Sciences", OSM,
                    "The map position falls inside the OSM building named 'Faculty of Humanities and Social Sciences'. Confirm which is right."),
 "hadhawila":      ("not_verified", None, None, "Open Air Arena", OSM,
                    "The map position falls inside the OSM feature 'Open Air Arena'. Confirm whether Hadhawila is the open-air arena."),
}
def uncertainty(lat, lon):
    near = sorted(core, key=lambda c: d((lat, lon), (pred[c]["lat"], pred[c]["lon"])))[:2]
    dist = max(d((lat, lon), (pred[c]["lat"], pred[c]["lon"])) for c in near)
    return 15 if dist <= 150 and all(loo[c] <= 10.5 for c in near) else 60

features = []
for pid, p in pred.items():
    cat = {"canteen": "canteen", "hostel": "hostel"}.get(p["kind"], "building")
    est = {"lat": round(p["lat"], 6), "lng": round(p["lon"], 6), "uncertainty_m": uncertainty(p["lat"], p["lon"])}
    props = {"id": pid, "name": p["name"], "category": cat, "vendorId": p["vendorId"],
             "map_px": [p["px"], p["py"]], "georeferenced_estimate": est, "entrance": None,
             "entrance_status": "Location not verified"}
    m = MATCH.get(pid)
    geom = None
    if m:
        status, lat, lon, fname, src, note = m
        cand = {"feature_name": fname, "source": src}
        if lat is not None:
            cand.update(lat=lat, lng=lon, distance_from_map_estimate_m=round(d((lat, lon), (p["lat"], p["lon"]))))
        props["reference_match"] = cand
        if note: props["note"] = note
        if pid in core: props["leave_one_out_error_m"] = round(loo[pid], 1)
        if status == "verified":
            geom = {"type": "Point", "coordinates": [lon, lat]}
    else:
        status = "not_verified"
        props["note"] = ("No named feature in OpenStreetMap or Overture. The estimate comes only from the "
                         "georeferenced illustrated map and must be confirmed on site.")
    props["status"] = status
    props["verification"] = {"verified": "Verified", "probable": "Location not verified (probable match, confirm)",
                             "not_verified": "Location not verified"}[status]
    features.append({"type": "Feature", "id": pid, "geometry": geom, "properties": props})

# Inner Park: OSM land use, missing from places.ts (N10)
lu = json.load(open("/tmp/geodata/landuse.json"))
ip = next(r for r in lu if (r["names"] or {}).get("primary") == "Inner Park")
g = shape(ip["geometry"]).simplify(0.000005)
c = g.representative_point()
features.append({"type": "Feature", "id": "inner-park", "geometry": mapping(g), "properties": {
    "id": "inner-park", "name": "Inner Park", "category": "area", "vendorId": None, "status": "verified",
    "verification": "Verified", "reference_match": {"feature_name": "Inner Park", "source": OSM + " leisure=park"},
    "label_point": [round(c.x, 6), round(c.y, 6)], "note": "Not on the illustrated map's place list (finding N10); label only."}})

out = {"type": "FeatureCollection",
       "name": "jeats_campus_places",
       "metadata": {
           "generated": "2026-12-12",
           "method": ("Affine georeference of the original campus map (2000x1414 px, the frame places.ts uses) "
                      "fitted to 7 OpenStreetMap building footprints whose names match the map "
                      "(Main Library, Administration Building, BASHA, Department of Botany, Department of Chemistry, "
                      "Wimaladharma Building, Sumangala Building). Leave-one-out error RMS 7.4 m, max 13.6 m. "
                      "Independent checks not used in the fit: Main Gate 22 m, Campus Ground 6 m, "
                      "Faculty of Applied Sciences POI 16 m; in the science area the map is off by up to ~60 m."),
           "status_rules": {
               "verified": "A named OpenStreetMap feature with the same (or same-but-spelling) name lies within 50 m of the georeferenced map position. Geometry is the OSM feature.",
               "probable": "A candidate exists but the name differs, the only source is a crowd POI, or the distance exceeds 50 m. Geometry null; confirm.",
               "not_verified": "No reliable reference. Geometry null; the georeferenced estimate is given for on-site confirmation only and must not be used for routing or geofences."},
           "attribution": "© OpenStreetMap contributors (ODbL), via Overture Maps Foundation release 2026-11-18.0",
           "pixel_positions_are_not_coordinates": True},
       "features": features}
json.dump(out, open("/home/user/jeats/backend/data/campus_places.geojson", "w"), indent=1, ensure_ascii=False)
from collections import Counter
print(Counter(f["properties"]["status"] for f in features))
for f in features:
    pr = f["properties"]
    if pr["category"] == "canteen": print(pr["id"], pr["status"], pr["georeferenced_estimate"])
