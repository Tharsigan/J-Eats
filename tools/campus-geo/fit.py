import numpy as np, itertools, math
M_LAT = 110574.0; M_LON = 111320.0*math.cos(math.radians(6.853))
# id: (px, py, lat, lon, source)
C = {
 "main-library":   (1565, 957, 6.85255, 79.90528, "osm building 'Main Library'"),
 "administration": (1527,1038, 6.85208, 79.90503, "osm building 'Administration Building'"),
 "basha":          ( 994, 970, 6.85255, 79.90197, "osm building 'Bandaranayke Hall BASHA'"),
 "cultural-center":(1629, 843, 6.85334, 79.90537, "osm building 'Cultural Center'"),
 "botany":         (1403, 641, 6.85455, 79.90436, "osm building 'Department of Botany'"),
 "chemistry":      (1546, 528, 6.85510, 79.90519, "osm building 'Department of Chemistry'"),
 "zoology":        (1495, 554, 6.85493, 79.90449, "osm building 'Department of Zoology'"),
 "science-auditorium": (1370,578, 6.85509, 79.90465, "osm building 'Science Auditorium'"),
 "wimaladharma":   (1168, 730, 6.85389, 79.90299, "osm building 'Wimaladharma Building'"),
 "sumangala":      (1595, 690, 6.85412, 79.90548, "osm building 'Sumangamala Building'"),
 "applied-science":(1266, 556, 6.85491, 79.90513, "osm building 'Faculty of Applied Science'"),
 "soratha-hostel": (1197,1056, 6.85267, 79.90441, "osm building 'Soratha Mandiraya'"),
 "fmsc":           (1392, 948, 6.85283, 79.90472, "overture place 'Faculty of Management Studies and Commerce'"),
 "graduate-studies":(1180,896, 6.85316, 79.90308, "overture place 'Faculty of Graduate Studies'"),
 "open-canteen":   (1385, 821, 6.85338, 79.90455, "overture place 'Open Canteen'"),
}
def xy(lat, lon): return ((lon-79.9)*M_LON, (lat-6.85)*M_LAT)
def fit(ids):
    A = np.array([[C[i][0], C[i][1], 1] for i in ids], float)
    B = np.array([xy(C[i][2], C[i][3]) for i in ids])
    T, *_ = np.linalg.lstsq(A, B, rcond=None); return T
def pred(T, px, py): return np.array([px, py, 1]) @ T
def resid(T, i): p = pred(T, C[i][0], C[i][1]); q = xy(C[i][2], C[i][3]); return float(np.hypot(*(p-q)))
ids = list(C)
T = fit(ids)
print("all-points fit residuals (m):"); [print(f"  {i:20s} {resid(T,i):6.1f}") for i in ids]
# iterative outlier rejection
core = ids[:]
while True:
    T = fit(core); r = {i: resid(T, i) for i in core}
    worst = max(r, key=r.get)
    if r[worst] <= 15 or len(core) <= 6: break
    core.remove(worst)
print("core:", core)
T = fit(core)
print("core residuals:", {i: round(resid(T,i),1) for i in core})
print("rejected residuals vs core fit:", {i: round(resid(T,i),1) for i in ids if i not in core})
# leave-one-out
loo = {}
for i in core:
    Ti = fit([j for j in core if j != i]); loo[i] = resid(Ti, i)
print("leave-one-out errors (m):", {k: round(v,1) for k,v in loo.items()}, "RMS", round(math.sqrt(sum(v*v for v in loo.values())/len(loo)),1), "max", round(max(loo.values()),1))
a,b = T[0], T[1]
print("m per px x:", np.hypot(*a), "y:", np.hypot(*b), "rotation deg:", math.degrees(math.atan2(a[1], a[0])))
np.save("/tmp/geodata/affine.npy", T)
import json; json.dump({"core": core, "loo": loo}, open("/tmp/geodata/fit.json","w"))
