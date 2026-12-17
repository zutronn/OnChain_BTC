"""On-chain Zones indicator reel engine.

One command makes a 9:16 reel about ONE on-chain indicator from the site's own data:
its track record (every day it said "cheap" since 2012 -> Bitcoin a year later), what it measures,
the odds vs a random day, weekly buying vs buying only in its zone since 2018, how far price fell
after its first signal, and where it stands today. The angle (worked / mixed / broken) comes from
the numbers, never typed by hand.

usage:
  python3 pipeline/reel/engine.py --data DATA_DIR --indicator mvrv_z --out OUT_DIR
         [--presenter none|photo] [--voice am_puck] [--speed 1.38] [--stills]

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

W, H, FPS = 1080, 1920, 30
NAVY, SURF, LINE = (11, 18, 32), (17, 26, 44), (31, 42, 64)
INK, INK2 = (244, 246, 250), (169, 179, 196)
ORANGE, GREEN, RED = (247, 147, 26), (31, 184, 86), (229, 72, 77)
SITE, TG = "onchainzones.com", "t.me/onchainzones"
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
              score=ind.get("backtest_score"), N=N, K=K, hit=K / N if N else None,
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

def script(st):
    S, short, say = [], st["short"], st["say"]
    sy, syw = st["start_year"], num2words(st["start_year"], to="year")
    v = st["verdict"]
    # 1 hook
    if v == "broken" and st.get("days_in", 0) > 300:
        S.append(dict(kind="hook", title=f"{short.upper()} SAYS BUY", stat=f"{st['days_in']} days", stat_col=RED,
                      stat_sub=f"in its buy zone · price {pct(st['move_in'])}",
                      say=[f"{say} has said buy for {w(st['days_in'])} days straight.",
                           f"In that time, Bitcoin fell {pct_w(st['move_in'])}."],
                      cap=[f"{short} has said BUY for {st['days_in']} days straight.", f"Bitcoin since then: {pct(st['move_in'])}."]))
    elif v == "worked":
        S.append(dict(kind="hook", title=f"{short.upper()} SAID CHEAP", stat=f"{st['K']} / {st['N']}", stat_col=GREEN,
                      stat_sub="days higher 1 year later",
                      say=[f"{say} called Bitcoin cheap on {w(st['N'])} days since {syw}.",
                           f"A year later, Bitcoin was higher on {'every one of them' if st['K'] == st['N'] else w(st['K']) + ' of them'}."],
                      cap=[f"{short} said cheap on {st['N']} days since {sy}.",
                           "A year later: higher on every one." if st['K'] == st['N'] else f"A year later: higher on {st['K']}."]))
    else:
        bad = st["N"] - st["K"]
        S.append(dict(kind="hook", title=f"{short.upper()} SAID CHEAP", stat=f"{bad} / {st['N']}", stat_col=RED if v == "broken" else ORANGE,
                      stat_sub="days LOWER 1 year later",
                      say=[f"{say} called Bitcoin cheap on {w(st['N'])} days since {syw}.",
                           f"A year later, Bitcoin was lower on {w(bad)} of them."],
                      cap=[f"{short} said cheap on {st['N']} days since {sy}.", f"A year later: lower on {bad} of them."]))
    # 2 what it is
    sents = [s.strip() + "." for s in st["what"].split(".") if s.strip()]
    S.append(dict(kind="what", title="WHAT IT MEASURES", body=st["what"], rule=f"Buy zone: {st['rule']}",
                  say=sents, cap=sents))
    # 3 odds
    S.append(dict(kind="odds", title="THE ODDS",
                  say=[f"On a random day since {syw}, Bitcoin was higher a year later {pct_w(st['base'])} of the time.",
                       f"Inside this zone: {pct_w(st['hit'])}." + (f" Median gain, {pct_w(st['med'])}." if st['med'] > 0 else f" Median result, minus {pct_w(st['med'])}.")],
                  cap=[f"Any day since {sy}: higher a year later {pct(st['base'], False)} of the time.",
                       f"In this zone: {pct(st['hit'], False)}. Median {pct(st['med'])}."]))
    # 4 dca
    d = st["dca"]
    if d["zone_cost"]:
        better = d["zone_cost"] < d["all_cost"]
        S.append(dict(kind="dca", title="BUYING SINCE 2018",
                      say=[f"Buying every week since twenty eighteen: average cost {usd_w(d['all_cost'])}.",
                           f"Buying only in this zone: {usd_w(d['zone_cost'])}." + (" Less than half." if d['zone_cost'] < d['all_cost'] / 2 else (" Cheaper." if better else " More expensive."))],
                      cap=[f"Every week since 2018: avg cost {usd(d['all_cost'])}.",
                           f"Only in this zone: avg cost {usd(d['zone_cost'])}."]))
    # 5 not the bottom tick
    dp = st["deepest"]
    if dp and dp["drop"] <= -0.1:
        yr = pd.Timestamp(dp["start"]).year
        S.append(dict(kind="tick", title="NOT THE BOTTOM TICK", ep=dp,
                      say=["But it is not the bottom tick.",
                           f"In {num2words(yr, to='year')}, Bitcoin fell another {pct_w(dp['drop'])} after it first said cheap."],
                      cap=["But it is not the bottom tick.", f"{yr}: another {pct(dp['drop'])} after the first signal."]))
    # 6 now
    val = fmt_val(st["value"], st["fmt"])
    if st["since"]:
        now_say = [f"Right now, {say} reads {val_say(val)}. It is in the buy zone, and has been since {say_date(st['since'])}.",
                   "Free daily on-chain alerts. Link in bio."]
        now_cap = [f"Now: {val}. In the buy zone since {nice_date(st['since'])}.", "Free daily on-chain alerts. Link in bio."]
    else:
        now_say = [f"Right now, {say} reads {val_say(val)}. It is not in the buy zone.", "Free daily on-chain alerts. Link in bio."]
        now_cap = [f"Now: {val}. Not in the buy zone.", "Free daily on-chain alerts. Link in bio."]
    S.append(dict(kind="now", title="RIGHT NOW", val=val, say=now_say, cap=now_cap))
    for sc in S: sc["say"] = [cap1(x) for x in sc["say"]]; sc["cap"] = [cap1(x) for x in sc["cap"]]
    return S

def captions(st, S, ai=False):
    hook = " ".join(S[0]["cap"]); d = st["dca"]
    lines = [hook, ""]
    lines.append(f"Any day since {st['start_year']}: higher a year later {pct(st['base'], False)} of the time. In the {st['short']} buy zone: {pct(st['hit'], False)} (median {pct(st['med'])}, worst {pct(st['worst'])}).")
    if d["zone_cost"]:
        lines.append(f"Weekly buying since 2018: avg cost {usd(d['all_cost'])}. Only in the zone: {usd(d['zone_cost'])}.")
    if st["deepest"] and st["deepest"]["drop"] <= -0.1:
        lines.append(f"Not the bottom tick: {pd.Timestamp(st['deepest']['start']).year} fell another {pct(st['deepest']['drop'])} after the first signal.")
    lines.append(S[-1]["cap"][0])
    body = "\n".join(lines)
    # Line 1 = the phrase people search (Instagram/Google read the caption; viral-content-engine 6a)
    seo = f"{st['short']}: Bitcoin on-chain indicator, tested since {st['start_year']}"
    tags = "#Bitcoin #BTC #OnChain #Crypto"
    long = seo + "\n\n" + body + f"\n\nFree daily zone alerts: {TG}\nLive data: {SITE}" + ("\n\nPresenter is AI-generated." if ai else "")
    x = hook + "\n\n" + S[-1]["cap"][0] + f"\n\n{SITE}"
    if len(x) > 275: x = hook[:200] + f"\n\n{SITE}"
    return dict(x=x, threads=long, facebook=long, instagram=long + "\n\n" + tags,
                tiktok=f"{hook} {tags}"[:150],
                youtube_title=(hook[:92] + " #shorts") if len(hook) <= 92 else (S[0]["title"].title() + " #shorts"),
                youtube_description=long + "\n\n" + tags)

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
        ctx.set_source_rgba(*c01(GREEN), 0.30 * alpha); i = 0
        while i < len(m):
            if m[i]:
                j = i
                while j + 1 < len(m) and m[j + 1]: j += 1
                a, b = self.xs[i] - 1.5, self.xs[j] + 1.5
                if a < xmax: ctx.rectangle(a, self.y0, max(min(b, xmax) - a, 3), self.y1 - self.y0); ctx.fill()
                i = j + 1
            else: i += 1
    def line(self, ctx, frac=1.0, col=INK, width=4):
        n = max(2, int(len(self.xs) * frac))
        ctx.set_source_rgb(*c01(col)); ctx.set_line_width(width); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(self.xs[0], self.ys[0])
        for x, y in zip(self.xs[1:n], self.ys[1:n]): ctx.line_to(x, y)
        ctx.stroke(); return self.xs[n - 1], self.ys[n - 1]
    def hline(self, ctx, v, col, frac=1.0, alpha=1.0, label=None):
        y = self.Y(v); ctx.set_source_rgba(*c01(col), alpha); ctx.set_line_width(4); ctx.set_dash([16, 12])
        ctx.move_to(self.x0, y); ctx.line_to(self.x0 + (self.x1 - self.x0) * frac, y); ctx.stroke(); ctx.set_dash([])
        if label:
            font(ctx, 32, True); e = ctx.text_extents(label); ly = y - 22
            rrect(ctx, self.x1 - e[4] - 24, ly - 32, e[4] + 20, 44, 8); ctx.set_source_rgba(*c01(NAVY), 0.85 * alpha); ctx.fill()
            text(ctx, label, self.x1 - 14, ly, 32, col, True, "r", alpha)

class Scenes:
    def __init__(self, st, S, p, mask, mark):
        self.st, self.S, self.p, self.m, self.mark = st, S, p, mask, mark
        self.c12 = Chart(p, f"{st['start_year']}-01-01", None, (140, 520, 990, 1080))
        self.c18 = Chart(p, "2018-01-01", None, (140, 520, 990, 1080))
        dp = st.get("deepest")
        if dp:
            a = pd.Timestamp(dp["start"]); self.ctick = Chart(p, a - pd.Timedelta(days=90), a + pd.Timedelta(days=420), (140, 560, 990, 1140))
    def header(self, ctx, title, sub=None, col=INK, a=1.0):
        ctx.save(); s = 64 / self.mark.get_width(); ctx.translate(380, 168); ctx.scale(s, s)
        ctx.set_source_surface(self.mark, 0, 0); ctx.paint(); ctx.restore()
        text(ctx, "ON-CHAIN ZONES", 460, 212, 34, INK2, True, "l")
        fit_text(ctx, title, W / 2, 330, 64, 960, col, True, a)
        if sub: text(ctx, sub, W / 2, 400, 40, INK2, False, "c", a)
    def draw(self, ctx, i, t):
        sc = self.S[i]; d = sc["dur"]; u = t / d; getattr(self, "s_" + sc["kind"])(ctx, sc, t, d, u)
    def s_hook(self, ctx, sc, t, d, u):
        # "Bitcoin" in frame-1 text: Instagram reads on-screen text for search (viral-content-engine 6a)
        self.header(ctx, sc["title"], f"Bitcoin · green = its buy zone since {self.st['start_year']}", a=ramp(u, 0, .08))
        c = self.c12; c.frame(ctx); c.zones(ctx, self.m, ramp(u, .02, .55)); x, y = c.line(ctx, ramp(u, .02, .55), width=3); dot(ctx, x, y, 9, ORANGE)
        a = ramp(u, .5, .6)
        if a > 0:
            fit_text(ctx, sc["stat"], W / 2, 1250, 130, 960, sc["stat_col"], True, a)
            text(ctx, sc["stat_sub"], W / 2, 1320, 40, INK2, False, "c", a)
    def s_what(self, ctx, sc, t, d, u):
        self.header(ctx, sc["title"], self.st["short"], a=ramp(u, 0, .08))
        lines = wrap(ctx, sc["body"], 52, 900, False)
        for k, ln in enumerate(lines):
            text(ctx, ln, W / 2, 600 + k * 74, 52, INK, False, "c", ramp(u, .05 + k * .06, .15 + k * .06))
        a = ramp(u, .55, .65)
        if a > 0: pill(ctx, sc["rule"], W / 2, 640 + len(lines) * 74 + 90, 40, ORANGE, NAVY, a)
    def s_odds(self, ctx, sc, t, d, u):
        st = self.st; self.header(ctx, sc["title"], "Bitcoin higher 1 year later?", a=ramp(u, 0, .08))
        c2 = sc["caps"][1]["t0"] / d
        for k, (lab, v, med, col, t0) in enumerate([("ANY DAY", st["base"], st["base_med"], INK2, .02),
                                                   ("IN THE ZONE", st["hit"], st["med"], GREEN if st["hit"] >= st["base"] else RED, c2)]):
            a = ramp(u, t0, t0 + .08)
            if a <= 0: continue
            by = 540 + k * 400
            rrect(ctx, 90, by, 900, 340, 28); ctx.set_source_rgba(*c01(SURF), a); ctx.fill_preserve()
            ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(3); ctx.stroke()
            text(ctx, lab, W / 2, by + 70, 40, col, True, "c", a)
            vv = v * ramp(u, t0, t0 + .25)
            text(ctx, f"{vv * 100:.0f}%", W / 2, by + 210, 140, col if k else INK, True, "c", a)
            text(ctx, f"median {pct(med)}", W / 2, by + 285, 36, INK2, False, "c", a)
    def s_dca(self, ctx, sc, t, d, u):
        st = self.st; dc = st["dca"]; self.header(ctx, sc["title"], "green = in the zone", a=ramp(u, 0, .08))
        c = self.c18; c.frame(ctx); c.zones(ctx, self.m, ramp(u, 0, .25)); x, y = c.line(ctx); dot(ctx, x, y, 10, ORANGE)
        c2 = sc["caps"][1]["t0"] / d
        c.hline(ctx, dc["all_cost"], INK2, ramp(u, .05, .25), 1, usd(dc["all_cost"]))
        if u > c2 - .05: c.hline(ctx, dc["zone_cost"], GREEN, ramp(u, c2 - .05, c2 + .1), ramp(u, c2, c2 + .08), usd(dc["zone_cost"]))
        for k, (lab, cost, r, col, t0) in enumerate([("EVERY WEEK", dc["all_cost"], dc["all_ret"], INK2, .05), ("ZONE ONLY", dc["zone_cost"], dc["zone_ret"], GREEN, c2)]):
            a = ramp(u, t0, t0 + .08)
            if a <= 0: continue
            bx, by = 90 + k * 470, 1170
            rrect(ctx, bx, by, 430, 200, 22); ctx.set_source_rgba(*c01(SURF), a); ctx.fill_preserve()
            ctx.set_source_rgba(*c01(col), a); ctx.set_line_width(3); ctx.stroke()
            text(ctx, lab, bx + 215, by + 52, 34, col, True, "c", a)
            text(ctx, pct(r), bx + 215, by + 136, 80, INK if not k else GREEN, True, "c", a)
            text(ctx, f"avg cost {usd(cost)}", bx + 215, by + 182, 30, INK2, False, "c", a)
    def s_tick(self, ctx, sc, t, d, u):
        ep = sc["ep"]; yr = pd.Timestamp(ep["start"]).year
        self.header(ctx, sc["title"], f"the {yr} signal", RED, ramp(u, 0, .08))
        c = self.ctick; c.frame(ctx); c.zones(ctx, self.m, 1, ramp(u, 0, .1)); c.line(ctx, ramp(u, 0, .6))
        e, lo = pd.Timestamp(ep["start"]), pd.Timestamp(ep["low_day"])
        a = ramp(u, .2, .28)
        if a > 0:
            xe, ye = c.X(e), c.Y(self.p[e]); dot(ctx, xe, ye, 13, GREEN, a)
            text_bg(ctx, f"first signal {usd(self.p[e])}", xe + 22 if xe < 600 else xe - 22, ye - 34, 32, GREEN, "l" if xe < 600 else "r", a)
        a = ramp(u, .45, .55)
        if a > 0:
            xl, yl = c.X(lo), c.Y(self.p[lo]); dot(ctx, xl, yl, 13, RED, a)
            text_bg(ctx, f"{pct(ep['drop'])}  then {usd(self.p[lo])}", xl + 22 if xl < 600 else xl - 22, yl + 52, 34, RED, "l" if xl < 600 else "r", a)
        a = ramp(u, .7, .8)
        if a > 0: pill(ctx, "Buy in steps. Keep cash for the drop.", W / 2, 1290, 40, SURF, INK, a)
    def s_now(self, ctx, sc, t, d, u):
        st = self.st; self.header(ctx, sc["title"], st["short"], a=ramp(u, 0, .08))
        fit_text(ctx, sc["val"], W / 2, 720, 190, 940, GREEN if st["since"] else INK, True, ramp(u, .03, .12))
        a = ramp(u, .15, .25)
        if a > 0:
            if st["since"]:
                pill(ctx, "IN THE BUY ZONE", W / 2, 850, 56, GREEN, NAVY, a)
                text(ctx, f"since {nice_date(st['since'])}  ·  then {usd(st['price_since'])}  ·  now {usd(st['price'])}", W / 2, 950, 34, INK2, False, "c", a)
            else:
                pill(ctx, "NOT IN THE ZONE", W / 2, 850, 56, SURF, INK, a)
                text(ctx, f"buy zone: {st['rule']}", W / 2, 950, 34, INK2, False, "c", a)
        a = ramp(u, .6, .7)
        if a > 0:
            text(ctx, SITE, W / 2, 1080, 54, ORANGE, True, "c", a)
            text(ctx, "free daily alerts · link in bio", W / 2, 1140, 36, INK2, False, "c", a)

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
def render(st, S, p, mask, out, presenter="none", photo_dir=None, stills=False):
    mark = cairo.ImageSurface.create_from_png(os.path.join(HERE, "..", "fonts", "mark.png"))
    SC = Scenes(st, S, p, mask, mark)
    total = sum(s["dur"] for s in S); offs = np.cumsum([0] + [s["dur"] for s in S])
    photo = None
    if presenter == "photo":
        from presenter import envelope
        env = envelope(f"{out}/vo_all.wav"); photo = Photo(photo_dir, env)
    scale, ox, oy = (0.72, (W - W * 0.72) / 2, 18) if presenter != "none" else (1.0, 0, 0)
    def frame(i, t):
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H); ctx = cairo.Context(surf); ctx.set_antialias(cairo.ANTIALIAS_BEST)
        ctx.set_source_rgb(*c01(NAVY)); ctx.paint()
        ctx.set_source_rgba(*c01(LINE), 0.35); ctx.set_line_width(1)
        for gx in range(0, W, 90): ctx.move_to(gx + .5, 0); ctx.line_to(gx + .5, H)
        for gy in range(0, H, 90): ctx.move_to(0, gy + .5); ctx.line_to(W, gy + .5)
        ctx.stroke()
        d = S[i]["dur"]
        ctx.save(); ctx.translate(ox, oy); ctx.scale(scale, scale)
        SC.draw(ctx, i, t)
        f = min(ramp(t, 0, .18), 1 - ramp(t, d - .12, d))
        if f < 1: ctx.rectangle(-ox / scale, 120, W / scale + 2 * ox / scale, 1420); ctx.set_source_rgba(*c01(NAVY), 1 - f); ctx.fill()
        ctx.restore()
        tg = offs[i] + t
        if photo is not None: paste_panel(ctx, photo.frame(int(round(tg * FPS)), tg))
        ctx.set_source_rgb(*c01(LINE)); ctx.rectangle(0, 0, W, 8); ctx.fill()
        ctx.set_source_rgb(*c01(ORANGE)); ctx.rectangle(0, 0, W * tg / total, 8); ctx.fill()
        cy = 1545 if presenter == "none" else 1128
        for c in S[i]["caps"]:
            if c["t0"] <= t <= c["t1"]:
                a = min(ramp(t, c["t0"], c["t0"] + 0.1), 1 - ramp(t, c["t1"] - 0.12, c["t1"]))
                lines = wrap(ctx, c["text"], 46, 900, True); y0 = cy - (len(lines) - 1) * 60
                for k, ln in enumerate(lines):
                    font(ctx, 46, True); w_ = ctx.text_extents(ln)[4]
                    rrect(ctx, W / 2 - w_ / 2 - 20, y0 + k * 60 - 45, w_ + 40, 60, 12); ctx.set_source_rgba(0, 0, 0, 0.6 * a); ctx.fill()
                    text(ctx, ln, W / 2, y0 + k * 60, 46, INK, True, "c", a)
        return surf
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
    cov = S[0]["dur"] * 0.8
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{cov:.2f}", "-i", f"{out}/reel.mp4", "-frames:v", "1", "-q:v", "3", f"{out}/cover.jpg"], check=True)
    return cov

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--indicator", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--presenter", default="none", choices=["none", "photo"]); ap.add_argument("--voice", default="am_puck")
    ap.add_argument("--speed", type=float, default=1.38); ap.add_argument("--stills", action="store_true")
    ap.add_argument("--script-only", action="store_true")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    if a.indicator not in PLAIN: raise SystemExit(f"no plain-English copy for {a.indicator}; add it to indicators_plain.py")
    I, meta, p, lo_total, zones = load(a.data, os.path.join(os.path.dirname(os.path.abspath(a.out)), "price_cache.csv"))
    st = stats(a.indicator, I, meta, p, zones, data_start(a.data, a.indicator)); S = script(st)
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
    json.dump([{k: v for k, v in s.items() if k not in ("stat_col", "ep")} for s in S], open(f"{a.out}/script.json", "w"), indent=1, default=str)
    cov = render(st, S, p, zones[a.indicator], a.out, a.presenter, photo_dir, a.stills)
    if a.stills: return
    man = dict(id=f"reel-{a.indicator}-{st['asof']}", day=st["asof"], kind="reel", indicator=a.indicator, verdict=st["verdict"],
               headline=" ".join(S[0]["cap"]), files=dict(video="reel.mp4", cover="cover.jpg"), thumb_offset_ms=int(cov * 1000),
               seconds=round(sum(s["dur"] for s in S), 1), presenter=a.presenter,
               ai_label=a.presenter == "photo", captions=captions(st, S, a.presenter == "photo"),
               data="Bitview (CC BY 4.0) indicator history; Coin Metrics daily close")
    json.dump(man, open(f"{a.out}/manifest.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({"out": a.out, "verdict": st["verdict"], "seconds": man["seconds"]}))

if __name__ == "__main__":
    main()
