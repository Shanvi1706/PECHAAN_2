# LEVEL 2 — Shared Frame Pipeline & Scheduler

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL1_STATUS.md](LEVEL1_STATUS.md)

## What this level actually did

A read-only investigation of `backend/services/camera_service.py` before
writing any code found that most of what the roadmap wants under "shared
pipeline architecture" already exists per-camera:

- **Latest-frame-wins already exists in three places**: `_FrameReader._latest`, `AsyncDetector._fifo` (`deque(maxlen=1)`), `PoseEstimator._latest` — none can grow an unbounded backlog, there's structurally no list to grow.
- **Per-frame accumulators already had hard caps**: `_annotated` (maxlen=2), `_unknown_crops` (maxlen=60), `_recent_unknown` (maxlen=150), `_log_q` (maxsize=500).
- **Pose already had a configurable per-stage interval** decoupled from capture FPS (`PoseEstimator.run()`, `POSE_INTERVAL`/`POSE_INTERVAL_NETWORK`) — the closest existing analog to the roadmap's `pose_fps`.

**Scope decision (user-approved):** a literal cross-camera `Scheduler` class — one shared thread/executor pool that all `CameraSource` instances submit work to, replacing each camera's own dedicated threads — is **deferred to Level 13** (Performance & Hardware Optimization). Today's design (N independent per-camera thread-sets, sharing model *weights* but not scheduling) already meets the exit criteria's actual functional bar (bounded, latest-frame-wins, no runaway backlog); rewriting the threading model of the single most load-bearing subsystem in the app was judged a bigger, riskier change than this level's concrete problems warranted.

What Level 2 actually fixed, all in [backend/services/camera_service.py](backend/services/camera_service.py):

1. **`CameraManager._event_queue` was a genuinely unbounded `queue.Queue()`**, with real producers (camera hotplug events, suspect-detection alerts) using a blocking `.put(...)`, drained by the `/cameras/events` SSE endpoint. Violated rule #10 ("every queue must be bounded") verbatim. Fixed: `Queue(maxsize=200)`, producers switched to `put_nowait()` + drop-on-full.
2. **`CameraSource._unknown_seq_map` leaked forever.** It's keyed by `_FaceTracker`'s monotonically-increasing, never-reused track id, and was never cleaned up after `_FaceTracker.cull()` dropped the track — a genuine slow memory leak on any camera with regular foot traffic. Fixed: `cull()` now returns the ids it dropped; the call site pops them from `_unknown_seq_map`.
3. **`AsyncDetector` (face detection+recognition) had zero rate control** — the one per-stage-FPS knob the roadmap names (`face_fps`/`detection_fps`) that had no existing counterpart at all (pose already had one). Added `FACE_DETECT_INTERVAL` (config.py, env-var only, default `0.0`), mirroring `PoseEstimator.run()`'s exact `t0`/`dt`/`time.sleep(max(0, interval-dt))` pattern. Default preserves today's flat-out behavior exactly — this is a new opt-in capability, not a behavior change.
4. **Deleted the dead, duplicated recognition path**: `CameraSource._process`, `CameraSource._run_recognition` (a *second*, unrelated method of the same name — `AsyncDetector` has its own, live, 2-arg `_run_recognition`; the deleted one took 3 args and was `CameraSource`'s own), `self._recog_cache`, `self._recognition_interval`. Confirmed unreachable (grep: zero call sites) before removing — this is exactly the "duplicated per-camera processing" the roadmap's Level 2 goal names.

## Deliberately not touched

- **`_prev_activity_states` / `_last_activity_snap`** (camera_service.py, keyed by enrolled person id) — bounded in practice by roster size (a small, finite number of enrolled workers), and represent legitimate long-lived per-person state used for transition-log dedup. Evicting these mid-run would reintroduce transition-log noise for a worker who briefly leaves and returns, for no real benefit. Not a queue problem — left alone.
- **`RECOGNITION_INTERVAL` / `NETWORK_CAM_RECOGNITION_INTERVAL`** (config.py) are now unused (their only consumer was the deleted dead path) but left defined in `config.py` — removing them is an unrelated, out-of-scope cleanup; noted here so a future level doesn't wonder why they exist with no consumer.
- **A real shared cross-camera scheduler/thread-pool** — see scope decision above, deferred to Level 13.

## Files changed

- `backend/services/camera_service.py` — bounded event queue + non-blocking producers; `_FaceTracker.cull()` now returns dropped ids, call site evicts `_unknown_seq_map`; `AsyncDetector` gained a configurable `interval` (default from `FACE_DETECT_INTERVAL`); removed the dead `_process`/`CameraSource._run_recognition`/`_recog_cache`/`_recognition_interval` and their now-unused imports.
- `backend/config.py` — added `FACE_DETECT_INTERVAL`.
- `tests/test_level2_frame_pipeline.py` — new.

## Dependencies

None added.

## Tests

Full suite: **46 passed, 1 skipped** (the pre-existing GPU-only skip from Level 1, unrelated to this level). No existing test modified or removed. New tests cover: the event queue actually raises `queue.Full` once at capacity; `_FaceTracker.cull()` returns exactly the dropped ids; the `_unknown_seq_map` eviction contract end-to-end against a real `_FaceTracker`; `FACE_DETECT_INTERVAL` defaults to `0.0`; `AsyncDetector`'s interval override/default; and that the dead recognition path cannot silently come back (`hasattr`/`vars()` checks on `CameraSource`).

## Benchmark

No behavior change for any camera running with default settings — `FACE_DETECT_INTERVAL=0.0` means `AsyncDetector` still runs exactly as fast as before. No pipeline was slowed down or sped up by this level; the fixes are memory-safety and queue-boundedness, not performance changes.

## Exit criteria — met

- [x] Existing live cameras remain functional (full suite passes, including camera API endpoint tests; no route/schema changes).
- [x] UI remains functional (no frontend files touched; `/cameras/events`, camera CRUD, and `/api/system/pose-settings` are all untouched).
- [x] No stage can create an unbounded queue (the one genuinely unbounded queue found — `_event_queue` — is now bounded; the one genuinely-leaking per-track map — `_unknown_seq_map` — is now evicted on cull; every other buffer already had a hard cap before this level).

**Resume point:** LEVEL 3 — robust person tracking & worker association.
