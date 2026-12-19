"""Cycle and macro context for the Cycles page: halvings, US elections, Fed rate phases, market rates.

Usage: python pipeline/cycles.py WORK_DIR OUT_DIR [PREV_DIR]
  WORK_DIR  folder with history.csv written by scan.py --out (daily BTC price and MVRV)
  OUT_DIR   folder that receives cycles.json (the site's data folder)
  PREV_DIR  folder with the previously published cycles.json (optional). Its macro block is reused
            while it is younger than MACRO_MAX_AGE_H, so FRED is asked a few times a day, not every run.

Sources: BTC price and MVRV from Bitview (via scan.py). Fed funds target, Treasury yields, dollar index,
Fed balance sheet, M2 and Nasdaq from FRED (public CSV, no key). Stablecoin supply from DefiLlama.
Nothing here is a forecast: every figure is a count or a return measured on past data.
"""
import io
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

import numpy as np
import pandas as pd

HALVINGS = ["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20"]
NEXT_HALVING_BLOCK = 1_050_000
# US general elections: P = presidential, M = midterm
ELECTIONS = [("2012-11-06", "P"), ("2014-11-04", "M"), ("2016-11-08", "P"), ("2018-11-06", "M"), ("2020-11-03", "P"),
             ("2022-11-08", "M"), ("2024-11-05", "P"), ("2026-11-03", "M"), ("2028-11-07", "P")]
# FOMC decision day and the new upper bound of the target range. Later moves are read from FRED (DFEDTARU).
FED_MOVES = [("2015-12-16", .5), ("2016-12-14", .75), ("2017-03-15", 1), ("2017-06-14", 1.25), ("2017-12-13", 1.5),
             ("2018-03-21", 1.75), ("2018-06-13", 2), ("2018-09-26", 2.25), ("2018-12-19", 2.5), ("2019-07-31", 2.25),
             ("2019-09-18", 2), ("2019-10-30", 1.75), ("2020-03-03", 1.25), ("2020-03-15", .25), ("2022-03-16", .5),
             ("2022-05-04", 1), ("2022-06-15", 1.75), ("2022-07-27", 2.5), ("2022-09-21", 3.25), ("2022-11-02", 4),
             ("2022-12-14", 4.5), ("2023-02-01", 4.75), ("2023-03-22", 5), ("2023-05-03", 5.25), ("2023-07-26", 5.5),
             ("2024-09-18", 5), ("2024-11-07", 4.75), ("2024-12-18", 4.5), ("2025-09-17", 4.25), ("2025-10-29", 4),
             ("2025-12-10", 3.75), ("2026-09-16", 4)]
YEAR_KIND = {0: "E", 1: "P1", 2: "M", 3: "P3"}   # election, post-election, midterm, pre-election
MACRO_MAX_AGE_H = 6
TOP_WINDOW_DAYS = 730      # a cycle top is the highest daily close in the two years after a halving
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?cosd=2010-01-01&id="
FRED_API = ("https://api.stlouisfed.org/fred/series/observations?series_id={series}&api_key={key}"
            "&file_type=json&observation_start=2010-01-01")
STABLE = "https://stablecoins.llama.fi/stablecoincharts/all"
TS = pd.Timestamp


def http(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "onchain-btc/1.0"})
            return urllib.request.urlopen(req, timeout=60).read()
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"retry {url[:70]}: {e}")
            time.sleep(5)


def fred(series):
    """One FRED series. With FRED_API_KEY set (free key, GitHub secret) the official API is tried first,
    because the public graph CSV often times out from GitHub's runners; the CSV stays as the fallback."""
    key = os.environ.get("FRED_API_KEY", "").strip()
    if key:
        try:
            obs = json.loads(http(FRED_API.format(series=series, key=key)))["observations"]
            f = pd.DataFrame({"d": [o["date"] for o in obs], "v": [o["value"] for o in obs]})
            f["d"] = pd.to_datetime(f["d"])
            f["v"] = pd.to_numeric(f["v"], errors="coerce")   # FRED writes "." for a missing day
            return f.set_index("d")["v"].dropna()
        except Exception as e:
            print(f"FRED API failed for {series} ({type(e).__name__}); trying the CSV")
    f = pd.read_csv(io.BytesIO(http(FRED + series)))
    f.columns = ["d", "v"]
    f["d"] = pd.to_datetime(f["d"])
    f["v"] = pd.to_numeric(f["v"], errors="coerce")
    return f.set_index("d")["v"].dropna()


def r4(v):
    return None if v is None or not np.isfinite(v) else float(f"{v:.4g}")


def rp(v):
    """A price: whole dollars from $100 up, cents below."""
    return None if v is None or not np.isfinite(v) else (round(float(v)) if v >= 100 else round(float(v), 2))


def ds(t):
    return None if t is None else TS(t).strftime("%Y-%m-%d")


def at(px, d):
    """Close on that day, or the last one before it."""
    s = px[:TS(d)]
    return float(s.iloc[-1]) if len(s) else None


def cycles(px, mv):
    out, hs = [], [TS(h) for h in HALVINGS]
    for i, h in enumerate(hs):
        seg = px[h:h + pd.Timedelta(days=TOP_WINDOW_DAYS)]
        top = seg.idxmax()
        closed = i + 1 < len(hs)
        after = px[top:hs[i + 1]] if closed else px[top:]
        low = after.idxmin()
        out.append({"halving": ds(h), "hp": rp(at(px, h)), "top": ds(top), "tp": rp(seg.max()), "low": ds(low), "lp": rp(after.min()),
                    "d_ht": int((top - h).days), "d_tl": int((low - top).days), "d_hl": int((low - h).days),
                    "dd": r4(after.min() / seg.max() - 1), "mvrv_top": r4(mv.get(top)), "mvrv_low": r4(mv.get(low)),
                    "open": not closed, "top_settled": bool(px.index[-1] >= h + pd.Timedelta(days=TOP_WINDOW_DAYS))})
    return out


def years(px):
    out = []
    for y in range(2012, px.index[-1].year + 1):
        s, e = at(px, f"{y - 1}-12-31"), at(px, f"{y}-12-31")
        out.append({"y": y, "k": YEAR_KIND[(y - 2012) % 4], "r": r4(e / s - 1), "ytd": y == px.index[-1].year})
    return out


def after_day(px, d):
    d0, last = TS(d), px.index[-1]
    if d0 > last:
        return None
    p0, fw = at(px, d0), []
    for m in (3, 6, 12, 24):
        de = d0 + pd.DateOffset(months=m)
        fw.append(r4(at(px, de) / p0 - 1) if de <= last else None)
    w = px[d0:d0 + pd.DateOffset(months=12)]
    return {"d": ds(d0), "p": rp(p0), "r": fw, "low_r": r4(w.min() / p0 - 1), "low_d": int((w.idxmin() - d0).days), "low_on": ds(w.idxmin()),
            "open": bool(d0 + pd.DateOffset(months=12) > last)}


def paths(px, cyc):
    """Price paths lined up on the cycle top, the halving and the midterm election day."""
    def cut(a, b, base, step, mult=1.0):
        seg = px[a:b]
        return [r4(v / base * mult) for v in seg.iloc[::step]]
    top, halv, mid = [], [], []
    for c in cyc:
        t, h = TS(c["top"]), TS(c["halving"])
        top.append({"label": t.strftime("%Y"), "open": c["open"], "step": 2, "x0": 0, "y": cut(t, t + pd.Timedelta(days=720), c["tp"], 2, 100)})
        halv.append({"label": h.strftime("%Y"), "open": c["open"], "step": 4, "x0": 0, "y": cut(h, h + pd.Timedelta(days=1460), at(px, h), 4)})
    for d, k in ELECTIONS:
        d0 = TS(d)
        if k != "M" or d0 > px.index[-1]:
            continue
        mid.append({"label": d0.strftime("%Y"), "open": bool(d0 + pd.Timedelta(days=730) > px.index[-1]), "step": 2, "x0": -90,
                    "y": cut(d0 - pd.Timedelta(days=90), d0 + pd.Timedelta(days=730), at(px, d0), 2, 100)})
    return {"top": top, "halving": halv, "midterm": mid}


def fed_block(px, target):
    moves = [(TS(d), float(u)) for d, u in FED_MOVES]
    ch = target.diff()
    for d, c in ch[ch != 0].dropna().items():           # FRED shows a change the day after the decision
        if d - pd.Timedelta(days=1) > moves[-1][0] + pd.Timedelta(days=2):
            moves.append((d - pd.Timedelta(days=1), float(target[d])))
    prev, groups, cur = .25, [], None
    for d, u in moves:
        kind = "Hiking" if u > prev else "Cutting"
        if cur and cur["k"] == kind and (d - cur["b"]).days <= 365:
            cur["b"], cur["to"], cur["n"] = d, u, cur["n"] + 1
        else:
            if cur:
                groups.append(cur)
            cur = {"k": kind, "a": d, "b": d, "from": prev, "to": u, "n": 1}
        prev = u
    groups.append(cur)
    last, rows, end, rate = px.index[-1], [], px.index[0], .25
    for i, g in enumerate(groups):
        rows.append(("Hold", end, g["a"], rate, rate, False))
        live = i == len(groups) - 1 and (last - g["b"]).days <= 365
        rows.append((g["k"], g["a"], last if live else g["b"], g["from"], g["to"], live))
        end, rate = g["b"], g["to"]
    if not rows[-1][5]:
        rows.append(("Hold", end, last, rate, rate, True))
    phases, ann = [], {}
    for k, a, b, f, t, live in rows:
        seg = px[a:b]
        if len(seg) < 2 or a < TS("2015-01-01"):     # before 2015 the rate never moved and BTC was a tiny market
            continue
        phases.append({"k": k, "a": ds(a), "b": ds(b), "from": f, "to": t, "r": r4(seg.iloc[-1] / seg.iloc[0] - 1),
                       "dd": r4((seg / seg.cummax() - 1).min()), "open": bool(live)})
        s = ann.setdefault(k, [0.0, 0])
        s[0] += float(np.log(seg.iloc[-1] / seg.iloc[0]))
        s[1] += int((b - a).days)
    return {"moves": [[ds(d), u] for d, u in moves], "upper": float(target.iloc[-1]), "asof": ds(target.index[-1]), "phases": phases,
            "ann": {k: {"r": r4(float(np.exp(v[0] / v[1] * 365) - 1)), "days": v[1]} for k, v in ann.items()}}


LEAD = [("fed", "Fed funds target rate", "level"), ("dgs2", "2-year Treasury yield", "level"), ("real10", "10-year real yield (TIPS)", "level"),
        ("usd", "Broad US dollar index", "log"), ("netliq", "Fed net liquidity", "log"),
        ("m2", "US M2 money supply, yearly growth", "level"), ("ndx", "Nasdaq Composite", "log"), ("stable", "Stablecoin supply (USD-pegged)", "log")]


def lead_block(px, S):
    """13-week change in each series against BTC's 13-week log return: same weeks, and the following 13 weeks."""
    W = pd.DataFrame({"btc": np.log(px).resample("W-FRI").last()})
    for k, _, how in LEAD:
        if k not in S:
            continue
        s = S[k].resample("W-FRI").last()
        W[k] = np.log(s) if how == "log" else s
    W = W.ffill()["2015":]
    fwd, c13, out = W["btc"].shift(-13) - W["btc"], W.diff(13), []
    for k, name, _ in LEAD:
        if k not in W:
            continue
        x = W[k] - W[k].shift(13)
        d = pd.concat([x, fwd], axis=1).dropna()
        q = d.iloc[::13]
        out.append({"k": k, "name": name, "same": r4(c13["btc"].corr(c13[k])), "next": r4(d.iloc[:, 0].corr(d.iloc[:, 1])),
                    "next_q": r4(q.iloc[:, 0].corr(q.iloc[:, 1])), "n_q": int(len(q)), "from": ds(d.index[0])})
    return out


TURN = [("dgs2", "2-year Treasury yield", "%"), ("real10", "10-year real yield", "%"), ("usd", "Broad US dollar index", "")]


def turn_block(S, cyc):
    """Where each market series peaked around past BTC cycle lows, and where it stands since the current top."""
    out = []
    for k, name, unit in TURN:
        if k not in S:
            continue
        x, past = S[k], []
        for c in cyc:
            if c["open"]:
                continue
            low = TS(c["low"])
            before = x[low - pd.Timedelta(days=365):low]
            pk = before.idxmax()
            aft = x[low + pd.Timedelta(days=1):low + pd.Timedelta(days=90)]
            past.append({"low": c["low"], "peak_d": ds(pk), "peak": round(float(before.max()), 2), "lead": int((low - pk).days),
                         "higher_90d": bool(len(aft) and aft.max() > before.max())})
        since = x[TS(cyc[-1]["top"]):]
        out.append({"k": k, "name": name, "unit": unit, "now": round(float(x.iloc[-1]), 2), "asof": ds(x.index[-1]), "peak": round(float(since.max()), 2),
                    "peak_d": ds(since.idxmax()), "past": past})
    return out


def macro(px, cyc):
    S = {"fed": fred("DFEDTARU"), "dgs2": fred("DGS2"), "real10": fred("DFII10"), "usd": fred("DTWEXBGS"), "ndx": fred("NASDAQCOM")}
    S["netliq"] = (fred("WALCL").resample("W-FRI").last() - fred("WTREGEN").resample("W-FRI").last()
                   - fred("RRPONTSYD").resample("W-FRI").last() * 1000).dropna()
    S["m2"] = np.log(fred("WM2NS")).diff(52).dropna()
    try:
        st = pd.DataFrame(json.loads(http(STABLE)))
        st.index = pd.to_datetime(st["date"].astype(int), unit="s")
        S["stable"] = st["totalCirculatingUSD"].apply(lambda v: v.get("peggedUSD", np.nan)).astype(float).dropna()
    except Exception as e:
        print(f"stablecoin supply skipped: {e}")
    return {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "fed": fed_block(px, S["fed"]),
            "lead": lead_block(px, S), "turn": turn_block(S, cyc)}


def main(work, out_dir, prev_dir=None):
    h = pd.read_csv(os.path.join(work, "history.csv"), index_col=0, parse_dates=True)
    px, mv = h["price"].dropna(), h["mvrv"]
    cyc = cycles(px, mv)
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "price": rp(px.iloc[-1]), "price_day": ds(px.index[-1]),
           "halvings": HALVINGS, "next_halving_block": NEXT_HALVING_BLOCK, "elections": [{"d": d, "k": k} for d, k in ELECTIONS],
           "cycles": cyc, "years": years(px),
           "after_midterm": [a for a in (after_day(px, d) for d, k in ELECTIONS if k == "M") if a],
           "after_election": [a for a in (after_day(px, d) for d, k in ELECTIONS if k == "P") if a],
           "paths": paths(px, cyc)}
    prev = None
    if prev_dir:
        try:
            prev = json.load(open(os.path.join(prev_dir, "cycles.json"))).get("macro")
        except (OSError, ValueError):
            prev = None
    fresh = False
    if prev and prev.get("fetched_at"):
        age = (datetime.now(timezone.utc) - datetime.strptime(prev["fetched_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600
        fresh = age < MACRO_MAX_AGE_H
    if fresh:
        out["macro"] = prev
    else:
        try:
            out["macro"] = macro(px, cyc)
        except Exception as e:      # the macro block is optional: keep the last one, or publish without it
            print(f"macro data not refreshed: {e}")
            if prev:
                out["macro"] = prev
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "cycles.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"cycles.json written: {len(cyc)} cycles, macro {'yes' if 'macro' in out else 'no'}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
