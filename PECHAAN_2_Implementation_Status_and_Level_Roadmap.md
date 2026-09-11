# PECHAAN 2 --- Implementation Status & Upgrade Roadmap

**Date:** 2026-09-12\
**Purpose:** Single source of truth for what is already implemented and
the level-by-level upgrade plan.

## 1. Current System --- Already Implemented

### 100DOH Hand/Object Detection

-   [x] 100DOH Full-State Detection model integrated.
-   [x] Faster R-CNN + ResNet-101 checkpoint verified.
-   [x] Hand bounding boxes.
-   [x] Left/right hand output.
-   [x] Hand contact state output.
-   [x] Object bounding boxes.
-   [x] Hand-object relationship output.
-   [x] Hand/object visualization.
-   [x] Fixed incorrect detector return value so hands and objects are
    returned separately.

### Apple Silicon / MPS

-   [x] Apple Silicon detected.
-   [x] PyTorch MPS availability verified.
-   [x] Native detector device selection: CUDA → MPS → CPU.
-   [x] 4K frame inference on MPS.
-   [x] Full video inference on MPS.

### Offline 100DOH Video Proof of Concept

-   [x] MP4 opened with OpenCV.
-   [x] Frames processed sequentially rather than loading the whole
    video into RAM.
-   [x] 100-frame test completed.
-   [x] Full test video processed.
-   [x] Annotated MP4 generated.
-   [x] Output verified with ffprobe and OpenCV.
-   [x] Current measured performance: about 3.69 FPS on the tested 4K
    video.

### Existing PECHAAN Application

-   [x] FastAPI backend.
-   [x] React/Vite/Tailwind frontend.
-   [x] SQLite + WAL persistence.
-   [x] RTSP/USB/local-video camera ingestion.
-   [x] Bounded frame queues with stale-frame eviction.
-   [x] Face detection/recognition with InsightFace buffalo_sc.
-   [x] Local face embedding cache and matching.
-   [x] Existing live face tracking using optical-flow/centroid
    association.
-   [x] Live pose pipeline using YOLOX-nano + RTMPose-m.
-   [x] Existing activity/posture classifier and work/idle heuristic.
-   [x] Existing smoking/gesture heuristic.
-   [x] Existing offline YOLOv8m-pose + ByteTrack pipeline.
-   [x] Existing video-analysis job system and annotated-video
    generation.
-   [x] Existing attendance, reports, workers, premises, settings, logs
    and admin functionality.
-   [x] Existing live-feed MJPEG streaming.
-   [x] Existing REST polling for telemetry.
-   [x] Existing manual activity override workflow.

## 2. Important Current Gaps

-   [ ] Stable hand IDs and object IDs in the 100DOH pipeline.
-   [ ] Persistent hand/object trajectories.
-   [ ] Temporal contact events with start/end/duration/history.
-   [ ] Industrial object classes beyond the current 100DOH output.
-   [ ] Strong worker ↔ hand ↔ object association.
-   [ ] Station/zone-first reasoning.
-   [ ] Machine/workpiece context.
-   [ ] Robust working/waiting/idle/absent/unknown temporal
    segmentation.
-   [ ] Learned temporal action segmentation.
-   [ ] Appearance Re-ID for identity continuity when faces are
    unavailable.
-   [ ] Camera homography/floor-plane calibration and handoff logic.
-   [ ] Shared multi-camera inference scheduler.
-   [ ] Feature caching between perception and temporal models.
-   [ ] Hardware-specific optimized inference backends.
-   [ ] Intelligent frame-rate scheduling per pipeline.
-   [ ] GPU/CPU memory optimization and model residency management.
-   [ ] Unified observability for inference latency, queue depth and
    per-model FPS.
-   [ ] Full integration of 100DOH intelligence into PECHAAN
    UI/API/database.
-   [ ] Dedicated contact/object/activity timelines.
-   [ ] Unified export of intelligence events and metrics.
-   [ ] System Information page explaining actual hardware and
    processing pipeline.

## 3. Target Architecture

``` text
Cameras / Uploaded Video
        ↓
Hardware-aware Decode
        ↓
Shared Frame Buffer
        ↓
Person / Object / Hand / Face Perception
        ↓
Tracking + Worker Association
        ↓
Pose + Hand/Object Contact
        ↓
Station / Zone / Machine / Workpiece Context
        ↓
Feature Cache
        ↓
Temporal State / Action Segmentation
        ↓
Temporal Smoothing + Hysteresis
        ↓
value_added / necessary_nva / waiting / idle / absent / unknown
        ↓
Events + Intervals + Analytics
        ↓
FastAPI API / WebSocket Telemetry
        ↓
React PECHAAN UI
```

### Hardware strategy

**Apple M5 Pro** - Core ML / MPS where supported. - CPU fallback. -
Avoid assuming every model is Core ML compatible. - Prefer one shared
model instance per pipeline rather than one copy per camera. - Keep Mac
support fully functional without NVIDIA-specific dependencies.

**RTX 5080** - TensorRT FP16 as the primary optimized path where
supported. - CUDA/ONNX Runtime fallback. - CPU fallback for unsupported
operations. - Later, evaluate hardware video decode / GStreamer or
DeepStream only after the functional architecture is stable.

**Critical rule:** application logic, API contracts, feature schemas,
database schema, UI and model interfaces must remain hardware-agnostic.

# 4. Level-by-Level Implementation Plan

## LEVEL 0 --- Baseline Freeze & Safety

### Goal

Create a safe checkpoint before changing the architecture.

### Work

-   Create a git branch/tag for the current working state.
-   Record current dependency versions.
-   Record current model files and hashes.
-   Record current benchmark:
    -   input resolution
    -   source FPS
    -   processed FPS
    -   latency/frame
    -   CPU
    -   RAM
    -   GPU/MPS utilization if available
-   Create automated smoke tests for:
    -   backend startup
    -   frontend build
    -   camera service initialization
    -   face engine initialization
    -   pose engine initialization
    -   100DOH detector import/load
    -   single-frame 100DOH inference
    -   existing offline video pipeline.
-   Do not remove any existing feature.

### Exit criteria

The existing application starts and the current 100DOH test still
passes.

### Resume point

If Claude stops here, resume with **LEVEL 1** after verifying the
baseline.

------------------------------------------------------------------------

## LEVEL 1 --- Introduce a Hardware-Agnostic Inference Layer

### Goal

Stop models from directly deciding hardware/device behavior.

### Build

Create a central runtime abstraction:

``` text
InferenceRuntime
 ├── backend: auto/coreml/mps/cuda/tensorrt/cpu
 ├── device
 ├── precision
 ├── model cache
 ├── memory limits
 └── telemetry
```

Create model adapters:

``` text
PersonDetector
ObjectDetector
PoseEstimator
FaceDetector
FaceRecognizer
HandObjectDetector
TemporalModel
```

Each adapter exposes a stable interface independent of backend.

### Important

Do not rewrite all models at once. Wrap existing models first.

### Exit criteria

-   Existing face pipeline works.
-   Existing pose pipeline works.
-   100DOH works.
-   CPU fallback works.
-   MPS works.
-   NVIDIA path can be added without changing business logic.

------------------------------------------------------------------------

## LEVEL 2 --- Shared Frame Pipeline & Scheduler

### Goal

Replace duplicated per-camera processing with a shared pipeline
architecture.

### Build

``` text
CameraCapture
      ↓
LatestFrameBuffer
      ↓
Scheduler
      ├── Display stream
      ├── Person/Tracking
      ├── Face
      ├── Pose
      ├── Object/100DOH
      └── Temporal
```

Use bounded queues and latest-frame semantics.

Introduce per-camera/per-stage scheduling:

``` text
capture_fps
display_fps
detection_fps
pose_fps
face_fps
object_fps
temporal_fps
```

Do not force every model to run on every frame.

### Exit criteria

Existing live cameras remain functional, UI remains functional, and no
stage can create an unbounded queue.

------------------------------------------------------------------------

## LEVEL 3 --- Robust Person Tracking & Worker Association

### Goal

Make person identity persistent independently of individual inference
frames.

### Build

-   Replace/augment fragile optical-flow identity tracking with a proper
    person tracker.
-   Start with ByteTrack.
-   Keep face recognition as an identity source, not the tracker itself.
-   Maintain:
    -   `camera_id`
    -   `track_id`
    -   bbox
    -   confidence
    -   timestamp
    -   velocity
    -   last_seen
    -   identity confidence.
-   Add track lifecycle states:
    -   NEW
    -   ACTIVE
    -   OCCLUDED
    -   LOST
    -   CLOSED.
-   Add appearance Re-ID as an optional second-stage identity continuity
    mechanism.
-   Face recognition remains available for high-confidence identity
    confirmation.

### Exit criteria

A worker can remain associated with the same person track across
multiple frames even when face recognition temporarily fails.

------------------------------------------------------------------------

## LEVEL 4 --- Integrate 100DOH as a First-Class Perception Module

### Goal

Move 100DOH from a standalone demo into the PECHAAN pipeline.

### Build

For each selected worker crop: - Run 100DOH at a configurable rate. -
Convert raw output into normalized records: - hand_id_local - side -
bbox - confidence - contact_state - object bbox - object confidence -
relative worker track ID - timestamp. - Do not store raw model tensors
in the database. - Store normalized events/features.

### Contact states

Preserve the existing 100DOH semantics:

``` text
N = no contact
S = self contact
O = other-person contact
P = portable object contact
F = fixed/stationary object contact
```

### Exit criteria

Live and offline pipelines can consume normalized 100DOH output without
needing to know the original model implementation.

------------------------------------------------------------------------

## LEVEL 5 --- Temporal Hand/Object Tracking & Contact Events

### Goal

Turn frame-level 100DOH predictions into reliable interactions.

### Build

Implement temporal association for hands and objects.

Create events:

``` text
CONTACT_STARTED
CONTACT_CONTINUED
CONTACT_ENDED
OBJECT_ACQUIRED
OBJECT_RELEASED
OBJECT_INTERACTION
```

Every event should contain:

``` text
event_id
camera_id
worker_track_id
hand_id
object_id
event_type
start_ts
end_ts
duration
confidence
contact_state
source
```

Use hysteresis and debounce so contact does not flicker.

### Exit criteria

A 2-second interaction appears as one contact interval, not hundreds of
individual frame records.

------------------------------------------------------------------------

## LEVEL 6 --- Industrial Object Detection

### Goal

Add factory-specific objects that 100DOH does not provide reliably.

### Build

Create a pluggable YOLO-family object detector with custom classes.

Initial class taxonomy should be configurable, for example:

``` text
person
hand_tool
screwdriver
wrench
drill
workpiece
raw_material
finished_part
fixture
bin
machine_part
phone
cigarette
helmet
vest
```

Do not hardcode these as final classes. Make the class list model/config
driven.

### Critical rule

Object detection is evidence, not the final working/idle decision.

### Exit criteria

Custom object detections appear in the normalized perception stream and
can be associated with worker tracks and hands.

------------------------------------------------------------------------

## LEVEL 7 --- Station / Zone / Machine Context

### Goal

Shift intelligence from only "what the person is doing" to "what the
worker is doing at the station."

### Build

Add:

``` text
Station
Zone
Machine
Workpiece
Material
```

For every station: - polygon/ROI - camera association - expected
activities - machine state source if available - workpiece zones -
allowed worker occupancy - optional cycle definition.

For every worker: - current station - station dwell time - distance to
station - worker presence - nearby workpiece - nearby tool - machine
context.

### Exit criteria

The system can answer:

> Worker 17 is at Station A, has a hand in contact with a workpiece, and
> the machine is active.

------------------------------------------------------------------------

## LEVEL 8 --- Feature Fusion Layer

### Goal

Create a stable temporal feature vector instead of feeding raw
detections directly into business rules.

Example:

``` text
person_presence
station_occupancy
pose_state
body_motion
hand_motion
hand_object_contact
object_presence
tool_presence
workpiece_presence
machine_state
distance_to_station
distance_hand_to_object
cycle_phase
worker_track_confidence
identity_confidence
```

Every feature gets: - timestamp - confidence - source - freshness.

### Exit criteria

Temporal intelligence can operate from cached features without rerunning
expensive perception models.

------------------------------------------------------------------------

## LEVEL 9 --- Factory Activity State Engine

### Goal

Replace binary "moving/not moving" logic with the factory-state
taxonomy.

Primary states:

``` text
VALUE_ADDED
NECESSARY_NVA
WAITING
IDLE
ABSENT
UNKNOWN
```

Use evidence hierarchy:

``` text
Station context
    +
Worker presence
    +
Machine state
    +
Workpiece/material
    +
Hand-object interaction
    +
Pose/motion
    +
Temporal context
```

### Important behavior

-   Still + holding/working object ≠ idle.
-   Still + machine cycle active ≠ idle.
-   Moving around station may still be necessary NVA.
-   Worker waiting for machine/material ≠ idle.
-   Insufficient evidence = UNKNOWN.

### Exit criteria

The engine outputs one state per worker/station interval with confidence
and evidence.

------------------------------------------------------------------------

## LEVEL 10 --- Temporal Segmentation & Smoothing

### Goal

Make activity states temporally stable.

### Build

Start with deterministic smoothing/state machine.

Then introduce a temporal model such as: - MS-TCN++ - ASFormer - later
an online/streaming temporal segmentation model.

Use the temporal model over cached features rather than raw 4K frames.

Implement: - minimum segment duration - grace period - hysteresis -
confidence thresholds - unknown state - transition rules.

### Exit criteria

No high-frequency state flickering and meaningful continuous activity
intervals are produced.

------------------------------------------------------------------------

## LEVEL 11 --- Analytics & Productivity Layer

### Goal

Turn intervals into operational metrics.

Calculate: - value-added time - necessary-NVA time - waiting time - idle
time - absent time - unknown/coverage time - station utilization -
worker activity distribution - cycle duration - bottleneck candidates -
interaction counts - tool/workpiece interaction duration.

Do not calculate productivity from raw frame counts.

### Exit criteria

All metrics are derived from timestamped intervals and can be reproduced
from stored events.

------------------------------------------------------------------------

## LEVEL 12 --- Multi-Camera Spatial Intelligence

### Goal

Enable worker continuity across cameras without relying exclusively on
faces.

### Build

-   camera calibration metadata
-   floor-plane homography
-   common coordinate system
-   camera zones
-   overlap definitions
-   handoff rules
-   appearance Re-ID.
-   face recognition as optional identity confirmation.

### Exit criteria

A worker moving between overlapping cameras can maintain a consistent
global worker association when evidence is sufficient.

------------------------------------------------------------------------

## LEVEL 13 --- Performance & Hardware Optimization

### Goal

Exploit both target machines without creating two different
applications.

### Mac path

-   MPS/Core ML where supported.
-   CPU fallback.
-   Avoid unsupported Core ML operators.
-   Shared model residency.
-   Low-copy frame flow.
-   Configurable stage FPS.

### RTX 5080 path

-   TensorRT FP16 where stable.
-   ONNX Runtime CUDA fallback.
-   CPU fallback.
-   Batch compatible inference where beneficial.
-   GPU memory monitoring.
-   Later evaluate NVDEC/GStreamer/DeepStream.

### Scheduler

Implement resource-aware scheduling:

``` text
CORE:
  person detection
  tracking

IMPORTANT:
  pose
  object/100DOH

OPTIONAL:
  face recognition
  temporal model
  high-resolution analytics

BACKGROUND:
  historical analysis
  exports
```

### Exit criteria

Performance is benchmarked separately on Mac and NVIDIA hardware. No
feature is silently disabled because of hardware differences;
unsupported acceleration falls back safely.

------------------------------------------------------------------------

## LEVEL 14 --- Backend/API/Database Integration

### Goal

Make intelligence a native PECHAAN backend feature.

Add normalized API resources for: - workers - tracks - detections -
contacts - objects - stations - activity intervals - state transitions -
analytics - model/runtime telemetry.

Prefer event/interval storage over one database row per frame.

Add indexes for: - timestamp - camera_id - worker_id - station_id -
event_type.

Keep SQLite initially if benchmarks remain acceptable; do not introduce
another database only for architectural fashion.

### Exit criteria

Restarting the backend does not destroy active configuration or
historical intelligence records.

------------------------------------------------------------------------

## LEVEL 15 --- Real-Time UI Integration

### Goal

Expose the new intelligence without breaking existing PECHAAN workflows.

### Live Feed

Add optional overlays: - worker track - identity - pose - hand -
object - contact - station - activity state - confidence.

Allow overlays to be individually toggled.

### Activity Dashboard

Show: - active workers - value-added - necessary NVA - waiting - idle -
absent - unknown - station utilization - current events.

### Video Analysis

Add: - processing stage - progress - worker tracks - hand/object
events - activity intervals - timeline - event bookmarks - annotated
video - export.

### Exit criteria

Existing navigation and attendance features continue to work.

------------------------------------------------------------------------

## LEVEL 16 --- Settings & Runtime Controls

### Goal

Make the architecture controllable from PECHAAN Settings.

Add settings for:

### Compute

-   Auto
-   CPU
-   Apple MPS/Core ML
-   NVIDIA CUDA
-   NVIDIA TensorRT
-   Precision
-   GPU memory budget
-   max concurrent inference
-   worker count.

### Pipeline

-   Person detection
-   Tracking
-   Face recognition
-   Pose
-   100DOH
-   Industrial object detection
-   Station intelligence
-   Temporal segmentation
-   Activity analytics
-   Safety analytics.

### Sampling

-   capture FPS
-   detection FPS
-   pose FPS
-   object FPS
-   face FPS
-   temporal FPS.

### Intelligence

-   idle threshold
-   minimum segment duration
-   grace periods
-   confidence thresholds
-   unknown threshold.

Every setting must have: 1. UI control. 2. Backend configuration. 3.
Persistence. 4. Runtime effect. 5. Clear indication if restart is
required.

### Exit criteria

Settings actually change runtime behavior; no decorative toggles.

------------------------------------------------------------------------

## LEVEL 17 --- System Information / Explainability Page

### Goal

Make the system transparent to operators and developers.

Show:

### Hardware

-   CPU
-   GPU
-   RAM
-   VRAM/unified memory
-   OS
-   architecture.

### Runtime

-   active backend
-   precision
-   active models
-   model versions
-   model memory.

### Cameras

-   connected cameras
-   source FPS
-   effective processing FPS
-   dropped frames
-   queue depth.

### Pipeline

``` text
Frame captured
→ decode
→ buffer
→ tracking
→ face
→ pose
→ hand/object
→ feature fusion
→ temporal model
→ smoothing
→ state
→ analytics
→ database
→ UI
```

### Per-model telemetry

-   FPS
-   latency
-   queue wait
-   execution device
-   utilization
-   errors.

### Exit criteria

The Info page describes the actual runtime state, not hardcoded
marketing text.

------------------------------------------------------------------------

## LEVEL 18 --- Observability, Testing & Production Hardening

### Goal

Make the system safe to operate continuously.

Add: - structured logs - model load diagnostics - frame-drop metrics -
queue saturation metrics - inference latency metrics - memory leak
detection - camera reconnect metrics - event audit trail - health
endpoints.

Testing: - unit tests - model adapter tests - frame-pipeline tests -
tracker tests - temporal state tests - API tests - frontend build
tests - regression video tests - hardware smoke tests.

### Exit criteria

A known reference video produces stable regression metrics after code
changes.

------------------------------------------------------------------------

## LEVEL 19 --- Final Optimization / Optional Advanced Upgrade

Only after Levels 1--18 are stable:

-   hardware video decode
-   GStreamer / DeepStream on NVIDIA
-   WebRTC instead of MJPEG if operationally justified
-   WebSockets/SSE instead of polling
-   ANN face index if roster size requires it
-   process sharding
-   Redis/ZeroMQ/message bus if scale requires it
-   distributed inference workers
-   advanced learned hand-object contact model
-   online temporal action segmentation.

These are **not prerequisites** for the first production-grade
intelligence version.

# 5. Non-Negotiable Engineering Rules

1.  Every level must leave the application runnable.
2.  Never perform a giant rewrite across multiple levels.
3.  Never delete a working feature to make a new model work.
4.  Preserve backward compatibility for existing APIs unless a migration
    is explicitly implemented.
5.  Never hardcode hardware-specific behavior into business logic.
6.  Never run every model on every frame by default.
7.  Never store raw tensors in SQLite.
8.  Prefer intervals/events/features over per-frame database rows.
9.  Every expensive stage must expose FPS and latency.
10. Every queue must be bounded.
11. Every optional model must fail gracefully.
12. `UNKNOWN` is a valid intelligence state.
13. Face recognition must not be the only mechanism for worker
    continuity.
14. Object detection must not directly equal "working."
15. Pose/motion must not directly equal "idle."
16. Do not claim a performance improvement without benchmarking it.
17. Do not introduce a new dependency without explaining why it is
    necessary.
18. Do not replace a current model merely because a newer model exists;
    benchmark first.
19. Do not modify the UI architecture unnecessarily.
20. At the end of every level, run regression tests and report exactly
    what passed.

# 6. Required Claude Working Protocol

At the beginning of every level Claude must:

1.  Inspect the current repository state.
2.  Read the previous implementation/status file.
3.  Identify what the previous level actually completed.
4.  Make only the current level's changes.
5.  Run tests.
6.  Run at least one real inference smoke test where relevant.
7.  Check frontend/backend startup where relevant.
8.  Record changed files.
9.  Record new dependencies.
10. Record benchmark results.
11. Update the implementation status file.
12. Commit the level if the repository uses git.

At the end of every level output:

``` text
LEVEL: X
STATUS: COMPLETE / BLOCKED

IMPLEMENTED:
- ...

FILES CHANGED:
- ...

DEPENDENCIES:
- ...

TESTS:
- PASS/FAIL ...

BENCHMARK:
- ...

KNOWN ISSUES:
- ...

NEXT LEVEL:
- ...
```

# 7. Definition of Final Success

The finished PECHAAN 2 system should be able to process multiple factory
cameras and uploaded video while combining:

``` text
Person
+ Track
+ Face/Identity (optional evidence)
+ Pose
+ Hands
+ Objects
+ Hand-object contact
+ Station
+ Workpiece
+ Machine
+ Motion
+ Temporal context
```

to produce stable:

``` text
VALUE_ADDED
NECESSARY_NVA
WAITING
IDLE
ABSENT
UNKNOWN
```

intervals and events.

The system must run on both:

``` text
Apple M5 Pro Mac
        +
RTX 5080 / Ryzen 9 9950X workstation
```

with the same application architecture and hardware-specific
acceleration selected by the runtime layer.

# 8. Current Baseline Reference

The existing audit confirms that the project already has a functioning
PECHAAN application, while the separate 100DOH proof of concept has
successfully processed the real 4K test video on Apple MPS. The 100DOH
path is therefore an existing capability to integrate, not a
model-installation task to repeat.

Current measured 100DOH test performance: - 3840×2160 input - \~31.92
FPS source - 1536 readable frames processed - \~416.5 seconds - \~3.69
FPS average - annotated MP4 successfully generated and verified.

The six-frame difference between the reported source count and generated
output must remain documented as a source/readability issue unless later
investigation proves otherwise.
