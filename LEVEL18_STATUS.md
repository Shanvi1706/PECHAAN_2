# LEVEL 18 — Observability, Testing & Production Hardening

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL17_STATUS.md](LEVEL17_STATUS.md)

## What this level actually did

Goal: "make the system safe to operate continuously." The roadmap lists
nine observability items and nine testing categories. Exit criteria: "a
known reference video produces stable regression metrics after code
changes."

**Recon found several items already substantially covered** by earlier
levels, so this level's job was to fill the real gaps, not rebuild what
already works:

- Frame-drop metrics, queue-saturation, and inference-latency metrics
  were already built in Level 17 (`dropped_frames`/`queue_depth` per
  camera, `telemetry.py`'s per-model latency).
- "Structured logs" already has a real system:
  `backend/routers/logs.py` parses, filters, downloads, flushes, and
  rotates logs via a dedicated API + UI (`SystemLogManager`). It's
  regex-parsed plain text, not JSON — **deliberately not rewritten
  this level**: switching the global log Formatter to JSON would break
  that existing parser and the log viewer it feeds, for comparatively
  little gain over what already works. Disclosed as a considered,
  deliberate non-goal, not an oversight.
- "Event audit trail" already has two real examples: `PersonHistory`
  (Level 0) and `RuntimeTelemetryEvent` (Level 14). This level adds a
  third, natural one (camera reconnects — see below) rather than
  building a speculative generic audit bus nothing else asks for yet.

**What was genuinely missing, and built:**

- **Model load diagnostics** — a model's *load* (not inference) had no
  recorded outcome anywhere: success/failure, duration, error. Added to
  the four simple lazy-singleton adapters (ReID, ObjectDetector,
  HandObjectDetector, ObjectEmbeddingExtractor) via one shared
  `timed_load()` helper. **Not** wired into `face_engine.get_app()` or
  the pose model bundle — both have materially more complex
  load/fallback logic, and instrumenting them safely without touching
  that logic would need more surgery than this addition is worth this
  level; disclosed below, not silently skipped.
- **Memory leak detection** — genuinely absent. A new daemon thread
  (`memory_watchdog.py`, started once from FastAPI's own startup event)
  samples process RSS every 60s into a bounded window and reports
  `stable`/`growing`/`unknown` — `unknown` until enough samples/time-span
  exist, so a freshly-started backend never falsely claims to be stable.
- **Camera reconnect metrics + audit trail** — `_loop()`'s existing
  `reconnect_fails` was a per-outage local variable, never persisted or
  exposed. Added `CameraSource.total_reconnects` (cumulative, exposed
  via `CameraManager.telemetry()`) and `CameraReconnectEvent` (new DB
  table, mirroring `RuntimeTelemetryEvent`'s exact append-only-audit-log
  shape) written at both existing reconnect points (network stream
  lost, USB read failing).
- **Health endpoints** — `/health` (root) was a trivial `{"status":
  "ok"}` stub; App.jsx polls it every 5s for the online indicator and
  must stay fast, so it was left untouched. Added a **separate**,
  slightly heavier `GET /api/system/health`: a real DB round-trip
  (`SELECT 1`), directory existence/writability checks
  (storage/instance/models), disk free space, the memory-leak verdict,
  and any recent model-load failure — an actual "is this deployment
  healthy" check, not a liveness ping.
- **Frontend build test** — `npm run build` had been run manually after
  every UI change this whole session; now it's an automated pytest
  check (skipped if `node_modules` isn't installed).
- **Regression video test** — the literal exit criterion. A
  deterministic synthetic reference clip (identical bytes every run,
  drawn with fixed shapes/coordinates — the same clip
  `test_pipeline_e2e()` already used) is run through the real
  `VideoAnalysisPipeline`, and its deterministic, model-independent
  metrics (frame counts, fps, resolution, duration, summary.json's own
  key set) are compared against a committed baseline
  (`tests/fixtures/level18_reference_baseline.json`), plus a second test
  proving two runs of the *same* code on the *same* clip agree with each
  other — the actual property a regression comparison depends on.
  Deliberately does **not** assert on what the pose model detects in
  this abstract, non-human footage — two legitimate model versions could
  disagree on that without either being "wrong"; asserting on it would
  make the test brittle for the wrong reason.

## What was built

- **`backend/services/model_load_diagnostics.py`** (new) — `timed_load()`/`record_load()`/`snapshot()`/`reset()`. Mirrors `telemetry.py`'s "genuinely global, dict + lock, never raise, never fabricate an unrecorded entry" shape.
- **`backend/services/memory_watchdog.py`** (new) — `start()` (idempotent daemon thread)/`get_trend()`/`reset()`.
- **`backend/models.py`**: `CameraReconnectEvent` (new).
- **`backend/services/camera_service.py`**: `CameraSource.total_reconnects`; `_log_reconnect_event()` helper (mirrors `RuntimeManager._log_telemetry()`); wired at both reconnect points; `CameraManager.telemetry()` gained `total_reconnects` per camera.
- **`backend/services/adapters/{reid_extractor,object_detector,hand_object_detector,object_embedding_extractor}.py`**: `.get()` now routes construction through `model_load_diagnostics.timed_load()` — one line changed per adapter, error-handling behavior unchanged (still re-raises exactly as before).
- **`backend/main.py`**: `memory_watchdog.start()` added to the existing startup event.
- **`backend/routers/system.py`**: new `GET /api/system/health` (detailed); `/api/system/telemetry` extended with `memory` and `model_load_diagnostics`.
- **`frontend/src/views/SystemInfo.jsx`**: a health-status badge in the header; a new "Health & Diagnostics" section (process memory, trend, growth rate, DB reachability, disk free, and a Model Load Diagnostics table); Cameras table gained a "Reconnects" column. All using the page's own existing primitives — no new visual language introduced.
- **`tests/test_level18_observability.py`** (new, 15 tests), **`tests/test_level18_regression_video.py`** (new, 2 tests), **`tests/test_frontend_build.py`** (new, 1 test), **`tests/fixtures/level18_reference_baseline.json`** (new).

## Files changed

- `backend/models.py` (+`CameraReconnectEvent`)
- `backend/services/model_load_diagnostics.py` (new)
- `backend/services/memory_watchdog.py` (new)
- `backend/services/camera_service.py` (+reconnect counter/audit-log helper, wired at both reconnect points, `telemetry()` extended)
- `backend/services/adapters/reid_extractor.py` / `object_detector.py` / `hand_object_detector.py` / `object_embedding_extractor.py` (`.get()` routed through `timed_load()`)
- `backend/main.py` (+`memory_watchdog.start()`)
- `backend/routers/system.py` (+`/health`, `/telemetry` extended)
- `frontend/src/views/SystemInfo.jsx` (+health badge, +Health & Diagnostics section, +Reconnects column)
- `tests/test_level18_observability.py` (new)
- `tests/test_level18_regression_video.py` (new)
- `tests/test_frontend_build.py` (new)
- `tests/fixtures/level18_reference_baseline.json` (new)
- `LEVEL18_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **`face_engine.get_app()` and the pose model bundle are not
  instrumented with load diagnostics** — both have materially more
  complex load/GPU-fallback logic than the four simple adapters; adding
  timing/error-recording there safely would need touching that logic
  more than this addition is worth. Both already log clearly to the
  existing log system on failure.
- **Structured (JSON) logging was deliberately not built** — the
  existing regex-parsed log viewer already serves the practical need
  (filterable, searchable, downloadable logs), and a global Formatter
  change risks breaking that parser for comparatively little gain.
- **Queue-wait timing and GPU utilization** (per-model) remain
  unbuilt — same disclosed gap as Level 17, no existing instrumentation
  point for either.
- **Memory-leak detection has not observed a real leak** (none exists
  in this session to observe) — verified instead by directly
  manipulating the sample window in tests to prove the growing/stable/
  unknown classification logic itself is correct, the same category of
  limitation as Level 16/17's "no real camera hardware to observe
  against."
- **The regression-video test's baseline (`level18_reference_baseline.json`)
  was generated once, in this session, by directly running the
  pipeline** — it now needs to be intentionally regenerated (not
  silently edited) if a genuinely intentional change to sampling/stride
  math or the summary schema is made in a future level; the test's own
  docstring explains this.
- **A pre-existing, order-dependent flake was observed once** in
  `test_video_analysis.py::test_api_endpoints` (a race between a
  background video-analysis job and its own immediately-following
  status/stream/delete calls in the same synchronous test) during one
  full-suite run, but did not reproduce across four subsequent full-suite
  runs. Not caused by this level's changes (none of them touch that
  code path's timing) — noted here rather than silently ignored, in
  case it recurs and someone wants to chase it down later.

## Tests

New: `tests/test_level18_observability.py` (15 tests — `timed_load()`'s
success/failure/re-raise behavior, bounded event history, the memory
trend classifier's three states including the "not enough span yet"
case, the reconnect-event audit write against an isolated in-memory DB
and its own "never raise" guarantee, and the new `/api/system/health` +
extended `/telemetry` endpoints); `tests/test_level18_regression_video.py`
(2 tests — the literal exit criterion, plus a same-code-two-runs
determinism check); `tests/test_frontend_build.py` (1 test — a real
`npm run build`).

Full suite: **242 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test's assertions changed.

**Frontend verification (required for any UI change)**: ran the real
Vite dev server + backend together. Confirmed the System Info page's
new "healthy" status badge and Health & Diagnostics section render with
real live values (process memory sampled immediately on startup, trend
correctly "unknown" this early, DB reachability green, real disk-free
GB); the Cameras table's new Reconnects column renders; both new
endpoints (`/api/system/health`, extended `/telemetry`) returned 200 OK
on every poll with zero console errors attributable to this page; every
other page (Live Feed, Settings, Video Analysis) renders unchanged.

## Exit criteria — met, for what was built

- [x] "A known reference video produces stable regression metrics after
      code changes" — a deterministic reference clip's deterministic
      metrics are checked against a committed baseline, and against a
      second same-code run, both passing.

**Resume point:** LEVEL 19 — Final Optimization / Optional Advanced
Upgrade (explicitly **not a prerequisite** for a production-grade first
version, per the roadmap's own wording — a natural point to check in
with the user on remaining priorities rather than assuming continuation).
