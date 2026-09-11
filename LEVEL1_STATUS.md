# LEVEL 1 — Hardware-Agnostic Inference Layer

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL0_BASELINE.md](LEVEL0_BASELINE.md)

## What this level actually did

Investigation before writing any code found that most of what the roadmap's
Level 1 section describes already existed under a different name:
`backend/services/runtime_service.py::RuntimeManager` already manages ONNX
Runtime provider selection with an `auto`/`gpu`/`cpu` mode, persists it,
exposes it via `/api/system/runtime` + `/api/system/info`, has a live picker
in `frontend/src/views/Settings.jsx`, and resets dependent singletons on mode
change. `detection_service.FaceDetector` and `recognition_service`'s
`BuffaloRecognizer`/`get_recognizer()` already act as stable, backend-agnostic
adapters over `face_engine.py`.

**`RuntimeManager` *is* this level's `InferenceRuntime`.** There is no class
literally named `InferenceRuntime` — extending the working thing was the
correct call per the roadmap's own "wrap existing models first," rather than
building a parallel abstraction that duplicates its persistence/UI/reload
plumbing.

So Level 1's actual work was narrow:

1. Added `RuntimeManager.get_torch_device() -> str` ([backend/services/runtime_service.py](backend/services/runtime_service.py)) — the torch-side counterpart to the existing `get_providers()` (ONNX-side), same mode semantics, same `'cuda:0'`/`'mps'`/`'cpu'` string convention already in use.
2. Routed two previously-independent, unconditional torch device auto-detects through it:
   - [backend/services/pose_estimator.py](backend/services/pose_estimator.py) `_get_yolo_pose()` — the live per-camera YOLO pose engine. **This was a live bug**: it ignored `RuntimeManager.mode` entirely, so setting mode=`cpu` in Settings didn't stop this engine from using GPU. Fixed as a side effect.
   - [backend/video_analysis/detector.py](backend/video_analysis/detector.py) `MultiPersonPoseDetector._resolve_device` — only the `"auto"` branch. Every explicit override (`"cpu"`, `"cuda:0"`, etc.) is untouched and still passes straight through — verified by test.
3. Added the one adapter from the roadmap's list that had zero existing equivalent: `backend/services/adapters/hand_object_detector.py` (`HandObjectDetectorAdapter`, `HandObjectDetections`) wrapping the vendored 100DOH detector with a typed, documented return shape. Not wired into any router/pipeline/DB — that's Level 4.

## Known gaps (tracked, not silently lost)

- **`gpu` and `auto` modes are functionally identical today.** Both hit the same `has_gpu()` branch in `get_providers()` (and now in `get_torch_device()`). The roadmap's 6-value backend enum (`auto/coreml/mps/cuda/tensorrt/cpu`) is coarser in practice — there's no way today to force "CoreML only, refuse CUDA" or similar. Not a bug; just not built yet.
- **`get_torch_device()`'s blind spot**: only probes CUDA/MPS. A GPU reached via DirectML/ROCm/OpenVINO (so ONNX-side `has_gpu()` is True) still resolves to `'cpu'` on the torch side — PyTorch has no generic availability check for those backends. TensorRT (named in the roadmap's enum) is an ONNX-EP concept this method can never express. Pre-existing blind spot in both call sites now routed through it, not a regression.
- **100DOH ignores the global runtime mode.** `HandObjectDetector.__init__` (vendored, third-party) always auto-picks cuda→mps→cpu with no override — the new adapter just reports whatever it picked. **Explicitly deferred to Level 4** (per a scoped decision, not an oversight): nothing in the app calls this adapter yet, so patching device selection now would be effort spent on dead code. Level 4 must decide how/whether to make it respect `RuntimeManager` before wiring it into any live pipeline — otherwise a `mode=cpu` setting would silently not apply to 100DOH once it goes live.
- **SAM3 (`backend/services/sam3_service.py`) is untouched, deliberately** — it isn't in the roadmap's adapter list, and it has its own hardened, evidence-based CUDA-only refusal from a prior fix commit (MPS was proven to produce broken output — "presence/class scoring collapses"). Out of scope for this level, not skipped by accident.

## Explicitly deferred adapters (with trigger level, not open-ended)

The roadmap names seven adapters; four are built or already existed
(`FaceDetector`, `FaceRecognizer`, the two pose paths). Three have no current
model/consumer to wrap, so building empty interfaces for them now would be
speculative scaffolding rather than "wrapping existing models":

| Adapter | Deferred to | Why that level |
|---|---|---|
| `PersonDetector` | Level 3 | Person tracking gives it a real, distinct consumer — today person detection is fused inside the pose models (YOLOX-nano / YOLOv8m-pose do person+pose jointly). |
| `ObjectDetector` | Level 6 | Industrial object classes don't exist yet. |
| `TemporalModel` | Level 10 | No temporal segmentation model exists yet; zero design consensus on MS-TCN++ vs. ASFormer vs. something else. |

Also deferred to their own levels: `precision` (Level 13), `model cache` /
`memory limits` (Level 13), `telemetry` (Levels 17-18) — all fields of the
roadmap's `InferenceRuntime` diagram with no current design or consumer.

**Shape future adapters should follow** (so Levels 3/6/10 don't each invent a
different pattern): lazy module-level or class-level singleton (`.get()` /
`reset()`) + a cheap `is_available()` that never imports the heavy runtime +
a typed dataclass return instead of a raw model-specific tuple — mirroring
`HandObjectDetectorAdapter` in `backend/services/adapters/hand_object_detector.py`.

## Naming disambiguation

The roadmap names an adapter `FaceRecognizer`. The codebase already has a
class of that *exact* name — `recognition_service.FaceRecognizer` (a legacy
alias/subclass) — which is not quite the adapter itself. `BuffaloRecognizer` /
`get_recognizer()` in the same file is what actually does the work and
satisfies the adapter role. Don't confuse the two when Level 4+ touches face
recognition.

## Files changed

- `backend/services/runtime_service.py` — added `get_torch_device()`.
- `backend/services/pose_estimator.py` — routed `_get_yolo_pose()`'s device pick through `get_runtime_manager().get_torch_device()`; removed the now-unused local `import torch`.
- `backend/video_analysis/detector.py` — routed `_resolve_device`'s `"auto"` branch through the same method; added `from ..services.runtime_service import get_runtime_manager` (an already-established `video_analysis` → `services` dependency direction, e.g. `state_machine.py` already imports `services.work_rule`).
- `backend/services/adapters/__init__.py`, `backend/services/adapters/hand_object_detector.py` — new.
- `tests/test_level1_inference_runtime.py` — new.

## Dependencies

None added.

## Tests

Full suite: **40 passed, 1 skipped** (the skip is `test_get_torch_device_consistent_with_has_gpu`, which only runs on a GPU-less machine — this machine has CoreML/MPS). No existing test modified or removed. New tests cover mode-aware `get_torch_device()`, that explicit device overrides in the offline pipeline are untouched by mode, that the `"auto"` branch actually delegates to `RuntimeManager` (not a re-implemented probe), and the 100DOH adapter's availability check + one real single-frame `detect()` call.

## Benchmark

No pipeline behavior changed for anyone using explicit device config or the
default ONNX-based pose/face path. The one behavior change (`_get_yolo_pose`
now honors `mode=cpu`) has no benchmark impact on this machine, which stays
in `auto` mode. 100DOH adapter construction + one synthetic-frame inference:
consistent with the Level 0 baseline (~0.8s on `device=mps`).

## Exit criteria — met

- [x] Existing face pipeline works (untouched; still routes through `RuntimeManager.get_providers()` as before).
- [x] Existing pose pipeline works (both ONNX RTMPose path and torch yolo-engine path, verified by tests + full suite).
- [x] 100DOH works (adapter smoke-tested; still not wired into any pipeline, so "works" = importable + callable with a typed result).
- [x] CPU fallback works (`mode='cpu'` verified to force `'cpu'` regardless of hardware, for both ONNX and the newly-routed torch call sites).
- [x] MPS works (this machine's default `auto` mode resolves to `mps`, verified by the passing suite).
- [x] NVIDIA path can be added without changing business logic (adding CUDA support to `get_torch_device()`/`get_providers()` requires no change to `pose_estimator.py`, `detector.py`, or any router — both already just ask `RuntimeManager` for a device/provider list).

**Resume point:** LEVEL 2 — shared frame pipeline & scheduler.
