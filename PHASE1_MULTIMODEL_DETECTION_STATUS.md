# PHASE 1 — Multi-model open-vocabulary detection layer with toggle

**Date:** 2026-09-24
**Branch:** `fix/audit-findings`
**Builds on:** [LEVEL6_STATUS.md](LEVEL6_STATUS.md) (the single-backend YOLO-World
object detector this phase generalizes)

## What this phase did

Generalized LEVEL 6's single `ObjectDetectorAdapter` (YOLO-World only) into a
common `OpenVocabDetector` interface with three interchangeable backends —
YOLOE, YOLO-World, Grounding DINO — selected via `OPEN_VOCAB_DETECTOR`, all
producing the exact same `RawDetection` dataclass so nothing downstream
(`object_detection_normalizer.normalize/associate`, `live_object_detections`,
`/stream/status`, the frontend "Detected Objects" panel, and the offline
video-analysis pipeline's mirrored cycle) needs to know which one is active.

Library APIs were verified against the actually-installed packages, not
memory, before writing any integration code:

- **YOLOE and YOLO-World** are both natively available in the already-
  installed `ultralytics==8.4.132` (`from ultralytics import YOLOE` /
  `YOLOWorld` both import successfully) — no version upgrade needed. Exact
  methods confirmed from the installed source: `set_classes(classes)` on
  both, plus YOLOE's `visual_prompts=`/`refer_image=` predict() kwargs
  (unused here — text prompts only, per spec).
- **Grounding DINO's suggested paths turned out stale.** `groundingdino-py`
  on PyPI hasn't been updated since May 2023; the official IDEA-Research
  repo's own README now points to a hosted "Grounding DINO 1.5" API as its
  recommended successor, and the original still needs a git-clone +
  from-source `pip install -e .` with an optional CUDA extension (CPU
  fallback works) — the exact heavy vendoring pattern the just-removed SAM3
  integration used. **Decision (confirmed with the user):** use HuggingFace
  `transformers`' native `AutoModelForZeroShotObjectDetection` +
  `IDEA-Research/grounding-dino-tiny` instead — pure PyTorch, no CUDA build
  step, actively maintained, a plain new `transformers` dependency.
- **Licensing, verified, not guessed:** YOLOE and YOLO-World (via
  `ultralytics`) are both AGPL-3.0 — the same license already accepted for
  the existing YOLO-World integration (LEVEL6_STATUS.md), so this doesn't
  add new exposure, just extends an already-made decision to a second
  model. Grounding DINO via `transformers` is Apache-2.0.

## What was built

- **`backend/services/adapters/open_vocab_detector.py`** (new) — the
  `OpenVocabDetector` ABC (`detect(frame, prompts, confidence=None) ->
  list[RawDetection]`, reusing LEVEL 6's own `RawDetection`, not a new type),
  `get_open_vocab_detector()` (factory, dispatches on
  `config.get_open_vocab_detector_backend()`, only imports/constructs the
  selected backend), and `open_vocab_detector_available()` (backend-aware
  availability gate).
- **`yolo_world_adapter.py`** (new) — `YoloWorldAdapter`, a thin wrapper
  delegating to the existing, already-working `ObjectDetectorAdapter` rather
  than reimplementing YOLO-World loading (confirmed choice — avoids two
  copies of the same model-loading logic that could drift out of sync).
  Added one small public method to `object_detector.py`,
  `ObjectDetectorAdapter.set_vocab()`, so this wrapper doesn't reach into a
  private `_model` attribute from another module.
- **`yoloe_adapter.py`** (new) — `YoloeAdapter`, same lazy-singleton +
  `_lock`/`_infer_lock` template as `object_detector.py`. Requires a
  pre-staged local checkpoint (confirmed decision, consistent with
  `OBJECT_DETECTOR_MODEL_PATH`'s existing require-a-local-file convention,
  keeps the app usable offline) — `models/object_detector/yoloe-11s-seg.pt`
  (26MB) downloaded via ultralytics' own asset release and placed under
  `models/`, same gitignored convention as every other checkpoint.
- **`grounding_dino_adapter.py`** (new) — `GroundingDinoAdapter`, same
  lazy-singleton template, wraps `transformers.AutoModelForZeroShotObjectDetection`
  + `AutoProcessor.from_pretrained("IDEA-Research/grounding-dino-tiny")`,
  runs on CPU (consistent with `USE_CUDA=0` throughout this project). The
  ~172MB checkpoint auto-downloads from the HF Hub on first use (this
  project already has `HF_TOKEN` configured from the now-removed SAM3
  integration, so Hub auth is already in place).
- **Config** (`backend/config.py`): `OPEN_VOCAB_DETECTOR` (env var,
  restart-only, `yoloe|yolo_world|grounding_dino`), `OPEN_VOCAB_YOLOE_MODEL_PATH`,
  and `CUSTOM_DETECTION_PROMPTS` (`get_/set_` pair, runtime-overridable,
  shared across all three backends — generalized from the YOLO-World-only
  `OBJECT_DETECTOR_VOCAB`/`get_object_detector_vocab()`, which is kept as a
  thin, still-working alias).
- **Wired into BOTH detection cycles** — `camera_service.py`'s live
  per-camera tick AND `video_analysis/pipeline.py`'s offline analysis cycle
  (LEVEL 6 already mirrored this call site across both; missing the offline
  one would have silently left "Analyse Video" on the old single-backend
  path while the live Live Feed toggled correctly — caught and fixed during
  this phase, not left as a gap).
- **Frontend**: fixed the stale "only COCO's general classes are
  recognized" empty-state text on the Live Feed "Detected Objects" panel
  (`LiveFeed.jsx`) — already inaccurate before this phase (the default
  backend already had an industrial vocabulary), and would have become more
  actively misleading with three swappable backends.

## Real three-way detection/speed comparison

No footage with actual industrial tools exists anywhere in this repo
(confirmed via a repo-wide check) — flagging this honestly rather than
fabricating a result. Rather than fetch a stock photo without asking first,
the comparison ran against a real frame already in the repo (`cigarette.mp4`,
containing two people, phones, a matchbox, a bucket) with prompts matching
what's actually visible, to validate the pipeline mechanics and get an honest
speed comparison. **True industrial-tool detection accuracy is unverified
until real tool footage is available** — recommend testing with an actual
workshop/tool scene before relying on any of these three backends' tool
detection quality.

| Backend | Latency (2160×3840 frame, CPU) | Result quality on this frame |
|---|---|---|
| YOLO-World | **85ms** | Found `bucket` (0.66) confidently; several low-confidence guesses (bench/matchbox/jacket/phone at 0.15-0.19) |
| YOLOE | **219ms** | Found `bucket` (0.70), `cell phone` (0.36), `matchbox` (0.34) — fewer but higher-confidence detections than YOLO-World |
| Grounding DINO | **2138ms** (~25× slower) | Found `bucket`, `cell phone phone` (a merged/duplicated label — a real quality artifact, not a bug: overlapping short text prompts can confuse its phrase-boundary decoding), plus several empty-string low-confidence labels (noise) |

Grounding DINO's own first-run cost is also much higher: no local checkpoint
(auto-downloads ~172MB from the HF Hub), versus YOLOE's one-time ~572MB text
encoder download (the docs estimated ~254MB — the actual download was
larger; corrected here rather than repeating the doc's number) and
YOLO-World's existing ~26MB checkpoint (already present).

**Practical read:** YOLO-World remains the fastest and is already proven in
this codebase; YOLOE trades ~2.6× the latency for apparently cleaner/higher-
confidence detections on this sample (one frame — not a rigorous benchmark);
Grounding DINO is dramatically slower on CPU and showed a real label-quality
issue with multiple similar short prompts — likely unsuitable for the live
per-frame camera path at its current CPU latency, though its higher-quality
architecture may still be worth having as an option for periodic/offline use.

## Files changed

- New: `backend/services/adapters/open_vocab_detector.py`,
  `yolo_world_adapter.py`, `yoloe_adapter.py`, `grounding_dino_adapter.py`
- `backend/services/adapters/object_detector.py` (+`set_vocab()`; reads
  `get_custom_detection_prompts()` instead of the old vocab-only getter)
- `backend/services/adapters/__init__.py` (+exports)
- `backend/config.py` (+`OPEN_VOCAB_DETECTOR`, `OPEN_VOCAB_DETECTOR_BACKENDS`,
  `OPEN_VOCAB_YOLOE_MODEL_PATH`, `get_/set_custom_detection_prompts`,
  `get_/set_open_vocab_detector_backend`; old vocab get/set kept as aliases)
- `backend/services/camera_service.py` (swapped the live-cycle call site)
- `backend/video_analysis/pipeline.py` (swapped the offline-cycle call site
  — not in the original plan's file list, found and fixed during
  implementation once LEVEL6_STATUS.md's own "files changed" list revealed
  this mirrored call site)
- `frontend/src/views/LiveFeed.jsx` (stale empty-state text)
- `requirements.txt` (+`transformers`)
- `.env.example` (+`OPEN_VOCAB_DETECTOR`, `OPEN_VOCAB_YOLOE_MODEL_PATH`)
- `tests/test_level6_object_detector.py` (fixed a monkeypatch that would
  have silently stopped testing anything, see "Errors caught" below)
- `tests/test_open_vocab_detector.py` (new)
- `models/object_detector/yoloe-11s-seg.pt` (downloaded, gitignored, 26MB)
- `PHASE1_MULTIMODEL_DETECTION_STATUS.md` (new, this file)

## Dependencies

- **`transformers`** (new) — installed `5.17.0`. `ultralytics` unchanged
  (already satisfies YOLOE/YOLO-World at the installed `8.4.132`).

## Errors caught during implementation

- **A real regression, caught before it shipped**: `test_level6_object_detector.py`'s
  `test_object_detector_adapter_loads_world_model_with_custom_vocab` monkeypatched
  `cfg.get_object_detector_vocab` directly. Once `object_detector.py`'s
  `__init__` was updated to call the new `get_custom_detection_prompts()`
  instead, that monkeypatch stopped having any effect — the test would have
  kept passing for the wrong reason on a superficial read, but actually
  failed loudly (asserting the full 14-item default vocab instead of the
  test's 3-item override), which is how it was caught. Fixed to monkeypatch
  the new name.
- **A missing call site, caught by re-reading LEVEL6_STATUS.md's own "files
  changed" list**: the offline video-analysis pipeline
  (`video_analysis/pipeline.py`) has its own object-detector cycle mirroring
  `camera_service.py`'s, which the original plan's file list didn't
  account for. Left unfixed, `OPEN_VOCAB_DETECTOR` would have silently only
  applied to the live Live Feed, not "Analyse Video."
- **Intermittent native-library crash at test-suite shutdown** (`libc++abi:
  ... recursive_mutex lock failed`, exit code 134), roughly 1 in 4 full
  `pytest tests/` runs. Root-caused as far as reasonably possible: it
  reproduces with `test_open_vocab_detector.py` in the suite and disappears
  when it's excluded, but none of that file's tests ever actually construct
  `GroundingDinoAdapter` (torch/transformers are lazy-imported only inside
  its `__init__`, never triggered by the fast/smoke tests) — so this isn't
  a bug in the new detection logic itself. It's a known class of fragility
  (multiple native ML libraries — torch, onnxruntime, opencv, now also
  transformers' `tokenizers` — sharing one process's shutdown path on
  macOS/libc++), and adding one more test module was apparently enough to
  perturb its timing into occasionally surfacing. It always occurs strictly
  *after* pytest has already printed "324 passed" — no test result is ever
  wrong or lost, only the process's own exit code is sometimes non-zero on
  the way out. `TOKENIZERS_PARALLELISM=false` did not fix it. Flagging
  honestly rather than hiding it; worth a closer look if it starts
  affecting CI gating, but out of scope to chase further for this phase.

## Known gaps

- **No real industrial-tool footage exists anywhere in this repo** — the
  three-way comparison above validates the pipeline mechanics and gives an
  honest speed comparison, but not true tool-detection accuracy. Test with
  real workshop/tool footage before trusting any backend's tool-class
  quality.
- **Grounding DINO's per-job `model_path` override was not extended** —
  the offline pipeline's pre-existing `ObjectDetectorConfig.model_path`
  field (already a known, documented gap in LEVEL6_STATUS.md — nothing
  configures a per-job override today) still isn't threaded through the
  new multi-backend factory; out of scope, pre-existing limitation, not
  made worse by this phase.
- **YOLOE's first-use text-encoder download (~572MB) and Grounding DINO's
  checkpoint download (~172MB) both require network access** on first use
  of each backend — not pre-stageable the way the YOLOE model checkpoint
  itself is, since they're fetched by their respective libraries directly
  (ultralytics' own asset host / the HF Hub), not something this
  integration downloads itself.
- **The intermittent test-teardown crash** described above.

## Tests

Full suite: **324 passed, 1 skipped** (up from 320 passed pre-Phase-1 — 4
new tests, 1 pre-existing regression fixed, 0 net regressions). New
coverage: factory dispatch to the correct backend without loading
unselected backends' models; invalid-backend-value fallback; the shared
`RawDetection` dataclass identity across all three adapter modules (the
core "same shape, no reimplementation" design guarantee); the
`CUSTOM_DETECTION_PROMPTS`/`get_object_detector_vocab()` backward-compat
alias. Backend import verified clean for all three `OPEN_VOCAB_DETECTOR`
values; a full `uvicorn` startup/shutdown cycle verified clean for the
default (`yolo_world`), including both cameras still registering with their
correct real names. Frontend: `npm run build` clean; live browser check of
the Live Feed "Detected Objects" panel confirmed the updated text renders
correctly with no console errors.

## Exit criteria — met

- [x] Three interchangeable backends behind one interface, toggled via
      config, with no downstream code aware of which is active.
- [x] Custom prompt list shared across all three, backward-compatible with
      the existing YOLO-World-only setting.
- [x] Library APIs verified against the actually-installed packages, not
      assumed from training data — this is what surfaced the Grounding DINO
      path change and the corrected text-encoder download size.
- [x] Real detection/speed comparison run and reported, including its own
      honest limitation (no real tool footage available).
- [x] Licensing noted for the record, not blocking.

**Resume point:** Phase 2 — zone/polygon authoring UI + backend CRUD (see
the roadmap in the approved plan for what's already confirmed to exist —
`station_geometry.py`/`station_registry.py`/`station_context.py` are already
fully wired into the live per-camera tick; the gap is purely a missing
authoring UI and a per-zone "relevant tools" field).
