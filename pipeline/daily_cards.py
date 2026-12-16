"""Render the day's social cards into one folder, ready for API posting.

Usage: daily_cards.py DATA_DIR OUT_DIR [--state STATE_JSON] [--day YYYY-MM-DD]

Template of the day rotates signal -> chart -> bold (day 0 = 2026-12-16). When the signal
template has no BUY/SELL zone on, it falls back to bold.
Writes into OUT_DIR:
  post-1080x1350.jpg  feed image (Facebook, Instagram, Threads, X)
  post-1080x1920.png  vertical card
  post-short.mp4      8 s vertical short (TikTok, YouTube)
  story-1..3.jpg      Instagram / Facebook stories
  manifest.json       {day, kind, id, headline, captions{...}, stories[...], files{...}}
"""
import json, os, subprocess, sys
from datetime import date
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROTA = ["signal", "chart", "bold"]
DAY0 = date(2026, 12, 16)


def jpg(src, dst):
    Image.open(src).convert("RGB").save(dst, quality=92)


def run(args):
    return subprocess.run([sys.executable, *args], cwd=HERE).returncode


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    data, out = os.path.abspath(a[0]), os.path.abspath(a[1])
    state = a[a.index("--state") + 1] if "--state" in a else None
    os.makedirs(out, exist_ok=True)
    meta = json.load(open(os.path.join(data, "indicators.json"))).get("meta", {})
    today = date.fromisoformat(a[a.index("--day") + 1]) if "--day" in a else date.fromisoformat(str(meta.get("as_of_day"))[:10])
    kind = ROTA[(today - DAY0).days % 3]
    tmp = os.path.join(out, "_work")
    os.makedirs(tmp, exist_ok=True)

    # bold always runs: it gives the pick for the story rotation and is the fallback post
    bargs = [os.path.join(HERE, "bold.py"), data, os.path.join(tmp, "bold"), "--video"]
    if state:
        bargs += ["--state", state]
    run(bargs)
    bres = json.load(open(os.path.join(tmp, "bold", "statements.json")))
    pick = bres.get("pick")

    post = None
    if kind in ("signal", "chart"):
        rc = run([os.path.join(HERE, "posts.py"), data, os.path.join(tmp, kind), "--kind", kind, "--video"])
        if rc == 0:
            p = json.load(open(os.path.join(tmp, kind, "post.json")))
            d = os.path.join(tmp, kind)
            post = {"kind": kind, "id": p["id"], "headline": p["headline"], "captions": p["captions"],
                    "feed": os.path.join(d, f"{kind}-1080x1350.png"), "tall": os.path.join(d, f"{kind}-1080x1920.png"),
                    "mp4": os.path.join(d, f"{kind}-short.mp4"), "story1": os.path.join(d, "story-1.png")}
    if post is None and pick:
        st = next(s for s in bres["statements"] if s["id"] == pick)
        d = os.path.join(tmp, "bold")
        post = {"kind": "bold", "id": pick, "headline": st["headline"], "captions": st["captions"],
                "feed": os.path.join(d, f"{pick}-1080x1350.png"), "tall": os.path.join(d, f"{pick}-1080x1920.png"),
                "mp4": os.path.join(d, f"{pick}-short.mp4"), "story1": None}

    # stories (story.py makes slot 1 from the bold pick; signal/chart replace it with their own NEW POST frame)
    sargs = [os.path.join(HERE, "story.py"), data, os.path.join(tmp, "story")]
    if pick:
        sargs += ["--pick", pick]
    run(sargs)
    stories = json.load(open(os.path.join(tmp, "story", "stories.json")))["stories"]
    for s in stories:
        src = os.path.join(tmp, "story", s["file"])
        if s["slot"] == 1 and post and post.get("story1"):
            src = post["story1"]
        name = f"story-{s['slot']}.jpg"
        jpg(src, os.path.join(out, name))
        s["file"] = name

    man = {"day": today.isoformat(), "kind": post["kind"] if post else None, "stories": stories,
           "price": meta.get("price"), "undervalued_on": meta.get("undervalued_on")}
    if post:
        jpg(post["feed"], os.path.join(out, "post-1080x1350.jpg"))
        Image.open(post["tall"]).save(os.path.join(out, "post-1080x1920.png"))
        if os.path.exists(post["mp4"]):
            os.replace(post["mp4"], os.path.join(out, "post-short.mp4"))
        man.update({"id": post["id"], "headline": post["headline"], "captions": post["captions"],
                    "files": {"feed": "post-1080x1350.jpg", "tall": "post-1080x1920.png", "short": "post-short.mp4"}})
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1, default=str)
    subprocess.run(["rm", "-rf", tmp])
    print(json.dumps({"day": man["day"], "kind": man["kind"], "id": man.get("id")}))


if __name__ == "__main__":
    main()
