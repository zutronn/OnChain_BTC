"""The text of the Telegram messages. Edit this file to change what the bot says.

Plain text only. Every function receives numbers already computed by scan.py / gate.py
and returns the message string. Nothing here touches the network.
"""


# Signal levels: (minimum rules in zone, label). Highest level reached wins.
# Backtest 2013-2026 on this data (8 Dec 2026), every day, BTC price 1 year later:
#   all days            : median +68%, lower after 1 year 31% of the time
#   undervalued >= 12   : median +91%, higher 99%,  median further drop -6%, worst -38%
#   undervalued >= 15   : median +91%, higher 100%, median further drop -4%, worst -25%
#   undervalued >= 18   : median +109%, higher 100%, median further drop -2%
#   overheated  >= 4    : median -32%, lower 60%, but median further rise first +71%
#   overheated  >= 6    : median -56%, lower 74%, median further rise first +18%
#   overheated  >= 8    : median -60%, lower 85%, median further rise first +17%
# Only about 5 market cycles back these numbers; the rules were designed with hindsight.
BUY_LEVELS = [(12, "🟨⬜⬜ Watch (≥12)"), (15, "🟩🟩⬜ BUY zone (≥15)"), (18, "🟩🟩🟩 STRONG BUY zone (≥18)")]
SELL_LEVELS = [(4, "🟧⬜⬜ Watch (≥4)"), (6, "🟥🟥⬜ SELL zone (≥6)"), (8, "🟥🟥🟥 STRONG SELL zone (≥8)")]


def signal_tag(on, levels):
    hit = [label for at, label in levels if on >= at]
    return f"  {hit[-1]}" if hit else ""


def daily_close(day, meta, changes):
    """Sent once per UTC day, right after the day closes (08:00 Hong Kong time).

    day      "2026-12-07"
    meta     the snapshot meta of that day's last published snapshot
             (price, block_height, undervalued_on/_rules, overheated_on/_rules, ...)
    changes  list of "Indicator: old zone → new zone" strings since the previous close
    """
    lines = [
        f"BTC on-chain zones · daily close {day} (UTC)",
        f"Price ${meta['price']:,.0f} · block {meta['block_height']:,}",
        f"Undervalued-zone rules: {meta['undervalued_on']} of {meta['undervalued_rules']}"
        + signal_tag(meta['undervalued_on'], BUY_LEVELS),
        f"Overheated-zone rules: {meta['overheated_on']} of {meta['overheated_rules']}"
        + signal_tag(meta['overheated_on'], SELL_LEVELS),
    ]
    if changes:
        lines.append("Zone changes since the previous close:")
        lines += [f"• {c}" for c in changes]
    else:
        lines.append("No rule changed zone since the previous close.")
    lines.append("Statistics only, not financial advice.")
    return "\n".join(lines)


def data_stale(hours, reasons):
    """Sent at most once per hour while the published data is older than 2 hours."""
    return (f"⚠️ BTC on-chain zones: data not updated for {hours}.\n"
            f"Reason: {reasons}")
