"""Extra post templates that rotate with the bold statements (Matt, 16 Dec 2026).

python pipeline/posts.py DATA_DIR OUT_DIR --kind signal|chart [--video]

signal  The on-chain signal in one word: STRONG BUY / BUY (or SELL / STRONG SELL), big, with the rule count,
        the history behind it and the price. Only when a BUY or SELL zone is on (Watch is not posted).
chart   BTC price (log) since 2017 with every day of 15+ bottom rules shaded green, so people see the zones work.

Writes <kind>-1080x1350.png (feed), <kind>-1080x1920.png (vertical, story-safe), story-1.png (vertical + NEW POST),
<kind>-short.mp4 (with --video) and post.json {id, kind, headline, lines, note, captions, numbers}.
Exit code 3 and post.json {"id": null, "why": ...} when the template's condition does not hold today.
Same rules as bold.py: every number from the data branch, no disclaimer, no price or date promises.
"""
import json, math, os, sys, bisect
from datetime import date, timedelta
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bold
from bold import NAVY, SURF, LINE, INK, INK2, ORANGE, GREEN, RED, SITE, TAGS, font, wrap, usd
from message import BUY_LEVELS, SELL_LEVELS

DARK_GREEN = (18, 58, 40)


def zone(on, levels):
    """('STRONG BUY', 18) style tuple for the highest level reached, or None. Watch does not count."""
    hit = [(at, lab) for at, lab in levels if on >= at and "Watch" not in lab]
    if not hit:
        return None
    at, lab = hit[-1]
    word = lab.split(" ", 1)[1].split(" zone")[0]          # "STRONG BUY" / "BUY" / "SELL" / "STRONG SELL"
    return word, at


def header(d, im, W, pad, y, day):
    s = int(W * 0.05)
    mk = Image.open(os.path.join(bold.FONT_DIR, "mark.png")).convert("RGBA").resize((s, s))
    im.paste(mk, (pad, y), mk)
    d.text((pad + s * 1.3, y + s * 0.08), "On-chain Zones", font=font(700, int(s * 0.6)), fill=INK)
    d.text((W - pad, y + s * 0.18), day.strftime("%d %b %Y").upper(), font=font(600, int(s * 0.42)), fill=INK2, anchor="ra")
    return y + s


def footer(d, W, pad, y):
    d.line([(pad, y), (W - pad, y)], fill=LINE, width=2)
    d.text((pad, y + 22), SITE, font=font(700, int(W * 0.034)), fill=ORANGE)
    d.text((W - pad, y + 28), "31 on-chain indicators. One reading.", font=font(600, int(W * 0.024)), fill=INK2, anchor="ra")


def frame(W, H):
    """Canvas + the content box. Vertical cards keep Instagram's story-safe area (250-1670 px)."""
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    pad = int(W * 0.075)
    top, bottom = (250, 1670) if H >= 1900 else (pad, H - pad)
    return im, d, pad, top, bottom


# ---------------------------------------------------------------- signal
def signal_data(D):
    m = D.meta
    lo, L, hi, Hr = int(m["undervalued_on"]), int(m["undervalued_rules"]), int(m["overheated_on"]), int(m["overheated_rules"])
    b, s = zone(lo, BUY_LEVELS), zone(hi, SELL_LEVELS)
    if b and not s:
        word, at, on, of, side = b[0], b[1], lo, L, "buy"
    elif s and not b:
        word, at, on, of, side = s[0], s[1], hi, Hr, "sell"
    else:
        return None
    # history: first day of each episode at this threshold, price 1 year later
    cnt = D.lo if side == "buy" else D.hi
    eps = [i for i in D.episodes(lambda i: cnt[i] is not None and cnt[i] >= at) if D.dates[i] < D.today - timedelta(days=bold.EPISODE_GAP)]
    outs = [o for o in (D.outcome(i) for i in eps) if o]
    good = sum((o["r1y"] > 0) == (side == "buy") for o in outs)
    k = bisect.bisect_left(D.dates, D.today - timedelta(days=400))
    since = next((D.dates[i] for i in range(len(D.dates) - 1, k, -1) if cnt[i] is None or cnt[i] < at), None)
    days_on = (D.today - since).days if since else None
    colour = GREEN if side == "buy" else RED
    lines = [(f"{on} of {of} on-chain {'bottom' if side == 'buy' else 'top'} rules are on.", colour),
             (f"{at}+ = {word.lower()} zone." + (f" Day {days_on} in it." if days_on else ""), None)]
    if outs:
        lines.append(((f"Past {word.lower()} signals: BTC higher a year later {good} of {len(outs)} times." if side == "buy"
                       else f"Past {word.lower()} signals: BTC lower a year later {good} of {len(outs)} times."), ORANGE))
    lines.append((f"BTC {usd(D.px)}.", None))
    return {"id": f"signal-{side}", "kind": "signal", "word": word, "side": side, "colour": colour,
            "headline": f"On-chain signal: {word}.",
            "lines": lines, "note": f"Signal = {at}+ of the {of} {'undervalued' if side == 'buy' else 'overheated'} rules on the site. History: first day of each episode since 2011, price 365 days later.",
            "hook": f"{on} of {of} on-chain rules on.", "bars": [(o["day"][:4], o["r1y"]) for o in outs],
            "numbers": {"on": on, "of": of, "threshold": at, "days_in_zone": days_on, "episodes": outs, "price": D.px}}


def draw_signal(st, D, W, H):
    im, d, pad, top, bottom = frame(W, H)
    y = header(d, im, W, pad, top, D.today) + int(H * 0.04)
    d.text((pad, y), "BITCOIN ON-CHAIN SIGNAL", font=font(600, int(W * 0.03)), fill=INK2)
    y += int(W * 0.06)
    words = st["word"].split()
    big = font(700, int(W * (0.27 if len(words) == 1 else 0.2)))
    for wd in words:
        d.text((pad - 6, y), wd, font=big, fill=st["colour"])
        y += int(big.size * 0.98)
    y += int(W * 0.05)
    for text, c in st["lines"]:
        f = font(700 if c else 600, int(W * 0.04))
        for ln in wrap(d, text, f, W - 2 * pad):
            d.text((pad, y), ln, font=f, fill=c or INK)
            y += int(f.size * 1.25)
        y += int(W * 0.012)
    # little bar strip of past episodes if room
    bars = st.get("bars") or []
    room = bottom - 120 - y
    if bars and room > W * 0.22:
        y += int(W * 0.03)
        bh = min(room - W * 0.08, W * 0.28)
        d.text((pad, y), "1 year after each past signal", font=font(600, int(W * 0.026)), fill=INK2)
        y += int(W * 0.05)
        n = len(bars)
        gap = W * 0.02
        bw = (W - 2 * pad - gap * (n - 1)) / n
        mx = max(abs(v) for _, v in bars) or 1
        base_y = y + bh * 0.8
        for i, (lab, v) in enumerate(bars):
            x0 = pad + i * (bw + gap)
            h = abs(v) / mx * bh * 0.7
            c = GREEN if v > 0 else RED
            d.rounded_rectangle([x0, base_y - h if v > 0 else base_y, x0 + bw, base_y if v > 0 else base_y + h], radius=8, fill=c)
            d.text((x0 + bw / 2, base_y - h - 26 if v > 0 else base_y + h + 26), f"{v * 100:+.0f}%", font=font(700, int(W * 0.026)), fill=INK, anchor="mm")
            d.text((x0 + bw / 2, base_y + bh * 0.2 + 4), lab, font=font(600, int(W * 0.022)), fill=INK2, anchor="mm")
    footer(d, W, pad, bottom - 90)
    return im


# ---------------------------------------------------------------- chart
def chart_data(D, start_year=2017):
    i0 = bisect.bisect_left(D.dates, date(start_year, 1, 1))
    on_now = int(D.meta["undervalued_on"]) >= bold.BUY_ZONE
    # episodes = stretches separated by 180+ days without the condition (same rule as bold.py); the open one counts
    eps = [i for i in D.episodes(lambda i: D.lo[i] is not None and D.lo[i] >= bold.BUY_ZONE) if i >= i0]
    runs = len(eps) + (1 if on_now else 0)
    head = "Green = 15+ bottom rules on. We're in one now." if on_now else "Green = 15+ bottom rules on. Watch what price did next."
    return {"id": "chart-zones", "kind": "chart", "headline": head, "start": start_year,
            "lines": [(f"{runs} bottom zones since {start_year}." + (" This is number " + str(runs) + "." if on_now else ""), GREEN if on_now else None),
                      (f"BTC {usd(D.px)}. {int(D.meta['undervalued_on'])} of {int(D.meta['undervalued_rules'])} bottom rules on today.", None)],
            "note": "Daily BTC price, log scale. Shaded: days with 15+ of the undervalued rules on.",
            "hook": "Every green stretch on this chart was a Bitcoin bottom zone.",
            "numbers": {"stretches": runs, "on_now": on_now, "price": D.px}}


def draw_chart(st, D, W, H):
    im, d, pad, top, bottom = frame(W, H)
    y = header(d, im, W, pad, top, D.today) + int(H * 0.035)
    hf = font(700, int(W * (0.07 if H >= 1900 else 0.062)))
    for ln in wrap(d, st["headline"], hf, W - 2 * pad):
        d.text((pad, y), ln, font=hf, fill=INK)
        y += int(hf.size * 1.1)
    y += int(W * 0.02)
    for text, c in st["lines"]:
        f = font(600, int(W * 0.034))
        for ln in wrap(d, text, f, W - 2 * pad):
            d.text((pad, y), ln, font=f, fill=c or INK2)
            y += int(f.size * 1.3)
    ctop, cbot = y + int(W * 0.07), bottom - 170
    i0 = bisect.bisect_left(D.dates, date(st["start"], 1, 1))
    xs, ps, lo = D.dates[i0:], D.price[i0:], D.lo[i0:]
    l, r = pad, W - pad
    lp = [math.log(p) for p in ps]
    pmin, pmax = min(lp), max(lp)
    t0, t1 = xs[0].toordinal(), xs[-1].toordinal()
    X = lambda t: l + (t.toordinal() - t0) / (t1 - t0) * (r - l)
    Y = lambda v: cbot - (v - pmin) / (pmax - pmin) * (cbot - ctop)
    d.rounded_rectangle([l - 10, ctop - 30, r + 10, cbot + 60], radius=24, fill=SURF)
    for k in range(len(xs) - 1):
        if lo[k] is not None and lo[k] >= bold.BUY_ZONE:
            d.rectangle([X(xs[k]), ctop, X(xs[k + 1]) + 1, cbot], fill=DARK_GREEN)
    for p in (1e3, 1e4, 1e5):
        if pmin < math.log(p) < pmax:
            yy = Y(math.log(p))
            d.line([(l, yy), (r, yy)], fill=LINE, width=1)
            d.text((r - 8, yy - 6), usd(p), font=font(600, int(W * 0.02)), fill=INK2, anchor="rs")
    for yr in range(xs[0].year + 1, xs[-1].year + 1):
        x = X(date(yr, 1, 1))
        d.text((x, cbot + 30), str(yr)[2:] if W < 1000 else str(yr), font=font(600, int(W * 0.021)), fill=INK2, anchor="mm")
    d.line([(X(t), Y(v)) for t, v in zip(xs, lp)], fill=ORANGE, width=4, joint="curve")
    ex, ey = X(xs[-1]), Y(lp[-1])
    d.ellipse([ex - 9, ey - 9, ex + 9, ey + 9], fill=ORANGE)
    # "NOW" pill below the last point (green while the zone is on)
    f = font(700, int(W * 0.026))
    tag = f"NOW {usd(ps[-1])}"
    tw = d.textlength(tag, font=f)
    py = min(ey + 40, cbot - 30)
    c = GREEN if st["numbers"]["on_now"] else ORANGE
    d.rounded_rectangle([ex - tw - 40, py - 24, ex + 4, py + 24], radius=24, fill=c)
    d.text((ex - tw / 2 - 18, py), tag, font=f, fill=NAVY, anchor="mm")
    footer(d, W, pad, bottom - 90)
    return im


# ---------------------------------------------------------------- captions
def captions(st):
    facts = [t for t, _ in st["lines"] if t]
    body = "\n".join(facts)
    long = f"{st['headline']}\n\n{body}\n\nLive data: {SITE}"
    x = f"{st['headline']}\n\n{body}"
    if len(x) > 280:
        x = f"{st['headline']}\n\n{facts[0]}"
    return {"x": x[:280], "threads": long[:500], "facebook": long, "instagram": f"{long}\n\n{TAGS}",
            "tiktok": f"{st['hook']} {st['headline']} {TAGS}",
            "youtube_title": st["headline"][:95], "youtube_description": long}


def ribbon(im, text):
    d = ImageDraw.Draw(im)
    f = font(700, 30)
    w = d.textlength(text, font=f)
    y = 250 - 70
    pad = int(im.width * 0.075)
    d.rounded_rectangle([pad, y, pad + w + 44, y + 52], radius=26, fill=ORANGE)
    d.text((pad + 22, y + 26), text, font=f, fill=NAVY, anchor="lm")
    return im


def main():
    a = sys.argv[1:]
    if len(a) < 4 or "--kind" not in a:
        sys.exit(__doc__)
    D = bold.Data(a[0])
    out = a[1]
    kind = a[a.index("--kind") + 1]
    os.makedirs(out, exist_ok=True)
    st = signal_data(D) if kind == "signal" else chart_data(D) if kind == "chart" else sys.exit("unknown --kind")
    if not st:
        json.dump({"id": None, "kind": kind, "why": "no BUY/SELL zone on today"}, open(os.path.join(out, "post.json"), "w"))
        print("not today:", kind)
        sys.exit(3)
    draw = draw_signal if kind == "signal" else draw_chart
    for W, H in ((1080, 1350), (1080, 1920)):
        draw(st, D, W, H).save(os.path.join(out, f"{kind}-{W}x{H}.png"))
    ribbon(Image.open(os.path.join(out, f"{kind}-1080x1920.png")).convert("RGB"), "NEW POST").save(os.path.join(out, "story-1.png"))
    if "--video" in a:
        bold.short_video(os.path.join(out, f"{kind}-1080x1920.png"), os.path.join(out, f"{kind}-short.mp4"))
    res = {"id": st["id"], "kind": kind, "headline": st["headline"], "lines": [t for t, _ in st["lines"]],
           "note": st["note"], "captions": captions(st), "numbers": st["numbers"]}
    json.dump(res, open(os.path.join(out, "post.json"), "w"), indent=1, default=str)
    print(json.dumps({"id": res["id"], "headline": res["headline"]}))


if __name__ == "__main__":
    main()
