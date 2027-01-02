/**
 * AIBIZ Reply Engine: cloud-only approvals + YouTube poster on Google Apps Script (free, runs without any PC).
 *
 * Flow
 *  1. Claude's cloud run reads  <web app URL>?action=candidates  (new videos from targets.json, with title,
 *     description and top comments), writes drafts to outbox.json on the `replies` branch.
 *  2. Every minute this script sends new drafts to Matt's Telegram. Matt reacts 👍 = post, 👎 = drop
 *     (his reaction shows on his side at once; the bot acts within a minute), or replies with new text = edit.
 *     X, Threads, Instagram, Facebook, TikTok have no API for commenting on others' posts (X blocks API replies
 *     since 23 Feb 2026): their drafts carry a 📲 open button (X/Threads intents pre-fill the text) and Matt posts;
 *     Instagram, Facebook, Threads and TikTok: 👍 = PC queue (pcQueue in ?action=status); the PC run posts them in
 *     the built-in browser (comment + like + first-time follow, optional repost) and pushes pcdone.json; after
 *     FALLBACK_MIN minutes unposted, Matt gets the tap fallback. X stays tap-only (intent links for reply, like,
 *     follow, repost). Matt shares any post link to the bot = a candidate for the next run.
 *  3. ✅ on a YouTube draft = queued. The queue posts the comment through the official YouTube API as the
 *     On-chain Zones channel, likes the video and subscribes to the channel (first time), one item at a time,
 *     at least GAP_MIN minutes apart, at most CAP_PER_DAY a day. Telegram gets the comment link.
 *  4. ✏️ then reply to the draft with the new text = a new draft with that text, ready to approve.
 *  5. Claude's next run reads  ?action=status  and logs results to the Control Room.
 *
 * Safety: refuses to post unless the authorised YouTube channel is YT_CHANNEL. stop() halts everything.
 * One comment per post (Matt, 2 Jan 2027: 撳兩次都唔好 post 兩次): a post (YouTube video id, else platform +
 * post URL) is claimed by the first approved draft (PK_ property). A second draft on the same post, an edited
 * copy, or a second tap is refused at approval, and checked again right before posting.
 *
 * Setup: Services (+) > YouTube Data API v3 > Add. Script properties: BOT_TOKEN, WEBAPP_URL.
 * Run setup() once (authorise), redeploy the web app as a new version, press Start in the bot.
 */

const P = PropertiesService.getScriptProperties();
const RAW = 'https://raw.githubusercontent.com/zutronn/OnChain_BTC/replies/';
const OUTBOX = RAW + 'outbox.json';
const TARGETS = RAW + 'targets.json';
const YT_CHANNEL = 'UCh3CwMeOLrzO__j_kjxd5Mg'; // @onchainzones
const CAP_PER_DAY = Number(PropertiesService.getScriptProperties().getProperty('CAP_PER_DAY') || 5); // YouTube comments a day (Script property CAP_PER_DAY overrides; 15 Dec 2026: 3 -> 5)
const GAP_MIN = 45;      // minutes between two posted comments
const PC_PLATFORMS = { instagram: 1, facebook: 1, threads: 1, tiktok: 1 }; // posted by the PC run in Matt's Chrome (Threads there is signed in as @onchainzones)
const FALLBACK_MIN = 240; // approved but no PC result yet: send the tap fallback (results arrive via ?action=pcdone, or the cloud run syncs them)
const PLATFORM = { x: 'X', youtube: 'YouTube', threads: 'Threads', instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok' };

function tg(method, payload) {
  const res = UrlFetchApp.fetch('https://api.telegram.org/bot' + P.getProperty('BOT_TOKEN') + '/' + method, {
    method: 'post', contentType: 'application/json', payload: JSON.stringify(payload), muteHttpExceptions: true,
  });
  try { return JSON.parse(res.getContentText()); } catch (err) { return { ok: false }; }
}

function getJson(key) { try { return JSON.parse(P.getProperty(key) || 'null'); } catch (err) { return null; } }
function putJson(key, v) { P.setProperty(key, JSON.stringify(v)); }
function fetchJson(url) {
  const r = UrlFetchApp.fetch(url + '?t=' + Date.now(), { muteHttpExceptions: true });
  return r.getResponseCode() === 200 ? JSON.parse(r.getContentText()) : null;
}
function hk(iso) { return Utilities.formatDate(iso ? new Date(iso) : new Date(), 'Asia/Hong_Kong', 'dd/MM HH:mm'); }
function hkDay(iso) { return Utilities.formatDate(iso ? new Date(iso) : new Date(), 'Asia/Hong_Kong', 'yyyy-MM-dd'); }
function videoIdOf(it) {
  if (it.videoId) return it.videoId;
  const m = /(?:v=|youtu\.be\/|shorts\/)([\w-]{11})/.exec(it.postUrl || '');
  return m ? m[1] : null;
}

function isAuto(it) { return it && it.platform === 'youtube'; }
function isPc(it) { return it && !!PC_PLATFORMS[it.platform]; }

/** The post a draft comments on: YouTube video id, else platform + post URL without query. */
function postKey(it) {
  if (!it || !it.platform) return null;
  if (it.platform === 'youtube') { const v = videoIdOf(it); return v ? 'youtube:' + v : null; }
  const u = String(it.postUrl || '').trim().toLowerCase().replace(/[?#].*$/, '').replace(/\/+$/, '').replace(/^https?:\/\/(www\.|m\.)?/, '');
  return u ? it.platform + ':' + u : null;
}
function pkProp(key) {
  return 'PK_' + Utilities.computeDigest(Utilities.DigestAlgorithm.MD5, key).map(function (b) { return ('0' + (b & 255).toString(16)).slice(-2); }).join('');
}
/** Another draft id that already holds this post (queued, waiting for the PC or posted), or null. */
function heldBy(it, id) {
  const key = postKey(it);
  if (!key) return null;
  const all = P.getProperties();
  const live = function (o) {
    if (!o || o === id) return false;
    if (all['Q_' + o] || all['PQ_' + o] || all['F_' + o]) return true;
    try { const r = JSON.parse(all['R_' + o] || 'null'); return !!(r && (r.status === 'posted' || r.status === 'posted_manual')); } catch (err) { return false; }
  };
  try { const pk = JSON.parse(all[pkProp(key)] || 'null'); if (pk && pk.id !== id && (pk.status === 'posted' || live(pk.id))) return pk.id; } catch (err) {}
  const vid = it.platform === 'youtube' ? videoIdOf(it) : null;
  for (const k in all) {
    let o = null;
    if (k.indexOf('Q_') === 0) o = k.slice(2);
    else if (k.indexOf('PQ_') === 0) o = k.slice(3);
    else if (k.indexOf('F_') === 0) o = k.slice(2);
    if (o && o !== id) { try { if (postKey(JSON.parse(all[k]).item) === key) return o; } catch (err) {} }
    if (vid && k.indexOf('R_') === 0 && k.slice(2) !== id) {
      try { const r = JSON.parse(all[k]); if (r.status === 'posted' && r.videoId === vid) return k.slice(2); } catch (err) {}
    }
  }
  return null;
}
function claimPost(it, id, status) {
  const key = postKey(it);
  if (key) putJson(pkProp(key), { id: id, key: key, status: status, at: new Date().toISOString() });
}
function esc(t) { return String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

/** Link that opens the platform ready to reply. X and Threads intents pre-fill the text. */
function openUrl(it) {
  const u = it.postUrl || '';
  const t = encodeURIComponent(it.text || '');
  let m;
  if (it.platform === 'x' && (m = /status\/(\d+)/.exec(u))) return 'https://x.com/intent/post?in_reply_to=' + m[1] + '&text=' + t;
  if (it.platform === 'threads' && (m = /\/post\/([\w-]+)/.exec(u))) return 'https://www.threads.com/intent/post?reply_post_shortcode=' + m[1] + '&text=' + t;
  return u;
}

function xLinks(it) {
  const m = /x\.com\/([^\/?]+)\/status\/(\d+)/.exec((it.postUrl || '').replace('twitter.com', 'x.com'));
  if (!m) return [];
  return [
    { text: '❤️ Like', url: 'https://x.com/intent/like?tweet_id=' + m[2] },
    { text: '➕ Follow', url: 'https://x.com/intent/follow?screen_name=' + m[1] },
    { text: '🔁 Repost', url: 'https://x.com/intent/retweet?tweet_id=' + m[2] },
  ];
}

function kb(id, it) {
  const tap = it && !isAuto(it) && !isPc(it);
  const rows = [[
    { text: tap ? '✅ 已發' : '✅ 發', callback_data: 'a|' + id },
    { text: '✏️ 改', callback_data: 'e|' + id },
    { text: '❌ 唔要', callback_data: 'r|' + id },
  ]];
  if (tap && openUrl(it)) {
    rows.unshift([{ text: '📲 打開' + (/^(x|threads)$/.test(it.platform) ? '（字已填好）' : '，貼上留言'), url: openUrl(it) }]);
    if (it.platform === 'x' && xLinks(it).length) rows.splice(1, 0, xLinks(it));
  }
  return { inline_keyboard: rows };
}

function fallbackKb(id, it) {
  const rows = [[{ text: '✅ 已發', callback_data: 'm|' + id }, { text: '❌ 唔要', callback_data: 'r|' + id }]];
  if (openUrl(it)) rows.unshift([{ text: '📲 打開' + (it.platform === 'threads' ? '（字已填好）' : '，貼上留言'), url: openUrl(it) }]);
  return { inline_keyboard: rows };
}

function howTo(it) {
  if (isAuto(it)) return '👍 = 發（連 like + 訂閱）· 👎 = 唔要 · 回覆打字 = 改';
  if (isPc(it)) return '👍 = 交俾電腦自動發（連 like + follow' + (it.repost ? ' + repost' : '') + '）· 👎 = 唔要 · 回覆打字 = 改';
  if (it.platform === 'x') return '撳「📲 打開」→ 字已填好，撳發佈；❤️ ➕ 🔁 各撳一下 → 返嚟畀 👍 = 已發 · 👎 = 唔要';
  const step = /^(x|threads)$/.test(it.platform) ? '撳「📲 打開」→ 字已填好，撳發佈' : '撳上面段留言複製 → 撳「📲 打開」→ 貼上發佈';
  return step + ' → 返嚟畀 👍 = 已發 · 👎 = 唔要 · 回覆打字 = 改';
}

/** HTML message: the comment is in <code> so one tap copies it in Telegram. */
function draftText(it, withHow) {
  const lines = ['📝 <b>' + esc(PLATFORM[it.platform] || it.platform || '') + '</b> · ' + esc(it.target || '')];
  if (it.summary) lines.push(esc(it.summary));
  lines.push('', '留言：', '<code>' + esc(it.text || '') + '</code>', '', esc(it.postUrl || ''));
  if (it.expiresAt) lines.push('⏳ ' + hk(it.expiresAt) + ' HKT 前要' + (isAuto(it) ? '批' : '發'));
  if (withHow !== false) lines.push(howTo(it));
  lines.push('id: ' + esc(it.id));
  return lines.join('\n');
}

function idFrom(text) {
  const m = /(?:^|\n)id: (\S+)\s*$/.exec(text || '');
  return m ? m[1] : null;
}

function setDecision(id, rec) {
  rec.at = new Date().toISOString();
  putJson('D_' + id, rec);
}

/** Run once from the editor (after adding the YouTube service). Polls Telegram every minute; no webhook. */
function setup() {
  if (!P.getProperty('BOT_TOKEN')) throw new Error('Add the Script property BOT_TOKEN first.');
  Logger.log('YouTube channel: ' + whoami() + (whoami() === YT_CHANNEL ? ' (OK, On-chain Zones)' : ' (WRONG: posting is blocked)'));
  Logger.log('deleteWebhook: ' + JSON.stringify(tg('deleteWebhook', { drop_pending_updates: true })));
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(1).create();
  Logger.log('Running every minute. Web app URL: ' + (P.getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl()));
}

/** Emergency stop: no messages, no posting, until setup() runs again. */
function stop() {
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  Logger.log('deleteWebhook: ' + JSON.stringify(tg('deleteWebhook', { drop_pending_updates: true })));
}

function whoami() {
  const r = YouTube.Channels.list('id,snippet', { mine: true });
  return r.items && r.items.length ? r.items[0].id : null;
}

/** Every minute: button taps and replies, then new drafts, then at most one queued post. */
function tick() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    const res = tg('getUpdates', { offset: Number(P.getProperty('OFFSET') || 0) + 1, timeout: 0, allowed_updates: ['message', 'callback_query', 'message_reaction'] });
    (res.ok ? res.result : []).forEach(function (u) {
      P.setProperty('OFFSET', String(u.update_id));
      try { handle(u); } catch (err) { Logger.log('update ' + u.update_id + ': ' + err); }
    });
    try { sendDrafts(); } catch (err) { Logger.log('sendDrafts: ' + err); }
    try { postQueue(); } catch (err) { Logger.log('postQueue: ' + err); }
    try { pcResults(); } catch (err) { Logger.log('pcResults: ' + err); }
    prune();
  } finally {
    lock.releaseLock();
  }
}

/** Drafts from Claude's runs (cloud and PC), as JSON: {action: "draft", item: {...}} or {action: "draft", item: {id, items: [...]}} (a bundle).
 *  Sent to Matt at once. Every draft still needs his 👍 before anything is posted. */
function doPost(e) {
  let out = { ok: false };
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (body.action === 'draft' && body.item && body.item.id) {
      const it = body.item, approver = P.getProperty('APPROVER');
      const subs = Array.isArray(it.items) ? it.items : [it];
      const okItem = function (x) { return x && x.id && x.text && x.postUrl && PLATFORM[x.platform] && String(x.text).length <= 600; };
      const today = 'DC_' + hkDay(), n = Number(P.getProperty(today) || 0);
      if (!approver) out.error = 'no approver';
      else if (!subs.length || !subs.every(okItem)) out.error = 'bad item';
      else if (n + subs.length > 40) out.error = 'daily draft limit';
      else if (P.getProperty('S_' + it.id) || P.getProperty('D_' + it.id)) { out.ok = true; out.duplicate = true; }
      else { P.setProperty(today, String(n + subs.length)); sendDraft(it, approver); out.ok = !!P.getProperty('S_' + it.id); }
    }
  } catch (err) { out.error = String(err).slice(0, 200); }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function handle(u) {
  const approver = P.getProperty('APPROVER');

  if (u.message) {
    const m = u.message, chat = String(m.chat.id), text = (m.text || '').trim();
    if (m.chat.type === 'private' && /^\/start/.test(text)) {
      if (!approver) P.setProperty('APPROVER', chat);
      if (!approver || approver === chat) tg('sendMessage', { chat_id: chat, text: '收到 👍 留言草稿會傳嚟呢度。✅ 發 = 自動喺雲端發（YouTube）；✏️ 改 = 回覆草稿打新留言；❌ 唔要。' });
      return;
    }
    if (chat === approver && /^\/(stop|pause)/.test(text)) {
      P.setProperty('PAUSED', '1');
      tg('sendMessage', { chat_id: chat, text: '⏸ 已暫停發留言（草稿照收）。打 /resume 繼續。' });
      return;
    }
    if (chat === approver && /^\/resume/.test(text)) {
      P.deleteProperty('PAUSED');
      tg('sendMessage', { chat_id: chat, text: '▶️ 繼續發。' });
      return;
    }
    if (chat === approver && !m.reply_to_message && /https?:\/\//.test(text)) {
      const url = (text.match(/https?:\/\/\S+/) || [''])[0];
      const plat = /x\.com|twitter\.com/.test(url) ? 'x' : /youtu/.test(url) ? 'youtube' : /tiktok\.com/.test(url) ? 'tiktok'
        : /threads\.(net|com)/.test(url) ? 'threads' : /instagram\.com/.test(url) ? 'instagram' : /facebook\.com|fb\.watch/.test(url) ? 'facebook' : null;
      if (plat) {
        putJson('SH_' + m.message_id, { url: url, platform: plat, note: text.replace(url, '').trim(), at: new Date().toISOString() });
        tg('sendMessage', { chat_id: chat, reply_to_message_id: m.message_id, text: '收到 👌 ' + PLATFORM[plat] + ' 連結，下一輪（15/18/21/23 點）會寫草稿畀你。' });
      }
      return;
    }
    if (chat === approver && m.reply_to_message && text) {
      const id = idFrom(m.reply_to_message.text);
      const sent = id && getJson('S_' + id);
      if (sent && sent.item) {
        const n = (sent.item.rev || 0) + 1;
        const item = Object.assign({}, sent.item, { id: sent.item.id.replace(/~\d+$/, '') + '~' + n, rev: n, text: text });
        setDecision(id, { decision: 'replaced', by: item.id });
        sendDraft(item, approver);
      }
    }
    return;
  }

  if (u.message_reaction) {
    const r = u.message_reaction, chat = String(r.chat.id);
    if (chat !== approver) return;
    const map = getJson('M_' + r.message_id);
    if (!map) return;
    const emojis = (r.new_reaction || []).map(function (x) { return x.emoji || ''; }).join(' ');
    let decision = null;
    if (/👍|❤|🔥|👌|💯|🥰|😍|🤝|⚡|🎉|🏆/.test(emojis)) decision = 'approve';
    if (/👎|💩|🤮|🙈|😢|🤬|😡/.test(emojis)) decision = 'reject';
    if (decision && map.bundle) bundleAll(map.id, decision, chat, r.message_id, null);
    else if (decision) decide(map.id, decision, chat, r.message_id, null);
    return;
  }

  if (u.callback_query) {
    const q = u.callback_query, msg = q.message || {}, chat = String((msg.chat || {}).id || '');
    if (chat !== approver) { tg('answerCallbackQuery', { callback_query_id: q.id, text: '唔係你嘅草稿' }); return; }
    const parts = String(q.data || '').split('|');
    if (/^b[ar]$/.test(parts[0]) && parts[1]) {
      const subId = parts[1], bid = (getJson('S_' + subId) || {}).bundle;
      decide(subId, parts[0] === 'ba' ? 'approve' : 'reject', chat, msg.message_id, q.id, true);
      if (bid) renderBundle(bid, chat, msg.message_id);
      return;
    }
    if (/^b(aa|rr)$/.test(parts[0]) && parts[1]) {
      bundleAll(parts[1], parts[0] === 'baa' ? 'approve' : 'reject', chat, msg.message_id, q.id);
      return;
    }
    if (parts[0] === 'm' && parts[1]) {
      const f = getJson('F_' + parts[1]);
      P.deleteProperty('F_' + parts[1]);
      if (!getJson('R_' + parts[1])) putJson('R_' + parts[1], { status: 'posted_manual', platform: f && f.item ? f.item.platform : null, at: new Date().toISOString() });
      if (f && f.item) claimPost(f.item, parts[1], 'posted');
      tg('answerCallbackQuery', { callback_query_id: q.id, text: '✅ 已記低' });
      tg('editMessageText', { chat_id: chat, message_id: msg.message_id, text: (msg.text || '') + '\n\n✅ 已發（你手動）· ' + hk(), disable_web_page_preview: true, reply_markup: { inline_keyboard: [] } });
      return;
    }
    if (parts[0] === 'r' && getJson('F_' + parts[1])) {
      P.deleteProperty('F_' + parts[1]);
      putJson('R_' + parts[1], { status: 'skipped', reason: 'fallback_rejected', at: new Date().toISOString() });
      tg('answerCallbackQuery', { callback_query_id: q.id, text: '❌ 唔要' });
      tg('editMessageText', { chat_id: chat, message_id: msg.message_id, text: (msg.text || '') + '\n\n❌ 唔要 · ' + hk(), disable_web_page_preview: true, reply_markup: { inline_keyboard: [] } });
      return;
    }
    const decision = { a: 'approve', e: 'edit', r: 'reject' }[parts[0]];
    if (!decision || !parts[1]) { tg('answerCallbackQuery', { callback_query_id: q.id }); return; }
    decide(parts[1], decision, chat, msg.message_id, q.id);
  }
}

/** Apply a decision from a reaction or a button; edits the draft message to show the result. */
function decide(id, decision, chat, messageId, callbackId, quiet) {
  const prev = getJson('D_' + id);
  if (prev && prev.decision !== 'edit') { if (callbackId) tg('answerCallbackQuery', { callback_query_id: callbackId, text: '已經處理咗' }); return null; }
  const sent = getJson('S_' + id) || {};
  const item = sent.item || {};
  let label;
  if (decision === 'edit') label = '✏️ 回覆呢條訊息，直接打你想發嘅留言';
  else if (decision === 'reject') label = '❌ 唔要';
  else if (heldBy(item, id)) {
    const dup = heldBy(item, id);
    putJson('R_' + id, { status: 'skipped', reason: 'duplicate_of ' + dup, platform: item.platform, videoId: isAuto(item) ? videoIdOf(item) : undefined, at: new Date().toISOString() });
    label = '⛔ 唔發：同一個 post 已經有 ' + dup + '（一個 post 只留一次言）';
    decision = 'duplicate';
  } else if (isAuto(item) && videoIdOf(item)) {
    putJson('Q_' + id, { at: new Date().toISOString(), item: item, msg: messageId });
    claimPost(item, id, 'queued');
    label = '✅ 已批，排隊自動發（每條相隔最少 ' + GAP_MIN + ' 分鐘）';
  } else if (isPc(item)) {
    putJson('PQ_' + id, { at: new Date().toISOString(), item: item, msg: messageId });
    claimPost(item, id, 'queued');
    label = '✅ 已批，電腦開住時自動發（發完會話你；' + FALLBACK_MIN / 60 + ' 個鐘內未發就轉返你手動）';
  } else {
    putJson('R_' + id, { status: 'posted_manual', platform: item.platform, at: new Date().toISOString() });
    claimPost(item, id, 'posted');
    label = '✅ 已發（你手動）';
  }
  setDecision(id, { decision: decision });
  if (callbackId) tg('answerCallbackQuery', { callback_query_id: callbackId, text: label });
  if (quiet) return label;
  tg('editMessageText', {
    chat_id: chat, message_id: messageId,
    text: draftText(item, false) + '\n\n' + esc(label) + ' · ' + hk(),
    parse_mode: 'HTML', disable_web_page_preview: true,
    reply_markup: decision === 'edit' ? kb(id, item) : { inline_keyboard: [] },
  });
}

/** Send new drafts from outbox.json (skips sent, decided and expired ones). */
function sendDrafts() {
  const approver = P.getProperty('APPROVER');
  if (!approver) return;
  const items = fetchJson(OUTBOX);
  const now = Date.now();
  (Array.isArray(items) ? items : []).forEach(function (it) {
    if (!it || !it.id || P.getProperty('S_' + it.id) || P.getProperty('D_' + it.id)) return;
    if (it.expiresAt && Date.parse(it.expiresAt) < now) return;
    sendDraft(it, approver);
  });
}

function subLabel(sub) {
  const d = getJson('D_' + sub.id), r = getJson('R_' + sub.id);
  if (r && r.status === 'posted') return '✅ 已發';
  if (r && r.status === 'posted_manual') return '✅ 已發（你手動）';
  if (!d) return isAuto(sub) || isPc(sub) ? '待批' : '待你發';
  if (d.decision === 'reject') return '❌ 唔要';
  if (isAuto(sub)) return '✅ 已批，排隊自動發' + (sub.notBefore ? '（' + hk(sub.notBefore) + ' 後）' : '');
  if (isPc(sub)) return '✅ 已批，電腦會自動發';
  return '✅';
}

function bundleText(b) {
  const nums = ['1️⃣', '2️⃣', '3️⃣', '4️⃣', '5️⃣', '6️⃣'];
  const lines = ['📦 <b>一次過批 ' + b.items.length + ' 個平台</b>' + (b.note ? '\n' + esc(b.note) : ''), ''];
  b.items.forEach(function (sub, i) {
    lines.push(nums[i] + ' <b>' + esc(PLATFORM[sub.platform] || sub.platform) + '</b> · ' + esc(sub.target || '') + ' · <i>' + esc(subLabel(sub)) + '</i>');
    if (sub.summary) lines.push(esc(sub.summary));
    lines.push('<code>' + esc(sub.text) + '</code>');
    lines.push(esc(sub.postUrl || ''), '');
  });
  lines.push('👍 = 全部批 · 👎 = 全部唔要 · 或者逐個撳');
  lines.push('YouTube/IG/FB 批咗會自動發；X/Threads 撳「📲」字已填好，發完撳 ✅');
  lines.push('id: ' + esc(b.id));
  return lines.join('\n');
}

function bundleKb(b) {
  const nums = ['1', '2', '3', '4', '5', '6'];
  const rows = [];
  b.items.forEach(function (sub, i) {
    if (getJson('D_' + sub.id) || getJson('R_' + sub.id)) return;
    const name = nums[i] + ' ' + (PLATFORM[sub.platform] || sub.platform);
    const row = [];
    if (!isAuto(sub) && !isPc(sub) && openUrl(sub)) row.push({ text: '📲 ' + name, url: openUrl(sub) });
    row.push({ text: (isAuto(sub) || isPc(sub) ? '✅ ' : '✅ 已發 ') + name, callback_data: 'ba|' + sub.id });
    row.push({ text: '❌', callback_data: 'br|' + sub.id });
    rows.push(row);
  });
  if (rows.length > 1) rows.push([{ text: '✅ 全部批', callback_data: 'baa|' + b.id }, { text: '❌ 全部唔要', callback_data: 'brr|' + b.id }]);
  return { inline_keyboard: rows };
}

function renderBundle(bid, chat, messageId) {
  const b = (getJson('S_' + bid) || {}).item;
  if (!b) return;
  tg('editMessageText', { chat_id: chat, message_id: messageId, text: bundleText(b), parse_mode: 'HTML', disable_web_page_preview: true, reply_markup: bundleKb(b) });
}

/** Approve or reject every undecided item of a bundle. Tap platforms (X, Threads) are only approved by their own ✅ (Matt posts them). */
function bundleAll(bid, decision, chat, messageId, callbackId) {
  const b = (getJson('S_' + bid) || {}).item;
  if (!b) return;
  b.items.forEach(function (sub) {
    if (getJson('D_' + sub.id)) return;
    if (decision === 'approve' && !isAuto(sub) && !isPc(sub)) return;
    decide(sub.id, decision, chat, messageId, null, true);
  });
  if (callbackId) tg('answerCallbackQuery', { callback_query_id: callbackId, text: decision === 'approve' ? '✅ 已批' : '❌ 唔要' });
  renderBundle(bid, chat, messageId);
}

function sendDraft(it, chat) {
  if (Array.isArray(it.items)) {
    const r0 = tg('sendMessage', { chat_id: chat, text: bundleText(it), parse_mode: 'HTML', disable_web_page_preview: true, reply_markup: bundleKb(it) });
    if (r0.ok) {
      putJson('S_' + it.id, { message_id: r0.result.message_id, at: new Date().toISOString(), item: it });
      putJson('M_' + r0.result.message_id, { id: it.id, bundle: true, at: new Date().toISOString() });
      it.items.forEach(function (sub) { putJson('S_' + sub.id, { message_id: r0.result.message_id, at: new Date().toISOString(), item: sub, bundle: it.id }); });
    } else Logger.log('bundle send failed: ' + JSON.stringify(r0));
    return;
  }
  const r = tg('sendMessage', { chat_id: chat, text: draftText(it), parse_mode: 'HTML', disable_web_page_preview: true, reply_markup: kb(it.id, it) });
  if (r.ok) {
    if (it.shared) P.deleteProperty('SH_' + it.shared);
    putJson('S_' + it.id, { message_id: r.result.message_id, at: new Date().toISOString(), item: it });
    putJson('M_' + r.result.message_id, { id: it.id, at: new Date().toISOString() });
  }
}

function postedToday() {
  const all = P.getProperties(), today = hkDay();
  return Object.keys(all).filter(function (k) {
    if (k.indexOf('R_') !== 0) return false;
    const v = JSON.parse(all[k]);
    return v.status === 'posted' && (v.videoId || v.platform === 'youtube') && hkDay(v.at) === today; // YouTube only
  }).length;
}

/** Post the oldest approved YouTube item, if spacing, daily cap and pause allow. */
function postQueue() {
  if (P.getProperty('PAUSED')) return;
  const all = P.getProperties();
  const keys = Object.keys(all).filter(function (k) { return k.indexOf('Q_') === 0; })
    .sort(function (a, b) { return Date.parse(JSON.parse(all[a]).at) - Date.parse(JSON.parse(all[b]).at); });
  if (!keys.length) return;
  const last = Number(P.getProperty('LASTPOST') || 0);
  const gap = (GAP_MIN + Math.floor(Math.random() * 10)) * 60e3;
  if (Date.now() - last < gap) return;
  if (postedToday() >= CAP_PER_DAY) return;

  const ready = keys.filter(function (k) { const nb = JSON.parse(all[k]).item.notBefore; return !nb || Date.parse(nb) <= Date.now(); });
  if (!ready.length) return;
  const key = ready[0], q = JSON.parse(all[key]), id = key.slice(2), it = q.item;
  const chat = P.getProperty('APPROVER');
  P.deleteProperty(key);
  const dup = heldBy(it, id);
  if (dup) {
    putJson('R_' + id, { status: 'skipped', reason: 'duplicate_of ' + dup, videoId: videoIdOf(it), platform: 'youtube', at: new Date().toISOString() });
    tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, text: '⛔ 冇發：呢條片已經有 ' + dup + '（一條片只留一次言）', disable_web_page_preview: true });
    return;
  }
  P.setProperty('LASTPOST', String(Date.now()));
  try {
    const res = ytPost(it);
    putJson('R_' + id, Object.assign({ status: 'posted', at: new Date().toISOString() }, res));
    claimPost(it, id, 'posted');
    tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, text: (res.moderation === 'heldForReview' || res.moderation === 'likelySpam' ? '已發，但對方頻道要審核 ⏳（批咗先公開，暫時只有 OCZ 帳戶見到）' : '已發 ✅（用 On-chain Zones 頻道，公開）') + '\n' + res.commentUrl + (res.liked ? '\n👍 已 like' : '') + (res.subscribed ? '\n🔔 已訂閱' : ''), disable_web_page_preview: true });
  } catch (err) {
    putJson('R_' + id, { status: 'failed', at: new Date().toISOString(), error: String(err).slice(0, 300) });
    tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, text: '發唔到 ⚠️ ' + String(err).slice(0, 300) });
  }
}

/** Results the PC run pushed to pcdone.json; and the tap fallback for approved items the PC didn't post in time. */
function pcResults() {
  const chat = P.getProperty('APPROVER');
  const all = P.getProperties();
  const pending = Object.keys(all).filter(function (k) { return k.indexOf('PQ_') === 0; });
  if (!pending.length) return;
  const done = fetchJson(RAW + 'pcdone.json') || [];
  const byId = {};
  (Array.isArray(done) ? done : []).forEach(function (d) { if (d && d.id) byId[d.id] = d; });
  pending.forEach(function (k) {
    const id = k.slice(3), q = JSON.parse(all[k]), d = byId[id];
    if (d) {
      P.deleteProperty(k);
      putJson('R_' + id, Object.assign({ platform: q.item.platform }, d, { at: d.at || new Date().toISOString() }));
      if (d.status === 'posted') claimPost(q.item, id, 'posted');
      const extra = [d.liked ? '👍 已 like' : '', d.followed ? '➕ 已 follow' : '', d.reposted ? '🔁 已 repost' : ''].filter(String).join(' · ');
      tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, disable_web_page_preview: true,
        text: d.status === 'posted' ? '已發 ✅ ' + (d.url || '') + (extra ? '\n' + extra : '') : '電腦發唔到 ⚠️ ' + (d.error || '') + '\n下面轉返你手動。' });
      if (d.status !== 'posted') sendFallback(id, q);
      return;
    }
    const exp = q.item.expiresAt ? Date.parse(q.item.expiresAt) : Infinity;
    if (Date.now() - Date.parse(q.at) > FALLBACK_MIN * 60e3 || Date.now() > exp) {
      P.deleteProperty(k);
      sendFallback(id, q);
    }
  });
}

function sendFallback(id, q) {
  putJson('F_' + id, { at: new Date().toISOString(), item: q.item });
  tg('sendMessage', { chat_id: P.getProperty('APPROVER'), reply_to_message_id: q.msg, parse_mode: 'HTML', disable_web_page_preview: true,
    text: '💻 電腦未發到（可能熄咗），要你自己發：\n<code>' + esc(q.item.text) + '</code>\n撳上面段字複製 → 撳「📲 打開」→ 貼上發佈 → 撳 ✅ 已發',
    reply_markup: fallbackKb(id, q.item) });
}

/** Comment, like, subscribe: official YouTube Data API, as the authorised channel only. */
function ytPost(it) {
  const me = whoami();
  if (me !== YT_CHANNEL) throw new Error('authorised channel is ' + me + ', not On-chain Zones; nothing posted');
  const vid = videoIdOf(it);
  const text = String(it.text || '').trim();
  if (!vid || !text) throw new Error('missing video or text');
  const c = YouTube.CommentThreads.insert({ snippet: { videoId: vid, topLevelComment: { snippet: { textOriginal: text } } } }, 'snippet');
  const out = { videoId: vid, commentId: c.id, commentUrl: 'https://www.youtube.com/watch?v=' + vid + '&lc=' + c.id, liked: false, subscribed: false };
  try { Utilities.sleep(3000); const cm = YouTube.Comments.list('snippet', { id: c.id }); out.moderation = (cm.items && cm.items[0] && cm.items[0].snippet.moderationStatus) || 'published'; } catch (err) { out.moderation = 'unknown'; }
  if (it.like !== false) { try { YouTube.Videos.rate(vid, 'like'); out.liked = true; } catch (err) { out.likeError = String(err).slice(0, 120); } }
  if (it.subscribe !== false) {
    try {
      const chId = it.channelId || YouTube.Videos.list('snippet', { id: vid }).items[0].snippet.channelId;
      const s = YouTube.Subscriptions.list('id', { mine: true, forChannelId: chId });
      if (!s.items || !s.items.length) { YouTube.Subscriptions.insert({ snippet: { resourceId: { kind: 'youtube#channel', channelId: chId } } }, 'snippet'); out.subscribed = true; }
    } catch (err) { out.subscribeError = String(err).slice(0, 120); }
  }
  return out;
}

/** Channel id + uploads playlist for a target {handle} or {channelId}, cached. */
function channelInfo(t) {
  const key = 'C_' + (t.channelId || t.handle || t.fromVideo);
  const cached = getJson(key);
  if (cached) return cached;
  if (t.fromVideo && !t.channelId) t = { channelId: YouTube.Videos.list('snippet', { id: t.fromVideo }).items[0].snippet.channelId };
  const r = t.channelId
    ? YouTube.Channels.list('id,snippet,contentDetails', { id: t.channelId })
    : YouTube.Channels.list('id,snippet,contentDetails', { forHandle: t.handle });
  if (!r.items || !r.items.length) throw new Error('channel not found');
  const ch = r.items[0];
  const info = { id: ch.id, title: ch.snippet.title, uploads: ch.contentDetails.relatedPlaylists.uploads, at: new Date().toISOString() };
  putJson(key, info);
  return info;
}

/** New videos (last `hours`) from targets.json with what a draft needs. About 3-5 quota units per channel. */
function candidates(hours) {
  const targets = fetchJson(TARGETS) || [];
  const since = Date.now() - hours * 3600e3;
  const out = [], errors = [];
  const done = {};
  const all = P.getProperties();
  Object.keys(all).forEach(function (k) {
    try {
      if (k.indexOf('R_') === 0) { const v = JSON.parse(all[k]); if (v.videoId && v.status === 'posted') done[v.videoId] = true; }
      if (k.indexOf('Q_') === 0) { const v = videoIdOf(JSON.parse(all[k]).item || {}); if (v) done[v] = true; } // approved, waiting to post
    } catch (err) {}
  });
  targets.forEach(function (t) {
    try {
      const ch = channelInfo(t);
      const pl = YouTube.PlaylistItems.list('contentDetails', { playlistId: ch.uploads, maxResults: 4 });
      const ids = (pl.items || []).map(function (i) { return i.contentDetails.videoId; });
      if (!ids.length) return;
      const vs = YouTube.Videos.list('snippet,statistics,contentDetails', { id: ids.join(',') });
      (vs.items || []).forEach(function (v) {
        if (Date.parse(v.snippet.publishedAt) < since) return;
        let comments = [];
        try {
          const ct = YouTube.CommentThreads.list('snippet', { videoId: v.id, order: 'relevance', maxResults: 8, textFormat: 'plainText' });
          comments = (ct.items || []).map(function (c) { const s = c.snippet.topLevelComment.snippet; return { likes: s.likeCount, text: String(s.textDisplay).slice(0, 300) }; });
        } catch (err) { comments = []; }
        out.push({
          target: ch.title, handle: t.handle || null, channelId: ch.id, pool: t.pool || 'core',
          videoId: v.id, url: 'https://www.youtube.com/watch?v=' + v.id, title: v.snippet.title,
          publishedAt: v.snippet.publishedAt, ageHours: Math.round((Date.now() - Date.parse(v.snippet.publishedAt)) / 36e5 * 10) / 10,
          duration: v.contentDetails.duration, views: Number(v.statistics.viewCount || 0), likes: Number(v.statistics.likeCount || 0),
          commentCount: Number(v.statistics.commentCount || 0), alreadyCommented: !!done[v.id],
          description: String(v.snippet.description || '').slice(0, 1500), topComments: comments,
        });
      });
    } catch (err) { errors.push({ target: t.handle || t.channelId || t.fromVideo, error: String(err).slice(0, 160) }); }
  });
  out.sort(function (a, b) { return b.views / Math.max(a.ageHours, 0.5) - a.views / Math.max(b.ageHours, 0.5); });
  return { candidates: out, errors: errors };
}

/** Read endpoints for Claude's cloud runs. */
function doGet(e) {
  const p = (e && e.parameter) || {};
  const action = p.action || 'ping';
  let out = { ok: true };
  try {
    if (action === 'candidates') Object.assign(out, candidates(Number(p.hours || 24)));
    if (action === 'pcdone' && p.id) {
      // The PC run reports a result here (only for ids still waiting in the PC queue or the tap fallback).
      const q = getJson('PQ_' + p.id), f = getJson('F_' + p.id);
      if (!q && !f) { out.ok = false; out.error = 'not pending'; }
      else {
        const rec = { status: p.status === 'failed' ? 'failed' : 'posted', url: p.url || '', liked: p.liked === '1', followed: p.followed === '1', reposted: p.reposted === '1', error: p.error || '', platform: (q || f).item.platform, at: new Date().toISOString(), via: 'pc' };
        P.deleteProperty('PQ_' + p.id); P.deleteProperty('F_' + p.id);
        putJson('R_' + p.id, rec);
        if (rec.status === 'posted') claimPost((q || f).item, p.id, 'posted');
        const extra = [rec.liked ? '👍 已 like' : '', rec.followed ? '➕ 已 follow' : '', rec.reposted ? '🔁 已 repost' : ''].filter(String).join(' · ');
        tg('sendMessage', { chat_id: P.getProperty('APPROVER'), reply_to_message_id: (q || {}).msg, disable_web_page_preview: true,
          text: rec.status === 'posted' ? '已發 ✅ ' + (PLATFORM[rec.platform] || '') + '（電腦用 On-chain Zones 帳戶）\n' + rec.url + (extra ? '\n' + extra : '') : '電腦發唔到 ⚠️ ' + (PLATFORM[rec.platform] || '') + ' ' + rec.error });
        if (rec.status === 'failed' && q) sendFallback(p.id, q);
        out.recorded = rec;
      }
    }
    if (action === 'verify' && p.video && p.id) {
      // Is our comment public? Published threads are listed to everyone; held-for-review ones are not.
      let found = null, page = '', n = 0;
      do {
        const r = YouTube.CommentThreads.list('snippet', { videoId: p.video, order: 'time', maxResults: 100, pageToken: page || undefined, textFormat: 'plainText' });
        (r.items || []).forEach(function (t) { if (t.id === p.id) found = { author: t.snippet.topLevelComment.snippet.authorDisplayName, authorChannel: (t.snippet.topLevelComment.snippet.authorChannelId || {}).value, text: t.snippet.topLevelComment.snippet.textDisplay, likes: t.snippet.topLevelComment.snippet.likeCount, replies: t.snippet.totalReplyCount }; });
        page = r.nextPageToken; n++;
      } while (!found && page && n < 3);
      out.comment = found;
      try { const c = YouTube.Comments.list('snippet', { id: p.id }); out.existsForAuthor = !!(c.items && c.items.length); if (out.existsForAuthor) out.moderationStatus = c.items[0].snippet.moderationStatus || 'published'; out.isPublic = out.moderationStatus === 'published'; } catch (err) { out.commentsListError = String(err).slice(0, 160); }
    }
    if (action === 'whoami') { out.channel = whoami(); out.expected = YT_CHANNEL; out.match = out.channel === YT_CHANNEL; }
    if (action === 'status' || action === 'decisions') {
      const all = P.getProperties(), d = {}, r = {}, q = [], sh = {}, pq = [];
      Object.keys(all).forEach(function (k) {
        if (k.indexOf('D_') === 0) d[k.slice(2)] = JSON.parse(all[k]);
        if (k.indexOf('R_') === 0) r[k.slice(2)] = JSON.parse(all[k]);
        if (k.indexOf('Q_') === 0) q.push(k.slice(2));
        if (k.indexOf('SH_') === 0) sh[k.slice(3)] = JSON.parse(all[k]);
        if (k.indexOf('PQ_') === 0) pq.push(Object.assign({ id: k.slice(3) }, JSON.parse(all[k])));
      });
      out.decisions = d; out.results = r; out.queue = q; out.shared = sh; out.pcQueue = pq; out.postedToday = postedToday(); out.cap = CAP_PER_DAY;
      out.paused = !!P.getProperty('PAUSED');
      out.running = ScriptApp.getProjectTriggers().length > 0;
    }
  } catch (err) { out = { ok: false, error: String(err).slice(0, 300) }; }
  out.approverSet = !!P.getProperty('APPROVER');
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

/** Keep script properties small: drop records older than 14 days. */
function prune() {
  const all = P.getProperties(), cutoff = Date.now() - 14 * 864e5;
  Object.keys(all).forEach(function (k) {
    if (!/^(D|S|R|M|SH|F|DC|PK)_/.test(k)) return;
    const limit = k.indexOf('PK_') === 0 ? Date.now() - 60 * 864e5 : cutoff; // one-comment-per-post claims last 60 days
    try { const v = JSON.parse(all[k]); if (v.at && Date.parse(v.at) < limit) P.deleteProperty(k); } catch (err) {}
  });
}
