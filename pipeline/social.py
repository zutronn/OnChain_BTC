"""Daily social content for On-chain Zones.

python pipeline/social.py INDICATORS_JSON HISTORY_CSV OUT_DIR [--video]

Writes to OUT_DIR:
  reading-1080x1350.png   feed image (X, Threads, Facebook, Instagram feed)
  reading-1080x1920.png   vertical still (Stories)
  reading-1080x1920.mp4   10 s vertical video (YouTube Shorts, TikTok, Reels)  [--video]
  captions.json           one caption per platform, plus the facts used

Statistics only: no buy/sell instruction. No disclaimer on cards or captions (Matt, 11 Dec 2026); the website keeps it.
"""
import json, math, os, subprocess, sys, tempfile
from datetime import date
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")
NAVY, SURF, LINE = (11, 18, 32), (17, 26, 44), (31, 42, 64)
INK, INK2 = (244, 246, 250), (169, 179, 196)
ORANGE, GREEN, RED, YELLOW, TEAL = (247, 147, 26), (31, 184, 86), (220, 38, 38), (234, 179, 8), (79, 195, 184)
sys.path.insert(0, HERE)
from message import BUY_LEVELS, SELL_LEVELS   # one source for the thresholds: the site, Telegram and these cards agree
BUY = list(zip([k for k, _ in BUY_LEVELS], ["Watch", "Buy zone", "Strong buy zone"]))
SELL = list(zip([k for k, _ in SELL_LEVELS], ["Watch", "Sell zone", "Strong sell zone"]))
TAGLINE = "31 on-chain indicators. One reading."
SITE = "onchainzones.com"


def font(weight, size):
    # Inter Tight for every card (Matt, 11 Dec 2026): 700 for headings and numbers, 500 for the rest
    for name in (f"InterTight-{700 if weight >= 700 else 500}.ttf", f"SpaceGrotesk-{weight}.ttf"):
        p = os.path.join(FONT_DIR, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if weight >= 600 else "DejaVuSans.ttf", size)


def level(n, levels):
    lv = 0
    for i, (k, _) in enumerate(levels):
        if n >= k:
            lv = i + 1
    return lv, (levels[lv - 1][1] if lv else "No signal")


def last_time(counts, at_least, before):
    """Most recent day before `before` (excluding the current run) with count >= at_least."""
    s = counts[counts.index < before]
    on = s[s >= at_least]
    if on.empty:
        return None
    # start of the current run, so "last time" means the previous episode
    run_start = before
    tail = s[::-1]
    for d, v in tail.items():
        if v >= at_least:
            run_start = d
        else:
            break
    prev = on[on.index < run_start - pd.Timedelta(days=30)]
    return prev.index[-1] if len(prev) else None


def facts(ind, hist):
    m = ind["meta"]
    day = pd.Timestamp(m["as_of_day"])
    lo, hi = m["undervalued_on"], m["overheated_on"]
    lo_n, hi_n = m["undervalued_rules"], m["overheated_rules"]
    lv_lo, name_lo = level(lo, BUY)
    lv_hi, name_hi = level(hi, SELL)
    zone = name_lo if lv_lo >= lv_hi and lv_lo else (name_hi if lv_hi else "No signal")
    side = "lo" if lv_lo and lv_lo >= lv_hi else ("hi" if lv_hi else None)
    f = dict(day=m["as_of_day"], price=round(m["price"]), lo=lo, lo_n=lo_n, hi=hi, hi_n=hi_n,
             zone=zone, side=side, level=max(lv_lo, lv_hi))
    p = hist["price"]
    if side:
        cnt = hist["undervalued_count" if side == "lo" else "overheated_count"]
        n = lo if side == "lo" else hi
        prev = last_time(cnt, n, day)
        if prev is not None:
            fwd = p[prev: prev + pd.Timedelta(days=365)]
            f["prev"] = dict(date=prev.strftime("%Y-%m-%d"), price=round(float(p[prev])),
                             ret_1y=round(float(fwd.iloc[-1] / p[prev] - 1), 3) if (day - prev).days > 365 else None,
                             low_1y=round(float(fwd.min() / p[prev] - 1), 3))
    return f


def card(f, hist, W, H, progress=1.0, chart_reveal=1.0):
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    pad = int(W * 0.07)
    # header: logo mark + name
    s = int(W * 0.055)
    x0, y0 = pad, pad
    mk = Image.open(os.path.join(FONT_DIR, "mark.png")).convert("RGBA").resize((int(s), int(s)))
    im.paste(mk, (int(x0), int(y0)), mk)
    d.text((x0 + s * 1.35, y0 + s * 0.05), "On-chain Zones", font=font(700, int(s * 0.62)), fill=INK)
    d.text((W - pad, y0 + s * 0.15), date.fromisoformat(f["day"]).strftime("%d %b %Y"), font=font(600, int(s * 0.42)), fill=INK2, anchor="ra")

    y = y0 + s * 1.9
    d.text((pad, y), "BITCOIN ON-CHAIN READING", font=font(600, int(W * 0.03)), fill=INK2)
    y += W * 0.06
    lo = round(f["lo"] * progress)
    hi = round(f["hi"] * progress)
    big = font(700, int(W * 0.16))
    col_w = (W - 2 * pad) / 2
    for i, (n, tot, label, colr, levels) in enumerate([(lo, f["lo_n"], "Undervalued rules", GREEN, BUY), (hi, f["hi_n"], "Overheated rules", ORANGE, SELL)]):
        cx = pad + i * col_w
        d.text((cx, y), f"{n}", font=big, fill=INK)
        nw = d.textlength(f"{n}", font=big)
        d.text((cx + nw + 8, y + W * 0.085), f"/ {tot}", font=font(600, int(W * 0.045)), fill=INK2)
        d.text((cx, y + W * 0.19), label, font=font(600, int(W * 0.033)), fill=INK2)
        lv, _ = level(n, levels)
        for k in range(3):
            bx = cx + k * W * 0.075
            d.rounded_rectangle([bx, y + W * 0.245, bx + W * 0.06, y + W * 0.262], radius=4,
                                fill=(colr if k < lv else LINE) if not (k == 0 and lv == 1 and levels is BUY) else YELLOW)
    y += W * 0.32
    # zone pill
    if f["side"] and progress >= 1:
        colr = GREEN if f["side"] == "lo" else RED
        txt = f["zone"].upper() + " NOW"
        fz = font(700, int(W * 0.04))
        tw = d.textlength(txt, font=fz)
        tri = W * 0.03
        d.rounded_rectangle([pad, y, pad + tw + tri + W * 0.08, y + W * 0.075], radius=int(W * 0.04), fill=colr)
        tc = NAVY if f["side"] == "lo" else INK
        tx, ty = pad + W * 0.03, y + W * 0.0375
        if f["side"] == "lo":
            d.polygon([(tx, ty - tri * .4), (tx + tri, ty - tri * .4), (tx + tri / 2, ty + tri * .45)], fill=tc)
        else:
            d.polygon([(tx, ty + tri * .4), (tx + tri, ty + tri * .4), (tx + tri / 2, ty - tri * .45)], fill=tc)
        d.text((tx + tri + W * 0.02, y + W * 0.016), txt, font=fz, fill=tc)
    d.text((W - pad, y + W * 0.012), f"BTC ${f['price']:,}", font=font(700, int(W * 0.045)), fill=INK, anchor="ra")
    y += W * 0.12

    # chart: last 4 years, price (log) top, counts mirrored bottom
    ch_h = H - y - pad - W * 0.16
    if ch_h > W * 0.3:
        x1, x2 = pad, W - pad
        hs = hist[hist.index >= hist.index[-1] - pd.Timedelta(days=1461)]
        n = len(hs)
        upto = max(2, int(n * chart_reveal))
        pr = hs["price"].clip(lower=1)
        lp = pr.apply(math.log)
        top_h = ch_h * 0.44
        def px(i): return x1 + (x2 - x1) * i / (n - 1)
        def py(v): return y + top_h - (v - lp.min()) / (lp.max() - lp.min()) * top_h
        pts = [(px(i), py(v)) for i, v in enumerate(lp.values[:upto])]
        d.line(pts, fill=INK, width=max(2, W // 360), joint="curve")
        base = y + top_h + ch_h * 0.12
        unit = ch_h * 0.42 / 28
        d.line([(x1, base), (x2, base)], fill=LINE, width=2)
        d.line([(x1, base - SELL[1][0] * unit), (x2, base - SELL[1][0] * unit)], fill=(120, 70, 20), width=1)
        d.line([(x1, base + BUY[1][0] * unit), (x2, base + BUY[1][0] * unit)], fill=(20, 100, 60), width=1)
        hv = hs["overheated_count"].values[:upto]
        lv_ = hs["undervalued_count"].values[:upto]
        d.line([(px(i), base - v * unit) for i, v in enumerate(hv)], fill=ORANGE, width=max(2, W // 400))
        d.line([(px(i), base + v * unit) for i, v in enumerate(lv_)], fill=TEAL, width=max(2, W // 400))
        if chart_reveal >= 1:
            fx = font(600, int(W * 0.024))
            d.text((x1, y + ch_h + 6), str(hs.index[0].year), font=fx, fill=INK2)
            d.text((x2, y + ch_h + 6), "now", font=fx, fill=INK2, anchor="ra")
            d.text((x2, base - SELL[1][0] * unit - 4), f"sell {SELL[1][0]}+", font=fx, fill=ORANGE, anchor="rb")
            d.text((x2, base + BUY[1][0] * unit + 4), f"buy {BUY[1][0]}+", font=fx, fill=TEAL, anchor="ra")
            d.ellipse([px(n - 1) - 7, py(lp.values[-1]) - 7, px(n - 1) + 7, py(lp.values[-1]) + 7], fill=GREEN if f["side"] == "lo" else ORANGE)
    # footer
    fy = H - pad - W * 0.05
    d.text((pad, fy), SITE, font=font(700, int(W * 0.036)), fill=ORANGE)
    d.text((W - pad, fy + W * 0.008), TAGLINE, font=font(600, int(W * 0.026)), fill=INK2, anchor="ra")
    return im


def captions(f):
    zone = f["zone"]
    head = f"Bitcoin on-chain reading, {date.fromisoformat(f['day']).strftime('%d %b %Y')}"
    line = f"Undervalued: {f['lo']}/{f['lo_n']} rules · Overheated: {f['hi']}/{f['hi_n']} rules · BTC ${f['price']:,}"
    z = f"Zone: {zone}." if f["side"] else "No zone signal today."
    hist_line = ""
    pv = f.get("prev")
    if pv:
        hist_line = f"Last time this many rules agreed: {pv['date']} at ${pv['price']:,}"
        if pv.get("ret_1y") is not None:
            hist_line += f"; one year later {pv['ret_1y']:+.0%}"
        hist_line += "."
    body = "\n".join(x for x in [line, z, hist_line] if x)
    tags = "#Bitcoin #BTC #OnChain #Crypto"
    short = f"{head}\n{line}\n{z}"
    return {
        "x": f"{head}\n\n{body}\n\n31 indicators, one reading: {SITE}",
        "threads": f"{head}\n\n{body}",
        "facebook": f"{head}\n\n{body}\n\n31 top on-chain indicators, one reading: https://{SITE}\n{tags}",
        "instagram": f"{head}\n\n{body}\n\nLink in bio: 31 indicators, one reading.\n{tags}",
        "youtube_title": f"Bitcoin on-chain reading {date.fromisoformat(f['day']).strftime('%d %b')}: {f['lo']}/{f['lo_n']} undervalued, {f['hi']}/{f['hi_n']} overheated #shorts",
        "youtube_description": f"{body}\n\nThe 31 indicators and their published lines: https://{SITE}",
        "tiktok": f"{short}\n{tags}",
    }


def video(f, hist, out, fps=30, sec=10):
    W, H = 1080, 1920
    tmp = tempfile.mkdtemp()
    n = fps * sec
    for i in range(n):
        t = i / fps
        prog = min(1, t / 2.0)                 # numbers count up over 2 s
        reveal = min(1, max(0, (t - 2.0) / 3.0))  # chart draws from 2 s to 5 s
        card(f, hist, W, H, progress=prog, chart_reveal=max(reveal, 0.001)).save(os.path.join(tmp, f"f{i:04d}.png"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(tmp, "f%04d.png"),
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out], check=True)


def main():
    ind = json.load(open(sys.argv[1]))
    hist = pd.read_csv(sys.argv[2], index_col=0, parse_dates=True)
    hist = hist[["price", "undervalued_count", "overheated_count"]].dropna()
    out = sys.argv[3]
    os.makedirs(out, exist_ok=True)
    # make sure today's live reading is the last point
    day = pd.Timestamp(ind["meta"]["as_of_day"])
    m = ind["meta"]
    hist.loc[day] = [m["price"], m["undervalued_on"], m["overheated_on"]]
    hist = hist.sort_index()
    f = facts(ind, hist)
    card(f, hist, 1080, 1350).save(os.path.join(out, "reading-1080x1350.png"))
    card(f, hist, 1080, 1920).save(os.path.join(out, "reading-1080x1920.png"))
    if "--video" in sys.argv:
        video(f, hist, os.path.join(out, "reading-1080x1920.mp4"))
    json.dump(dict(facts=f, captions=captions(f)), open(os.path.join(out, "captions.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(f))


if __name__ == "__main__":
    main()
