# LEVEL 4 — Integrate 100DOH as a First-Class Perception Module

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL3_STATUS.md](LEVEL3_STATUS.md)

## What this level actually did

Level 1 built `backend/services/adapters/hand_object_detector.py` but nothing
ever called it. This level runs it for real, on worker crops, from both
pipelines, decoded into normalized records the roadmap specifies.

Investigation before writing code found the vendored 100DOH code already
had everything needed to decode its own raw output correctly:

- **The N/S/O/P/F + L/R label mapping already existed** in
  `hand_object_detector_pytorch/handobdet/lib/model/utils/viz_hand_obj.py`
  (`state_map2`, `side_map3`) — ported verbatim into the new normalizer
  rather than guessed at, with a test (`test_contact_state_and_side_labels_match_vendored_mapping`)
  that reads the vendored dicts directly and asserts equality, so the two
  can never silently drift apart.
- **Hand-to-object spatial linking already existed too** —
  `net_utils.py::filter_object()` decodes each hand's offset vector into a
  projected contact point and nearest-matches it to an object bbox. Reused
  directly rather than re-deriving the offset-vector math.
- **The live pipeline's only worker-crop source is the pose engine's body
  bbox** (full person box) — `FaceTrack.box` (Level 3) is face-only and
  would miss hands/arms entirely. Live 100DOH integration is therefore
  gated on pose being enabled for that camera; this is a real dependency,
  documented rather than worked around.

## What was built

- **`backend/services/hand_object_normalizer.py`** (new) — pure,
  pipeline-agnostic decode logic. `normalize(detections, worker_track_id,
  crop_origin, camera_id, timestamp) -> list[HandObjectRecord]`.
  `HandObjectRecord` mirrors `video_analysis/events.py`'s `VideoEvent`
  convention (dataclass + `to_dict()` with 2-decimal rounding). Bboxes are
  translated from crop-local back to frame-global coordinates via
  `crop_origin` — callers only ever see frame coordinates. `hand_id_local`
  is explicitly a per-call index, not a persistent identity (Level 5's job).
- **Round-robin, one-worker-per-tick selection** in both pipelines — with N
  workers visible, cost stays bounded to one 100DOH call per configured
  interval, not N calls. Implemented identically (by design) in
  `CameraSource._run_hand_object_cycle` (`camera_service.py`) and
  `VideoAnalysisPipeline._run_hand_object_cycle` (`pipeline.py`) — same
  cursor/interval-gating logic, same fail-gracefully try/except, same
  20px-margin crop-and-clamp.
- **Off by default**: `HAND_OBJECT_ENABLED` (env var, `backend/config.py`)
  and the offline pipeline's `hand_object.enabled` (`video_analysis/config.py`,
  per-job override), both defaulting `false` — mirrors `POSE_ENABLED`'s
  existing convention. Also gated on `HandObjectDetectorAdapter.is_available()`.
- **Live pipeline**: `CameraSource.live_hand_object` (list of
  `HandObjectRecord.to_dict()`), mirroring how `live_activity`/`live_faces`
  already expose per-camera state — no DB write, no new REST endpoint or UI
  overlay (Level 15's job).
- **Offline pipeline**: records accumulate across the run and are written
  to `hand_object.json` alongside the existing `summary.json`/`tracks.json`/
  `events.json`/`timeline.csv` — the same file-based mechanism the pipeline
  already uses for its own outputs, not a new persistence layer. Only
  written when non-empty, so an opted-out (default) job's output directory
  is byte-for-byte unchanged from before this level.

## Benchmark (new data point — Level 0's number was full-4K only)

Measured directly (`venv/bin/python`, warmed up, 5-call average, on this
machine's Apple M5 Pro / MPS):

| Input | avg time/call | FPS |
|---|---|---|
| worker-crop 400×600 | 128ms | 7.80 |
| half-HD 540×960 | 130ms | 7.67 |
| full 4K 2160×3840 | 161ms | 6.21 |
| *(Level 0, full 4K, real video)* | *~271ms* | *~3.69* |

**Cropping to a worker-sized region does NOT meaningfully speed up
inference** — contrary to the naive assumption that motivated per-worker
cropping in the first place. The vendored detector resizes every input to a
canonical internal scale (`cfg.TEST.SCALES`/`MAX_SIZE` in
`handobdet/lib/model/utils/config.py`) before the network ever sees it, so
the actual forward-pass cost is nearly flat across the sizes tested (128ms
vs. 161ms — 4K is only ~25% slower than a small crop, not ~5-8x slower as
frame-area scaling would suggest). The real reasons to crop remain: (1)
higher effective resolution on the region of interest for detection
accuracy, and (2) per-worker identity association — a full-frame call
alone doesn't tell you whose hands were detected without a separate
assignment step. Recorded here per the roadmap's "don't claim a
performance improvement without benchmarking it" rule, since the intuitive
claim would have been wrong.

Separately: **checkpoint load is ~1.3s** (one-time, on `HandObjectDetectorAdapter.get()`'s
first call) — irrelevant once the lazy singleton is warm, but worth knowing
if a camera's first hand-object cycle looks slow.

At ~6-8 FPS best case, 100DOH remains far below real-time camera framerates
— this is exactly why `HAND_OBJECT_ENABLED` defaults off and why the
round-robin one-worker-per-tick design was the right call, not one call per
visible worker.

## Files changed

- `backend/services/hand_object_normalizer.py` (new)
- `backend/config.py` (+`HAND_OBJECT_ENABLED`, `HAND_OBJECT_INTERVAL`)
- `backend/services/camera_service.py` (+`_run_hand_object_cycle`, `live_hand_object` + cursor/timer fields, wired into `_loop` right after `activity_results`)
- `backend/video_analysis/config.py` (+`HandObjectConfig` section)
- `backend/video_analysis/pipeline.py` (+`_run_hand_object_cycle`, wired into the frame loop, accumulated records passed to `write_all`)
- `backend/video_analysis/writer.py` (+`hand_object` param on `write_all`, writes `hand_object.json` only when non-empty)
- `tests/test_level4_hand_object_normalizer.py` (new)
- `LEVEL4_STATUS.md` (new)

## Dependencies

None added — reuses the vendored 100DOH package's own `net_utils.filter_object`
(already imported transitively by the Level 1 adapter) and the existing
`ultralytics`/`torch` stack.

## Known gaps

- 100DOH's device selection still doesn't respect `RuntimeManager`'s global
  mode setting (documented since Level 1, still not fixed — nothing forced
  a decision this level since `HAND_OBJECT_ENABLED` defaults off).
- No live-camera-hardware verification — validated by direct unit tests of
  `_run_hand_object_cycle` on both pipelines with synthetic frames/detections
  (confirmed the call fires, respects the interval, advances the cursor,
  and fails gracefully), plus the real adapter smoke test, but not against
  an actual running camera. Flagged as a manual step for whoever next has
  cameras attached.
- `object_confidence`/`object_bbox` linking depends entirely on the
  vendored offset-vector regression being accurate; not independently
  validated against real footage (no real hand/object video available in
  this environment beyond the Level 0 test clip, which contains no visible
  hands/objects in a form 100DOH would confidently detect at these
  synthetic-test scales).

## Tests

Full suite: **62 passed, 1 skipped** (pre-existing GPU-only skip). New
coverage: the vendored label mapping equality check; `normalize()`'s
no-hands/no-object/linked-object/coordinate-translation behavior (the
linked-object test exercises the real vendored `filter_object()`, not a
mock); round-robin selection; and one real adapter call through the full
`normalize()` path (also where the benchmark timing was measured). Manually
verified (not as a committed test, since it needs a synthetic frame+detections
harness rather than a fixture) that both `CameraSource._run_hand_object_cycle`
and `VideoAnalysisPipeline._run_hand_object_cycle` fire correctly, respect
the interval gate, and advance the round-robin cursor.

## Exit criteria — met

- [x] Live and offline pipelines can consume normalized 100DOH output
      without needing to know the original model implementation — neither
      `camera_service.py` nor `pipeline.py` imports anything from
      `handobdet.*` or knows about raw column layouts; both call
      `normalize()` and get back typed records.

**Resume point:** LEVEL 5 — temporal hand/object tracking & contact events
(turn per-call `hand_id_local` snapshots into persistent contact intervals
with CONTACT_STARTED/CONTINUED/ENDED events).
