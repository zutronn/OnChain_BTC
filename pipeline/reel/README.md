# Indicator reels

9:16 reels (about 40–45 s) about one on-chain indicator, made from the site's own data.

```
git fetch --depth 1 origin data && mkdir -p /tmp/data && git --work-tree=/tmp/data checkout origin/data -- . && git reset -q
pip install --break-system-packages -r pipeline/reel/requirements.txt
python3 pipeline/reel/engine.py --data /tmp/data --indicator mvrv_z --out /tmp/reels/mvrv_z            # charts only, ~1.5 min
python3 pipeline/reel/engine.py --data /tmp/data --indicator mvrv_z --out /tmp/reels/mvrv_z --presenter photo   # + AI presenter, ~20 min on 2 CPUs
python3 pipeline/reel/publish.py /tmp/reels/mvrv_z 2026-12-17-mvrv_z                                  # cards:reels/... + queue.json
```

- Scenes: hook (track record), what it measures, odds vs a random day, weekly vs zone-only buying since 2018,
  the catch (deepest further fall after a first signal), right now, end card (follow + every 4 days). Scenes without data drop out.
- Look = "flow story" (`flow.py`, default since 30 Dec 2026, `--look flow`), after a The Investor Perspective reel
  (instagram.com/reel/Dhf4fZGAi88): every scene is a small moving diagram that explains the point, not a chart alone.
  Satoshi (a hooded figure, our own drawing) is the host and Bitcoin coins are what flows. Per scene:
  hook = his signal days flow to "higher" / "lower" a year later, then a question card that dims the diagram;
  crowd = three characters guessing in speech bubbles, each stamped GUESS (two extra spoken lines);
  what = the mechanism as nodes (`MECH` in flow.py: what is compared with what, one line per indicator) and a meter
  with the buy zone and today's reading; odds = ten coins per row + bar; buying = two growing bars;
  catch = the real weekly-candle chart with the further fall; now = reading on its own history, Satoshi gives the
  verdict in a bubble; end = brand ring + Follow. Chrome: tag top left ("BITCOIN · NAME"), headline with one slanted
  orange word, spoken caption word by word at the bottom, progress bar. Fonts: Inter Tight, Bebas Neue (numbers),
  Space Mono (labels). Charts-only render is about 2.5 min. A new indicator needs a line in `MECH` as well as
  `indicators_plain.py`. The presenter only exists in the chart look (`--presenter photo` switches to it).
- Rule (Matt approved this look 30 Dec 2026 and wants it kept): motion keeps viewers watching, data alone bores them.
  Every scene needs something moving that explains its point; never ship a scene that is only a number or a still chart.
- Older look = "chart story" (`--look chart`), copied 20 Dec 2026 from an MDJ Daily reel (instagram.com/reel/Dg5ay0ghUOa):
  big glowing number on screen from frame 1 (counts up); top caption word by word (said = white, next = grey,
  `*starred*` key word on an orange box, else the first number); colour-coded chapter pill under it
  (blue what / yellow odds / green buying / white catch / orange now); one bottom takeaway pill per scene;
  weekly candles from daily closes; small source line bottom right; slow push-in; brand only on the end card.
  `first_comment` in the manifest = a question to pin under the post.
- Verdict from the numbers: `worked` (90%+ of zone days higher a year later), `broken` (under 65%, or in the
  zone 300+ days while price fell 20%+), else `mixed`. The hook flips to match.
- Voice: Kokoro `am_puck` at 1.38x, one take per scene, each take starts with "... " so the first word is not swallowed.
- Presenter `photo`: `presenter.png` is an AI-generated person who does not exist (SD-Turbo, seed 21).
  Wav2Lip (mouth) + GFPGAN (face) via ONNX; models download to `~/.cache/ocz-reel`.
- Copy per indicator: `indicators_plain.py` (indicators missing there are skipped).
- Fonts and mark: `pipeline/fonts` (the workflow installs them; without them cairo falls back to DejaVu). No disclaimer on social (site only).
