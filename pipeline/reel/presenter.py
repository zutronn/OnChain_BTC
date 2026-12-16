"""Illustrated presenter (original character) whose mouth, brows and blinks follow the voice.
draw_presenter(ctx, env, total_t, mark) — env = voice loudness 0..1 at this frame; total_t = seconds since video start.
Drawn in a 1080x1920 frame, occupying y 1150..1920.
"""
import math
import numpy as np, soundfile as sf
import cairocffi as cairo

NAVY, SURF, LINE = (11, 18, 32), (17, 26, 44), (31, 42, 64)
INK2, ORANGE = (169, 179, 196), (247, 147, 26)
SKIN, SKIN_D = (226, 176, 140), (196, 140, 106)
HAIR, HOOD, HOOD_L = (34, 28, 36), (27, 40, 66), (44, 62, 98)
W = 1080
c01 = lambda c: tuple(x / 255 for x in c)

def rrect(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0); ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi); ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    ctx.close_path()

def envelope(wav_path):
    """Loudness at 60 values per second, fast attack / slower release, ~0..1."""
    a, sr = sf.read(wav_path)
    if a.ndim > 1: a = a.mean(axis=1)
    hop = sr // 60
    rms = np.array([np.sqrt(np.mean(a[i:i + hop] ** 2)) for i in range(0, len(a), hop)])
    ref = np.percentile(rms[rms > 1e-4], 95) if (rms > 1e-4).any() else 1
    x = np.clip(rms / ref, 0, 1.2); out = np.zeros_like(x); v = 0
    for i, s in enumerate(x):
        v = v + (s - v) * (0.65 if s > v else 0.28); out[i] = v
    return out

def env_at(env, t):
    i = int(t * 60)
    return float(env[i]) if 0 <= i < len(env) else 0.0

def ellipse(ctx, x, y, rx, ry):
    ctx.save(); ctx.translate(x, y); ctx.scale(rx, ry); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore()

def draw_presenter(ctx, e, total_t, mark):
    talk = min(1, e)
    # blink: every ~3.7 s, 0.14 s long, plus phase offset
    bt = (total_t + 0.9) % 3.7
    blink = 1 - math.sin(min(bt / 0.14, 1) * math.pi) if bt < 0.14 else 1
    brow = 6 * max(0, e - 0.75) * 4
    # panel
    rrect(ctx, 36, 1150, W - 72, 900, 40)
    g = cairo.LinearGradient(0, 1150, 0, 1920)
    g.add_color_stop_rgba(0, *c01(SURF), 0.95); g.add_color_stop_rgba(1, *c01(NAVY), 1)
    ctx.set_source(g); ctx.fill_preserve(); ctx.set_source_rgba(*c01(LINE), 1); ctx.set_line_width(2); ctx.stroke()
    rg = cairo.RadialGradient(540, 1420, 20, 540, 1420, 330)
    rg.add_color_stop_rgba(0, *c01(ORANGE), 0.22); rg.add_color_stop_rgba(1, *c01(ORANGE), 0)
    ctx.set_source(rg); ctx.rectangle(36, 1150, W - 72, 770); ctx.fill()
    # body (hoodie)
    ctx.save()
    sway = 3 * math.sin(total_t * 0.9)
    ctx.translate(sway * 0.4, -28)
    ctx.move_to(130, 1925)
    ctx.curve_to(150, 1740, 260, 1660, 420, 1630)
    ctx.line_to(660, 1630)
    ctx.curve_to(820, 1660, 930, 1740, 950, 1925)
    ctx.close_path(); ctx.set_source_rgb(*c01(HOOD)); ctx.fill()
    # hood collar
    ctx.move_to(400, 1640); ctx.curve_to(430, 1700, 650, 1700, 680, 1640)
    ctx.curve_to(640, 1600, 440, 1600, 400, 1640); ctx.close_path()
    ctx.set_source_rgb(*c01(HOOD_L)); ctx.fill()
    # drawstrings
    ctx.set_source_rgb(*c01(INK2)); ctx.set_line_width(5); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    for x0 in (505, 575):
        ctx.move_to(x0, 1685); ctx.line_to(x0 + (x0 - 540) * 0.1, 1775); ctx.stroke()
    # chest logo
    ctx.save(); s = 70 / mark.get_width(); ctx.translate(655, 1735); ctx.scale(s, s)
    ctx.set_source_surface(mark, 0, 0); ctx.paint(); ctx.restore()
    ctx.restore()
    # neck
    ctx.rectangle(494, 1515, 92, 100); ctx.set_source_rgb(*c01(SKIN_D)); ctx.fill()
    # head group: pivot at neck
    ang = 0.025 * math.sin(total_t * 1.1) + 0.03 * talk * math.sin(total_t * 4.3)
    ctx.save(); ctx.translate(540, 1560); ctx.rotate(ang); ctx.translate(-540, -1560 - 5 * talk)
    # ears
    for ex in (414, 666):
        ellipse(ctx, ex, 1415, 20, 32); ctx.set_source_rgb(*c01(SKIN_D)); ctx.fill()
    # face
    ellipse(ctx, 540, 1405, 128, 152); ctx.set_source_rgb(*c01(SKIN)); ctx.fill()
    # jaw shade
    ctx.save(); ellipse(ctx, 540, 1405, 128, 152); ctx.clip()
    ellipse(ctx, 540, 1585, 150, 70); ctx.set_source_rgba(*c01(SKIN_D), 0.35); ctx.fill(); ctx.restore()
    # hair
    ctx.move_to(410, 1410)
    ctx.curve_to(392, 1290, 450, 1222, 548, 1226)
    ctx.curve_to(640, 1226, 692, 1290, 672, 1408)
    ctx.curve_to(662, 1350, 640, 1318, 600, 1306)
    ctx.curve_to(560, 1318, 500, 1312, 470, 1296)
    ctx.curve_to(446, 1320, 424, 1350, 410, 1410)
    ctx.close_path(); ctx.set_source_rgb(*c01(HAIR)); ctx.fill()
    # quiff
    ctx.move_to(470, 1250); ctx.curve_to(510, 1205, 600, 1200, 640, 1240)
    ctx.curve_to(600, 1228, 540, 1232, 470, 1250); ctx.close_path(); ctx.fill()
    # brows
    ctx.set_line_width(9); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.set_source_rgb(*c01(HAIR))
    for bx, d in ((490, -1), (590, 1)):
        ctx.move_to(bx - 26, 1360 - brow + 3); ctx.curve_to(bx - 10, 1350 - brow, bx + 10, 1350 - brow, bx + 26, 1358 - brow + (2 if d > 0 else 0)); ctx.stroke()
    # eyes
    for ex in (490, 590):
        if blink > 0.15:
            ellipse(ctx, ex, 1398, 12, 15 * blink); ctx.set_source_rgb(*c01((25, 22, 30))); ctx.fill()
            ellipse(ctx, ex + 4, 1393, 3.5, 3.5 * blink); ctx.set_source_rgb(1, 1, 1); ctx.fill()
        else:
            ctx.set_line_width(5); ctx.set_source_rgb(*c01((25, 22, 30)))
            ctx.move_to(ex - 13, 1400); ctx.curve_to(ex - 5, 1405, ex + 5, 1405, ex + 13, 1400); ctx.stroke()
    # nose
    ctx.set_line_width(5); ctx.set_source_rgba(*c01(SKIN_D), 1)
    ctx.move_to(543, 1410); ctx.curve_to(536, 1435, 528, 1448, 538, 1455); ctx.curve_to(545, 1458, 552, 1455, 556, 1452); ctx.stroke()
    # cheeks
    for cx in (462, 618):
        ellipse(ctx, cx, 1460, 24, 12); ctx.set_source_rgba(0.95, 0.45, 0.45, 0.14); ctx.fill()
    # mouth
    o = max(0, min(1, (talk - 0.06) / 0.8))
    wide = 46 + 10 * (1 - o) + 6 * math.sin(total_t * 7.0) * o
    if o < 0.06:
        ctx.set_line_width(6); ctx.set_source_rgb(*c01((120, 60, 55)))
        ctx.move_to(540 - 30, 1492); ctx.curve_to(530, 1502, 550, 1502, 540 + 30, 1492); ctx.stroke()
    else:
        mh = 6 + 38 * o
        ctx.save(); ellipse(ctx, 540, 1494 + mh * 0.25, wide / 2 + 4, mh / 2 + 2); ctx.clip_preserve()
        ctx.set_source_rgb(*c01((70, 22, 30))); ctx.fill()
        if o > 0.2:
            ctx.rectangle(500, 1494 + mh * 0.25 - mh / 2 - 2, 80, 9 + 4 * o); ctx.set_source_rgb(0.97, 0.97, 0.95); ctx.fill()
            ellipse(ctx, 540, 1494 + mh * 0.25 + mh / 2, wide / 2.6, mh / 3.2); ctx.set_source_rgb(*c01((200, 80, 90))); ctx.fill()
        ctx.restore()
    ctx.restore()

