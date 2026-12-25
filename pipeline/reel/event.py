"""Event reels: the buy zone just closed (rule count fell from 18+ to 9 or less). Same look as engine.py.
usage: python3 pipeline/reel/event.py --data DATA_DIR --archive summary.csv --story missed|late --out OUT [--stills|--script-only]
summary.csv = archive branch daily/summary.csv (rule count per day). Every number is computed here from the data.
Event = count reaches 18+ (strong buy), later falls to 9 or less. Reopened = back to 15+ (buy level).
"""
import argparse, json, os, sys
import numpy as np, pandas as pd, soundfile as sf
import engine as E
from engine import (W, NAVY, SURF, LINE, INK, INK2, ORANGE, GREEN, RED, YELLOW, BLUE, GREY, c01, ramp, text, fit_text,
                    glow_text, rrect, dot, pill, text_bg, w, pct, usd, pct_w, usd_w, say_date, nice_date, plain, cap1)
POST_DAY = "2026-12-11"       # Control Room posts/2026-12-11-bold-*: "Bitcoin is in the bottom zone." on all 6 accounts
RED2 = (240, 98, 102)

def facts(data, archive, cache):
    meta = json.load(open(f"{data}/indicators.json"))["meta"]
    p = E.daily_price(cache).copy(); p[pd.Timestamp(meta["as_of_day"])] = float(meta["price"]); p = p.asfreq("D").ffill()
    a = pd.read_csv(archive, index_col=0, parse_dates=True); c = a["undervalued_on"].astype(int)
    c[pd.Timestamp(meta["as_of_day"])] = int(meta["undervalued_on"]); c = c["2012-01-01":]
    ev, arm = [], None
    for d, n in c.items():
        if arm is None and n >= 18: arm = d
        if arm is not None and n <= 9:
            later = c[d:]; back = later[later >= 15]; y = d + pd.Timedelta(days=365)
            ev.append(dict(open=arm, close=d, px=float(p[d]), back=(back.index[0] - d).days if len(back) else None,
                           low=float(p[d:y].min() / p[d] - 1), r1=float(p[y] / p[d] - 1) if y <= p.index[-1] else None)); arm = None
    now = ev[-1]; past = ev[:-1]
    assert now["close"] == p.index[-1] and all(e["r1"] is not None and e["back"] for e in past), "not a fresh close"
    return dict(p=p, c=c, now=now, past=past, count=int(c.iloc[-1]), total=int(meta["undervalued_rules"]), price=float(p.iloc[-1]))

def story_missed(f):
    p, c, n = f["p"], f["c"], f["now"]; post = pd.Timestamp(POST_DAY); top = int(c[n["open"]:].max())
    px, up = float(p[post]), f["price"] / float(p[post]) - 1
    dip = p[post:].idxmin(); fast = [e for e in f["past"] if e["back"] <= 42]; slow = [e for e in f["past"] if e["back"] > 42]
    assert c[post] >= 18 and up > 0 and p[dip] < px and min(e["back"] for e in slow) > 330
    f.update(top=top, post=post, dip=dip); N = len(f["past"])
    k = lambda x: usd(round(x / 100) * 100)
    S = [dict(kind="count", tag=None, take="THE BUY ZONE JUST CLOSED", take_col=RED,
              say=["You missed it.", f"{w(top)} of {w(f['total'])} Bitcoin indicators said cheap. Today, only {w(f['count'])}."],
              cap=["You *missed* it.", f"{top} of {f['total']} Bitcoin indicators said cheap. Today: *{f['count']}*."]),
         dict(kind="price", mode="post", tag="WE TOLD YOU", tag_col=BLUE, take=f"DEC 11: {c[post]} OF {f['total']}  ·  {k(px)}", take_col=GREEN,
              say=["On December eleventh, we posted it on every account. Bitcoin is in the bottom zone.", f"Price that day: {usd_w(px)}."],
              cap=["Dec 11, every account: Bitcoin is in the *bottom zone*.", f"Price that day: *{k(px)}*."]),
         dict(kind="price", mode="dip", tag="YOU WAITED", tag_col=RED, take=f"NOW {k(f['price'])}  ·  {pct(up)} SINCE OUR POST", take_col=RED,
              say=[f"You wanted a lower price. You got one. {usd_w(p[dip])}.", "You still did not buy.", f"Now it is {usd_w(f['price'])}. Up {pct_w(up)} since we told you."],
              cap=[f"You wanted a lower price. You got one: *{k(p[dip])}*.", "You *still* did not buy.", f"Now: {k(f['price'])}. *{pct(up)}* since we told you."]),
         dict(kind="table", col="back", tag="THE CATCH", tag_col=INK, take=f"{len(fast)} OF {N} REOPENED WITHIN 6 WEEKS", take_col=YELLOW,
              say=[f"This happened {w(N)} times before. {w(len(fast))} times, the zone opened again within six weeks.", f"The other {w(len(slow))} times, you waited almost a year, or much longer."],
              cap=[f"{N} times before. {len(fast)} times it reopened within *6 weeks*.", f"The other {len(slow)}: almost a year, or *much longer*."]),
         dict(kind="end", say=["Nobody knows which one this is.", "Follow On-chain Zones. When it opens again, you will know.", "Free daily alerts. Link in bio."],
              cap=["Nobody knows which one *this* is.", "Follow *On-chain Zones*. When it opens again, you will know.", "Free daily alerts. *Link in bio.*"])]
    hook = f"You missed it. {top} of {f['total']} Bitcoin indicators said cheap. Today: {f['count']}."
    body = [f"📢 Dec 11: we posted \"Bitcoin is in the bottom zone\" at {k(px)}.", f"📉 You wanted lower. It went to {k(p[dip])} on {dip.strftime('%b %-d')}.",
            f"📈 Now {k(f['price'])}, {pct(up)} since that post.", f"⚠️ {N} closes since 2012: {len(fast)} reopened within 6 weeks, {len(slow)} took almost a year or much longer. Nobody knows which one this is."]
    return S, hook, "Bitcoin buy zone closed: 28 on-chain indicators tested since 2012", body, "Did you buy, or did you wait? 👇"

def story_late(f):
    P = f["past"]; N = len(P); up = [e for e in P if e["r1"] > 0]; assert len(up) == N
    lo, hi = min(e["r1"] for e in P), max(e["r1"] for e in P); deep = [e for e in P if e["low"] <= -.2]; worst = min(e["low"] for e in P)
    d = f["now"]["close"]; k = lambda x: usd(round(x / 100) * 100); f["top"] = int(f["c"][f["now"]["open"]:].max())
    S = [dict(kind="stat", stat=f"{len(up)} / {N}", stat_col=GREEN, tag=None, take=f"HIGHER 1 YEAR LATER: {len(up)} OF {N}", take_col=GREEN,
              say=["Too late to buy Bitcoin?", f"{w(N)} times since twenty twelve, the buy zone closed. A year later, Bitcoin was higher every time."],
              cap=["*Too late* to buy Bitcoin?", f"{N} times the buy zone closed. A year later: *higher* every time."]),
         dict(kind="table", col="r1", tag="IF YOU BOUGHT LATE", tag_col=GREEN, take=f"WORST {pct(lo)}  ·  BEST {pct(hi)}", take_col=GREEN,
              say=["This is buying on the day the zone closed. Not the bottom. Late.", f"The worst result, plus {pct_w(lo)} in a year."],
              cap=["Buying the day the zone closed. Not the bottom. *Late.*", f"Worst result after a year: *{pct(lo)}*."]),
         dict(kind="table", col="low", tag="THE CATCH", tag_col=INK, take="BUY IN STEPS. KEEP CASH FOR THE DROP.", take_col=INK,
              say=[f"But {w(len(deep))} of {w(N)} times, price first fell more than twenty percent.", f"The worst drop, {pct_w(worst)}. All in on day one hurts."],
              cap=[f"But {len(deep)} of {N} times, price first fell more than *20%*.", f"Worst drop: *{pct(worst)}*. All in on day one hurts."]),
         dict(kind="count", tag="THIS TIME", tag_col=ORANGE, take=f"CLOSED {d.strftime('%b %-d').upper()} AT {k(f['price'])}", take_col=ORANGE,
              say=[f"This time it closed on {say_date(str(d.date())).split(',')[0]}, near {usd_w(f['price'])}.", f"Only {w(N)} cases. Not a promise. But waiting for perfect has a price too."],
              cap=[f"This time it closed on {d.strftime('%b %-d')}, at *{k(f['price'])}*.", f"Only {N} cases. Not a promise. But *waiting* has a price too."]),
         dict(kind="end", say=["Follow On-chain Zones. When the zone opens again, you will know.", "Free daily alerts. Link in bio."],
              cap=["Follow *On-chain Zones*. When the zone opens again, you will know.", "Free daily alerts. *Link in bio.*"])]
    hook = f"Too late to buy Bitcoin? The buy zone closed {N} times since 2012. A year later: higher all {N} times."
    body = [f"📈 Buying the day it closed: {pct(lo)} to {pct(hi)} a year later.", f"⚠️ {len(deep)} of {N} times price first fell more than 20% (worst {pct(worst)}).",
            f"📍 This time it closed {d.strftime('%b %-d')} at {k(f['price'])}.", f"Only {N} cases, so buy in steps, not all in."]
    return S, hook, "Is it too late to buy Bitcoin? On-chain buy zone, tested since 2012", body, "Buy in steps now, or wait for the zone to reopen? 👇"

class EventScenes(E.Scenes):
    def __init__(self, st, S, p, mask, mark, hist=None): self.st, self.S, self.f, self.mark = st, S, st["f"], mark
    def src(self, ctx, s): text(ctx, s, W - 40, 1665, 24, GREY, False, "r")
    def bars(self, ctx, box, u, start="2026-12-01"):
        x0, y0, x1, y1 = box; c = self.f["c"][start:]; n = len(c); st = (x1 - x0) / n; Y = lambda v: y1 - (y1 - y0) * v / 20
        for i, (d, v) in enumerate(c.items()):
            a = ramp(u, i / n * .6, i / n * .6 + .1)
            col = GREEN if v >= 15 else (YELLOW if v >= 12 else RED2 if i == n - 1 else GREY)
            ctx.rectangle(x0 + i * st + 3, y1 - (y1 - Y(v)) * a, st - 6, (y1 - Y(v)) * a); ctx.set_source_rgba(*c01(col), .95); ctx.fill()
            if i in (0, 10, n - 1): text(ctx, d.strftime("%b %-d"), min(x0 + (i + .5) * st, x1 - 30), y1 + 42, 28, INK2, False)
        ctx.set_source_rgb(*c01(GREEN)); ctx.set_line_width(3); ctx.set_dash([14, 10]); ctx.move_to(x0, Y(15)); ctx.line_to(x1, Y(15)); ctx.stroke(); ctx.set_dash([])
    def s_count(self, ctx, sc, t, d, u):
        f = self.f; self.header(ctx, "Bitcoin on-chain indicators that say “cheap”")
        n = round(f["top"] + (f["count"] - f["top"]) * ramp(t, .9, 2.2))
        glow_text(ctx, f"{n} / {f['total']}", W / 2, 880, 250, 1000, INK, GREEN if n >= 15 else RED)
        text(ctx, "indicators in the cheap zone, per day", 90, 1010, 32, INK2, False, "l"); text(ctx, "15 = buy zone", 990, 1010, 32, GREEN, True, "r")
        self.bars(ctx, (90, 1040, 990, 1420), 1); self.src(ctx, "onchainzones.com · Dec 25 = live reading")
    def s_stat(self, ctx, sc, t, d, u):
        self.header(ctx, "Bitcoin 1 year after the buy zone closed")
        glow_text(ctx, sc["stat"], W / 2, 1010, 300, 1000, INK, sc["stat_col"]); P = self.f["past"]
        for i, e in enumerate(P):
            a = ramp(t, .15 + i * .22, .4 + i * .22); x = 90 + 150 * i + 75
            rrect(ctx, x - 68, 1160, 136, 190, 18); ctx.set_source_rgba(*c01(SURF), 1); ctx.fill()
            text(ctx, e["close"].strftime("%b"), x, 1212, 32, INK2, False); text(ctx, e["close"].strftime("%Y"), x, 1250, 34, INK, True)
            fit_text(ctx, pct(e["r1"]), x, 1318, 40, 124, GREEN, True, a)
        self.src(ctx, "closed = 18+ of 28 rules, then 9 or fewer")
    def s_price(self, ctx, sc, t, d, u):
        f = self.f; p = f["p"]["2026-11-25":]; x0, y0, x1, y1 = 150, 690, 985, 1420; self.header(ctx, "Bitcoin price  ·  green = 15+ of 28 say cheap")
        lo, hi = p.min() * .96, p.max() * 1.04; X = lambda dd: x0 + (x1 - x0) * (dd - p.index[0]).days / (len(p) - 1); Y = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)
        c = f["c"][p.index[0]:]; hw = (x1 - x0) / (len(p) - 1) / 2
        for dd in c[c >= 15].index: ctx.rectangle(X(dd) - hw, y0, 2 * hw + .5, y1 - y0)
        ctx.set_source_rgba(*c01(GREEN), .2); ctx.fill()
        for v in range(45000, 60001, 5000):
            ctx.set_source_rgb(*c01(LINE)); ctx.set_line_width(1.5); ctx.move_to(x0, Y(v)); ctx.line_to(x1, Y(v)); ctx.stroke(); text(ctx, f"${v // 1000}k", x0 - 14, Y(v) + 10, 28, INK2, False, "r")
        for dd in ("2026-11-25", POST_DAY, str(p.index[-1].date())): text(ctx, pd.Timestamp(dd).strftime("%b %-d"), min(X(pd.Timestamp(dd)), x1 - 30), y1 + 44, 28, INK2, False)
        post = sc["mode"] == "post"; stop = f["post"] if post else p.index[-1]; full = [(X(a), Y(v)) for a, v in p[:stop].items()]
        n0 = 1 if post else len(p[:f["post"]]); m = max(n0 + 1, round(n0 + (len(full) - n0) * ramp(u, .02, .5 if post else .75)))
        ctx.set_source_rgb(*c01(INK)); ctx.set_line_width(6); ctx.set_line_join(1); ctx.move_to(*full[0]); [ctx.line_to(*q) for q in full[1:m]]; ctx.stroke(); dot(ctx, *full[m - 1], 13, ORANGE)
        k = lambda v: usd(round(v / 100) * 100); xp, yp = X(f["post"]), Y(p[f["post"]]); a = ramp(u, .42, .5) if post else 1
        if a > 0: dot(ctx, xp, yp, 15, BLUE, a); pill(ctx, f"OUR POST {k(p[f['post']])}", xp - 90, yp - 170, 34, BLUE, NAVY, a); ctx.set_source_rgba(*c01(BLUE), a); ctx.set_line_width(3); ctx.move_to(xp, yp - 140); ctx.line_to(xp, yp - 16); ctx.stroke()
        if not post:
            q = f["dip"]; a = ramp(u, .22, .3) if m > len(p[:q]) - 1 else 0
            if a > 0: dot(ctx, X(q), Y(p[q]), 15, YELLOW, a); pill(ctx, f"LOWER: {k(p[q])}", X(q), Y(p[q]) + 62, 34, YELLOW, NAVY, a)
            a = ramp(u, .75, .82)
            if a > 0: pill(ctx, f"NOW {k(p.iloc[-1])}", x1 - 120, Y(p.iloc[-1]) - 60, 34, ORANGE, NAVY, a)
        self.src(ctx, "Coin Metrics daily close · Dec 25 = live price")
    def s_table(self, ctx, sc, t, d, u):
        P = self.f["past"]; col = sc["col"]; head = {"back": "ZONE REOPENED AFTER", "r1": "1 YEAR LATER", "low": "DEEPEST FALL AFTER"}[col]
        self.header(ctx, "every time the buy zone closed since 2012"); text(ctx, "CLOSED ON", 110, 690, 32, INK2, True, "l"); text(ctx, head, 970, 690, 32, INK2, True, "r")
        for i, e in enumerate(P):
            a = ramp(u, .03 + i * .09, .12 + i * .09); y = 720 + i * 122
            if a <= 0: continue
            if col == "back": s, cl = f"{e['back']} days", GREEN if e["back"] <= 42 else RED2
            elif col == "r1": s, cl = pct(e["r1"]), GREEN
            else: s, cl = ("no lower" if e["low"] > -.005 else pct(e["low"])), RED2 if e["low"] <= -.2 else INK2
            rrect(ctx, 90, y, 900, 106, 18); ctx.set_source_rgba(*c01(SURF), a); ctx.fill()
            text(ctx, e["close"].strftime("%b %-d, %Y"), 120, y + 70, 44, INK, True, "l", a); text(ctx, usd(e["px"]), 560, y + 68, 36, INK2, False, "c", a); text(ctx, s, 960, y + 72, 52, cl, True, "r", a)
        self.src(ctx, "closed = 18+ of 28 rules, then 9 or fewer · reopened = back to 15+" if col == "back" else "price = Coin Metrics daily close · within 1 year")

def main():
    ap = argparse.ArgumentParser(); [ap.add_argument(x, required=True) for x in ("--data", "--archive", "--story", "--out")]
    ap.add_argument("--stills", action="store_true"); ap.add_argument("--script-only", action="store_true"); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    f = facts(a.data, a.archive, os.path.join(os.path.dirname(os.path.abspath(a.out)), "price_cache.csv"))
    S, hook, seo, body, q = {"missed": story_missed, "late": story_late}[a.story](f)
    for s in S: s["say"] = [cap1(x) for x in s["say"]]
    print(json.dumps(dict(hook=hook, say=[s["say"] for s in S], cap=[s["cap"] for s in S], body=body, past=[{k: str(v) for k, v in e.items()} for e in f["past"]]), indent=1, ensure_ascii=False))
    if a.script_only: return
    E.voice_over(S, a.out, "am_puck", 1.38)
    ys = [sf.read(f"{a.out}/vo{i + 1}.wav")[0] for i in range(len(S))]; sf.write(f"{a.out}/vo_all.wav", np.concatenate(ys), sf.info(f"{a.out}/vo1.wav").samplerate)
    json.dump([dict(kind=s["kind"], say=s["say"], cap=s["cap"], dur=s["dur"], caps=s["caps"]) for s in S], open(f"{a.out}/script.json", "w"), indent=1)
    E.Scenes = EventScenes; cov = E.render(dict(f=f), S, None, None, a.out, stills=a.stills)
    if a.stills: return
    tags = "#Bitcoin #BTC #OnChain #Crypto #BitcoinIndicator"; day = str(f["p"].index[-1].date())
    long = seo + "\n\n" + hook + "\n\n" + "\n".join(body) + f"\n\nFollow. When the zone opens again, you will know.\n\nFree daily zone alerts: {E.TG}\nLive data: {E.SITE}"
    title = {"missed": "You missed the Bitcoin buy zone. #shorts", "late": "Too late to buy Bitcoin? 6 out of 6. #shorts"}[a.story]
    man = dict(id=f"reel-zone-{a.story}-{day}", day=day, kind="reel", indicator=f"zone-{a.story}", verdict="event", headline=hook, files=dict(video="reel.mp4", cover="cover.jpg"),
               thumb_offset_ms=int(cov * 1000), seconds=round(sum(s["dur"] for s in S), 1), presenter="none", ai_label=False,
               captions=dict(x=hook + "\n\n" + ("\n".join((body[0], body[2])) if a.story == "missed" else body[1]) + f"\n\n{E.SITE}", threads=long, facebook=long, instagram=long + "\n\n" + tags, tiktok=f"{hook} {tags}"[:150].rsplit(" #", 1)[0] if len(f"{hook} {tags}") > 150 else f"{hook} {tags}",
                             youtube_title=title, youtube_description=long + "\n\n" + tags, first_comment=q),
               data="onchainzones.com daily rule count; Coin Metrics daily close")
    json.dump(man, open(f"{a.out}/manifest.json", "w"), indent=1, ensure_ascii=False); print(man["seconds"])

if __name__ == "__main__": main()
