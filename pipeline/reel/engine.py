"""On-chain Zones indicator reel engine.

One command makes a 9:16 reel about ONE on-chain indicator from the site's own data:
its track record (every day it said "cheap" since 2012 -> Bitcoin a year later), what it measures,
the odds vs a random day, weekly buying vs buying only in its zone since 2018, how far price fell
after its first signal, and where it stands today. The angle (worked / mixed / broken) comes from
the numbers, never typed by hand.

usage:
  python3 pipeline/reel/engine.py --data DATA_DIR --indicator mvrv_z --out OUT_DIR
         [--look flow|chart] [--presenter none|photo] [--voice am_puck] [--speed 1.38] [--stills]

--look flow (default, 30 Dec 2026): moving diagrams that explain each point (flow.py). --look chart: the older
chart-per-scene look below. The presenter only exists in the chart look.

DATA_DIR = checkout of the repo's `data` branch (indicators.json, history.json).
Daily BTC close comes from the Coin Metrics community API (cached in OUT_DIR/../price_cache.csv).
Output: OUT_DIR/reel.mp4, cover.jpg, manifest.json (captions for X, Threads, Facebook, Instagram,
TikTok, YouTube), script.json, stats.json.
"""
import argparse, json, math, os, subprocess, sys, urllib.request, datetime as dt
import numpy as np, pandas as pd, cairocffi as cairo, soundfile as sf
from num2words import num2words

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from indicators_plain import PLAIN
import flow

W, H, FPS = 1080, 1920, 30
NAVY, SURF, LINE = (11, 18, 32), (17, 26, 44), (31, 42, 64)
INK, INK2 = (244, 246, 250), (169, 179, 196)
ORANGE, GREEN, RED = (247, 147, 26), (31, 184, 86), (229, 72, 77)
# "chart story" style (copied from a 2026-12 MDJ Daily reel, see README): colour-coded chapter pills,
# word-by-word top captions (said = white, next = grey, key word = orange box), weekly candles.
YELLOW, BLUE, GREY = (246, 192, 66), (86, 190, 240), (104, 114, 134)
UP, DN = (38, 166, 154), (239, 83, 80)
SITE, TG = "onchainzones.com", "t.me/onchainzones"
FOOT = "Coin Metrics daily close · weekly candles · log scale"
c01 = lambda c: tuple(x / 255 for x in c)
CACHE = os.path.expanduser("~/.cache/ocz-reel")

# ============================ data ============================
def daily_price(cache_csv):
    if os.path.exists(cache_csv) and (dt.datetime.now().timestamp() - os.path.getmtime(cache_csv)) < 6 * 3600:
        s = pd.read_csv(cache_csv, index_col=0, parse_dates=True).iloc[:, 0]; return s
    url = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=PriceUSD"
           "&frequency=1d&page_size=10000&start_time=2010-07-01")
    rows = json.load(urllib.request.urlopen(url, timeout=60))["data"]
    s = pd.Series({pd.Timestamp(r["time"][:10]): float(r["PriceUSD"]) for r in rows}).sort_index()
    s.to_csv(cache_csv); return s

def load(data_dir, cache_csv):
    I = json.load(open(os.path.join(data_dir, "indicators.json")))
    meta = I["meta"]
    p = daily_price(cache_csv)
    p[pd.Timestamp(meta["as_of_day"])] = float(meta["price"])
    idx = pd.date_range("2011-01-01", meta["as_of_day"])
    p = p.reindex(idx).ffill()
    lo_total = pd.Series(0, index=idx)
    zones = {}
    for x in I["indicators"]:
        if x.get("has_lo"):
            m = pd.Series(False, index=idx)
            for a, b in x["lo_iv"]: m[a:b] = True
            zones[x["key"]] = m; lo_total += m.astype(int)
    return I, meta, p, lo_total, zones

def episodes(mask, gap=60):
    eps = []
    for d in mask[mask].index:
        if eps and (d - eps[-1][1]).days <= gap: eps[-1][1] = d
        else: eps.append([d, d])
    return eps

def harm(xs): return len(xs) / sum(1 / x for x in xs)

def data_start(data_dir, key):
    try:
        h = json.load(open(os.path.join(data_dir, "history.json"))); ser = h["series"].get(key)
        for d, v in zip(h["dates"], ser or []):
            if v is not None: return max(2012, int(d[:4]) + (1 if d[5:7] > "06" else 0))
    except Exception: pass
    return 2012

def ind_history(data_dir, key, start_year):
    """Weekly values of the indicator itself and its buy line (constant or moving) for the 'what it measures' chart."""
    try:
        h = json.load(open(os.path.join(data_dir, "history.json"))); idx = pd.to_datetime(h["dates"])
        v = pd.Series(h["series"][key], index=idx, dtype=float)
        lo = (h.get("lines") or {}).get(key, {}).get("lo")
        lo = pd.Series(lo, index=idx, dtype=float) if lo else None
        v = v[f"{start_year}-01-01":].dropna()
        return (v, lo[v.index] if lo is not None else None) if len(v) > 20 else None
    except Exception: return None

def stats(key, I, meta, p, zones, start_year=2012):
    ind = next(x for x in I["indicators"] if x["key"] == key)
    z = zones[key]; last = p.index[-1]
    f1 = p.shift(-365) / p - 1
    have = f1.notna() & (p.index >= f"{start_year}-01-01")
    m = have & z
    N, K = int(m.sum()), int((f1[m] > 0).sum())
    first_day = z[z].index.min()
    st = dict(start_year=start_year, key=key, name=ind["indicator"], short=PLAIN[key]["short"], say=PLAIN[key]["say"],
              what=PLAIN[key]["what"], rule=ind["undervalued_rule"], family=ind["family"],
              score=ind.get("backtest_score"), N=N, K=K, hit=(K / N if K in (0, N) else min(.99, max(.01, K / N))) if N else None,  # never say 100% when some days lost
              med=float(f1[m].median()) if N else None, worst=float(f1[m].min()) if N else None,
              base=float((f1[have] > 0).mean()), base_med=float(f1[have].median()),
              first=str(first_day.date()) if first_day is not pd.NaT else None,
              value=ind["value"], zone=ind["zone"], since=ind["in_zone_since"] or None,
              line=ind.get("undervalued_line"), fmt=ind.get("fmt") or "0.00",
              price=float(p.iloc[-1]), asof=meta["as_of_day"])
    # streak / move while currently in zone
    if st["since"]:
        d0 = pd.Timestamp(st["since"]); st["days_in"] = (last - d0).days + 1
        st["move_in"] = float(p.iloc[-1] / p[d0] - 1); st["price_since"] = float(p[d0])
    # episodes since 2012 with a full year after
    eps = [(a, b) for a, b in episodes(z) if a >= pd.Timestamp(f"{start_year}-01-01")]
    rows = []
    for a, b in eps:
        w = p[a:a + pd.Timedelta(days=365)]
        rows.append(dict(start=str(a.date()), end=str(b.date()), px=float(p[a]),
                         drop=float(w.min() / p[a] - 1), low_day=str(w.idxmin().date()),
                         r365=float(p[a + pd.Timedelta(days=365)] / p[a] - 1) if a + pd.Timedelta(days=365) <= last else None))
    st["episodes"] = rows
    full = [r for r in rows if r["r365"] is not None]
    st["deepest"] = min(full, key=lambda r: r["drop"]) if full else None
    # weekly buying since 2018 vs zone-only weeks
    wk = [d for d in p["2018-01-01":].resample("W-MON").first().index if d in p.index]
    zw = [d for d in wk if z[d]]
    st["dca"] = dict(start="2018-01-01", weeks=len(wk), zone_weeks=len(zw),
                     all_cost=harm([p[d] for d in wk]), zone_cost=harm([p[d] for d in zw]) if len(zw) >= 4 else None)
    st["dca"]["all_ret"] = st["price"] / st["dca"]["all_cost"] - 1
    st["dca"]["zone_ret"] = st["price"] / st["dca"]["zone_cost"] - 1 if st["dca"]["zone_cost"] else None
    # verdict
    long_bad = st.get("days_in", 0) > 300 and st.get("move_in", 0) < -0.2
    if N >= 20 and st["hit"] >= 0.9 and not long_bad: st["verdict"] = "worked"
    elif N == 0 or st["hit"] < 0.65 or long_bad: st["verdict"] = "broken"
    else: st["verdict"] = "mixed"
    return st

# ============================ script ============================
def w(n): return num2words(int(round(n)))
def pct_w(x): return f"{w(abs(x) * 100)} percent"
def usd_w(x):
    if x >= 1000: return f"{w(round(x / 1000))} thousand dollars"
    return f"{w(x)} dollars"
def usd(x): return f"${x:,.0f}"
def pct(x, sign=True): return f"{x * 100:+.0f}%" if sign else f"{abs(x) * 100:.0f}%"
def fmt_val(v, f):
    d = len(f.split(".")[1]) if "." in f else 0
    return f"{v:,.{d}f}"
def nice_date(s): return pd.Timestamp(s).strftime("%b %-d, %Y")
def say_date(s):
    t = pd.Timestamp(s); return f"{t.strftime('%B')} {num2words(t.day, to='ordinal')}, {num2words(t.year, to='year')}"

def cap1(x): return x[:1].upper() + x[1:]
def val_say(v):
    neg = v.startswith("-"); v = v.lstrip("-").replace(",", "")
    if "." in v:
        a, b = v.split("."); out = f"{num2words(int(a))} point " + " ".join(num2words(int(c)) for c in b)
    else: out = num2words(int(v))
    return ("minus " if neg else "") + out

def plain(s): return s.replace("*", "")

def script(st):
    """Scenes. say[] = what the voice reads (numbers as words); cap[] = the on-screen line for each sentence,
    *starred* words get the orange highlight box. tag = chapter pill, take = bottom takeaway pill."""
    S, short, say = [], st["short"], st["say"]
    sy, syw = st["start_year"], num2words(st["start_year"], to="year")
    v = st["verdict"]
    # 1 hook: the number is on screen from frame 1
    if v == "broken" and st.get("days_in", 0) > 300:
        S.append(dict(kind="hook", stat=f"{st['days_in']} days", stat_col=RED,
                      take=f"PRICE {pct(st['move_in'])} SINCE IT SAID BUY", take_col=RED,
                      say=[f"{say} has said buy for {w(st['days_in'])} days straight.",
                           f"In that time, Bitcoin fell {pct_w(st['move_in'])}."],
                      cap=[f"{short} has said BUY for *{st['days_in']}* days straight.", f"Bitcoin since then: *{pct(st['move_in'])}*."]))
    elif v == "worked":
        S.append(dict(kind="hook", stat=f"{st['K']} / {st['N']}", stat_col=GREEN,
                      take=f"{st['K']} OF {st['N']} DAYS HIGHER 1 YEAR LATER", take_col=GREEN,
                      say=[f"{say} called Bitcoin cheap on {w(st['N'])} days since {syw}.",
                           f"A year later, Bitcoin was higher on {'every one of them' if st['K'] == st['N'] else w(st['K']) + ' of them'}."],
                      cap=[f"{short} said *cheap* on {st['N']} days since {sy}.",
                           "A year later: *higher* on every one." if st['K'] == st['N'] else f"A year later: *higher* on {st['K']}."]))
    else:
        bad = st["N"] - st["K"]
        S.append(dict(kind="hook", stat=f"{bad} / {st['N']}", stat_col=RED if v == "broken" else ORANGE,
                      take=f"{bad} OF {st['N']} DAYS LOWER 1 YEAR LATER", take_col=RED if v == "broken" else ORANGE,
                      say=[f"{say} called Bitcoin cheap on {w(st['N'])} days since {syw}.",
                           f"A year later, Bitcoin was lower on {w(bad)} of them."],
                      cap=[f"{short} said *cheap* on {st['N']} days since {sy}.", f"A year later: *lower* on {bad} of them."]))
    # 2 what it is
    sents = [s.strip() + "." for s in st["what"].split(".") if s.strip()]
    S.append(dict(kind="what", tag="WHAT IT MEASURES", tag_col=BLUE, body=st["what"],
                  take=f"BUY ZONE: {st['rule']}".upper(), take_col=ORANGE, say=sents, cap=sents))
    # 3 odds
    S.append(dict(kind="odds", tag="THE ODDS", tag_col=YELLOW,
                  take=f"ANY DAY {pct(st['base'], False)}  ·  IN THE ZONE {pct(st['hit'], False)}",
                  take_col=GREEN if st["hit"] >= st["base"] else RED,
                  say=[f"On a random day since {syw}, Bitcoin was higher a year later {pct_w(st['base'])} of the time.",
                       f"Inside this zone: {pct_w(st['hit'])}." + (f" Median gain, {pct_w(st['med'])}." if st['med'] > 0 else f" Median result, minus {pct_w(st['med'])}.")],
                  cap=[f"Any day since {sy}: higher a year later *{pct(st['base'], False)}* of the time.",
                       f"In this zone: *{pct(st['hit'], False)}*. Median {pct(st['med'])}."]))
    # 4 dca
    d = st["dca"]
    if d["zone_cost"]:
        better = d["zone_cost"] < d["all_cost"]
        S.append(dict(kind="dca", tag="BUYING SINCE 2018", tag_col=GREEN,
                      take=f"ZONE ONLY: AVG COST {usd(d['zone_cost'])}", take_col=GREEN if better else RED,
                      say=[f"Buying every week since twenty eighteen: average cost {usd_w(d['all_cost'])}.",
                           f"Buying only in this zone: {usd_w(d['zone_cost'])}." + (" Less than half." if d['zone_cost'] < d['all_cost'] / 2 else (" Cheaper." if better else " More expensive."))],
                      cap=[f"Every week since 2018: avg cost *{usd(d['all_cost'])}*.",
                           f"Only in this zone: avg cost *{usd(d['zone_cost'])}*."]))
    # 5 the catch: not the bottom tick
    dp = st["deepest"]
    if dp and dp["drop"] <= -0.1:
        yr = pd.Timestamp(dp["start"]).year
        S.append(dict(kind="tick", tag="THE CATCH", tag_col=INK, ep=dp,
                      take="BUY IN STEPS. KEEP CASH FOR THE DROP.", take_col=INK,
                      say=["But it is not the bottom tick.",
                           f"In {num2words(yr, to='year')}, Bitcoin fell another {pct_w(dp['drop'])} after it first said cheap."],
                      cap=["But it is *not* the bottom tick.", f"{yr}: another *{pct(dp['drop'])}* after the first signal."]))
    # 6 now
    val = fmt_val(st["value"], st["fmt"])
    if st["since"]:
        now_say = [f"Right now, {say} reads {val_say(val)}. It is in the buy zone, and has been since {say_date(st['since'])}."]
        now_cap = [f"Now: *{val}*. In the buy zone since {nice_date(st['since'])}."]
        take, tcol = f"NOW: {val}  ·  IN THE BUY ZONE", GREEN
    else:
        now_say = [f"Right now, {say} reads {val_say(val)}. It is not in the buy zone."]
        now_cap = [f"Now: *{val}*. Not in the buy zone."]
        take, tcol = f"NOW: {val}  ·  NOT IN THE ZONE", ORANGE
    S.append(dict(kind="now", tag="RIGHT NOW", tag_col=ORANGE, val=val, take=take, take_col=tcol, say=now_say, cap=now_cap))
    # 7 end card: follow + open loop (the next indicator test)
    S.append(dict(kind="end",
                  say=["Follow On-chain Zones.", "One Bitcoin indicator, tested on real data, every four days.", "Free daily alerts. Link in bio."],
                  cap=["Follow *On-chain Zones*.", "One Bitcoin indicator, tested on real data, every *4 days*.", "Free daily alerts. *Link in bio.*"]))
    for sc in S: sc["say"] = [cap1(x) for x in sc["say"]]; sc["cap"] = [cap1(x) for x in sc["cap"]]
    return S

def captions(st, S, ai=False):
    hook = plain(" ".join(S[0]["cap"][:2])); d = st["dca"]
    now = plain(next(s for s in S if s["kind"] == "now")["cap"][0])
    lines = [hook, ""]
    lines.append(f"📊 Any day since {st['start_year']}: higher a year later {pct(st['base'], False)} of the time. In the {st['short']} buy zone: {pct(st['hit'], False)} (median {pct(st['med'])}, worst {pct(st['worst'])}).")
    if d["zone_cost"]:
        lines.append(f"💵 Weekly buying since 2018: avg cost {usd(d['all_cost'])}. Only in the zone: {usd(d['zone_cost'])}.")
    if st["deepest"] and st["deepest"]["drop"] <= -0.1:
        lines.append(f"⚠️ Not the bottom tick: {pd.Timestamp(st['deepest']['start']).year} fell another {pct(st['deepest']['drop'])} after the first signal.")
    lines.append(f"📍 {now}")
    lines.append("")
    lines.append("Follow for the next indicator test (one every 4 days).")
    body = "\n".join(lines)
    # Line 1 = the phrase people search (Instagram/Google read the caption; viral-content-engine 6a)
    seo = f"{st['short']}: Bitcoin on-chain indicator, tested since {st['start_year']}"
    tags = "#Bitcoin #BTC #OnChain #Crypto #BitcoinIndicator"
    long = seo + "\n\n" + body + f"\n\nFree daily zone alerts: {TG}\nLive data: {SITE}" + ("\n\nPresenter is AI-generated." if ai else "")
    x = hook + "\n\n" + now + f"\n\n{SITE}"
    if len(x) > 275: x = hook[:200] + f"\n\n{SITE}"
    q = {"worked": f"Would you have bought every time {st['short']} said cheap? 👇",
         "broken": f"Is {st['short']} broken, or just early this time? 👇",
         "mixed": f"Would you trust {st['short']} with real money? 👇"}[st["verdict"]]
    return dict(x=x, threads=long, facebook=long, instagram=long + "\n\n" + tags,
                tiktok=f"{hook} {tags}"[:150],
                youtube_title=(hook[:92] + " #shorts") if len(hook) <= 92 else (f"{st['short']} said cheap. Then what? #shorts"),
                youtube_description=long + "\n\n" + tags,
                first_comment=q)

# ============================ voice ============================
def kokoro(voice, cache=CACHE):
    os.makedirs(cache, exist_ok=True)
    base = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/"
    mp = os.path.join(cache, "model.onnx")
    if not os.path.exists(mp): urllib.request.urlretrieve(base + "onnx/model.onnx", mp)
    vb = os.path.join(cache, voice + ".bin")
    if not os.path.exists(vb): urllib.request.urlretrieve(base + f"voices/{voice}.bin", vb)
    vp = os.path.join(cache, f"voices_{voice}.npz")
    if not os.path.exists(vp): np.savez(vp, **{voice: np.fromfile(vb, dtype=np.float32).reshape(-1, 1, 256)})
    from kokoro_onnx import Kokoro
    return Kokoro(mp, vp)

def voice_over(S, out, voice, speed):
    """One take per scene (avoids clipped word starts); caption timing by each sentence's share."""
    k = kokoro(voice)
    def trim(a):
        nz = np.where(np.abs(a) > 0.01)[0]; return a[max(nz[0] - 2400, 0):nz[-1] + 1600]
    for i, sc in enumerate(S):
        full, sr = k.create("... " + " ".join(sc["say"]), voice=voice, speed=speed, lang="en-us"); full = trim(full)
        lens = [len(trim(k.create("... " + s, voice=voice, speed=speed, lang="en-us")[0])) for s in sc["say"]]
        L = len(full) / sr; tot = sum(lens); t = 0.0; caps = []
        # captions follow cap[] (same count as say[])
        for c, n in zip(sc["cap"], lens):
            dd = L * n / tot; caps.append(dict(text=c, t0=t, t1=t + dd)); t += dd
        y = np.concatenate([full, np.zeros(int(0.28 * sr), np.float32)])
        sf.write(f"{out}/vo{i + 1}.wav", y, sr)
        sc["dur"] = len(y) / sr; sc["caps"] = caps

# ============================ drawing ============================
def ease(x): x = min(max(x, 0), 1); return 1 - (1 - x) ** 3
def ramp(t, a, b): return ease((t - a) / (b - a)) if b > a else float(t >= a)
def font(ctx, size, bold=True):
    ctx.select_font_face("Inter Tight", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
def text(ctx, s, x, y, size, col=INK, bold=True, align="c", alpha=1.0):
    font(ctx, size, bold); e = ctx.text_extents(s)
    xx = x - e[4] / 2 if align == "c" else (x - e[4] if align == "r" else x)
    ctx.set_source_rgba(*c01(col), alpha); ctx.move_to(xx, y); ctx.show_text(s); return e[4]
def fit_text(ctx, s, x, y, size, maxw, col=INK, bold=True, alpha=1.0):
    while size > 30:
        font(ctx, size, bold)
        if ctx.text_extents(s)[4] <= maxw: break
        size -= 2
    return text(ctx, s, x, y, size, col, bold, "c", alpha)
def wrap(ctx, s, size, maxw, bold=False):
    font(ctx, size, bold); out, cur = [], ""
    for wd in s.split():
        tr = (cur + " " + wd).strip()
        if ctx.text_extents(tr)[4] > maxw and cur: out.append(cur); cur = wd
        else: cur = tr
    return out + [cur]
def rrect(ctx, x, y, w_, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w_ - r, y + r, r, -math.pi / 2, 0); ctx.arc(x + w_ - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi); ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); ctx.close_path()
def pill(ctx, s, x, y, size, bg, fg=NAVY, alpha=1.0, pad=26):
    font(ctx, size, True); e = ctx.text_extents(s); w_, h = e[4] + 2 * pad, size * 1.55
    rrect(ctx, x - w_ / 2, y - h / 2, w_, h, h / 2); ctx.set_source_rgba(*c01(bg), alpha); ctx.fill()
    ctx.set_source_rgba(*c01(fg), alpha); ctx.move_to(x - e[4] / 2, y + size * 0.36); ctx.show_text(s)
def text_bg(ctx, s, x, y, size, col, align="l", alpha=1.0):
    font(ctx, size, True); w_ = ctx.text_extents(s)[4]; xx = x if align == "l" else x - w_
    rrect(ctx, xx - 10, y - size, w_ + 20, size * 1.35, 8); ctx.set_source_rgba(*c01(NAVY), 0.88 * alpha); ctx.fill()
    text(ctx, s, xx, y, size, col, True, "l", alpha)
def dot(ctx, x, y, r, col, alpha=1.0):
    ctx.arc(x, y, r, 0, 2 * math.pi); ctx.set_source_rgba(*c01(col), alpha); ctx.fill()

def pill_fit(ctx, s, x, y, size, maxw, bg, fg=NAVY, alpha=1.0):
    while size > 24:
        font(ctx, size, True)
        if ctx.text_extents(s)[4] + 52 <= maxw: break
        size -= 2
    pill(ctx, s, x, y, size, bg, fg, alpha)

def glow_text(ctx, s, x, y, size, maxw, col, glow, alpha=1.0):
    while size > 40:
        font(ctx, size, True)
        if ctx.text_extents(s)[4] <= maxw: break
        size -= 4
    font(ctx, size, True); e = ctx.text_extents(s); xx = x - e[4] / 2
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    for lw, a in ((70, .05), (44, .08), (24, .12)):
        ctx.new_path(); ctx.move_to(xx, y); ctx.text_path(s)
        ctx.set_source_rgba(*c01(glow), a * alpha); ctx.set_line_width(lw); ctx.stroke()
    ctx.new_path(); text(ctx, s, x, y, size, col, True, "c", alpha)

def count_up(s, f):
    import re
    return re.sub(r"\d[\d,]*", lambda m: f"{int(round(int(m.group().replace(',', '')) * f)):,}", s, count=1)   # only the headline number moves

def tokens(cap):
    """'*word*' or '*two words*' -> marked. No star in the line -> first token with a digit is marked."""
    out, on = [], False
    for tk in cap.split():
        start = tk.startswith("*"); tk2 = tk.lstrip("*")
        if start: on = True
        mark = on
        if "*" in tk2: on = False; tk2 = tk2.replace("*", "")
        out.append([tk2, mark])
    if not any(m for _, m in out):
        for o in out:
            if any(ch.isdigit() for ch in o[0]): o[1] = True; break
    return out

def kinetic(ctx, c, t, y=300, alpha=1.0):
    """Top caption, one sentence at a time: words turn white as they are said (time shared by length),
    upcoming words grey, key word on an orange box."""
    toks = tokens(c["text"]); span = max(c["t1"] - c["t0"], .3)
    wts = [len(tk) + 3 for tk, _ in toks]; tot = sum(wts); acc, times = 0, []
    for wv in wts: times.append(c["t0"] + 0.92 * span * acc / tot); acc += wv
    size = 66
    while True:
        font(ctx, size, True); sp = ctx.text_extents("a a")[4] - ctx.text_extents("aa")[4]
        lines, cur, cw = [], [], 0
        for k, (tk, _) in enumerate(toks):
            tw = ctx.text_extents(tk)[4]
            if cur and cw + sp + tw > 960: lines.append((cur, cw)); cur, cw = [], 0
            cw = cw + (sp if cur else 0) + tw; cur.append((k, tw))
        lines.append((cur, cw))
        if len(lines) <= 2 or size <= 50: break
        size -= 4
    lh = size * 1.25
    for li, (ln, lw) in enumerate(lines):
        x = W / 2 - lw / 2; yy = y + li * lh
        for k, tw in ln:
            tk, mark = toks[k]; said = t >= times[k]
            if mark and said:
                rrect(ctx, x - 9, yy - size * 0.84, tw + 18, size * 1.1, 12); ctx.set_source_rgba(*c01(ORANGE), alpha); ctx.fill()
                text(ctx, tk, x, yy, size, NAVY, True, "l", alpha)
            else:
                text(ctx, tk, x, yy, size, INK if said else GREY, True, "l", alpha)
            x += tw + sp

class Chart:
    def __init__(self, p, start, end, box, ticks=None):
        self.s = p[start:end]; self.x0, self.y0, self.x1, self.y1 = box
        self.t0, self.t1 = self.s.index[0], self.s.index[-1]
        lo, hi = self.s.min() * 0.85, self.s.max() * 1.15
        self.lmin, self.lmax = math.log10(lo), math.log10(hi)
        cand = [m * 10 ** e for e in range(0, 6) for m in (1, 2, 3, 5)]
        self.ticks = ticks or [v for v in cand if lo <= v <= hi]
        while len(self.ticks) > 5: self.ticks = self.ticks[::2]
        self.xs = np.array([self.X(d) for d in self.s.index]); self.ys = np.array([self.Y(v) for v in self.s.values])
        g = self.s.resample("W-MON", label="left", closed="left")   # weekly candles from daily closes
        o, h, l, c = g.first().dropna(), g.max().dropna(), g.min().dropna(), g.last().dropna()
        self.wk = [(self.X(min(max(d + pd.Timedelta(days=3), self.t0), self.t1)), self.Y(o[d]), self.Y(h[d]), self.Y(l[d]), self.Y(c[d]), c[d] >= o[d])
                   for d in o.index]
        self.step = (self.x1 - self.x0) / max(len(self.wk), 1)
    def X(self, d): return self.x0 + (self.x1 - self.x0) * (d - self.t0).days / max((self.t1 - self.t0).days, 1)
    def Y(self, v): return self.y1 - (self.y1 - self.y0) * (math.log10(v) - self.lmin) / (self.lmax - self.lmin)
    def frame(self, ctx, alpha=1.0, years=None):
        ctx.set_line_width(1.5)
        for tv in self.ticks:
            y = self.Y(tv); ctx.set_source_rgba(*c01(LINE), alpha); ctx.move_to(self.x0, y); ctx.line_to(self.x1, y); ctx.stroke()
            lab = f"${tv / 1000:,.0f}k" if tv >= 1000 else f"${tv:,.0f}"
            text(ctx, lab, self.x0 - 14, y + 10, 28, INK2, False, "r", alpha)
        ys = years or self._years()
        for yv in ys:
            d = pd.Timestamp(f"{yv}-01-01")
            if self.t0 <= d <= self.t1: text(ctx, str(yv), self.X(d), self.y1 + 46, 28, INK2, False, "c", alpha)
    def _years(self):
        a, b = self.t0.year + 1, self.t1.year; span = b - a + 1
        step = 1 if span <= 4 else (2 if span <= 8 else 4)
        return list(range(a, b + 1, step))
    def zones(self, ctx, mask, frac=1.0, alpha=1.0):
        m = mask[self.t0:self.t1].values; xmax = self.x0 + (self.x1 - self.x0) * frac
        ctx.set_source_rgba(*c01(GREEN), 0.22 * alpha); i = 0
        while i < len(m):
            if m[i]:
                j = i
                while j + 1 < len(m) and m[j + 1]: j += 1
                a, b = self.xs[i] - 1.5, self.xs[j] + 1.5
                if a < xmax: ctx.rectangle(a, self.y0, max(min(b, xmax) - a, 3), self.y1 - self.y0); ctx.fill()
                i = j + 1
            else: i += 1
    def candles(self, ctx, frac=1.0, alpha=1.0):
        n = max(1, int(len(self.wk) * frac)); bw = max(1.4, self.step * 0.62)
        for up, col in ((True, UP), (False, DN)):
            ctx.set_source_rgba(*c01(col), alpha)
            ctx.set_line_width(max(1.0, bw * 0.22))
            for x, yo, yh, yl, yc, u_ in self.wk[:n]:
                if u_ == up: ctx.move_to(x, yh); ctx.line_to(x, yl)
            ctx.stroke()
            for x, yo, yh, yl, yc, u_ in self.wk[:n]:
                if u_ == up: ctx.rectangle(x - bw / 2, min(yo, yc), bw, max(abs(yc - yo), 1.5))
            ctx.fill()
        x, _, _, _, yc, _ = self.wk[n - 1]; return x, yc
    line = candles
    def hline(self, ctx, v, col, frac=1.0, alpha=1.0, label=None):
        y = self.Y(v); ctx.set_source_rgba(*c01(col), alpha); ctx.set_line_width(4); ctx.set_dash([16, 12])
        ctx.move_to(self.x0, y); ctx.line_to(self.x0 + (self.x1 - self.x0) * frac, y); ctx.stroke(); ctx.set_dash([])
        if label:
            font(ctx, 32, True); e = ctx.text_extents(label); ly = y - 22
            rrect(ctx, self.x1 - e[4] - 24, ly - 32, e[4] + 20, 44, 8); ctx.set_source_rgba(*c01(NAVY), 0.85 * alpha); ctx.fill()
            text(ctx, label, self.x1 - 14, ly, 32, col, True, "r", alpha)

class Scenes:
    """Content area y 560-1480 (top caption ~300, chapter pill 500, takeaway pill 1560, source line 1660)."""
    def __init__(self, st, S, p, mask, mark, hist=None):
        self.st, self.S, self.p, self.m, self.mark, self.hist = st, S, p, mask, mark, hist
        self.c12 = Chart(p, f"{st['start_year']}-01-01", None, (140, 650, 990, 1300))
        self.c18 = Chart(p, "2018-01-01", None, (140, 650, 990, 1110))
        dp = st.get("deepest")
        if dp:
            a = pd.Timestamp(dp["start"]); self.ctick = Chart(p, a - pd.Timedelta(days=90), a + pd.Timedelta(days=420), (140, 660, 990, 1340))
    def header(self, ctx, sub=None, a=1.0):
        if sub: text(ctx, sub, W / 2, 600, 34, INK2, False, "c", a)
    def draw(self, ctx, i, t):
        sc = self.S[i]; d = sc["dur"]; u = t / d; getattr(self, "s_" + sc["kind"])(ctx, sc, t, d, u)
    def s_hook(self, ctx, sc, t, d, u):
        # "Bitcoin" + indicator name in frame-1 text (Instagram reads on-screen text for search, viral-content-engine 6a)
        self.header(ctx, f"Bitcoin · green = {self.st['short']} buy zone since {self.st['start_year']}")
        c = self.c12; c.frame(ctx, .7); c.zones(ctx, self.m, ramp(u, 0, .55)); x, y = c.candles(ctx, ramp(u, 0, .55), .85); dot(ctx, x, y, 9, ORANGE)
        # the big number is on screen from the first frame and counts up
        glow_text(ctx, count_up(sc["stat"], ramp(t, 0, .9)), W / 2, 1230, 230, 1000, INK, sc["stat_col"], ramp(t, 0, .15))
    def s_what(self, ctx, sc, t, d, u):
        st = self.st; self.header(ctx, f"{st['short']} since {st['start_year']}  ·  green = buy zone", ramp(u, 0, .08))
        if self.hist is None:
            for k, ln in enumerate(wrap(ctx, sc["body"], 54, 900, False)):
                text(ctx, ln, W / 2, 760 + k * 80, 54, INK, False, "c", ramp(u, .05 + k * .06, .15 + k * .06))
            return
        v, lo = self.hist; x0, y0, x1, y1 = 140, 680, 990, 1330
        line = lo if lo is not None else pd.Series(st["line"], index=v.index) if st["line"] is not None else None
        vals = list(v.values) + ([x for x in line.values if x == x] if line is not None else [])
        a_, b_ = min(vals), max(vals); pad = (b_ - a_) * .08; a_, b_ = a_ - pad, b_ + pad
        X = lambda dd: x0 + (x1 - x0) * (dd - v.index[0]).days / max((v.index[-1] - v.index[0]).days, 1)
        Y = lambda z: y1 - (y1 - y0) * (z - a_) / (b_ - a_)
        m = self.m[v.index[0]:v.index[-1]]; ctx.set_source_rgba(*c01(GREEN), .22)
        for s0, s1 in episodes(m, gap=7): ctx.rectangle(X(s0), y0, max(X(s1) - X(s0), 3), y1 - y0); ctx.fill()
        for yv in range(v.index[0].year + 1, v.index[-1].year + 1, 4):
            text(ctx, str(yv), X(pd.Timestamp(f"{yv}-01-01")), y1 + 46, 28, INK2, False, "c")
        if line is not None:
            ctx.set_source_rgba(*c01(GREEN), .9); ctx.set_line_width(4); ctx.set_dash([16, 12]); started = False
            for dd, z in line.items():
                if z != z: started = False; continue
                (ctx.line_to if started else ctx.move_to)(X(dd), Y(z)); started = True
            ctx.stroke(); ctx.set_dash([])
            zl = [z for z in line.values if z == z][-1]; text_bg(ctx, "buy zone", x1, Y(zl) + 44, 30, GREEN, "r")
        n = max(2, int(len(v) * ramp(u, .02, .7)))
        ctx.set_source_rgb(*c01(INK)); ctx.set_line_width(3.5); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(X(v.index[0]), Y(v.iloc[0]))
        for dd, z in list(v.items())[1:n]: ctx.line_to(X(dd), Y(z))
        ctx.stroke(); dot(ctx, X(v.index[n - 1]), Y(v.iloc[n - 1]), 10, ORANGE)
    def s_odds(self, ctx, sc, t, d, u):
        st = self.st; self.header(ctx, "Bitcoin higher 1 year later?", ramp(u, 0, .08))
        c2 = sc["caps"][1]["t0"] / d
        for k, (lab, v, med, col, t0) in enumerate([("ANY DAY", st["base"], st["base_med"], INK2, .02),
                                                   ("IN THE ZONE", st["hit"], st["med"], GREEN if st["hit"] >= st["base"] else RED, c2)]):
            a = ramp(u, t0, t0 + .08)
            if a <= 0: continue
            by = 660 + k * 400
            rrect(ctx, 90, by, 900, 340, 28); ctx.set_source_rgba(*c01(SURF), a); ctx.fill_preserve()
            ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(3); ctx.stroke()
            text(ctx, lab, W / 2, by + 70, 40, col, True, "c", a)
            vv = v * ramp(u, t0, t0 + .25)
            text(ctx, f"{vv * 100:.0f}%", W / 2, by + 210, 140, col if k else INK, True, "c", a)
            text(ctx, f"median {pct(med)}", W / 2, by + 285, 36, INK2, False, "c", a)
    def s_dca(self, ctx, sc, t, d, u):
        st = self.st; dc = st["dca"]; self.header(ctx, "green = in the zone", ramp(u, 0, .08))
        c = self.c18; c.frame(ctx); c.zones(ctx, self.m, ramp(u, 0, .25)); x, y = c.candles(ctx); dot(ctx, x, y, 10, ORANGE)
        c2 = sc["caps"][1]["t0"] / d
        c.hline(ctx, dc["all_cost"], INK2, ramp(u, .05, .25), 1, usd(dc["all_cost"]))
        if u > c2 - .05: c.hline(ctx, dc["zone_cost"], GREEN, ramp(u, c2 - .05, c2 + .1), ramp(u, c2, c2 + .08), usd(dc["zone_cost"]))
        for k, (lab, cost, r, col, t0) in enumerate([("EVERY WEEK", dc["all_cost"], dc["all_ret"], INK2, .05), ("ZONE ONLY", dc["zone_cost"], dc["zone_ret"], GREEN, c2)]):
            a = ramp(u, t0, t0 + .08)
            if a <= 0: continue
            bx, by = 90 + k * 470, 1200
            rrect(ctx, bx, by, 430, 200, 22); ctx.set_source_rgba(*c01(SURF), a); ctx.fill_preserve()
            ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(3); ctx.stroke()
            text(ctx, lab, bx + 215, by + 52, 34, col, True, "c", a)
            text(ctx, pct(r), bx + 215, by + 136, 80, INK if not k else GREEN, True, "c", a)
            text(ctx, f"avg cost {usd(cost)}", bx + 215, by + 182, 30, INK2, False, "c", a)
    def s_tick(self, ctx, sc, t, d, u):
        ep = sc["ep"]; yr = pd.Timestamp(ep["start"]).year
        self.header(ctx, f"the {yr} signal", ramp(u, 0, .08))
        c = self.ctick; c.frame(ctx); c.zones(ctx, self.m, 1, ramp(u, 0, .1)); c.candles(ctx, ramp(u, 0, .6))
        e, lo = pd.Timestamp(ep["start"]), pd.Timestamp(ep["low_day"])
        xe, ye = c.X(e), c.Y(self.p[e]); xl, yl = c.X(lo), c.Y(self.p[lo])
        a = ramp(u, .2, .28)
        if a > 0:
            ctx.arc(xe, ye, 16, 0, 2 * math.pi); ctx.set_source_rgba(*c01(YELLOW), a); ctx.set_line_width(4); ctx.stroke()
            pill(ctx, f"FIRST SIGNAL {usd(self.p[e])}", min(max(xe, 230), W - 230), ye - 56, 28, YELLOW, NAVY, a)
        a = ramp(u, .45, .6)
        if a > 0:   # drop bracket: from the signal price down to the low, MDJ style
            ctx.set_source_rgba(*c01(YELLOW), .6 * a); ctx.set_line_width(3); ctx.set_dash([10, 8])
            ctx.move_to(xe + 16, ye); ctx.line_to(xl, ye); ctx.stroke(); ctx.set_dash([])
            yb = ye + (yl - ye) * ramp(u, .45, .6)
            ctx.set_source_rgba(*c01(RED), a); ctx.set_line_width(5)
            ctx.move_to(xl, ye); ctx.line_to(xl, yb); ctx.stroke()
            for yy in (ye, yb): ctx.move_to(xl - 14, yy); ctx.line_to(xl + 14, yy); ctx.stroke()
            pill(ctx, pct(ep["drop"]), xl + (90 if xl < 700 else -90), (ye + yb) / 2, 40, RED, INK, a)
    def s_now(self, ctx, sc, t, d, u):
        st = self.st; self.header(ctx, st["short"], ramp(u, 0, .08))
        fit_text(ctx, sc["val"], W / 2, 860, 200, 940, GREEN if st["since"] else INK, True, ramp(u, .03, .12))
        a = ramp(u, .15, .25)
        if a > 0:
            if st["since"]:
                pill(ctx, "IN THE BUY ZONE", W / 2, 990, 56, GREEN, NAVY, a)
                text(ctx, f"since {nice_date(st['since'])}  ·  then {usd(st['price_since'])}  ·  now {usd(st['price'])}", W / 2, 1100, 34, INK2, False, "c", a)
            else:
                pill(ctx, "NOT IN THE ZONE", W / 2, 990, 56, SURF, INK, a)
                text(ctx, f"buy zone: {st['rule']}", W / 2, 1100, 34, INK2, False, "c", a)
    def s_end(self, ctx, sc, t, d, u):
        a = ramp(u, 0, .12)
        x0, y0, cw, ch = 50, 760, 980, 320
        for lw, ga in ((34, .05), (18, .09), (8, .14)):
            rrect(ctx, x0, y0, cw, ch, 40); ctx.set_source_rgba(*c01(ORANGE), ga * a); ctx.set_line_width(lw); ctx.stroke()
        rrect(ctx, x0, y0, cw, ch, 40); ctx.set_source_rgba(*c01(SURF), a); ctx.fill_preserve()
        ctx.set_source_rgba(*c01(ORANGE), .5 * a); ctx.set_line_width(2); ctx.stroke()
        ctx.save(); s = 190 / self.mark.get_width(); ctx.translate(x0 + 50, y0 + (ch - 190) / 2); ctx.scale(s, s)
        ctx.set_source_surface(self.mark, 0, 0); ctx.paint_with_alpha(a); ctx.restore()
        tx = x0 + 290; wd = text(ctx, "ON-CHAIN ", tx, y0 + 140, 74, INK, True, "l", a)
        text(ctx, "ZONES", tx + wd, y0 + 140, 74, ORANGE, True, "l", a)
        text(ctx, "Bitcoin on-chain indicators", tx, y0 + 205, 38, INK, True, "l", a)
        text(ctx, "tested on real data, every 4 days", tx, y0 + 255, 32, INK2, False, "l", a)
        b = ramp(u, .2, .3)
        if b > 0:
            ctx.save(); k = 1 + 0.045 * math.sin(t * 5.5); ctx.translate(W / 2, 1210); ctx.scale(k, k)
            pill(ctx, "FOLLOW", 0, 0, 58, ORANGE, NAVY, b); ctx.restore()
            text(ctx, "ONCHAINZONES.COM  ·  FREE DAILY ALERTS", W / 2, 1330, 32, INK2, True, "c", b)

# ============================ presenter (photo) ============================
class Photo:
    """Lip-synced, face-restored frames of the house presenter (an AI-generated, non-existent person).
    Built by presenter_photo.py into frames_dir/00000.jpg..; composited into the lower panel with slow head motion."""
    def __init__(self, frames_dir, env):
        import cv2; self.cv2 = cv2; self.dir = frames_dir; self.env = env
    def frame(self, gi, tg):
        cv2 = self.cv2
        if not hasattr(self, "n"): self.n = len([x for x in os.listdir(self.dir) if x.endswith(".jpg")])
        f = cv2.imread(f"{self.dir}/{min(max(gi, 0), self.n - 1):05d}.jpg")
        h, w_ = f.shape[:2]
        e = self.env[min(int(tg * 60), len(self.env) - 1)] if len(self.env) else 0
        ang = 0.9 * math.sin(tg * 0.7) + 0.6 * e * math.sin(tg * 3.1)
        sc = 1.0 + 0.012 * math.sin(tg * 0.45)
        M = cv2.getRotationMatrix2D((w_ / 2, h * 0.62), ang, sc); M[1, 2] += -4 * e + 3 * math.sin(tg * 0.9)
        f = cv2.warpAffine(f, M, (w_, h), borderMode=cv2.BORDER_REPLICATE)
        crop = f[30:, :]                                      # head and shoulders; face kept above the app caption area
        panel = cv2.resize(crop, (640, int(640 * crop.shape[0] / crop.shape[1])), interpolation=cv2.INTER_CUBIC)
        return panel                                          # BGR uint8

def paste_panel(ctx, panel_bgr):
    ph, pw = panel_bgr.shape[:2]
    rgba = np.dstack([panel_bgr, np.full(panel_bgr.shape[:2], 255, np.uint8)])
    surf = cairo.ImageSurface.create_for_data(bytearray(rgba.tobytes()), cairo.FORMAT_RGB24, pw, ph, pw * 4)
    x0, y0 = (W - pw) / 2, 1168
    ctx.save(); rrect(ctx, x0, y0, pw, H - y0 + 40, 36); ctx.clip()
    ctx.set_source_surface(surf, x0, y0); ctx.paint()
    g = cairo.LinearGradient(0, H - 260, 0, H); g.add_color_stop_rgba(0, *c01(NAVY), 0); g.add_color_stop_rgba(1, *c01(NAVY), 0.85)
    ctx.set_source(g); ctx.rectangle(x0, H - 260, pw, 260); ctx.fill(); ctx.restore()
    rrect(ctx, x0, y0, pw, H - y0 + 40, 36); ctx.set_source_rgba(*c01(LINE), 1); ctx.set_line_width(3); ctx.stroke()

# ============================ render ============================
def render(st, S, p, mask, out, presenter="none", photo_dir=None, stills=False, hist=None, look="chart"):
    mark = cairo.ImageSurface.create_from_png(os.path.join(HERE, "..", "fonts", "mark.png"))
    SC = Scenes(st, S, p, mask, mark, hist) if look == "chart" else None
    total = sum(s["dur"] for s in S); offs = np.cumsum([0] + [s["dur"] for s in S])
    photo = None
    if presenter == "photo":
        from presenter import envelope
        env = envelope(f"{out}/vo_all.wav"); photo = Photo(photo_dir, env)
    scale, ox, oy = (0.72, (W - W * 0.72) / 2, 18) if presenter != "none" else (1.0, 0, 0)
    bg = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); b = cairo.Context(bg)   # drawn once
    g = cairo.RadialGradient(W / 2, 980, 60, W / 2, 980, 1150)
    g.add_color_stop_rgb(0, *c01((22, 36, 64))); g.add_color_stop_rgb(1, *c01((8, 13, 24)))
    b.set_source(g); b.paint()
    def frame(i, t):
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); ctx = cairo.Context(surf); ctx.set_antialias(cairo.ANTIALIAS_BEST)
        ctx.set_source_surface(bg, 0, 0); ctx.paint()
        sc = S[i]; d = sc["dur"]; u = t / d
        ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale)
        ctx.save(); k = 1 + 0.035 * u; ctx.translate(W / 2, 1000); ctx.scale(k, k); ctx.translate(-W / 2, -1000)   # slow push-in
        SC.draw(ctx, i, t); ctx.restore()
        f = min(ramp(t, 0, .18), 1 - ramp(t, d - .12, d))
        if f < 1: ctx.rectangle(-ox / scale, 540, W / scale + 2 * ox / scale, 1000); ctx.set_source_rgba(*c01((14, 22, 40)), 1 - f); ctx.fill()
        if sc.get("tag"): pill(ctx, sc["tag"], W / 2, 505, 38, sc["tag_col"], NAVY, ramp(t, 0, .25))
        if sc.get("take"): pill_fit(ctx, sc["take"], W / 2, 1565, 42, 1000, sc["take_col"], NAVY, ramp(u, .12, .2))
        if sc["kind"] in ("hook", "dca", "tick"): text(ctx, FOOT, W - 40, 1665, 24, GREY, False, "r")
        cur = [c for c in sc["caps"] if c["t0"] <= t]
        if cur: kinetic(ctx, cur[-1], t, 300, ramp(t, cur[-1]["t0"], cur[-1]["t0"] + .08))
        ctx.restore()
        tg = offs[i] + t
        if photo is not None: paste_panel(ctx, photo.frame(int(round(tg * FPS)), tg))
        ctx.set_source_rgb(*c01(LINE)); ctx.rectangle(0, 0, W, 8); ctx.fill()
        ctx.set_source_rgb(*c01(ORANGE)); ctx.rectangle(0, 0, W * tg / total, 8); ctx.fill()
        return surf
    cover_t = None
    if look == "flow": frame, cover_t = flow.make_frame(sys.modules[__name__], st, S, p, mask, mark, hist)
    if stills:
        for i, s in enumerate(S): frame(i, s["dur"] * 0.85).write_to_png(f"{out}/still{i + 1}.png")
        return
    parts = []
    for i, s in enumerate(S):
        nf = int(round(s["dur"] * FPS)); tmp = f"{out}/s{i + 1}.tmp.mp4"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), tmp]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for j in range(nf): pr.stdin.write(bytes(frame(i, j / FPS).get_data()))
        pr.stdin.close()
        if pr.wait() != 0: raise SystemExit(f"scene {i + 1} failed")
        os.replace(tmp, f"{out}/s{i + 1}.mp4"); parts.append(f"s{i + 1}.mp4")
    open(f"{out}/v.txt", "w").write("".join(f"file '{x}'\n" for x in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{out}/v.txt", "-c", "copy", f"{out}/video.mp4"], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{out}/vo_all.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000",
                    "-c:a", "aac", "-b:a", "192k", f"{out}/vo.m4a"], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{out}/video.mp4", "-i", f"{out}/vo.m4a", "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart", f"{out}/reel.tmp.mp4"], check=True)
    os.replace(f"{out}/reel.tmp.mp4", f"{out}/reel.mp4")
    cov = cover_t if cover_t is not None else S[0]["dur"] * 0.8
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{cov:.2f}", "-i", f"{out}/reel.mp4", "-frames:v", "1", "-q:v", "3", f"{out}/cover.jpg"], check=True)
    return cov

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--indicator", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--presenter", default="none", choices=["none", "photo"]); ap.add_argument("--voice", default="am_puck")
    ap.add_argument("--speed", type=float, default=1.38); ap.add_argument("--stills", action="store_true")
    ap.add_argument("--script-only", action="store_true"); ap.add_argument("--look", default="flow", choices=["flow", "chart"])
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    if a.presenter != "none": a.look = "chart"
    if a.indicator not in PLAIN: raise SystemExit(f"no plain-English copy for {a.indicator}; add it to indicators_plain.py")
    I, meta, p, lo_total, zones = load(a.data, os.path.join(os.path.dirname(os.path.abspath(a.out)), "price_cache.csv"))
    st = stats(a.indicator, I, meta, p, zones, data_start(a.data, a.indicator)); S = script(st)
    if a.look == "flow": S = flow.restyle(st, S, nice_date)
    json.dump(st, open(f"{a.out}/stats.json", "w"), indent=1, default=str)
    if a.script_only:
        print(json.dumps({"verdict": st["verdict"], "scenes": [s["say"] for s in S]}, indent=1)); return
    voice_over(S, a.out, a.voice, a.speed)
    ys = [sf.read(f"{a.out}/vo{i + 1}.wav")[0] for i in range(len(S))]
    sr = sf.info(f"{a.out}/vo1.wav").samplerate; sf.write(f"{a.out}/vo_all.wav", np.concatenate(ys), sr)
    photo_dir = None
    if a.presenter == "photo":
        photo_dir = f"{a.out}/presenter_frames"
        subprocess.run([sys.executable, os.path.join(HERE, "presenter_photo.py"), f"{a.out}/vo_all.wav", photo_dir, str(FPS)], check=True)
    json.dump([{k: v for k, v in s.items() if k not in ("stat_col", "ep", "tag_col", "take_col")} for s in S], open(f"{a.out}/script.json", "w"), indent=1, default=str)
    cov = render(st, S, p, zones[a.indicator], a.out, a.presenter, photo_dir, a.stills, ind_history(a.data, a.indicator, st['start_year']), a.look)
    if a.stills: return
    man = dict(id=f"reel-{a.indicator}-{st['asof']}", day=st["asof"], kind="reel", indicator=a.indicator, verdict=st["verdict"],
               headline=plain(" ".join(S[0]["cap"][:2])), files=dict(video="reel.mp4", cover="cover.jpg"), thumb_offset_ms=int(cov * 1000),
               seconds=round(sum(s["dur"] for s in S), 1), presenter=a.presenter, look=a.look,
               ai_label=a.presenter == "photo", captions=captions(st, S, a.presenter == "photo"),
               data="Bitview (CC BY 4.0) indicator history; Coin Metrics daily close")
    json.dump(man, open(f"{a.out}/manifest.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({"out": a.out, "verdict": st["verdict"], "seconds": man["seconds"]}))

if __name__ == "__main__":
    main()
