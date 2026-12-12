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
#   overheated  >= 2    : 17.6% of days, median +15%, lower 45%, median further rise first +94%
#   overheated  >= 3    :  8.7% of days, median  +3%, lower 49%, median further rise first +79%
#   overheated  >= 4    :  5.3% of days, median -31%, lower 61%, median further rise first +75%
#   overheated  >= 6    :  2.9% of days, median -58%, lower 77%, median further rise first +26%
# Sell levels lowered from 4/6/8 to 2/3/6 on 8 Dec 2026: the count peaked at 3 in the 2024-25 cycle (15, 17 and 8
# in the three before), so the old sell line was never reached. At >= 3 the signal is early and much weaker than at >= 6.
# Only about 5 market cycles back these numbers; the rules were designed with hindsight.
BUY_LEVELS = [(12, "🟨⬜⬜ Watch (≥12)"), (15, "🟩🟩⬜ BUY zone (≥15)"), (18, "🟩🟩🟩 STRONG BUY zone (≥18)")]
SELL_LEVELS = [(2, "🟧⬜⬜ Watch (≥2)"), (3, "🟥🟥⬜ SELL zone (≥3)"), (6, "🟥🟥🟥 STRONG SELL zone (≥6)")]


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
    return "\n".join(lines)


def data_stale(hours, reasons):
    """Sent at most once per hour while the published data is older than 2 hours."""
    return (f"⚠️ BTC on-chain zones: data not updated for {hours}.\n"
            f"Reason: {reasons}")


def intraday(meta, changes):
    """Sent during the day when a rule changes zone and the change holds for two snapshots in a row (~20 min).

    meta     the new snapshot meta
    changes  list of "Indicator: old zone → new zone" strings
    """
    lines = [
        f"🔔 BTC on-chain zones · zone change {meta['generated_at'][11:16]} UTC",
        f"Price ${meta['price']:,.0f}",
    ]
    lines += [f"• {c}" for c in changes]
    lines += [
        f"Undervalued-zone rules: {meta['undervalued_on']} of {meta['undervalued_rules']}"
        + signal_tag(meta['undervalued_on'], BUY_LEVELS),
        f"Overheated-zone rules: {meta['overheated_on']} of {meta['overheated_rules']}"
        + signal_tag(meta['overheated_on'], SELL_LEVELS),
        "Day not closed yet: the daily close at 00:00 UTC is the official reading.",
    ]
    return "\n".join(lines)
