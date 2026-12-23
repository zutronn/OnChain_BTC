#!/usr/bin/env python3
"""USDT and USDC supply, read from the issuers' own public figures. No third-party aggregator.

  USDT  Tether transparency data: tokens authorized, minus authorized-but-not-issued, minus quarantined (all chains)
  USDC  Circle's public stablecoin endpoint: total amount in circulation (all chains)

Writes <out>/stablecoins.json (latest reading) and appends one row per coin per UTC day to
<out>/stablecoins_daily.csv (append-only; the first reading of a day is kept).
Standard library only. Usage: python3 stablecoins.py <out_dir>
"""
import csv, datetime as dt, json, os, sys, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (onchainzones.com supply reader)"}
TETHER = "https://app.tether.to/transparency.json"
CIRCLE = "https://api.circle.com/v1/stablecoins"

def get(url, tries=4):
    last = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return json.loads(r.read())
        except Exception as e:
            last = e
            time.sleep(2 + 4 * k)
    raise RuntimeError(f"{url}: {last}")

def usdt():
    u = get(TETHER)["data"]["usdt"]
    part = lambda prefix: sum(float(v) for k, v in u.items() if k.startswith(prefix))
    authorized, not_issued, quarantined = part("totaltokens_"), part("reserve_balance_"), part("quarantined_")
    supply = authorized - not_issued - quarantined
    liabilities = float(u["total_liabilities"])
    # Tether states its own total; the two figures must agree
    if abs(supply / liabilities - 1) > 0.002:
        raise RuntimeError(f"USDT: chain sum {supply:.0f} differs from Tether's stated liabilities {liabilities:.0f}")
    by_chain = {k[len("totaltokens_"):]: float(v) - float(u.get("reserve_balance_" + k[len("totaltokens_"):], 0) or 0)
                - float(u.get("quarantined_" + k[len("totaltokens_"):], 0) or 0) for k, v in u.items() if k.startswith("totaltokens_")}
    return {"symbol": "USDT", "supply": supply, "source": TETHER, "by_chain": {k: v for k, v in sorted(by_chain.items(), key=lambda x: -x[1]) if v > 0}}

def usdc():
    for c in get(CIRCLE)["data"]:
        if c["symbol"] == "USDC":
            chains = {x["chain"]: float(x["amount"]) for x in c["chains"]}
            return {"symbol": "USDC", "supply": float(c["totalAmount"]), "source": CIRCLE,
                    "by_chain": dict(sorted(chains.items(), key=lambda x: -x[1]))}
    raise RuntimeError("USDC not in Circle's response")

def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    coins, problems = [], []
    for fn in (usdt, usdc):
        try:
            coins.append(fn())
        except Exception as e:
            problems.append(str(e))
    snap = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": now.date().isoformat(),
            "total": sum(c["supply"] for c in coins), "coins": coins, "problems": problems}
    json.dump(snap, open(os.path.join(out_dir, "stablecoins.json"), "w"), indent=1)
    path = os.path.join(out_dir, "stablecoins_daily.csv")
    have = {(r["day"], r["symbol"]) for r in csv.DictReader(open(path))} if os.path.exists(path) else set()
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(["day", "symbol", "supply_usd", "source", "generated_at"])
        for c in coins:
            if (snap["day"], c["symbol"]) not in have:
                w.writerow([snap["day"], c["symbol"], f"{c['supply']:.2f}", c["source"], snap["generated_at"]])
    print(" | ".join(f"{c['symbol']} {c['supply']/1e9:,.3f}B" for c in coins), "| problems", len(problems))
    return 1 if problems else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
