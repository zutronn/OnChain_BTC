// Telegram webhook relay for the OCZ Reply Approvals bot (Google Apps Script).
// Answers Telegram with 200 at once (Apps Script answers webhooks with a 302, which makes Telegram re-send),
// then forwards the update to the Apps Script web app. Holds no secrets: Telegram's secret-token header is
// passed through as ?s= and checked by the Apps Script.
const APPS = "https://script.google.com/macros/s/AKfycbwure-crn9dUlT6HFG1adLQVcDzsPi3Nxhd8-b2sL1nrfnmLu5dRdnUPEVNENs6-doP/exec";

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return new Response("ok");
  const secret = req.headers.get("x-telegram-bot-api-secret-token") ?? "";
  if (!secret) return new Response("ok");
  const body = await req.text();
  const forward = fetch(APPS + "?s=" + encodeURIComponent(secret), {
    method: "POST",
    headers: { "content-type": "application/json" },
    body,
    redirect: "manual",
  }).catch(() => undefined);
  // @ts-ignore EdgeRuntime is provided by Supabase
  EdgeRuntime.waitUntil(forward);
  return new Response("ok");
});
