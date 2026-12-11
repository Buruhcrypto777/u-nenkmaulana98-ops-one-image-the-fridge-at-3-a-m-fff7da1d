#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M. -- the secret limbo contest.

The scene
---------
Inside a dark fridge, lit only by the warm bulb at the top, the food is
holding a limbo contest while the house sleeps. A ketchup bottle and a
mustard bottle hold a long carrot up as the limbo bar, a sausage bends
its whole body backwards to shuffle underneath it (sweating, grinning),
and a pickle and a wedge of cheese cheer from the front corners of the
shelf. Party bunting, confetti and a couple of music notes say "party"
without a single word, a little wall clock reads exactly 3:00, and dim
jars, a sleepy egg in its carton and a dark shelf below keep it
unmistakably a fridge interior at night.

The joke is built from a few very large, high-contrast shapes -- two
tall bottles, one orange bar, one arched sausage -- so the story reads
in two seconds even at thumbnail size.

Rendering technique (pure standard library, no Pillow / numpy)
---------------------------------------------------------------
* The picture is drawn into an in-memory RGB framebuffer (a bytearray).
* A tiny rasterizer provides the primitives the scene needs: filled
  rectangles, rounded rectangles, ellipses/circles, scanline-filled
  polygons, thick round-capped line segments, and thick quadratic
  Bezier strokes (used for the sausage's bent body and the arms).
* Colours can be painted with an alpha value; blending is done by hand
  against whatever is already in the framebuffer. That gives the bulb
  glow, the spotlight cone, soft shadows and glass highlights.
* The finished framebuffer is written as a PNG with a hand-rolled
  encoder: signature, IHDR, one IDAT holding zlib-compressed scanlines
  (filter type 0 on every row), IEND, with binascii.crc32 checksums.
* Everything is deterministic: confetti positions come from a fixed
  arithmetic sequence, never from an unseeded random source, so two
  runs produce byte-identical files.

Output: ``$OUTPUT_DIR/entry.png`` (default ``/output/entry.png``),
1024x1024 pixels.
"""

import binascii
import math
import os
import struct
import zlib

W = H = 1024

# --------------------------------------------------------------------------
# Framebuffer and colour helpers
# --------------------------------------------------------------------------

FB = bytearray(W * H * 3)


def blend(dst, src, alpha):
    """Blend src colour over dst colour with alpha in 0..255."""
    if alpha >= 255:
        return src
    inv = 255 - alpha
    return (
        (src[0] * alpha + dst[0] * inv) // 255,
        (src[1] * alpha + dst[1] * inv) // 255,
        (src[2] * alpha + dst[2] * inv) // 255,
    )


def put(x, y, color, alpha=255):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        if alpha >= 255:
            FB[i], FB[i + 1], FB[i + 2] = color
        else:
            dst = (FB[i], FB[i + 1], FB[i + 2])
            r, g, b = blend(dst, color, alpha)
            FB[i], FB[i + 1], FB[i + 2] = r, g, b


def hline(x0, x1, y, color, alpha=255):
    """Fast horizontal span fill."""
    if y < 0 or y >= H:
        return
    x0 = max(0, x0)
    x1 = min(W - 1, x1)
    if x1 < x0:
        return
    if alpha >= 255:
        row = bytes(color) * (x1 - x0 + 1)
        i = (y * W + x0) * 3
        FB[i:i + len(row)] = row
    else:
        for x in range(x0, x1 + 1):
            put(x, y, color, alpha)


# --------------------------------------------------------------------------
# Rasterizer primitives
# --------------------------------------------------------------------------

def fill_rect(x0, y0, x1, y1, color, alpha=255):
    for y in range(int(y0), int(y1) + 1):
        hline(int(x0), int(x1), y, color, alpha)


def fill_ellipse(cx, cy, rx, ry, color, alpha=255):
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        hline(int(cx - dx), int(cx + dx), y, color, alpha)


def fill_circle(cx, cy, r, color, alpha=255):
    fill_ellipse(cx, cy, r, r, color, alpha)


def ring_ellipse(cx, cy, rx, ry, width, color, alpha=255):
    """Ellipse outline drawn as stacked spans between outer/inner edge."""
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dxo = rx * math.sqrt(1.0 - t * t)
        ti = (y - cy) / max(1.0, ry - width)
        if abs(ti) < 1:
            dxi = (rx - width) * math.sqrt(1.0 - ti * ti)
            hline(int(cx - dxo), int(cx - dxi), y, color, alpha)
            hline(int(cx + dxi), int(cx + dxo), y, color, alpha)
        else:
            hline(int(cx - dxo), int(cx + dxo), y, color, alpha)


def rounded_rect(x0, y0, x1, y1, r, color, alpha=255):
    fill_rect(x0 + r, y0, x1 - r, y1, color, alpha)
    fill_rect(x0, y0 + r, x1, y1 - r, color, alpha)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        fill_circle(cx, cy, r, color, alpha)


def fill_polygon(points, color, alpha=255):
    """Scanline polygon fill (even-odd)."""
    ys = [p[1] for p in points]
    y0, y1 = int(min(ys)), int(max(ys))
    n = len(points)
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        xs = []
        for i in range(n):
            xa, ya = points[i]
            xb, yb = points[(i + 1) % n]
            if (ya <= yc < yb) or (yb <= yc < ya):
                xs.append(xa + (yc - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            hline(int(xs[i]), int(xs[i + 1]), y, color, alpha)


def thick_line(p0, p1, width, color, alpha=255):
    """Round-capped thick segment, tested by distance in its bbox."""
    r = width / 2.0
    x0 = int(min(p0[0], p1[0]) - r - 1)
    x1 = int(max(p0[0], p1[0]) + r + 1)
    y0 = int(min(p0[1], p1[1]) - r - 1)
    y1 = int(max(p0[1], p1[1]) + r + 1)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length2 = dx * dx + dy * dy or 1.0
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            t = ((x - p0[0]) * dx + (y - p0[1]) * dy) / length2
            t = max(0.0, min(1.0, t))
            px, py = p0[0] + t * dx, p0[1] + t * dy
            if (x - px) ** 2 + (y - py) ** 2 <= r * r:
                put(x, y, color, alpha)


def thick_bezier(p0, p1, p2, width, color, alpha=255, steps=40):
    """Thick quadratic Bezier stroke (the sausage's bent body, arms)."""
    prev = p0
    for i in range(1, steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        thick_line(prev, (x, y), width, color, alpha)
        prev = (x, y)


def sparkle(cx, cy, r, color, alpha=255):
    """Four-point star sparkle."""
    fill_polygon([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28),
                  (cx + r, cy), (cx + r * 0.28, cy + r * 0.28),
                  (cx, cy + r), (cx - r * 0.28, cy + r * 0.28),
                  (cx - r, cy), (cx - r * 0.28, cy - r * 0.28)],
                 color, alpha)


# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------

NAVY = (10, 18, 38)          # night outside / deepest shadow
WALL_TOP = (38, 62, 96)      # fridge back wall, lit near the bulb
WALL_BOT = (16, 30, 58)      # fridge back wall, dark at the bottom
FRAME = (150, 172, 198)      # fridge door frame / liner
FRAME_DARK = (96, 116, 144)
SHELF = (178, 198, 220)
SHELF_EDGE = (120, 144, 174)
BULB = (255, 226, 150)
GLOW = (255, 205, 110)
KETCHUP = (214, 40, 44)
KETCHUP_DARK = (158, 24, 30)
MUSTARD = (246, 184, 32)
MUSTARD_DARK = (196, 138, 18)
CARROT = (245, 124, 32)
CARROT_DARK = (204, 92, 20)
LEAF = (52, 168, 74)
SAUSAGE = (196, 96, 74)
SAUSAGE_LIGHT = (226, 140, 108)
SAUSAGE_DARK = (150, 64, 48)
PICKLE = (74, 160, 70)
PICKLE_DARK = (46, 116, 48)
CHEESE = (250, 198, 64)
CHEESE_DARK = (222, 158, 36)
CREAM = (255, 246, 224)
INK = (24, 26, 40)
WHITE = (255, 255, 255)
PINK = (250, 150, 150)


# --------------------------------------------------------------------------
# Scene pieces
# --------------------------------------------------------------------------

def face(cx, cy, scale, look=(0, 0), mouth="smile", cheek=True):
    """Simple readable face: two eyes, a mouth, optional blush."""
    ex = 26 * scale
    ey = 6 * scale
    for s in (-1, 1):
        fill_ellipse(cx + s * ex, cy, 13 * scale, 16 * scale, WHITE)
        fill_circle(cx + s * ex + look[0] * scale,
                    cy + look[1] * scale, 7 * scale, INK)
        fill_circle(cx + s * ex + look[0] * scale + 3 * scale,
                    cy + look[1] * scale - 3 * scale, 2.6 * scale, WHITE)
    if cheek:
        for s in (-1, 1):
            fill_ellipse(cx + s * 44 * scale, cy + 22 * scale,
                         13 * scale, 8 * scale, PINK, 150)
    my = cy + 30 * scale
    if mouth == "smile":
        thick_bezier((cx - 20 * scale, my), (cx, my + 26 * scale),
                     (cx + 20 * scale, my), 7 * scale, INK, steps=16)
    elif mouth == "open":  # cheering O / grin with tongue
        fill_ellipse(cx, my + 8 * scale, 17 * scale, 20 * scale, INK)
        fill_ellipse(cx, my + 18 * scale, 11 * scale, 9 * scale,
                     (232, 96, 110))
    elif mouth == "grin":  # teeth-clenched effort grin
        rounded_rect(cx - 24 * scale, my - 4 * scale,
                     cx + 24 * scale, my + 20 * scale, 9 * scale, WHITE)
        for i in (-1, 0, 1):
            thick_line((cx + i * 13 * scale, my - 2 * scale),
                       (cx + i * 13 * scale, my + 18 * scale),
                       3.5 * scale, INK)
        thick_line((cx - 22 * scale, my + 8 * scale),
                   (cx + 22 * scale, my + 8 * scale), 3.5 * scale, INK)


def bottle(cx, base_y, body, dark, label, look, flip=1):
    """A condiment squeeze bottle standing on the shelf.

    Returns the hand position of its raised inner arm (the one that
    holds the carrot bar). ``flip`` = +1 for the left bottle (inner arm
    on its right), -1 for the right bottle.
    """
    top = base_y - 400
    # outer arm, waved up in the air cheering
    thick_bezier((cx - flip * 52, top + 190), (cx - flip * 118, top + 150),
                 (cx - flip * 128, top + 58), 26, dark, steps=20)
    fill_circle(cx - flip * 128, top + 52, 19, body)
    # body: rounded shoulders, short neck, small pointed squeeze cap
    fill_polygon([(cx - 62, base_y), (cx - 62, top + 168),
                  (cx - 46, top + 116), (cx - 24, top + 96),
                  (cx - 24, top + 64), (cx - 12, top + 64),
                  (cx, top + 26), (cx + 12, top + 64),
                  (cx + 24, top + 64), (cx + 24, top + 96),
                  (cx + 46, top + 116), (cx + 62, top + 168),
                  (cx + 62, base_y)], body)
    # side shading + glass highlight
    fill_rect(cx + 34, top + 168, cx + 62, base_y, dark, 130)
    rounded_rect(cx - 50, top + 186, cx - 32, base_y - 36, 9, WHITE, 70)
    # cap band
    fill_rect(cx - 26, top + 92, cx + 26, top + 114, dark)
    # label: cream oval, a tomato / mustard-seed dot, no words
    fill_ellipse(cx, top + 312, 40, 48, CREAM)
    fill_circle(cx, top + 292, 15, label)
    fill_polygon([(cx - 4, top + 274), (cx + 14, top + 264),
                  (cx + 7, top + 280)], LEAF)
    # face on the upper body
    face(cx, top + 192, 0.92, look=look, mouth="open")
    # inner arm reaching up to hold the carrot
    hand = (cx + flip * 118, top + 66)
    thick_bezier((cx + flip * 52, top + 190), (cx + flip * 104, top + 150),
                 hand, 26, dark, steps=20)
    return hand


def draw():
    # ---- night outside the fridge -------------------------------------
    fill_rect(0, 0, W - 1, H - 1, NAVY)

    # ---- fridge interior: back wall with a vertical gradient ----------
    ix0, iy0, ix1, iy1 = 74, 56, 950, 968
    for y in range(iy0, iy1 + 1):
        t = (y - iy0) / (iy1 - iy0)
        col = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                    for i in range(3))
        hline(ix0, ix1, y, col)
    # side walls (darker wedges) for depth
    fill_polygon([(ix0, iy0), (ix0 + 66, iy0 + 60), (ix0 + 66, iy1 - 40),
                  (ix0, iy1)], (20, 36, 64))
    fill_polygon([(ix1, iy0), (ix1 - 66, iy0 + 60), (ix1 - 66, iy1 - 40),
                  (ix1, iy1)], (20, 36, 64))
    # ceiling
    fill_polygon([(ix0, iy0), (ix1, iy0), (ix1 - 66, iy0 + 60),
                  (ix0 + 66, iy0 + 60)], (52, 78, 112))

    # ---- bulb and its warm glow (smooth radial falloff, many steps) ---
    for r in range(340, 40, -12):
        fill_circle(512, 138, r, GLOW, 7)
    fill_rect(496, 96, 528, 122, FRAME_DARK)          # socket
    fill_circle(512, 148, 34, BULB)
    fill_circle(512, 148, 34, WHITE, 90)
    fill_circle(500, 136, 11, WHITE, 200)

    # ---- top shelf with dim sleeping jars ------------------------------
    shelf_top = 318
    for jx, jw, jh, col in ((150, 74, 118, (70, 104, 128)),
                            (248, 58, 92, (96, 84, 110)),
                            (716, 58, 92, (84, 110, 96)),
                            (800, 78, 124, (110, 92, 76))):
        rounded_rect(jx, shelf_top - jh, jx + jw, shelf_top, 14, col)
        fill_rect(jx + 6, shelf_top - jh - 16, jx + jw - 6,
                   shelf_top - jh, FRAME_DARK)
        rounded_rect(jx + 10, shelf_top - jh + 16, jx + 24,
                     shelf_top - 18, 7, WHITE, 46)
    # a sleepy egg in its carton on the top shelf, one eye open
    fill_ellipse(512, shelf_top - 52, 40, 50, (238, 232, 214))
    fill_circle(496, shelf_top - 60, 6, INK)
    thick_line((518, shelf_top - 60), (534, shelf_top - 60), 5, INK)
    thick_bezier((500, shelf_top - 36), (512, shelf_top - 30),
                 (524, shelf_top - 36), 5, INK, steps=10)
    fill_polygon([(462, shelf_top), (562, shelf_top), (546, shelf_top - 22),
                  (478, shelf_top - 22)], (176, 148, 112))
    for gx in (488, 512, 536):
        thick_line((gx, shelf_top - 20), (gx, shelf_top - 2), 5,
                   (146, 120, 88))
    # a little wall clock reading exactly 3:00 -- no words needed
    fill_circle(372, 196, 44, CREAM)
    ring_ellipse(372, 196, 44, 44, 8, FRAME_DARK)
    thick_line((372, 196), (372, 166), 8, INK)   # minute hand up
    thick_line((372, 196), (398, 196), 8, INK)   # hour hand on the 3
    fill_circle(372, 196, 7, KETCHUP)
    fill_rect(ix0 + 40, shelf_top, ix1 - 40, shelf_top + 16, SHELF)
    fill_rect(ix0 + 40, shelf_top + 16, ix1 - 40, shelf_top + 24, SHELF_EDGE)

    # ---- party bunting under the top shelf -----------------------------
    bunt_cols = [KETCHUP, MUSTARD, LEAF, (84, 160, 230), PINK, CARROT]
    for i in range(9):
        bx = 150 + i * 82
        sag = 26 * math.sin(math.pi * (i + 0.5) / 9)
        by = shelf_top + 34 + sag
        fill_polygon([(bx, by), (bx + 64, by + 4), (bx + 32, by + 62)],
                     bunt_cols[i % len(bunt_cols)])
    thick_bezier((140, shelf_top + 32), (512, shelf_top + 92),
                 (884, shelf_top + 32), 5, CREAM, 200, steps=32)

    # ---- spotlight cone from the bulb onto the stage -------------------
    fill_polygon([(512, 160), (196, 836), (828, 836)], GLOW, 20)
    fill_polygon([(512, 160), (300, 836), (724, 836)], GLOW, 18)

    # ---- stage shelf ----------------------------------------------------
    stage = 836
    fill_rect(ix0 + 40, stage, ix1 - 40, stage + 18, SHELF)
    fill_rect(ix0 + 40, stage + 18, ix1 - 40, stage + 28, SHELF_EDGE)
    # dark shelf below with vague sleeping shapes
    fill_ellipse(300, 946, 120, 42, (24, 42, 72))
    fill_ellipse(700, 946, 140, 42, (24, 42, 72))
    rounded_rect(452, 902, 572, 958, 12, (30, 50, 82))

    # soft shadows on the stage
    for cx, rx in ((238, 96), (786, 96), (512, 150), (140, 62), (884, 74)):
        fill_ellipse(cx, stage + 4, rx, 15, NAVY, 110)

    # ---- the two bottles holding the bar --------------------------------
    hand_l = bottle(238, stage, KETCHUP, KETCHUP_DARK, KETCHUP,
                    look=(5, 2), flip=1)
    hand_r = bottle(786, stage, MUSTARD, MUSTARD_DARK, MUSTARD_DARK,
                    look=(-5, 2), flip=-1)

    # ---- the carrot limbo bar -------------------------------------------
    bar_y = hand_l[1] + 4
    # thick carrot: fat leafy end on the left, long point on the right
    fill_polygon([(hand_l[0] - 34, bar_y - 24), (hand_r[0] + 6, bar_y - 15),
                  (hand_r[0] + 66, bar_y + 3), (hand_r[0] + 6, bar_y + 17),
                  (hand_l[0] - 34, bar_y + 26)], CARROT)
    thick_line((hand_l[0] - 20, bar_y - 14), (hand_r[0] - 30, bar_y - 8),
               9, (255, 170, 92), 160)  # top highlight
    for gx in (400, 520, 630):  # carrot grooves
        thick_line((gx, bar_y - 15), (gx - 9, bar_y + 16), 7, CARROT_DARK)
    # leafy top sprouting up-left from the fat end: thin pointed fronds
    for ang, ln in ((-2.6, 52), (-2.3, 64), (-2.0, 68), (-1.7, 60),
                    (-1.4, 46)):
        ex = hand_l[0] - 36 + ln * math.cos(ang)
        ey = bar_y + ln * math.sin(ang)
        thick_line((hand_l[0] - 34, bar_y - 4), (ex, ey), 9, LEAF)
    # hands gripping the bar
    fill_circle(hand_l[0], bar_y, 21, KETCHUP)
    fill_circle(hand_r[0], bar_y, 21, MUSTARD)

    # ---- the sausage, bent backwards under the bar ----------------------
    # Body: a thick Bezier arch -- feet at lower left, head at lower
    # right, belly arched up just under the carrot.
    thick_bezier((452, stage - 26), (478, 428), (640, 640),
                 86, SAUSAGE_DARK, steps=48)
    thick_bezier((452, stage - 26), (478, 428), (640, 640),
                 74, SAUSAGE, steps=48)
    # glossy highlight along the top of the arch
    thick_bezier((462, stage - 70), (494, 462), (612, 612),
                 20, SAUSAGE_LIGHT, 170, steps=40)
    # little legs and shoes shuffling at the foot end
    thick_line((446, stage - 30), (424, stage - 4), 20, SAUSAGE_DARK)
    thick_line((474, stage - 30), (486, stage - 4), 20, SAUSAGE_DARK)
    fill_ellipse(414, stage - 2, 30, 13, INK)
    fill_ellipse(496, stage - 2, 30, 13, INK)
    # arms windmilling for balance
    thick_bezier((560, 560), (620, 520), (676, 548), 20, SAUSAGE_DARK,
                 steps=18)
    fill_circle(680, 550, 15, SAUSAGE)
    thick_bezier((500, 600), (446, 636), (404, 612), 20, SAUSAGE_DARK,
                 steps=18)
    fill_circle(400, 610, 15, SAUSAGE)
    # face on the head end, looking up at the bar, effort grin
    face(648, 648, 0.95, look=(0, -6), mouth="grin")
    # sweat drops flying off
    for sx, sy in ((706, 586), (726, 630), (600, 500)):
        fill_polygon([(sx, sy - 20), (sx + 11, sy + 8), (sx - 11, sy + 8)],
                     (130, 205, 250))
        fill_circle(sx, sy + 6, 11, (130, 205, 250))

    # ---- cheering pickle, front left ------------------------------------
    px, py = 140, stage
    thick_bezier((px - 26, py - 96), (px - 62, py - 146),
                 (px - 52, py - 204), 18, PICKLE_DARK, steps=16)
    fill_circle(px - 51, py - 208, 14, PICKLE)
    fill_ellipse(px, py - 92, 44, 96, PICKLE)
    fill_ellipse(px - 14, py - 110, 13, 62, WHITE, 60)
    for bx, by in ((-22, -150), (18, -128), (-16, -58), (20, -40)):
        fill_circle(px + bx, py + by, 6, PICKLE_DARK, 160)
    face(px, py - 118, 0.78, look=(5, -2), mouth="open")

    # ---- cheering cheese wedge, front right -----------------------------
    cx0, cy0 = 856, stage
    thick_bezier((cx0 + 40, cy0 - 96), (cx0 + 82, cy0 - 140),
                 (cx0 + 76, cy0 - 198), 18, CHEESE_DARK, steps=16)
    fill_circle(cx0 + 75, cy0 - 202, 14, CHEESE)
    # wedge pointing left, tall rind on the right, fully on stage
    fill_polygon([(cx0 - 84, cy0), (cx0 + 72, cy0), (cx0 + 72, cy0 - 140),
                  (cx0 - 84, cy0 - 40)], CHEESE)
    fill_polygon([(cx0 - 84, cy0 - 40), (cx0 + 72, cy0 - 140),
                  (cx0 + 72, cy0 - 110), (cx0 - 84, cy0 - 14)], CHEESE_DARK)
    for hx, hy, hr in ((-44, -30, 11), (34, -52, 15), (48, -20, 10)):
        fill_circle(cx0 + hx, cy0 + hy, hr, CHEESE_DARK)
    face(cx0 + 6, cy0 - 76, 0.74, look=(-5, -2), mouth="open")

    # ---- confetti + music notes (fixed arithmetic pattern) --------------
    conf_cols = [KETCHUP, MUSTARD, LEAF, (84, 160, 230), PINK, CREAM]
    for i in range(46):
        x = 150 + (i * 173) % 724
        y = 392 + (i * 211) % 380
        if 420 < x < 700 and 460 < y < 760:
            continue  # keep the sausage's silhouette clean
        fill_rect(x, y, x + 13, y + 6, conf_cols[i % len(conf_cols)], 220)
    for nx, ny in ((352, 452), (676, 428)):
        fill_ellipse(nx, ny, 15, 11, CREAM)
        thick_line((nx + 13, ny - 2), (nx + 13, ny - 52), 7, CREAM)
        fill_polygon([(nx + 13, ny - 52), (nx + 38, ny - 42),
                      (nx + 38, ny - 24), (nx + 13, ny - 34)], CREAM)

    # ---- fridge door frame over everything ------------------------------
    for x0, y0, x1, y1 in ((0, 0, W - 1, iy0 - 1), (0, iy1 + 1, W - 1, H - 1),
                           (0, 0, ix0 - 1, H - 1), (ix1 + 1, 0, W - 1, H - 1)):
        fill_rect(x0, y0, x1, y1, (26, 40, 66))
    # liner edge highlight just inside the opening
    fill_rect(ix0 - 10, iy0 - 10, ix1 + 10, iy0 - 2, FRAME)
    fill_rect(ix0 - 10, iy1 + 2, ix1 + 10, iy1 + 10, FRAME_DARK)
    fill_rect(ix0 - 10, iy0 - 10, ix0 - 2, iy1 + 10, FRAME)
    fill_rect(ix1 + 2, iy0 - 10, ix1 + 10, iy1 + 10, FRAME_DARK)
    # sparkles in the bulb light
    sparkle(648, 186, 15, BULB, 200)
    sparkle(560, 262, 12, BULB, 180)


# --------------------------------------------------------------------------
# PNG encoder (zlib + struct, filter 0 per scanline)
# --------------------------------------------------------------------------

def _chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF))


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)  # filter type 0 (None)
        raw += FB[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + _chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + _chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    draw()
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path)
    print(f"wrote {path} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
