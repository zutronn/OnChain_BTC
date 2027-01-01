"""Render the day's social cards into one folder, ready for API posting.

Usage: daily_cards.py DATA_DIR OUT_DIR [--state STATE_JSON] [--dry]

Rule (Matt, 1 Jan 2027): every post is built from what the data did in the last 72 hours (pipeline/fresh.py).
Nothing is written in advance and rotated. The old rota (signal -> chart -> bold, nine fixed statements from
11 Dec 2026) is retired: bold.py and posts.py stay only for their drawing code. No event in the window = no post.

No video here, ever (Matt, 21 Dec 2026: a still card posted as a "video" is a fake reel that wastes tokens and
hurts the post). Real videos are only the narrated reels in pipeline/reel/.

Writes into OUT_DIR:
  post-1080x1350.jpg  feed image (Facebook, Instagram, Threads, X)        only when there is a post
  post-1080x1920.png  vertical card                                        only when there is a post
  story-1..3.jpg      Instagram / Facebook stories (1 = the post or the live reading, 2 = reading + Telegram,
                      3 = the runner-up event of the day, else a frame drawn from today's data)
  manifest.json       {day, kind, id, headline, captions{...}, stories[...], files{...}, event_day, rule}
                      with no post: {day, kind: null, skip: true, skip_reason, stories[...]}
"""
import json, os, subprocess, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SKIP = ("No on-chain event in the last 72 hours, so there is no feed post today. This is the rule, not a failure: "
        "do not post an older or pre-written card instead. Stories 2 and 3 still go out.")


def jpg(src, dst):
    Image.open(src).convert("RGB").save(dst, quality=92)


def run(args):
    return subprocess.run([sys.executable, *args], cwd=HERE).returncode


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    data, out = os.path.abspath(a[0]), os.path.abspath(a[1])
    state = os.path.abspath(a[a.index("--state") + 1]) if "--state" in a else None
    os.makedirs(out, exist_ok=True)
    meta = json.load(open(os.path.join(data, "indicators.json"))).get("meta", {})
    day = str(meta.get("as_of_day"))[:10]
    tmp = os.path.join(out, "_work")
    os.makedirs(tmp, exist_ok=True)

    fdir = os.path.join(tmp, "fresh")
    fargs = [os.path.join(HERE, "fresh.py"), data, fdir]
    if state:
        fargs += ["--state", state]
    if "--dry" in a:
        fargs.append("--dry")
    if run(fargs) != 0:
        sys.exit("fresh.py failed")
    f = json.load(open(os.path.join(fdir, "post.json")))

    if run([os.path.join(HERE, "story.py"), data, os.path.join(tmp, "story"), "--live-only"]) != 0:
        sys.exit("story.py failed")
    stories = json.load(open(os.path.join(tmp, "story", "stories.json")))["stories"]
    for s in stories:
        src = os.path.join(tmp, "story", s["file"])
        if s["slot"] == 1 and f.get("pick"):
            src = os.path.join(fdir, "story-1.png")
            s.update({"kind": f"post:{f['pick']}", "link": None})
            s.pop("sticker", None)
        if s["slot"] == 3 and f.get("runner") and s["kind"] != "big-move":
            src = os.path.join(fdir, "story-3.png")
            s.update({"kind": f"also:{f['runner']}", "link": None, "sticker": None})
        name = f"story-{s['slot']}.jpg"
        jpg(src, os.path.join(out, name))
        s["file"] = name

    man = {"day": day, "kind": "bold" if f.get("pick") else None, "stories": stories,
           "price": meta.get("price"), "undervalued_on": meta.get("undervalued_on"), "engine": "fresh-v1", "rule": f["rule"],
           "eligible": f["eligible"], "blocked": f["blocked"]}
    if f.get("pick"):
        jpg(os.path.join(fdir, "fresh-1080x1350.png"), os.path.join(out, "post-1080x1350.jpg"))
        Image.open(os.path.join(fdir, "fresh-1080x1920.png")).save(os.path.join(out, "post-1080x1920.png"))
        man.update({"id": f["id"], "headline": f["headline"], "captions": f["captions"], "event_day": f["event_day"],
                    "files": {"feed": "post-1080x1350.jpg", "tall": "post-1080x1920.png"}})
    else:
        for old in ("post-1080x1350.jpg", "post-1080x1920.png"):
            if os.path.exists(os.path.join(out, old)):
                os.remove(os.path.join(out, old))
        man.update({"skip": True, "skip_reason": SKIP})
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1, default=str)
    subprocess.run(["rm", "-rf", tmp])
    print(json.dumps({"day": man["day"], "kind": man["kind"], "id": man.get("id"), "skip": man.get("skip", False)}))


if __name__ == "__main__":
    main()
