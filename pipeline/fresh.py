"""Fresh posts: every post is about something the data did in the last 72 hours.

python pipeline/fresh.py DATA_DIR OUT_DIR [--state STATE_JSON] [--all] [--dry]

DATA_DIR   folder with indicators.json, history.json and cycles.json (the "data" branch)
OUT_DIR    receives post.json and, when there is a post, fresh-1080x1350.png, fresh-1080x1920.png,
           story-1.png (the post as a story) and story-3.png (the runner-up event, if any)
--state    JSON file that remembers which event was posted on which day
--all      also render every eligible event as <id>-1080x1350.png (for review)
--dry      do not write the state file

Rule (Matt, 1 Jan 2027): nothing is written in advance and dripped out. A post is built from what happened in
the last 1 to 3 days and goes out inside that window. If nothing happened, there is no post that day.

Each detector returns None or a statement in bold.py's card format (id, priority, headline, lines, bars, note,
hook, numbers) plus:
  event_day  the date the event happened; older than MAX_AGE days and it is dropped
  key        one event = one post: a key that was posted before is never posted again
  cooldown   days before the same kind of post (same id) may run again (default 2)
Claims are about what happened, never a promised price or date. No disclaimer on cards (Matt, 11 Dec 2026).
"""
import json, os, re, sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bold
from bold import GREEN, RED, ORANGE, usd, pct
from message import BUY_LEVELS

MAX_AGE = 2            # days between the event and the post: today, yesterday or the day before
WATCH, BUY_ZONE, STRONG = (k for k, _ in BUY_LEVELS)
PIVOT_BAND = 0.015     # an indicator "sits on the price" when its switch price is within 1.5% of BTC
BIG_MOVE = 0.05        # 24-hour move that is an event by itself
RULE = ("Every post is built from the last 72 hours of data. No event in that window: no post. "
        "(Matt, 1 Jan 2027)")


# ---------------------------------------------------------------- helpers
def short(name):
    return name.split(" (")[0].strip()


def join(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def days(D, n):
    """The last n daily points, oldest first: (date, undervalued count, overheated count, price).
    The last one is today so far (live count and price from the snapshot)."""
    k = len(D.dates)
    out = [[D.dates[i], int(D.lo[i]), int(D.hi[i]), float(D.price[i])] for i in range(max(0, k - n), k)]
    if out and out[-1][0] == D.today:
        out[-1][1:] = [int(D.meta["undervalued_on"]), int(D.meta["overheated_on"]), D.px]
    gaps = {(b[0] - a[0]).days for a, b in zip(out, out[1:])}
    if gaps - {1}:
        raise ValueError("history is not daily over the window")
    return out


def changes(D):
    """Zone changes since the previous daily close: [(short name, from zone, to zone)]."""
    out = []
    for s in D.meta.get("changes_since_previous_day") or []:
        m = re.match(r"^(.*): (.+?) (?:->|→) (.+)$", s)
        if m:
            out.append((short(m.group(1)), m.group(2).strip(), m.group(3).strip()))
    return out


def pivot(D):
    """Indicators whose undervalued line sits within PIVOT_BAND of the price right now.
    The switch price comes from the snapshot's own live formula for each indicator."""
    fl = {}
    for k, x in D.ind.items():
        lv, L = x.get("live"), x.get("undervalued_line")
        if not x.get("has_lo") or not isinstance(lv, dict) or not isinstance(L, (int, float)):
            continue
        try:
            p = L * lv["den"] if lv.get("k") == "ratio" else ((L - lv["b"]) / lv["a"] if lv.get("k") == "lin" else None)
        except (KeyError, ZeroDivisionError, TypeError):
            p = None
        if p and p > 0:
            fl[k] = p
    # NUPL = 1 - 1/MVRV, so "NUPL below 0" and "MVRV below 1" switch at the same price (the realized price)
    if "mvrv" in fl and D.ind["mvrv"].get("undervalued_line") == 1 and D.ind.get("nupl", {}).get("undervalued_line") == 0 \
            and D.ind["nupl"].get("has_lo"):
        fl["nupl"] = fl["mvrv"]
    near = {k: p for k, p in fl.items() if abs(p / D.px - 1) <= PIVOT_BAND}
    if len(near) < 3:
        return None
    ps = sorted(near.values())
    keys = sorted(near, key=lambda k: (near[k], k))
    return {"keys": keys, "names": [short(D.ind[k]["indicator"]) for k in keys], "n": len(near),
            "price": ps[len(ps) // 2], "lo": ps[0], "hi": ps[-1],
            "realized": near.get("mvrv"), "all": {k: round(p, 2) for k, p in near.items()}}


def crossings(d, line):
    """Dates on which the undervalued count ended on the other side of `line` compared with the day before."""
    return [d[i][0] for i in range(1, len(d)) if (d[i][1] >= line) != (d[i - 1][1] >= line)]


# ---------------------------------------------------------------- events
def e_flicker(D):
    """The count keeps crossing the buy-zone line: 3 or more crossings in 10 days, the latest inside the window."""
    d = days(D, 11)
    U = int(D.meta["undervalued_rules"])
    cr = crossings(d, BUY_ZONE)
    if len(cr) < 3 or (D.today - cr[-1]).days > MAX_AGE:
        return None
    u = d[-1][1]
    seq = [c for _, c, _, _ in d[-4:]]
    lines = [(f"Rules saying undervalued, last 4 days: {', '.join(map(str, seq))} of {U}.", None),
             (f"The buy-zone line is {BUY_ZONE}. Now: {u}.", GREEN if u >= BUY_ZONE else RED)]
    pv = pivot(D)
    if pv:
        lines.append((f"{pv['n']} indicators switch at one price: about {usd(round(pv['price'], -2))}. BTC is {usd(D.px)}.", ORANGE))
    show = d[-7:]
    return {"id": "zone-flicker", "priority": 95, "cooldown": 5, "event_day": cr[-1].isoformat(), "key": f"line{BUY_ZONE}-{cr[-1]}",
            "headline": f"Bitcoin's bottom zone flipped {len(cr)} times in 10 days.",
            "lines": lines,
            "bars": [("Now" if dt == D.today else dt.strftime("%d %b"), c) for dt, c, _, _ in show], "bars_fmt": "num",
            "bars_title": f"On-chain rules saying undervalued, of {U} (buy zone: {BUY_ZONE}+)",
            "note": f"Daily closes (UTC); today is the live count. A flip = the count ending on the other side of {BUY_ZONE}.",
            "hook": "In, out, in, out.",
            "numbers": {"crossings": [c.isoformat() for c in cr], "last_days": [[x[0].isoformat(), x[1]] for x in d], "pivot": pv}}


def e_cross(D):
    """One clean move across the buy-zone or strong line (not a flicker) yesterday or today."""
    d = days(D, 11)
    U = int(D.meta["undervalued_rules"])
    if len(crossings(d, BUY_ZONE)) >= 3:
        return None                                   # that story is e_flicker
    for line, name in ((STRONG, "strong"), (BUY_ZONE, "zone")):
        cr = [c for c in crossings(d, line) if (D.today - c).days <= MAX_AGE]
        if not cr:
            continue
        day = cr[-1]
        i = next(k for k, x in enumerate(d) if x[0] == day)
        now, before = d[-1][1], d[i - 1][1]
        up = d[i][1] >= line
        if (now >= line) != up:
            continue                                  # it crossed back since
        run = 0                                       # how long the count had been on the old side
        k = len(D.dates) - 1 - (len(d) - i)
        while k >= 0 and (int(D.lo[k]) >= line) != up and run < 2000:
            run += 1
            k -= 1
        if name == "zone":
            head = "Bitcoin just entered the bottom zone." if up else "Bitcoin just left the bottom zone."
        else:
            head = "Bitcoin's bottom zone just turned strong." if up else "Bitcoin's bottom zone is no longer strong."
        ch = changes(D)
        lines = [(f"{now} of {U} on-chain rules say undervalued. Before the move: {before}.", GREEN if up else RED),
                 (f"The line is {line}. The count had been {'below' if up else 'at or above'} it for {run} day{'s' if run != 1 else ''}.", None)]
        if ch and day == D.today:
            lines.append((f"Changed zone today: {join(n for n, _, _ in ch[:5])}.", ORANGE))
        return {"id": f"{name}-cross", "priority": 92, "cooldown": 2, "event_day": day.isoformat(),
                "key": f"line{line}-{day}",
                "headline": head, "lines": lines,
                "bars": [("Now" if dt == D.today else dt.strftime("%d %b"), c) for dt, c, _, _ in d[-7:]], "bars_fmt": "num",
                "bars_title": f"On-chain rules saying undervalued, of {U} (line: {line})",
                "note": "Daily closes (UTC); today is the live count.",
                "hook": head, "numbers": {"line": line, "up": up, "day": day.isoformat(), "before": before, "now": now, "run_days": run}}
    return None


def e_pivot(D):
    """Three or more indicators switch zone at almost the same price, BTC is sitting on it, and the count moved."""
    pv = pivot(D)
    if not pv:
        return None
    d = days(D, 4)
    ch = changes(D)
    moved = any(abs(b[1] - a[1]) >= 3 for a, b in zip(d, d[1:])) or any(n in pv["names"] for n, _, _ in ch)
    if not moved:
        return None
    level = round(pv["price"], -2)
    gap = D.px / pv["price"] - 1
    lines = [(f"{join(pv['names'])} switch between undervalued and neutral there.", None)]
    if pv["realized"]:
        lines.append((f"{usd(pv['realized'])} is the realized price: the average price at which every coin last moved.", ORANGE))
    lines.append((f"BTC now: {usd(D.px)}, {abs(gap) * 100:.1f}% {'above' if gap >= 0 else 'below'} it.", GREEN if gap >= 0 else RED))
    return {"id": "pivot-price", "priority": 90, "cooldown": 7, "event_day": D.today.isoformat(), "key": f"pivot-{int(round(pv['price'], -3))}",
            "headline": f"One price decides {pv['n']} on-chain indicators: {usd(level)}.",
            "lines": lines,
            "note": "Switch prices come from each indicator's own rule on today's snapshot.",
            "hook": f"Watch {usd(level)}.",
            "numbers": {"pivot": pv, "price": D.px}}


def e_flips(D):
    """Indicators that changed zone since yesterday's close."""
    ch = changes(D)
    if not ch:
        return None
    d = days(D, 2)
    U = int(D.meta["undervalued_rules"])
    n = len(ch)
    names = [x[0] for x in ch]
    left = [x for x in ch if x[1].startswith("Under") and not x[2].startswith("Under")]
    came = [x for x in ch if x[2].startswith("Under") and not x[1].startswith("Under")]
    hot = [x for x in ch if x[2].startswith("Over") and not x[1].startswith("Over")]
    cool = [x for x in ch if x[1].startswith("Over") and not x[2].startswith("Over")]
    one = n == 1
    if len(left) == n:
        head, colr = (f"{names[0]} just left the undervalued zone." if one else f"{n} on-chain indicators left the undervalued zone today."), RED
    elif len(came) == n:
        head, colr = (f"{names[0]} just entered the undervalued zone." if one else f"{n} on-chain indicators entered the undervalued zone today."), GREEN
    elif len(hot) == n:
        head, colr = (f"{names[0]} just turned overheated." if one else f"{n} on-chain indicators turned overheated today."), RED
    elif len(cool) == n:
        head, colr = (f"{names[0]} is no longer overheated." if one else f"{n} on-chain indicators are no longer overheated."), GREEN
    else:
        head, colr = f"{n} on-chain indicators changed zone today.", ORANGE
    shown = names[:6] + ([f"{n - 6} more"] if n > 6 else [])
    lines = [(join(shown) + ".", colr)] if not one else []
    lines.append((f"Rules saying undervalued: {d[-2][1]} at yesterday's close, {d[-1][1]} now (of {U}).", None))
    r = D.px / d[-2][3] - 1
    lines.append((f"BTC {usd(D.px)}, {r * 100:+.1f}% since that close.", None))
    return {"id": "zone-flips", "priority": 80 + min(n, 9), "cooldown": 2, "event_day": D.today.isoformat(), "key": f"flips-{D.today}",
            "headline": head, "lines": lines,
            "note": "Zone changes since the previous daily close (UTC). The count is live on the site, updated every 10 minutes.",
            "hook": head, "numbers": {"changes": ch, "prev_close": d[-2][1], "now": d[-1][1]}}


def e_move(D):
    """A 24-hour price move of 5% or more."""
    d = days(D, 2)
    U = int(D.meta["undervalued_rules"])
    r = D.px / d[-2][3] - 1
    if abs(r) < BIG_MOVE:
        return None
    ch = changes(D)
    du = d[-1][1] - d[-2][1]
    lines = [(f"{usd(d[-2][3])} at yesterday's close, {usd(D.px)} now.", RED if r < 0 else GREEN),
             (f"Rules saying undervalued: {d[-2][1]} then, {d[-1][1]} now (of {U}).", None)]
    lines.append((f"Changed zone: {join(n for n, _, _ in ch[:5])}.", ORANGE) if ch else ("No indicator changed zone.", ORANGE))
    return {"id": "big-move", "priority": 88, "cooldown": 1, "event_day": D.today.isoformat(), "key": f"move-{D.today}",
            "headline": f"Bitcoin {'fell' if r < 0 else 'rose'} {abs(r) * 100:.0f}% since yesterday. "
                        + ("On-chain did not move." if du == 0 and not ch else f"On-chain moved {abs(du)} rule{'s' if abs(du) != 1 else ''}."),
            "lines": lines,
            "note": "Price and count since the previous daily close (UTC).",
            "hook": f"BTC {pct(r)} since yesterday's close.", "numbers": {"r": r, "du": du, "changes": ch}}


def e_extreme(D):
    """Yesterday's close or the day before was the lowest or highest daily close in 60 days or more."""
    d = days(D, 700)
    U = int(D.meta["undervalued_rules"])
    closed = d[:-1] if d[-1][0] == D.today else d
    for back in (1, 2):
        if back > MAX_AGE or len(closed) < 62 + back:
            continue
        i = len(closed) - back
        px = closed[i][3]
        for low in (True, False):
            k = i - 1
            while k >= 0 and ((closed[k][3] > px) if low else (closed[k][3] < px)):
                k -= 1
            span = i - k - 1 if k >= 0 else i
            if span < 60 or any(((x[3] < px) if low else (x[3] > px)) for x in closed[i + 1:]):
                continue
            word = "lowest" if low else "highest"
            span_txt = f"{span} days" if k >= 0 else f"more than {span} days"
            lines = [(f"{usd(px)} on {closed[i][0].strftime('%d %b')}: the {word} close in {span_txt}.", RED if low else GREEN),
                     (f"On-chain rules saying undervalued that day: {closed[i][1]} of {U}. Now: {d[-1][1]}.", None)]
            if k >= 0:
                lines.append((f"Last close this {'low' if low else 'high'}: {closed[k][0].strftime('%d %b %Y')}, when the count was {closed[k][1]}.", ORANGE))
            return {"id": "price-extreme", "priority": 70, "cooldown": 3, "event_day": closed[i][0].isoformat(),
                    "key": f"extreme-{'low' if low else 'high'}-{closed[i][0]}",
                    "headline": f"Bitcoin just made its {word} daily close in {span_txt}.",
                    "lines": lines, "note": "Daily closes (UTC).",
                    "hook": f"{word.capitalize()} close in {span_txt}.", "numbers": {"day": closed[i][0].isoformat(), "close": px, "span": span, "low": low}}
    return None


def e_month(D):
    """First three days of a month: how the month that just ended closed."""
    if D.today.day > 1 + MAX_AGE:
        return None
    U = int(D.meta["undervalued_rules"])
    ends = []                                           # (month-end date, close, undervalued count), newest first
    t = D.today.replace(day=1)
    for _ in range(8):
        end = t - timedelta(days=1)
        i = max((k for k, x in enumerate(D.dates) if x <= end), default=None)
        if i is None or (end - D.dates[i]).days > 2:
            break
        ends.append((end, float(D.price[i]), int(D.lo[i])))
        t = end.replace(day=1)
    if len(ends) < 3:
        return None
    rets = [(ends[k][0], ends[k][1] / ends[k + 1][1] - 1) for k in range(len(ends) - 1)]   # newest first
    (end, r) = rets[0]
    streak = 0
    for _, x in rets:
        if (x < 0) != (r < 0):
            break
        streak += 1
    colour = "red" if r < 0 else "green"
    head = f"Bitcoin closed {end.strftime('%B')} {pct(r)}."
    if streak >= 2:
        head += f" {streak} {colour} months in a row."
    lines = [(f"{usd(ends[1][1])} at the end of {ends[1][0].strftime('%B')}, {usd(ends[0][1])} at the end of {end.strftime('%B')}.", RED if r < 0 else GREEN),
             (f"On-chain rules saying undervalued: {ends[1][2]} of {U} then, {ends[0][2]} at the month's close, {int(D.meta['undervalued_on'])} now.", None)]
    return {"id": "month-close", "priority": 60, "cooldown": 20, "event_day": D.today.replace(day=1).isoformat(), "key": f"month-{end:%Y-%m}",
            "headline": head, "lines": lines,
            "bars": [(e.strftime("%b"), x) for e, x in reversed(rets)], "bars_title": "BTC monthly close-to-close change",
            "note": "Month-end daily closes (UTC).",
            "hook": head, "numbers": {"month": f"{end:%Y-%m}", "r": r, "streak": streak, "ends": [[e.isoformat(), p, c] for e, p, c in ends]}}


EVENTS = [e_flicker, e_cross, e_pivot, e_move, e_flips, e_extreme, e_month]


# ---------------------------------------------------------------- main
def choose(cands, state, today):
    """Eligible = inside the window, event not posted before, same kind of post not inside its cooldown.
    A re-run on the same day ignores what that day recorded, so it picks the same post again."""
    hist = [h for h in state.get("history", []) if h["day"] != today.isoformat()]
    keys = {h["key"] for h in hist}
    ok, blocked = [], []
    for c in cands:
        age = (today - date.fromisoformat(c["event_day"])).days
        recent = [h for h in hist if h["id"] == c["id"] and (today - date.fromisoformat(h["day"])).days <= c.get("cooldown", 2)]
        why = ("too old" if age > MAX_AGE or age < 0 else "already posted" if c["key"] in keys else "same kind of post too recently" if recent else None)
        (blocked.append({"id": c["id"], "why": why}) if why else ok.append(c))
    ok.sort(key=lambda c: -c["priority"])
    return ok, blocked


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    data_dir, out = a[0], a[1]
    state_p = a[a.index("--state") + 1] if "--state" in a else None
    D = bold.Data(data_dir)
    os.makedirs(out, exist_ok=True)
    skipped = []
    cands = [c for c in (bold.safe(fn, D, skipped) for fn in EVENTS) if c]
    state = json.load(open(state_p)) if state_p and os.path.exists(state_p) else {"history": []}
    ok, blocked = choose(cands, state, D.today)
    pick = ok[0] if ok else None
    runner = next((c for c in ok[1:] if c["id"] != pick["id"]), None) if pick else None
    res = {"day": D.today.isoformat(), "rule": RULE, "pick": pick["id"] if pick else None, "runner": runner["id"] if runner else None,
           "eligible": [{"id": c["id"], "priority": c["priority"], "event_day": c["event_day"], "headline": c["headline"]} for c in ok],
           "blocked": blocked, "skipped": skipped}
    if pick:
        import story                                   # the story frame helpers (same card, NEW POST ribbon)
        for W, H in ((1080, 1350), (1080, 1920)):
            bold.draw_card(pick, D.today, W, H).save(os.path.join(out, f"fresh-{W}x{H}.png"), optimize=True)
        story.ribbon(bold.draw_card(pick, D.today, story.W, story.H), "NEW POST", y=story.SAFE_TOP - 74).save(os.path.join(out, "story-1.png"))
        if runner:
            story.ribbon(bold.draw_card(runner, D.today, story.W, story.H), "ALSO TODAY", y=story.SAFE_TOP - 74).save(os.path.join(out, "story-3.png"))
        res.update({"id": pick["id"], "key": pick["key"], "event_day": pick["event_day"], "headline": pick["headline"],
                    "lines": [t for t, _ in pick["lines"] if t], "note": pick["note"], "captions": bold.captions(pick),
                    "numbers": pick["numbers"]})
    if "--all" in a:
        for c in ok:
            bold.draw_card(c, D.today, 1080, 1350).save(os.path.join(out, f"{c['id']}-1080x1350.png"), optimize=True)
    json.dump(res, open(os.path.join(out, "post.json"), "w"), indent=1, default=str)
    if state_p and pick and "--dry" not in a:
        state["history"] = ([h for h in state.get("history", []) if h["day"] != D.today.isoformat()]
                            + [{"day": D.today.isoformat(), "id": pick["id"], "key": pick["key"]}])[-200:]
        json.dump(state, open(state_p, "w"), indent=1)
    print("eligible:", [c["id"] for c in ok], "| blocked:", blocked, "| pick:", res["pick"], "| runner:", res["runner"])
    if skipped:
        print("skipped (data missing or broken):", [x["fn"] for x in skipped])


if __name__ == "__main__":
    main()
