// /today.json : the "Today's consensus" numbers for apps and AI tools. Same summary as the dashboard block.
import { toJson, freeKeys } from "../lib/today-core.js";
import { summaryNow, countHit } from "../lib/today-edge.js";

// Which indicators show their status here: "all" = every indicator; "free" = only the ones free on the site
// (the rest say login_required). Owner's decision, 28 Dec 2026: all. Readings, lines, charts and scores stay behind the login.
const STATUS_PUBLIC = "all";

const base = {
  "content-type": "application/json; charset=utf-8",
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, HEAD, OPTIONS",
  "x-content-type-options": "nosniff",
};

export default async (request, context) => {
  const url = new URL(request.url);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: { ...base, "access-control-max-age": "86400" } });
  if (request.method !== "GET" && request.method !== "HEAD") return new Response('{"error":"method_not_allowed"}', { status: 405, headers: { ...base, allow: "GET, HEAD, OPTIONS" } });

  if (request.method === "GET") context.waitUntil(countHit(request, url, context));

  const headers = { ...base, "cache-control": "public, max-age=60" };
  // "?self=1" marks this browser as one of ours for a year, so its requests stay out of the outside numbers
  if (url.searchParams.get("self") === "1") headers["set-cookie"] = "ocz_self=1; Max-Age=31536000; Path=/; Secure; SameSite=Lax";

  const now = await summaryNow();
  if (!now || !now.S) {
    return new Response(JSON.stringify({ error: "data_unavailable", detail: "The latest snapshot could not be read. Try again in a minute.", page_url: "https://onchainzones.com/" }, null, 1) + "\n",
      { status: 503, headers: { ...headers, "cache-control": "no-store", "retry-after": "60" } });
  }
  const doc = toJson(now.S, { statusPublic: STATUS_PUBLIC, freeKeys: freeKeys(now.inp.ind.indicators) });
  return new Response(request.method === "HEAD" ? null : JSON.stringify(doc, null, 1) + "\n", { status: 200, headers });
};

export const config = { path: "/today.json" };
