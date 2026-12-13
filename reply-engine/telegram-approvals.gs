/**
 * AIBIZ Reply Engine: Telegram approval bot on Google Apps Script (free, instant buttons).
 *
 * What it does
 *  - Every 5 minutes: reads drafts from https://raw.githubusercontent.com/zutronn/OnChain_BTC/replies/outbox.json
 *    and sends each new, unexpired draft to Matt with buttons: ✅ 發 / ✏️ 改 / ❌ 唔要.
 *  - Button taps arrive instantly (Telegram webhook -> doPost): the message updates at once and the decision is saved.
 *  - Reply to a draft message with text = an edit note for that draft.
 *  - Claude's reply runs read all decisions from this web app's URL: <web app URL>?action=decisions
 *
 * One-time setup (about 5 minutes)
 *  1. Telegram @BotFather: /newbot, give it a name (e.g. "OCZ Reply Approvals"), copy the token.
 *  2. script.google.com > New project > paste this whole file over Code.gs > Save.
 *  3. Deploy > New deployment > type "Web app" > Execute as: Me, Who has access: Anyone > Deploy > Authorize. Copy the URL ending in /exec.
 *  4. Project Settings (gear) > Script properties > Add BOT_TOKEN = the token from step 1, and WEBAPP_URL = the /exec URL > Save.
 *  5. Back in the editor, choose the function "setup" in the toolbar and press Run (allow access if asked).
 *  6. Open your new bot in Telegram and press Start. Send the web app URL (from step 4) to Claude.
 */

const P = PropertiesService.getScriptProperties();
const OUTBOX = 'https://raw.githubusercontent.com/zutronn/OnChain_BTC/replies/outbox.json';
const PLATFORM = { x: 'X', youtube: 'YouTube', threads: 'Threads', instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok' };
const LABEL = { approve: '✅ 已批，會喺時間表發', reject: '❌ 唔要', edit: '✏️ 回覆呢條訊息，講點改' };

function tg(method, payload) {
  const res = UrlFetchApp.fetch('https://api.telegram.org/bot' + P.getProperty('BOT_TOKEN') + '/' + method, {
    method: 'post', contentType: 'application/json', payload: JSON.stringify(payload), muteHttpExceptions: true,
  });
  try { return JSON.parse(res.getContentText()); } catch (err) { return { ok: false }; }
}

function ok() { return ContentService.createTextOutput('ok'); }

function hk(iso) {
  const d = iso ? new Date(iso) : new Date();
  return Utilities.formatDate(d, 'Asia/Hong_Kong', 'dd/MM HH:mm');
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
  const prev = JSON.parse(P.getProperty('D_' + id) || '{}');
  rec.at = new Date().toISOString();
  if (rec.decision === 'edit' && !rec.note && prev.note) rec.note = prev.note;
  P.setProperty('D_' + id, JSON.stringify(rec));
}

/** Run once from the editor after deploying the web app. */
function setup() {
  if (!P.getProperty('BOT_TOKEN')) throw new Error('Add the Script property BOT_TOKEN first (Project Settings > Script properties).');
  if (!P.getProperty('HOOK_KEY')) P.setProperty('HOOK_KEY', Utilities.getUuid().replace(/-/g, ''));
  // Use the deployed /exec URL. Run from the editor, getUrl() returns the /dev test URL, which Telegram cannot call.
  const url = P.getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl();
  if (!url || /\/dev$/.test(url)) throw new Error('Add the Script property WEBAPP_URL = the deployed Web app URL ending in /exec, then run setup again.');
  const hook = tg('setWebhook', {
    url: url + '?k=' + P.getProperty('HOOK_KEY'),
    allowed_updates: ['message', 'callback_query'],
    drop_pending_updates: true,
  });
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('sendDrafts').timeBased().everyMinutes(5).create();
  Logger.log('Web app URL (send this to Claude): ' + url);
  Logger.log('setWebhook: ' + JSON.stringify(hook));
}

/** Telegram webhook: button taps, /start, and replies with edit notes. */
function doPost(e) {
  if (!e || !e.parameter || e.parameter.k !== P.getProperty('HOOK_KEY')) return ok();
  const u = JSON.parse(e.postData.contents);
  const approver = P.getProperty('APPROVER');

  if (u.message) {
    const m = u.message, chat = String(m.chat.id), text = (m.text || '').trim();
    if (m.chat.type === 'private' && /^\/start/.test(text)) {
      if (!approver) P.setProperty('APPROVER', chat);
      if (!approver || approver === chat) tg('sendMessage', { chat_id: chat, text: '收到 👍 之後留言草稿會傳嚟呢度：撳 ✅ 發 / ✏️ 改 / ❌ 唔要。' });
      return ok();
    }
    if (chat === approver && m.reply_to_message) {
      const id = idFrom(m.reply_to_message.text);
      if (id) {
        setDecision(id, { decision: 'edit', note: text });
        tg('sendMessage', { chat_id: chat, reply_to_message_id: m.message_id, text: '收到，下一輪會照你講嘅改，再傳返畀你批。' });
      }
    }
    return ok();
  }

  if (u.callback_query) {
    const q = u.callback_query, msg = q.message || {}, chat = String((msg.chat || {}).id || '');
    if (chat !== approver) { tg('answerCallbackQuery', { callback_query_id: q.id, text: '唔係你嘅草稿' }); return ok(); }
    const parts = String(q.data || '').split('|');
    const decision = { a: 'approve', e: 'edit', r: 'reject' }[parts[0]];
    const id = parts[1];
    if (!decision || !id) { tg('answerCallbackQuery', { callback_query_id: q.id }); return ok(); }
    setDecision(id, { decision: decision });
    tg('answerCallbackQuery', { callback_query_id: q.id, text: LABEL[decision] });
    tg('editMessageText', {
      chat_id: chat, message_id: msg.message_id,
      text: (msg.text || '') + '\n\n' + LABEL[decision] + ' · ' + hk(),
      disable_web_page_preview: true,
      reply_markup: decision === 'edit' ? kb(id) : { inline_keyboard: [] },
    });
  }
  return ok();
}

/** Read by Claude's reply runs: ?action=decisions returns every decision. */
function doGet(e) {
  const action = (e && e.parameter && e.parameter.action) || 'ping';
  let out = { ok: true };
  if (action === 'decisions') {
    const all = P.getProperties(), d = {};
    Object.keys(all).forEach(function (k) { if (k.indexOf('D_') === 0) d[k.slice(2)] = JSON.parse(all[k]); });
    out.decisions = d;
  }
  out.approverSet = !!P.getProperty('APPROVER');
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

/** Every 5 minutes: send new drafts from outbox.json. */
function sendDrafts() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    const approver = P.getProperty('APPROVER');
    if (!approver) return;
    const res = UrlFetchApp.fetch(OUTBOX + '?t=' + Date.now(), { muteHttpExceptions: true });
    if (res.getResponseCode() !== 200) return;
    const items = JSON.parse(res.getContentText());
    const now = Date.now();
    (Array.isArray(items) ? items : []).forEach(function (it) {
      if (!it || !it.id || P.getProperty('S_' + it.id) || P.getProperty('D_' + it.id)) return;
      if (it.expiresAt && Date.parse(it.expiresAt) < now) return;
      const r = tg('sendMessage', { chat_id: approver, text: draftText(it), disable_web_page_preview: true, reply_markup: kb(it.id) });
      if (r.ok) P.setProperty('S_' + it.id, JSON.stringify({ message_id: r.result.message_id, at: new Date().toISOString() }));
    });
    prune();
  } finally {
    lock.releaseLock();
  }
}

/** Keep script properties small: drop records older than 14 days. */
function prune() {
  const all = P.getProperties(), cutoff = Date.now() - 14 * 864e5;
  Object.keys(all).forEach(function (k) {
    if (k.indexOf('D_') !== 0 && k.indexOf('S_') !== 0) return;
    try { const v = JSON.parse(all[k]); if (v.at && Date.parse(v.at) < cutoff) P.deleteProperty(k); } catch (err) {}
  });
}
