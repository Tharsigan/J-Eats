"""Render a new illustrated USJ campus map from the geometry of the original campus map.

Geometry (campus outline, roads, lawns, trees, building footprints, pool) is traced by colour
segmentation of the original map, so positions and distances stay true. Everything is then
redrawn in one illustration style; no text, icons or pixels of the original are kept.
"""
import json, math, random
import numpy as np, cv2
from scipy import ndimage as ndi

SRC = '/tmp/assets/map.png'
OUT = '/tmp/art/'
X0, Y0, X1, Y1 = 360, 330, 1840, 1250     # crop window in original-map px
S = 2.5                                     # render scale
RW, RH = int((X1 - X0) * S), int((Y1 - Y0) * S)
rng = np.random.default_rng(7)
random.seed(7)

places = json.load(open(OUT + 'places.json'))

# ------------------------------------------------------------------ segmentation
im0 = cv2.imread(SRC)
im = cv2.bilateralFilter(im0, 7, 25, 7)
lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
L = lab[..., 0] * 100 / 255; A = lab[..., 1] - 128; B = lab[..., 2] - 128
H, W = L.shape
cls = np.full((H, W), 8, np.uint8)            # 8 campus ground
cls[A < -7] = 2                               # lawn / grass
cls[(A < -14) & (L < 80)] = 4                 # tree canopy
cls[(A >= -0.5) & (L < 93) & (L > 55) & (B >= 4)] = 3   # building
cls[L > 94] = 1                               # road / paper
cls[(B > 25) & (A > 5)] = 5                   # main road (orange)
cls[B < -8] = 6                               # water
text = (L < 55) | ((np.abs(A) < 2.5) & (B < 4) & (L < 85))
text = cv2.dilate(text.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2).astype(bool)
# Fill every label / icon pixel with the nearest non-text class: removes all printed names.
_, (iy, ix) = ndi.distance_transform_edt(text, return_indices=True)
cls = cls[iy, ix]

def crop(m):
    return m[Y0:Y1, X0:X1]

cls = crop(cls)
h0, w0 = cls.shape

# Manual flat features (original px) that the colour pass would read as buildings.
def R(x0, y0, x1, y1):
    return (x0 - X0, y0 - Y0, x1 - X0, y1 - Y0)

CAMPUS_GROUND = R(556, 925, 744, 1086)
UPPER_PITCH = R(779, 928, 842, 1088)
UPPER_COURTS = R(850, 978, 925, 1042)
BASKETBALL = R(946, 1019, 985, 1077)
VOLLEY = R(991, 1016, 1024, 1075)
TENNIS = R(1027, 1016, 1060, 1075)
FLAT = [CAMPUS_GROUND, UPPER_PITCH, UPPER_COURTS, BASKETBALL, VOLLEY, TENNIS]

flat_mask = np.zeros_like(cls, bool)
for (a, b, c, d) in FLAT:
    flat_mask[b:d, a:c] = True

# Campus outline: everything coloured, closed over the narrow internal roads.
colored = (cls != 1) & (cls != 5)
k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
campus = cv2.morphologyEx(colored.astype(np.uint8), cv2.MORPH_CLOSE, k)
campus = ndi.binary_fill_holes(campus).astype(np.uint8)
campus = cv2.morphologyEx(campus, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
n, lbl, stats, _ = cv2.connectedComponentsWithStats(campus)
biggest = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
campus = (lbl == biggest)

mainroad = cv2.morphologyEx((cls == 5).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)).astype(bool)
roads = (cls == 1) & campus & ~flat_mask
roads = cv2.morphologyEx(roads.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
roads = cv2.morphologyEx(roads, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)).astype(bool)
lawn = ((cls == 2) | (cls == 4)) & campus
water = cv2.morphologyEx((cls == 6).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).astype(bool) & campus
trees = (cls == 4) & campus & ~flat_mask
bld = (cls == 3) & campus & ~flat_mask
bld = cv2.morphologyEx(bld.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
bld = cv2.morphologyEx(bld, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

# ------------------------------------------------------------------ canvas helpers
def up(mask, blur=1.2):
    """Original-scale mask -> smooth render-scale alpha (0..1)."""
    m = cv2.resize(mask.astype(np.float32), (RW, RH), interpolation=cv2.INTER_LINEAR)
    m = cv2.GaussianBlur(m, (0, 0), blur * S / 2.5)
    return np.clip((m - 0.5) * 3 + 0.5, 0, 1)

canvas = np.zeros((RH, RW, 3), np.float32)

def hexc(h):
    h = h.lstrip('#'); return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32)

def paint(alpha, color):
    global canvas
    a = alpha[..., None]
    col = color if isinstance(color, np.ndarray) and color.ndim == 3 else hexc(color) if isinstance(color, str) else color
    canvas = canvas * (1 - a) + col * a

def noise(scale, amp):
    small = rng.standard_normal((max(2, RH // scale), max(2, RW // scale))).astype(np.float32)
    n = cv2.resize(small, (RW, RH), interpolation=cv2.INTER_CUBIC)
    return n * amp

def P(x, y):
    """Original crop px -> render px."""
    return (x * S, y * S)

def poly(points):
    return np.array([[int(round(x * S * 4)), int(round(y * S * 4))] for x, y in points], np.int32)

def fill_poly(img, pts, color, shift=2):
    cv2.fillPoly(img, [pts], color, lineType=cv2.LINE_AA, shift=shift)

SH = 2  # fixed-point shift for poly(): coordinates are x4

# ------------------------------------------------------------------ 1. surroundings
base = hexc('#6fa95a') + noise(60, 6)[..., None] + noise(9, 4)[..., None]
canvas[:] = base
# soft meadow patches
for _ in range(60):
    x, y = rng.uniform(0, RW), rng.uniform(0, RH)
    r = rng.uniform(40, 160) * S / 2.5
    m = np.zeros((RH, RW), np.float32)
    cv2.ellipse(m, (int(x), int(y)), (int(r * 1.6), int(r)), rng.uniform(0, 180), 0, 360, 1, -1, cv2.LINE_AA)
    m = cv2.GaussianBlur(m, (0, 0), 25)
    paint(m * 0.35, '#86bd66' if rng.random() < 0.6 else '#5f9a4f')

campus_a = up(campus, 2.0)
outside = 1 - campus_a

# ------------------------------------------------------------------ 2. campus plateau
# raised edge: shadow below/right, then a sandy rim, then the campus ground
sh = cv2.GaussianBlur(np.roll(np.roll(campus_a, int(10 * S / 2.5), 0), int(6 * S / 2.5), 1), (0, 0), 10)
paint(sh * 0.45, '#2f5a2c')
rim = cv2.dilate((campus_a > 0.5).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(9 * S), int(9 * S))))
rim = cv2.GaussianBlur(rim.astype(np.float32), (0, 0), 1.2)
paint(rim, '#e7d3a6')
paint(cv2.GaussianBlur(rim, (0, 0), 1) * (1 - campus_a) * 0.0, '#000000')
ground = hexc('#cfe3a4') + noise(40, 5)[..., None] + noise(6, 3)[..., None]
paint(campus_a, ground)

# lawns & gardens: deeper green with gentle mowing stripes
lawn_s = cv2.morphologyEx(lawn.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
lawn_s = cv2.morphologyEx(lawn_s, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
lawn_a = up(lawn_s, 2.5) * campus_a
yy, xx = np.mgrid[0:RH, 0:RW]
stripes = (np.sin((xx + yy) / (9 * S)) > 0).astype(np.float32)
lawn_col = hexc('#93c86a') + (stripes * 6)[..., None] + noise(20, 4)[..., None]
paint(lawn_a, lawn_col)

# ------------------------------------------------------------------ 3. roads
from skimage.morphology import skeletonize, remove_small_objects
rd = remove_small_objects(roads, 250)
dist = ndi.distance_transform_edt(rd)
sk = skeletonize(rd)
# prune short spurs
for _ in range(10):
    nb = ndi.convolve(sk.astype(np.uint8), np.ones((3, 3), np.uint8), mode='constant') - sk
    ends = sk & (nb <= 1)
    sk &= ~ends
road_w = np.zeros((RH, RW), np.float32)
ys, xs = np.nonzero(sk)
for x, y in zip(xs, ys):
    r = float(np.clip(dist[y, x], 2.2, 5.5))
    cv2.circle(road_w, (int(x * S), int(y * S)), int(r * S), 1, -1, cv2.LINE_AA)
road_w = cv2.GaussianBlur(road_w, (0, 0), 1.2)
road_edge = cv2.GaussianBlur(cv2.dilate(road_w, np.ones((int(2.2 * S), int(2.2 * S)), np.uint8)), (0, 0), 1.2)
paint(road_edge * campus_a, '#d4bf92')
paint(road_w * campus_a, hexc('#fbf2dc') + noise(5, 2)[..., None])

# main road along the east and south edges: asphalt with a dashed centre line
mr = mainroad
mr_a = up(cv2.dilate(mr.astype(np.uint8), np.ones((3, 3), np.uint8)), 1.2)
paint(mr_a, '#e8dcc0')
paint(up(mr, 1.2), hexc('#585f6b') + noise(4, 3)[..., None])
skel = cv2.ximgproc.thinning(mr.astype(np.uint8) * 255) if hasattr(cv2, 'ximgproc') else None
if skel is None:
    from skimage.morphology import skeletonize
    skel = skeletonize(mr).astype(np.uint8)
ys, xs = np.nonzero(skel)
dash = np.zeros((RH, RW), np.float32)
for x, y in zip(xs, ys):
    if (x + y) % 14 < 7:
        cv2.circle(dash, (int(x * S), int(y * S)), int(1.0 * S / 2.5 + 0.5), 1, -1, cv2.LINE_AA)
paint(dash * up(mr, 1.0), '#f5d36b')

# ------------------------------------------------------------------ 4. sports grounds & pool
def rect_alpha(r, rad=3):
    m = np.zeros((RH, RW), np.float32)
    x0, y0, x1, y1 = [v * S for v in r]
    cv2.rectangle(m, (int(x0), int(y0)), (int(x1), int(y1)), 1, -1, cv2.LINE_AA)
    return cv2.GaussianBlur(m, (0, 0), 0.8)

def pitch(r, col_a='#5fb350', col_b='#6cc05c', lines=True, vertical=True):
    x0, y0, x1, y1 = [v * S for v in r]
    a = rect_alpha(r)
    band = ((yy - y0) // (10 * S) % 2 if vertical else (xx - x0) // (10 * S) % 2).astype(np.float32)
    col = hexc(col_a) * (1 - band[..., None]) + hexc(col_b) * band[..., None]
    paint(a, col)
    if lines:
        m = np.zeros((RH, RW), np.float32)
        lw = max(1, int(S * 0.9))
        pad = 4 * S
        cv2.rectangle(m, (int(x0 + pad), int(y0 + pad)), (int(x1 - pad), int(y1 - pad)), 1, lw, cv2.LINE_AA)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if vertical:
            cv2.line(m, (int(x0 + pad), int(cy)), (int(x1 - pad), int(cy)), 1, lw, cv2.LINE_AA)
            rad = int(min(x1 - x0, y1 - y0) * 0.16)
            cv2.circle(m, (int(cx), int(cy)), rad, 1, lw, cv2.LINE_AA)
            bw = (x1 - x0) * 0.45
            cv2.rectangle(m, (int(cx - bw / 2), int(y0 + pad)), (int(cx + bw / 2), int(y0 + pad + (y1 - y0) * 0.14)), 1, lw, cv2.LINE_AA)
            cv2.rectangle(m, (int(cx - bw / 2), int(y1 - pad - (y1 - y0) * 0.14)), (int(cx + bw / 2), int(y1 - pad)), 1, lw, cv2.LINE_AA)
        paint(m * 0.9, '#f4fbef')

# shadow under raised courts
# the upper pitch, the three courts and the pool are drawn by their Drive stickers (step 7b)
for r in (CAMPUS_GROUND, UPPER_COURTS):
    a = rect_alpha(r)
    paint(cv2.GaussianBlur(np.roll(np.roll(a, int(3 * S), 0), int(2 * S), 1), (0, 0), 3) * 0.25, '#20401f')
# Campus Ground: a big cricket/football field with a running track
pitch(CAMPUS_GROUND, '#5aae4d', '#66bb58', lines=False)
cx, cy = (CAMPUS_GROUND[0] + CAMPUS_GROUND[2]) / 2 * S, (CAMPUS_GROUND[1] + CAMPUS_GROUND[3]) / 2 * S
trk = np.zeros((RH, RW), np.float32)
ax, ay = (CAMPUS_GROUND[2] - CAMPUS_GROUND[0]) * S * 0.44, (CAMPUS_GROUND[3] - CAMPUS_GROUND[1]) * S * 0.42
cv2.ellipse(trk, (int(cx), int(cy)), (int(ax), int(ay)), 0, 0, 360, 1, int(5 * S), cv2.LINE_AA)
paint(trk, '#d8875a')
ln = np.zeros((RH, RW), np.float32)
for d in (-1.6, 0, 1.6):
    cv2.ellipse(ln, (int(cx), int(cy)), (int(ax + d * S), int(ay + d * S)), 0, 0, 360, 1, 1, cv2.LINE_AA)
paint(ln * 0.8, '#fbe3d0')
wk = np.zeros((RH, RW), np.float32)
cv2.rectangle(wk, (int(cx - 3 * S), int(cy - 12 * S)), (int(cx + 3 * S), int(cy + 12 * S)), 1, -1, cv2.LINE_AA)
paint(wk, '#d9c58f')
# Upper Ground courts, basketball, volleyball, tennis
def court(r, surface, line='#ffffff', net=True, vertical=False):
    x0, y0, x1, y1 = [v * S for v in r]
    paint(rect_alpha(r), hexc(surface) + noise(4, 2)[..., None])
    m = np.zeros((RH, RW), np.float32)
    lw = max(1, int(S * 0.7)); pad = 3 * S
    cv2.rectangle(m, (int(x0 + pad), int(y0 + pad)), (int(x1 - pad), int(y1 - pad)), 1, lw, cv2.LINE_AA)
    if net:
        if (x1 - x0) > (y1 - y0):
            cv2.line(m, (int((x0 + x1) / 2), int(y0 + pad)), (int((x0 + x1) / 2), int(y1 - pad)), 1, lw, cv2.LINE_AA)
        else:
            cv2.line(m, (int(x0 + pad), int((y0 + y1) / 2)), (int(x1 - pad), int((y0 + y1) / 2)), 1, lw, cv2.LINE_AA)
    paint(m * 0.9, line)

ux0, uy0, ux1, uy1 = UPPER_COURTS
court((ux0, uy0, (ux0 + ux1) / 2 - 1, uy1), '#d9784b')
court(((ux0 + ux1) / 2 + 1, uy0, ux1, uy1), '#d9784b')

# pool: the swimming pool itself is the Drive sticker; other water stays drawn
water = water.copy()
water[1070 - Y0:1165 - Y0, 985 - X0:1070 - X0] = False
water_a = up(water, 1.0)
paint(up(cv2.dilate(water.astype(np.uint8), np.ones((5, 5), np.uint8)), 1.0), '#e9e1d2')
paint(water_a, hexc('#43b8e6') + noise(8, 6)[..., None])
ys, xs = np.nonzero(water)
if len(xs):
    px0, px1, py0, py1 = xs.min(), xs.max(), ys.min(), ys.max()
    m = np.zeros((RH, RW), np.float32)
    for i in range(1, 6):
        x = px0 + (px1 - px0) * i / 6
        cv2.line(m, (int(x * S), int((py0 + 3) * S)), (int(x * S), int((py1 - 3) * S)), 1, max(1, int(S * 0.5)), cv2.LINE_AA)
    paint(m * 0.7 * water_a, '#d9f4ff')

# ------------------------------------------------------------------ 5. buildings
def paint_at(m, ox, oy, color, opacity=1.0):
    """Blend local mask m (top-left at ox, oy) into the canvas."""
    global canvas
    h, w = m.shape
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(RW, ox + w), min(RH, oy + h)
    if x1 <= x0 or y1 <= y0:
        return
    a = m[y0 - oy:y1 - oy, x0 - ox:x1 - ox][..., None] * opacity
    col = hexc(color) if isinstance(color, str) else color
    if isinstance(col, np.ndarray) and col.ndim == 3:
        col = col[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    reg = canvas[y0:y1, x0:x1]
    canvas[y0:y1, x0:x1] = reg * (1 - a) + col * a

def local(bx0, by0, bx1, by1, pad=0):
    ox, oy = int(bx0) - pad, int(by0) - pad
    w, h = int(bx1 - bx0) + 2 * pad + 2, int(by1 - by0) + 2 * pad + 2
    return np.zeros((h, w), np.float32), ox, oy

def lpoly(pts, ox, oy):
    return np.array([[int(round((x * S - ox) * 4)), int(round((y * S - oy) * 4))] for x, y in pts], np.int32)

CAT_ROOF = {
    'canteen': ('#f59e0b', '#fbbf3c', '#efe1c6', '#c76f08'),
    'building': ('#4f86e8', '#7aa6f3', '#ece5d8', '#2f5fb8'),
    'hostel': ('#2fb866', '#62d38e', '#efe7d4', '#1d8a49'),
}
NEUTRAL = [('#efe3cb', '#fbf3e2', '#d8c6a6', '#b39d78'), ('#e2a27c', '#f0c3a3', '#dcc8a8', '#b06a47'), ('#d8d2c4', '#eeeae0', '#cfc6b3', '#9a917e')]

anchors = [(p, p['x'] - X0, p['y'] - Y0) for p in places]
n, lbl, stats, cents = cv2.connectedComponentsWithStats(bld)
footprints = []

def orthogonal(mask_local, angle):
    """Snap a blob to an axis-aligned (in its own frame) blocky polygon."""
    h, w = mask_local.shape
    c = (w / 2, h / 2)
    M = cv2.getRotationMatrix2D(c, angle, 1.0)
    big = int(max(h, w) * 1.6) + 10
    M[0, 2] += big / 2 - c[0]; M[1, 2] += big / 2 - c[1]
    r = cv2.warpAffine(mask_local.astype(np.uint8) * 255, M, (big, big), flags=cv2.INTER_NEAREST)
    r = (r > 127).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    r = cv2.morphologyEx(r, cv2.MORPH_CLOSE, k)
    r = cv2.morphologyEx(r, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (6, 6)))
    # fill notches: a shape that is mostly a rectangle becomes that rectangle
    cs0, _ = cv2.findContours(r, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if cs0:
        c0 = max(cs0, key=cv2.contourArea)
        x, y, w, h = cv2.boundingRect(c0)
        if cv2.contourArea(c0) > 0.78 * w * h:
            r[:] = 0; r[y:y + h, x:x + w] = 1
    # quantise to a 3px grid so edges become straight runs
    g = 5
    small = cv2.resize(r, (big // g, big // g), interpolation=cv2.INTER_AREA if False else cv2.INTER_LINEAR)
    small = (cv2.resize(r.astype(np.float32), (big // g, big // g), interpolation=cv2.INTER_AREA) > 0.5).astype(np.uint8)
    blocky = cv2.resize(small, (small.shape[1] * g, small.shape[0] * g), interpolation=cv2.INTER_NEAREST)
    blocky = np.pad(blocky, 1)
    cs, _ = cv2.findContours(blocky, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return None
    cc = max(cs, key=cv2.contourArea)
    if cv2.contourArea(cc) < 10:
        return None
    pts = cc.reshape(-1, 2).astype(np.float32) - 1
    Mi = cv2.invertAffineTransform(M)
    pts = np.hstack([pts, np.ones((len(pts), 1), np.float32)]) @ Mi.T
    return pts.astype(np.float32)

for i in range(1, n):
    if stats[i, cv2.CC_STAT_AREA] < 70:
        continue
    x, y, w, h, a = stats[i]
    pad = 6
    sub = (lbl[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad] == i).astype(np.uint8)
    ox, oy = max(0, x - pad), max(0, y - pad)
    cs, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    (_, _), (rw, rh), ang = cv2.minAreaRect(c)
    ang = ((ang + 45) % 90) - 45
    if abs(ang) < 6:
        ang = 0
    pts = orthogonal(sub, ang)
    if pts is None or len(pts) < 3:
        continue
    pts += np.array([ox, oy], np.float32)
    footprints.append(dict(pts=pts, area=float(cv2.contourArea(pts)), cy=float(pts[:, 1].max())))

SKIP = {'ehala-wala', 'torch', 'main-gate', 'upper-ground', 'basketball-court', 'volleyball-court', 'tennis-court', 'swimming-pool'}
def box(cx, cy, w, h):
    return np.array([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]], np.float32)

for fp in footprints:
    fp['places'] = []
for p, ax, ay in anchors:
    if p['id'] in SKIP:
        continue
    best = None
    for fp in footprints:
        d = cv2.pointPolygonTest(fp['pts'].reshape(-1, 1, 2), (float(ax), float(ay)), True)
        if d > -30 and (best is None or d > best[0]):
            best = (d, fp)
    if best:
        best[1]['places'].append(p)
    elif p['cat'] == 'canteen':
        footprints.append(dict(pts=box(ax, ay + 4, 24, 15), area=24 * 15, cy=ay + 12, places=[p], pavilion=True))

used_places = set()
extra = []
for fp in footprints:
    ps = fp['places']
    if any(p['id'] in ('hela-bojuna', 'suziko') for p in ps):
        # Suziko and Hela Bojuna are inside the FMSC complex: the wing stays a faculty building.
        ps = ps + [next(q for q, _, _ in anchors if q['id'] == 'fmsc')]
    others = [p for p in ps if p['cat'] != 'canteen']
    cants = [p for p in ps if p['cat'] == 'canteen']
    if others and cants:
        # a canteen inside a larger building: the building keeps its colour, the canteen gets its own pavilion
        fp['place'] = others[0]
        for p in cants:
            extra.append(dict(pts=box(p['x'] - X0, p['y'] - Y0 + 2, 20, 13), area=260, cy=p['y'] - Y0 + 9, place=p, places=[p], pavilion=True))
    else:
        fp['place'] = (others or cants or [None])[0]
    for p in ps:
        used_places.add(p['id'])
footprints += extra
# The two girls' hostels: their labels sit between two narrow buildings, so both are drawn as hostels.
for fp in footprints:
    mx, my = fp['pts'][:, 0].mean() + X0, fp['pts'][:, 1].mean() + Y0
    if 1140 <= mx <= 1270 and 1060 <= my <= 1130 and not fp.get('places'):
        fp['place'] = {'id': 'girls-hostels', 'cat': 'hostel'}
    # The Faculty of Management Studies and Commerce complex: all of its wings are faculty buildings.
    if 1290 <= mx <= 1490 and 875 <= my <= 1040 and not fp.get('pavilion') and (not fp.get('place') or fp['place']['cat'] != 'canteen'):
        fp['place'] = None
for fp in []:
    if fp['places']: print('FP', [p['id'] for p in fp['places']], '->', fp['place']['id'], int(fp['pts'][:,0].mean()+X0), int(fp['pts'][:,1].mean()+Y0))

def shade(c, f):
    return np.clip(hexc(c) * f, 0, 255)

import os
STK = '/tmp/out/stickers_hi/'
NO_STICKER = set()
has_sticker = lambda pid: pid not in NO_STICKER and os.path.exists(STK + pid + '.png')
sticker_jobs = {}
for fp in footprints:
    p = fp.get('place')
    if p and p.get('x') is not None and has_sticker(p['id']) and p['id'] not in sticker_jobs:
        if fp.get('pavilion'):
            continue
        sticker_jobs[p['id']] = dict(place=p, pts=fp['pts'])
        fp['sticker'] = True
for fp in footprints:
    if fp.get('pavilion') and has_sticker(fp['place']['id']):
        fp['skip'] = True

for fp in sorted(footprints, key=lambda f: (f.get('pavilion', False), f['cy'])):
    if fp.get('skip'):
        continue
    p = fp.get('place')
    if fp.get('sticker'):
        # paved pad where the illustrated building (sticker) stands
        pts = fp['pts']
        bx0, by0, bx1, by1 = pts[:, 0].min() * S, pts[:, 1].min() * S, pts[:, 0].max() * S, pts[:, 1].max() * S
        m, ox, oy = local(bx0, by0, bx1, by1, int(4 * S))
        cv2.fillPoly(m, [lpoly(pts, ox, oy)], 1, cv2.LINE_AA, 2)
        m = cv2.dilate(m, np.ones((int(2 * S), int(2 * S)), np.uint8))
        paint_at(cv2.GaussianBlur(m, (0, 0), 3 * S), ox, oy, '#dccfa8', 0.35)
        continue
    if p and p['cat'] in CAT_ROOF:
        roof, roof_hi, wall, outline = CAT_ROOF[p['cat']]
    else:
        roof, roof_hi, wall, outline = NEUTRAL[int(abs(fp['pts'][0, 0] * 7 + fp['pts'][0, 1] * 3)) % 3]
    hgt = float(np.clip(math.sqrt(fp['area']) / 3.2, 4, 11)) * (0.8 if fp.get('pavilion') else 1)
    pts = fp['pts']
    rp = pts - np.array([0, hgt])
    bx0, by0 = pts[:, 0].min() * S, (pts[:, 1].min() - hgt) * S
    bx1, by1 = (pts[:, 0].max() + hgt) * S, (pts[:, 1].max() + hgt) * S
    pad = int(8 * S)
    # drop shadow (light from the top-left)
    m, ox, oy = local(bx0, by0, bx1, by1, pad)
    cv2.fillPoly(m, [lpoly(pts + np.array([hgt * 0.6, hgt * 0.4]), ox, oy)], 1, cv2.LINE_AA, 2)
    cv2.fillPoly(m, [lpoly(pts, ox, oy)], 1, cv2.LINE_AA, 2)
    paint_at(cv2.GaussianBlur(m, (0, 0), 2.2 * S), ox, oy, '#1d3a1c', 0.35)
    # walls: the footprint stacked upwards
    wm, ox, oy = local(bx0, by0, bx1, by1, pad)
    steps = max(2, int(hgt * S))
    for t in range(steps + 1):
        cv2.fillPoly(wm, [lpoly(pts - np.array([0, hgt * t / steps]), ox, oy)], 1, cv2.LINE_AA, 2)
    rm = np.zeros_like(wm)
    cv2.fillPoly(rm, [lpoly(rp, ox, oy)], 1, cv2.LINE_AA, 2)
    paint_at(wm, ox, oy, shade(wall, 0.86))
    wall_only = np.clip(wm - rm, 0, 1)
    ly, lx = np.mgrid[oy:oy + wm.shape[0], ox:ox + wm.shape[1]]
    if p and p['cat'] == 'canteen':
        band = np.zeros_like(wm)
        for t in range(int(hgt * S * 0.5)):
            cv2.fillPoly(band, [lpoly(rp + np.array([0, t / S]), ox, oy)], 1, cv2.LINE_AA, 2)
        band = np.clip(band - rm, 0, 1)
        awn = ((lx // max(2, int(2.2 * S))) % 2).astype(np.float32)
        paint_at(band * awn, ox, oy, '#fff7ea')
        paint_at(band * (1 - awn), ox, oy, '#f08a0c')
    else:
        sx, sy = max(3, int(3.0 * S)), max(4, int(3.6 * S))
        win = (((ly - oy) % sy > sy * 0.35) & ((ly - oy) % sy < sy * 0.7) & (lx % sx < sx * 0.55)).astype(np.float32)
        paint_at(wall_only * win, ox, oy, '#6f86a8' if (p and p['cat'] == 'building') else '#8a7a66', 0.45)
        # darker base of the wall for depth
        paint_at(wall_only, ox, oy, '#3a2e22', 0.08)
    # roof, lighter bevel, outlines
    paint_at(rm, ox, oy, roof)
    k = max(2, int(2 * S))
    inner = cv2.erode((rm > 0.5).astype(np.uint8), np.ones((k, k), np.uint8)).astype(np.float32)
    paint_at(cv2.GaussianBlur(inner, (0, 0), 1.0 * S), ox, oy, roof_hi, 0.6)
    ol = np.zeros_like(wm)
    cv2.polylines(ol, [lpoly(rp, ox, oy)], True, 1, max(1, int(S * 0.55)), cv2.LINE_AA, 2)
    bo = np.zeros_like(wm)
    cv2.polylines(bo, [lpoly(pts, ox, oy)], True, 1, max(1, int(S * 0.45)), cv2.LINE_AA, 2)
    paint_at(ol + bo * (1 - rm), ox, oy, outline, 0.75)
    if p and p['cat'] == 'canteen':
        cxp, cyp = rp[:, 0].mean() * S - ox, rp[:, 1].mean() * S - oy
        dm = np.zeros_like(wm); cv2.circle(dm, (int(cxp), int(cyp)), int(2.4 * S), 1, -1, cv2.LINE_AA)
        paint_at(dm, ox, oy, '#fff4dc')
        dm = np.zeros_like(wm); cv2.circle(dm, (int(cxp), int(cyp)), int(1.3 * S), 1, -1, cv2.LINE_AA)
        paint_at(dm, ox, oy, '#e0700a')

# ------------------------------------------------------------------ 6. landmarks
def torch_tower(x, y):
    x, y = x * S, y * S
    m, ox, oy = local(x - 12 * S, y - 26 * S, x + 14 * S, y + 6 * S, 4)
    def L(fn, color, op=1.0, blur=0):
        mm = np.zeros_like(m); fn(mm)
        if blur: mm = cv2.GaussianBlur(mm, (0, 0), blur)
        paint_at(mm, ox, oy, color, op)
    L(lambda mm: cv2.ellipse(mm, (int(x + 4 * S - ox), int(y + S - oy)), (int(6 * S), int(2.5 * S)), 0, 0, 360, 1, -1, cv2.LINE_AA), '#1d3a1c', 0.35, 2)
    for dx in (-3, -1, 1, 3):
        L(lambda mm, dx=dx: cv2.line(mm, (int(x + dx * S * 0.8 - ox), int(y - oy)), (int(x + dx * S * 0.5 - ox), int(y - 16 * S - oy)), 1, max(1, int(S * 0.8)), cv2.LINE_AA), '#c9a86a')
    tp = np.array([[x - 7 * S - ox, y - 22 * S - oy], [x + 7 * S - ox, y - 22 * S - oy], [x + 3 * S - ox, y - 15 * S - oy], [x - 3 * S - ox, y - 15 * S - oy]], np.int32)
    L(lambda mm: cv2.fillPoly(mm, [tp], 1, cv2.LINE_AA), '#e7d4a2')
    L(lambda mm: cv2.polylines(mm, [tp], True, 1, max(1, int(S * 0.5)), cv2.LINE_AA), '#8a6d3b')

def gate(x, y):
    for dy in (-7, 7):
        px, py = x * S, (y + dy) * S
        m, ox, oy = local(px - 4 * S, py - 13 * S, px + 4 * S, py + 2 * S, 2)
        mm = np.zeros_like(m); cv2.rectangle(mm, (int(px - 2 * S - ox), int(py - 9 * S - oy)), (int(px + 2 * S - ox), int(py - oy)), 1, -1, cv2.LINE_AA); paint_at(mm, ox, oy, '#aaa69c')
        mm = np.zeros_like(m); cv2.rectangle(mm, (int(px - 2 * S - ox), int(py - 9 * S - oy)), (int(px + 2 * S - ox), int(py - 7 * S - oy)), 1, -1, cv2.LINE_AA); paint_at(mm, ox, oy, '#dcd7ca')
        mm = np.zeros_like(m); cv2.circle(mm, (int(px - ox), int(py - 10 * S - oy)), int(1.6 * S), 1, -1, cv2.LINE_AA); paint_at(mm, ox, oy, '#9a7a4a')

for p, ax, ay in anchors:
    if p['id'] == 'torch':
        torch_tower(ax, ay + 6)
    if p['id'] == 'main-gate':
        gate(ax - 6, ay)

# ------------------------------------------------------------------ 7. trees
def draw_tree(x, y, r, palette):
    dark, mid, light = palette
    m, ox, oy = local(x - r * 1.3, y - r * 1.3, x + r * 1.8, y + r * 1.6, int(r))
    def C(cx, cy, rr, color, op=1.0, blur=0, ell=None):
        mm = np.zeros_like(m)
        if ell:
            cv2.ellipse(mm, (int(cx - ox), int(cy - oy)), ell, 0, 0, 360, 1, -1, cv2.LINE_AA)
        else:
            cv2.circle(mm, (int(cx - ox), int(cy - oy)), max(1, int(rr)), 1, -1, cv2.LINE_AA)
        if blur: mm = cv2.GaussianBlur(mm, (0, 0), blur)
        paint_at(mm, ox, oy, color, op)
    C(x + r * 0.5, y + r * 0.6, 0, '#1b3a1a', 0.35, max(1, r * 0.25), (int(r * 1.05), int(r * 0.7)))
    C(x, y, r, dark)
    C(x - r * 0.12, y - r * 0.12, r * 0.82, mid)
    C(x - r * 0.35, y - r * 0.38, r * 0.32, light, 0.9)

PAL = [('#2f7a3a', '#47a04a', '#8fd36f'), ('#2c6e37', '#3f9443', '#7cc760'), ('#3a8340', '#58b04f', '#a2dc7c')]

def tree_points(mask, spacing):
    dist = ndi.distance_transform_edt(mask)
    pts = []
    ys, xs = np.nonzero(mask)
    taken = np.zeros(mask.shape, np.uint8)
    for i in rng.permutation(len(xs)):
        x, y = xs[i], ys[i]
        if taken[y, x]:
            continue
        pts.append((x, y, min(max(dist[y, x], 3.5), 9)))
        cv2.circle(taken, (int(x), int(y)), int(spacing), 1, -1)
    return pts

tr = cv2.morphologyEx(trees.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).astype(bool)
tr &= ~(bld.astype(bool)) & ~roads & ~water
tps = tree_points(tr, 6)
out_mask = (1 - cv2.dilate(campus.astype(np.uint8), np.ones((35, 35), np.uint8))).astype(bool) & ~cv2.dilate(mainroad.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
cand = np.argwhere(out_mask)
outer = []
centres = cand[rng.choice(len(cand), size=min(70, len(cand)), replace=False)]
for cy, cx in centres:
    k = int(rng.integers(6, 22))
    sd = rng.uniform(8, 22)
    for _ in range(k):
        x, y = cx + rng.normal(0, sd), cy + rng.normal(0, sd * 0.7)
        xi, yi = int(x), int(y)
        if 0 <= yi < h0 and 0 <= xi < w0 and out_mask[yi, xi]:
            outer.append((x, y, rng.uniform(5, 9)))
for y, x in cand[rng.choice(len(cand), size=min(160, len(cand)), replace=False)]:
    outer.append((x, y, rng.uniform(4, 7)))
allt = [(x, y, r * 0.95, True) for x, y, r in tps] + [(x, y, r, False) for x, y, r in outer]
for x, y, r, inside in sorted(allt, key=lambda t: t[1]):
    draw_tree(x * S, y * S, r * S * 0.85, PAL[int(x * 13 + y * 7) % 3] if inside else ('#2a6331', '#3d8640', '#6fb85a'))

# ------------------------------------------------------------------ 7b. stickers from Drive, part of the artwork
from PIL import Image as PILImage
# sports stickers sit centred on the ground/court/pool traced from the map
def rc(r):
    return (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
SPORT = {
    'upper-ground': (rc(UPPER_PITCH)[0], rc(UPPER_PITCH)[1] + 10, 104),
    'basketball-court': (rc(BASKETBALL)[0] - 2, rc(BASKETBALL)[1] + 6, 60),
    'volleyball-court': (rc(VOLLEY)[0] + 4, rc(VOLLEY)[1] + 6, 60),
    'tennis-court': (rc(TENNIS)[0] + 10, rc(TENNIS)[1] + 6, 60),
    'swimming-pool': (1027 - X0, 1119 - Y0 + 4, 72),
}
CAT_GLOW = {'canteen': '#f59e0b', 'building': '#3b82f6', 'hostel': '#22c55e'}
jobs = []
for p, ax, ay in anchors:
    if not has_sticker(p['id']):
        continue
    if p['id'] in SPORT:
        cx, cy, width = SPORT[p['id']]
    elif p['id'] == 'fmsc':
        # one faculty sticker over the middle of the FMSC complex
        cx, cy, width = 1392 - X0, 958 - Y0, 104
    elif p['id'] in sticker_jobs and p['cat'] != 'canteen':
        pts = sticker_jobs[p['id']]['pts']
        cx = (pts[:, 0].min() + pts[:, 0].max()) / 2
        cy = (pts[:, 1].min() + pts[:, 1].max()) / 2
        width = float(np.clip(max(pts[:, 0].max() - pts[:, 0].min(), (pts[:, 1].max() - pts[:, 1].min()) * 1.2) * 1.25, 46, 112))
    elif p['id'] in sticker_jobs:
        pts = sticker_jobs[p['id']]['pts']
        cx = (pts[:, 0].min() + pts[:, 0].max()) / 2
        cy = (pts[:, 1].min() + pts[:, 1].max()) / 2
        width = float(np.clip(max(pts[:, 0].max() - pts[:, 0].min(), (pts[:, 1].max() - pts[:, 1].min()) * 1.2) * 1.3, 72, 92))
    else:
        cx, cy = ax, ay
        width = 66 if p['cat'] == 'canteen' else 54
    jobs.append((p, cx, cy, width))

placed = {}
# canteens last so they sit on top of a building they are inside
for p, cx, cy, width in sorted(jobs, key=lambda j: (j[0]['cat'] == 'canteen', j[2])):
    st = PILImage.open(STK + p['id'] + '.png').convert('RGBA')
    wpx = int(width * S)
    hpx = int(st.height * wpx / st.width)
    st = st.resize((wpx, hpx), PILImage.LANCZOS)
    arr = np.asarray(st).astype(np.float32)
    al = arr[..., 3] / 255
    # the sticker's base sits on the building's spot: centre ~62% down the sticker
    ox = int(cx * S - wpx / 2)
    oy = int(cy * S - hpx * 0.62)
    # soft ground shadow + category glow under the base
    g, gx, gy = local(ox, oy + hpx * 0.45, ox + wpx, oy + hpx * 1.05, int(10 * S))
    cv2.ellipse(g, (int(cx * S - gx + wpx * 0.06), int(oy + hpx * 0.8 - gy)), (int(wpx * 0.5), int(hpx * 0.22)), 0, 0, 360, 1, -1, cv2.LINE_AA)
    paint_at(cv2.GaussianBlur(g, (0, 0), 4 * S), gx, gy, '#1d3a1c', 0.35)
    g2 = np.zeros_like(g)
    cv2.ellipse(g2, (int(cx * S - gx), int(oy + hpx * 0.74 - gy)), (int(wpx * 0.46), int(hpx * 0.24)), 0, 0, 360, 1, -1, cv2.LINE_AA)
    paint_at(cv2.GaussianBlur(g2, (0, 0), 2 * S), gx, gy, CAT_GLOW[p['cat']], 0.5 if p['cat'] == 'canteen' else 0.2)
    paint_at(al, ox, oy, arr[..., :3])
    placed[p['id']] = dict(x=float(cx + X0), y=float(cy + Y0), top=float(oy / S + Y0), bottom=float((oy + hpx) / S + Y0))
json.dump(placed, open(OUT + 'sticker_positions.json', 'w'), indent=1)

# ------------------------------------------------------------------ 8. finish
# gentle vignette and warm light from the top-left
v = (((xx / RW - 0.45) ** 2) * 1.2 + ((yy / RH - 0.45) ** 2)) ** 0.5
canvas *= np.clip(1.08 - v * 0.28, 0.85, 1.05)[..., None]
light = np.clip(1 - (xx / RW * 0.5 + yy / RH * 0.5), 0, 1)
canvas += (light * 10)[..., None]
out = np.clip(canvas, 0, 255).astype(np.uint8)
cv2.imwrite(OUT + 'campus-illustrated.png', cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
json.dump(dict(x0=X0, y0=Y0, x1=X1, y1=Y1, scale=S, width=RW, height=RH), open(OUT + 'meta.json', 'w'))
print('done', RW, RH, len(footprints), 'footprints', len(tps), 'trees', sorted(used_places))
