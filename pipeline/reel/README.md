# Indicator reels

9:16 reels (about 35–40 s) about one on-chain indicator, made from the site's own data.

```
git fetch --depth 1 origin data && mkdir -p /tmp/data && git --work-tree=/tmp/data checkout origin/data -- . && git reset -q
pip install --break-system-packages -r pipeline/reel/requirements.txt
python3 pipeline/reel/engine.py --data /tmp/data --indicator mvrv_z --out /tmp/reels/mvrv_z            # charts only, ~1.5 min
python3 pipeline/reel/engine.py --data /tmp/data --indicator mvrv_z --out /tmp/reels/mvrv_z --presenter photo   # + AI presenter, ~20 min on 2 CPUs
python3 pipeline/reel/publish.py /tmp/reels/mvrv_z 2026-12-17-mvrv_z                                  # cards:reels/... + queue.json
```

- Scenes: hook (track record), what it measures, odds vs a random day, weekly vs zone-only buying since 2018,
  not the bottom tick (deepest further fall after a first signal), right now. Scenes without data drop out.
- Verdict from the numbers: `worked` (90%+ of zone days higher a year later), `broken` (under 65%, or in the
  zone 300+ days while price fell 20%+), else `mixed`. The hook flips to match.
- Voice: Kokoro `am_puck` at 1.38x, one take per scene, each take starts with "... " so the first word is not swallowed.
- Presenter `photo`: `presenter.png` is an AI-generated person who does not exist (SD-Turbo, seed 21).
  Wav2Lip (mouth) + GFPGAN (face) via ONNX; models download to `~/.cache/ocz-reel`.
- Copy per indicator: `indicators_plain.py` (indicators missing there are skipped).
- Fonts and mark: `pipeline/fonts`. No disclaimer on social (site only).
