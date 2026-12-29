"""'Flow story' look for the indicator reel (30 Dec 2026).

Style reference: a The Investor Perspective reel (instagram.com/reel/Dhf4fZGAi88): instead of a chart per scene,
each scene is a small moving diagram that explains the point. Ring nodes, coins that flow along the links,
value chips, a big condensed glowing number with a small mono label, progress bars, a two-bar chart,
characters with speech bubbles and a stamp, and a question card that dims the diagram.
Ours: Satoshi (a hooded figure, our own drawing) is the host, Bitcoin coins are what flows, navy + orange.
Every number still comes from engine.stats(); nothing here is typed by hand.

engine.py calls restyle() on the script and make_frame() for the drawing when --look flow.
"""
import math, re
import numpy as np, pandas as pd, cairocffi as cairo

W, H, FPS = 1080, 1920, 30
NODE = (8, 12, 22)
INK, INK2, GREY, DIM = (244, 246, 250), (169, 179, 196), (104, 114, 134), (48, 58, 78)
ORANGE, BLUE, GREEN, RED, YELLOW = (247, 147, 26), (86, 190, 240), (46, 204, 113), (240, 82, 82), (246, 192, 66)
SLATE = (126, 138, 160)
c01 = lambda c: tuple(x / 255 for x in c)
TAU = 2 * math.pi

# What each indicator compares: (left label, left icon, right label, right icon, sign). "split" = one whole cut in two.
MECH = {
    "mvrv_z": ("MARKET VALUE", "coin", "WHAT HOLDERS PAID", "wallet", "VS"),
    "aviv": ("PRICE", "coin", "COST OF ACTIVE COINS", "wallet", "÷"),
    "mvrv": ("PRICE", "coin", "AVG PRICE COINS LAST MOVED", "wallet", "÷"),
    "sip": ("split", "ALL BITCOIN", "IN PROFIT", "UNDER WATER"),
    "nupl": ("PAPER PROFIT", "up", "PAPER LOSS", "down", "−"),
    "rhodl": ("YOUNG COINS", "spark", "OLD COINS", "hourglass", "÷"),
    "mayer": ("PRICE", "coin", "200-DAY AVERAGE", "wave", "÷"),
    "puell": ("MINERS' PAY TODAY", "pick", "THEIR 1-YEAR AVERAGE", "wave", "÷"),
    "vdd": ("OLD COINS SPENT THIS MONTH", "hourglass", "THIS YEAR'S AVERAGE", "wave", "÷"),
    "cvdd": ("PRICE", "coin", "CVDD FLOOR", "floor", "÷"),
    "ma2y": ("PRICE", "coin", "2-YEAR AVERAGE", "wave", "÷"),
    "sth_mvrv": ("PRICE", "coin", "COST OF RECENT BUYERS", "person", "÷"),
    "balanced": ("PRICE", "coin", "BALANCED PRICE FLOOR", "floor", "÷"),
    "roi1y": ("PRICE TODAY", "coin", "PRICE 1 YEAR AGO", "clock", "VS"),
    "rainbow": ("PRICE", "coin", "LONG-RUN GROWTH CURVE", "curve", "VS"),
    "lth_cb": ("PRICE", "coin", "LONG-TERM HOLDERS' COST", "hourglass", "÷"),
    "reserve_risk": ("PRICE", "coin", "HOLDER CONVICTION", "diamond", "÷"),
    "ahr999": ("PRICE", "coin", "200-DAY COST & GROWTH CURVE", "curve", "÷"),
    "wma200": ("PRICE", "coin", "200-WEEK AVERAGE", "wave", "÷"),
    "mvrv_mom": ("HOLDER PROFIT (MVRV)", "up", "ITS 1-YEAR AVERAGE", "wave", "÷"),
    "lth_sopr": ("PRICE SOLD AT", "coin", "PRICE LONG-TERM HOLDERS PAID", "hourglass", "÷"),
    "delta": ("PRICE", "coin", "DELTA PRICE FLOOR", "floor", "÷"),
    "rcap30": ("COST BASIS TODAY", "wallet", "COST BASIS 30 DAYS AGO", "clock", "VS"),
    "sopr": ("PRICE SOLD AT", "coin", "PRICE PAID", "wallet", "÷"),
    "thermo": ("MARKET CAP", "coin", "ALL MINER PAY, EVER", "pick", "÷"),
    "hash_ribbons": ("HASH RATE, 30-DAY AVG", "chip", "HASH RATE, 60-DAY AVG", "chip", "÷"),
    "fng": ("GREED", "up", "FEAR", "down", "VS"),
}
UNIT = {"sip": "%", "roi1y": "%", "rcap30": "%"}
ZONE_SIDE = {"rainbow": "above", "mvrv_mom": "cross", "hash_ribbons": "cross"}   # default: buy zone is below the line
RULE_SHORT = {"hash_ribbons": "BUY: RECOVERY CROSS, CONFIRMED BY PRICE",          # same rule, short enough to read on the meter
              "roi1y": "BUY ZONE: BOTTOM 2.5% OF ITS LAST 4 YEARS", "thermo": "BUY ZONE: BOTTOM 2.5% OF ITS LAST 4 YEARS"}
CROWD = ["It's the bottom!!", "Bitcoin is dead...", "Trust me bro."]

# ============================ timing ============================
def clamp(x, a=0.0, b=1.0): return min(max(x, a), b)
def ease(x): x = clamp(x); return 1 - (1 - x) ** 3
def ramp(t, a, b): return ease((t - a) / (b - a)) if b > a else float(t >= a)
def back(x):
    x = clamp(x); return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2
def pop(t, a, dur=.36): return back((t - a) / dur) if t > a else 0.0

# ============================ script ============================
def restyle(st, S, nice_date):
    """Adds the headline (head, *accent*), the small line under it (sub), the question at the end of the hook
    and the 'everyone is guessing' scene. Spoken lines stay the engine's own, plus three short new ones."""
    short, sy, v = st["short"], st["start_year"], st["verdict"]
    out = []
    for sc in S:
        k = sc["kind"]
        if k == "hook":
            streak = "days" in sc["stat"]
            say, cap = {"worked": ("So should you buy every time it says cheap?", "So should you *buy* every time?"),
                        "mixed": ("So can you trust it?", "So can you *trust* it?"),
                        "broken": ("So is it broken?", "So is it *broken*?")}[v]
            sc["say"].append(say); sc["cap"].append(cap); sc["question"] = cap; sc["mode"] = "streak" if streak else "record"
            sc["head"] = f"{short} said *{'buy' if streak else 'cheap'}*."
            sc["sub"] = "Bitcoin since the signal" if streak else f"{st['N']} days since {sy} · Bitcoin one year later"
            sc["stat_label"] = "DAYS SAYING BUY" if streak else ("HIGHER ONE YEAR LATER" if v == "worked" else "LOWER ONE YEAR LATER")
            out.append(sc)
            out.append(dict(kind="crowd", head="The internet's favourite *guess*.", sub="Calling the Bitcoin bottom",
                            say=["Online, everyone is guessing the bottom.", "We tested this one on real data."],
                            cap=["Online, everyone is *guessing* the bottom.", "We tested this one on *real data*."]))
            continue
        if k == "what": sc["head"], sc["sub"] = "What it *measures*.", st["name"]
        elif k == "odds": sc["head"], sc["sub"] = "The *odds*.", f"Bitcoin higher one year later · since {sy}"
        elif k == "dca": sc["head"], sc["sub"] = "Buying since *2018*.", "Average cost per Bitcoin · one buy a week"
        elif k == "tick": sc["head"], sc["sub"] = "The *catch*.", f"Not the bottom tick · the {pd.Timestamp(sc['ep']['start']).year} signal"
        elif k == "now": sc["head"], sc["sub"] = "Right *now*.", f"{short} · {nice_date(st['asof'])}"
        out.append(sc)
    return out

# ============================ text ============================
FACES = {"head": ("Inter Tight", True), "body": ("Inter Tight", False), "num": ("Bebas Neue", False), "mono": ("Space Mono", True)}
def font(ctx, size, face="head"):
    fam, bold = FACES[face]
    ctx.select_font_face(fam, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL); ctx.set_font_size(size)
def tw(ctx, s, size, face="head", sp=0):
    font(ctx, size, face); return ctx.text_extents(s)[4] + sp * max(len(s) - 1, 0)
def text(ctx, s, x, y, size, col=INK, face="head", align="l", a=1.0, sp=0):
    wd = tw(ctx, s, size, face, sp); xx = x - wd / 2 if align == "c" else (x - wd if align == "r" else x)
    ctx.set_source_rgba(*c01(col), a)
    if sp:
        for ch in s: ctx.move_to(xx, y); ctx.show_text(ch); xx += ctx.text_extents(ch)[4] + sp
    else: ctx.move_to(xx, y); ctx.show_text(s)
    ctx.new_path(); return wd                      # show_text leaves a current point; the next arc would draw a line from it
def fit(ctx, s, size, maxw, face="head", sp=0, lo=20):
    while size > lo and tw(ctx, s, size, face, sp) > maxw: size -= 2
    return size
def wrap(ctx, s, size, maxw, face="head"):
    out, cur = [], ""
    for wd in s.split():
        tr = (cur + " " + wd).strip()
        if tw(ctx, tr, size, face) > maxw and cur: out.append(cur); cur = wd
        else: cur = tr
    return out + [cur]
def glow_num(ctx, s, x, y, size, col, a=1.0, align="l", glow=None):
    font(ctx, size, "num"); wd = ctx.text_extents(s)[4]; xx = x - wd / 2 if align == "c" else (x - wd if align == "r" else x)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    for lw, ga in ((size * .30, .05), (size * .17, .08), (size * .08, .13)):
        ctx.new_path(); ctx.move_to(xx, y); ctx.text_path(s); ctx.set_source_rgba(*c01(glow or col), ga * a); ctx.set_line_width(lw); ctx.stroke()
    ctx.new_path(); ctx.set_source_rgba(*c01(col), a); ctx.move_to(xx, y); ctx.show_text(s); ctx.new_path(); return wd
def marks(s, auto=False):
    """'*word*' or '*two words*' -> marked. auto: no star in the line -> the first token with a digit is marked."""
    out, on = [], False
    for tk in s.split():
        if tk.startswith("*"): on = True
        tk2 = tk.lstrip("*"); mark = on
        if "*" in tk2: on = False; tk2 = tk2.replace("*", "")
        out.append([tk2, mark])
    if auto and not any(m for _, m in out):
        for o in out:
            if any(ch.isdigit() for ch in o[0]): o[1] = True; break
    return out
def rich(ctx, s, x, y, size, maxw, a=1.0, align="l", italic=True, col=INK, acc=ORANGE, lh=1.16, max_lines=2, lo=44):
    """Headline with one accent word: bold white, the *starred* word lighter, slanted and orange. Returns the last baseline."""
    toks = marks(s)
    while True:
        sp = size * .25; lines, cur, cw = [], [], 0
        for tk, m in toks:
            wd = tw(ctx, tk, size, "body" if (m and italic) else "head")
            if cur and cw + sp + wd > maxw: lines.append((cur, cw)); cur, cw = [], 0
            cw += (sp if cur else 0) + wd; cur.append((tk, m, wd))
        lines.append((cur, cw))
        if len(lines) <= max_lines or size <= lo: break
        size -= 4
    for li, (ln, lw) in enumerate(lines):
        xx = x - lw / 2 if align == "c" else (x - lw if align == "r" else x); yy = y + li * size * lh
        for tk, m, wd in ln:
            if m and italic:
                font(ctx, size, "body"); ctx.save(); ctx.translate(xx, yy); ctx.transform(cairo.Matrix(1, 0, -.2, 1, 0, 0))
                ctx.set_source_rgba(*c01(acc), a); ctx.move_to(0, 0); ctx.show_text(tk); ctx.restore(); ctx.new_path()
            else: text(ctx, tk, xx, yy, size, acc if m else col, "head", "l", a)
            xx += wd + sp
    return y + (len(lines) - 1) * size * lh
def caption(ctx, c, t, y=1482, a=1.0, size=46, maxw=900):
    """Spoken line at the bottom, word by word: said = white, coming = grey, key word = orange."""
    toks = marks(c["text"], auto=True); span = max(c["t1"] - c["t0"], .3)
    wts = [len(tk) + 3 for tk, _ in toks]; tot = sum(wts); acc, times = 0, []
    for wv in wts: times.append(c["t0"] + .92 * span * acc / tot); acc += wv
    while True:
        sp = size * .26; lines, cur, cw = [], [], 0
        for k, (tk, _) in enumerate(toks):
            wd = tw(ctx, tk, size)
            if cur and cw + sp + wd > maxw: lines.append((cur, cw)); cur, cw = [], 0
            cw += (sp if cur else 0) + wd; cur.append((k, wd))
        lines.append((cur, cw))
        if len(lines) <= 2 or size <= 36: break
        size -= 2
    for li, (ln, lw) in enumerate(lines):
        x = W / 2 - lw / 2; yy = y + li * size * 1.28
        for k, wd in ln:
            tk, m = toks[k]; said = t >= times[k]
            text(ctx, tk, x, yy, size, (ORANGE if m else INK) if said else GREY, "head", "l", a); x += wd + sp
def count_up(s, f):
    return re.sub(r"\d[\d,]*", lambda m: f"{int(round(int(m.group().replace(',', '')) * f)):,}", s, count=1)

# ============================ shapes ============================
def rrect(ctx, x, y, w_, h, r):
    r = min(r, w_ / 2, h / 2); ctx.new_sub_path()
    ctx.arc(x + w_ - r, y + r, r, -math.pi / 2, 0); ctx.arc(x + w_ - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi); ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); ctx.close_path()
def ring(ctx, x, y, r, col, a=1.0, lw=5, fill=NODE, glow=True):
    if glow:
        for k, ga in ((34, .045), (20, .08), (10, .15)):
            ctx.new_path(); ctx.arc(x, y, r, 0, TAU); ctx.set_source_rgba(*c01(col), ga * a); ctx.set_line_width(lw + k); ctx.stroke()
    ctx.new_path(); ctx.arc(x, y, r, 0, TAU)
    if fill is not None: ctx.set_source_rgba(*c01(fill), a); ctx.fill_preserve()
    ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(lw); ctx.stroke()
def chip(ctx, s, x, y, size=34, col=BLUE, a=1.0, align="c", fg=INK, fill=NODE, k=1.0, face="head"):
    if a <= 0 or k <= 0: return 0
    wd = tw(ctx, s, size, face); pad = size * .55; h = size * 1.62; w_ = wd + 2 * pad
    x0 = x - w_ / 2 if align == "c" else (x - w_ if align == "r" else x)
    ctx.save(); ctx.translate(x0 + w_ / 2, y); ctx.scale(k, k); ctx.translate(-(x0 + w_ / 2), -y)
    rrect(ctx, x0, y - h / 2, w_, h, 14); ctx.set_source_rgba(*c01(fill), .95 * a); ctx.fill_preserve()
    ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(3); ctx.stroke()
    text(ctx, s, x0 + pad, y + size * .35, size, fg, face, "l", a); ctx.restore(); return w_
def bglyph(ctx, x, y, size, col, a=1.0, tilt=0.0):
    """Bitcoin's B with the two strokes, drawn by hand so it does not depend on a font having the sign."""
    ctx.save(); ctx.translate(x, y); ctx.rotate(tilt); font(ctx, size, "head"); e = ctx.text_extents("B"); gw, gh = e[2], e[3]
    ctx.set_source_rgba(*c01(col), a); ctx.move_to(-gw / 2 - e[0], gh / 2); ctx.show_text("B"); ctx.new_path()
    ctx.set_line_width(size * .1); ctx.set_line_cap(cairo.LINE_CAP_BUTT)
    for dx in (-gw * .17, gw * .1):
        ctx.move_to(dx, -gh / 2 - size * .13); ctx.line_to(dx, -gh / 2 + size * .04)
        ctx.move_to(dx, gh / 2 - size * .04); ctx.line_to(dx, gh / 2 + size * .13)
    ctx.stroke(); ctx.restore()
def coin(ctx, x, y, r, col=ORANGE, a=1.0, mark=True):
    if a <= 0: return
    ctx.new_path(); ctx.arc(x, y, r, 0, TAU); ctx.set_source_rgba(*c01(col), a); ctx.fill()
    ctx.arc(x, y, r * .8, 0, TAU); ctx.set_source_rgba(1, 1, 1, .3 * a); ctx.set_line_width(max(r * .07, 1)); ctx.stroke()
    if mark and r >= 11: bglyph(ctx, x, y, r * 1.12, (255, 255, 255), a, .24)
def satoshi(ctx, x, y, s, a=1.0, t=0.0):
    """The host: a hooded figure with no face, two glowing eyes. Our own drawing; Satoshi is anonymous."""
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s)
    ctx.move_to(-1.12, 1.15); ctx.curve_to(-1.05, .55, -.6, .42, -.3, .36); ctx.line_to(.3, .36)
    ctx.curve_to(.6, .42, 1.05, .55, 1.12, 1.15); ctx.close_path(); ctx.set_source_rgba(*c01((30, 40, 62)), a); ctx.fill()
    ctx.move_to(-.64, .5); ctx.curve_to(-.9, -.05, -.62, -.94, 0, -.97); ctx.curve_to(.62, -.94, .9, -.05, .64, .5)
    ctx.curve_to(.3, .68, -.3, .68, -.64, .5); ctx.close_path()
    g = cairo.LinearGradient(0, -1, 0, .7); g.add_color_stop_rgba(0, *c01((62, 78, 112)), a); g.add_color_stop_rgba(1, *c01((34, 45, 70)), a)
    ctx.set_source(g); ctx.fill_preserve(); ctx.set_source_rgba(*c01(ORANGE), .5 * a); ctx.set_line_width(.028); ctx.stroke()
    ctx.move_to(-.38, .33); ctx.curve_to(-.54, -.1, -.37, -.63, 0, -.65); ctx.curve_to(.37, -.63, .54, -.1, .38, .33)
    ctx.curve_to(.2, .47, -.2, .47, -.38, .33); ctx.close_path(); ctx.set_source_rgba(*c01((4, 6, 11)), a); ctx.fill()
    blink = 1 - clamp(1 - abs(((t + .7) % 3.4) - .12) / .12)   # a quick blink every few seconds
    for ex in (-.17, .17):
        for rr, ga in ((.2, .1), (.12, .22)):
            ctx.save(); ctx.translate(ex, -.1); ctx.scale(1, .62); ctx.arc(0, 0, rr, 0, TAU); ctx.restore()
            ctx.set_source_rgba(*c01(ORANGE), ga * a); ctx.fill()
        ctx.save(); ctx.translate(ex, -.1); ctx.scale(1, max(.5 * blink, .08)); ctx.arc(0, 0, .075, 0, TAU); ctx.restore()
        ctx.set_source_rgba(*c01((255, 196, 110)), a); ctx.fill()
    ctx.restore(); bglyph(ctx, x, y + .86 * s, .3 * s, ORANGE, .9 * a, .24)
def guy(ctx, x, y, s, mood, a=1.0, t=0.0):
    """Crowd characters (our own): a head and shoulders with one of three faces."""
    if a <= 0: return
    skin, ink = (236, 240, 246), (16, 22, 36)
    ctx.save(); ctx.translate(x, y + .02 * s * math.sin(t * 7 + x)); ctx.scale(s, s)
    ctx.move_to(-.98, 1.0); ctx.curve_to(-.92, .46, -.5, .34, -.26, .3); ctx.line_to(.26, .3); ctx.curve_to(.5, .34, .92, .46, .98, 1.0)
    ctx.close_path(); ctx.set_source_rgba(*c01(skin), a); ctx.fill()
    ctx.save(); ctx.translate(0, -.22); ctx.scale(1, 1.06); ctx.arc(0, 0, .54, 0, TAU); ctx.restore()
    ctx.set_source_rgba(*c01(skin), a); ctx.fill_preserve(); ctx.set_source_rgba(*c01(ink), a); ctx.set_line_width(.04); ctx.stroke()
    ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.set_source_rgba(*c01(ink), a)
    if mood == "panic":
        for ex in (-.2, .2):
            ctx.arc(ex, -.33, .115, 0, TAU); ctx.set_line_width(.045); ctx.stroke(); ctx.arc(ex + .02, -.31, .04, 0, TAU); ctx.fill()
            ctx.move_to(ex - .13, -.56 - .03 * (ex > 0)); ctx.line_to(ex + .13, -.6 + .03 * (ex > 0)); ctx.set_line_width(.05); ctx.stroke()
        ctx.save(); ctx.translate(0, .02); ctx.scale(1, 1.25 + .2 * math.sin(t * 14)); ctx.arc(0, 0, .12, 0, TAU); ctx.restore(); ctx.fill()
        ctx.move_to(.6, -.62); ctx.curve_to(.7, -.5, .72, -.4, .62, -.36); ctx.curve_to(.52, -.4, .54, -.5, .6, -.62)
        ctx.set_source_rgba(*c01(BLUE), a); ctx.fill()
    elif mood == "doom":
        ctx.save(); ctx.translate(0, -.22); ctx.scale(1, 1.06); ctx.arc(0, 0, .56, math.pi * 1.08, math.pi * 1.92); ctx.restore()
        ctx.close_path(); ctx.set_source_rgba(*c01(SLATE), a); ctx.fill_preserve(); ctx.set_source_rgba(*c01(ink), a); ctx.set_line_width(.04); ctx.stroke()
        rrect(ctx, -.56, -.44, 1.12, .1, .04); ctx.set_source_rgba(*c01((92, 104, 128)), a); ctx.fill()
        ctx.set_source_rgba(*c01(ink), a); ctx.set_line_width(.05)
        for ex in (-.2, .2):
            ctx.move_to(ex - .1, -.24); ctx.line_to(ex + .1, -.24); ctx.stroke(); ctx.arc(ex, -.24, .075, 0, math.pi); ctx.fill()
        ctx.arc(0, .17, .15, math.pi * 1.18, math.pi * 1.82); ctx.stroke()
    else:
        ctx.arc(0, -.36, .55, math.pi * 1.1, math.pi * 1.9); ctx.close_path(); ctx.set_source_rgba(*c01(ORANGE), a); ctx.fill()
        rrect(ctx, -.72, -.56, .9, .1, .05); ctx.fill()
        ctx.set_source_rgba(*c01(ink), a); rrect(ctx, -.46, -.37, .92, .2, .08); ctx.fill()
        ctx.set_line_width(.05); ctx.move_to(-.14, .1); ctx.curve_to(-.02, .2, .14, .18, .24, .02); ctx.stroke()
    ctx.restore()
def icon(ctx, name, x, y, s, col=INK, a=1.0):
    ctx.save(); ctx.translate(x, y); ctx.scale(s, s); ctx.set_line_width(.15); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_source_rgba(*c01(col), a); ctx.new_path()
    P = lambda pts: [ctx.move_to(*pts[0])] + [ctx.line_to(*q) for q in pts[1:]]
    if name in ("up", "down"):
        f = 1 if name == "up" else -1
        P([(-.75, .45 * f), (-.2, -.05 * f), (.12, .22 * f), (.72, -.45 * f)]); ctx.stroke()
        P([(.3, -.47 * f), (.74, -.47 * f), (.74, -.05 * f)]); ctx.stroke()
    elif name == "wallet":
        rrect(ctx, -.78, -.48, 1.56, 1.02, .16); ctx.stroke(); P([(-.78, -.2), (.78, -.2)]); ctx.stroke(); ctx.new_sub_path(); ctx.arc(.42, .18, .1, 0, TAU); ctx.fill()
    elif name == "wave":
        ctx.move_to(-.82, .25); ctx.curve_to(-.45, -.55, -.2, .5, .1, 0); ctx.curve_to(.35, -.4, .55, -.3, .82, -.42); ctx.stroke()
        ctx.set_dash([.12, .2]); P([(-.82, .5), (.82, .5)]); ctx.stroke(); ctx.set_dash([])
    elif name == "pick":
        P([(-.55, .7), (.3, -.25)]); ctx.stroke(); ctx.move_to(-.35, -.55); ctx.curve_to(.15, -.75, .6, -.45, .75, .1); ctx.stroke()
    elif name == "hourglass":
        P([(-.5, -.72), (.5, -.72), (-.5, .72), (.5, .72), (-.5, -.72)]); ctx.stroke(); P([(-.2, .5), (.2, .5), (0, .28)]); ctx.close_path(); ctx.fill()
    elif name == "spark":
        P([(0, -.8), (.2, -.2), (.8, 0), (.2, .2), (0, .8), (-.2, .2), (-.8, 0), (-.2, -.2)]); ctx.close_path(); ctx.fill()
    elif name == "floor":
        P([(-.8, .5), (.8, .5)]); ctx.stroke(); P([(0, -.7), (0, .15)]); ctx.stroke(); P([(-.28, -.12), (0, .18), (.28, -.12)]); ctx.stroke()
    elif name == "clock":
        ctx.new_sub_path(); ctx.arc(0, 0, .72, 0, TAU); ctx.stroke(); P([(0, -.42), (0, 0), (.3, .18)]); ctx.stroke()
    elif name == "curve":
        P([(-.75, -.75), (-.75, .7), (.8, .7)]); ctx.stroke(); ctx.move_to(-.6, .5); ctx.curve_to(.1, .45, .5, .1, .7, -.7); ctx.stroke()
    elif name == "chip":
        rrect(ctx, -.45, -.45, .9, .9, .12); ctx.stroke()
        for q in (-.22, .22):
            for a0, b0 in (((q, -.45), (q, -.78)), ((q, .45), (q, .78)), ((-.45, q), (-.78, q)), ((.45, q), (.78, q))): P([a0, b0]); ctx.stroke()
    elif name == "person":
        ctx.new_sub_path(); ctx.arc(0, -.32, .3, 0, TAU); ctx.stroke(); ctx.move_to(-.62, .7); ctx.curve_to(-.55, .1, .55, .1, .62, .7); ctx.stroke()
    elif name == "calendar":
        rrect(ctx, -.72, -.58, 1.44, 1.3, .14); ctx.stroke(); P([(-.72, -.2), (.72, -.2)]); ctx.stroke()
        for q in (-.36, .36): P([(q, -.82), (q, -.5)]); ctx.stroke()
        for q in (-.36, 0, .36): ctx.new_sub_path(); ctx.arc(q, .22, .08, 0, TAU); ctx.fill()
    elif name == "target":
        for rr in (.76, .42): ctx.new_sub_path(); ctx.arc(0, 0, rr, 0, TAU); ctx.stroke()
        ctx.new_sub_path(); ctx.arc(0, 0, .12, 0, TAU); ctx.fill()
    elif name == "diamond":
        P([(-.75, -.2), (-.38, -.62), (.38, -.62), (.75, -.2), (0, .72)]); ctx.close_path(); ctx.stroke(); P([(-.75, -.2), (.75, -.2)]); ctx.stroke()
    ctx.restore()
def node(ctx, x, y, r, col, a=1.0, ico=None, k=1.0, dim=False, num=None, t=0.0, label=None, lab_size=28, lab_w=300, lab_col=INK):
    if a <= 0 or k <= 0: return
    ctx.save(); ctx.translate(x, y); ctx.scale(k, k); ctx.translate(-x, -y)
    ring(ctx, x, y, r, DIM if dim else col, a, glow=not dim)
    if ico == "satoshi":
        ctx.save(); ctx.arc(x, y, r - 4, 0, TAU); ctx.clip(); satoshi(ctx, x, y + r * .14, r * .86, a, t); ctx.restore()
    elif ico == "coin": coin(ctx, x, y, r * .7, ORANGE, a * (.35 if dim else 1))
    elif ico: icon(ctx, ico, x, y, r * .46, GREY if dim else INK, a)
    if num: glow_num(ctx, num, x, y + r * .26, fit(ctx, num, r * .78, r * 1.5, "num"), GREY if dim else INK, a, "c", col)
    ctx.restore()
    if label:
        for j, ln in enumerate(wrap(ctx, label, lab_size, lab_w)):
            text(ctx, ln, x, y + r + 46 + j * lab_size * 1.2, lab_size, GREY if dim else lab_col, "head", "c", a * clamp(k))
class Edge:
    """A curved link between two nodes; coins travel along it."""
    def __init__(s, a, b, ra, rb, bend=0.0):
        a, b = np.array(a, float), np.array(b, float); d = b - a; L = np.hypot(*d) or 1
        s.c = (a + b) / 2 + np.array([-d[1], d[0]]) / L * bend
        ua, ub = s.c - a, s.c - b; s.p0 = a + ra * ua / (np.hypot(*ua) or 1); s.p1 = b + rb * ub / (np.hypot(*ub) or 1)
    def at(s, k): return (1 - k) ** 2 * s.p0 + 2 * (1 - k) * k * s.c + k * k * s.p1
    def draw(s, ctx, col, rev=1.0, a=1.0, lw=4):
        if rev <= 0 or a <= 0: return
        n = max(2, int(36 * rev)); ctx.new_path()
        for i in range(n + 1):
            q = s.at(rev * i / n); (ctx.line_to if i else ctx.move_to)(q[0], q[1])
        ctx.set_source_rgba(*c01(col), .42 * a); ctx.set_line_width(lw); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.stroke()
    def coins(s, ctx, t, col, n=4, speed=.36, rev=1.0, a=1.0, r=17, phase=0.0):
        if a <= 0: return
        for i in range(n):
            k = (t * speed + i / n + phase) % 1.0
            if k > rev: continue
            q = s.at(k); coin(ctx, q[0], q[1], r, col, a * min(1, k / .1, (1 - k) / .1))
def bubble(ctx, lines, x, y, size=38, a=1.0, tail="l", k=1.0, sizes=None, cols=None):
    """Speech bubble. x = the edge next to the speaker, y = centre. tail 'l': speaker on the left."""
    if a <= 0 or k <= 0: return
    lines = [lines] if isinstance(lines, str) else lines; sizes = sizes or [size] * len(lines); cols = cols or [INK] * len(lines)
    faces = ["head"] + ["body"] * (len(lines) - 1)
    wd = max(tw(ctx, ln, sz, fc) for ln, sz, fc in zip(lines, sizes, faces)); pad = 30
    h = sum(sz * 1.3 for sz in sizes) + 34; w_ = wd + 2 * pad; x0 = x if tail == "l" else x - w_
    ctx.save(); ctx.translate(x, y); ctx.scale(k, k); ctx.translate(-x, -y)
    fill, edge = (30, 39, 60), (86, 100, 130)
    rrect(ctx, x0, y - h / 2, w_, h, 24); ctx.set_source_rgba(*c01(fill), a); ctx.fill_preserve()
    ctx.set_source_rgba(*c01(edge), a); ctx.set_line_width(2.5); ctx.stroke()
    f = 1 if tail == "l" else -1; bx = x0 if tail == "l" else x0 + w_
    ctx.move_to(bx + 22 * f, y + h / 2 - 3); ctx.line_to(bx - 20 * f, y + h / 2 + 30); ctx.line_to(bx + 64 * f, y + h / 2 - 3); ctx.close_path()
    ctx.set_source_rgba(*c01(fill), a); ctx.fill()
    ctx.move_to(bx + 22 * f, y + h / 2); ctx.line_to(bx - 20 * f, y + h / 2 + 30); ctx.line_to(bx + 64 * f, y + h / 2)
    ctx.set_source_rgba(*c01(edge), a); ctx.set_line_width(2.5); ctx.stroke()
    yy = y - h / 2 + 17
    for ln, sz, cl, fc in zip(lines, sizes, cols, faces):
        yy += sz * 1.3; text(ctx, ln, x0 + pad, yy - sz * .3, sz, cl, fc, "l", a)
    ctx.restore()
def stamp(ctx, s, x, y, size, ang, a=1.0, k=1.0, col=RED):
    if a <= 0 or k <= 0: return
    ctx.save(); ctx.translate(x, y); ctx.rotate(ang); ctx.scale(k, k)
    wd = tw(ctx, s, size, "num"); w_, h = wd + size * .62, size * 1.2
    for lw, ga in ((26, .07), (14, .13)):
        rrect(ctx, -w_ / 2, -h / 2, w_, h, 12); ctx.set_source_rgba(*c01(col), ga * a); ctx.set_line_width(lw); ctx.stroke()
    rrect(ctx, -w_ / 2, -h / 2, w_, h, 12); ctx.set_source_rgba(*c01((40, 10, 14)), .82 * a); ctx.fill_preserve()
    ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(7); ctx.stroke()
    text(ctx, s, -wd / 2, size * .37, size, col, "num", "l", a); ctx.restore()
def bar(ctx, x, y, w_, h, frac, col, a=1.0, track=(30, 38, 58)):
    rrect(ctx, x, y, w_, h, h / 2); ctx.set_source_rgba(*c01(track), a); ctx.fill()
    if frac <= 0: return
    fw = max(h, w_ * clamp(frac))
    for k, ga in ((26, .05), (12, .1)):
        rrect(ctx, x - k / 2, y - k / 2, fw + k, h + k, (h + k) / 2); ctx.set_source_rgba(*c01(col), ga * a); ctx.fill()
    g = cairo.LinearGradient(x, 0, x + fw, 0); g.add_color_stop_rgba(0, *c01(tuple(v * .62 for v in col)), a); g.add_color_stop_rgba(1, *c01(col), a)
    rrect(ctx, x, y, fw, h, h / 2); ctx.set_source(g); ctx.fill()
def opsign(ctx, op, x, y, s, col=INK, a=1.0):
    """÷, − or VS, drawn by hand (the number font has no ÷)."""
    if op == "VS": text(ctx, "VS", x, y + s * .38, s * 1.1, col, "num", "c", a); return
    ctx.new_path(); ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(s * .17); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.move_to(x - s * .44, y); ctx.line_to(x + s * .44, y); ctx.stroke()
    if op == "÷":
        for dy in (-s * .4, s * .4): ctx.new_sub_path(); ctx.arc(x, y + dy, s * .11, 0, TAU)
        ctx.fill()
def stat(ctx, label, s, x, y, size, col, a=1.0, glow=None):
    """Small mono label + the big condensed number under it (y = the number's baseline)."""
    text(ctx, label, x + 4, y - size * .86, 26, INK2, "mono", "l", a, 3); return glow_num(ctx, s, x, y, size, col, a, "l", glow)

# ============================ scenes ============================
class Flow:
    """Layout (1080x1920): tag 210, headline 320+, content 520-1400, spoken caption 1482+, progress 1612."""
    def __init__(self, E, st, S, p, mask, mark, hist):
        self.E, self.st, self.S, self.p, self.m, self.mark, self.hist = E, st, S, p, mask, mark, hist
        self.unit = UNIT.get(st["key"], "")
        self.val = E.fmt_val(st["value"], st["fmt"]) + self.unit
        dp = st.get("deepest")
        if dp:
            a = pd.Timestamp(dp["start"]); self.ctick = E.Chart(p, a - pd.Timedelta(days=90), a + pd.Timedelta(days=420), (150, 590, 985, 1115))
    def draw(self, ctx, i, t):
        sc = self.S[i]; getattr(self, "s_" + sc["kind"])(ctx, sc, t, sc["dur"])
    # ---- 1 hook: the indicator's signal days flow to what happened a year later
    def s_hook(self, ctx, sc, t, d):
        st = self.st; caps = sc["caps"]; t1 = caps[1]["t0"]; tq = caps[2]["t0"] if len(caps) > 2 else d + 9
        col = sc["stat_col"]
        stat(ctx, sc["stat_label"], count_up(sc["stat"], .35 + .65 * ramp(t, 0, .9)).upper(), 70, 745, 210, col)
        S0 = (250, 1090); lab = st["short"].upper()
        if sc["mode"] == "streak":
            B0 = (810, 1090); e = Edge(S0, B0, 137, 122, -70)
            e.draw(ctx, RED, ramp(t, .1, .7)); e.coins(ctx, t, RED, 5, .3, ramp(t, .1, .7))
            node(ctx, *S0, 125, ORANGE, 1, "satoshi", t=t, label=lab)
            chip(ctx, "SAID BUY", S0[0], S0[1] - 170, 32, ORANGE)
            node(ctx, *B0, 110, RED, 1, "coin", pop(t, .25), label="BITCOIN SINCE")
            chip(ctx, self.E.pct(st["move_in"]), B0[0], B0[1] - 156, 44, RED, 1, k=pop(t, t1))
        else:
            good, bad = st["K"], st["N"] - st["K"]; lit = ramp(t, t1, t1 + .3)
            HI, LO = (812, 940), (812, 1250)
            eh, el = Edge(S0, HI, 137, 104, -50), Edge(S0, LO, 137, 104, 50); rv = ramp(t, .1, .8)
            nb = 0 if bad == 0 else max(1, min(5, round(5 * bad / max(good, 1)))); ng = 0 if good == 0 else max(1, min(5, round(5 * good / max(bad, 1))))
            for e, cl, n in ((eh, GREEN, ng), (el, RED, nb)):
                e.draw(ctx, tuple(o + (c - o) * lit for o, c in zip(SLATE, cl)), rv)
                if n: e.coins(ctx, t, tuple(o + (c - o) * lit for o, c in zip(ORANGE, cl)), n, .34, rv)
            node(ctx, *S0, 125, ORANGE, 1, "satoshi", t=t, label=lab)
            chip(ctx, f"SAID CHEAP · {st['N']} DAYS", S0[0] + 30, S0[1] - 172, 30, ORANGE)
            for (x, y), cl, ico, n, word, dy in ((HI, GREEN, "up", good, "HIGHER", -138), (LO, RED, "down", bad, "LOWER", 138)):
                if lit <= 0: node(ctx, x, y, 92, cl, 1, ico, pop(t, .3), dim=True)
                else:
                    node(ctx, x, y, 92, cl, 1, ico, 1 + .06 * math.sin(clamp((t - t1) / .4) * math.pi))
                    chip(ctx, f"{int(round(n * ramp(t, t1, t1 + .8))):,} DAYS {word}", x - 20, y + dy, 32, cl, 1, k=pop(t, t1))
        a = ramp(t, tq, tq + .22)
        if a > 0:   # the question card: dim the diagram, ask it big
            ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(*c01((3, 5, 10)), .88 * a); ctx.fill()
            rich(ctx, sc["question"], W / 2, 870, 108, 900, a, "c", italic=False, max_lines=3, lo=70, lh=1.18)
    # ---- 2 crowd: everyone guesses
    def s_crowd(self, ctx, sc, t, d):
        t1 = sc["caps"][1]["t0"]; n = len(CROWD)
        spots = [(245, 690, "panic", "l"), (835, 940, "doom", "r"), (245, 1190, "bro", "l")]
        for j, ((x, y, mood, tail), line) in enumerate(zip(spots, CROWD)):
            t0 = .05 + j * (t1 - .25) / n; k = pop(t, t0)
            if k <= 0: continue
            ctx.save(); ctx.translate(x, y + 110); ctx.scale(k, k); ctx.translate(-x, -(y + 110)); guy(ctx, x, y, 112, mood, 1, t); ctx.restore()
            bubble(ctx, line, x + (150 if tail == "l" else -150), y - 62, 40, 1, tail, pop(t, t0 + .12))
            ts = t1 + .05 + j * .16
            if t > ts: stamp(ctx, "GUESS", x + (58 if tail == "l" else -58), y + 84, 68, -.13 if j % 2 == 0 else .1, 1, 1 + 1.3 * (1 - ease((t - ts) / .16)))
        chip(ctx, f"TESTED ON REAL DATA SINCE {self.st['start_year']}", W / 2, 1370, 34, ORANGE, 1, k=pop(t, t1 + .55))
    # ---- 3 what it measures: the mechanism, then the buy line
    def s_what(self, ctx, sc, t, d):
        st = self.st; t1 = sc["caps"][1]["t0"] if len(sc["caps"]) > 1 else d * .55; m = MECH.get(st["key"])
        if m and m[0] == "split": self.what_split(ctx, t, t1, m)
        elif m: self.what_ratio(ctx, t, t1, m)
        self.meter(ctx, t, t1, 1262)
    def what_split(self, ctx, t, t1, m):
        v = self.st["value"]; SRC, A, B = (540, 665), (255, 905), (825, 905)
        ta, tb = t1 * .38, t1 * .66; ea, eb = Edge(SRC, A, 117, 100, 46), Edge(SRC, B, 117, 100, -46)
        na = max(1, min(5, round(v / 20))); nb = max(1, min(5, round((100 - v) / 20)))
        ea.draw(ctx, GREEN, ramp(t, ta - .3, ta + .2)); ea.coins(ctx, t, GREEN, na, .36, ramp(t, ta - .3, ta + .2))
        eb.draw(ctx, RED, ramp(t, tb - .3, tb + .2)); eb.coins(ctx, t, RED, nb, .36, ramp(t, tb - .3, tb + .2), phase=.4)
        node(ctx, *SRC, 105, ORANGE, 1, "coin", pop(t, 0, .3) if t < .3 else 1)
        text(ctx, m[1], SRC[0], SRC[1] - 132, 26, INK2, "mono", "c", ramp(t, 0, .3), 3)
        fa, fb = ramp(t, ta, ta + .7), ramp(t, tb, tb + .7)
        node(ctx, *A, 88, GREEN, 1, None, pop(t, ta), num=f"{v * fa:.1f}%", label=m[2])
        node(ctx, *B, 88, RED, 1, None, pop(t, tb), num=f"{(100 - v) * fb:.1f}%", label=m[3])
        text(ctx, "worth more than when it last moved", A[0] - 88, A[1] + 174, 24, INK2, "body", "l", ramp(t, ta + .2, ta + .5))
    def what_ratio(self, ctx, t, t1, m):
        la, ia, lb, ib, op = m; A, B, O = (235, 690), (845, 690), (540, 690)
        ta, tb, tr = .05, t1 * .42, t1 * .74; ea, eb = Edge(A, O, 112, 70, -34), Edge(B, O, 112, 70, 34)
        ea.draw(ctx, ORANGE, ramp(t, ta + .2, ta + .7)); ea.coins(ctx, t, ORANGE, 3, .5, ramp(t, ta + .2, ta + .7), r=15)
        eb.draw(ctx, BLUE, ramp(t, tb + .1, tb + .6)); eb.coins(ctx, t, BLUE, 3, .5, ramp(t, tb + .1, tb + .6), r=15, phase=.3)
        node(ctx, *A, 100, ORANGE, 1, ia, pop(t, ta), label=la, lab_w=330)
        node(ctx, *B, 100, BLUE, 1, ib, pop(t, tb), label=lb, lab_w=330)
        k = pop(t, tb + .25)
        if k > 0:
            ctx.save(); ctx.translate(*O); ctx.scale(k, k); ctx.translate(-O[0], -O[1]); ring(ctx, *O, 58, INK2, 1, 4)
            opsign(ctx, op, O[0], O[1], 54); ctx.restore()
        a = ramp(t, tr - .15, tr + .15)
        if a > 0:
            ctx.set_source_rgba(*c01(INK2), .5 * a); ctx.set_line_width(4); ctx.move_to(O[0], O[1] + 64); ctx.line_to(O[0], O[1] + 64 + 150 * a); ctx.stroke()
            s = f"{self.st['short'].upper()} = {self.val}"
            chip(ctx, s, O[0], 955, fit(ctx, s, 46, 760), ORANGE, 1, k=pop(t, tr))
    def meter(self, ctx, t, t1, y):
        """A scale with the buy zone marked and today's reading on it. Range = the indicator's own history."""
        st = self.st; a = ramp(t, t1 - .1, t1 + .2)
        if a <= 0: return
        v, line = st["value"], st["line"]; side = ZONE_SIDE.get(st["key"], "below"); x0, x1 = 110, 970
        rule = RULE_SHORT.get(st["key"]) or f"BUY ZONE: {st['rule']}".upper(); rs = fit(ctx, rule, 32, 800)
        if line is None or self.hist is None:
            chip(ctx, rule, W / 2, y, rs, GREEN, a); return
        h = self.hist[0].values; lo = min(np.quantile(h, .01), v, line); hi = max(np.quantile(h, .75), v, line)
        pad = (hi - lo) * .1 or 1; lo, hi = lo - pad, hi + pad; X = lambda z: x0 + (x1 - x0) * clamp((z - lo) / (hi - lo))
        rrect(ctx, x0, y - 17, x1 - x0, 34, 17); ctx.set_source_rgba(*c01((30, 38, 58)), a); ctx.fill()
        g = ramp(t, t1, t1 + .5)
        if side != "cross":
            za, zb = (x0, X(line)) if side == "below" else (X(line), x1)
            ctx.save(); rrect(ctx, x0, y - 17, x1 - x0, 34, 17); ctx.clip()
            for k, ga in ((16, .12), (0, .9)):
                ctx.rectangle(za - k / 2 if side == "above" else za, y - 17 - k / 2, (zb - za) * g + k / 2, 34 + k); ctx.set_source_rgba(*c01(GREEN), ga * a); ctx.fill()
            ctx.restore()
        xl = X(line); ctx.set_source_rgba(*c01(GREEN), a * g); ctx.set_line_width(4); ctx.set_dash([10, 8])
        ctx.move_to(xl, y - 52); ctx.line_to(xl, y + 34); ctx.stroke(); ctx.set_dash([])
        cw = tw(ctx, rule, rs) + rs * 1.1; chip(ctx, rule, clamp(xl, x0 + cw / 2, x1 - cw / 2), y - 84, rs, GREEN, a, k=pop(t, t1 + .1))
        xv = x1 + (X(v) - x1) * ramp(t, t1 + .35, t1 + 1.1); b = ramp(t, t1 + .3, t1 + .5)
        ring(ctx, xv, y, 30, ORANGE, b, 4, None); coin(ctx, xv, y, 24, ORANGE, b)
        s = f"TODAY {self.val}"; cw = tw(ctx, s, 34) + 38; chip(ctx, s, clamp(xv, x0 + cw / 2, x1 - cw / 2), y + 84, 34, ORANGE, b)
    # ---- 4 odds: ten coins, how many came up higher
    def s_odds(self, ctx, sc, t, d):
        st = self.st; t1 = sc["caps"][1]["t0"]; zc = GREEN if st["hit"] >= st["base"] else RED
        for k, (lab, v, med, col, t0) in enumerate((("ANY DAY", st["base"], st["base_med"], INK, .05), ("IN THE BUY ZONE", st["hit"], st["med"], zc, t1))):
            a = ramp(t, t0, t0 + .2)
            if a <= 0: continue
            y0 = 560 + k * 440; f = ramp(t, t0, t0 + .8); lit = int(round(v * 10))
            stat(ctx, lab, f"{v * f * 100:.0f}%", 70, y0 + 205, 200, col, a, None if k == 0 else zc)
            chip(ctx, f"MEDIAN {self.E.pct(med)}", 1010, y0 + 28, 28, GREY if k == 0 else zc, a, "r", k=pop(t, t0 + .5))
            for j in range(10):
                kk = pop(t, t0 + .12 + j * .055); x = 420 + j * 62; y = y0 + 120
                if kk <= 0: continue
                if j < lit: coin(ctx, x, y, 25 * kk, ORANGE if k == 0 else zc, a)
                else:
                    ctx.new_path(); ctx.arc(x, y, 23 * kk, 0, TAU); ctx.set_source_rgba(*c01(DIM), a); ctx.set_line_width(4); ctx.stroke()
            how = "every one was" if v >= 1 else (f"almost {lit} in 10 were" if v * 10 < lit and lit == 10 else f"about {lit} in 10 were")
            text(ctx, f"{how} higher a year later", 398, y0 + 200, 28, INK2, "body", "l", ramp(t, t0 + .6, t0 + .9))
            bar(ctx, 70, y0 + 262, 940, 24, v * f, SLATE if k == 0 else zc, a)
    # ---- 5 dca: two bars
    def s_dca(self, ctx, sc, t, d):
        st = self.st; dc = st["dca"]; t1 = sc["caps"][1]["t0"]; E = self.E
        better = dc["zone_cost"] < dc["all_cost"]; base, maxh = 1230, 520; top = max(dc["all_cost"], dc["zone_cost"])
        ctx.set_source_rgba(*c01(DIM), 1); ctx.set_line_width(3); ctx.move_to(110, base); ctx.line_to(970, base); ctx.stroke()
        chip(ctx, f"BITCOIN NOW {E.usd(st['price'])}", 1010, 560, 30, ORANGE, ramp(t, 0, .3), "r")
        for k, (lab, ico, cost, ret, col, t0) in enumerate((("EVERY WEEK", "calendar", dc["all_cost"], dc["all_ret"], SLATE, .1),
                                                           ("ONLY IN THE BUY ZONE", "target", dc["zone_cost"], dc["zone_ret"], GREEN if better else RED, t1))):
            a = ramp(t, t0 - .1, t0 + .15); x = 190 + k * 460; bw = 240
            icon(ctx, ico, x + bw / 2, base + 58, 30, GREY if a <= 0 else (INK if k == 0 else col)); text(ctx, lab, x + bw / 2, base + 138, 30, GREY if a <= 0 else INK, "head", "c")
            if a <= 0: continue
            f = ramp(t, t0, t0 + .75); h = maxh * cost / top * f
            for kk, ga in ((30, .05), (14, .1)):
                rrect(ctx, x - kk / 2, base - h - kk / 2, bw + kk, h + kk / 2, 16); ctx.set_source_rgba(*c01(col), ga * a); ctx.fill()
            g = cairo.LinearGradient(0, base - h, 0, base); g.add_color_stop_rgba(0, *c01(col), a); g.add_color_stop_rgba(1, *c01(tuple(c * .28 for c in col)), a)
            ctx.new_path(); ctx.rectangle(x, base - h, bw, h); ctx.set_source(g); ctx.fill()
            glow_num(ctx, E.usd(cost * f), x + bw / 2, base - h - 24, 92, INK, a, "c", col)
            chip(ctx, f"{E.pct(ret)} AT TODAY'S PRICE", x + bw / 2, base - h - 142, 26, col, a, k=pop(t, t0 + .7))
    # ---- 6 the catch: the real chart, the further fall
    def s_tick(self, ctx, sc, t, d):
        E, ep, c = self.E, sc["ep"], self.ctick; u = t / d; t1 = sc["caps"][1]["t0"]
        c.frame(ctx); c.zones(ctx, self.m, 1, ramp(u, 0, .1)); c.candles(ctx, ramp(t, 0, max(t1 + .6, .8)))
        e, lo = pd.Timestamp(ep["start"]), pd.Timestamp(ep["low_day"]); xe, ye = c.X(e), c.Y(self.p[e]); xl, yl = c.X(lo), c.Y(self.p[lo])
        a = ramp(t, .5, .8)
        if a > 0:
            ring(ctx, xe, ye, 22, ORANGE, a, 3, None); coin(ctx, xe, ye, 17, ORANGE, a)
            chip(ctx, f"FIRST SIGNAL {E.usd(self.p[e])}", clamp(xe, 330, W - 330), ye - 62, 28, ORANGE, a, k=pop(t, .5))
        f = ramp(t, t1 + .1, t1 + .8)
        if f > 0:
            ctx.set_source_rgba(*c01(INK2), .6); ctx.set_line_width(3); ctx.set_dash([10, 8]); ctx.move_to(xe + 22, ye); ctx.line_to(xl, ye); ctx.stroke(); ctx.set_dash([])
            yb = ye + (yl - ye) * f; ctx.set_source_rgba(*c01(RED), 1); ctx.set_line_width(5); ctx.move_to(xl, ye); ctx.line_to(xl, yb); ctx.stroke()
            coin(ctx, xl, yb, 17, RED, 1)
            stat(ctx, "AFTER THE FIRST SIGNAL", f"{ep['drop'] * f * 100:.0f}%".replace("-", "−"), 70, 1400, 170, RED, ramp(t, t1, t1 + .2))
        s = "BUY IN STEPS. KEEP CASH FOR THE DROP."; chip(ctx, s, 1010, 1345, fit(ctx, s, 30, 560), INK2, 1, "r", k=pop(t, t1 + 1.0))
        text(ctx, E.FOOT, 985, 1203, 22, GREY, "body", "r")
    # ---- 7 now: today's reading on its own history, Satoshi gives the verdict
    def s_now(self, ctx, sc, t, d):
        st = self.st; E = self.E; inz = bool(st["since"]); col = GREEN if inz else INK
        wd = stat(ctx, f"{st['short']} today".upper(), self.val, 70, 760, 210, col, 1, GREEN if inz else ORANGE)
        s = "IN THE BUY ZONE" if inz else "NOT IN THE BUY ZONE"
        chip(ctx, s, max(70 + wd + 40, 470), 700, 34, GREEN if inz else SLATE, 1, "l", k=pop(t, .35), fg=GREEN if inz else INK)
        if self.hist is not None: self.history(ctx, t, (110, 880, 975, 1130))
        k = pop(t, .15); x, y = 185, 1300
        node(ctx, x, y, 88, ORANGE, 1, "satoshi", k, t=t)
        l1 = f"In the buy zone since {E.nice_date(st['since'])}." if inz else "Not in the buy zone."
        l2 = f"Bitcoin then {E.usd(st['price_since'])}, now {E.usd(st['price'])}." if inz else f"Buy zone: {st['rule']}."
        s1 = fit(ctx, l1, 38, 640); s2 = fit(ctx, l2, 30, 640, "body")
        bubble(ctx, [l1, l2], x + 118, y - 30, 38, 1, "l", pop(t, .55), sizes=[s1, s2], cols=[INK, INK2])
    def history(self, ctx, t, box):
        st = self.st; v, lo = self.hist; x0, y0, x1, y1 = box
        line = lo if lo is not None else (pd.Series(st["line"], index=v.index) if st["line"] is not None else None)
        vals = list(v.values) + ([z for z in line.values if z == z] if line is not None else [])
        a_, b_ = np.quantile(vals, .005), np.quantile(vals, .97); pad = (b_ - a_) * .1; a_, b_ = a_ - pad, b_ + pad
        X = lambda dd: x0 + (x1 - x0) * (dd - v.index[0]).days / max((v.index[-1] - v.index[0]).days, 1)
        Y = lambda z: y1 - (y1 - y0) * clamp((z - a_) / (b_ - a_))
        rrect(ctx, x0 - 20, y0 - 20, x1 - x0 + 40, y1 - y0 + 78, 20); ctx.set_source_rgba(*c01((10, 15, 28)), .8); ctx.fill()
        m = self.m[v.index[0]:v.index[-1]]; ctx.set_source_rgba(*c01(GREEN), .24)
        for s0, s1 in self.E.episodes(m, gap=7): ctx.rectangle(X(s0), y0, max(X(s1) - X(s0), 3), y1 - y0); ctx.fill()
        for yv in range(v.index[0].year + 1, v.index[-1].year + 1, 4): text(ctx, str(yv), X(pd.Timestamp(f"{yv}-01-01")), y1 + 40, 24, GREY, "body", "c")
        text(ctx, "green = buy zone", x1, y0 - 34, 24, GREEN, "body", "r")
        if line is not None:
            ctx.set_source_rgba(*c01(GREEN), .9); ctx.set_line_width(3); ctx.set_dash([12, 9]); on = False
            for dd, z in line.items():
                if z != z: on = False; continue
                (ctx.line_to if on else ctx.move_to)(X(dd), Y(z)); on = True
            ctx.stroke(); ctx.set_dash([])
        n = max(2, int(len(v) * ramp(t, .05, 1.5))); ctx.set_source_rgb(*c01(INK)); ctx.set_line_width(3); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(X(v.index[0]), Y(v.iloc[0]))
        for dd, z in list(v.items())[1:n]: ctx.line_to(X(dd), Y(z))
        ctx.stroke(); xe, ye = X(v.index[n - 1]), Y(v.iloc[n - 1]); pu = (t * 1.1) % 1
        ctx.arc(xe, ye, 10 + 26 * pu, 0, TAU); ctx.set_source_rgba(*c01(ORANGE), .7 * (1 - pu)); ctx.set_line_width(3); ctx.stroke(); coin(ctx, xe, ye, 11, ORANGE, 1, False)
    # ---- 8 end card
    def s_end(self, ctx, sc, t, d):
        a = ramp(t, 0, .35); cx, cy = W / 2, 770; r = 165 * (1 + .012 * math.sin(t * 3))
        ring(ctx, cx, cy, r, ORANGE, a, 6)
        ctx.save(); s = 215 / self.mark.get_width(); ctx.translate(cx - 215 / 2, cy - 215 / 2); ctx.scale(s, s)
        ctx.set_source_surface(self.mark, 0, 0); ctx.paint_with_alpha(a); ctx.restore()
        w1 = tw(ctx, "On-chain ", 88); w2 = tw(ctx, "Zones", 88); x = cx - (w1 + w2) / 2
        text(ctx, "On-chain ", x, 1060, 88, INK, "head", "l", a); text(ctx, "Zones", x + w1, 1060, 88, ORANGE, "head", "l", a)
        b = ramp(t, .5, .8)
        if b > 0:
            k = 1 + .04 * math.sin(t * 5.5); ctx.save(); ctx.translate(cx, 1180); ctx.scale(k, k)
            rrect(ctx, -170, -46, 340, 92, 46); ctx.set_source_rgba(*c01(ORANGE), b); ctx.fill()
            text(ctx, "Follow", 0, 17, 50, NODE, "head", "c", b); ctx.restore()
            text(ctx, "One Bitcoin indicator, tested on real data,", cx, 1284, 36, INK2, "body", "c", b)
            text(ctx, "every 4 days.", cx, 1330, 36, INK2, "body", "c", b)
            text(ctx, "ONCHAINZONES.COM · FREE DAILY ALERTS", cx, 1392, 24, GREY, "mono", "c", b, 2)

# ============================ frame ============================
def make_frame(E, st, S, p, mask, mark, hist):
    """Returns frame(i, t) -> cairo surface for scene i at t seconds, and the cover time inside scene 1."""
    F = Flow(E, st, S, p, mask, mark, hist)
    total = sum(s["dur"] for s in S); offs = np.cumsum([0] + [s["dur"] for s in S])
    bg = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); b = cairo.Context(bg)
    g = cairo.RadialGradient(W / 2, 900, 80, W / 2, 900, 1250)
    g.add_color_stop_rgb(0, *c01((17, 26, 48))); g.add_color_stop_rgb(.55, *c01((9, 13, 25))); g.add_color_stop_rgb(1, *c01((4, 6, 12)))
    b.set_source(g); b.paint()
    tag = f"BITCOIN · {st['short'].upper()}"
    def frame(i, t):
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); ctx = cairo.Context(surf); ctx.set_antialias(cairo.ANTIALIAS_BEST)
        ctx.set_source_surface(bg, 0, 0); ctx.paint()
        sc = S[i]; d = sc["dur"]
        if sc.get("head"):
            y = rich(ctx, sc["head"], 70, 322, 76, 940, 1.0)
            if sc.get("sub"): text(ctx, sc["sub"], 72, y + 62, fit(ctx, sc["sub"], 34, 940, "body"), INK2, "body")
        F.draw(ctx, i, t)
        f = min(ramp(t, 0, .22) if i else 1.0, 1 - ramp(t, d - .14, d))   # the very first frame is already full
        if f < 1: ctx.set_source_surface(bg, 0, 0); ctx.paint_with_alpha(1 - f)
        if sc["kind"] != "end":
            ctx.rectangle(70, 186, 8, 30); ctx.set_source_rgb(*c01(ORANGE)); ctx.fill()
            text(ctx, tag, 94, 211, fit(ctx, tag, 26, 620, "mono", 2), INK2, "mono", "l", 1, 2)
            ctx.save(); s = 50 / mark.get_width(); ctx.translate(960, 174); ctx.scale(s, s); ctx.set_source_surface(mark, 0, 0); ctx.paint_with_alpha(.95); ctx.restore()
            text(ctx, "On-chain", 950, 196, 22, INK2, "head", "r"); text(ctx, "Zones", 950, 222, 22, INK2, "head", "r")
        cur = [c for c in sc["caps"] if c["t0"] <= t]
        if cur and not (sc["kind"] == "hook" and len(cur) == 3): caption(ctx, cur[-1], t, 1482, ramp(t, cur[-1]["t0"], cur[-1]["t0"] + .08))
        tg = offs[i] + t; rrect(ctx, 70, 1608, 940, 8, 4); ctx.set_source_rgb(*c01((30, 38, 58))); ctx.fill()
        rrect(ctx, 70, 1608, max(8, 940 * tg / total), 8, 4); ctx.set_source_rgb(*c01(ORANGE)); ctx.fill()
        return surf
    caps = S[0].get("caps") or []
    cover = (caps[2]["t0"] - .15) if len(caps) > 2 else S[0]["dur"] * .8
    return frame, cover
