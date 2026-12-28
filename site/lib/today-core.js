// "Today's consensus": one summary of the published snapshot, used in three places so they cannot drift apart:
//   1. the dashboard page in the browser (same objects that feed the tiles and the consensus chart),
//   2. the block written into the page's HTML on the server (site/edge-functions/home.js), under the consensus map,
//   3. /today.json (site/edge-functions/today-json.js).
// It only reads what the pipeline already published (indicators.json, history.json, close.json).
// No rule, line or score is computed here. Counts only: no advice, no forecast.

export const SCHEMA_VERSION = "1.0";
export const SITE = "https://onchainzones.com";
export const METHOD_URL = SITE + "/#method";
// A snapshot older than this is stale. Same line as the pipeline's own check (STALE_HOURS in pipeline/gate.py).
export const STALE_HOURS = 2;
// Indicators whose zone a visitor sees on the site without an account (same rule as the dashboard page:
// the 6 highest backtest scores). Only used when per-indicator status is not fully public.
export const FREE_N = 6;

const zoneKey = z => (/^Under/.test(z || "") ? "undervalued" : /^Over/.test(z || "") ? "overheated" : "neutral");
const utcDay = ms => new Date(ms).toISOString().slice(0, 10);
const num = v => (typeof v === "number" && isFinite(v) ? v : null);

/** Keep only what the summary needs from history.json (the file is large; the server keeps this small part). */
export function historyTail(hist, n = 4) {
  if (!hist || !Array.isArray(hist.dates)) return null;
  const cut = a => (Array.isArray(a) ? a.slice(-n) : []);
  return { dates: cut(hist.dates), undervalued_count: cut(hist.undervalued_count), overheated_count: cut(hist.overheated_count) };
}

/** Keys of the indicators that are free to see on the site without an account. */
export function freeKeys(indicators) {
  const score = x => (x.backtest_score === "" || x.backtest_score == null ? -1 : +x.backtest_score);
  return [...indicators].sort((a, b) => score(b) - score(a)).slice(0, FREE_N).map(x => x.key);
}

/**
 * ind   = indicators.json  ({meta, indicators})
 * hist  = history.json or historyTail(history.json)   (the consensus chart's data)
 * close = close.json or null                           (the previous daily close, used to notice an indicator that dropped out)
 * nowMs = current time in ms
 */
export function summarize(ind, hist, close, nowMs) {
  const M = (ind && ind.meta) || {}, I = (ind && ind.indicators) || [];
  if (!M.as_of_day || !M.generated_at || !I.length) return null;
  const now = nowMs == null ? Date.now() : nowMs;

  // freshness
  const gen = Date.parse(M.generated_at);
  const ageMin = isFinite(gen) ? Math.max(0, Math.round((now - gen) / 60000)) : null;
  const today = utcDay(now);
  let staleReason = null;
  if (ageMin == null || ageMin > STALE_HOURS * 60) staleReason = "snapshot_older_than_" + STALE_HOURS + "_hours";
  else if (M.as_of_day !== today) staleReason = "no_reading_for_today_yet";
  const isStale = staleReason != null;

  // how many indicators sit in each zone (the same "zone" field the consensus map and the rule table show)
  const zones = { undervalued: 0, neutral: 0, overheated: 0 };
  for (const x of I) zones[zoneKey(x.zone)]++;

  // missing: no reading in the snapshot, or listed at the previous daily close but absent now
  const have = new Set(I.map(x => x.key));
  const noValue = I.filter(x => x.value == null).map(x => x.key);
  const dropped = close && close.zones ? Object.keys(close.zones).filter(k => !have.has(k)) : [];
  const missingKeys = [...noValue, ...dropped];
  const total = I.length + dropped.length;
  const staleCount = isStale ? total - missingKeys.length : 0;

  // consensus counts: today from the snapshot, previous day from the consensus chart's own series
  const lo = num(M.undervalued_on), hi = num(M.overheated_on);
  const T = hist && Array.isArray(hist.dates) ? hist : null;
  let prev = null, chartToday = null;
  if (T) {
    const i = T.dates.lastIndexOf(M.as_of_day);
    if (i >= 0) chartToday = { undervalued: num(T.undervalued_count[i]), overheated: num(T.overheated_count[i]) };
    if (i > 0) prev = { day: T.dates[i - 1], undervalued: num(T.undervalued_count[i - 1]), overheated: num(T.overheated_count[i - 1]) };
  }
  if (!prev && close && close.day && close.day < M.as_of_day) prev = { day: close.day, undervalued: num(close.undervalued_on), overheated: num(close.overheated_on) };
  const side = (on, rules, p) => ({ rules_in_zone: on, rules_total: num(rules), previous_day: p, change: on != null && p != null ? on - p : null });

  return {
    data_day_utc: M.as_of_day,
    day_is_complete: !!M.day_is_complete,
    last_updated_utc: M.generated_at,
    age_minutes: ageMin,
    is_stale: isStale,
    stale_reason: staleReason,
    today_utc: today,
    indicators_total: total,
    zone_counts: zones,
    consensus: {
      undervalued: side(lo, M.undervalued_rules, prev ? prev.undervalued : null),
      overheated: side(hi, M.overheated_rules, prev ? prev.overheated : null),
      previous_day_utc: prev ? prev.day : null,
    },
    missing_or_stale: { count: missingKeys.length + staleCount, missing: missingKeys.length, stale: staleCount },
    // an indicator with both of its rules on is shown under "Undervalued zone" and counted in both rule counts
    in_both_rule_counts: hi != null ? Math.max(0, hi - zones.overheated) : 0,
    // true when the snapshot's counts equal the last point of the consensus chart (they come from the same run)
    matches_chart: chartToday ? chartToday.undervalued === lo && chartToday.overheated === hi : null,
    indicators: I.map(x => ({ key: x.key, name: x.indicator, status: x.zone, data: x.value == null ? "missing" : isStale ? "stale" : "ok" }))
      .concat(dropped.map(k => ({ key: k, name: k, status: null, data: "missing" }))),
    sources: Array.isArray(M.sources) ? M.sources : [],
  };
}

/** The public JSON document. statusPublic: "all" = every indicator's status; "free" = only the ones free on the site. */
export function toJson(S, opts) {
  const o = opts || {};
  const free = o.statusPublic === "all" ? null : new Set(o.freeKeys || []);
  return {
    schema_version: SCHEMA_VERSION,
    title: "Today's consensus",
    publisher: "On-chain Zones",
    page_url: SITE + "/",
    methodology_url: METHOD_URL,
    data_day_utc: S.data_day_utc,
    day_is_complete: S.day_is_complete,
    last_updated_utc: S.last_updated_utc,
    served_at_utc: new Date(o.nowMs == null ? Date.now() : o.nowMs).toISOString().slice(0, 19) + "Z",
    is_stale: S.is_stale,
    stale_reason: S.stale_reason,
    indicators_total: S.indicators_total,
    zone_counts: S.zone_counts,
    consensus: S.consensus,
    missing_or_stale: S.missing_or_stale,
    indicators: S.indicators.map(x => (free && !free.has(x.key)
      ? { key: x.key, name: x.name, status: "login_required" }
      : { key: x.key, name: x.name, status: x.status, data: x.data })),
    ...(free ? { status_note: "Status is listed for the indicators that are free on the site. The others need a free account at " + SITE + "/" } : {}),
    sources: S.sources,
    note: "Statistics only: where published indicators stand against their own history. Not financial advice and not a recommendation to buy or sell.",
  };
}

// ---------- the block's HTML (same text on the server and in the browser) ----------
// The block is a <details> card under the consensus map. Closed, it is one row: title, the three zone counts
// and the bar. Open, it adds the data day, the last update, both consensus counts against the previous day and
// the data gaps. All of it is in the HTML either way.
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const stamp = iso => String(iso).slice(0, 16).replace("T", " ") + " UTC";
function changeText(c1, prevDay) {
  if (c1.previous_day == null || c1.change == null) return "previous day not available";
  const d = c1.change;
  return (d === 0 ? "no change" : (d > 0 ? "+" : "−") + Math.abs(d)) + " from " + (prevDay || "the previous day") + " (" + c1.previous_day + ")";
}
const TOGGLE = '<span class="cm-tog" aria-hidden="true"></span>';

/** Inner HTML of <details id="today">. `S` from summarize(); null gives the "could not load" text. */
export function blockHtml(S) {
  if (!S) {
    return '<summary><h2 id="td-h">Today\'s consensus</h2>' + TOGGLE + "</summary>" +
      '<div class="td-body"><p class="td-when">The latest reading could not be loaded here. The same numbers are in <a href="/today.json">/today.json</a>.</p></div>';
  }
  const z = S.zone_counts, c = S.consensus, g = S.missing_or_stale, n = S.indicators_total;
  const inData = z.undervalued + z.neutral + z.overheated;
  const otherDay = S.data_day_utc !== S.today_utc;
  const title = S.is_stale ? "Latest consensus" : "Today's consensus";
  const badge = S.is_stale ? '<span class="td-badge warn">' + (otherDay ? "Not today's data" : "Out of date") + "</span>" : "";

  // the closed row: counts and bar
  const fig = (k, v, mark, label) => '<span class="td-z ' + k + '"><b>' + v + "</b><span>" + (mark ? "<i>" + mark + "</i> " : "") + "<em>" + label + "</em></span></span>";
  const seg = (k, v) => (v > 0 ? '<i class="' + k + '" style="flex-grow:' + v + '"></i>' : "");
  const of = "of " + n + " indicators" + (inData !== n ? " (" + (n - inData) + " without data)" : "");
  const row = '<summary><h2 id="td-h">' + title + "</h2>" + badge +
    '<span class="td-zones">' + fig("lo", z.undervalued, "▼", "Undervalued zone") + fig("no", z.neutral, "", "Neutral") + fig("hi", z.overheated, "▲", "Overheated zone") +
    '<span class="td-of">' + of + "</span></span>" +
    '<span class="td-bar" role="img" aria-label="' + z.undervalued + " in the undervalued zone, " + z.neutral + " neutral, " + z.overheated + " in the overheated zone, " + of + '">' +
    seg("lo", z.undervalued) + seg("no", z.neutral) + seg("hi", z.overheated) + "</span>" + TOGGLE + "</summary>";

  // the open part
  const when = '<p class="td-when">Data day <b><time datetime="' + esc(S.data_day_utc) + '">' + esc(S.data_day_utc) + "</time> UTC</b>" +
    (S.is_stale ? "" : S.day_is_complete ? " (day closed)" : " (day in progress)") +
    ' · Last updated <b><time datetime="' + esc(S.last_updated_utc) + '">' + esc(stamp(S.last_updated_utc)) + "</time></b>" +
    '<span class="td-age" data-age></span></p>';
  let warn = "";
  if (S.stale_reason === "no_reading_for_today_yet") {
    warn = "These numbers are the latest reading, for " + esc(S.data_day_utc) + " UTC. The first reading for " + esc(S.today_utc) + " UTC is not in yet.";
  } else if (S.is_stale && otherDay) {
    warn = "Out of date: the last update was " + esc(stamp(S.last_updated_utc)) + ". These numbers are for " + esc(S.data_day_utc) + " UTC, not for today.";
  } else if (S.is_stale) {
    warn = "Out of date: the last update was " + esc(stamp(S.last_updated_utc)) + ", more than " + STALE_HOURS + " hours ago. These numbers are the last known reading, not the current one.";
  }
  if (warn) warn = '<p class="td-warn" role="status">' + warn + "</p>";
  const fact = (k, name, html) => '<div class="' + k + '"><dt>' + name + "</dt><dd>" + html + "</dd></div>";
  const side = c1 => "<b>" + (c1.rules_in_zone == null ? "—" : c1.rules_in_zone) + " of " + (c1.rules_total == null ? "—" : c1.rules_total) + "</b> rules · " + esc(changeText(c1, c.previous_day_utc));
  const gaps = g.count === 0 ? "<b>0 of " + n + "</b> indicators"
    : "<b>" + g.count + " of " + n + "</b> indicators" + (g.missing && g.stale ? " (" + g.missing + " missing, " + g.stale + " stale)" : g.missing ? " (missing)" : " (stale)");
  const both = S.in_both_rule_counts > 0
    ? '<p class="td-note">' + S.in_both_rule_counts + " indicator" + (S.in_both_rule_counts > 1 ? "s have" : " has") + " both rules on: shown under Undervalued zone, counted in both rule counts.</p>" : "";
  const body = '<div class="td-body">' + when + warn + '<dl class="td-facts">' +
    fact("zc", "Zone counts", "<b>" + z.undervalued + "</b> undervalued zone · <b>" + z.neutral + "</b> neutral · <b>" + z.overheated + "</b> overheated zone, " + of) +
    fact("lo", "Undervalued consensus", side(c.undervalued)) + fact("hi", "Overheated consensus", side(c.overheated)) +
    fact("gap" + (g.count ? " on" : ""), "Missing or stale data", gaps) + "</dl>" + both +
    '<p class="td-foot">Counts only, not advice. Same numbers for apps and AI tools: <a href="/today.json">/today.json</a> · <a href="#method">How this is counted</a></p></div>';
  return row + body;
}

/** "12 min ago" for the browser (the server leaves it out: a cached page would show a wrong age). */
export function ageText(S, nowMs) {
  const m = Math.max(0, Math.round(((nowMs == null ? Date.now() : nowMs) - Date.parse(S.last_updated_utc)) / 60000));
  return m < 1 ? "just now" : m < 60 ? m + " min ago" : m < 2880 ? Math.round(m / 60) + " h ago" : Math.round(m / 1440) + " days ago";
}
