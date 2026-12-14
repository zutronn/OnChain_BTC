"""Check a fresh snapshot before it is published, keep the daily-close record and send Telegram messages.

Usage: python pipeline/gate.py NEW_DIR PREV_DIR
  NEW_DIR  folder with the new indicators.json (written by scan.py --site; i.e. <site>/data)
  PREV_DIR folder with the currently published indicators.json and close.json (may be empty)

Writes NEW_DIR/close.json and prints publish=true|false to $GITHUB_OUTPUT.
Exit 1 only when the new snapshot is unusable AND the published one is older than STALE_HOURS.
Telegram is optional: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (repo secrets) to receive messages.
"""
import json
import os
import shutil
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import message

STALE_HOURS = 2
MIN_INDICATORS = 25
MAX_BLOCKS_BEHIND = 5
INTRADAY_MAX = 8  # zone-change messages per UTC day at most


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _send(token, chat, text):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20).read()


def telegram(text, public=False):
    """Send to the private group (TELEGRAM_CHAT_ID). With public=True and the group send OK, also post to the
    public channel (TELEGRAM_CHANNEL, e.g. @onchainzones) with the website link. The channel is best effort:
    it is only tried after the group succeeded, so retries of a failed group send never double-post to it."""
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    print("--- message ---\n" + text)
    if not token or not chat:
        print("(Telegram not configured; message only logged)")
        return False
    try:
        _send(token, chat, text)
    except Exception as e:  # a failed message must not block publishing
        print(f"Telegram send failed: {e}")
        return False
    channel = os.environ.get("TELEGRAM_CHANNEL", "").strip()
    if public and channel:
        try:
            _send(token, channel, text + "\n\nonchainzones.com")
        except Exception as e:  # channel missing or bot not admin yet: never blocks the group message
            print(f"Telegram channel send failed ({channel}): {e}")
    return True


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")
    print(f"{key}={value}")


def problems(snap, now):
    if not snap:
        return ["no indicators.json"]
    m, out = snap.get("meta", {}), []
    days = {now.strftime("%Y-%m-%d"), (now - timedelta(days=1)).strftime("%Y-%m-%d")}
    if m.get("as_of_day") not in days:
        out.append(f"as_of_day {m.get('as_of_day')} is not today or yesterday (UTC)")
    if not (m.get("price") or 0) > 0:
        out.append("price missing")
    bb = m.get("blocks_behind")
    if bb is not None and bb > MAX_BLOCKS_BEHIND:
        out.append(f"data source {bb} blocks behind the chain tip")
    n = len(snap.get("indicators", []))
    if n < MIN_INDICATORS:
        out.append(f"only {n} indicators")
    return out


def zones(snap):
    return {x["key"]: (x["indicator"], x["zone"]) for x in snap.get("indicators", [])}


def intraday(close, prev, new):
    """Telegram when a rule changes zone during the day.

    Baseline is the zone at the last daily close (close.json "zones"); after an alert the new zone becomes
    the baseline. A change is sent only when the previous snapshot (10 min earlier) already showed it, so a
    rule sitting on its line does not ping every run. State is kept in close.json "intraday".
    """
    if not close or not close.get("zones") or not prev:
        return
    day = new["meta"]["as_of_day"]
    st = close.get("intraday") or {}
    if st.get("day") != day:
        st = {"day": day, "alerted": {}, "sent": 0}
    pz, found = zones(prev), {}
    for k, (name, z) in zones(new).items():
        last = st["alerted"].get(k, close["zones"].get(k))
        if last is None or z == last or pz.get(k, (None, None))[1] != z:
            continue
        found[k] = (f"{name}: {last} → {z}", z)
    if found:
        if st["sent"] < INTRADAY_MAX:
            if not telegram(message.intraday(new["meta"], [t for t, _ in found.values()]), public=True):
                close["intraday"] = st
                return  # not sent: try again next run
            st["sent"] += 1
        else:
            print(f"intraday cap {INTRADAY_MAX} reached; not sent: {[t for t, _ in found.values()]}")
        for k, (_, z) in found.items():
            st["alerted"][k] = z
    close["intraday"] = st


def main(new_dir, prev_dir):
    now = datetime.now(timezone.utc)
    new = load(os.path.join(new_dir, "indicators.json"))
    prev = load(os.path.join(prev_dir, "indicators.json"))
    close = load(os.path.join(prev_dir, "close.json"))

    bad = problems(new, now)
    if bad:
        print("Not publishing: " + "; ".join(bad))
        output("publish", "false")
        age = None
        if prev:
            gen = datetime.strptime(prev["meta"]["generated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            age = (now - gen).total_seconds() / 3600
        if age is None or age > STALE_HOURS:
            # tell once per hour at most: only on runs in the first 10 minutes of an hour
            if now.minute < 10:
                telegram(message.data_stale("unknown time" if age is None else f"{age:.1f} h", "; ".join(bad)))
            sys.exit(1)
        return

    output("publish", "true")
    m = new["meta"]
    if close and close.get("pending"):  # the daily message could not be sent earlier: try again now
        if telegram(close["pending"], public=True):
            close.pop("pending"); close["telegram_ok"] = True; close["sent_at"] = now.strftime("%Y-%m-%dT%H:%MZ")
    if os.environ.get("SEND_TEST") == "true":  # commit message contains [tg-test]
        telegram("TEST (format preview, not a real daily close)\n" + message.daily_close(m["as_of_day"], m, ["Example indicator: Neutral → Undervalued"]))
    # A new UTC day has started: the last published snapshot of the old day is its close.
    if prev and prev["meta"].get("as_of_day") and prev["meta"]["as_of_day"] != m["as_of_day"]:
        day, pz = prev["meta"]["as_of_day"], zones(prev)
        lines = []
        if close and close.get("zones"):
            for k, (name, z) in pz.items():
                old = close["zones"].get(k)
                if old and old != z:
                    lines.append(f"{name}: {old} → {z}")
        msg = message.daily_close(day, prev["meta"], lines)
        ok = telegram(msg, public=True)
        close = {"day": day, "telegram_ok": ok, "sent_at": now.strftime("%Y-%m-%dT%H:%MZ") if ok else None,
                 **({} if ok else {"pending": msg}), "generated_at": prev["meta"]["generated_at"],
                 "zones": {k: z for k, (_, z) in pz.items()},
                 "undervalued_on": prev["meta"]["undervalued_on"], "overheated_on": prev["meta"]["overheated_on"]}
    intraday(close, prev, new)
    if close:
        with open(os.path.join(new_dir, "close.json"), "w") as f:
            json.dump(close, f, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
