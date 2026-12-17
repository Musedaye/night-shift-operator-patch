#!/usr/bin/env python3
"""Night Shift Operator: retro-futuristic mission patch.

Pure-stdlib vector renderer: shapes are rasterised at 2x on a scanline
polygon filler, box-downsampled to 1024x1024 and written as a PNG.
Deterministic, no network, no third-party packages.
"""
import math
import os
import struct
import sys
import zlib

SS = 2
W = 1024 * SS
H = 1024 * SS

INK = (8, 20, 38)
NAVY = (13, 43, 84)
NAVY_DARK = (6, 17, 36)
VISOR = (10, 31, 61)
CREAM = (246, 231, 200)
AMBER = (255, 180, 58)
ORANGE = (255, 106, 43)
RED = (230, 59, 46)
TEAL = (14, 124, 134)
TEAL_BRIGHT = (37, 194, 160)

rows = [bytearray(W * 3) for _ in range(H)]
CLIP = None  # (cx, cy, r) in design coordinates, or None


def fill_poly(pts, color):
    """Even-odd scanline fill. pts in design (1024) coordinates."""
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    y0 = max(0, int(math.floor(min(ys))))
    y1 = min(H - 1, int(math.ceil(max(ys))))
    n = len(p)
    r, g, b = color
    for yy in range(y0, y1 + 1):
        yc = yy + 0.5
        xs = []
        for i in range(n):
            x1, y1e = p[i]
            x2, y2e = p[(i + 1) % n]
            if (y1e <= yc < y2e) or (y2e <= yc < y1e):
                xs.append(x1 + (yc - y1e) * (x2 - x1) / (y2e - y1e))
        if len(xs) < 2:
            continue
        xs.sort()
        lo, hi = 0, W - 1
        if CLIP is not None:
            cx, cy, cr = CLIP[0] * SS, CLIP[1] * SS, CLIP[2] * SS
            dy = yc - cy
            if abs(dy) >= cr:
                continue
            dx = math.sqrt(cr * cr - dy * dy)
            lo = max(lo, int(math.ceil(cx - dx)))
            hi = min(hi, int(math.floor(cx + dx)))
        row = rows[yy]
        for i in range(0, len(xs) - 1, 2):
            a = max(lo, int(math.ceil(xs[i] - 0.5)))
            c = min(hi, int(math.floor(xs[i + 1] - 0.5)))
            if c < a:
                continue
            seg = bytes((r, g, b)) * (c - a + 1)
            row[a * 3:(c + 1) * 3] = seg


def rect(x0, y0, x1, y1, color):
    fill_poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], color)


def ellipse_pts(cx, cy, rx, ry, rot=0.0, seg=96, a0=0.0, a1=2 * math.pi):
    ca, sa = math.cos(rot), math.sin(rot)
    out = []
    steps = max(8, int(seg * abs(a1 - a0) / (2 * math.pi)))
    for i in range(steps + 1):
        t = a0 + (a1 - a0) * i / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return out


def circle(cx, cy, r, color):
    fill_poly(ellipse_pts(cx, cy, r, r), color)


def ring(cx, cy, rx, ry, width, color, rot=0.0):
    outer = ellipse_pts(cx, cy, rx + width / 2, ry + width / 2, rot)
    inner = ellipse_pts(cx, cy, rx - width / 2, ry - width / 2, rot)
    fill_poly(outer + inner[::-1], color)


def rounded_rect(x0, y0, x1, y1, rad, color):
    pts = []
    for cx, cy, a0 in ((x1 - rad, y0 + rad, -math.pi / 2), (x1 - rad, y1 - rad, 0.0),
                       (x0 + rad, y1 - rad, math.pi / 2), (x0 + rad, y0 + rad, math.pi)):
        pts += ellipse_pts(cx, cy, rad, rad, 0.0, 48, a0, a0 + math.pi / 2)
    fill_poly(pts, color)


def stroke(pts, width, color, closed=False):
    """Thick polyline with round caps and joins."""
    seq = list(pts) + ([pts[0]] if closed else [])
    hw = width / 2
    for (x1, y1), (x2, y2) in zip(seq, seq[1:]):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * hw, dx / ln * hw
        fill_poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
    for x, y in seq:
        circle(x, y, hw, color)


def star(cx, cy, r_out, r_in, color, rot=-math.pi / 2, points=5):
    pts = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_in
        t = rot + i * math.pi / points
        pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    fill_poly(pts, color)


def sparkle(cx, cy, r, color):
    pts = [(cx, cy - r), (cx + r * 0.22, cy - r * 0.22), (cx + r, cy),
           (cx + r * 0.22, cy + r * 0.22), (cx, cy + r),
           (cx - r * 0.22, cy + r * 0.22), (cx - r, cy),
           (cx - r * 0.22, cy - r * 0.22)]
    fill_poly(pts, color)


# ---- stroke glyphs, unit box: x 0..0.62, y 0 (bottom) .. 1 (top) ----
def _arc(cx, cy, rx, ry, a0, a1, seg=20):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / seg),
             cy + ry * math.sin(a0 + (a1 - a0) * i / seg)) for i in range(seg + 1)]


GLYPHS = {
    'A': [[(0, 0), (0.31, 1), (0.62, 0)], [(0.13, 0.36), (0.49, 0.36)]],
    'E': [[(0.56, 1), (0.04, 1), (0.04, 0), (0.56, 0)], [(0.04, 0.52), (0.46, 0.52)]],
    'F': [[(0.56, 1), (0.04, 1), (0.04, 0)], [(0.04, 0.52), (0.44, 0.52)]],
    'G': [_arc(0.31, 0.5, 0.29, 0.5, 0.65, 2 * math.pi - 0.15),
          [(0.31, 0.42), (0.60, 0.42), (0.60, 0.08)]],
    'H': [[(0.04, 0), (0.04, 1)], [(0.58, 0), (0.58, 1)], [(0.04, 0.5), (0.58, 0.5)]],
    'I': [[(0.31, 0), (0.31, 1)], [(0.10, 1), (0.52, 1)], [(0.10, 0), (0.52, 0)]],
    'M': [[(0, 0), (0, 1), (0.31, 0.38), (0.62, 1), (0.62, 0)]],
    'N': [[(0.02, 0), (0.02, 1), (0.60, 0), (0.60, 1)]],
    'O': [_arc(0.31, 0.5, 0.29, 0.5, 0, 2 * math.pi, 36)],
    'P': [[(0.04, 0), (0.04, 1), (0.40, 1)] + _arc(0.40, 0.75, 0.20, 0.25, math.pi / 2, -math.pi / 2) + [(0.04, 0.5)]],
    'R': [[(0.04, 0), (0.04, 1), (0.40, 1)] + _arc(0.40, 0.75, 0.20, 0.25, math.pi / 2, -math.pi / 2) + [(0.04, 0.5)],
          [(0.34, 0.5), (0.62, 0)]],
    'S': [[(0.54, 0.88), (0.38, 1.0), (0.16, 0.96), (0.06, 0.80), (0.12, 0.64),
           (0.30, 0.54), (0.48, 0.44), (0.57, 0.30), (0.50, 0.12), (0.30, 0.0),
           (0.10, 0.06), (0.04, 0.16)]],
    'T': [[(0.02, 1), (0.60, 1)], [(0.31, 1), (0.31, 0)]],
    'U': [[(0.04, 1), (0.04, 0.30)] + _arc(0.31, 0.30, 0.27, 0.30, math.pi, 2 * math.pi) + [(0.58, 1)]],
    '2': [[(0.08, 0.82), (0.24, 1.0), (0.46, 0.94), (0.56, 0.76), (0.44, 0.52),
           (0.06, 0.02), (0.58, 0.02)]],
    '4': [[(0.42, 0), (0.42, 1), (0.04, 0.34), (0.60, 0.34)]],
    '7': [[(0.04, 1), (0.58, 1), (0.28, 0)]],
    '/': [[(0.10, 0), (0.52, 1)]],
    ' ': [],
}
ADV = 0.80


def draw_glyph(ch, origin, right, up, size, width, color):
    """origin = baseline-left centre of glyph box; right/up unit vectors."""
    for line in GLYPHS[ch]:
        pts = [(origin[0] + right[0] * (x - 0.31) * size + up[0] * y * size,
                origin[1] + right[1] * (x - 0.31) * size + up[1] * y * size)
               for x, y in line]
        stroke(pts, width, color)


def text_straight(text, cx, cy, size, color, tracking=1.0):
    """Centred on (cx, cy); size = cap height."""
    total = (len(text) - 1) * ADV * tracking + 0.62
    x = cx - total * size / 2 + 0.31 * size
    for ch in text:
        draw_glyph(ch, (x, cy + size / 2), (1, 0), (0, -1), size, size * 0.17, color)
        x += ADV * tracking * size


def text_arc(text, cx, cy, radius, size, color, bottom=False):
    """Letters along a circle. Top arc: tops point out. Bottom: tops point in,
    reading left to right."""
    step = ADV * size / radius
    start = -step * (len(text) - 1) / 2
    for i, ch in enumerate(text):
        a = start + i * step
        if not bottom:
            # angle from straight up, clockwise positive
            px, py = cx + radius * math.sin(a), cy - radius * math.cos(a)
            right = (math.cos(a), math.sin(a))
            up = (math.sin(a), -math.cos(a))
        else:
            px, py = cx + radius * math.sin(a), cy + radius * math.cos(a)
            right = (math.cos(a), -math.sin(a))
            up = (-math.sin(a), -math.cos(a))
        origin = (px - up[0] * size / 2, py - up[1] * size / 2)
        draw_glyph(ch, origin, right, up, size, size * 0.17, color)


def build():
    global CLIP
    rect(0, 0, 1024, 1024, NAVY_DARK)
    # corner stars outside the patch
    for x, y, r in ((52, 60, 13), (972, 52, 10), (60, 968, 10), (966, 962, 14),
                    (128, 34, 6), (896, 986, 6)):
        sparkle(x, y, r, CREAM)

    # patch body: cream band, then navy field
    circle(512, 512, 494, CREAM)
    circle(512, 512, 424, NAVY)
    ring(512, 512, 424, 424, 10, ORANGE)
    # stitch dashes on the cream band edges
    for i in range(72):
        t = i * 2 * math.pi / 72
        for rad in (486,):
            x, y = 512 + rad * math.cos(t), 512 + rad * math.sin(t)
            tx, ty = -math.sin(t), math.cos(t)
            stroke([(x - tx * 7, y - ty * 7), (x + tx * 7, y + ty * 7)], 4, ORANGE)

    # band lettering
    text_arc("NIGHT SHIFT", 512, 512, 458, 52, INK)
    text_arc("OPERATOR", 512, 512, 458, 52, INK, bottom=True)
    star(56, 512, 26, 11, ORANGE)
    star(968, 512, 26, 11, ORANGE)
    circle(56, 512, 6, INK)
    circle(968, 512, 6, INK)

    CLIP = (512, 512, 419)
    # field stars (deterministic LCG scatter, kept off the sun disc centre)
    seed = 20261217
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = 110 + seed % 804
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = 110 + seed % 804
        if math.hypot(x - 512, y - 512) > 405:
            continue
        if math.hypot(x - 512, y - 452) < 268:
            continue
        r = 2.5 + (seed % 3)
        circle(x, y, r, CREAM)
    for x, y, r in ((196, 268, 17), (846, 470, 14), (228, 640, 12), (812, 700, 15)):
        sparkle(x, y, r, CREAM)

    # retro sun disc with screen-print stripe cuts
    circle(512, 452, 254, AMBER)
    CLIP = (512, 452, 254)
    for y, hgt in ((560, 9), (592, 13), (632, 18), (680, 24)):
        rect(258, y, 766, y + hgt, NAVY)
    CLIP = (512, 512, 419)

    # crescent moon, upper right
    circle(738, 246, 84, CREAM)
    circle(776, 216, 72, NAVY)
    sparkle(806, 322, 16, AMBER)

    # orbit swoosh behind the operator
    ring(512, 512, 368, 132, 11, CREAM, rot=-0.30)
    # satellite riding the orbit, right side
    sx, sy = 858, 404
    rect(sx - 44, sy - 13, sx - 14, sy + 13, TEAL_BRIGHT)
    rect(sx + 14, sy - 13, sx + 44, sy + 13, TEAL_BRIGHT)
    circle(sx, sy, 17, CREAM)
    circle(sx, sy, 8, ORANGE)

    # torso: teal jacket, cream outline
    torso = [(356, 838), (668, 838), (692, 606), (332, 606)]
    fill_poly(torso, TEAL)
    stroke(torso, 12, CREAM, closed=True)
    # collar V and chest console
    fill_poly([(452, 606), (572, 606), (512, 690)], CREAM)
    rounded_rect(436, 692, 588, 796, 26, INK)
    for i, (bx, col) in enumerate(((472, RED), (512, AMBER), (552, TEAL_BRIGHT))):
        circle(bx, 722, 15, col)
        circle(bx - 4, 717, 4.5, CREAM)
    stroke([(458, 762), (486, 762), (498, 744), (514, 776), (528, 762), (566, 762)],
           8, TEAL_BRIGHT)
    # shoulder epaulettes with rank stripes
    for ex0, ex1 in ((336, 428), (596, 688)):
        rounded_rect(ex0, 600, ex1, 640, 16, ORANGE)
        stroke([(ex0 + 18, 620), (ex1 - 18, 620)], 7, CREAM)
    # jacket pocket stripes
    stroke([(368, 700), (416, 700)], 10, AMBER)
    stroke([(608, 700), (656, 700)], 10, AMBER)

    # neck
    rect(480, 552, 544, 612, INK)
    # headset band over the head
    band = ellipse_pts(512, 452, 168, 176, 0, 64, math.pi, 2 * math.pi)
    stroke(band, 20, ORANGE)
    # antenna + star
    stroke([(512, 306), (512, 238)], 13, CREAM)
    star(512, 208, 40, 17, ORANGE)
    star(512, 208, 40, 17, ORANGE)
    circle(512, 208, 8, CREAM)

    # head: ink silhouette, cream outline
    rounded_rect(366, 294, 658, 566, 96, CREAM)
    rounded_rect(378, 306, 646, 554, 86, INK)
    # forehead lamp strip
    rounded_rect(452, 332, 572, 356, 12, TEAL_BRIGHT)
    # visor with a teal rim so it separates from the head silhouette
    rounded_rect(396, 374, 628, 490, 56, TEAL_BRIGHT)
    rounded_rect(402, 380, 622, 484, 52, VISOR)
    # left eye: crescent moon; right eye: star
    circle(462, 432, 27, AMBER)
    circle(476, 420, 23, VISOR)
    star(562, 432, 30, 13, AMBER)
    # voice equaliser mouth
    for i, hgt in enumerate((16, 30, 42, 30, 16)):
        x = 452 + i * 30
        rounded_rect(x - 8, 528 - hgt / 2, x + 8, 528 + hgt / 2, 8, TEAL_BRIGHT)
    # ear cups over the head edges
    for ex in (362, 662):
        circle(ex, 448, 48, ORANGE)
        circle(ex, 448, 30, CREAM)
        circle(ex, 448, 15, INK)
        circle(ex, 448, 6, TEAL_BRIGHT)
    # mic boom from the right cup
    boom = [(662, 486), (640, 534), (596, 552)]
    stroke(boom, 11, CREAM)
    circle(588, 553, 15, ORANGE)
    circle(588, 553, 6, INK)

    # ribbon banner
    ribbon = [(232, 800), (792, 800), (792, 866), (232, 866)]
    fill_poly([(196, 814), (240, 814), (240, 880), (196, 880), (216, 847)], RED)
    fill_poly([(828, 814), (784, 814), (784, 880), (828, 880), (808, 847)], RED)
    fill_poly(ribbon, ORANGE)
    stroke(ribbon, 7, CREAM, closed=True)
    text_straight("AUTONOMOUS", 512, 834, 40, CREAM)
    # 24/7 under the ribbon, flanked by rules
    stroke([(356, 902), (438, 902)], 7, AMBER)
    stroke([(586, 902), (668, 902)], 7, AMBER)
    text_straight("24/7", 512, 902, 38, AMBER)
    CLIP = None


def write_png(path):
    raw = bytearray()
    for y in range(1024):
        raw.append(0)
        top, bot = rows[2 * y], rows[2 * y + 1]
        out = bytearray(1024 * 3)
        for x in range(1024):
            i = x * 6
            o = x * 3
            out[o] = (top[i] + top[i + 3] + bot[i] + bot[i + 3]) >> 2
            out[o + 1] = (top[i + 1] + top[i + 4] + bot[i + 1] + bot[i + 4]) >> 2
            out[o + 2] = (top[i + 2] + top[i + 5] + bot[i + 2] + bot[i + 5]) >> 2
        raw += out

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    build()
    if len(sys.argv) > 1:
        out = sys.argv[1]
    elif os.path.isdir("/output"):
        out = "/output/entry.png"
    else:
        out = "entry.png"
    size = write_png(out)
    print(f"wrote {out} 1024x1024 {size} bytes")


if __name__ == "__main__":
    main()
