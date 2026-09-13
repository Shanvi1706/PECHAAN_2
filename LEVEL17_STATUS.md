# LEVEL 17 — System Information / Explainability Page

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL_ADHOC_STATUS.md](LEVEL_ADHOC_STATUS.md)

## What this level actually did

Goal: "make the system transparent to operators and developers," showing
Hardware, Runtime (active backend/precision/active models/model
versions/model memory), Cameras (fps/dropped frames/queue depth),
Pipeline (the actual flow, with live per-stage status), and Per-model
telemetry (fps/latency/queue wait/execution device/utilization/errors).
Exit criteria: "the Info page describes the actual runtime state, not
hardcoded marketing text."

**Recon found real, reusable pieces already in place** — `/api/system/info`
(Settings' own hardware card) already covered CPU/RAM/GPU/OS/Python/mode/
active provider; `face_engine.py` already had exactly the introspection
shape this level wants (`is_loaded()`, `active_providers()`,
`active_provider_label()`, `model_pack()`). What was genuinely missing:
a dedicated page (not embedded in Settings), model-versions/loaded-state
for every OTHER adapter, per-camera fps/dropped-frames/queue-depth, a
live (not static) pipeline diagram, and any per-model latency/error
telemetry at all — none of that existed.

**Scope, given "per-model telemetry: FPS, latency, queue wait, execution
device, utilization, errors"**: building a full profiler (queue-wait
timing, GPU utilization sampling) would be new, speculative
instrumentation this project's rules warn against building ahead of
need. Built what's real and cheap:

- **Latency + error count + call count**, recorded at each model's
  EXISTING call site (one or two added lines per site, reusing a timer
  that in two cases — `AsyncDetector`/`PoseEstimator` — was already being
  computed for interval pacing) via a new `telemetry.py` module. A model
  never called (a disabled stage, or one this deployment has never used)
  correctly has **no entry** in the response — reported as "nothing to
  show," not a fabricated zero.
- **Execution device** — already exposed per-adapter (`.device`
  properties on `ReIDExtractorAdapter`/`HandObjectDetectorAdapter`/
  `ObjectEmbeddingExtractorAdapter`, `face_engine.active_provider_label()`,
  the pose bundle's own `pose_providers`). `ObjectDetectorAdapter` has no
  such property (a known, pre-existing gap — device selection is
  whatever ultralytics auto-picks) — reported honestly as `"auto
  (ultralytics-managed)"`, not guessed.
- **Loaded state** — read directly from each adapter's own lazy-singleton
  `_instance` class attribute (or the pose bundle's/YOLO-cache's module
  globals). Pure introspection: checking `_instance is not None` never
  triggers a load, so a model this deployment has never used is
  correctly reported as not loaded, not accidentally instantiated by
  visiting this page.
- **FPS** — reused, not duplicated: `CameraSource.fps` (effective
  processing rate) already existed; added `source_fps` (the camera's own
  reported rate, `cap.get(cv2.CAP_PROP_FPS)`) alongside it.
- **Dropped frames** — a real, cheap counter: `_FrameReader` now tracks
  `frames_produced`; each inference-loop tick compares that against how
  many frames were actually processed since the last tick, accumulating
  the difference. `_FrameReader` deliberately keeps only the single
  latest frame (documented in its own docstring, for latency) rather
  than a real multi-item queue — so this counts real dropped frames
  without needing a new queue structure.
- **Queue depth** — this architecture has no real multi-item queue by
  design (see above). Rather than fabricate a backlog number, reported
  honestly as 0/1 (whether a camera is running), with the reasoning
  stated on the page itself.
- **Precision** — derived, not a separate setting (none exists in this
  codebase): TensorRT (when active) requests FP16 explicitly
  (`RuntimeManager.get_providers_with_options()`); the live pose model
  attempts FP16 on CUDA (`detector.py`'s `model.model.half()`); otherwise
  fp32. Computed from the real active provider, not hardcoded.
- **Explicitly not built**: queue-wait timing and GPU utilization
  sampling — no existing instrumentation point for either (there's no
  admission-control queue to time, and per-model GPU utilization would
  need a profiling API this project doesn't currently depend on).
  Disclosed as a gap below, not faked with a placeholder number.

## What was built

- **`backend/services/telemetry.py`** (new) — in-memory, process-wide,
  per-model `record_latency()`/`record_error()`/`snapshot()`/`reset()`.
  Mirrors `feature_cache.py`'s/`worker_identity_link.py`'s own
  "genuinely global, dict + lock" shape. Never raises — a telemetry bug
  must never break or mask a real inference error.
- **Instrumentation** (additive, one/two lines per site, no
  restructuring): `camera_service.py`'s `AsyncDetector._run()` (face),
  `_run_hand_object_cycle`, `_run_object_detector_cycle`,
  `_run_handoff_cycle` (reid); `pose_estimator.py`'s `PoseEstimator.run()`.
- **`camera_service.py`**: `_FrameReader` gained `frames_produced`;
  `CameraSource` gained `source_fps`/`dropped_frames`/
  `_last_reader_produced`, updated at each reader (re)creation point and
  each successful tick; `CameraManager.telemetry()` (new) returns
  per-camera `{id, label, running, source_fps, effective_fps,
  dropped_frames, queue_depth}`.
- **`backend/routers/system.py`**: `/api/system/info` gained
  `architecture` (`platform.machine()`); new **`GET
  /api/system/telemetry`** assembling `runtime` (precision + active
  models, introspected live), `cameras` (via
  `CameraManager.telemetry()`), `pipeline` (the roadmap's own flow,
  each stage's `enabled` read from the real current setting), and
  `per_model` (`telemetry.snapshot()`).
- **`frontend/src/views/SystemInfo.jsx`** (new) — a dedicated page (not
  embedded in Settings): Hardware cards, Runtime cards + an Active
  Models table, a Cameras table, a live Pipeline flow diagram (each
  stage colored/badged by its real enabled state), and a Per-Model
  Telemetry table. Polls both endpoints every 5s. New nav entry ("System
  Info", superadmin-only — same gating as Settings, since this exposes
  internal model paths/providers at a similar sensitivity level).
- **`frontend/src/App.jsx`** / **`AdminDashboard.jsx`**: wired the new
  `sysinfo` route the same way `system` (Settings) already is, including
  the same non-superadmin redirect-to-`persons` protection.

## Files changed

- `backend/services/telemetry.py` (new)
- `backend/services/camera_service.py` (+telemetry import/calls, `_FrameReader.frames_produced`, `CameraSource.source_fps`/`dropped_frames`, `CameraManager.telemetry()`)
- `backend/services/pose_estimator.py` (+telemetry import/calls)
- `backend/routers/system.py` (+`architecture` field, +`/telemetry` endpoint)
- `frontend/src/views/SystemInfo.jsx` (new)
- `frontend/src/App.jsx` (+nav entry, +icon, +redirect guard)
- `frontend/src/views/AdminDashboard.jsx` (+route)
- `tests/test_level17_system_info.py` (new)
- `LEVEL17_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **Queue-wait timing and GPU utilization** are not instrumented — no
  existing admission-control queue to time, and no profiling API this
  project currently depends on for per-model GPU utilization. Building
  either speculatively (without something that actually needs it yet)
  would be the same category of premature complexity the project's own
  rules warn against.
- **`ObjectDetectorAdapter` has no execution-device property** — a
  pre-existing gap (documented in its own module since Level 6): device
  selection is whatever `ultralytics` auto-picks internally. Reported
  honestly as `"auto (ultralytics-managed)"`.
- **Camera FPS/dropped-frames not observed against a real running
  stream** — this sandboxed environment has no real camera/RTSP source
  (same category of limitation as Level 16's "no real video source" and
  Level 12/13's "no real footage/NVIDIA hardware"). Verified instead by
  direct code inspection plus a fake-capture unit test proving
  `_FrameReader.frames_produced` counts correctly, and by confirming the
  live endpoint returns the correct *shape* and *keys* against this
  deployment's real (but not currently streaming) camera entries.
- **"Model memory"** (the roadmap's own wording, under Runtime) is not
  reported per-model — no existing per-adapter memory-accounting
  mechanism exists, and estimating it accurately (parameter count ×
  dtype size, or process RSS deltas around a load) would be a
  non-trivial new subsystem for a number this page can't yet verify
  independently. Disclosed rather than guessed; RAM/VRAM totals (real,
  already-instrumented) are shown instead at the Hardware level.

## Tests

New: `tests/test_level17_system_info.py` — 10 tests: `telemetry.py`'s
record/snapshot/reset behavior including the "never fabricate an entry
for a model that hasn't been called" guarantee and that a bad input
never raises (a telemetry bug must never break a pipeline cycle);
`_FrameReader.frames_produced` counting correctly against a fake capture
(no real camera needed); the `/api/system/info` endpoint's new
`architecture` field; the `/api/system/telemetry` endpoint's full shape
(runtime/cameras/pipeline/per_model, all required keys); and the literal
exit criterion proven directly — flipping a real setting
(`hand_object_enabled`) and confirming the pipeline view's `enabled` flag
for that stage changes accordingly, in the same request, no restart.

Full suite: **224 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test's assertions changed.

**Frontend verification (required for any UI change)**: ran the real
Vite dev server + backend together. Confirmed the System Info page
renders all five sections with real, live values (18-core Apple M5 Pro,
arm64, actual RAM percentage, CPU mode/fp32 precision correctly derived,
the live Active Models table showing the pose model actually loaded on
CPU with its real weights filename); the Pipeline diagram correctly
shows Hand/Object and Object Detection as "off" (matching their real
disabled settings) while every other stage shows "on"; Per-Model
Telemetry correctly shows "Nothing to show" when no model has completed
an inference call yet, rather than a fabricated zero; the page polls
`/api/system/telemetry` every 5s with all 200 OK responses and zero
console errors attributable to this page. Confirmed the non-superadmin
route guard and existing pages (Live Feed, Settings) render unchanged.

## Exit criteria — met, for what was built

- [x] "The Info page describes the actual runtime state, not hardcoded
      marketing text" — every value on the page is either read live
      from a real setting/adapter/counter, or, where no real signal
      exists yet (queue-wait, GPU utilization, per-model memory), stated
      as not instrumented rather than faked.

**Resume point:** LEVEL 18 — Observability, Testing & Production
Hardening.
