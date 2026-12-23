#!/usr/bin/env python3
"""Listed exchange reserves: Bitcoin held in addresses that exchanges have published as their own.

Reads pipeline/exchange_sources.json, refreshes the "live" address lists from the exchanges themselves,
reads every address balance from the public chain, and writes
  <out>/exchanges.json        latest snapshot (per exchange totals, largest wallets, list details)
  <out>/reserves_daily.csv    one row per exchange per UTC day, append-only (the track record)
Standard library only. Usage: python3 exchanges.py <sources.json> <out_dir>
"""
import csv, datetime as dt, hashlib, json, os, random, re, sys, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (onchainzones.com reserves reader)"}
ADDR = re.compile(r"^(bc1[02-9ac-hj-np-z]{20,90}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$")

def get(url, tries=4, timeout=40):
    last = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network error or rate limit: wait and try again
            last = e
            time.sleep(2 + 4 * k)
    raise RuntimeError(f"{url[:90]}: {last}")

def live_list(ex):
    if ex["kind"] == "binance_por_api":
        rows = json.loads(get(ex["source_url"]))["data"]
        a = [r["address"] for r in rows if r.get("network") == "BTC"]
        return a + ex.get("extra", [])
    if ex["kind"] == "bitfinex_pub_txt":
        out = []
        for line in get(ex["source_url"]).decode().splitlines():
            parts = line.split(" - ", 1)
            if len(parts) == 2 and parts[1].strip().upper().startswith("BTC "):
                out.append(parts[0].strip())
        return out
    raise ValueError(ex["kind"])

def balances_blockchain_info(addrs):
    """Many addresses per call. Returns {address: (satoshi, tx_count)}."""
    out = {}
    for i in range(0, len(addrs), 40):
        chunk = addrs[i:i + 40]
        d = json.loads(get("https://blockchain.info/balance?active=" + "|".join(chunk)))
        for a in chunk:
            out[a] = (int(d[a]["final_balance"]), int(d[a]["n_tx"]))
        time.sleep(0.35)
    return out

def balance_esplora(addr, host="https://blockstream.info/api"):
    d = json.loads(get(f"{host}/address/{addr}"))
    c = d["chain_stats"]
    return int(c["funded_txo_sum"]) - int(c["spent_txo_sum"]), int(c["tx_count"])

def supply_at(height):
    """Coins issued up to and including a block height (ignores provably lost coins)."""
    total, sub, h = 0, 50 * 10**8, height + 1
    while h > 0 and sub > 0:
        n = min(h, 210000)
        total += n * sub
        h -= n
        sub //= 2
    return total

def main(src_path, out_dir):
    cfg = json.load(open(src_path))
    os.makedirs(out_dir, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    height = int(get("https://blockstream.info/api/blocks/tip/height"))
    lists, problems = {}, []
    os.makedirs(os.path.join(out_dir, "lists"), exist_ok=True)
    for ex in cfg["exchanges"]:
        keep = os.path.join(out_dir, "lists", ex["slug"] + ".json")
        if ex["list"] == "live":
            try:
                a = live_list(ex)
                if not a:
                    raise RuntimeError("empty list")
                json.dump(sorted(set(a)), open(keep, "w"), indent=0)
            except Exception as e:
                # the exchange's endpoint could not be read: use the last list it gave us, so the day is not lost
                a = json.load(open(keep)) if os.path.exists(keep) else ex.get("fallback_addresses", [])
                problems.append(f"{ex['slug']}: list not refreshed, last known list used ({e})")
        else:
            a = ex["addresses"]
        a = sorted({x for x in a if ADDR.match(x)})
        if a:
            lists[ex["slug"]] = a
    every = sorted({a for l in lists.values() for a in l})
    bal = balances_blockchain_info(every)
    # second source on a random sample: the two public readers must agree (activity between the two reads aside)
    sample = random.Random(height).sample(every, min(25, len(every)))
    differ = []
    for a in sample:
        try:
            s2, _ = balance_esplora(a)
            if s2 != bal[a][0]:
                differ.append({"address": a, "first": bal[a][0], "second": s2})
        except Exception as e:
            problems.append(f"second reader failed for {a[:12]}: {e}")
        time.sleep(0.15)
    supply = supply_at(height)
    rows = []
    for ex in cfg["exchanges"]:
        a = lists.get(ex["slug"])
        if not a:
            continue
        sat = sum(bal[x][0] for x in a)
        top = sorted(a, key=lambda x: -bal[x][0])[:5]
        rows.append({
            "slug": ex["slug"], "name": ex["name"], "list": ex["list"], "page_url": ex.get("page_url", ""),
            "addresses": len(a), "funded_addresses": sum(1 for x in a if bal[x][0] > 0),
            "btc": sat / 1e8, "share_of_supply": sat / supply,
            "list_hash": hashlib.sha256("\n".join(a).encode()).hexdigest()[:12],
            "largest": [{"address": x, "btc": bal[x][0] / 1e8} for x in top if bal[x][0] > 0],
        })
    rows.sort(key=lambda r: -r["btc"])
    total = sum(r["btc"] for r in rows)
    snap = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": now.date().isoformat(), "block_height": height,
            "supply_btc": supply / 1e8, "total_btc": total, "share_of_supply": total * 1e8 / supply,
            "exchanges": rows, "sample_checked": len(sample), "sample_differences": differ, "problems": problems}
    json.dump(snap, open(os.path.join(out_dir, "exchanges.json"), "w"), indent=1)
    # append-only daily record: the first snapshot of a UTC day is kept, later runs that day do not rewrite it
    path = os.path.join(out_dir, "reserves_daily.csv")
    have = set()
    if os.path.exists(path):
        have = {(r["day"], r["slug"]) for r in csv.DictReader(open(path))}
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(["day", "slug", "btc", "addresses", "list", "list_hash", "block_height", "generated_at"])
        for r in rows:
            if (snap["day"], r["slug"]) not in have:
                w.writerow([snap["day"], r["slug"], f"{r['btc']:.8f}", r["addresses"], r["list"], r["list_hash"], height, snap["generated_at"]])
    print(f"block {height} | exchanges {len(rows)} | addresses {len(every)} | total {total:,.0f} BTC = {100*snap['share_of_supply']:.2f}% of supply | sample {len(sample)} differences {len(differ)} | problems {len(problems)}")
    return snap

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
