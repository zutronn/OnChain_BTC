# On-chain Zones: daily record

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
