// Dashboard page: write the "Today's consensus" block into the HTML on the way out, so the numbers are in
// the page itself (search engines and AI tools read them without running JavaScript).
// If anything here fails, the page is served as it is and the browser fills the block.
import { blockHtml } from "../lib/today-core.js";
import { summaryNow } from "../lib/today-edge.js";

const START = "<!--today:start-->", END = "<!--today:end-->";

export default async (request, context) => {
  const res = await context.next();
  const type = res.headers.get("content-type") || "";
  if (res.status !== 200 || type.indexOf("text/html") < 0) return res;
  let html = await res.text();
  try {
    const a = html.indexOf(START), b = html.indexOf(END);
    if (a >= 0 && b > a) {
      const now = await summaryNow();
      if (now && now.S) {
        html = html.slice(0, a + START.length) + blockHtml(now.S) + html.slice(b);
        html = html.replace('id="today" data-state="wait"', 'id="today" data-state="' + (now.S.is_stale ? "stale" : "ok") + '"');
      }
    }
  } catch (e) {
    console.log("today block not written: " + (e && e.message));
  }
  const headers = new Headers(res.headers);
  for (const h of ["content-length", "content-encoding", "etag", "last-modified"]) headers.delete(h);
  headers.set("cache-control", "public, max-age=0, must-revalidate");
  headers.set("x-content-type-options", "nosniff");
  headers.set("referrer-policy", "strict-origin-when-cross-origin");
  return new Response(html, { status: 200, headers });
};

export const config = { path: ["/", "/index.html"], onError: "bypass" };
