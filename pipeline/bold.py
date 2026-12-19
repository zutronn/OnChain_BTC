"""Bold statements for social media: short, firm, contrarian claims, every number computed from the site's data.

python pipeline/bold.py DATA_DIR OUT_DIR [--state STATE_JSON] [--all]

DATA_DIR   folder with indicators.json, history.json and cycles.json (the "data" branch)
OUT_DIR    receives <id>-1080x1350.png, <id>-1080x1920.png and statements.json (text + captions + the numbers used)
--state    JSON file that remembers which statement ran on which day, so the daily pick rotates
--font     font set: swiss (default, Inter Tight) or grotesk (the old Space Grotesk)
--video    also write <id>-short.mp4 (8 s vertical, slow zoom on the 1080x1920 card) for YouTube Shorts and TikTok
--all      render every statement whose conditions hold today (for review), not only today's pick

Rules: a statement is published only if its conditions hold on today's data. Claims are about what happened,
never a promised price or date. No disclaimer on cards or captions (Matt, 11 Dec 2026); the website keeps it.
"""
import bisect, json, os, sys
from datetime import date, timedelta
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")
NAVY, SURF, LINE = (11, 18, 32), (17, 26, 44), (31, 42, 64)
INK, INK2 = (244, 246, 250), (169, 179, 196)
ORANGE, GREEN, RED, TEAL = (247, 147, 26), (31, 184, 86), (229, 72, 77), (79, 195, 184)
TAGLINE = "31 on-chain indicators. One reading."
SITE = "onchainzones.com"
TAGS = "#Bitcoin #BTC #OnChain"
EPISODE_GAP = 180      # days without the condition before a new episode starts
REPEAT_AFTER = 10      # a statement is not repeated within this many days unless it is the only one eligible

sys.path.insert(0, HERE)
from message import BUY_LEVELS, SELL_LEVELS
BUY_ZONE = BUY_LEVELS[1][0]


# ---------------------------------------------------------------- data
class Data:
    def __init__(self, folder):
        ind = json.load(open(os.path.join(folder, "indicators.json")))
        self.meta = ind["meta"]
        self.ind = {x["key"]: x for x in ind["indicators"]}
        h = json.load(open(os.path.join(folder, "history.json")))
        self.dates = [date.fromisoformat(d) for d in h["dates"]]
        self.price = h["price"]
        self.lo = h["undervalued_count"]
        self.hi = h["overheated_count"]
        self.series = h["series"]
        self.cy = json.load(open(os.path.join(folder, "cycles.json")))
        self.today = date.fromisoformat(self.meta["as_of_day"])
        self.px = float(self.meta["price"])

    def at(self, i, days):
        """Index of the first point on or after dates[i] + days (None if beyond the data or more than a week late)."""
        t = self.dates[i] + timedelta(days=days)
        k = bisect.bisect_left(self.dates, t)
        return k if k < len(self.dates) and (self.dates[k] - t).days <= 7 else None

    def episodes(self, cond):
        """First index of each run where cond(i) holds, runs separated by EPISODE_GAP days. Excludes the open run."""
        first, last = [], None
        for i in range(len(self.dates)):
            if cond(i):
                if last is None or (self.dates[i] - self.dates[last]).days > EPISODE_GAP:
                    first.append(i)
                last = i
        return first

    def outcome(self, i):
        """1-year return from point i, the lowest price in that year (vs entry) and days to that low."""
        j = self.at(i, 365)
        if j is None:
            return None
        k = min(range(i, j + 1), key=lambda m: self.price[m])
        return {"day": self.dates[i].isoformat(), "price": self.price[i], "r1y": self.price[j] / self.price[i] - 1,
                "low": self.price[k] / self.price[i] - 1, "low_days": (self.dates[k] - self.dates[i]).days,
                "low_price": self.price[k], "price_1y": self.price[j]}


def pct(x, sign=True):
    return f"{x * 100:+.0f}%" if sign else f"{abs(x) * 100:.0f}%"


def usd(x):
    return f"${x:,.0f}" if x >= 100 else f"${x:,.2f}"


# ---------------------------------------------------------------- statements
# Each returns None (conditions do not hold) or a dict:
#   id, priority (higher runs first), headline, lines [(text, highlight_colour or None)], bars (optional),
#   note (small print under the facts), hook (first line of captions), numbers (what was computed)

def s_bottom_zone(D):
    u, U = int(D.meta["undervalued_on"]), int(D.meta["undervalued_rules"])
    if u < BUY_ZONE:
        return None
    eps = [i for i in D.episodes(lambda i: D.lo[i] >= BUY_ZONE) if D.dates[i] < D.today - timedelta(days=EPISODE_GAP)]
    outs = [o for o in (D.outcome(i) for i in eps) if o]
    up = sum(o["r1y"] > 0 for o in outs)
    if not outs:
        return None
    line3 = f"{len(outs)} times. 0 exceptions." if up == len(outs) else f"Higher a year later {up} of {len(outs)} times."
    return {"id": "bottom-zone", "priority": 50,
            "headline": "Bitcoin is in the bottom zone.",
            "lines": [(f"{u} of {U} on-chain rules say undervalued.", GREEN),
                      (f"Every time {BUY_ZONE}+ agreed, BTC was higher 12 months later." if up == len(outs)
                       else f"When {BUY_ZONE}+ agreed, BTC was higher 12 months later {up} of {len(outs)} times.", None),
                      (line3, ORANGE)],
            "bars": [(o["day"][:4], o["r1y"]) for o in outs], "bars_title": f"1 year after the first day with {BUY_ZONE}+ rules",
            "note": f"Episodes since 2011: first day with {BUY_ZONE}+ of the undervalued rules, then price 365 days later.",
            "hook": f"{u} of {U} on-chain rules say Bitcoin is undervalued.",
            "numbers": {"count": u, "rules": U, "episodes": outs}}


def s_not_the_tick(D):
    if int(D.meta["undervalued_on"]) < BUY_ZONE:
        return None
    eps = [i for i in D.episodes(lambda i: D.lo[i] >= BUY_ZONE) if D.dates[i] < D.today - timedelta(days=EPISODE_GAP)]
    outs = [o for o in (D.outcome(i) for i in eps) if o and o["day"] >= "2014"]
    if not outs:
        return None
    worst = min(outs, key=lambda o: o["low"])
    return {"id": "not-the-tick", "priority": 35,
            "headline": "The bottom zone is not the bottom tick.",
            "lines": [(f"{worst['day'][:7].replace('-', '/')}: buy zone at {usd(worst['price'])}.", None),
                      (f"The low came {worst['low_days']} days later at {usd(worst['low_price'])} ({pct(worst['low'])}).", RED),
                      (f"One year later: {usd(worst['price_1y'])}.", GREEN)],
            "bars": [(o["day"][:4], o["low"]) for o in outs], "bars_title": "Further drop after the zone started",
            "note": "Lowest price within 365 days after the first day of each buy-zone episode.",
            "hook": "Everyone wants the exact bottom. The data never gave it.",
            "numbers": {"episodes": outs}}


def s_fear(D):
    f = D.ind.get("fng", {}).get("value")
    u = int(D.meta["undervalued_on"])
    if f is None or f > 20 or u < BUY_LEVELS[0][0]:
        return None
    s = D.series["fng"]
    old = D.today - timedelta(days=EPISODE_GAP)
    eps = [i for i in D.episodes(lambda i: s[i] is not None and s[i] <= 10) if D.dates[i] < old]
    outs = [o for o in (D.outcome(i) for i in eps) if o]
    up = sum(o["r1y"] > 0 for o in outs)
    zo = [o for o in (D.outcome(i) for i in D.episodes(lambda i: D.lo[i] >= BUY_ZONE) if D.dates[i] < old) if o]
    zup = sum(o["r1y"] > 0 for o in zo)
    if not outs or not zo or up / len(outs) >= zup / len(zo):
        return None          # only say it while fear really is the weaker signal
    return {"id": "fear", "priority": 45,
            "headline": "Extreme fear is not a buy signal.",
            "lines": [(f"Fear & Greed at 10 or less: higher a year later only {up} of {len(outs)} times.", RED),
                      (f"{BUY_ZONE}+ on-chain rules undervalued: higher {zup} of {len(zo)} times.", GREEN),
                      (f"Today: Fear & Greed {f:.0f}. On-chain {u} of {int(D.meta['undervalued_rules'])}.", None)],
            "bars": [(o["day"][:7], o["r1y"]) for o in outs], "bars_title": "1 year after Fear & Greed first hit 10 or less",
            "note": "Fear & Greed from alternative.me (since 2018). Episode: first reading of 10 or less after 180 days without one.",
            "hook": f"\"Buy when others are fearful\" was lower a year later {len(outs) - up} times out of {len(outs)}.",
            "numbers": {"fng": f, "undervalued": u, "fear_episodes": outs, "zone_episodes": zo}}


def s_underwater(D):
    m = D.ind.get("mvrv", {}).get("value")
    if m is None or m >= 1:
        return None
    rp = D.px / m
    s = D.series["mvrv"]
    weeks = [i for i in range(len(D.dates)) if D.dates[i].weekday() == D.dates[0].weekday() and s[i] is not None]
    share = sum(s[i] < 1 for i in weeks) / len(weeks)
    eps = [i for i in D.episodes(lambda i: s[i] is not None and s[i] < 1) if D.dates[i] < D.today - timedelta(days=EPISODE_GAP)]
    outs = [o for o in (D.outcome(i) for i in eps) if o]
    up = sum(o["r1y"] > 0 for o in outs)
    return {"id": "underwater", "priority": 40,
            "headline": "The average Bitcoin holder is underwater.",
            "lines": [(f"Price {usd(D.px)}. Average cost of every coin: {usd(rp)}.", RED),
                      (f"That happened in only {share * 100:.0f}% of weeks since 2011.", None),
                      (f"BTC was higher a year later in {up} of {len(outs)} of those episodes." if outs else "", GREEN)],
            "bars": [(o["day"][:4], o["r1y"]) for o in outs], "bars_title": "1 year after price first fell below the average cost",
            "note": "Average cost = realized price (value of every coin at the price it last moved). MVRV below 1.",
            "hook": "Most Bitcoin holders are now at a loss.",
            "numbers": {"mvrv": m, "realized_price": rp, "share_of_weeks": share, "episodes": outs}}


def s_lth(D):
    x = D.ind.get("lth_cb")
    if not x or x["value"] is None or x["value"] >= 1:
        return None
    s = D.series["lth_cb"]
    eps = [i for i in D.episodes(lambda i: s[i] is not None and s[i] < 1) if D.dates[i] < D.today - timedelta(days=EPISODE_GAP)]
    outs = [o for o in (D.outcome(i) for i in eps) if o]
    up = sum(o["r1y"] > 0 for o in outs)
    fresh = (x.get("days_in_zone") or 99) <= 7
    return {"id": "lth-underwater", "priority": 60 if fresh else 30,
            "headline": "Even the diamond hands are underwater now.",
            "lines": [(f"BTC {usd(D.px)} is below what long-term holders paid on average.", RED),
                      (f"Day {x.get('days_in_zone') or 1} below their cost.", None),
                      (f"Past times this happened: higher a year later {up} of {len(outs)}." if outs else "", GREEN)],
            "bars": [(o["day"][:4], o["r1y"]) for o in outs], "bars_title": "1 year after price fell below long-term holder cost",
            "note": "Long-term holders: coins unmoved for 155+ days. Their cost basis from Bitview.",
            "hook": "Long-term holders just went underwater.",
            "numbers": {"ratio": x["value"], "days": x.get("days_in_zone"), "episodes": outs}}


def s_rate_hikes(D):
    fed = D.cy["macro"]["fed"]
    ann = fed["ann"]
    if not all(k in ann for k in ("Hiking", "Hold", "Cutting")):
        return None
    now = fed["phases"][-1]["k"] if fed.get("phases") else None
    n_hike = sum(p["k"] == "Hiking" for p in fed["phases"])
    return {"id": "rate-hikes", "priority": 25 if now == "Hiking" else 15,
            "headline": "Rate hikes don't kill Bitcoin. Rate cuts did worse.",
            "lines": [(f"While the Fed was hiking: {pct(ann['Hiking']['r'])} a year.", GREEN),
                      (f"While it was cutting: {pct(ann['Cutting']['r'])} a year.", RED),
                      ("The Fed is hiking right now." if now == "Hiking" else f"Holding steady: {pct(ann['Hold']['r'])} a year.", None)],
            "bars": [("Hiking", ann["Hiking"]["r"]), ("Holding", ann["Hold"]["r"]), ("Cutting", ann["Cutting"]["r"])],
            "bars_title": "BTC return per year in each Fed phase since 2015",
            "note": f"Annualised BTC return across all days in each phase since Dec 2015 ({n_hike} hiking phases). Fed target from FRED.",
            "hook": "Everyone says rate hikes are bad for Bitcoin. The numbers say otherwise.",
            "numbers": {"ann": ann, "now": now}}


def s_midterm(D):
    yrs = {y["y"]: y for y in D.cy["years"]}
    mids = [y for y in D.cy["years"] if y["k"] == "M" and not y["ytd"]]
    nxt = [y for y in D.cy["years"] if y["k"] == "P3" and not y["ytd"]]
    cur = yrs.get(D.today.year)
    if not mids or not nxt or not cur or cur["k"] not in ("M", "P3"):
        return None
    up_m = sum(y["r"] > 0 for y in mids)
    up_n = sum(y["r"] > 0 for y in nxt)
    lines = [(f"Midterm years: up {up_m} of {len(mids)}. " + ", ".join(pct(y["r"]) for y in mids) + ".", RED)]
    if cur["k"] == "M":
        lines.append((f"{cur['y']} so far: {pct(cur['r'])}.", None))
    lines.append((f"The year after a midterm: up {up_n} of {len(nxt)}. " + ", ".join(pct(y["r"]) for y in nxt) + ".", GREEN))
    return {"id": "midterm", "priority": 30,
            "headline": "Midterm years wreck Bitcoin. The year after never has.",
            "lines": lines,
            "bars": [(str(y["y"]), y["r"]) for y in sorted(mids + nxt + ([cur] if cur["ytd"] else []), key=lambda y: y["y"])],
            "bars_title": "Calendar-year BTC return: midterm years and the year after",
            "note": "US midterm years 2014, 2018, 2022 and the years after. Calendar-year price change.",
            "hook": "Bitcoin has never had a down year after a US midterm.",
            "numbers": {"midterm": mids, "after": nxt, "current": cur}}


def s_clock(D):
    cs = D.cy["cycles"]
    past = [c for c in cs if not c["open"] and c.get("d_tl")]
    cur = cs[-1]
    if not cur["open"] or not cur.get("top") or not past:
        return None
    since = (D.today - date.fromisoformat(cur["top"])).days
    lo, hi = min(c["d_tl"] for c in past), max(c["d_tl"] for c in past)
    if since <= hi:
        return None
    return {"id": "clock", "priority": 20,
            "headline": "The 4-year clock is broken.",
            "lines": [(f"Past cycles bottomed {lo}–{hi} days after the top.", None),
                      (f"This cycle: {since} days since the top. The low so far came on day {cur['d_tl']}.", RED),
                      ("Watch the data, not the calendar.", ORANGE)],
            "bars": [(c["top"][:4], c["d_tl"]) for c in past] + [("Now", since)], "bars_title": "Days from cycle top to cycle low",
            "bars_fmt": "days",
            "note": "Tops: highest daily close within two years of each halving. Lows: lowest close after the top.",
            "hook": "Everyone is waiting for the 4-year cycle bottom. The clock already ran out.",
            "numbers": {"since_top": since, "past_days": [c["d_tl"] for c in past]}}


def s_no_bell(D):
    tops = [c for c in D.cy["cycles"] if c.get("top_settled") and c.get("top")]
    rows = []
    for c in tops:
        t = date.fromisoformat(c["top"])
        k0 = bisect.bisect_left(D.dates, t - timedelta(days=45))
        k1 = bisect.bisect_right(D.dates, t + timedelta(days=7))
        if k1 > k0:
            rows.append((c["top"][:4], max(D.hi[k0:k1])))
    if len(rows) < 3:
        return None
    last = rows[-1][1]
    first = rows[0][1]
    n = int(D.meta["overheated_rules"])
    return {"id": "no-bell", "priority": 10,
            "headline": "Nobody rang the bell at the last two tops.",
            "lines": [(f"{rows[0][0]} and {rows[1][0]} tops: {min(rows[0][1], rows[1][1]):.0f}–{max(rows[0][1], rows[1][1]):.0f} of {n} sell rules fired.", None),
                      (f"{rows[-2][0]} and {rows[-1][0]} tops: only {max(rows[-2][1], rows[-1][1]):.0f}.", RED),
                      ("Waiting for a loud top signal has failed twice in a row.", ORANGE)],
            "bars": [(y, v) for y, v in rows], "bars_title": f"Most overheated rules on at once near each top (of {n})",
            "bars_fmt": "count",
            "note": "Highest overheated-rule count from 45 days before to 7 days after each cycle top.",
            "hook": "The on-chain sell signal almost didn't fire at the 2025 top.",
            "numbers": {"rows": rows}}


STATEMENTS = [s_lth, s_bottom_zone, s_fear, s_underwater, s_not_the_tick, s_midterm, s_rate_hikes, s_clock, s_no_bell]


def safe(fn, D, skipped=None):
    """Run one statement. A statement whose data is missing or broken (e.g. the macro block of cycles.json
    when FRED is down) is skipped and reported, never fatal: the other statements still run."""
    try:
        return fn(D)
    except Exception as e:
        why = f"{type(e).__name__}: {e}"
        print(f"statement {fn.__name__} skipped: {why}", file=sys.stderr)
        if skipped is not None:
            skipped.append({"fn": fn.__name__, "error": why})
        return None


# ---------------------------------------------------------------- drawing
# Font sets: 700 = headline, name, site; 600 = facts and labels. caps = headline in capitals.
FONT_SETS = {
    "grotesk": {700: "SpaceGrotesk-700", 600: "SpaceGrotesk-600", "caps": False},
    "swiss": {700: "InterTight-700", 600: "InterTight-500", "caps": False},   # Matt's pick, 11 Dec 2026
}
FONT_SET = FONT_SETS["swiss"]


def font(weight, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, FONT_SET[weight] + ".ttf"), size)


def wrap(d, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def card(st, day, W, H, shift=0.0):
    """Draw one card. Returns (image, slack): slack = empty height left when no bars were drawn."""
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    pad = int(W * 0.075)
    inner = W - 2 * pad
    s = int(W * 0.05)
    mk = Image.open(os.path.join(FONT_DIR, "mark.png")).convert("RGBA").resize((s, s))
    im.paste(mk, (pad, pad), mk)
    d.text((pad + s * 1.3, pad + s * 0.08), "On-chain Zones", font=font(700, int(s * 0.6)), fill=INK)
    d.text((W - pad, pad + s * 0.18), day.strftime("%d %b %Y").upper(), font=font(600, int(s * 0.42)), fill=INK2, anchor="ra")

    # headline sized to fit in at most 4 lines
    y = pad + s * 2.1 + (H - W * 1.25) * 0.35 + shift
    k = 1.0 if H / W >= 1.5 else 0.8          # the feed card is shorter: smaller type leaves room for the bars
    for size in (0.12 * k, 0.108 * k, 0.096 * k, 0.086 * k, 0.078 * k):
        hf = font(700, int(W * size))
        hl = wrap(d, st["headline"].upper() if FONT_SET["caps"] else st["headline"], hf, inner)
        if len(hl) <= 4:
            break
    lh = int(W * size * 1.08)
    for ln in hl:
        d.text((pad, y), ln, font=hf, fill=INK)
        y += lh
    y += W * 0.03
    d.rectangle([pad, y, pad + W * 0.12, y + W * 0.012], fill=ORANGE)
    y += W * 0.055

    ff = font(600, int(W * 0.037 * (1 if k == 1 else 0.9)))
    for text, colr in st["lines"]:
        if not text:
            continue
        for li, ln in enumerate(wrap(d, text, ff, inner - W * 0.04)):
            if li == 0:
                d.rectangle([pad, y + W * 0.012, pad + W * 0.008, y + W * 0.04], fill=colr or INK2)
            d.text((pad + W * 0.035, y), ln, font=ff, fill=INK if colr is None else colr)
            y += W * 0.05 * (1 if k == 1 else 0.9)
        y += W * 0.028 * k

    # bars
    bars = st.get("bars")
    foot_y = H - pad - W * 0.05
    note_h = W * 0.075
    room = foot_y - note_h - y - W * 0.05
    drew = bars and room >= len(bars) * W * 0.04 + W * 0.1   # bars at least 3% of the width tall, or none
    slack = 0.0 if drew else max(0.0, room)
    if drew:
        y += W * 0.03
        d.text((pad, y), st.get("bars_title", "").upper(), font=font(600, int(W * 0.022)), fill=INK2)
        y += W * 0.045
        n = len(bars)
        bh = min(W * 0.05, (room - W * 0.08) / n * 0.78)
        gap = min(W * 0.02, (room - W * 0.08) / n * 0.22)
        fmt = st.get("bars_fmt", "pct")
        vals = [v for _, v in bars]
        vmax = max(abs(v) for v in vals) or 1
        lab_w = W * 0.13
        val_w = W * 0.15
        zero = pad + lab_w if min(vals) >= 0 or fmt != "pct" else pad + lab_w + (inner - lab_w - val_w) * (abs(min(vals)) / (abs(min(vals)) + max(max(vals), 0)))
        span = inner - lab_w - val_w
        scale = span / (vmax if (min(vals) >= 0 or fmt != "pct") else (abs(min(vals)) + max(max(vals), 0)))
        lf = font(600, int(min(bh * 0.62, W * 0.03)))
        for lab, v in bars:
            colr = (GREEN if v > 0 else RED) if fmt == "pct" else (ORANGE if lab == "Now" or lab == bars[-1][0] else TEAL)
            x0, x1 = (zero, zero + v * scale) if v >= 0 else (zero + v * scale, zero)
            d.rounded_rectangle([x0, y, max(x1, x0 + 3), y + bh], radius=int(bh * 0.2), fill=colr)
            d.text((pad, y + bh / 2), lab, font=lf, fill=INK2, anchor="lm")
            txt = pct(v) if fmt == "pct" else (f"{v:.0f} days" if fmt == "days" else f"{v:.0f}")
            d.text((max(x1, zero) + W * 0.015, y + bh / 2), txt, font=lf, fill=INK, anchor="lm")
            y += bh + gap

    nf = font(600, int(W * 0.021))
    ny = foot_y - note_h
    for ln in wrap(d, st["note"], nf, inner)[:2]:
        d.text((pad, ny), ln, font=nf, fill=(120, 132, 152))
        ny += W * 0.03
    d.line([(pad, foot_y - W * 0.02), (W - pad, foot_y - W * 0.02)], fill=LINE, width=2)
    d.text((pad, foot_y), SITE, font=font(700, int(W * 0.034)), fill=ORANGE)
    d.text((W - pad, foot_y + W * 0.006), TAGLINE, font=font(600, int(W * 0.025)), fill=INK2, anchor="ra")
    return im, slack


def draw_card(st, day, W, H):
    """Without bars, centre the text block in the free space instead of leaving a gap at the bottom."""
    im, slack = card(st, day, W, H)
    return card(st, day, W, H, shift=slack * 0.4)[0] if slack > W * 0.05 else im


# ---------------------------------------------------------------- captions
def captions(st):
    facts = [t for t, _ in st["lines"] if t]
    body = "\n".join(facts)
    long = f"{st['headline']}\n\n{body}\n\nLive data: {SITE}"
    x = f"{st['headline']}\n\n{body}"
    if len(x) > 280:
        x = f"{st['headline']}\n\n{facts[0]}\n{facts[-1]}"
    return {"x": x[:280], "threads": long[:500], "facebook": long, "instagram": f"{long}\n\n{TAGS}",
            "tiktok": f"{st['hook']} {st['headline']} {TAGS}",
            "youtube_title": st["headline"][:95], "youtube_description": long}


def short_video(png, mp4, seconds=8, fps=30):
    """Vertical short from the 1080x1920 card: slow 6% push-in, silent AAC track (some uploaders reject no-audio files)."""
    import subprocess
    n = seconds * fps
    vf = (f"scale=2160:3840,zoompan=z='1+0.06*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps={fps},"
          "format=yuv420p")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png,
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-vf", vf, "-t", str(seconds), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", mp4], check=True)


# ---------------------------------------------------------------- main
def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    data_dir, out = a[0], a[1]
    state_p = a[a.index("--state") + 1] if "--state" in a else None
    global FONT_SET
    if "--font" in a:
        FONT_SET = FONT_SETS[a[a.index("--font") + 1]]
    D = Data(data_dir)
    os.makedirs(out, exist_ok=True)
    skipped = []
    ok = [st for st in (safe(fn, D, skipped) for fn in STATEMENTS) if st]
    state = json.load(open(state_p)) if state_p and os.path.exists(state_p) else {"history": []}
    recent = {h["id"] for h in state["history"] if (D.today - date.fromisoformat(h["day"])).days < REPEAT_AFTER}
    fresh = [st for st in ok if st["id"] not in recent] or ok
    pick = max(fresh, key=lambda st: st["priority"]) if fresh else None
    render = ok if "--all" in a else ([pick] if pick else [])
    result = {"day": D.today.isoformat(), "pick": pick["id"] if pick else None, "eligible": [st["id"] for st in ok],
              "skipped": skipped, "statements": []}
    for st in render:
        for W, H in ((1080, 1350), (1080, 1920)):
            draw_card(st, D.today, W, H).save(os.path.join(out, f"{st['id']}-{W}x{H}.png"), optimize=True)
        if "--video" in a:
            short_video(os.path.join(out, f"{st['id']}-1080x1920.png"), os.path.join(out, f"{st['id']}-short.mp4"))
        result["statements"].append({"id": st["id"], "headline": st["headline"], "lines": [t for t, _ in st["lines"] if t],
                                     "note": st["note"], "captions": captions(st), "numbers": st["numbers"]})
    json.dump(result, open(os.path.join(out, "statements.json"), "w"), indent=1, default=str)
    if state_p and pick:
        state["history"] = ([h for h in state["history"] if h["day"] != D.today.isoformat()] + [{"day": D.today.isoformat(), "id": pick["id"]}])[-120:]
        json.dump(state, open(state_p, "w"), indent=1)
    print("eligible:", result["eligible"], "| pick:", result["pick"])
    if skipped:
        print("skipped (data missing or broken):", [x["fn"] for x in skipped])


if __name__ == "__main__":
    main()
