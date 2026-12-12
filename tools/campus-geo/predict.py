import json, math, re, numpy as np
from shapely.geometry import shape, Point
T = np.load("/tmp/geodata/affine.npy")
M_LAT = 110574.0; M_LON = 111320.0*math.cos(math.radians(6.853))
def to_ll(px, py):
    x, y = np.array([px, py, 1]) @ T
    return 6.85 + y/M_LAT, 79.9 + x/M_LON
src = open("/home/user/jeats/lib/campus-map/places.ts").read()
places = re.findall(r'(canteen|building|landmark|hostel)\("([^"]+)", "([^"]+)",(?: "([^"]+)",)? (\d+), (\d+)\)', src)
bld = json.load(open("/tmp/geodata/buildings.json"))
polys = [(shape(b["geometry"]), (b["names"] or {}).get("primary")) for b in bld]
def m(a, b): return math.hypot((a[0]-b[0])*M_LAT, (a[1]-b[1])*M_LON)
out = []
for kind, pid, name, vid, px, py in places:
    lat, lon = to_ll(int(px), int(py)); p = Point(lon, lat)
    inside = [n for g, n in polys if g.contains(p)]
    near = min(polys, key=lambda gn: gn[0].distance(p))
    dn = m((lat, lon), (near[0].centroid.y, near[0].centroid.x))
    named = [(m((lat,lon),(g.centroid.y,g.centroid.x)), n) for g, n in polys if n]
    named.sort()
    out.append(dict(id=pid, name=name, kind=kind, vendorId=vid or None, px=int(px), py=int(py), lat=lat, lon=lon,
                    inBuilding=bool(inside), nearestBuildingM=round(dn), nearestNamed=[(round(d), n) for d, n in named[:2]]))
    print(f"{pid:22s} {lat:.5f},{lon:.5f} inBldg={bool(inside)!s:5} nearestBldgCentroid={dn:4.0f}m named={[(round(d),n) for d,n in named[:2]]}")
json.dump(out, open("/tmp/geodata/predicted.json","w"))
