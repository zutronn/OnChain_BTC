"""AIBIZ Reply Engine: Telegram approval bot (runs every 5 minutes on GitHub Actions, free on a public repo).

State lives on the orphan branch `replies`, checked out at ./rb by the workflow:
  outbox/<id>.json      drafts written by Claude's reply runs
  sent/<id>.json        Telegram message id for each draft sent
  approvals/<id>.json   Matt's decision: approve | reject | edit (+ note)
  state.json            Telegram update offset and the approver's private chat id

What a run does:
  1. Reads new Telegram updates (button taps, /start, replies with edit notes) and records them.
  2. Sends each unsent, unexpired draft with three buttons: approve / edit / reject.
Only standard library, so no pip install is needed.
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
FALLBACK_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
ROOT = sys.argv[1] if len(sys.argv) > 1 else "rb"
HKT = timezone(timedelta(hours=8))
PLATFORM = {"x": "X", "youtube": "YouTube", "threads": "Threads", "instagram": "Instagram",
            "facebook": "Facebook", "tiktok": "TikTok"}


def api(method, **params):
    data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                   for k, v in params.items()}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=25) as r:
            return json.loads(r.read())
    except Exception as e:  # keep going: one failed call must not stop the run
        print(f"telegram {method} failed: {e}")
        return {"ok": False}


def path(*p):
    return os.path.join(ROOT, *p)


def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hk(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(HKT).strftime("%d/%m %H:%M")
    except Exception:
        return iso or ""


def expired(item):
    exp = item.get("expiresAt")
    if not exp:
        return False
    try:
        return datetime.strptime(exp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) < datetime.now(timezone.utc)
    except Exception:
        return False


def draft_text(item):
    lines = [f"📝 {PLATFORM.get(item.get('platform'), item.get('platform', ''))} · {item.get('target', '')}"]
    if item.get("summary"):
        lines.append(item["summary"])
    lines += ["", "留言：", item.get("text", ""), "", item.get("postUrl", "")]
    if item.get("expiresAt"):
        lines.append(f"⏳ {hk(item['expiresAt'])} HKT 前要批，過咗就作廢")
    return "\n".join(lines)


KEYBOARD = lambda i: {"inline_keyboard": [[{"text": "✅ 發", "callback_data": f"a:{i}"},
                                           {"text": "✏️ 改", "callback_data": f"e:{i}"},
                                           {"text": "❌ 唔要", "callback_data": f"r:{i}"}]]}
LABEL = {"approve": "✅ 已批，會喺時間表發", "reject": "❌ 唔要", "edit": "✏️ 等你回覆點改（回覆呢條訊息）"}


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN missing; nothing to do")
        return
    state = load(path("state.json"), {}) or {}
    approver = state.get("approverChatId")
    allowed = {str(c) for c in (approver, FALLBACK_CHAT) if c}

    # map telegram message id -> draft id, for reply-to edit notes
    msg_to_id = {}
    for f in os.listdir(path("sent")) if os.path.isdir(path("sent")) else []:
        s = load(path("sent", f), {})
        if s.get("message_id"):
            msg_to_id[(str(s.get("chat_id")), s["message_id"])] = f[:-5]

    # 1. updates
    res = api("getUpdates", offset=int(state.get("offset", 0)) + 1, timeout=0,
              allowed_updates=["message", "callback_query"])
    for u in res.get("result", []) if res.get("ok") else []:
        state["offset"] = u["update_id"]
        if "message" in u:
            m = u["message"]
            chat = str(m["chat"]["id"])
            text = (m.get("text") or "").strip()
            if m["chat"].get("type") == "private" and text.split(" ")[0] in ("/start", "/approve"):
                state["approverChatId"] = chat
                allowed.add(chat)
                api("sendMessage", chat_id=chat, text="收到 👍 之後留言草稿會傳嚟呢度，撳 ✅ 發 / ✏️ 改 / ❌ 唔要。")
                continue
            rep = m.get("reply_to_message")
            if chat in allowed and rep and (chat, rep["message_id"]) in msg_to_id:
                did = msg_to_id[(chat, rep["message_id"])]
                save(path("approvals", f"{did}.json"), {"decision": "edit", "note": text, "at": now_iso()})
                api("sendMessage", chat_id=chat, reply_to_message_id=m["message_id"],
                    text="收到，下一輪會照你講嘅改，再傳返畀你批。")
        elif "callback_query" in u:
            q = u["callback_query"]
            msg = q.get("message") or {}
            chat = str(msg.get("chat", {}).get("id", ""))
            data = q.get("data", "")
            if chat not in allowed or ":" not in data:
                api("answerCallbackQuery", callback_query_id=q["id"], text="唔係你嘅草稿")
                continue
            code, did = data.split(":", 1)
            decision = {"a": "approve", "e": "edit", "r": "reject"}.get(code)
            item = load(path("outbox", f"{did}.json"), {}) or {}
            if decision == "approve" and expired(item):
                api("answerCallbackQuery", callback_query_id=q["id"], text="過咗時，作廢咗")
                continue
            prev = load(path("approvals", f"{did}.json"), {}) or {}
            rec = {"decision": decision, "at": now_iso(), "by": q.get("from", {}).get("username", "")}
            if decision == "edit" and prev.get("note"):
                rec["note"] = prev["note"]
            save(path("approvals", f"{did}.json"), rec)
            api("answerCallbackQuery", callback_query_id=q["id"], text=LABEL[decision])
            if msg.get("message_id"):
                base = draft_text(item) if item else (msg.get("text") or "")
                kb = KEYBOARD(did) if decision == "edit" else {"inline_keyboard": []}
                api("editMessageText", chat_id=chat, message_id=msg["message_id"],
                    text=f"{base}\n\n{LABEL[decision]} · {hk(now_iso())}", disable_web_page_preview="true",
                    reply_markup=kb)

    # 2. send drafts
    target = state.get("approverChatId") or FALLBACK_CHAT
    sent_n = 0
    for f in sorted(os.listdir(path("outbox"))) if os.path.isdir(path("outbox")) else []:
        did = f[:-5]
        if os.path.exists(path("sent", f)) or os.path.exists(path("approvals", f)):
            continue
        item = load(path("outbox", f), {})
        if not item or expired(item):
            continue
        r = api("sendMessage", chat_id=target, text=draft_text(item),
                disable_web_page_preview="true", reply_markup=KEYBOARD(did))
        if r.get("ok"):
            save(path("sent", f), {"chat_id": target, "message_id": r["result"]["message_id"], "sentAt": now_iso()})
            sent_n += 1
            time.sleep(1)
    save(path("state.json"), state)
    print(f"done: sent {sent_n} draft(s), offset {state.get('offset')}")


if __name__ == "__main__":
    main()
