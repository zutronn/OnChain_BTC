"""Append-only daily record of every indicator, so anyone can backtest later.

The "data" branch is overwritten every 10 minutes and its history is recomputed from scratch on every run,
so it cannot show what the site actually said on a past day. This file keeps that record: one row per UTC day
(price, rules in zone, signal levels) and one row per day per indicator (value, in zone or not, the lines),
written once and never changed, on the "archive" branch. A database (Supabase) copies it from there.

Each day carries a "source":
  backfill    recomputed for the past with the rules of the day the archive was created (in-sample)
  live        exactly what was published at that day's close, with the rules in force that day (point in time)
  recomputed  a close that was missed (pipeline down); recomputed afterwards with the rules of that later day

Usage:
  python pipeline/archive.py due   NEW_DIR PREV_DIR                 is there something to record? -> $GITHUB_OUTPUT due=true|false
  python pipeline/archive.py write WORK_DIR NEW_DIR PREV_DIR ARCH   add missing days to the archive checkout ARCH
    WORK_DIR  scan.py --out folder (history.csv: every day since 2011, recomputed)
    NEW_DIR   folder with the new indicators.json      PREV_DIR  folder with the published one
"""
import csv
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import message

RAW = "https://raw.githubusercontent.com/zutronn/onchain_btc/archive/"
# Read-only status row of the database copy. Publishable key (the same one the website ships); safe to expose.
DB_STATUS = "https://hpmsfedygdbuihzhjrbk.supabase.co/rest/v1/archive_status?select=*"
DB_KEY = "sb_publishable_kD3ept03_El7QiGlHsxjTw_IS-9dGWB"
CHECK_HOURS = (3, 15)       # UTC hours at which the record is checked (11:00 and 23:00 Hong Kong)
LIVE_AFTER_HOUR = 23        # a snapshot counts as the day's close only if generated in the day's last hour or later

SUMMARY = ["day", "price", "undervalued_on", "undervalued_rules", "undervalued_avail", "overheated_on",
           "overheated_rules", "overheated_avail", "buy_level", "sell_level", "source", "rules_version",
           "block_height", "generated_at", "pipeline_commit"]
IND = ["day", "key", "value", "undervalued", "overheated", "undervalued_line", "overheated_line"]

README = """# On-chain Zones: daily record

One row per UTC day since 2011 for 31 Bitcoin on-chain indicators: the value, whether its published
undervalued / overheated rule was on, and how many rules were on in total. Rows are added once a day after the
close (00:00 UTC) and never edited, so the commit history of this branch is the timestamp of each reading.
Statistics only; not financial advice.

| File | Content |
|---|---|
| `daily/summary.csv` | One row per day: price, rules in zone, signal levels, source. |
| `daily/indicators-YYYY.csv` | One row per day per indicator: value, in zone or not, the two lines. |
| `rules/<version>.json` | The rule set behind a `rules_version`: every indicator's rule text and the signal levels. |
| `manifest.json` | Row counts and the last recorded day. |

## Columns

`summary.csv`
- `price`: BTC close in USD (Bitview on-chain price).
- `undervalued_on` / `undervalued_rules`: rules in the undervalued zone, out of how many rules exist (for example 19 of 28).
- `overheated_on` / `overheated_rules`: the same for the overheated zone.
- `undervalued_avail` / `overheated_avail`: rules that had enough data to be evaluated that day. Early years have fewer.
- `buy_level`, `sell_level`: 0 none, 1 watch, 2 zone, 3 strong zone. The thresholds are in the rules file.
- `source`: see below. `rules_version`: file name in `rules/`. `pipeline_commit`: commit of the code that wrote the row.
- `block_height`, `generated_at`: the snapshot behind a `live` row.

`indicators-YYYY.csv`
- `key`: indicator id (names are in the rules file). `value`: the reading.
- `undervalued`, `overheated`: 1 rule on, 0 off, empty when the indicator has no rule on that side.
- `undervalued_line`, `overheated_line`: the threshold that day (some lines move over time).

## Source: which rows are out-of-sample

- `backfill`: recomputed for the past with the rules of the day this archive was created. In-sample: the rules were
  chosen knowing this history.
- `live`: exactly what was published at that day's close, with the rules in force on that day. Point in time.
- `recomputed`: a close the pipeline missed, recomputed afterwards.

For an honest forward test use `source == "live"` only.

```python
import pandas as pd
base = "https://raw.githubusercontent.com/zutronn/onchain_btc/archive/daily/"
days = pd.read_csv(base + "summary.csv", parse_dates=["day"])
ind = pd.concat(pd.read_csv(f"{base}indicators-{y}.csv", parse_dates=["day"]) for y in range(2011, days.day.dt.year.max() + 1))
```

Sources: Bitview / Bitcoin Research Kit (data CC BY 4.0, https://bitview.space) and the alternative.me Crypto
Fear & Greed Index. Code: https://github.com/zutronn/onchain_btc (`pipeline/scan.py`, `pipeline/archive.py`).
"""


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def num(x):
    """A JSON number (or "" / None) as short text."""
    if x is None or x == "":
        return ""
    return repr(float(x))


def level(on, levels):
    return sum(1 for at, _ in levels if on >= at)


def day_range(a, b):
    """Every day from a to b inclusive, as text."""
    d, end = date.fromisoformat(a), date.fromisoformat(b)
    while d <= end:
        yield d.isoformat()
        d += timedelta(days=1)


def ruleset(snap):
    """(version, definition) of the rules a snapshot was computed with. The version is a hash of the rule texts
    and the signal levels, so it changes whenever a threshold, a level or the list of indicators changes."""
    inds = [{"key": x["key"], "name": x["indicator"], "family": x["family"], "created_by": x["created_by"],
             "undervalued_rule": x["undervalued_rule"] if x["has_lo"] else None,
             "overheated_rule": x["overheated_rule"] if x["has_hi"] else None} for x in snap["indicators"]]
    body = {"buy_levels": [at for at, _ in message.BUY_LEVELS], "sell_levels": [at for at, _ in message.SELL_LEVELS],
            "undervalued_rules": snap["meta"]["undervalued_rules"], "overheated_rules": snap["meta"]["overheated_rules"],
            "indicators": inds}
    ver = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:8]
    return ver, body


def live_rows(snap, commit):
    """The published snapshot of a day as (summary row, indicator rows)."""
    m, day = snap["meta"], snap["meta"]["as_of_day"]
    ver, _ = ruleset(snap)
    rows, lo_n, hi_n, lo_av, hi_av = [], 0, 0, 0, 0
    for x in snap["indicators"]:
        lo = x["has_lo"] and bool(x["lo_iv"]) and x["lo_iv"][-1][1] == day
        hi = x["has_hi"] and bool(x["hi_iv"]) and x["hi_iv"][-1][1] == day
        rows.append([x, lo, hi])
        lo_n, hi_n = lo_n + lo, hi_n + hi
        has_v = x["value"] is not None
        lo_av += bool(x["has_lo"] and has_v and x["undervalued_line"] != "")
        hi_av += bool(x["has_hi"] and has_v and x["overheated_line"] != "")
    if (lo_n, hi_n) != (m["undervalued_on"], m["overheated_on"]):   # should not happen; the published zone wins
        print(f"warning: {day} flags from intervals ({lo_n}, {hi_n}) differ from the published counts; using zones")
        for r in rows:
            r[1], r[2] = r[0]["zone"] == "Undervalued zone", r[0]["zone"] == "Overheated zone"
    ind = [[day, x["key"], num(x["value"]), ("1" if lo else "0") if x["has_lo"] else "",
            ("1" if hi else "0") if x["has_hi"] else "", num(x["undervalued_line"]) if x["has_lo"] else "",
            num(x["overheated_line"]) if x["has_hi"] else ""] for x, lo, hi in rows]
    summ = [day, num(m["price"]), m["undervalued_on"], m["undervalued_rules"], lo_av, m["overheated_on"],
            m["overheated_rules"], hi_av, level(m["undervalued_on"], message.BUY_LEVELS),
            level(m["overheated_on"], message.SELL_LEVELS), "live", ver, m.get("block_height") or "",
            m.get("generated_at") or "", commit]
    return summ, ind


def recomputed_rows(work, snap, want, source, commit):
    """Days in `want` rebuilt from scan.py's recomputed history (history.csv) and the zone intervals of `snap`.
    Returns {day: (summary row, indicator rows)}."""
    ver, _ = ruleset(snap)
    m = snap["meta"]
    on = {}
    for x in snap["indicators"]:
        on[x["key"]] = tuple({d for a, b in x[k] for d in day_range(a, b)} for k in ("lo_iv", "hi_iv"))
    out = {}
    with open(os.path.join(work, "history.csv"), newline="") as f:
        rd = csv.DictReader(f)
        cols = set(rd.fieldnames)
        for row in rd:
            day = row["date"][:10]
            if day not in want:
                continue
            ind, lo_n, hi_n, lo_av, hi_av = [], 0, 0, 0, 0
            for x in snap["indicators"]:
                k = x["key"]
                v = row.get(k, "")
                lo_line = (row[k + "__lo"] if k + "__lo" in cols else num(x["undervalued_line"])) if x["has_lo"] else ""
                hi_line = (row[k + "__hi"] if k + "__hi" in cols else num(x["overheated_line"])) if x["has_hi"] else ""
                lo, hi = day in on[k][0], day in on[k][1]
                lo_n, hi_n = lo_n + lo, hi_n + hi
                lo_av += bool(x["has_lo"] and v != "" and lo_line != "")
                hi_av += bool(x["has_hi"] and v != "" and hi_line != "")
                ind.append([day, k, v, ("1" if lo else "0") if x["has_lo"] else "",
                            ("1" if hi else "0") if x["has_hi"] else "", lo_line, hi_line])
            if (lo_n, hi_n) != (int(row["undervalued_count"]), int(row["overheated_count"])):
                raise SystemExit(f"{day}: flags ({lo_n}, {hi_n}) do not match the recomputed counts "
                                 f"({row['undervalued_count']}, {row['overheated_count']})")
            out[day] = ([day, row["price"], lo_n, m["undervalued_rules"], lo_av, hi_n, m["overheated_rules"], hi_av,
                         level(lo_n, message.BUY_LEVELS), level(hi_n, message.SELL_LEVELS), source, ver, "", "",
                         commit], ind)
    return out


def recorded_days(arch):
    path = os.path.join(arch, "daily", "summary.csv")
    if not os.path.exists(path):
        return None
    with open(path, newline="") as f:
        return [r["day"] for r in csv.DictReader(f)]


def append(path, header, rows):
    new = not os.path.exists(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(header)
        w.writerows(rows)


def lines(path):
    with open(path) as f:
        return sum(1 for _ in f) - 1


def write(work, new_dir, prev_dir, arch):
    new = load(os.path.join(new_dir, "indicators.json"))
    prev = load(os.path.join(prev_dir, "indicators.json"))
    if not new:
        raise SystemExit("no new indicators.json")
    today = new["meta"]["as_of_day"]                       # still open: never recorded
    last_closed = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    commit = os.environ.get("GITHUB_SHA", "")[:7]
    have = recorded_days(arch)
    add, rules = {}, {}

    if have is None:                                       # first run: the whole past, flagged in-sample
        add = recomputed_rows(work, new, set(day_range("2011-01-01", last_closed)), "backfill", commit)
        rules[ruleset(new)[0]] = (ruleset(new)[1], min(add))
        have = []
    else:
        last = max(have) if have else "2010-12-31"
        if prev and last < prev["meta"]["as_of_day"] < today:
            pday = prev["meta"]["as_of_day"]
            close_from = datetime.fromisoformat(pday).replace(hour=LIVE_AFTER_HOUR, tzinfo=timezone.utc)
            gen = datetime.strptime(prev["meta"]["generated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if gen >= close_from:
                add[pday] = live_rows(prev, commit)
                rules[ruleset(prev)[0]] = (ruleset(prev)[1], pday)
            else:
                print(f"{pday}: last published snapshot is from {prev['meta']['generated_at']}, not a close")
        gap = {d for d in day_range((date.fromisoformat(last) + timedelta(days=1)).isoformat(), last_closed)} - set(add)
        if gap:
            filled = recomputed_rows(work, new, gap, "recomputed", commit)
            add.update(filled)
            if filled:
                rules.setdefault(ruleset(new)[0], (ruleset(new)[1], min(filled)))

    if not add:
        print(f"archive is up to date (last day {max(have) if have else 'none'})")
        return
    days = sorted(add)
    append(os.path.join(arch, "daily", "summary.csv"), SUMMARY, [add[d][0] for d in days])
    for y in sorted({d[:4] for d in days}):
        append(os.path.join(arch, "daily", f"indicators-{y}.csv"), IND,
               [r for d in days if d[:4] == y for r in add[d][1]])
    os.makedirs(os.path.join(arch, "rules"), exist_ok=True)
    for ver, (body, first) in rules.items():
        path = os.path.join(arch, "rules", ver + ".json")
        if not os.path.exists(path):
            with open(path, "w") as f:
                json.dump({"version": ver, "first_day": first, **body}, f, indent=1, ensure_ascii=False)
    with open(os.path.join(arch, "README.md"), "w") as f:
        f.write(README)
    all_days = recorded_days(arch)
    with open(os.path.join(arch, "daily", "summary.csv"), newline="") as f:
        live = sum(1 for r in csv.DictReader(f) if r["source"] == "live")
    years = {n[11:15]: lines(os.path.join(arch, "daily", n)) for n in sorted(os.listdir(os.path.join(arch, "daily")))
             if n.startswith("indicators-")}
    manifest = {"updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "first_day": min(all_days),
                "last_day": max(all_days), "summary_rows": len(all_days), "live_days": live, "years": years,
                "rules": sorted(n[:-5] for n in os.listdir(os.path.join(arch, "rules")) if n.endswith(".json"))}
    with open(os.path.join(arch, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    srcs = sorted({add[d][0][10] for d in days})
    label = f"{days[0]}..{days[-1]}" if len(days) > 1 else days[0]
    print(f"added {len(days)} day(s): {label} ({', '.join(srcs)})")
    if os.path.isdir(os.path.join(arch, ".git")):          # commit message for the workflow (not a tracked file)
        with open(os.path.join(arch, ".git", "ARCHIVE_MSG"), "w") as f:
            f.write(f"{'close' if srcs == ['live'] else '+'.join(srcs)} {label}\n")


def get(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def due(new_dir, prev_dir):
    """Decide whether the archive step has work, and twice a day check the archive and the database copy."""
    now = datetime.now(timezone.utc)
    new = load(os.path.join(new_dir, "indicators.json"))
    prev = load(os.path.join(prev_dir, "indicators.json"))
    today = new["meta"]["as_of_day"]
    last_closed = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    rolled = bool(prev and prev["meta"].get("as_of_day") and prev["meta"]["as_of_day"] != today)  # a day just closed
    need, manifest = rolled, None
    if need or now.minute < 10:                            # otherwise look once an hour
        try:
            manifest = get(RAW + "manifest.json")
            need = need or manifest["last_day"] < last_closed
        except urllib.error.HTTPError as e:
            need = need or e.code == 404                   # no archive yet: build it
        except Exception as e:
            print(f"could not read the archive manifest: {e}")
    print(f"today {today}, archive last day {manifest and manifest['last_day']}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"due={'true' if need else 'false'}\n")
    print(f"due={'true' if need else 'false'}")

    if now.hour in CHECK_HOURS and now.minute < 10:
        bad = []
        if manifest is None:
            bad.append("archive manifest not readable")
        elif manifest["last_day"] < last_closed and not rolled:   # when the day closed in this run, the next step records it
            bad.append(f"archive stops at {manifest['last_day']} (expected {last_closed})")
        try:
            st = get(DB_STATUS, {"apikey": DB_KEY})[0]
            checked = st.get("last_checked_at")
            if not checked or (now - datetime.fromisoformat(checked)) > timedelta(hours=3):
                bad.append(f"database sync last ran {(checked or 'never')[:16]} UTC")
            if st.get("last_error"):
                bad.append(f"database sync error: {st['last_error'][:120]}")
            if manifest and (st.get("last_day") or "") < manifest["last_day"]:
                bad.append(f"database stops at {st.get('last_day')} (archive has {manifest['last_day']})")
            elif st.get("in_sync") is False:
                bad.append(f"database copy is incomplete ({st.get('days')} days, {st.get('indicator_rows')} indicator rows)")
            print(f"database: last day {st.get('last_day')}, {st.get('days')} days, checked {checked}")
        except Exception as e:
            bad.append(f"database status not readable: {e}")
        if bad:
            import gate
            gate.telegram("⚠️ BTC on-chain zones: daily record needs a look.\n" + "\n".join(f"• {b}" for b in bad))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "due":
        due(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 6 and sys.argv[1] == "write":
        write(*sys.argv[2:])
    else:
        raise SystemExit(__doc__)
