# LEVEL 6 — Industrial Object Detection

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL5_STATUS.md](LEVEL5_STATUS.md)

## What this level actually did

The roadmap asks for "a pluggable YOLO-family object detector with custom
classes," listing an example industrial taxonomy (screwdriver, wrench,
drill, workpiece, raw_material, finished_part, fixture, bin, machine_part,
phone, cigarette, helmet, vest) and warning explicitly not to hardcode it —
"make the class list model/config driven."

Two things were confirmed before writing any code, both requiring a
decision from the user rather than a silent assumption:

1. **A real licensing flag.** `docs/integration-guide.md` explicitly warns
   against Ultralytics YOLO (AGPL-3.0) — already in tension with the
   pre-existing pose pipeline's own YOLOv8-pose usage (predates this
   session). **User decision: proceed with Ultralytics YOLO anyway**,
   extending the same choice already made for pose rather than
   introducing a second detector family. Flagged, not silently worked
   around.
2. **No industrial-class training data, labels, or training pipeline
   exist anywhere in this repo.** The only YOLO weights present were the
   two pose variants — no generic detect-variant checkpoint, no
   `coco.yaml`, no labeled dataset. A custom-trained detector for
   screwdriver/wrench/workpiece/etc. cannot be produced from scratch by
   this level; that needs real labeling work, out of scope for an
   architecture-level refactor pass.

Network access was confirmed available (`curl` reached
`github.com/ultralytics/assets`), so a real, small, COCO-pretrained
detect-variant checkpoint (`yolov8n.pt`, ~6MB) was downloaded to
`models/object_detector/yolov8n.pt` (gitignored like every other model
file — `*.pt` was already in `.gitignore`) and used for real smoke tests
and a real benchmark, the same rigor Level 4 applied to 100DOH.

## The honest class-taxonomy gap

Checked directly against the downloaded checkpoint's own 80 COCO classes:
only **`person`**, **`cell phone` → `phone`**, and **`scissors` →
`hand_tool`** have any reasonable match to the roadmap's example list.
Everything else the roadmap names (screwdriver, wrench, drill, workpiece,
raw_material, finished_part, fixture, bin, machine_part, cigarette,
helmet, vest) has **no COCO equivalent** and is not detectable by the
shipped default model. This is recorded here so nobody downstream assumes
the default ships with industrial-specific detection — it doesn't, and
can't, without real training data.

**What "pluggable, config/model-driven class list" means concretely**:
the model checkpoint is the actual source of truth for what can be
detected — swap `OBJECT_DETECTOR_MODEL_PATH` to a future custom-trained
checkpoint with real industrial classes and zero code changes are needed.
On top of that, `OBJECT_CLASS_MAP` (`backend/config.py`) is a config-driven
remap from the model's raw class names to the app's taxonomy — the three
honest matches above are seeded there; everything else passes through
under its raw model name unchanged rather than being silently dropped.

## What was built

- **`backend/services/adapters/object_detector.py`** (new) — `ObjectDetectorAdapter`,
  mirrors `HandObjectDetectorAdapter`'s lazy-singleton shape
  (`.get()`/`.reset()`), wraps `ultralytics.YOLO` directly (already a
  dependency via the pose pipeline). `.detect(frame) -> list[RawDetection]`
  — bbox/confidence/raw class name straight from the model, no remapping.
  `.class_names` exposes whatever the loaded checkpoint actually reports,
  never a hardcoded assumption.
- **`backend/services/object_detection_normalizer.py`** (new) —
  `normalize()` applies `OBJECT_CLASS_MAP` + an optional allowlist;
  `associate()` links each detection to the nearest worker track and/or
  open hand contact within `OBJECT_ASSOCIATION_MAX_DISTANCE` (nearest-
  bbox-center-distance, the same pattern already used by
  `activity_classifier.py`'s `match_face_to_skeleton`), both optional —
  many industrial objects won't be near anyone.
- **Runs on the full frame, once per interval, no per-worker crop or
  round-robin** — unlike Level 4/5's hand/object cycle, since an
  industrial object isn't necessarily near any worker's body bbox.
  Independent gating/interval from the hand/object cycle in both
  pipelines; either can be enabled without the other.
- **Off by default** (`OBJECT_DETECTOR_ENABLED`), mirroring
  `HAND_OBJECT_ENABLED`/`POSE_ENABLED`. Live: runs regardless of whether
  pose is enabled for that camera (it doesn't need a worker crop the way
  Level 4/5 does) — with no worker/hand association available on cameras
  with pose off, which is the correct, honest degraded behavior, not a bug.
- **Critical rule honored explicitly**: this level only exposes detections
  and associations. No call site in `activity_classifier.py`,
  `state_machine.py`, or the work-rule logic was touched — object
  detection is evidence, not a working/idle decision.
- **Live**: `CameraSource.live_object_detections` (mirrors
  `live_hand_object`). **Offline**: `object_detections.json`, written via
  the same only-when-non-empty convention as `hand_object.json`/
  `contact_events.json`.

## Benchmark

Real measurement (`yolov8n.pt`, this machine's Apple M5 Pro / MPS, full
frame, no cropping): **~0.41s** for one inference on a 1280×720 frame — the
first genuine benchmark for a generic detect-variant model in this repo
(distinct from 100DOH's Faster R-CNN numbers in `LEVEL4_STATUS.md`).
`OBJECT_DETECTOR_INTERVAL`'s default (1.0s) is a placeholder consistent
with this number, not yet tuned against real footage.

## Files changed

- `backend/services/adapters/object_detector.py` (new)
- `backend/services/object_detection_normalizer.py` (new)
- `backend/services/adapters/__init__.py` (+re-exports)
- `backend/config.py` (+`OBJECT_DETECTOR_ENABLED`, `OBJECT_DETECTOR_MODEL_PATH`, `OBJECT_DETECTOR_INTERVAL`, `OBJECT_DETECTOR_CONFIDENCE`, `OBJECT_ASSOCIATION_MAX_DISTANCE`, `OBJECT_CLASS_MAP`)
- `backend/services/camera_service.py` (+`_run_object_detector_cycle`, `live_object_detections`)
- `backend/video_analysis/config.py` (+`ObjectDetectorConfig`)
- `backend/video_analysis/pipeline.py` (+`_run_object_detector_cycle`, `_latest_hand_object_records`, accumulation + `write_all` wiring)
- `backend/video_analysis/writer.py` (+`object_detections` param)
- `tests/test_level6_object_detector.py` (new)
- `models/object_detector/yolov8n.pt` (downloaded, gitignored — not a repo file, ~6MB)
- `LEVEL6_STATUS.md` (new)

## Dependencies

None added — `ultralytics` is already a dependency (via the pose pipeline).

## Known gaps

- **No industrial-class detection without real training data** — the
  central, honest limitation of this level, documented above rather than
  glossed over.
- **AGPL-3.0 licensing tension remains unresolved** — the user chose to
  extend the existing pose-pipeline precedent rather than resolve it; this
  level doesn't create a new exposure so much as it extends an existing
  one, per that decision. Worth revisiting if the project's licensing
  posture ever changes.
- **`ObjectDetectorAdapter.get()` always uses the global
  `OBJECT_DETECTOR_MODEL_PATH` default, not a per-job `model_path`
  override** from `video_analysis/config.py`'s `ObjectDetectorConfig` —
  same pre-existing limitation `HandObjectDetectorAdapter` already has
  (Level 1/4 never solved this for its own adapter either); only matters
  if a specific job configures a different model path than the global
  default, which nothing does today.
- **Hand-bbox association uses a possibly-stale snapshot**
  (`live_hand_object`/`_latest_hand_object_records`, on their own
  independent interval) rather than a live query — an acceptable
  approximation for evidence, not a correctness requirement, same
  reasoning already applied to Level 5's hot/cold scheduling.
- No real-camera-hardware or real-footage validation — verified via unit
  tests of the normalize/associate logic plus direct manual calls to both
  pipelines' `_run_object_detector_cycle` with synthetic frames (confirmed
  no exceptions, correct gating, correct `object_detections.json`
  writing), and one real `.detect()` call for the benchmark — not against
  actual industrial objects in a real video.

## Tests

Full suite: **82 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed. New coverage: class-map remapping and
passthrough for unmapped classes; allowlist filtering; nearest-worker and
nearest-hand association including the "pick the nearest when multiple are
in range" case; "too far, stays unassociated"; and one real adapter call
with benchmark timing (skipped gracefully if the downloaded checkpoint
isn't present on a given machine).

## Exit criteria — met

- [x] Custom object detections appear in the normalized perception stream
      — `ObjectDetectionRecord`/`live_object_detections`/
      `object_detections.json`, all via a config-driven class remap, not
      a raw, undocumented model output.
- [x] Can be associated with worker tracks and hands — `associate()`,
      tested directly for both cases.

**Resume point:** LEVEL 7 — station/zone/machine context (shifting from
"what is the worker doing" to "what is the worker doing at this station").
