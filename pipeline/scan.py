#!/usr/bin/env python3
"""BTC on-chain indicator pipeline built on free data only.

Data: Bitview / Bitcoin Research Kit public API (data CC BY 4.0, https://bitview.space),
      alternative.me Crypto Fear & Greed Index (attribution required next to the data).
Rules are the published thresholds backtested in the Project E ranking sheet. Facts only: an
indicator being inside a historical zone is a statistic, not advice.

Usage:
  python3 scan.py --out OUTDIR                 fetch, compute, write indicators.csv / history.csv / meta.json
  python3 scan.py --out OUTDIR --validate CSV  also compare against the ranking sheet's master.csv
  python3 scan.py --out OUTDIR --site SITEDIR  also write the dashboard's data files (SITEDIR/data/*.json)
"""
import argparse, io, json, os, subprocess, sys, time
import numpy as np
import pandas as pd

BV = "https://bitview.space/api"
SERIES = [
    "price_close", "market_cap", "circulating_supply", "realized_cap", "realized_price", "mvrv", "nupl",
    "true_market_mean", "sth_realized_price", "lth_realized_price", "supply_in_profit_share",
    "supply_in_loss_share", "cvdd", "balanced_price", "delta_price", "terminal_price", "reserve_risk",
    "rhodl_ratio", "puell_multiple", "sopr_24h", "lth_sopr_24h", "vocdd_sum_1m", "vocdd_sum_1y", "hashrate_sma_1m",
    "hashrate_sma_2m", "thermo_cap", "price_sma_200d", "price_sma_200w", "price_sma_111d", "price_sma_350d",
    "price_sma_2y", "lth_supply",
]
EVENT_DAYS = 7          # an event rule (a cross) counts as "on" for this many days
ADAPT_WIN, ADAPT_MIN = 1461, 730


def http(url, tries=4):
    for i in range(tries):
        try:
            import requests
            r = requests.get(url, timeout=120)
            if r.status_code == 200 and r.text:
                return r.text
        except Exception:
            pass
        try:
            r = subprocess.run(["curl", "-sS", "-m", "120", "--compressed", url], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout and not r.stdout.lstrip().startswith('{"error"'):
                return r.stdout
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    raise RuntimeError("download failed: " + url)


def fetch_bitview():
    frames = []
    for i in range(0, len(SERIES), 2):      # the API caps the weight of one request
        chunk = SERIES[i:i + 2]
        txt = http(f"{BV}/series/bulk?series=date,{','.join(chunk)}&index=day1&format=csv")
        df = pd.read_csv(io.StringIO(txt))
        df = df[df["date"].notna()].drop_duplicates("date").set_index("date")
        frames.append(df)
    d = pd.concat(frames, axis=1)
    d.index = pd.to_datetime(d.index)
    d = d.sort_index().apply(pd.to_numeric, errors="coerce")
    sync = json.loads(http(f"{BV}/server/sync"))
    return d[d["price_close"].notna()], sync


def fetch_fng():
    try:
        j = json.loads(http("https://api.alternative.me/fng/?limit=0&format=json"))
        s = pd.Series({pd.Timestamp(int(x["timestamp"]), unit="s").normalize(): float(x["value"]) for x in j["data"]})
        return s.sort_index()
    except Exception:
        return pd.Series(dtype=float)


def event_zone(ev, n=EVENT_DAYS):
    return ev.astype(float).rolling(n, min_periods=1).max().fillna(0) > 0


def aq(o, q):
    return o.rolling(ADAPT_WIN, min_periods=ADAPT_MIN).quantile(q)


def build(d, fng):
    """Return (list of indicator specs, price series)."""
    p = d["price_close"]
    idx = d.index
    age = pd.Series((idx - pd.Timestamp("2009-01-03")).days.astype(float), index=idx)
    mc, rc, S = d["market_cap"], d["realized_cap"], d["circulating_supply"]
    I = []

    def add(key, name, family, score, v, lo=None, hi=None, lo_txt="", hi_txt="", lo_line=None, hi_line=None,
            fmt="0.00", creator="", note="", live=None):
        v = v.replace([np.inf, -np.inf], np.nan)
        I.append(dict(key=key, name=name, family=family, score=score, v=v,
                      lo=None if lo is None else lo.fillna(False).astype(bool),
                      hi=None if hi is None else hi.fillna(False).astype(bool),
                      lo_txt=lo_txt, hi_txt=hi_txt, lo_line=lo_line, hi_line=hi_line, fmt=fmt,
                      creator=creator, note=note, live=live))

    A, B, C, D_, E = "Cost basis", "Coin age and spending", "Miners", "Price only", "Sentiment"

    z = (mc - rc) / mc.expanding(min_periods=365).std()
    add("mvrv_z", "MVRV Z-Score", A, 68.1, z, z < 0, z > 7, "below 0", "above 7", 0, 7,
        creator="Awe & Wonder / LookIntoBitcoin", live=("lin", S / mc.expanding(min_periods=365).std(), -rc / mc.expanding(min_periods=365).std()))
    aviv = p / d["true_market_mean"]
    mu, sd = aviv.expanding(min_periods=730).mean(), aviv.expanding(min_periods=730).std()
    add("aviv", "AVIV Ratio (price / True Market Mean)", A, 66.7, aviv, aviv < mu - sd, aviv > mu + 2 * sd,
        "below its long-run mean minus 1 sd", "above its long-run mean plus 2 sd", mu - sd, mu + 2 * sd,
        creator="Glassnode and ARK Invest (Cointime Economics)", live="ratio")
    mv = d["mvrv"]
    add("mvrv", "MVRV Ratio (price / Realized Price)", A, 65.2, mv, mv < 1, mv > 3.7, "below 1", "above 3.7", 1, 3.7,
        creator="Murad Mahmudov and David Puell", live="ratio")
    sip = d["supply_in_profit_share"]
    add("sip", "Percent Supply in Profit", A, 62.4, sip, sip <= 50, sip >= 95, "50% or less", "95% or more", 50, 95,
        fmt="0.0", creator="Glassnode")
    sil = d["supply_in_loss_share"]
    add("sil", "Supply in Loss (share of supply)", A, 62.4, sil, sil > 50, sil < 5, "above 50%", "below 5%", 50, 5,
        fmt="0.0", creator="Coin Metrics / Messari chart")
    nu = d["nupl"]
    add("nupl", "NUPL (Net Unrealized Profit/Loss)", A, 56.0, nu, nu < 0, nu > 0.75, "below 0", "above 0.75", 0, 0.75,
        creator="Adamant Capital", live="inv")
    rh = d["rhodl_ratio"]
    add("rhodl", "RHODL Ratio", B, 55.2, rh, rh < 350, rh > 50000, "below 350", "above 50,000", 350, 50000, fmt="0",
        creator="Philip Swift")
    may = p / d["price_sma_200d"]
    add("mayer", "Mayer Multiple (price / 200-day average)", D_, 53.2, may, may < 0.8, may > 2.4, "below 0.8",
        "above 2.4", 0.8, 2.4, creator="Trace Mayer", live="ratio")
    pu = d["puell_multiple"]
    add("puell", "Puell Multiple", C, 52.8, pu, pu < 0.5, pu > 4, "below 0.5", "above 4", 0.5, 4, creator="David Puell")
    vdd = (d["vocdd_sum_1m"] / 30) / (d["vocdd_sum_1y"] / 365) * S / 21e6
    add("vdd", "VDD Multiple (30-day / 365-day value days destroyed)", B, 49.9, vdd, vdd < 0.75, vdd > 2.9,
        "below 0.75", "above 2.9", 0.75, 2.9, creator="TXMC / Checkonchain")
    cv = p / d["cvdd"]
    add("cvdd", "Price / CVDD", B, 48.2, cv, cv <= 1.15, None, "price within 15% of CVDD or below", "", 1.15, None,
        creator="Willy Woo", live="ratio")
    y2 = p / d["price_sma_2y"]
    add("ma2y", "2-Year MA Multiplier (price / 2-year average)", D_, 46.9, y2, y2 < 1, y2 > 5, "below 1", "above 5",
        1, 5, creator="Philip Swift", live="ratio")
    sm = p / d["sth_realized_price"]
    smu, ssd = sm.expanding(min_periods=730).mean(), sm.expanding(min_periods=730).std()
    add("sth_mvrv", "STH-MVRV (price / short-term holder cost basis)", A, 45.3, sm, sm < 0.8, sm > smu + 2 * ssd,
        "below 0.8", "above its long-run mean plus 2 sd", 0.8, smu + 2 * ssd, creator="Glassnode", live="ratio")
    bp = p / d["balanced_price"]
    add("balanced", "Price / Balanced Price", B, 42.9, bp, bp < 1, None, "price below Balanced Price", "", 1, None,
        creator="David Puell", live="ratio")
    roi = (p / p.shift(365) - 1) * 100
    add("roi1y", "ROI 1 Year (%)", D_, 41.3, roi, roi <= aq(roi, 0.025), roi >= aq(roi, 0.975),
        "at or below its own 4-year 2.5th percentile", "at or above its own 4-year 97.5th percentile",
        aq(roi, 0.025), aq(roi, 0.975), fmt="0.0", creator="Coin Metrics chart", live=("lin", 100 / p.shift(365), -100.0))
    K = [2.9, 2.886, 2.872, 2.859, 2.845, 2.8295, 2.815, 2.801, 2.788, 2.775]
    Cc = [1400, 1375, 1350, 1320, 1293, 1275, 1250, 1225, 1200, 1175]
    n = pd.Series((idx - pd.Timestamp("2012-01-01")).days.astype(float), index=idx)
    ok = n >= 0
    lines = [pd.Series(np.where(ok, 10 ** (k * np.log(np.where(ok, n, 0) + c) - 19.463), np.nan), index=idx)
             for k, c in zip(K, Cc)]
    band = pd.Series(9.0, index=idx)
    for i in range(8, -1, -1):
        band[p > np.sqrt(lines[i] * lines[i + 1])] = i
    band[~ok] = np.nan
    add("rainbow", "Rainbow Chart band (original curve; 0 = hottest, 9 = coldest)", D_, 40.6, band, band >= 7,
        band <= 1, "band 7 or colder", "band 1 or hotter", 7, 1, fmt="0", creator="Blockchaincenter")
    lm = p / d["lth_realized_price"]
    add("lth_cb", "Price / long-term holder cost basis", A, 40.5, lm, lm < 1, None, "price below LTH cost basis", "",
        1, None, creator="Glassnode", live="ratio")
    rr = d["reserve_risk"]
    add("reserve_risk", "Reserve Risk", B, 40.3, rr, rr < 0.0026, rr > 0.02, "below 0.0026", "above 0.02", 0.0026,
        0.02, fmt="0.0000", creator="Hans Hauge")
    gma = np.exp(np.log(p).rolling(200).mean())
    ahr = (p / gma) * (p / (10 ** (5.84 * np.log10(age) - 17.01)))
    add("ahr999", "AHR999 index", D_, 39.2, ahr, ahr < 0.45, None, "below 0.45", "", 0.45, None, creator="ahr999")
    w200 = p / d["price_sma_200w"]
    add("wma200", "Price / 200-week average", D_, 35.7, w200, w200 < 1, None, "price below the 200-week average", "",
        1, None, creator="community", live="ratio")
    mom = mv / mv.rolling(365).mean()
    up = (mom > 1) & (mom.shift(1) <= 1)
    dn = (mom < 1) & (mom.shift(1) >= 1)
    add("mvrv_mom", "MVRV Momentum (MVRV / its 365-day average)", A, 34.7, mom, event_zone(up), event_zone(dn),
        "crossed above 1 in the last 7 days", "crossed below 1 in the last 7 days", 1, 1, creator="Checkonchain")
    ls7 = d["lth_sopr_24h"].rolling(7).mean()
    add("lth_sopr", "LTH-SOPR (7-day average)", B, 33.9, ls7, ls7 < 1, None, "below 1", "", 1, None, creator="Glassnode")
    dp = p / d["delta_price"]
    add("delta", "Price / Delta Price", A, 32.1, dp, dp <= 1.15, None, "price within 15% of Delta Price or below", "",
        1.15, None, creator="David Puell", live="ratio")
    rc30 = (rc / rc.shift(30) - 1) * 100
    add("rcap30", "Realized Cap 30-day change (%)", A, 30.5, rc30, rc30 < 0, None, "below 0", "", 0, None, fmt="0.00",
        creator="Glassnode")
    so7 = d["sopr_24h"].ewm(span=7, adjust=False).mean()
    add("sopr", "SOPR (7-day EMA)", B, 29.4, so7, so7 < 1, None, "below 1", "", 1, None, fmt="0.000",
        creator="Renato Shirakashi")
    pi = d["price_sma_111d"] / (2 * d["price_sma_350d"])
    add("pi", "Pi Cycle Top (111-day / 2 x 350-day average)", D_, 28.1, pi, None,
        event_zone((pi > 1) & (pi.shift(1) <= 1)), "", "crossed above 1 in the last 7 days", None, 1,
        creator="Philip Swift")
    tm = mc / d["thermo_cap"]
    add("thermo", "Thermocap Multiple (market cap / cumulative miner revenue)", C, 25.9, tm, tm <= aq(tm, 0.025),
        tm >= aq(tm, 0.975), "at or below its own 4-year 2.5th percentile",
        "at or above its own 4-year 97.5th percentile", aq(tm, 0.025), aq(tm, 0.975), creator="Nic Carter")
    top_price = 35 * mc.expanding().mean() / S
    tp = p / top_price
    add("top_price", "Price / Top Price", A, 24.4, tp, None, tp >= 0.85, "", "price within 15% of Top Price or above",
        None, 0.85, creator="Willy Woo", live="ratio")
    h30, h60 = d["hashrate_sma_1m"], d["hashrate_sma_2m"]
    cross = (h30 > h60) & (h30.shift(1) <= h60.shift(1))
    p10, p20 = p.rolling(10).mean(), p.rolling(20).mean()
    rec = pd.Series(False, index=idx)
    for t in cross[cross].index:
        w = (p10 > p20)[t: t + pd.Timedelta(days=90)]
        if w.any():
            rec[w[w].index[0]] = True
    add("hash_ribbons", "Hash Ribbons (30-day / 60-day hash rate)", C, 23.2, h30 / h60, event_zone(rec), None,
        "recovery cross confirmed by price 10-day above 20-day average, last 7 days", "", 1, None, fmt="0.000",
        creator="Charles Edwards")
    ldd = (d["lth_supply"] / d["lth_supply"].cummax() - 1) * 100
    add("lth_dd", "LTH supply drawdown from peak (%)", B, 23.1, ldd, None, ldd <= -15, "", "at or below -15%", None,
        -15, fmt="0.0", creator="Glassnode data")
    if len(fng):
        f = fng.reindex(idx).ffill(limit=3)
        add("fng", "Crypto Fear & Greed Index (alternative.me)", E, None, f, f <= 10, f >= 90, "10 or lower",
            "90 or higher", 10, 90, fmt="0", creator="alternative.me",
            note="Source: alternative.me Crypto Fear & Greed Index. Not ranked: history starts in 2018.")
    return I, p


# Median absolute difference against the ranking sheet's own series, 2013 on (measured 2026-12-06).
CHECK = {"mvrv": 0.25, "nupl": 0.41, "aviv": 0.22, "sip": 0.0, "sth_mvrv": 0.21, "lth_cb": 0.22, "reserve_risk": 0.80,
         "rhodl": 0.02, "vdd": 1.15, "puell": 1.17, "cvdd": 0.70, "mayer": 0.35, "hash_ribbons": 0.25, "sopr": 1.21,
         "mvrv_z": 4.84, "delta": 2.80, "lth_sopr": 6.66, "balanced": 9.87}


def intervals(mask):
    """Runs of True as [first_day, last_day] pairs."""
    if mask is None:
        return []
    m = mask.astype(bool).values
    if not m.any():
        return []
    edge = np.diff(np.concatenate([[0], m.astype(int), [0]]))
    st, en = np.where(edge == 1)[0], np.where(edge == -1)[0] - 1
    ix = mask.index
    return [[ix[a].strftime("%Y-%m-%d"), ix[b].strftime("%Y-%m-%d")] for a, b in zip(st, en)]


def sig(x, n=5):
    if x is None or pd.isna(x) or not np.isfinite(x):
        return None
    x = float(x)
    return 0.0 if x == 0 else float(f"{x:.{n}g}")


def write_site(site, I, hist, rows, meta):
    """JSON files for the static dashboard page (data/indicators.json, data/history.json)."""
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    cut = hist.index[-1] - pd.Timedelta(days=730)
    old = hist[hist.index <= cut]
    keep = pd.concat([old[old.index.dayofweek == 6], hist[hist.index > cut]])
    out = {"dates": [t.strftime("%Y-%m-%d") for t in keep.index], "series": {}, "lines": {}}
    for c in keep.columns:
        vals = [sig(v) for v in keep[c].values]
        if "__" in c:
            k, nm = c.split("__")
            out["lines"].setdefault(k, {})[nm] = vals
        elif c in ("price", "undervalued_count", "overheated_count"):
            out[c] = vals
        else:
            out["series"][c] = vals
    json.dump(out, open(os.path.join(site, "data", "history.json"), "w"), separators=(",", ":"))
    inds = []
    for ind, r in zip(I, rows):
        r = dict(r)
        r["lo_iv"], r["hi_iv"] = intervals(ind["lo"][hist.index[0]:] if ind["lo"] is not None else None), \
            intervals(ind["hi"][hist.index[0]:] if ind["hi"] is not None else None)
        r["has_lo"], r["has_hi"] = ind["lo"] is not None, ind["hi"] is not None
        r["check_pct"] = CHECK.get(ind["key"])
        r["live"] = live_spec(ind, hist["price"])
        inds.append(r)
    json.dump({"meta": meta, "indicators": inds}, open(os.path.join(site, "data", "indicators.json"), "w"),
              separators=(",", ":"))


def live_spec(ind, p):
    """Constants that let the page recompute a reading at a live price P, holding the on-chain inputs at this
    snapshot: ratio = P / den, inv = 1 - c / P, lin = a * P + b. None when the reading is not a simple function of P."""
    kind, v, P = ind.get("live"), ind["v"].iloc[-1], float(p.iloc[-1])
    if kind is None or pd.isna(v) or not P > 0:
        return None
    if kind == "ratio":
        return {"k": "ratio", "den": sig(P / float(v), 8)} if float(v) != 0 else None
    if kind == "inv":
        return {"k": "inv", "c": sig((1 - float(v)) * P, 8)}
    last = lambda x: float(x.iloc[-1]) if isinstance(x, pd.Series) else float(x)
    a, b = last(kind[1]), last(kind[2])
    return {"k": "lin", "a": sig(a, 8), "b": sig(b, 8)} if np.isfinite(a) and np.isfinite(b) else None


def streak(mask):
    """Days in the current run of True, and the run's first day."""
    if mask is None or not len(mask) or not bool(mask.iloc[-1]):
        return 0, ""
    off = (~mask)[::-1]
    k = int(off.values.argmax()) if off.any() else len(mask)
    return k, mask.index[-k].strftime("%Y-%m-%d")


def run(out, validate=None, site=None):
    d, sync = fetch_bitview()
    fng = fetch_fng()
    I, p = build(d, fng)
    last = d.index[-1]
    rows = []
    lo_cnt = pd.Series(0, index=d.index)
    hi_cnt = pd.Series(0, index=d.index)
    lo_n = hi_n = 0
    changes = []
    hist = pd.DataFrame({"price": p})
    for ind in I:
        v = ind["v"]
        lo, hi = ind["lo"], ind["hi"]
        if lo is not None:
            lo_cnt += lo.astype(int); lo_n += 1
        if hi is not None:
            hi_cnt += hi.astype(int); hi_n += 1
        lo_on = bool(lo.iloc[-1]) if lo is not None else False
        hi_on = bool(hi.iloc[-1]) if hi is not None else False
        zone = "Undervalued zone" if lo_on else ("Overheated zone" if hi_on else "Neutral")
        lo_p = bool(lo.iloc[-2]) if lo is not None else False
        hi_p = bool(hi.iloc[-2]) if hi is not None else False
        zone_prev = "Undervalued zone" if lo_p else ("Overheated zone" if hi_p else "Neutral")
        if zone != zone_prev:
            changes.append(f"{ind['name']}: {zone_prev} -> {zone}")
        days, since = streak(lo if lo_on else (hi if hi_on else None))

        def line(x):
            if x is None:
                return ""
            x = x.iloc[-1] if isinstance(x, pd.Series) else x
            return "" if pd.isna(x) else round(float(x), 6)
        rows.append(dict(key=ind["key"], indicator=ind["name"], family=ind["family"],
                         backtest_score="" if ind["score"] is None else ind["score"],
                         value=None if pd.isna(v.iloc[-1]) else round(float(v.iloc[-1]), 6), zone=zone,
                         days_in_zone=days, in_zone_since=since,
                         undervalued_rule=ind["lo_txt"], overheated_rule=ind["hi_txt"],
                         undervalued_line=line(ind["lo_line"]), overheated_line=line(ind["hi_line"]),
                         created_by=ind["creator"], note=ind["note"], fmt=ind["fmt"]))
        hist[ind["key"]] = v
        for nm, ln in (("lo", ind["lo_line"]), ("hi", ind["hi_line"])):
            if isinstance(ln, pd.Series):
                hist[f"{ind['key']}__{nm}"] = ln
    hist["undervalued_count"] = lo_cnt
    hist["overheated_count"] = hi_cnt
    hist = hist[hist.index >= "2011-01-01"]
    os.makedirs(out, exist_ok=True)
    ind_df = pd.DataFrame(rows)
    ind_df.to_csv(os.path.join(out, "indicators.csv"), index=False)
    hist.round(6).to_csv(os.path.join(out, "history.csv"), index_label="date")
    meta = dict(as_of_day=last.strftime("%Y-%m-%d"), day_is_complete=False, price=float(p.iloc[-1]),
                block_height=sync.get("computed_height"), last_block_at=sync.get("last_indexed_at"),
                blocks_behind=sync.get("blocks_behind"),
                undervalued_on=int(lo_cnt.iloc[-1]), undervalued_rules=lo_n,
                overheated_on=int(hi_cnt.iloc[-1]), overheated_rules=hi_n,
                changes_since_previous_day=changes,
                generated_at=pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                sources=["Bitview / Bitcoin Research Kit (CC BY 4.0)", "alternative.me Crypto Fear & Greed Index"])
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=1)
    print(json.dumps(meta))
    if site:
        write_site(site, I, hist, rows, meta)
    if validate:
        m = pd.read_csv(validate, index_col=0, parse_dates=True)
        mage = pd.Series((m.index - pd.Timestamp("2009-01-03")).days.astype(float), index=m.index)
        mrc = m["mcap"] / m["mvrv"]
        ref = {
            "price": m["price"], "mvrv": m["mvrv"], "nupl": 1 - 1 / m["mvrv"],
            "mvrv_z": (m["mcap"] - mrc) / m["mcap"].expanding(min_periods=365).std(),
            "aviv": m["price"] / m["true_market_mean"], "sip": m["pct_supply_profit"] * 100,
            "sth_mvrv": m["price"] / m["sth_cost_basis"], "lth_cb": m["price"] / m["lth_cost_basis"],
            "reserve_risk": m["reserve_risk"], "rhodl": m["rhodl"] * mage, "vdd": m["vdd_multiple"],
            "puell": m["iss_usd"] / m["iss_usd"].rolling(365).mean(),
            "cvdd": m["price"] / ((m["vocdd"] * m["supply"]).fillna(0).cumsum() / (mage * 6e6)),
            "balanced": m["price"] / m["balanced_price"], "delta": m["price"] / m["delta_price_coc"],
            "sopr": m["sopr_7d"], "lth_sopr": m["lth_sopr"].rolling(7).mean(),
            "hash_ribbons": m["hr30_coc"] / m["hr60_coc"], "mayer": m["price"] / m["price"].rolling(200).mean(),
        }
        print(f"{'key':13s} {'n':>5s} {'med|%diff|':>10s} {'p95':>7s} {'corr':>6s} {'ours':>10s} {'sheet':>10s}  (2013-01-01 on, last common day)")
        for k, r in ref.items():
            a = hist[k] if k in hist else None
            if a is None:
                continue
            j = pd.concat([a, r], axis=1, keys=["a", "r"], sort=True).dropna()
            j = j[(j.index >= "2013-01-01") & (j["r"].abs() > 1e-12)]
            if not len(j):
                print(f"{k:13s} no overlap"); continue
            pct = ((j["a"] - j["r"]) / j["r"]).abs() * 100
            print(f"{k:13s} {len(j):5d} {pct.median():10.2f} {pct.quantile(.95):7.2f} {j['a'].corr(j['r']):6.3f} {j['a'].iloc[-1]:10.4f} {j['r'].iloc[-1]:10.4f}")
    return ind_df, hist, meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--validate")
    ap.add_argument("--site", help="also write data/indicators.json and data/history.json under this folder")
    a = ap.parse_args()
    run(a.out, a.validate, a.site)
