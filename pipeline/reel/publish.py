"""Publish a finished reel folder to the public `cards` branch and add it to reels/queue.json.
usage: python3 pipeline/reel/publish.py REEL_DIR FOLDER_NAME     (run from a clone of the repo)
Copies reel.mp4, cover.jpg, manifest.json to cards:reels/<FOLDER_NAME>/ and appends {id, folder, added}
to cards:reels/queue.json (oldest first). The PC reel poster reads that queue.
Public URLs afterwards:
  https://raw.githubusercontent.com/zutronn/OnChain_BTC/cards/reels/<FOLDER_NAME>/manifest.json
  https://cdn.jsdelivr.net/gh/zutronn/OnChain_BTC@cards/reels/<FOLDER_NAME>/reel.mp4   (served as video/mp4)
"""
import json, os, shutil, subprocess, sys, tempfile, datetime as dt

def sh(*a, cwd=None): subprocess.run(a, cwd=cwd, check=True)

def main(src, folder):
    man = json.load(open(os.path.join(src, "manifest.json")))
    wt = tempfile.mkdtemp(prefix="cards-")
    sh("git", "fetch", "--depth", "1", "origin", "cards")
    sh("git", "worktree", "add", "-q", "--detach", wt, "FETCH_HEAD")
    try:
        dst = os.path.join(wt, "reels", folder); os.makedirs(dst, exist_ok=True)
        for f in ("reel.mp4", "cover.jpg", "manifest.json"): shutil.copy(os.path.join(src, f), dst)
        qp = os.path.join(wt, "reels", "queue.json")
        q = json.load(open(qp)) if os.path.exists(qp) else {"reels": []}
        if not any(r["folder"] == folder for r in q["reels"]):
            q["reels"].append({"id": man["id"], "folder": folder, "added": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ")})
        json.dump(q, open(qp, "w"), indent=1)
        sh("git", "-c", "user.name=ocz-bot", "-c", "user.email=ocz-bot@users.noreply.github.com", "add", "reels", cwd=wt)
        sh("git", "-c", "user.name=ocz-bot", "-c", "user.email=ocz-bot@users.noreply.github.com", "commit", "-qm", f"reel: {folder}", cwd=wt)
        sh("git", "-c", "push.negotiate=true", "push", "-q", "origin", "HEAD:cards", cwd=wt)
        print(f"https://raw.githubusercontent.com/zutronn/OnChain_BTC/cards/reels/{folder}/manifest.json")
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", wt])

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
