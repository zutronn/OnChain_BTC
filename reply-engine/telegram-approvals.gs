/**
 * AIBIZ Reply Engine: cloud-only approvals + YouTube poster on Google Apps Script (free, runs without any PC).
 *
 * Flow
 *  1. Claude's cloud run reads  <web app URL>?action=candidates  (new videos from targets.json, with title,
 *     description and top comments), writes drafts to outbox.json on the `replies` branch.
 *  2. Every minute this script sends new drafts to Matt's Telegram with ✅ 發 / ✏️ 改 / ❌ 唔要.
 *  3. ✅ on a YouTube draft = queued. The queue posts the comment through the official YouTube API as the
 *     On-chain Zones channel, likes the video and subscribes to the channel (first time), one item at a time,
 *     at least GAP_MIN minutes apart, at most CAP_PER_DAY a day. Telegram gets the comment link.
 *  4. ✏️ then reply to the draft with the new text = a new draft with that text, ready to approve.
 *  5. Claude's next run reads  ?action=status  and logs results to the Control Room.
 *
 * Safety: refuses to post unless the authorised YouTube channel is YT_CHANNEL. stop() halts everything.
 *
 * Setup: Services (+) > YouTube Data API v3 > Add. Script properties: BOT_TOKEN, WEBAPP_URL.
 * Relay: supabase/functions/ocz-telegram-relay (forwards Telegram to doPost). Run setup() once (authorise),
 * redeploy the web app as a new version, press Start in the bot. No relay? Run setupPolling() instead.
 */

const P = PropertiesService.getScriptProperties();
const RAW = 'https://raw.githubusercontent.com/zutronn/OnChain_BTC/replies/';
const OUTBOX = RAW + 'outbox.json';
const TARGETS = RAW + 'targets.json';
const YT_CHANNEL = 'UCh3CwMeOLrzO__j_kjxd5Mg'; // @onchainzones
const CAP_PER_DAY = 3;   // YouTube comments a day (weeks 1-2)
const GAP_MIN = 45;      // minutes between two posted comments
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

function kb(id) {
  return { inline_keyboard: [[
    { text: '✅ 發', callback_data: 'a|' + id },
    { text: '✏️ 改', callback_data: 'e|' + id },
    { text: '❌ 唔要', callback_data: 'r|' + id },
  ]] };
}

function draftText(it) {
  const lines = ['📝 ' + (PLATFORM[it.platform] || it.platform || '') + ' · ' + (it.target || '')];
  if (it.summary) lines.push(it.summary);
  lines.push('', '留言：', it.text || '', '', it.postUrl || '');
  if (it.expiresAt) lines.push('⏳ ' + hk(it.expiresAt) + ' HKT 前要批');
  lines.push('id: ' + it.id);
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

/** Run once from the editor (after adding the YouTube service). Instant buttons: Telegram -> RELAY (a tiny
 *  forwarder that answers Telegram with 200 at once) -> doPost here. A direct webhook to Apps Script loops,
 *  because Apps Script answers with a 302 that Telegram treats as a failure and re-sends. */
const RELAY = 'https://haaitfvwtwrpbpzxnmey.supabase.co/functions/v1/ocz-telegram-relay';
function setup() {
  if (!P.getProperty('BOT_TOKEN')) throw new Error('Add the Script property BOT_TOKEN first.');
  if (!/^[A-Za-z0-9_-]{16,256}$/.test(P.getProperty('HOOK_KEY') || '')) P.setProperty('HOOK_KEY', Utilities.getUuid().replace(/-/g, ''));
  P.deleteProperty('POLL');
  Logger.log('YouTube channel: ' + whoami() + (whoami() === YT_CHANNEL ? ' (OK, On-chain Zones)' : ' (WRONG: posting is blocked)'));
  Logger.log('setWebhook: ' + JSON.stringify(tg('setWebhook', { url: RELAY, secret_token: P.getProperty('HOOK_KEY'), allowed_updates: ['message', 'callback_query'], max_connections: 5 })));
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(5).create();
  Logger.log('Buttons instant via relay; drafts and queue checked every 5 minutes.');
}

/** Fallback without the relay: poll Telegram every minute (buttons react within a minute). */
function setupPolling() {
  Logger.log('deleteWebhook: ' + JSON.stringify(tg('deleteWebhook', { drop_pending_updates: false })));
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(1).create();
  P.setProperty('POLL', '1');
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

/** Timer: drafts and the posting queue (and Telegram polling only in fallback mode). */
function tick() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    if (P.getProperty('POLL')) {
      const res = tg('getUpdates', { offset: Number(P.getProperty('OFFSET') || 0) + 1, timeout: 0, allowed_updates: ['message', 'callback_query'] });
      (res.ok ? res.result : []).forEach(function (u) {
        P.setProperty('OFFSET', String(u.update_id));
        try { handle(u); } catch (err) { Logger.log('update ' + u.update_id + ': ' + err); }
      });
    }
    try { sendDrafts(); } catch (err) { Logger.log('sendDrafts: ' + err); }
    try { postQueue(); } catch (err) { Logger.log('postQueue: ' + err); }
    prune();
  } finally {
    lock.releaseLock();
  }
}

/** Telegram updates forwarded by the relay (?s= carries Telegram's secret-token header). Each update once. */
function doPost(e) {
  const done = ContentService.createTextOutput('ok');
  const key = P.getProperty('HOOK_KEY');
  if (!key || !e || !e.parameter || e.parameter.s !== key || !e.postData) return done;
  let u;
  try { u = JSON.parse(e.postData.contents); } catch (err) { return done; }
  const cache = CacheService.getScriptCache();
  if (!u || !u.update_id || cache.get('u' + u.update_id)) return done;
  cache.put('u' + u.update_id, '1', 21600);
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return done;
  try {
    try { handle(u); } catch (err) { Logger.log('update ' + u.update_id + ': ' + err); }
    try { sendDrafts(); } catch (err) { Logger.log('sendDrafts: ' + err); }
    try { postQueue(); } catch (err) { Logger.log('postQueue: ' + err); }
  } finally {
    lock.releaseLock();
  }
  return done;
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

  if (u.callback_query) {
    const q = u.callback_query, msg = q.message || {}, chat = String((msg.chat || {}).id || '');
    if (chat !== approver) { tg('answerCallbackQuery', { callback_query_id: q.id, text: '唔係你嘅草稿' }); return; }
    const parts = String(q.data || '').split('|');
    const decision = { a: 'approve', e: 'edit', r: 'reject' }[parts[0]];
    const id = parts[1];
    if (!decision || !id) { tg('answerCallbackQuery', { callback_query_id: q.id }); return; }
    const prev = getJson('D_' + id);
    if (prev && prev.decision !== 'edit') { tg('answerCallbackQuery', { callback_query_id: q.id, text: '已經處理咗' }); return; }

    const sent = getJson('S_' + id) || {};
    const item = sent.item || {};
    let label;
    if (decision === 'edit') {
      label = '✏️ 回覆呢條訊息，直接打你想發嘅留言';
    } else if (decision === 'reject') {
      label = '❌ 唔要';
    } else if (item.platform === 'youtube' && videoIdOf(item)) {
      putJson('Q_' + id, { at: new Date().toISOString(), item: item, msg: msg.message_id });
      label = '✅ 已批，排隊自動發（每條相隔最少 ' + GAP_MIN + ' 分鐘）';
    } else {
      label = '✅ 已批（呢個平台雲端發唔到，要自己貼）';
    }
    if (decision !== 'edit') setDecision(id, { decision: decision });
    else setDecision(id, { decision: 'edit' });
    tg('answerCallbackQuery', { callback_query_id: q.id, text: label });
    tg('editMessageText', {
      chat_id: chat, message_id: msg.message_id,
      text: (msg.text || '') + '\n\n' + label + ' · ' + hk(),
      disable_web_page_preview: true,
      reply_markup: decision === 'edit' ? kb(id) : { inline_keyboard: [] },
    });
  }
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

function sendDraft(it, chat) {
  const r = tg('sendMessage', { chat_id: chat, text: draftText(it), disable_web_page_preview: true, reply_markup: kb(it.id) });
  if (r.ok) putJson('S_' + it.id, { message_id: r.result.message_id, at: new Date().toISOString(), item: it });
}

function postedToday() {
  const all = P.getProperties(), today = hkDay();
  return Object.keys(all).filter(function (k) {
    if (k.indexOf('R_') !== 0) return false;
    const v = JSON.parse(all[k]);
    return v.status === 'posted' && hkDay(v.at) === today;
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

  const key = keys[0], q = JSON.parse(all[key]), id = key.slice(2), it = q.item;
  P.deleteProperty(key);
  P.setProperty('LASTPOST', String(Date.now()));
  const chat = P.getProperty('APPROVER');
  try {
    const res = ytPost(it);
    putJson('R_' + id, Object.assign({ status: 'posted', at: new Date().toISOString() }, res));
    tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, text: '已發 ✅ ' + res.commentUrl + (res.liked ? '\n👍 已 like' : '') + (res.subscribed ? '\n🔔 已訂閱' : ''), disable_web_page_preview: true });
  } catch (err) {
    putJson('R_' + id, { status: 'failed', at: new Date().toISOString(), error: String(err).slice(0, 300) });
    tg('sendMessage', { chat_id: chat, reply_to_message_id: q.msg, text: '發唔到 ⚠️ ' + String(err).slice(0, 300) });
  }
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
  Object.keys(all).forEach(function (k) { if (k.indexOf('R_') === 0) { const v = JSON.parse(all[k]); if (v.videoId) done[v.videoId] = true; } });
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
    if (action === 'whoami') { out.channel = whoami(); out.expected = YT_CHANNEL; out.match = out.channel === YT_CHANNEL; }
    if (action === 'status' || action === 'decisions') {
      const all = P.getProperties(), d = {}, r = {}, q = [];
      Object.keys(all).forEach(function (k) {
        if (k.indexOf('D_') === 0) d[k.slice(2)] = JSON.parse(all[k]);
        if (k.indexOf('R_') === 0) r[k.slice(2)] = JSON.parse(all[k]);
        if (k.indexOf('Q_') === 0) q.push(k.slice(2));
      });
      out.decisions = d; out.results = r; out.queue = q; out.postedToday = postedToday(); out.cap = CAP_PER_DAY;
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
    if (!/^(D|S|R)_/.test(k)) return;
    try { const v = JSON.parse(all[k]); if (v.at && Date.parse(v.at) < cutoff) P.deleteProperty(k); } catch (err) {}
  });
}
