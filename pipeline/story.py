"""Daily Instagram / Facebook story frames (1080x1920) for On-chain Zones.

    python pipeline/story.py DATA_DIR OUT_DIR [--pick ID] [--day YYYY-MM-DD]

DATA_DIR  the data branch files (indicators.json, history.json, cycles.json)
--pick    id of today's bold statement (statements.json "pick" from bold.py); story 1 reposts it
--live-only  story 3 only uses frames drawn from today's data (week, site), no pre-written statements
--day     override the weekday used for story 3 (testing)

Writes story-1.png, story-2.png, story-3.png and stories.json:
  slot, post time (HKT), file, link for the link sticker (None = no sticker), sticker text, what it is.
Story 1 (21:45 HKT)  today's bold statement card + "NEW POST" ribbon
Story 2 (23:30 HKT)  today's reading + Telegram channel link
Story 3 (01:30 HKT)  rotates by weekday; a move of 5% or more in 24 h replaces it
Same three go to the Facebook Page story (Meta Business Suite posts to both).
Link stickers cannot be published through the Instagram API, so the posting run uses Meta Business Suite
on desktop, which can add them. Keep the middle of each frame clear of text where the sticker goes.
"""
import bisect, json, os, sys
from datetime import date, timedelta
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bold
from bold import NAVY, SURF, LINE, INK, INK2, ORANGE, GREEN, RED, TEAL, SITE, font, wrap, usd
from message import BUY_LEVELS, SELL_LEVELS

W, H = 1080, 1920
PAD = 81
SAFE_TOP, SAFE_BOTTOM = 250, 1670          # Instagram covers the top and bottom ~250 px with its UI
TELEGRAM = "https://t.me/onchainzones"
WEBSITE = "https://onchainzones.com"
BIG_MOVE = 0.05
TIMES = ["21:45", "23:30", "01:30"]


def level(on, levels):
    hit = [label for at, label in levels if on >= at]
    if not hit:
        return None
    import re  # Inter Tight has no "≥": "STRONG BUY zone (≥18)" -> "Strong buy zone (18+)"
    t = re.sub(r"\(≥(\d+)\)", r"(\1+)", hit[-1].split(" ", 1)[1])
    return t.replace("STRONG ", "Strong ").replace("BUY", "buy").replace("SELL", "sell")


def base(day):
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    s = 54
    mk = Image.open(os.path.join(bold.FONT_DIR, "mark.png")).convert("RGBA").resize((s, s))
    im.paste(mk, (PAD, SAFE_TOP), mk)
    d.text((PAD + s * 1.3, SAFE_TOP + 4), "On-chain Zones", font=font(700, 32), fill=INK)
    d.text((W - PAD, SAFE_TOP + 10), day.strftime("%d %b %Y").upper(), font=font(600, 23), fill=INK2, anchor="ra")
    return im, d


def ribbon(im, text, y=None, colour=ORANGE):
    d = ImageDraw.Draw(im)
    f = font(700, 30)
    w = d.textlength(text, font=f)
    y = SAFE_TOP - 70 if y is None else y
    d.rounded_rectangle([PAD, y, PAD + w + 44, y + 52], radius=26, fill=colour)
    d.text((PAD + 22, y + 26), text, font=f, fill=NAVY, anchor="lm")
    return im


def block(d, y, text, size, colour=INK, weight=700, width=W - 2 * PAD, gap=1.12):
    f = font(weight, size)
    for ln in wrap(d, text, f, width):
        d.text((PAD, y), ln, font=f, fill=colour)
        y += int(size * gap)
    return y


TG_BLUE = (42, 171, 238)


def _plane(d, cx, cy, r, fill):
    """Telegram-style paper plane drawn as polygons (no icon font needed)."""
    k = r / 100
    d.polygon([(cx - 52 * k, cy + 2 * k), (cx + 50 * k, cy - 40 * k), (cx + 30 * k, cy + 46 * k),
               (cx + 2 * k, cy + 22 * k), (cx - 12 * k, cy + 38 * k), (cx - 14 * k, cy + 14 * k)], fill=fill)
    d.polygon([(cx - 14 * k, cy + 14 * k), (cx + 38 * k, cy - 30 * k), (cx + 2 * k, cy + 22 * k)], fill=(205, 233, 250))


def _globe(d, cx, cy, r, fill):
    d.ellipse([cx - r * .5, cy - r * .5, cx + r * .5, cy + r * .5], outline=fill, width=5)
    d.ellipse([cx - r * .22, cy - r * .5, cx + r * .22, cy + r * .5], outline=fill, width=4)
    d.line([(cx - r * .5, cy), (cx + r * .5, cy)], fill=fill, width=4)


def sticker_zone(d, y, label):
    """Link card in the house style + a clear spot under it for the platform's link sticker.

    The card carries the message; the sticker (placed in Business Suite, centred about 120 px under the card)
    only has to be tapped. No empty outline: if the sticker lands a little off, nothing looks broken."""
    web = "page" in label.lower()
    x0, x1 = PAD, W - PAD
    y = min(y, SAFE_BOTTOM - 420)                  # keep room for hint + sticker above the footer
    y0, y1 = y, y + 176
    d.rounded_rectangle([x0, y0, x1, y1], radius=40, fill=SURF, outline=LINE, width=2)
    cx, cy, r = x0 + 100, (y0 + y1) // 2, 100
    if web:
        d.ellipse([cx - r / 2, cy - r / 2, cx + r / 2, cy + r / 2], fill=ORANGE)
        _globe(d, cx, cy, r * .8, NAVY)
        title, sub = "Live on-chain reading", "onchainzones.com"
    else:
        d.ellipse([cx - r / 2, cy - r / 2, cx + r / 2, cy + r / 2], fill=TG_BLUE)
        _plane(d, cx + 2, cy - 2, r * .42, INK)
        title, sub = "Free BTC zone alerts", "Telegram · t.me/onchainzones"
    tx = cx + r / 2 + 34
    d.text((tx, cy - 8), title, font=font(700, 42), fill=INK, anchor="ls")
    d.text((tx, cy + 40), sub, font=font(600, 28), fill=INK2, anchor="ls")
    # chevron, like a tappable row
    d.line([(x1 - 64, cy - 18), (x1 - 46, cy), (x1 - 64, cy + 18)], fill=INK2, width=6, joint="curve")
    # tap hint + small drawn arrow (Inter Tight has no arrow glyph we trust)
    hy = y1 + 56
    d.text((W / 2, hy), label.upper(), font=font(700, 26), fill=ORANGE, anchor="mm")
    ay = hy + 30
    d.polygon([(W / 2 - 14, ay), (W / 2 + 14, ay), (W / 2, ay + 16)], fill=ORANGE)
    return ay + 140


def footer(d):
    d.line([(PAD, SAFE_BOTTOM - 40), (W - PAD, SAFE_BOTTOM - 40)], fill=LINE, width=2)
    d.text((PAD, SAFE_BOTTOM - 20), SITE, font=font(700, 36), fill=ORANGE)
    d.text((W - PAD, SAFE_BOTTOM - 14), "t.me/onchainzones", font=font(600, 27), fill=INK2, anchor="ra")


# ---------------------------------------------------------------- frames
def reading(D, title, cta, link_label):
    m = D.meta
    im, d = base(D.today)
    y = SAFE_TOP + 120
    d.text((PAD, y), title.upper(), font=font(600, 30), fill=INK2)
    y += 60
    lo, lr, hi, hr = m["undervalued_on"], m["undervalued_rules"], m["overheated_on"], m["overheated_rules"]
    d.text((PAD, y), f"{lo}/{lr}", font=font(700, 230), fill=GREEN if level(lo, BUY_LEVELS) else INK)
    y += 250
    d.text((PAD, y), "bottom rules on", font=font(600, 44), fill=INK)
    tag = level(lo, BUY_LEVELS)
    if tag:
        f = font(700, 34)
        w = d.textlength(tag, font=f)
        d.rounded_rectangle([W - PAD - w - 40, y - 4, W - PAD, y + 52], radius=26, fill=GREEN)
        d.text((W - PAD - w / 2 - 20, y + 24), tag, font=f, fill=NAVY, anchor="mm")
    y += 90
    top = level(hi, SELL_LEVELS)
    d.text((PAD, y), f"{hi}/{hr} top rules on" + (f" · {top}" if top else ""), font=font(600, 40), fill=RED if top else INK2)
    y += 70
    d.text((PAD, y), f"BTC {usd(D.px)}", font=font(600, 40), fill=INK2)
    y += 110
    y = block(d, y, cta, 52)
    sticker_zone(d, max(y + 50, 1100), link_label)
    footer(d)
    return im


def chart(D, years=6):
    """BTC price (log) with every day of 15+ bottom rules shaded green."""
    import math
    im, d = base(D.today)
    y0 = SAFE_TOP + 120
    y = block(d, y0, "Every green stretch: 15+ bottom rules on.", 62)
    y = block(d, y + 10, "Look at what price did next.", 40, INK2, 600)
    start = D.today - timedelta(days=365 * years)
    i0 = bisect.bisect_left(D.dates, start)
    xs, ps, lo = D.dates[i0:], D.price[i0:], D.lo[i0:]
    top, bot = y + 60, SAFE_BOTTOM - 140
    l, r = PAD, W - PAD
    lp = [math.log(p) for p in ps]
    pmin, pmax = min(lp), max(lp)
    t0, t1 = xs[0].toordinal(), xs[-1].toordinal()
    X = lambda t: l + (t.toordinal() - t0) / (t1 - t0) * (r - l)
    Y = lambda v: bot - (v - pmin) / (pmax - pmin) * (bot - top)
    for k in range(len(xs) - 1):
        if lo[k] is not None and lo[k] >= bold.BUY_ZONE:
            d.rectangle([X(xs[k]), top, X(xs[k + 1]) + 1, bot], fill=(18, 58, 40))
    for yr in range(xs[0].year + 1, xs[-1].year + 1):
        x = X(date(yr, 1, 1))
        d.line([(x, bot), (x, bot + 12)], fill=INK2, width=2)
        d.text((x, bot + 36), str(yr), font=font(600, 24), fill=INK2, anchor="mm")
    d.line([(X(t), Y(v)) for t, v in zip(xs, lp)], fill=ORANGE, width=5, joint="curve")
    d.text((r, Y(lp[-1]) - 40), usd(ps[-1]), font=font(700, 30), fill=ORANGE, anchor="rm")
    d.text((l, top - 30), "BTC price, log scale", font=font(600, 24), fill=INK2)
    footer(d)
    return im


def week(D):
    m = D.meta
    k = bisect.bisect_left(D.dates, D.today - timedelta(days=7))
    p7, lo7, hi7 = D.price[k], int(D.lo[k] or 0), int(D.hi[k] or 0)
    im, d = base(D.today)
    y = SAFE_TOP + 120
    d.text((PAD, y), "THIS WEEK ON-CHAIN", font=font(600, 30), fill=INK2)
    y += 70
    rows = [("Price", usd(p7), usd(D.px), D.px / p7 - 1),
            ("Bottom rules on", f"{lo7}/{m['undervalued_rules']}", f"{m['undervalued_on']}/{m['undervalued_rules']}", m["undervalued_on"] - lo7),
            ("Top rules on", f"{hi7}/{m['overheated_rules']}", f"{m['overheated_on']}/{m['overheated_rules']}", m["overheated_on"] - hi7)]
    for name, a, b, ch in rows:
        d.rounded_rectangle([PAD, y, W - PAD, y + 170], radius=24, fill=SURF)
        d.text((PAD + 36, y + 30), name.upper(), font=font(600, 26), fill=INK2)
        d.text((PAD + 36, y + 80), b, font=font(700, 54), fill=INK)           # Inter Tight has no arrow glyph
        d.text((PAD + 36 + d.textlength(b, font=font(700, 54)) + 24, y + 102), f"from {a}", font=font(600, 30), fill=INK2)
        txt = f"{ch * 100:+.1f}%" if isinstance(ch, float) else (f"{ch:+d}" if ch else "no change")
        good = ch > 0 if name != "Top rules on" else ch < 0
        d.text((W - PAD - 36, y + 108), txt, font=font(700, 40), fill=(GREEN if good else RED) if ch else INK2, anchor="rm")
        y += 200
    y += 30
    y = block(d, y, "Every zone change hits Telegram first.", 52)
    sticker_zone(d, max(y + 40, 1100), "Join the channel")
    footer(d)
    return im


def question(D):
    rp = D.px / D.ind["mvrv"]["value"] if D.ind.get("mvrv", {}).get("value") else None
    lc = D.px / D.ind["lth_cb"]["value"] if D.ind.get("lth_cb", {}).get("value") else None
    im, d = base(D.today)
    y = block(d, SAFE_TOP + 160, "Where does this cycle bottom?", 92)
    y = block(d, y + 20, "Reply with your number.", 44, INK2, 600)
    y += 60
    for name, v in (("BTC now", D.px), ("Average holder's cost", rp), ("Long-term holders' cost", lc)):
        if not v:
            continue
        d.text((PAD, y), name, font=font(600, 40), fill=INK2)
        d.text((W - PAD, y), usd(v), font=font(700, 44), fill=INK, anchor="ra")
        y += 80
    footer(d)
    return im


def site(D):
    m = D.meta
    im, d = base(D.today)
    y = block(d, SAFE_TOP + 160, f"{len(D.ind)} on-chain indicators. One reading.", 88)
    y = block(d, y + 20, "Every rule, its line and its history. Updated every 10 minutes.", 44, INK2, 600)
    y += 50
    for i, x in enumerate(sorted(D.ind.values(), key=lambda x: -(x.get("days_in_zone") or 0))[:6]):
        if y + 70 > SAFE_BOTTOM - 420 - 40:          # leave room for the link card
            break
        z = x.get("zone") or ""
        c = GREEN if z.startswith("Under") else RED if z.startswith("Over") else INK2
        d.rounded_rectangle([PAD, y, W - PAD, y + 70], radius=18, fill=SURF)
        d.text((PAD + 28, y + 35), x["key"].replace("_", " ").upper(), font=font(700, 28), fill=INK, anchor="lm")
        d.text((W - PAD - 28, y + 35), z.replace(" zone", ""), font=font(600, 28), fill=c, anchor="rm")
        y += 84
    sticker_zone(d, max(y + 40, 1100), "Open the live page")
    footer(d)
    return im


def move(D, ch):
    m = D.meta
    im, d = base(D.today)
    y = block(d, SAFE_TOP + 160, f"BTC {ch * 100:+.1f}% in 24 hours.", 110, GREEN if ch > 0 else RED)
    y = block(d, y + 30, f"On-chain: {m['undervalued_on']}/{m['undervalued_rules']} bottom rules still on, "
                         f"{m['overheated_on']}/{m['overheated_rules']} top rules.", 56)
    y = block(d, y + 30, "Price moves daily. The zones move slowly. Watch the zones.", 44, INK2, 600)
    sticker_zone(d, max(y + 60, 1100), "Zone alerts, free")
    footer(d)
    return im


def bold_frame(D, fn_or_id, label):
    st = bold.safe(fn_or_id, D) if callable(fn_or_id) else next((s for s in (bold.safe(f, D) for f in bold.STATEMENTS) if (s or {}).get("id") == fn_or_id), None)
    if not st:
        return None
    return ribbon(bold.draw_card(st, D.today, W, H), label, y=SAFE_TOP - 74), st["id"]


# ---------------------------------------------------------------- plan
def day_change(D):
    k = bisect.bisect_left(D.dates, D.today - timedelta(days=1))
    return D.px / D.price[k] - 1 if k < len(D.dates) and D.dates[k] < D.today else None


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    D = bold.Data(a[0])
    out = a[1]
    os.makedirs(out, exist_ok=True)
    pick = a[a.index("--pick") + 1] if "--pick" in a else None
    live_only = "--live-only" in a          # Matt, 1 Jan 2027: nothing pre-written; story 3 only from today's data
    wd = date.fromisoformat(a[a.index("--day") + 1]).weekday() if "--day" in a else D.today.weekday()
    plan = []

    # 1: today's post
    f1 = bold_frame(D, pick, "NEW POST") if pick else None
    if f1:
        f1[0].save(os.path.join(out, "story-1.png"))
        plan.append({"slot": 1, "kind": f"post:{f1[1]}", "link": None})
    else:
        reading(D, "Today's reading", "Live on the site, every 10 minutes.", "Open the live page").save(os.path.join(out, "story-1.png"))
        plan.append({"slot": 1, "kind": "reading", "link": WEBSITE, "sticker": "onchainzones.com"})

    # 2: reading + Telegram
    reading(D, "Today's on-chain reading", "Get every daily close and zone change in Telegram first. Free.",
            "Join the channel").save(os.path.join(out, "story-2.png"))
    plan.append({"slot": 2, "kind": "reading+telegram", "link": TELEGRAM, "sticker": "Free BTC zone alerts"})

    # 3: rotation (a big move overrides)
    ch = day_change(D)
    used = {pick}
    myths = [] if live_only else [f for f in (bold.s_rate_hikes, bold.s_midterm, bold.s_no_bell) if (bold.safe(f, D) or {}).get("id") not in used]
    s3 = None
    if ch is not None and abs(ch) >= BIG_MOVE:
        s3 = (move(D, ch), "big-move", TELEGRAM, "Zone alerts")
    else:
        rota = {
            0: lambda: bold_frame(D, bold.s_clock, "CYCLE CLOCK"),
            1: lambda: next((r for r in (bold_frame(D, f, "MYTH VS DATA") for f in myths) if r), None),
            2: lambda: (chart(D), "chart"),
            3: lambda: (site(D), "site"),
            4: lambda: bold_frame(D, bold.s_fear, "CROWD VS CHAIN") if bold.safe(bold.s_fear, D) and pick != "fear" else None,
            5: lambda: (question(D), "question"),
            6: lambda: (week(D), "week"),
        }
        links = {"site": (WEBSITE, "onchainzones.com"), "week": (TELEGRAM, "Free BTC zone alerts")}
        if live_only:
            r = [lambda: (week(D), "week"), lambda: (site(D), "site")][wd % 2]()
        else:
            r = rota[wd]() or (chart(D), "chart")      # condition not met today: fall back to the chart
        lk = links.get(r[1], (None, None))
        s3 = (r[0], r[1], lk[0], lk[1])
    s3[0].save(os.path.join(out, "story-3.png"))
    plan.append({"slot": 3, "kind": s3[1], "link": s3[2], "sticker": s3[3]})

    for p, t in zip(plan, TIMES):
        p.update({"time_hkt": t, "file": f"story-{p['slot']}.png", "platforms": ["instagram", "facebook"]})
    json.dump({"day": D.today.isoformat(), "stories": plan}, open(os.path.join(out, "stories.json"), "w"), indent=1)
    print(json.dumps(plan))


if __name__ == "__main__":
    main()
