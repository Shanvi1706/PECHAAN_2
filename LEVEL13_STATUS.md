# LEVEL 13 — Performance & Hardware Optimization

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL12_STATUS.md](LEVEL12_STATUS.md)

## What this level actually did

Goal: "exploit both target machines without creating two different
applications." Exit criteria: "performance is benchmarked separately
on Mac and NVIDIA hardware. No feature is silently disabled because of
hardware differences; unsupported acceleration falls back safely."

**Stated plainly, up front**: this session runs on the Mac only — no
RTX 5080 or any NVIDIA GPU is reachable here. The "benchmarked
separately on Mac and NVIDIA hardware" half of the exit criterion
cannot be fully met from this session, full stop. Everything below is
split into what was actually benchmarked on this Mac vs. what is
code-complete but unverified without the real NVIDIA machine —
consistent with the project's own "benchmark before claiming
improvements" rule and every prior level's practice of disclosing
exactly this kind of gap (Level 0's Mac-only baseline, Level 12's "no
real footage to validate Re-ID against").

### Already done, inherited from earlier levels — verified, not assumed

- **Shared model residency**: confirmed by reading the code, not
  assumed — `pose_estimator.get_pose_model_bundle()`, `face_engine.get_app()`,
  `recognition_service`'s recognizer, and every adapter
  (`ObjectDetectorAdapter`, `HandObjectDetectorAdapter`,
  `ReIDExtractorAdapter`) are process-wide lazy singletons, one set of
  weights shared across every `CameraSource`. `RuntimeManager._reload_models()`
  already resets exactly these on a mode change.
- **Configurable stage FPS**: already comprehensive (`POSE_INTERVAL`,
  `HAND_OBJECT_INTERVAL`, `OBJECT_DETECTOR_INTERVAL`, `REID_INTERVAL`,
  `FACE_DETECT_INTERVAL`).
- **Low-copy frame flow**: verified directly — one reader-side copy
  (`_FrameReader.read`) plus one annotated-overlay copy per loop
  iteration; the raw decoded frame is passed by reference, unmodified,
  to every `_run_*_cycle` method.
- **MPS/CoreML + CPU fallback, safe unsupported-acceleration fallback**:
  already more thorough than expected — `RuntimeManager._detect_providers()`
  probes whether the CUDA runtime is actually *installed* (not just
  build-supported) before trusting CUDA/TensorRT provider names,
  specifically to avoid a crashy/silent failure mode. CoreML needs no
  such probe.
- **ONNX Runtime CUDA fallback**: `CUDAExecutionProvider` already in
  `RuntimeManager._GPU_PROVIDERS`; `CPUExecutionProvider` always
  appended as the final fallback.

### A real bug found and fixed

`RuntimeManager._GPU_PROVIDERS` listed `CUDAExecutionProvider` *before*
`TensorrtExecutionProvider`. Since `get_providers()` returns every
available GPU provider in that order and ONNX Runtime tries providers
left-to-right per op, plain CUDA would win every op whenever both are
available and **TensorRT would never actually execute anything** —
directly contradicting this level's own "TensorRT FP16 where
stable... CUDA fallback" wording. Fixed the order; regression-tested
(`test_tensorrt_ordered_before_cuda`) so it can't silently regress
again. This is a logic fix, verifiable without NVIDIA hardware — the
*speedup* it enables still needs the real machine to measure.

### What was built (new)

- **`RuntimeManager.get_providers_with_options()`** — same list
  `get_providers()` returns, except `TensorrtExecutionProvider` (when
  present) becomes a `(name, {'trt_fp16_enable': True})` tuple. Purely
  additive — `get_providers()` itself, and every existing caller of
  it, is unchanged; ONNX Runtime accepts a mixed list of plain strings
  and `(name, options)` tuples.
- **`backend/services/gpu_memory.py`** (new) — `get_usage_ratio() -> Optional[float]`,
  hardware-agnostic (MPS/CUDA/None). Verified for real on this Mac: an
  idle MPS device reports `0.0`; allocating a 2000×2000 tensor moves it
  to `0.0149`. The CUDA branch is code-complete but **not benchmarked
  in this session** — no NVIDIA GPU to allocate against.
- **`backend/services/resource_scheduler.py`** (new) — the
  CORE/IMPORTANT/OPTIONAL/BACKGROUND resource-aware scheduler Level 2
  explicitly deferred here. `get_pressure_level()` (a simple
  CPU%/RAM%/GPU-ratio threshold heuristic) and `should_run(tier)`, with
  a 5-second cooldown once a tier is disabled (mirrors Level 10's
  hysteresis lesson, applied minimally) to avoid rapid enable/disable
  thrashing on a noisy reading. CORE is deliberately not a parameter —
  person detection/tracking is the backbone every other cycle depends
  on and is never gated by this scheduler, by design.
- **`ReIDExtractorAdapter.extract_batch()`** (new) — N crops, one
  forward pass, `(N, 512)` embeddings. `extract()` is now literally
  `extract_batch([crop])[0]`, so both stay in sync by construction.
  **Real, measured speedup on this Mac** (MPS, warmed up, 20-iteration
  average): N=1 no real difference (8.31ms vs 8.14ms); **N=4: 32.90ms
  sequential vs 9.40ms batched (3.5x)**; **N=8: 66.16ms sequential vs
  29.54ms batched (2.2x)**. This is the one concrete "batch-compatible
  inference where beneficial" win this level can actually claim,
  because it was actually measured.

### Wiring

`_run_hand_object_cycle` (IMPORTANT tier) and `_run_object_detector_cycle`/
`_run_handoff_cycle` (OPTIONAL tier) each gained one line —
`if not resource_scheduler.should_run(tier, now_t): return` — right
alongside their existing enabled/interval checks, same early-return
shape every cycle already uses. `_run_handoff_cycle` was also
restructured to collect every worker's crop needing a fresh embedding
this tick and call `extract_batch()` once, instead of one `extract()`
call per worker.

## Files changed

- `backend/services/runtime_service.py` (reordered `_GPU_PROVIDERS`, +`get_providers_with_options()`)
- `backend/services/gpu_memory.py` (new)
- `backend/services/resource_scheduler.py` (new)
- `backend/services/adapters/reid_extractor.py` (+`extract_batch()`, `extract()` refactored onto it)
- `backend/services/camera_service.py` (scheduler gating in 3 cycle methods, `_run_handoff_cycle` batching)
- `tests/test_level13_performance.py` (new)
- `LEVEL13_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **The NVIDIA/RTX 5080 side is unbenchmarked** — the exit criterion's
  own wording ("benchmarked separately on Mac and NVIDIA hardware")
  cannot be fully satisfied from this Mac-only session. The
  provider-ordering fix and `trt_fp16_enable` option are logically
  correct and unit-tested via monkeypatching, but the actual speedup
  (or even whether `trt_fp16_enable` is stable for this project's
  specific ONNX models) needs validation on the real RTX 5080 machine.
  Flagged here explicitly rather than silently left unverified.
- **Pose estimation is not wired into the scheduler** — its gating is
  inline in `CameraSource._loop()`, not a separate `_run_*_cycle`
  method, and editing that block safely was judged out of scope for
  this pass given the risk/benefit tradeoff. Disclosed, not silently
  skipped; pose stays always-on regardless of resource pressure today.
- **BACKGROUND tier has no live consumer yet** — `get_pressure_level()`
  is exposed generically enough for a future offline-job admission
  check (Level 14's territory) to use, but nothing calls it from
  `video_analysis/pipeline.py` this level; no clean admission point
  exists there yet and forcing one would be scope creep.
- **Scheduler thresholds are hand-picked, not tuned** — same category
  of judgment call as `work_rule.STILL_GRACE_SECONDS`; no real load
  test exists in this environment to tune against.
- **GPU memory monitoring is polling, not push-based** — `get_usage_ratio()`
  is called synchronously from the live loop; on a genuinely
  memory-thrashing machine this could itself add a small amount of
  per-tick overhead. Not measured as a problem on this Mac (single
  `torch.mps` query, sub-millisecond), not verified on CUDA.

## Tests

New: `tests/test_level13_performance.py` — 12 tests: the TensorRT-
before-CUDA ordering regression test; `get_providers_with_options()`'s
FP16-wrapping (and that non-TensorRT providers stay plain strings);
`gpu_memory.get_usage_ratio()` returning `None` gracefully with no GPU
backend or on a simulated total backend failure; `resource_scheduler`'s
tier-specific pressure tolerance (`important` tolerates `elevated`,
`optional` does not), the cooldown actually holding a tier disabled
past a pressure drop, and rejecting an unknown tier; and
`extract_batch()` matching `extract()` per-crop plus an empty-input
edge case (behind `requires_reid_checkpoint`, mirrors Level 12's own
skip-marker pattern).

Full suite: **175 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — partially met, honestly

- [x] "No feature is silently disabled because of hardware
      differences; unsupported acceleration falls back safely" — met
      and verified: `RuntimeManager`'s CUDA-runtime probe, the
      CPU-fallback-always-appended behavior, and the new scheduler's
      cooldown-gated (not abrupt) tier disabling were all read/tested
      directly.
- [~] "Performance is benchmarked separately on Mac and NVIDIA
      hardware" — **Mac: done** (real numbers above). **NVIDIA: not
      done** — no RTX 5080 or any NVIDIA GPU was reachable in this
      session. The provider-ordering fix and FP16 option are
      logically correct and tested, but their real-world benefit is
      unverified. This half of the exit criterion needs a follow-up
      session run on the actual RTX 5080 machine before it can be
      honestly marked complete.

**Resume point:** LEVEL 14 — Backend/API/Database Integration
(normalized API resources for workers/tracks/detections/contacts/
objects/stations/activity intervals/state transitions/analytics/
model-runtime telemetry; prefer event/interval storage over one row
per frame; the level every prior level since Level 4 has deferred
persistence/API work to).
