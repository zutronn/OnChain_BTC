"""The text of the Telegram messages. Edit this file to change what the bot says.

Plain text only. Every function receives numbers already computed by scan.py / gate.py
and returns the message string. Nothing here touches the network.
"""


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
        f"Undervalued-zone rules: {meta['undervalued_on']} of {meta['undervalued_rules']}",
        f"Overheated-zone rules: {meta['overheated_on']} of {meta['overheated_rules']}",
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
