#!/usr/bin/env python3
"""Exchange daily closing prices for the backtest page: Bitstamp BTC/USD, UTC days.

Keeps <out>/closes.csv (day, close, volume). The first run fetches the whole history; later runs add the
days that have closed since. Days on which the market did not trade are left out (the page then uses the
price in the daily record). Standard library only. Usage: python3 prices.py <out_dir>
"""
import csv, datetime as dt, json, os, sys, time, urllib.request

API = "https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=86400&limit=1000&start={start}"
FIRST = dt.datetime(2011, 8, 18, tzinfo=dt.timezone.utc)

def get(url, tries=4):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (onchainzones.com price reader)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception as e:
            last = e
            time.sleep(2 + 4 * k)
    raise RuntimeError(f"{url}: {last}")

def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "closes.csv")
    have = {}
    if os.path.exists(path):
        have = {r["day"]: r for r in csv.DictReader(open(path))}
    today = dt.datetime.now(dt.timezone.utc).date()          # still open: never recorded
    start = FIRST if not have else dt.datetime.combine(dt.date.fromisoformat(max(have)) - dt.timedelta(days=7), dt.time(), dt.timezone.utc)
    t, end, added = int(start.timestamp()), int(dt.datetime.combine(today, dt.time(), dt.timezone.utc).timestamp()), 0
    while t < end:
        rows = get(API.format(start=t))["data"]["ohlc"]
        if not rows:
            break
        for r in rows:
            day = dt.datetime.fromtimestamp(int(r["timestamp"]), dt.timezone.utc).date()
            if day >= today or float(r["volume"]) == 0:
                continue
            key = day.isoformat()
            if key not in have:                               # a recorded close is never changed
                have[key] = {"day": key, "close": r["close"], "volume": r["volume"]}
                added += 1
        last = int(rows[-1]["timestamp"])
        if last < t:
            break
        t = last + 86400
        time.sleep(0.4)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["day", "close", "volume"])
        for key in sorted(have):
            w.writerow([key, have[key]["close"], have[key]["volume"]])
    print(f"closes: {len(have)} days, {added} added, last {max(have) if have else None}")

if __name__ == "__main__":
    main(sys.argv[1])
