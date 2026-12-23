#!/usr/bin/env python3
"""Check a Project E2 handover bundle: every file is present and unchanged, and the saved days replay to the same output.

Usage: python3 -I verify_handover.py <bundle_dir>      (bundle_dir holds MANIFEST.json; a .zip is unpacked first)

1. MANIFEST.json lists {"path", "bytes", "sha256"} for every file. Each one is re-hashed.
2. Required parts are present (runbook, schedule with full prompts, agent SOP, spec, scans, golden days).
3. For every golden/<day>/: runs golden/run.sh <day> (offline replay written by E2), then compares
   golden/<day>/actual/* with golden/<day>/expected/* byte for byte.
Exit code 0 only if all three pass.
"""
import hashlib, json, os, subprocess, sys, tempfile, zipfile

REQUIRED = ["RUNBOOK.md", "schedule.json", "external.md", "env.txt"]
REQUIRED_DIRS = ["agent", "spec", "scans", "golden", "code"]

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()

def main(src):
    if src.endswith(".zip"):
        tmp = tempfile.mkdtemp(prefix="e2-handover-")
        with zipfile.ZipFile(src) as z:
            for n in z.namelist():                      # no path may leave the folder
                if n.startswith("/") or ".." in n.split("/"):
                    sys.exit(f"unsafe path in zip: {n}")
            z.extractall(tmp)
        roots = [os.path.join(tmp, d) for d in os.listdir(tmp)]
        src = tmp if os.path.exists(os.path.join(tmp, "MANIFEST.json")) else roots[0]
    fails = []
    man = json.load(open(os.path.join(src, "MANIFEST.json")))
    files = man["files"]
    for f in files:
        p = os.path.join(src, f["path"])
        if not os.path.isfile(p):
            fails.append(f"missing: {f['path']}")
        elif sha(p) != f["sha256"]:
            fails.append(f"changed: {f['path']}")
    listed = {f["path"] for f in files}
    extra = [os.path.relpath(os.path.join(d, n), src) for d, _, ns in os.walk(src) for n in ns
             if "/actual/" not in os.path.join(d, n) + "/" and os.path.relpath(os.path.join(d, n), src) not in listed | {"MANIFEST.json"}]
    for r in REQUIRED:
        if r not in listed:
            fails.append(f"required file not in bundle: {r}")
    for d in REQUIRED_DIRS:
        if not any(p.startswith(d + "/") for p in listed):
            fails.append(f"required folder empty or missing: {d}/")
    sched = json.load(open(os.path.join(src, "schedule.json"))) if os.path.isfile(os.path.join(src, "schedule.json")) else []
    for t in sched:
        if len(t.get("prompt", "")) < 200:
            fails.append(f"schedule entry '{t.get('name')}' has no full prompt text")
    days = sorted(d for d in os.listdir(os.path.join(src, "golden")) if os.path.isdir(os.path.join(src, "golden", d))) if os.path.isdir(os.path.join(src, "golden")) else []
    same = 0
    for day in days:
        g = os.path.join(src, "golden", day)
        r = subprocess.run(["sh", "run.sh", day], cwd=os.path.join(src, "golden"), capture_output=True, text=True, timeout=600)
        if r.returncode:
            fails.append(f"golden {day}: run.sh failed: {r.stderr.strip()[-300:]}")
            continue
        for n in sorted(os.listdir(os.path.join(g, "expected"))):
            a, e = os.path.join(g, "actual", n), os.path.join(g, "expected", n)
            if not os.path.isfile(a):
                fails.append(f"golden {day}: {n} was not produced")
            elif open(a, "rb").read() != open(e, "rb").read():
                fails.append(f"golden {day}: {n} differs from the saved output")
            else:
                same += 1
    if len(days) < 3:
        fails.append(f"golden days: {len(days)} (need at least 3)")
    print(f"files listed {len(files)} | not listed {len(extra)} | schedule entries {len(sched)} | golden days {len(days)} | outputs identical {same}")
    for x in extra[:20]:
        print("  not in manifest:", x)
    for x in fails:
        print("  FAIL", x)
    print("RESULT:", "PASS: the bundle is complete and replays byte for byte" if not fails else f"NOT YET: {len(fails)} problem(s)")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
