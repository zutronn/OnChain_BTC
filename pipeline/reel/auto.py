"""Every-4-days indicator reel, run by .github/workflows/reel.yml (no Claude needed).
usage: python3 pipeline/reel/auto.py DATA_DIR QUEUE_JSON OUT_DIR
Exits 0 with nothing done when the newest reel in the queue is younger than EVERY_DAYS.
Otherwise picks the next indicator, renders a charts-only reel, checks it (ffprobe + transcript),
and prints the folder name to publish on the last line ("PUBLISH <folder>"). Any failed check exits 1.
"""
import json, os, re, subprocess, sys, datetime as dt, difflib
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from indicators_plain import PLAIN

EVERY_DAYS = 4
SKIP = {"sil", "nupl"}  # same signal days as another indicator: sil = sip, nupl = mvrv (NUPL is 1 - 1/MVRV)

def queue(path):
    try: return json.load(open(path))["reels"]
    except Exception: return []

def due(q, today):
    if not q: return True
    last = max(dt.date.fromisoformat(r["folder"][:10]) for r in q)
    return (today - last).days >= EVERY_DAYS

def pick(q, today):
    used = {}
    for r in q:
        k = r["folder"][11:]
        used[k] = max(used.get(k, ""), r["folder"][:10])
    keys = [k for k in PLAIN if k not in SKIP]
    fresh = [k for k in keys if k not in used]
    if fresh: return fresh[0]
    ok = [k for k in keys if (today - dt.date.fromisoformat(used[k])).days >= 30]
    return min(ok or keys, key=lambda k: used.get(k, ""))

def norm(s):
    """lower-case, numbers spelled out, letters only (so "MVRV" == "M V R V", "657" == "six hundred ...")"""
    from num2words import num2words
    s = re.sub(r"(\d+(?:\.\d+)?)", lambda m: " " + num2words(float(m.group(1)) if "." in m.group(1) else int(m.group(1))) + " ", s.replace(",", ""))
    return re.sub(r"[^a-z]", "", s.lower())

def check(out):
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", f"{out}/reel.mp4"],
                                   capture_output=True, text=True, check=True).stdout)
    v = [s for s in pr["streams"] if s["codec_type"] == "video"][0]; a = [s for s in pr["streams"] if s["codec_type"] == "audio"]
    secs = float(pr["format"]["duration"])
    assert (v["width"], v["height"]) == (1080, 1920) and v["codec_name"] == "h264", "video format"
    assert a and a[0]["codec_name"] == "aac", "audio format"
    assert 25 <= secs <= 60, f"length {secs:.1f}s"
    from faster_whisper import WhisperModel
    import librosa
    audio, _ = librosa.load(f"{out}/vo_all.wav", sr=16000, mono=True)
    segs, _ = WhisperModel("base.en", device="cpu", compute_type="int8").transcribe(audio.astype("float32"))
    heard = norm(" ".join(s.text for s in segs))
    flat = lambda x: " ".join(x) if isinstance(x, list) else str(x)
    said = norm(" ".join(flat(s["say"]) for s in json.load(open(f"{out}/script.json"))))
    r = difflib.SequenceMatcher(None, said, heard, autojunk=False).ratio()
    assert r >= 0.80, f"transcript match {r:.2f}"
    m = json.load(open(f"{out}/manifest.json"))
    assert all(m["captions"].get(k) for k in ("x", "threads", "facebook", "instagram", "tiktok", "youtube_title", "youtube_description")), "captions"
    return secs, r

def main(data, qpath, out):
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    q = queue(qpath)
    if not due(q, today) and os.environ.get("FORCE") != "1":
        print("not due"); return
    key = pick(q, today)
    subprocess.run([sys.executable, os.path.join(HERE, "engine.py"), "--data", data, "--indicator", key, "--out", out], check=True)
    secs, r = check(out)
    print(f"ok {key} {secs:.1f}s transcript {r:.2f}")
    print(f"PUBLISH {today.isoformat()}-{key}")

if __name__ == "__main__":
    main(*sys.argv[1:4])
