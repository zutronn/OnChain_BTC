"""The text of the Telegram messages. Edit this file to change what the bot says.

Plain text only. Every function receives numbers already computed by scan.py / gate.py
and returns the message string. Nothing here touches the network.
"""


# Signal levels (counts of rules in zone). Backtest 2013-2026 on this data, see chat of 8 Dec 2026:
#   undervalued >= 15: median 1-year return +91%, positive in every case; median further drop -4%, worst -25%.
#   overheated  >= 6 : 1-year return negative 74% of the time, median -56%.
BUY_AT = 15
SELL_AT = 6


def signal_tag(on, at, emoji, word):
    return f"  {emoji} {word} zone (≥{at})" if on >= at else ""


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
        + signal_tag(meta['undervalued_on'], BUY_AT, "🟢", "BUY"),
        f"Overheated-zone rules: {meta['overheated_on']} of {meta['overheated_rules']}"
        + signal_tag(meta['overheated_on'], SELL_AT, "🔴", "SELL"),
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
