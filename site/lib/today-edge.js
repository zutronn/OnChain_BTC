// Server side of "Today's consensus": reads the published snapshot (the same files the dashboard page reads)
// and counts requests to /today.json. Runs in Netlify Edge Functions (web-standard JavaScript only).
import { summarize, historyTail } from "./today-core.js";

const DATA_DEFAULT = "https://raw.githubusercontent.com/zutronn/onchain_btc/data/";
// Same public project address and publishable key the pages already carry.
const SB = "https://hpmsfedygdbuihzhjrbk.supabase.co";
const SB_KEY = "sb_publishable_kD3ept03_El7QiGlHsxjTw_IS-9dGWB";

const env = k => { try { return globalThis.Netlify && Netlify.env ? Netlify.env.get(k) : undefined; } catch (e) { return undefined; } };

// ---------- snapshot ----------
const TTL_MS = 60000;      // ask GitHub again at most once a minute per running instance
const FILES = ["indicators.json", "history.json", "close.json"];
let memo = null;           // { at, parts: {file: {etag, data}} }

async function getFile(base, name, old) {
  const headers = old && old.etag ? { "if-none-match": old.etag } : {};
  const r = await fetch(base + name, { headers, signal: AbortSignal.timeout(2500) });
  if (r.status === 304 && old) return old;
  if (!r.ok) throw new Error(name + " " + r.status);
  let data = await r.json();
  if (name === "history.json") data = historyTail(data);   // keep the last few days only
  return { etag: r.headers.get("etag"), data };
}

/** {ind, hist, close} from the published snapshot, or null when it cannot be read and nothing is held. */
export async function snapshot() {
  const now = Date.now();
  if (memo && now - memo.at < TTL_MS) return memo.inp;
  const base = env("DATA_BASE") || DATA_DEFAULT;
  try {
    const old = (memo && memo.parts) || {};
    const [i, h, c] = await Promise.all(FILES.map((f, k) => getFile(base, f, old[f]).catch(e => { if (k === 2) return { etag: null, data: null }; throw e; })));
    const parts = { [FILES[0]]: i, [FILES[1]]: h, [FILES[2]]: c };
    memo = { at: now, parts, inp: { ind: i.data, hist: h.data, close: c.data } };
  } catch (e) {
    console.log("today: snapshot not read (" + (e && e.message) + ")" + (memo ? "; using the one held" : ""));
    if (!memo) return null;
    memo.at = now - TTL_MS + 15000;   // try again in 15 s
  }
  return memo.inp;
}

/** The summary right now (staleness depends on the clock, so it is worked out per request). */
export async function summaryNow() {
  const inp = await snapshot();
  return inp ? { S: summarize(inp.ind, inp.hist, inp.close, Date.now()), inp } : null;
}

// ---------- request counting for /today.json ----------
// No address is stored. The network part of the address (IPv4 /24, IPv6 /48) is sent to the database,
// which keeps only a salted one-way hash of it (the salt never leaves the database).
export function netOf(ip) {
  if (!ip || typeof ip !== "string") return "";
  let a = ip.trim().toLowerCase();
  const m4 = a.match(/^(?:::(?:ffff:)?)?(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (m4) return m4.slice(1).every(x => +x <= 255) ? m4[1] + "." + m4[2] + "." + m4[3] + ".0/24" : "";
  if (a.indexOf(":") < 0) return "";
  a = a.replace(/%.*$/, "");
  const [head, tail] = a.split("::");
  const h = head ? head.split(":") : [], t = tail != null && tail !== "" ? tail.split(":") : [];
  const full = a.indexOf("::") >= 0 ? [...h, ...Array(Math.max(0, 8 - h.length - t.length)).fill("0"), ...t] : h;
  if (full.length !== 8 || full.some(x => !/^[0-9a-f]{1,4}$/.test(x))) return "";
  return full.slice(0, 3).map(x => x.replace(/^0+(?=.)/, "")).join(":") + "::/48";
}

const AGENTS = [
  ["chatgpt-user", /chatgpt-user/i], ["oai-searchbot", /oai-searchbot/i], ["gptbot", /gptbot/i],
  ["claude-user", /claude-user/i], ["claude-searchbot", /claude-searchbot/i], ["claudebot", /claudebot|anthropic-ai|claude-web/i],
  ["perplexity-user", /perplexity-user/i], ["perplexitybot", /perplexitybot/i],
  ["gemini", /google-extended|google-cloudvertexbot|gemini/i], ["googlebot", /googlebot|googleother|google-inspectiontool/i],
  ["bingbot", /bingbot|bingpreview|copilot/i], ["mistral", /mistralai/i], ["grok", /\bxai\b|grok/i], ["meta-ai", /meta-externalagent|meta-externalfetcher|facebookbot/i],
  ["duckassist", /duckassistbot|duckduckbot/i], ["applebot", /applebot/i], ["amazonbot", /amazonbot/i], ["bytespider", /bytespider/i],
  ["ccbot", /ccbot/i], ["youbot", /youbot/i], ["cohere", /cohere/i], ["seo-crawler", /ahrefs|semrush|mj12bot|dotbot|petalbot|yandex|baiduspider|dataforseo/i],
  ["curl", /^curl\//i], ["wget", /^wget\//i], ["python", /python-requests|python-httpx|aiohttp|python-urllib|httpx/i],
  ["node", /node-fetch|undici|axios|^node|got \(/i], ["go", /go-http-client/i], ["java", /okhttp|java\/|apache-httpclient/i], ["postman", /postmanruntime|insomnia/i],
  ["other-bot", /bot\b|crawler|spider|fetch|http/i], ["browser", /mozilla\//i],
];
export function agentOf(ua) {
  if (!ua) return "none";
  for (const [name, re] of AGENTS) if (re.test(ua)) return name;
  return "other";
}

/** Is this one of our own requests? (so it is counted apart and left out of the outside numbers) */
export function isOwn(request, url, context) {
  const h = request.headers, ua = h.get("user-agent") || "", ref = h.get("referer") || "";
  if (url.searchParams.has("self") || /(?:^|;\s*)ocz_self=1/.test(h.get("cookie") || "")) return true;
  if (h.get("x-ocz-self") || /ocz-internal/i.test(ua)) return true;
  try { const rh = new URL(ref).hostname; if (rh === url.hostname || /(^|\.)onchainzones\.com$/.test(rh) || /onchain-btc\.netlify\.app$/.test(rh)) return true; } catch (e) {}
  const dc = context && context.deploy && context.deploy.context;
  if (dc && dc !== "production") return true;      // deploy previews and branch deploys
  return false;
}

export async function countHit(request, url, context) {
  try {
    const ua = request.headers.get("user-agent") || "";
    const body = { p_net: netOf(context && context.ip), p_agent: agentOf(ua), p_own: isOwn(request, url, context),
      p_cat: (request.headers.get("netlify-agent-category") || "").slice(0, 40) };
    const r = await fetch(SB + "/rest/v1/rpc/today_hit", { method: "POST", signal: AbortSignal.timeout(3000),
      headers: { apikey: SB_KEY, authorization: "Bearer " + SB_KEY, "content-type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) console.log("today: count not stored (" + r.status + ")");
  } catch (e) { console.log("today: count not stored (" + (e && e.message) + ")"); }
}
