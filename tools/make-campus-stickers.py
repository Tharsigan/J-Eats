"""Draw isometric campus stickers in the style of the Drive stickers (flat colours, dark outlines,
grass slab with a soil edge) for places that have no sticker in Drive.

Output: /tmp/out/stickers_hi/<id>.png (RGBA, 640 px wide).
"""
import math
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

OUT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/out/stickers_hi/'
SS = 4  # supersampling
INK = (58, 42, 34, 255)
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'


class Iso:
    def __init__(self, w, h, ox, oy):
        self.w, self.h, self.ox, self.oy = w, h, ox, oy
        self.im = Image.new('RGBA', (w * SS, h * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def p(self, x, y, z=0):
        return ((self.ox + (x - y)) * SS, (self.oy + (x + y) * 0.5 - z) * SS)

    def poly(self, pts, fill, line=1.6, ink=INK):
        q = [self.p(*pt) for pt in pts]
        self.d.polygon(q, fill=fill)
        if line:
            self.d.line(q + [q[0]], fill=ink, width=max(1, int(line * SS)), joint='curve')

    def line(self, a, b, fill=INK, w=1.4):
        self.d.line([self.p(*a), self.p(*b)], fill=fill, width=max(1, int(w * SS)))

    def box(self, x, y, z, dx, dy, dz, top, left, right, line=1.6):
        """Faces seen from the viewer: top, the y=y+dy face (left) and the x=x+dx face (right)."""
        x1, y1, z1 = x + dx, y + dy, z + dz
        self.poly([(x, y1, z), (x1, y1, z), (x1, y1, z1), (x, y1, z1)], left, line)
        self.poly([(x1, y, z), (x1, y1, z), (x1, y1, z1), (x1, y, z1)], right, line)
        self.poly([(x, y, z1), (x1, y, z1), (x1, y1, z1), (x, y1, z1)], top, line)

    def face_pt(self, face, x, y, z, dx, dy, u, v):
        """Point on a wall: face 'L' is y=y+dy (u along x), 'R' is x=x+dx (u along y); v is height."""
        if face == 'L':
            return (x + u, y + dy, z + v)
        return (x + dx, y + u, z + v)

    def window(self, face, x, y, z, dx, dy, u, v, w, h, fill, frame=INK, line=1.0):
        pts = [self.face_pt(face, x, y, z, dx, dy, uu, vv) for uu, vv in ((u, v), (u + w, v), (u + w, v + h), (u, v + h))]
        self.poly(pts, fill, line, frame)

    def slab(self, x0, y0, x1, y1, top, edge=(232, 220, 190, 255), soil=(196, 132, 84, 255), soil2=(166, 106, 64, 255), cut=10, th=9):
        """Grass slab with chamfered corners and a soil edge, like the Drive stickers."""
        c = cut
        outline = [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)]
        # soil sides (visible: along x1 and y1 plus the chamfers between)
        vis = [(x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c)]
        for a, b in zip(vis[:-1], vis[1:]):
            col = soil if a[0] == b[0] else soil2 if a[1] == b[1] else soil
            self.poly([(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], -th), (a[0], a[1], -th)], col, 1.4)
        # light rim then top
        self.poly([(px, py, 0) for px, py in outline], edge, 1.6)
        r = 3
        inner = [(x0 + c + r * 0.4, y0 + r), (x1 - c - r * 0.4, y0 + r), (x1 - r, y0 + c + r * 0.4), (x1 - r, y1 - c - r * 0.4),
                 (x1 - c - r * 0.4, y1 - r), (x0 + c + r * 0.4, y1 - r), (x0 + r, y1 - c - r * 0.4), (x0 + r, y0 + c + r * 0.4)]
        self.poly([(px, py, 0.1) for px, py in inner], top, 0)

    def tree(self, x, y, h=34, r=11, leaf=(86, 160, 72, 255), leaf2=(120, 190, 92, 255)):
        bx, by = self.p(x, y, 0)
        tx, ty = self.p(x, y, h)
        # ground shadow
        self.d.ellipse([bx - r * 1.1 * SS, by - r * 0.45 * SS, bx + r * 1.1 * SS, by + r * 0.45 * SS], fill=(40, 70, 30, 70))
        self.d.line([(bx, by), (tx, ty + r * 0.5 * SS)], fill=(110, 76, 50, 255), width=int(2.4 * SS))
        for (dx, dy, rr, col) in ((-r * 0.55, r * 0.15, r * 0.8, leaf), (r * 0.55, r * 0.2, r * 0.8, leaf), (0, -r * 0.35, r * 0.9, leaf)):
            cx, cy = tx + dx * SS, ty + dy * SS
            self.d.ellipse([cx - rr * SS, cy - rr * SS, cx + rr * SS, cy + rr * SS], fill=col, outline=INK, width=int(1.3 * SS))
        cx, cy = tx - r * 0.25 * SS, ty - r * 0.55 * SS
        self.d.ellipse([cx - r * 0.35 * SS, cy - r * 0.3 * SS, cx + r * 0.35 * SS, cy + r * 0.3 * SS], fill=leaf2)

    def palm(self, x, y, h=60):
        bx, by = self.p(x, y, 0)
        tx, ty = self.p(x, y, h)
        self.d.line([(bx, by), (tx, ty)], fill=(120, 86, 58, 255), width=int(2 * SS))
        for a in range(0, 360, 45):
            ex = tx + math.cos(math.radians(a)) * 13 * SS
            ey = ty + math.sin(math.radians(a)) * 5 * SS + 4 * SS
            self.d.line([(tx, ty), (ex, ey)], fill=(60, 110, 50, 255), width=int(2.2 * SS))

    def person(self, x, y, shirt):
        bx, by = self.p(x, y, 0)
        self.d.rounded_rectangle([bx - 1.6 * SS, by - 9 * SS, bx + 1.6 * SS, by], radius=1.5 * SS, fill=(50, 50, 70, 255))
        self.d.rounded_rectangle([bx - 2.2 * SS, by - 15 * SS, bx + 2.2 * SS, by - 8 * SS], radius=1.5 * SS, fill=shirt, outline=INK, width=SS)
        self.d.ellipse([bx - 1.9 * SS, by - 19 * SS, bx + 1.9 * SS, by - 15 * SS], fill=(150, 104, 72, 255), outline=INK, width=SS)

    def sign(self, face, x, y, z, dx, dy, u, v, w, h, text, bg, fg=(255, 255, 255, 255)):
        """Text plate on a wall, drawn flat then mapped onto the wall with an affine transform."""
        self.window(face, x, y, z, dx, dy, u, v, w, h, bg, INK, 1.2)
        pw, ph = int(w * 12), int(h * 12)
        plate = Image.new('RGBA', (pw, ph), (0, 0, 0, 0))
        dr = ImageDraw.Draw(plate)
        size = int(ph * 0.62)
        f = ImageFont.truetype(FONT, size)
        while dr.textlength(text, font=f) > pw * 0.9 and size > 6:
            size -= 2
            f = ImageFont.truetype(FONT, size)
        tw = dr.textlength(text, font=f)
        dr.text(((pw - tw) / 2, (ph - size) / 2 - size * 0.1), text, font=f, fill=fg)
        # map plate (0,0)->top-left, (pw,0)->top-right, (0,ph)->bottom-left in screen space
        # on the right-hand wall +u runs right-to-left on screen, so the text starts at u + w
        ul, ur = (u, u + w) if face == 'L' else (u + w, u)
        p00 = self.p(*self.face_pt(face, x, y, z, dx, dy, ul, v + h))
        p10 = self.p(*self.face_pt(face, x, y, z, dx, dy, ur, v + h))
        p01 = self.p(*self.face_pt(face, x, y, z, dx, dy, ul, v))
        # inverse affine: screen -> plate
        ax, ay = (p10[0] - p00[0]) / pw, (p10[1] - p00[1]) / pw
        bx, by = (p01[0] - p00[0]) / ph, (p01[1] - p00[1]) / ph
        det = ax * by - bx * ay
        ia, ib, ic, idd = by / det, -bx / det, -ay / det, ax / det
        coeffs = (ia, ib, -(ia * p00[0] + ib * p00[1]), ic, idd, -(ic * p00[0] + idd * p00[1]))
        warped = plate.transform(self.im.size, Image.AFFINE, coeffs, resample=Image.BICUBIC)
        self.im.alpha_composite(warped)

    def save(self, name):
        im = self.im.resize((self.w, self.h), Image.LANCZOS)
        bb = im.getbbox()
        im = im.crop((max(0, bb[0] - 2), max(0, bb[1] - 2), min(self.w, bb[2] + 2), min(self.h, bb[3] + 2)))
        if im.width > 640:
            im = im.resize((640, int(im.height * 640 / im.width)), Image.LANCZOS)
        im.save(OUT + name + '.png')
        print(name, im.size)


GRASS = (150, 196, 92, 255)
GRASS2 = (136, 184, 80, 255)
W = (240, 238, 230, 255)
WL = (214, 210, 200, 255)
WR = (190, 186, 176, 255)


def hela_bojuna():
    s = Iso(480, 360, 240, 70)
    s.slab(0, 0, 200, 160, (214, 206, 186, 255), cut=10)
    # tiled floor
    s.poly([(8, 8, 0.2), (192, 8, 0.2), (192, 152, 0.2), (8, 152, 0.2)], (226, 218, 196, 255), 0)
    for i in range(16, 192, 16):
        s.line((i, 8, 0.3), (i, 152, 0.3), (205, 196, 172, 255), 0.8)
    for j in range(16, 152, 16):
        s.line((8, j, 0.3), (192, j, 0.3), (205, 196, 172, 255), 0.8)
    # back walls (cutaway): along y=0 and x=0
    s.box(0, 0, 0, 200, 6, 58, (236, 232, 222, 255), (246, 245, 240, 255), WR)
    s.box(0, 6, 0, 6, 154, 58, (236, 232, 222, 255), (230, 228, 220, 255), (246, 245, 240, 255))
    # sign and menu on the back wall (face L of the back wall)
    s.sign('L', 0, 0, 0, 200, 6, 112, 38, 70, 14, 'HELA BOJUNA', (220, 38, 38, 255))
    s.window('L', 0, 0, 0, 200, 6, 84, 14, 18, 30, (250, 250, 250, 255), INK, 1)
    for k in range(6):
        s.line((86, 6, 40 - k * 4), (100, 6, 40 - k * 4), (200, 60, 60, 255), 0.8)
    s.window('L', 0, 0, 0, 200, 6, 152, 12, 16, 22, (120, 170, 60, 255), INK, 1)
    # door on side wall
    s.window('R', 0, 6, 0, 6, 154, 100, 0, 20, 34, (120, 80, 52, 255), INK, 1.2)
    # glass food counter along the back
    s.box(14, 14, 0, 120, 18, 16, (200, 204, 210, 255), (176, 182, 190, 255), (150, 156, 164, 255))
    s.box(16, 16, 16, 116, 14, 13, (196, 226, 240, 200), (170, 214, 234, 190), (150, 200, 224, 190), 1.2)
    for k, col in enumerate([(232, 176, 70, 255), (214, 120, 60, 255), (240, 200, 90, 255), (190, 90, 60, 255), (232, 176, 70, 255)]):
        s.box(22 + k * 22, 20, 18, 14, 7, 3, col, col, col, 0.8)
    s.person(70, 8, (220, 40, 40, 255))
    # fridge
    s.box(150, 14, 0, 18, 16, 40, (220, 224, 230, 255), (190, 220, 236, 255), (170, 176, 186, 255))
    # tables with blue chairs, front half
    for tx, ty in ((40, 70), (100, 70), (40, 112), (100, 112), (150, 92)):
        for cx, cy in ((tx - 9, ty + 2), (tx + 26, ty + 2)):
            s.box(cx, cy, 0, 7, 8, 7, (40, 110, 220, 255), (30, 90, 190, 255), (24, 74, 160, 255), 1.0)
            s.box(cx + (0 if cx < tx else 5), cy, 7, 2, 8, 9, (40, 110, 220, 255), (30, 90, 190, 255), (24, 74, 160, 255), 1.0)
        s.box(tx + 9, ty + 4, 0, 3, 3, 12, (150, 150, 150, 255), (130, 130, 130, 255), (110, 110, 110, 255), 0.8)
        s.box(tx, ty, 12, 22, 12, 2, (236, 236, 236, 255), (200, 200, 200, 255), (180, 180, 180, 255), 1.0)
    s.person(130, 128, (40, 120, 200, 255))
    s.person(62, 96, (240, 170, 40, 255))
    s.save('hela-bojuna')


def campus_ground():
    s = Iso(640, 420, 300, 60)
    s.slab(0, 0, 280, 220, GRASS, cut=12)
    # striped outfield
    for i in range(0, 12):
        y0 = 30 + i * 15
        s.poly([(14, y0, 0.2), (266, y0, 0.2), (266, min(y0 + 7, 210), 0.2), (14, min(y0 + 7, 210), 0.2)], GRASS2, 0)
    # dusty patches in front, as in the photo
    for (cx, cy, rx, ry) in ((150, 175, 70, 22), (70, 150, 30, 12), (215, 140, 26, 10)):
        pts = [(cx + rx * math.cos(a / 18 * math.pi), cy + ry * math.sin(a / 18 * math.pi), 0.3) for a in range(36)]
        s.poly(pts, (204, 150, 104, 255), 0)
    # pitch strip and boundary
    s.poly([(80, 112, 0.4), (200, 112, 0.4), (200, 120, 0.4), (80, 120, 0.4)], (214, 176, 120, 255), 0.8)
    pts = [(140 + 118 * math.cos(a / 36 * math.pi), 116 + 84 * math.sin(a / 36 * math.pi), 0.4) for a in range(72)]
    s.d.line([s.p(*q) for q in pts + [pts[0]]], fill=(250, 250, 240, 255), width=int(1.2 * SS))
    # goal posts
    for gx in (30,):
        s.line((gx, 95, 0), (gx, 95, 14), (255, 255, 255, 255), 1.6)
        s.line((gx, 125, 0), (gx, 125, 14), (255, 255, 255, 255), 1.6)
        s.line((gx, 95, 14), (gx, 125, 14), (255, 255, 255, 255), 1.6)
    # pavilion along the back: steps, posts and a long green corrugated roof
    for k in range(4):
        s.box(40, 6 + k * 4, 0, 150, 26 - k * 4, 10 - k * 2.4, (150, 150, 146, 255), (128, 128, 124, 255), (112, 112, 108, 255), 1.0)
    for px in range(42, 192, 25):
        s.box(px, 30, 0, 3, 3, 30, (90, 90, 90, 255), (70, 70, 70, 255), (60, 60, 60, 255), 0.8)
    roof = [(36, 2, 38), (196, 2, 38), (196, 36, 30), (36, 36, 30)]
    s.poly(roof, (166, 186, 64, 255), 1.6)
    for rx in range(44, 196, 8):
        s.line((rx, 3, 37.8), (rx, 35, 30.2), (140, 160, 50, 255), 0.7)
    s.poly([(36, 36, 30), (196, 36, 30), (196, 36, 27), (36, 36, 27)], (120, 140, 40, 255), 1.0)
    # club house with a maroon roof at the end
    s.box(206, 4, 0, 50, 40, 30, (230, 228, 222, 255), (236, 234, 228, 255), (206, 204, 198, 255))
    s.poly([(202, 0, 30), (260, 0, 30), (246, 24, 42), (216, 24, 42)], (170, 76, 80, 255), 1.4)
    s.poly([(202, 48, 30), (260, 48, 30), (246, 24, 42), (216, 24, 42)], (150, 60, 64, 255), 1.4)
    s.poly([(260, 0, 30), (260, 48, 30), (246, 24, 42)], (124, 46, 50, 255), 1.4)
    for k in range(3):
        s.window('L', 206, 4, 0, 50, 40, 6 + k * 15, 8, 9, 12, (120, 160, 190, 255))
    s.window('R', 206, 4, 0, 50, 40, 8, 8, 10, 12, (120, 160, 190, 255))
    s.window('R', 206, 4, 0, 50, 40, 24, 0, 10, 18, (110, 80, 56, 255))
    # trees on the left and floodlight
    s.tree(10, 40, 40, 13)
    s.tree(14, 74, 34, 11)
    s.line((270, 20, 0), (270, 20, 64), (90, 90, 90, 255), 1.6)
    s.box(266, 18, 64, 8, 4, 5, (240, 240, 230, 255), (220, 220, 210, 255), (200, 200, 190, 255), 1.0)
    # players
    for (x, y, c) in ((120, 120, (40, 70, 160, 255)), (150, 100, (240, 240, 240, 255)), (180, 128, (40, 70, 160, 255)), (100, 92, (230, 230, 230, 255)), (205, 105, (30, 30, 60, 255))):
        s.person(x, y, c)
    s.save('campus-ground')


def faculty_of_computing():
    s = Iso(520, 520, 230, 160)
    s.slab(0, 0, 200, 170, GRASS, cut=10)
    # paved forecourt and path
    s.poly([(20, 120, 0.2), (190, 120, 0.2), (190, 160, 0.2), (20, 160, 0.2)], (204, 200, 190, 255), 0.8)
    x, y, dx, dy, h = 24, 18, 150, 92, 104
    s.box(x, y, 0, dx, dy, h, (120, 128, 138, 255), (236, 238, 240, 255), (204, 208, 214, 255))
    # parapet
    s.box(x - 2, y - 2, h, dx + 4, 4, 5, (100, 108, 118, 255), (210, 214, 220, 255), (180, 186, 194, 255), 1.0)
    s.box(x - 2, y + dy - 2, h, dx + 4, 4, 5, (100, 108, 118, 255), (210, 214, 220, 255), (180, 186, 194, 255), 1.0)
    s.box(x + dx - 2, y - 2, h, 4, dy + 4, 5, (100, 108, 118, 255), (210, 214, 220, 255), (180, 186, 194, 255), 1.0)
    # blue glass bands, four floors
    for f in range(4):
        v = 14 + f * 22
        s.window('L', x, y, 0, dx, dy, 6, v, dx - 12, 12, (74, 140, 210, 255), INK, 1.2)
        for k in range(1, 10):
            uu = 6 + k * (dx - 12) / 10
            s.line(s.face_pt('L', x, y, 0, dx, dy, uu, v) if False else (x + uu, y + dy, v), (x + uu, y + dy, v + 12), (40, 90, 150, 255), 0.8)
        s.window('R', x, y, 0, dx, dy, 6, v, dy - 12, 12, (60, 120, 190, 255), INK, 1.2)
        for k in range(1, 6):
            uu = 6 + k * (dy - 12) / 6
            s.line((x + dx, y + uu, v), (x + dx, y + uu, v + 12), (36, 80, 140, 255), 0.8)
    # entrance canopy and sign
    s.box(x + 50, y + dy, 0, 44, 10, 2, (180, 180, 180, 255), (140, 140, 140, 255), (120, 120, 120, 255), 0.8)
    s.window('L', x, y, 0, dx, dy, 58, 0, 28, 12, (60, 70, 84, 255))
    s.box(x + 46, y + dy, 13, 52, 16, 3, (59, 130, 246, 255), (40, 100, 210, 255), (30, 80, 180, 255), 1.2)
    s.box(x + 46, y + dy + 13, 0, 2, 2, 13, (90, 90, 90, 255), (70, 70, 70, 255), (60, 60, 60, 255), 0.6)
    s.box(x + 96, y + dy + 13, 0, 2, 2, 13, (90, 90, 90, 255), (70, 70, 70, 255), (60, 60, 60, 255), 0.6)
    s.sign('L', x, y, 0, dx, dy, 26, 96, 98, 6, 'FACULTY OF COMPUTING', (30, 58, 110, 255))
    # trees and people
    s.tree(12, 150, 36, 12)
    s.tree(186, 130, 30, 10)
    s.palm(184, 20, 80)
    s.person(110, 140, (230, 90, 60, 255))
    s.person(60, 146, (60, 160, 90, 255))
    s.save('faculty-of-computing')


def gymnasium():
    s = Iso(560, 460, 250, 130)
    s.slab(0, 0, 220, 180, GRASS, cut=10)
    s.poly([(10, 130, 0.2), (210, 130, 0.2), (210, 170, 0.2), (10, 170, 0.2)], (196, 196, 196, 255), 0.8)
    x, y, dx, dy, h = 22, 20, 176, 100, 48
    s.tree(12, 30, 38, 12)
    s.box(x, y, 0, dx, dy, h, (230, 222, 196, 255), (238, 228, 200, 255), (212, 200, 170, 255))
    # roof with the ridge along x: back slope, gable end (x = x+dx), then the front slope
    rh = 26
    s.poly([(x - 4, y - 4, h - 2), (x + dx + 4, y - 4, h - 2), (x + dx + 4, y + dy / 2, h + rh), (x - 4, y + dy / 2, h + rh)], (150, 162, 172, 255), 1.6)
    s.poly([(x + dx, y, h), (x + dx, y + dy, h), (x + dx, y + dy / 2, h + rh)], (212, 200, 170, 255), 1.6)
    s.poly([(x - 4, y + dy / 2, h + rh), (x + dx + 4, y + dy / 2, h + rh), (x + dx + 4, y + dy + 4, h - 2), (x - 4, y + dy + 4, h - 2)], (128, 140, 150, 255), 1.6)
    for k in range(0, dx + 8, 8):
        s.line((x - 4 + k, y + dy / 2, h + rh), (x - 4 + k, y + dy + 4, h - 2), (108, 118, 128, 255), 0.7)
    # clerestory windows and big doors
    for k in range(8):
        s.window('L', x, y, 0, dx, dy, 10 + k * 20, 30, 12, 10, (150, 190, 220, 255))
    s.window('L', x, y, 0, dx, dy, 70, 0, 36, 24, (110, 80, 56, 255), INK, 1.4)
    s.line((x + 88, y + dy, 0), (x + 88, y + dy, 24), INK, 1.0)
    s.window('R', x, y, 0, dx, dy, 30, 30, 40, 10, (150, 190, 220, 255))
    s.window('R', x, y, 0, dx, dy, 40, 0, 20, 22, (110, 80, 56, 255))
    s.sign('R', x, y, 0, dx, dy, 26, 49, 48, 9, 'GYMNASIUM', (220, 90, 40, 255))
    # trees and people
    s.tree(208, 150, 30, 10)
    s.tree(14, 150, 32, 11)
    s.person(120, 150, (40, 120, 200, 255))
    s.person(134, 156, (220, 60, 60, 255))
    s.save('gymnasium')


if __name__ == '__main__':
    hela_bojuna()
    campus_ground()
    faculty_of_computing()
    gymnasium()
