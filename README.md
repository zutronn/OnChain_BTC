# OnChain_BTC

Bitcoin on-chain indicator zones, computed from free public data. Statistics only; not financial advice.

| Path | What it is |
|---|---|
| `pipeline/scan.py` | Downloads on-chain series (Bitview / Bitcoin Research Kit, CC BY 4.0) and the alternative.me Fear & Greed Index, computes 31 indicators and their zone rules, writes `indicators.json` and `history.json`. |
| `pipeline/gate.py` | Sanity checks before publishing, daily-close record (`close.json`), optional Telegram messages. |
| `pipeline/archive.py` | Daily record for backtests: after each daily close adds that day's reading of every indicator to the append-only `archive` branch (`daily/summary.csv`, `daily/indicators-YYYY.csv`). Rows are never edited. |
| `.github/workflows/scan.yml` | Runs the scan every 10 minutes and force-pushes the snapshot to the `data` branch (one commit, no history growth). |
| `site/` | The dashboard page. `site/build.sh` makes `dist/` for Netlify; the page reads data from the `data` branch. |

Data URL: `https://raw.githubusercontent.com/zutronn/onchain_btc/data/indicators.json` (cached up to about 5 minutes).

Telegram (optional): add repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. You then get one message after each daily close (00:00 UTC, 08:00 Hong Kong) and an alert when updates stop.

Run locally: `pip install -r pipeline/requirements.txt && python pipeline/scan.py --out work --site out`.

