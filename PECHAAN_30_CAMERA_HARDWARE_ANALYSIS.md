# PECHAAN — 30-Camera AI Workload & Hardware Capacity Analysis

**Scope of this document:** a code-level inspection of the PECHAAN live-camera pipeline
(`backend/services/camera_service.py`, `pose_estimator.py`, `detection_service.py`,
`face_engine.py`, `recognition_service.py`, `activity_classifier.py`, `work_rule.py`,
`runtime_service.py`, `config.py`) plus the offline module (`backend/video_analysis/*`)
and dependency manifests (`requirements.txt`, `requirements-sam3.txt`), to determine
real hardware requirements for **30 simultaneous RTSP/IP cameras**.

Every claim below is tagged:
- **CONFIRMED FROM CODE** — read directly in the repository, cited by file/line.
- **CALCULATED** — arithmetic derived from confirmed code values.
- **ESTIMATED** — reasoned from model size/architecture class, not measured.
- **REQUIRES BENCHMARK** — cannot be known without running it on real hardware.

No number in this document is invented; where the code doesn't say, it says so.

---

## 1. Executive Summary

PECHAAN's live pipeline is a **single Python process**, one background thread per
camera, using **ONNX Runtime + PyTorch/Ultralytics** models with **no GPU video
decoding, no batching, no TensorRT, and a hard-coded global cap of 2 concurrent
"heavy" pose inferences for the entire process, regardless of camera count**
(`POSE_GLOBAL_MAX_INFLIGHT = 2`, `backend/config.py:131`). Face detection/recognition
has no such cap and runs one async thread per camera against a **single shared**
ONNX session.

This means: **the architecture, not the RTX 5080, is the first thing that will limit
30-camera scaling.** The GPU is lightly loaded (face pack is the tiny `buffalo_sc`;
pose runs on CPU-pinned YOLOX + a moderate RTMPose-m, throttled to 2-at-a-time); the
real risk is **CPU thread contention, single-process GIL overhead, and the pose
semaphore** starving cameras of pose/activity updates well before GPU or VRAM become
tight.

**Bottom line up front:**
- **RTX 5080 16GB: YES, comfortably** — this workload does not come close to
  saturating a 5080's compute or VRAM at the resolutions/models the code actually uses.
- **Ryzen 9 9950X: YES, likely sufficient, with CPU as the more probable ceiling**
  than the GPU, because RTSP decode, face-detector YOLOX (CPU-pinned), JPEG
  encode/decode, and Python/OpenCV overhead all live on the CPU across 30 threads.
- **The single biggest code-level ceiling is `POSE_GLOBAL_MAX_INFLIGHT=2`**: at 30
  cameras, per-camera pose/activity updates will be far slower than the configured
  0.15–0.30s interval suggests, because only 2 cameras can run pose inference at any
  instant, system-wide. This is a software fix (raise the constant, or shard pose
  across processes/GPU batching), not a hardware one — see §17.
- Live video is **not continuously recorded to disk** in this pipeline (CONFIRMED —
  see §13). Storage load is metadata (SQLite) + small JPEG snapshots, not 24/7 NVR
  footage, which materially changes the storage answer versus a typical CCTV DVR.

---

## 2. PECHAAN Live-Camera Architecture (as implemented)

```
IP/RTSP Camera (H.264/H.265 stream)
   │
   ▼
cv2.VideoCapture(url, cv2.CAP_FFMPEG)         [CPU decode via FFmpeg, TCP transport]
   │  (backend/services/camera_service.py:720-759, "_open_capture")
   ▼
_FrameReader thread (1 per camera)             [drains buffer, keeps only newest frame]
   │  (camera_service.py:647-718)
   ▼
CameraSource._loop() thread (1 per camera)     [main per-camera orchestration]
   │  (camera_service.py:1359 onward)
   ├──▶ AsyncDetector thread (1 per camera)     [face detect + recognize, every frame,
   │     (camera_service.py:985-1141)            newest-frame-wins, NOT interval-gated]
   │        └─ SCRFD det_500m  (shared ONNX session, buffalo_sc)
   │        └─ ArcFace w600k_mbf (shared ONNX session, buffalo_sc)
   │
   ├──▶ _FaceTracker (in-thread, pure Python/OpenCV optical flow)  [box smoothing]
   │
   ├──▶ PoseEstimator thread (1 per camera, only if pose toggle ON)
   │     (pose_estimator.py:262-328)             [interval-gated: 0.15s local / 0.30s
   │        └─ YOLOX-nano detector (CPU-pinned)   RTSP; GLOBAL semaphore = 2 concurrent
   │        └─ RTMPose-m keypoints (GPU if avail) across ALL cameras — pose_estimator.py:28]
   │
   ├──▶ ActivityManager.update() (in-thread, pure numpy/Python — no model)
   │     (activity_classifier.py) → posture + work_rule.py verdict (shared w/ offline engine)
   │
   ├──▶ cv2 drawing (skeleton, boxes, HUD text) — CPU, per frame
   ├──▶ cv2.imencode JPEG (quality 82) — CPU, per frame, published to MJPEG deque
   │
   ├──▶ (debounced) DetectionLog → queue → 1 shared log-writer thread → SQLite (WAL)
   └──▶ (every ~30s per identified person, if enabled) activity snapshot JPEG → disk
```

**Per-camera thread count:** capture reader (1) + main loop (1) + async face
detector (1) + pose worker (1, if enabled) = **up to 4 threads/camera**. At 30
cameras that is **~120 threads** in one process, plus 1 shared log-writer thread —
all CONFIRMED FROM CODE (no multiprocessing anywhere in `backend/` — verified: no
`multiprocessing`/`ProcessPoolExecutor` import exists in the codebase).

### Stage-by-stage table

| Stage | CPU/GPU | Model | Input res. | Frequency | Concurrency | Category |
|---|---|---|---|---|---|---|
| RTSP decode | CPU (FFmpeg via OpenCV) | — | source (e.g. 1080p) | every frame the camera sends | 1 thread/camera | **A** continuous |
| Frame drain/buffer | CPU | — | — | every frame | 1 thread/camera | **A** continuous |
| Face detection (SCRFD) | CPU or GPU (shared session) | `det_500m.onnx` (buffalo_sc) | `DET_SIZE`=960×960 (config.py:35-40) | every decoded frame, as fast as inference completes (not FPS-throttled) | 1 async thread/camera, shared model | **A** continuous while camera runs |
| Face recognition (ArcFace) | CPU or GPU (shared session) | `w600k_mbf.onnx` | 112×112 aligned crop | only for faces that pass the ≥26px / ≥0.5 conf filter | same thread, per detected face | **B** per detected person |
| Person detector for pose (YOLOX-nano) | **CPU only (hard-pinned)** — `pose_estimator.py:186` | `yolox_nano.onnx` | 416×416 (downscaled from `POSE_DOWNSCALE_LONGSIDE`=960) | every `interval` (0.15s local / 0.30s RTSP) **if** pose toggle is on | 1 thread/camera, gated by global semaphore=2 | **C** periodic, toggle-gated |
| Pose keypoints (RTMPose-m) | GPU if available, else CPU | `rtmpose_m.onnx` | 192×256 per person crop | same cadence as above, **per person**, capped at `POSE_MAX_PERSONS`=4/frame | same thread | **C** periodic + **B** per person (capped) |
| Activity/posture classification | CPU (pure numpy) | none (rule-based, shared `work_rule.py`) | — | once per pose result | in-thread | **C** periodic (follows pose cadence) |
| Overlay rendering + JPEG encode | CPU (OpenCV) | — | camera resolution | every decoded frame | 1 thread/camera | **A** continuous |
| Detection logging | CPU | — | — | debounced 10s/person/camera (camera_service.py:61) | 1 shared thread | **D** event-triggered |
| Activity snapshot save | CPU (disk I/O) | — | resized, `ACTIVITY_SNAPSHOT_MAX_WIDTH` | every ~30s per identified person (config.py:137), or on state transition | in-thread | **C/D** periodic + event |
| SAM3 concept search | GPU (CUDA-only) | SAM 3 (Meta) | user-selected image | only when a user runs a concept search | on-demand, single image | **E** user-triggered, not part of the live loop |
| Offline Video Analysis (YOLOv8-pose+ByteTrack) | GPU/CPU per config | `yolov8m-pose.pt` (or `n` fallback) | 960 GPU / 640 CPU | only when a user uploads a video, capped at `max_concurrent_jobs=1` (video_analysis/config.py:100) | 1 job at a time by default | **E** user-triggered, separate from live cameras |

---

## 3. Every AI/ML Model in PECHAAN

| Model | Framework | File/Source | Params | Input Resolution | Precision | GPU/CPU | Frequency | Per Camera? | Notes |
|---|---|---|---:|---:|---|---|---|---|---|
| SCRFD `det_500m` (face detector) | ONNX Runtime (InsightFace) | `buffalo_sc/det_500m.onnx` (2.5 MB) | ~0.5M (name-implied; not verified from graph) | 960×960 (`DET_SIZE`, config.py:35-40) | FP32 (no explicit FP16 cast in code) | GPU if CUDA EP loads, else CPU | every camera frame, unthrottled | Yes — but one **shared** session across all cameras | Default face pack (`FACE_MODEL_PACK=buffalo_sc`) |
| ArcFace `w600k_mbf` (face recognizer) | ONNX Runtime (InsightFace) | `buffalo_sc/w600k_mbf.onnx` (14 MB) | MobileFaceNet-class — UNKNOWN exact param count from code | 112×112 | FP32 | GPU if CUDA EP loads, else CPU | per detected face passing filters | Yes — shared session | Produces 512-d embedding (`l2_normalize`, face_engine.py:254) |
| Alternative face pack `buffalo_l` (`det_10g` + `w600k_r50`) | ONNX Runtime | `buffalo_l/*.onnx` (16 MB + 166 MB) | UNKNOWN — requires runtime verification | 960×960 / 112×112 | FP32 | GPU/CPU | only if `FACE_MODEL_PACK` env is switched | Present on disk but **not the default** — CONFIRMED default is `buffalo_sc` (config.py:28) |
| YOLOX-nano (person detector for pose) | ONNX Runtime | `models/pose/yolox_nano.onnx` (3.7 MB) | ~0.9M (nano-class; not verified from graph) | 416×416 | FP32 | **CPU only, hard-pinned** (pose_estimator.py:186, CoreML/dynamic-shape workaround note applies to face detector; YOLOX is pinned for a similar reason) | every pose-interval tick, if pose enabled | Yes — shared weights, per-camera thread | End-to-end NMS baked into the ONNX graph (`decode_yolox`) |
| RTMPose-m (pose keypoints) | ONNX Runtime | `models/pose/rtmpose_m.onnx` (54 MB) | ~13.5M ("-m" mid-size RTMPose class; not verified from graph) | 192×256 per-person crop | FP32 | GPU if CUDA EP loads, else CPU | same cadence as YOLOX, per person (≤4/frame) | Yes — shared weights | Default pose engine (`POSE_ENGINE_DEFAULT='rtmpose'`) |
| YOLOv8-m Pose (alt. live engine) | PyTorch/Ultralytics | `models/yolov8m-pose.pt` (51 MB) | ~26M (Ultralytics-published nominal for YOLOv8m-pose; not re-verified here) | 640 (pose_estimator.py:418, `imgsz=640` fixed for the live alt-engine) | FP32/FP16 depending on device | GPU if CUDA, else CPU | selectable alt. to RTMPose via Settings | Only active if admin switches `POSE_ENGINE=yolov8m` |
| YOLOv8-n Pose (alt. light engine) | PyTorch/Ultralytics | `models/yolov8n-pose.pt` (6.5 MB) | ~3.3M (Ultralytics-published nominal) | 640 | FP32/FP16 | GPU/CPU | selectable alt. | Lightest live pose option |
| YOLOv8-m Pose (offline Video Analysis) | PyTorch/Ultralytics | `models/yolov8m-pose.pt` | ~26M | 960 GPU / 640 CPU (`imgsz`/`imgsz_cpu`, video_analysis/config.py:14-15) | FP16 on CUDA (`model.model.half()`, detector.py:54) | GPU preferred, CPU fallback | only during an uploaded-video job | This is a **separate** pipeline from the 30 live cameras |
| ByteTrack (tracker) | Ultralytics built-in (`bytetrack.yaml`) | bundled with Ultralytics | N/A (algorithmic, not a learned model) | N/A | N/A | CPU | every analysed frame, offline pipeline only | Not used by the live-camera pipeline (which uses a custom `_FaceTracker` for faces and per-frame pose, no persistent ID tracker for pose) |
| SAM 3 (Meta, concept search) | PyTorch | `third_party/sam3` (external, HF weights) | UNKNOWN — not vendored in this repo, pulled from Hugging Face at setup time | user image, arbitrary | UNKNOWN — requires runtime verification | **CUDA-only**, refuses to run otherwise unless `SAM3_ALLOW_NON_CUDA=1` (README + sam3_service.py) | on-demand, single image per call (`segment()`, sam3_service.py:357) | No — global, on-demand feature | Not part of the continuous 30-camera workload at all |
| OpenCV Lucas-Kanade optical flow | OpenCV (classical CV, not a learned model) | built into OpenCV | N/A | face-box-sized ROI | N/A | CPU | when a face detection result is stale (glide boxes) | Per camera | Cheap classical CV, listed for completeness |

**Where the code doesn't say:** exact parameter counts for the ONNX graphs, and SAM 3's
architecture size, are **UNKNOWN — requires runtime verification** (e.g.
`onnx.load(...).graph` inspection or `netron`), since the repo doesn't print them and I
did not execute the models.

---

## 4. Per-Camera Compute — Frequency Reality Check

**Do NOT assume 30 cameras × camera FPS = 30× inference FPS.** The code decouples
display/decode rate from AI inference rate in two independent ways:

1. **Face detection/recognition is NOT interval-throttled by a sleep/timer.** The
   `AsyncDetector` thread (camera_service.py:1031-1070) loops `pop → detect → recognize
   → publish`, continuously, with `deque(maxlen=1)` newest-frame-wins semantics. Its
   *effective* rate is however fast SCRFD+ArcFace can run on the shared session — this
   is **REQUIRES BENCHMARK**, not a config constant. In practice this means face
   inference throughput is whatever the CPU/GPU can sustain, shared and time-sliced
   across all 30 camera threads calling into the *same* ONNX session concurrently.

2. **Pose/activity IS interval-throttled, both per-camera and globally:**
   - Per camera: `POSE_INTERVAL=0.15s` (USB/local) or `POSE_INTERVAL_NETWORK=0.30s`
     (RTSP) — config.py:111,129. All 30 cameras here are RTSP, so **0.30s/tick = ~3.33
     Hz ceiling per camera, if nothing else limited it.**
   - Globally: `POSE_GLOBAL_MAX_INFLIGHT=2` (config.py:131) — a `threading.Semaphore(2)`
     (pose_estimator.py:28) that every camera's pose worker must acquire before running
     YOLOX+RTMPose. **Only 2 cameras in the entire process can be doing pose inference
     at the same instant, no matter how many cameras exist.**

### CALCULATED: pose/activity throughput ceiling at 30 cameras

If one pose+activity cycle (YOLOX-nano detect + up to 4× RTMPose-m keypoint passes)
takes `T` seconds end-to-end (REQUIRES BENCHMARK for the real value — reasonable
CPU-YOLOX + GPU-RTMPose estimate is **ESTIMATED 15–40 ms** per cycle on a Ryzen
9950X + RTX 5080, but this is not measured), then:

```
Effective system-wide pose cycles/sec  ≈ 2 / T      (only 2 concurrent slots)
Per-camera average pose update rate    ≈ (2 / T) / 30 cameras
```

At T = 25 ms (ESTIMATED): system does ~80 pose cycles/sec total → **~2.7 pose
updates/second spread across 30 cameras → roughly one pose/activity refresh every
~11 seconds per camera**, far slower than the 0.30s interval the config implies for
a single camera. This is a **CALCULATED architectural consequence** of the fixed
semaphore of 2, not a GPU/CPU capacity statement — raising the semaphore (or removing
it and letting real hardware limits govern) is a one-line config change but changes
the actual bottleneck; see §17.

**Face detection is not subject to this semaphore** — it has its own, separate
unthrottled concurrency model (one thread per camera, shared session, no cap), so
face recognition responsiveness will degrade more gracefully (via natural inference
latency increasing under load) rather than hitting a hard architectural wall like pose
does.

### Scenario A/B/C — frames actually reaching each model (CALCULATED from code, not assumed)

| Scenario | Camera FPS | Decode+display frames/sec (30 cams) | Face-detector frames/sec reaching SCRFD | Pose cycles/sec reaching YOLOX+RTMPose |
|---|---|---|---|---|
| A: 1080p@30fps | 30 | 900 fps decoded/drawn/encoded across all cameras | Not FPS-bound — bound by SCRFD/ArcFace throughput (REQUIRES BENCHMARK), effectively "as fast as possible," typically well under 30/cam under load | Hard-capped at `2 / T` system-wide (CALCULATED above), independent of camera FPS |
| B: 1080p@15fps | 15 | 450 fps decoded/drawn/encoded | Same as above (unthrottled, bound by shared session throughput) | Same hard cap — **camera FPS does not change the pose ceiling**, only interval settings and the semaphore do |
| C: 1080p@10fps | 10 | 300 fps decoded/drawn/encoded | Same | Same hard cap |

**Key finding:** lowering camera FPS reduces decode/encode/CPU-drawing load
proportionally (CALCULATED, §11) and reduces how often the AsyncDetector *can* run
(it can't detect faster than frames arrive), but it does **not** change the pose
semaphore ceiling, because that ceiling is a fixed count of 2 concurrent slots, not a
per-frame rate.

---

## 5. Person-Dependent Compute — Occupancy Scenarios

Two things scale with the number of people in view, not just camera count:
- **Face recognition** — one embedding computation per face that passes the
  ≥26×26px / ≥0.5 confidence filter (camera_service.py:1048-1051).
- **Pose keypoints** — one RTMPose-m pass per detected person **up to
  `POSE_MAX_PERSONS=4` per frame** (config.py:127) — a hard per-frame cap. A 5th+
  person in the same frame is simply **not** pose-processed that cycle (the code sorts
  by box area and keeps the largest 4 — `pose_estimator.py:358-360`).

| Occupancy | Cameras | People/camera | Face-recognition ops/sec (CALCULATED, unthrottled — actual rate REQUIRES BENCHMARK) | Pose person-ops/sec (CALCULATED against the hard cap) |
|---|---|---|---|---|
| Low | 30 | 1 | up to 30 embeddings per detection cycle | ≤30 person-poses per global pose cycle (well under the 4/camera cap) |
| Medium | 30 | 5 | up to 150 embeddings per detection cycle | **capped at 4/camera** → ≤120 person-poses per global pose cycle, i.e. 1 of 5 people per camera gets NO pose that cycle |
| High | 30 | 15 | up to 450 embeddings per detection cycle | still capped at 4/camera → ≤120 person-poses per cycle — **only 4 of 15 people per camera are ever pose-analysed**, chosen by largest bounding box each cycle |

**CONFIRMED FROM CODE:** at medium/high occupancy, PECHAAN's live pose/activity
classification silently ignores everyone beyond the 4 largest people per camera per
cycle. This is a **software ceiling**, not a hardware one — it will not get better with
a bigger GPU. Face recognition has no such per-frame person cap, so it scales with
occupancy until the shared ONNX session itself becomes the bottleneck
(REQUIRES BENCHMARK for that saturation point).

---

## 6. GPU / VRAM Analysis

### What actually runs on the GPU (CONFIRMED FROM CODE)
- ArcFace `w600k_mbf` recognition (14 MB weights) — GPU if CUDA EP initializes.
- SCRFD `det_500m` detection (2.5 MB weights) — GPU if CUDA EP initializes (not pinned
  to CPU except under CoreML, which doesn't apply to this NVIDIA build).
- RTMPose-m keypoints (54 MB weights) — GPU if CUDA EP initializes.
- YOLOX-nano (3.7 MB) — **always CPU-pinned**, never GPU (`pose_estimator.py:186`).
- The offline Video Analysis YOLOv8-pose model, if a user runs it concurrently with
  live cameras — shares the same GPU.
- SAM 3, only when a user explicitly runs concept search — CUDA-only, otherwise idle.

### VRAM budget (ESTIMATED — no code-level VRAM instrumentation exists to confirm)
None of these models are large by modern standards. Rough ESTIMATED VRAM at FP32,
including CUDA context + ONNX Runtime/PyTorch allocator overhead:

| Component | Weights on disk | ESTIMATED resident VRAM (incl. runtime overhead) |
|---|---|---|
| CUDA context + cuDNN/cuBLAS workspace (ORT + PyTorch, both loaded) | — | ~800 MB – 1.5 GB (ESTIMATED; two separate runtimes — ONNX Runtime and PyTorch/Ultralytics — both initialize CUDA contexts in this same process) |
| SCRFD det_500m + ArcFace w600k_mbf (shared, 1 copy) | 16.5 MB | ~150–300 MB (ESTIMATED, includes intermediate activation buffers at 960×960 input) |
| RTMPose-m (shared, 1 copy) | 54 MB | ~300–600 MB (ESTIMATED) |
| YOLOv8m-pose (only if switched to that live engine, or if the offline analyzer runs concurrently) | 51 MB | ~500 MB – 1 GB (ESTIMATED, Ultralytics/PyTorch tends to reserve more than raw weight size) |
| Per-thread inference buffers (input tensors, activations) × concurrent inferences | — | small per-call (~10s of MB each), multiplied by whatever concurrency actually reaches the GPU — bounded by the pose semaphore (=2) for pose, unbounded but session-serialized for face | ESTIMATED low hundreds of MB even under load |

**ESTIMATED total steady-state VRAM at 30 cameras, live pipeline only, RTMPose engine,
no concurrent offline job, no SAM3 use: roughly 1.5–3 GB.** Even doubling this
estimate for allocator fragmentation and safety margin stays far under 16 GB.

- **Minimum VRAM required:** ESTIMATED ~2 GB (to load all live-pipeline models + one
  CUDA context with headroom).
- **Expected VRAM at 30 cameras:** ESTIMATED 2–4 GB, because concurrency to the GPU
  is throttled by the pose semaphore (=2) and by ONNX Runtime serializing calls into
  one shared session per model — 30 cameras do **not** mean 30 independent GPU-resident
  model copies (CONFIRMED: `PoseModelBundle` and `face_engine.get_app()` are explicit
  process-wide singletons, `pose_estimator.py:172-213`, `face_engine.py:128-189`).
- **Safe VRAM target:** 6–8 GB, leaving headroom for the offline Video Analysis module
  or a SAM3 session to run *concurrently* with live cameras without contention.

### Is 16GB enough?

> **YES.**

**Why:** the live pipeline uses small-to-mid ONNX/PyTorch models with process-wide
shared sessions (not per-camera model copies), a hard concurrency cap on the heaviest
model (pose, capped at 2 concurrent), and no batching that would otherwise multiply
memory with camera count. 16 GB is roughly **4–8× the ESTIMATED steady-state need**.
The only way to meaningfully pressure 16 GB is to run the offline Video Analysis
module on a large video AND SAM3 concept search AND all 30 live cameras
simultaneously — an unusual combination, and still likely to fit, though this
specific combination is **REQUIRES BENCHMARK** to confirm precisely.

---

## 7. GPU Compute Capacity

**REQUIRES BENCHMARK for real latency numbers** — the repo contains no profiling
output, and I have not executed the models. What can be stated from the code:

- Every GPU-side call in the live pipeline is a **single-image or single-crop
  inference** — there is no batching code anywhere in `pose_estimator.py`,
  `face_engine.py`, or `camera_service.py`. Each face crop and each person crop is
  its own `session.run()` call. This means GPU compute is dominated by **per-call
  kernel-launch and memory-transfer overhead**, not raw FLOPs — small models run in
  this pattern typically achieve well under their theoretical peak GPU throughput
  (**ESTIMATED**, general knowledge of unbatched small-model inference, not measured
  on this repo).
- The pose semaphore (=2) means GPU utilization from pose/keypoints work is
  **structurally capped** — even a much faster GPU cannot push more than 2 concurrent
  pose inferences through this code as written.
- Face detection/recognition has no such cap, so its GPU utilization scales with
  camera count and occupancy up to whatever the shared ONNX session can sustain.

### GPU utilization by camera count (ESTIMATED, given the architecture above)

| Cameras | Expected GPU utilization | Rationale |
|---|---|---|
| 10 | ESTIMATED 5–15% | Small models, low concurrency, semaphore rarely contested |
| 20 | ESTIMATED 10–25% | Face-detection thread count doubles; pose semaphore now more frequently the limiter, keeping GPU pose-load flat |
| 30 | ESTIMATED 15–35% | Face load continues to scale with camera/occupancy count; pose GPU load stays flat (capped at 2 concurrent) |
| 40 | ESTIMATED 20–45% | Same pattern; face-recognition thread contention for the shared session becomes the more likely CPU-side limiter before GPU saturates |
| Maximum sustainable (GPU-only ceiling) | **REQUIRES BENCHMARK** — code suggests this workload will hit CPU/architecture limits (below) long before an RTX 5080 hits 70–80% sustained utilization | — |

**Given the 70–80% sustained-utilization production target requested:** based on the
architecture (shared sessions, no batching, a hard semaphore on the heaviest model),
this workload is very unlikely to push a 5080 anywhere near 70% even at 40 cameras —
the **CPU and the software architecture are the limiting factors**, not GPU compute.
This conclusion is **ESTIMATED with high confidence from the code's concurrency
design**, but the exact GPU % figures require a real benchmark (§23).

---

## 8. CPU Analysis (Ryzen 9 9950X — 16 cores / 32 threads)

### What loads the CPU (CONFIRMED FROM CODE)
1. **RTSP decode** — one FFmpeg decode session per camera via OpenCV's `CAP_FFMPEG`
   backend, software (libavcodec) decoding by default — no NVDEC hook exists in the
   code (`_open_capture`, camera_service.py:720-759, sets only transport/timeout
   options, never a hardware-decode flag).
2. **Frame copy/color conversion** — `cv2.cvtColor` per frame (BGR→gray for optical
   flow, YCrCb for the older `_process` path), `cv2.setNumThreads(CPU_COUNT)`
   (camera_service.py:36) — OpenCV is explicitly told to use *every* core for its own
   internal ops, which will contend with the 30 camera threads for the same cores.
3. **YOLOX-nano person detector for pose** — CPU-pinned unconditionally.
4. **Face-detector CPU path** — if CUDA EP doesn't initialize (or under partial GPU
   contention), SCRFD/ArcFace fall back to CPU per `face_engine.py`'s provider
   fallback logic.
5. **JPEG encode** (`cv2.imencode`, quality 82) every displayed frame, every camera.
6. **Python/GIL overhead** — up to ~120 threads in one process (§2); CPython's GIL
   serializes pure-Python bytecode execution, though OpenCV/NumPy/ONNXRuntime release
   the GIL during their C/C++ compute, so this is a real but partially-mitigated cost.
7. **SQLite writes** — single dedicated thread, WAL mode, low volume due to 10s/30s
   debouncing — not a meaningful CPU load at any camera count tested here.
8. **FastAPI/Uvicorn backend + MJPEG streaming to the UI** — serializes the same
   `_annotated` JPEG bytes already produced by the camera loop; adds per-connection
   HTTP overhead, scaling with how many browser tabs/grid views are open, not with
   camera count directly.

### CALCULATED/ESTIMATED CPU utilization

| Cameras | Estimated CPU utilization (9950X, 16C/32T) | Rationale |
|---|---|---|
| 10 | ESTIMATED 20–35% | 10× (decode + face CPU fallback risk + drawing + encode) fits comfortably in 32 threads |
| 20 | ESTIMATED 40–60% | Linear-ish scaling of decode/encode/drawing; face-detection CPU contention grows if GPU fallback occurs |
| 30 | ESTIMATED 55–80% | Decode+draw+encode alone is a CALCULATED ~900 raw-frame ops/sec at 30fps (§11); combined with YOLOX CPU-pinned pose detection and any face-CPU-fallback, this is the more probable ceiling before GPU saturates |

**Is the Ryzen 9 9950X sufficient?** **YES, with likely 20–45% headroom remaining at
30 cameras under Scenario B/C (15/10fps)**, ESTIMATED. At full 30fps camera streams
(Scenario A) headroom shrinks and CPU is more likely to become the binding constraint
before the GPU does. This is the CPU-vs-GPU-bound answer for §16.

---

## 9. Video Decoding

**CONFIRMED FROM CODE:** PECHAAN decodes RTSP exclusively via **OpenCV's `CAP_FFMPEG`
backend** (`cv2.VideoCapture(url, cv2.CAP_FFMPEG, ...)`, camera_service.py:750-753),
forcing `rtsp_transport=tcp` and 5-second timeouts through
`OPENCV_FFMPEG_CAPTURE_OPTIONS`. There is:
- **No GStreamer** usage anywhere in the codebase.
- **No PyAV** usage.
- **No NVDEC/hardware-decode flag** set anywhere (`hwaccel`, `cuvid`, `h264_cuvid`,
  `-c:v h264_cuvid`, etc. do not appear in `camera_service.py`).
- This means **all 30 RTSP streams are decoded in software, on the CPU**, by
  whatever FFmpeg build OpenCV's Python wheel ships with.

### CALCULATED decode workload

| Scenario | Total decoded frames/sec (30 cameras) |
|---|---|
| 30×1080p@30fps | 900 frames/sec |
| 30×1080p@15fps | 450 frames/sec |
| 30×1080p@10fps | 300 frames/sec |

Software H.264/H.265 1080p decode is typically low-cost per stream on a modern
16-core desktop CPU (a single modern core can usually decode several 1080p streams
in real time — **ESTIMATED**, general FFmpeg software-decode knowledge, not measured
on this exact build/codec mix), but **30 concurrent decode contexts plus everything
else sharing the same 16 cores is the actual risk**, not decode alone in isolation.

**Would hardware decoding help?** **YES — explicitly recommended.** Since the code
has zero hardware-decode wiring today, adding NVDEC (e.g. via an FFmpeg build with
`h264_cuvid`/`hevc_cuvid`, or restructuring capture through PyNvVideoCodec/DeepStream)
would offload decode from the CPU entirely and is the single most impactful **software
change** available before considering more CPU cores. This is a code change, not
something the proposed hardware provides automatically — the RTX 5080 has NVDEC
hardware sitting idle today because nothing in PECHAAN calls it.

---

## 10. Network Requirement

CALCULATED for 30 cameras at four bitrate assumptions (inbound RTSP only):

| Bitrate/cam | Total Mbps (30 cams) | MB/s | GB/hour | TB/day |
|---|---:|---:|---:|---:|
| 2 Mbps | 60 Mbps | 7.5 MB/s | ~27 GB/hr | ~0.64 TB/day |
| 4 Mbps | 120 Mbps | 15 MB/s | ~54 GB/hr | ~1.28 TB/day |
| 6 Mbps | 180 Mbps | 22.5 MB/s | ~81 GB/hr | ~1.93 TB/day |
| 8 Mbps | 240 Mbps | 30 MB/s | ~108 GB/hr | ~2.57 TB/day |

These figures describe **inbound camera traffic only** — the volume of data the
pipeline receives and decodes, whether or not it is stored (see §13: it mostly isn't,
long-term). Add:
- **Outbound MJPEG to the UI**: CONFIRMED the live grid streams the *already-encoded*
  annotated JPEGs (`get_annotated()`), quality 82 — bursty, scales with number of
  open browser sessions/grid views, not with camera count directly. Rough
  ESTIMATED order of magnitude: a handful of Mbps per active viewer session for a
  30-camera grid, not a fixed multiple of inbound bandwidth.
- **Database traffic**: negligible (local SQLite, no network component unless a NAS
  DB path is used, which the code doesn't configure by default).
- **Backups**: `backup_service.py` performs local ZIP export/import — bursty, only
  when triggered, not continuous background traffic.

### Recommendation
At 4–8 Mbps/camera (typical for decent 1080p H.264/H.265), 30 cameras need
**120–240 Mbps sustained inbound** plus UI/backup overhead. **1 GbE (1000 Mbps) is
sufficient** with comfortable headroom (well under 30% utilization even at the high
end); **2.5GbE** is a reasonable and cheap upgrade if the site also runs a NAS or
multiple concurrent UI viewers, but is not required by the numbers above.
**10 GbE is not justified** by this workload.

---

## 11. Storage Requirement

**CONFIRMED FROM CODE — this is the most important correction to a "typical CCTV"
assumption:** the live-camera pipeline does **not** continuously record video to
disk. There is no `cv2.VideoWriter` anywhere in `camera_service.py` or any live-path
module — `VideoWriter` only appears in the **offline** `video_analysis/pipeline.py`,
which only runs when a user **uploads** a video file for analysis (on-demand, capped
at 1 concurrent job by default).

What the live pipeline actually writes to disk:
| Artifact | Trigger | Size (approx.) | Frequency |
|---|---|---|---|
| Face snapshot JPEG (`_write_log`) | debounced 10s per (person, camera) | small face crop, JPEG q90 — ESTIMATED 10–40 KB each | only on detections, heavily debounced |
| Activity snapshot JPEG | every ~30s per **identified** person while pose is enabled, or on state transition (config.py:137) | resized to `ACTIVITY_SNAPSHOT_MAX_WIDTH` — ESTIMATED 20–60 KB each | periodic, per person, not per camera-second |
| SQLite `DetectionLog` rows | same debounce as above | a few hundred bytes/row | low volume |
| Offline Video Analysis artifacts (annotated MP4, CSV, snapshots, report) | only when a user uploads a video | depends entirely on the uploaded video's length/resolution | **E**, on-demand only |

### CALCULATED storage for 30 cameras (metadata + snapshots only, NOT continuous video)

Even at a (deliberately generous) worst case of, say, 10 identified people per camera
each producing one ~40 KB snapshot every 30 seconds continuously for 24 hours:
```
30 cameras × 10 people × (86400s / 30s) × 40 KB ≈ 30 × 10 × 2880 × 40 KB
≈ 34,560,000 KB/day ≈ ~33 GB/day (worst-case, ESTIMATED)
```
Over 7 days: ~230 GB (ESTIMATED). Over 30 days: ~1 TB (ESTIMATED). This is a
**generous upper bound**; real usage (fewer simultaneously-identified people per
camera, natural occupancy gaps, debounce dropping repeats) will be well below it.

**If the deployment additionally wants continuous 24/7 NVR-style video recording,
that is a feature PECHAAN's live pipeline does not currently implement** — it would
need to be added (e.g. a `cv2.VideoWriter` per camera, or handing the RTSP stream to a
separate NVR process/tool). That is a **software gap**, not a hardware limitation, and
changes the storage math completely (a single 1080p@15fps/4Mbps stream recorded 24/7
is ~43 GB/day per camera — ×30 cameras ≈ ~1.3 TB/day, which is what a "30-camera CCTV"
assumption usually implies but this codebase does not currently do).

### Sustained write speed
At the CALCULATED worst-case snapshot rate above (~33 GB/day ≈ ~0.4 MB/s sustained
average, bursty around identification events), **write throughput requirements are
trivial** for any NVMe SSD. If continuous recording were added (see above), ~1.3
TB/day ≈ ~15 MB/s sustained average across 30 streams — still trivial for a
PCIe Gen5 NVMe, but **not trivial for long-term capacity** (see below).

### Is the 2TB Gen5 NVMe sufficient?

- **As OS + application + database + snapshot storage under the pipeline as it
  actually exists today: YES, sufficient**, with room for months of snapshot/metadata
  retention (retention defaults purge at 40–180 days anyway, per
  `retention_service.py`).
- **As long-term storage IF continuous 24/7 video recording is added: INSUFFICIENT**
  — at the ~1.3 TB/day estimate above, 2 TB would fill in under 2 days. This would
  require either a much larger/separate bulk storage volume (spinning NVR-style
  HDDs or a NAS) sized to the desired retention window, or accepting that PECHAAN's
  current design intentionally avoids this cost by not recording continuously.
- **Recommendation:** keep the 2TB Gen5 NVMe as fast OS/app/DB/model storage (its
  Gen5 speed is not particularly needed for this workload's actual I/O pattern, which
  is small, bursty JPEG writes — CALCULATED from §13 — but doesn't hurt). If 24/7
  recording is ever added, budget **separate** bulk storage (large SATA/NVMe SSDs or
  a NAS) sized explicitly to bitrate × 30 cameras × desired retention days.

---

## 12. RAM Requirement

### What consumes RAM (CONFIRMED FROM CODE)
- One Python backend process holding: shared ONNX Runtime sessions (SCRFD, ArcFace,
  YOLOX, RTMPose — all loaded once, shared — `PoseModelBundle`, `face_engine.get_app()`),
  plus PyTorch/Ultralytics if the offline analyzer or an alt. live pose engine is used.
- Per-camera state: `bbox_history`/`center_history`/`keypoint_history` deques
  (maxlen=60 in the offline `PersonTrack`; the live pipeline's per-camera state in
  `CameraSource`/`_FaceTracker`/`ActivityManager` is similarly small, bounded
  collections — no unbounded growth found in the reviewed code).
- Frame buffers: each `_FrameReader` holds exactly one latest frame reference; each
  `CameraSource` holds `_raw_frame` (one frame) and an `_annotated` deque(maxlen=2).
  For 30 cameras at 1080p (1920×1080×3 bytes ≈ 6.2 MB/frame uncompressed), that's
  CALCULATED **~30 × (1 raw + 2 annotated-encoded-JPEG, much smaller) ≈ a few hundred
  MB** for raw frame buffers alone — small.
- SQLite WAL + 64 MB page cache (`database.py:14-20`) — fixed, small.
- Frontend (React/Vite dev or built SPA) — separate Node/browser process(es), not
  part of backend RAM.

### CALCULATED/ESTIMATED total RAM at 30 cameras
```
Model weights (shared, loaded once): ~75 MB (rtmpose+yolox+scrfd+arcface, small pack)
   + ONNX Runtime / PyTorch framework overhead: ESTIMATED 1–2 GB (both runtimes init'd)
Per-camera buffers (raw + annotated + track state) × 30: ESTIMATED 300–600 MB
Python/OpenCV baseline + ~120 threads' stacks: ESTIMATED 500 MB – 1 GB
SQLite + OS cache: ESTIMATED a few hundred MB
────────────────────────────────────────────
ESTIMATED total backend RAM at 30 cameras: ~3–5 GB steady-state
```
Add OS overhead (Windows/Linux idle: 1–3 GB), browser/UI if co-located, and generous
safety margin for GC/fragmentation/logging buffers.

### 32 GB vs 64 GB vs 128 GB

- **32 GB: sufficient** for the live-pipeline workload as coded (ESTIMATED
  ~3–5 GB actual use, leaving >25 GB of headroom for OS, UI, browser, and normal
  variance). This holds even generously doubling every estimate above.
- **64 GB: not required by this workload**, but a reasonable choice if the same
  machine will *also* routinely run the offline Video Analysis module on large
  videos, keep many browser tabs/grid views open, or run SAM3 concept search
  concurrently — none of which are large RAM consumers individually, but they add up
  if run simultaneously with 30 live cameras.
- **128 GB: not justified by the code.** Nothing in this pipeline (no large batch
  buffers, no big in-memory caches beyond a 64 MB SQLite page cache, no video frames
  held for long) demands it. Recommending 128 GB here would be over-provisioning for
  this specific workload.

**Recommendation: 32 GB is adequate; 64 GB is a comfortable, not-required upgrade for
mixed concurrent workloads.**

---

## 13. Build A vs Build B

Both builds share the identical CPU (Ryzen 9 9950X), RAM (32GB DDR5-6000), and GPU
tier (RTX 5080 16GB, different AIB partners), and near-identical NVMe/PSU/cooling
choices. **Neither build's differences are visible to the code** — PECHAAN has no
awareness of AIB partner, cooler brand, or case airflow. The comparison is therefore
a hardware-reliability judgment, not a code-derived one:

| Aspect | Build A | Build B | Verdict |
|---|---|---|---|
| GPU | Colorful iGame RTX 5080 Vulcan OC | Gigabyte RTX 5080 Windforce OC | Both are triple-fan, factory-OC 5080 16GB cards from reputable AIBs. For a 24/7 workload that (per this analysis) will **not** push the GPU hard, factory OC and minor cooler-design differences are largely irrelevant — **no meaningful performance difference for this workload**. |
| Motherboard | MSI MAG X870E Tomahawk WIFI | MSI X870E Tomahawk WiFi | Same chipset tier, same vendor; likely the same board (naming variant) — no meaningful difference. |
| RAM | 32GB DDR5-6000 CL30 | 32GB DDR5-6000 (CL unspecified) | CL30 is a known-good, tighter timing; if Build B's kit has looser timings this is a very minor real-world difference for this I/O/thread-bound workload, not a bottleneck-shifting one. |
| SSD | Crucial P510 2TB Gen5 | Samsung 2TB Gen5 | Both suitable per §13's finding that this workload's actual storage I/O pattern (small bursty JPEG/DB writes) does not stress even a Gen4 SSD, let alone Gen5. No meaningful difference. |
| Cooler | DeepCool LE360 V2 (AIO) | Cooler Master 360mm AIO | Both 360mm AIOs, comparable class. For 24/7 operation, either is adequate for a 9950X running a thread-heavy-but-not-max-clock-bound workload (this pipeline is I/O/thread-scheduling bound more than raw single-core-boost bound). |
| PSU | DeepCool PN850M 850W Gold (ATX 3.1) | Cooler Master 850W | Both 850W Gold-class, sufficient headroom for a 9950X (170W) + RTX 5080 (~360W typical board power) + drives/fans, with room for transient spikes. ATX 3.1 (Build A) is a slightly better spec match for a modern GPU's transient power spikes, a minor edge, not a functional gap for Build B. |

**Conclusion: Build A and Build B are functionally equivalent for the PECHAAN
workload as implemented.** Pick based on price, warranty, and case fit rather than
expecting a performance delta — this workload's bottlenecks (per §16) are software
architecture and CPU/thread scheduling, not GPU silicon-lottery or PSU headroom
differences between two similarly-specced 850W Gold units.

---

## 14. Bottleneck Analysis — What Hits the Limit FIRST

Ranked by likelihood, given everything CONFIRMED in the code:

1. **Software architecture (highest confidence)** — `POSE_GLOBAL_MAX_INFLIGHT=2`
   (config.py:131) hard-caps pose/activity throughput to 2 concurrent inferences
   *regardless of hardware*. At 30 cameras this means most cameras get pose/activity
   updates far less often than their configured interval suggests (CALCULATED, §4).
   No GPU or CPU upgrade fixes this — it requires a code/config change.
2. **CPU** — RTSP software decode (no NVDEC), CPU-pinned YOLOX-nano, JPEG
   encode/decode, and ~120 threads of Python/OpenCV overhead in one process are all
   CPU-bound and scale directly with camera count (CONFIRMED code paths, §9, §8).
   This is the most probable *hardware* ceiling, ahead of the GPU.
3. **GPU compute/VRAM (lowest likelihood of being the limiter)** — small shared
   models, no batching multiplies memory by camera count, and the pose semaphore
   caps GPU-side pose concurrency structurally. The RTX 5080 16GB has significant
   headroom against this workload (§6, §7).
4. **Network** — 120–240 Mbps inbound at realistic bitrates is trivial for 1GbE
   (§10); not a realistic limiter at 30 cameras.
5. **Storage** — trivial I/O volume as the pipeline is actually written (no
   continuous recording, §11); would become a real concern only if 24/7 recording is
   added later, which is a feature gap, not a current bottleneck.
6. **RAM** — comfortable headroom even under generous estimates (§12).

**Answer: software architecture first (the pose concurrency cap), CPU second, GPU
a distant third.**

---

## 15. Software Optimization Opportunities (before buying more hardware)

| Optimization | Present in code today? | Estimated impact |
|---|---|---|
| Raise or remove `POSE_GLOBAL_MAX_INFLIGHT` | No — currently hard-coded to 2 (config.py:131) | Directly multiplies pose/activity throughput by the new cap value — e.g. raising to 6–8 (matched to actual measured per-inference latency and GPU headroom) could plausibly give a **several-fold** increase in per-camera pose update rate. Exact factor: **REQUIRES BENCHMARK**, do not assume a precise %. |
| Batch person crops through RTMPose instead of one-crop-per-call | Not implemented — every person crop is its own `session.run()` (pose_estimator.py:370-372) | Batching up to `POSE_MAX_PERSONS` crops per camera per cycle into one ONNX call would reduce kernel-launch/transfer overhead per person; impact size is **REQUIRES BENCHMARK**, but batching small models is a well-known win for unbatched-call-overhead-bound workloads. |
| TensorRT execution provider for RTMPose/SCRFD/ArcFace | Not used — `runtime_service.py` lists `TensorrtExecutionProvider` as a *possible* provider but nothing in the repo builds/caches TensorRT engines | Could reduce per-call GPU latency meaningfully on NVIDIA hardware (commonly reported in the broader ecosystem as a notable speedup for ONNX models), but PECHAAN would need to add TensorRT engine building/caching — **do not invent a percentage; mark REQUIRES BENCHMARK.** |
| FP16 inference for ONNX models (SCRFD/ArcFace/RTMPose) | Only the **offline** YOLOv8-pose path casts to FP16 on CUDA (`detector.py:54`, `model.model.half()`) — the live ONNX pipeline runs FP32 throughout | Enabling FP16 (or INT8 with calibration) for the live ONNX models on an RTX 5080 (which has strong FP16/Tensor Core throughput) could reduce GPU-side latency and VRAM further — **impact size REQUIRES BENCHMARK**. |
| Hardware video decode (NVDEC) | Not implemented (§9) | Moves RTSP decode off the CPU entirely, directly reducing the most likely hardware bottleneck (§14, CPU). Recommended explicitly, per the analysis in §9 — **impact size REQUIRES BENCHMARK**, but qualitatively this is the single highest-value hardware-adjacent software change available. |
| GPU-resident decode→inference pipeline (avoid CPU↔GPU frame copies) | Not implemented — frames are decoded to CPU `numpy`/OpenCV `Mat` and copied to GPU per inference call | Would reduce PCIe transfer overhead per inference call; meaningful only once NVDEC is added (no benefit to fix this in isolation while decode itself is still CPU-bound). |
| Async/queue-based face recognition (decoupled from detection) | **Already implemented** — `AsyncDetector` (camera_service.py:985-1141) already runs detect+recognize off the main per-camera thread, newest-frame-wins | No further action needed here; this is already a good design. |
| Async pose estimation | **Already implemented** — `PoseEstimator` thread per camera, non-blocking `submit()`/`get()` (pose_estimator.py:262-328) | Already good design; the remaining constraint is the *global* semaphore, not the per-camera async pattern itself. |
| Multiprocessing (spread cameras across processes/cores, bypass the GIL for Python-level bookkeeping) | Not implemented — single process, threads only (CONFIRMED, no `multiprocessing` import anywhere) | Could reduce GIL contention among ~120 threads' Python-level bookkeeping (drawing, dict/list ops, JSON-ish state updates) by sharding cameras across a few worker processes. Impact is architecture-dependent — **REQUIRES BENCHMARK**, but is a legitimate lever if CPU (§8) proves to be the binding constraint in practice. |
| Person-triggered / ROI-limited face recognition | Partially implemented — recognition already only runs on faces passing size/confidence filters (camera_service.py:1048-1051), but detection itself still runs on the full frame every cycle | Limiting *detection* resolution or ROI (e.g. skip frames/cameras with no motion) could reduce load further; not currently implemented. |
| Lower inference resolution (`DET_SIZE`, `POSE_DOWNSCALE_LONGSIDE`) | **Already configurable** — `DET_SIZE` (960×960 default), `POSE_DOWNSCALE_LONGSIDE` (960 default) are env-tunable (config.py:35-40, 128) | Lowering these is a zero-code, immediate lever to trade accuracy for throughput if benchmarking shows CPU/GPU pressure — no code change needed, just configuration. |

**Overall: the single highest-leverage, lowest-risk change before considering
different/more hardware is raising `POSE_GLOBAL_MAX_INFLIGHT` past 2 and validating
the new value against measured GPU/CPU headroom** — because it is the one hard,
hardware-independent ceiling actually found in the code.

---

## 16. Live Display vs. AI Processing — Explicitly Separated

| Stage | Rate | Independent of camera-stream FPS? |
|---|---|---|
| **A. RTSP decode** | Matches camera's native stream FPS (every frame arriving is decoded by `_FrameReader`) | No — scales directly with camera FPS |
| **B. Live UI display (MJPEG)** | Publishes whatever the per-camera loop iterates at (bounded by decode rate and the loop's own processing time per frame — CONFIRMED the loop measures `self.fps` empirically, camera_service.py:1438-1444) | Bounded by A, but the UI does not force a fixed 30fps display — it's "as fast as the loop runs" |
| **C. AI inference — face** | Unthrottled by a timer, but naturally paced by shared-session throughput (§4) — effectively decoupled from camera FPS via `AsyncDetector`'s newest-frame-wins queue | **Yes** — a camera at 30fps and one at 10fps can both feed the same detector thread at whatever rate that thread can actually process |
| **C. AI inference — pose/activity** | Explicitly interval + semaphore gated (§4) | **Yes, strongly** — camera FPS is irrelevant once above the 0.30s/2-concurrent ceiling |
| **D. Recording** | N/A for live cameras (§13 — not implemented) | — |
| **E. Event processing (DB logging, snapshots)** | Debounced to 10s/30s windows | **Yes** — decoupled from both camera FPS and inference rate by design |

**This directly refutes a "30 cameras × 30fps = 900 YOLO-equivalent inferences/sec"
assumption.** Display/decode does scale with camera FPS; the AI stages that actually
cost GPU/CPU cycles per person (pose) are explicitly decoupled and rate-limited by
config, not by camera FPS.

---

## 17. Recommended Production Configuration (30 cameras, 1080p, 15fps, 24/7)

Given the findings above (GPU is not the constraint; CPU and the pose-concurrency
cap are), the following is calibrated to the actual workload rather than defaulting
to "buy the biggest GPU":

### Minimum viable
- CPU: 8-core/16-thread modern desktop CPU (e.g. Ryzen 7 7700 class) — ESTIMATED
  adequate for Scenario C (10–15fps) if `POSE_GLOBAL_MAX_INFLIGHT` stays low and pose
  is enabled on a subset of cameras only.
- GPU: any modern 8GB-class GPU with CUDA support (e.g. RTX 4060 Ti 16GB or similar)
  — this workload's GPU need is modest (§6–§7).
- RAM: 32 GB.
- SSD: 512 GB–1 TB NVMe (Gen3/4 sufficient — §11).
- Network: 1 GbE.
- Caveat: REQUIRES BENCHMARK to confirm this tier actually sustains 30 cameras with
  acceptable pose-update latency given the semaphore constraint.

### Recommended (matches the intent of Build A/B, right-sized)
- CPU: Ryzen 9 9950X (as proposed) — comfortable headroom per §8.
- GPU: RTX 5080 16GB (as proposed) — well beyond what this workload needs per §6–§7,
  but provides substantial future headroom (higher-res models, more cameras, FP16/
  TensorRT upgrades, concurrent SAM3/offline-analysis use).
- RAM: 32 GB (sufficient, §12).
- SSD: 2 TB Gen5 NVMe for OS/app/DB/models (as proposed) — more than sufficient
  (§11); Gen5 speed is not required by this workload's I/O pattern but doesn't hurt.
- Additional storage: **not required by the pipeline as coded**; budget separately
  and specifically **if and when** 24/7 recording is added as a feature (§11).
- Network: 1 GbE (2.5GbE optional convenience upgrade).
- PSU: 850W Gold (as proposed) — sufficient headroom for 9950X + 5080.
- Cooling: 360mm AIO (as proposed) — adequate for sustained thread-heavy 24/7 load.
- OS: 64-bit Windows 10/11 or Linux (both are supported code paths — Windows-specific
  camera enumeration code exists, but RTSP/core pipeline is OS-agnostic).

### High-headroom
- CPU: Ryzen 9 9950X or higher core-count workstation-class CPU, primarily to buy
  margin against Scenario A (30fps) and future camera-count growth.
- GPU: RTX 5080 16GB is already high-headroom for this workload; upgrading further
  buys margin only if the software is also changed to actually use it (batching,
  TensorRT, FP16, raised pose concurrency — §17).
- RAM: 64 GB, for comfortable concurrent offline-analysis + SAM3 + 30-camera live
  operation without any memory-pressure risk.
- SSD: 2 TB Gen5 NVMe (app) + a **separate, purpose-sized bulk volume** (multi-TB,
  HDD or QLC SSD, or NAS) **only if** 24/7 recording is added.
- Network: 2.5GbE, with 1GbE as the realistic floor.

---

## 18. 30-Camera Capacity Table

| Cameras | YOLO/pose cycles·s⁻¹ (system-wide, capped) | Person-level pose ops·s⁻¹ (capped at 4/cam) | GPU VRAM | GPU Util | CPU Util | RAM | Network (4Mbps/cam) | Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 10 | ≈2/T (CALCULATED, same fixed cap) | ≤40/cycle | ESTIMATED 2–3 GB | ESTIMATED 5–15% | ESTIMATED 20–35% | ESTIMATED ~2–3 GB | 40 Mbps | 🟢 Comfortable |
| 20 | ≈2/T (unchanged — architectural cap) | ≤80/cycle | ESTIMATED 2–4 GB | ESTIMATED 10–25% | ESTIMATED 40–60% | ESTIMATED ~3–4 GB | 80 Mbps | 🟡 Possible but limited (pose refresh rate per camera drops noticeably) |
| 30 | ≈2/T (unchanged) | ≤120/cycle | ESTIMATED 2–4 GB | ESTIMATED 15–35% | ESTIMATED 55–80% | ESTIMATED ~3–5 GB | 120 Mbps | 🟠 Near capacity **for the software architecture** (pose semaphore), 🟢 comfortable for GPU/VRAM/network |
| 40 | ≈2/T (unchanged) | ≤160/cycle | ESTIMATED 2–5 GB | ESTIMATED 20–45% | ESTIMATED 65–90%+ (REQUIRES BENCHMARK — real risk zone) | ESTIMATED ~4–6 GB | 160 Mbps | 🔴 Not recommended without first raising `POSE_GLOBAL_MAX_INFLIGHT` and validating CPU headroom |

**"YOLO FPS" as literally requested (frames reaching the face/person detector) is
not a fixed number in this codebase** — it is unthrottled and governed by shared-session
throughput, hence expressed here as the pose-cycle ceiling that *is* fixed by config,
which is the more meaningful and code-grounded constraint to track.

---

## 19. Benchmark Plan

Run this progressively: **1 → 5 → 10 → 15 → 20 → 25 → 30 → 35 → 40 cameras**
(use real or simulated RTSP sources — e.g. `ffmpeg -re -stream_loop -1 -i test.mp4
-c copy -f rtsp rtsp://...` fan-out to N distinct stream URLs to simulate load
without needing 40 physical cameras).

At **each** step, hold for at least 10 minutes of steady state, then record:

### GPU
```bash
nvidia-smi --query-gpu=utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu,power.draw --format=csv -l 2
```
Record: avg/peak GPU utilization %, avg/peak VRAM used, temperature, power draw.

### CPU / RAM
```bash
# Linux
mpstat -P ALL 2
free -m -s 2
# Windows (PowerShell)
Get-Counter '\Processor(*)\% Processor Time' -Continuous
Get-Counter '\Memory\Available MBytes' -Continuous
```
Record: overall CPU %, per-core hot-spotting (is one core pegged while others idle —
a GIL/serialization signal), RAM used, RAM available.

### Decoder / inference / end-to-end FPS and latency
Instrument (add temporarily if not already exposed):
- `CameraSource.fps` is already CONFIRMED tracked per camera
  (camera_service.py:1438-1444) — log it every 5s per camera to a CSV.
- Add a timestamp at frame-decode and at annotated-frame-published to compute
  **end-to-end latency per camera** (decode → overlay → JPEG published).
- Log `PoseEstimator` cycle duration (`dt` already computed internally,
  pose_estimator.py:327) — expose it (e.g. via a debug counter) to measure real
  per-cycle pose latency `T`, replacing the ESTIMATED 15–40ms figure used in §4 with
  a measured one.
- Log `AsyncDetector` cycle duration similarly.

### Dropped frames / queue depth
- `_FrameReader` drops frames intentionally (keeps only newest) — log how often
  `reader.read()` times out (3.0s in `_loop`) as a proxy for stream health under load.
- `AsyncDetector._fifo` and `PoseEstimator._latest` are both "newest wins" —
  instrument how often a *new* frame arrives before the previous one was consumed
  (a growing gap = the worker can't keep up) — this is the real "dropped work" signal
  in this architecture, distinct from dropped *frames*.

### Camera reconnect behavior
- Kill/restart one RTSP source mid-test; confirm the CONFIRMED backoff behavior
  (2s, 4s, …, capped at 30s — camera_service.py:1394-1395) doesn't cascade into other
  cameras' performance (it shouldn't, since each `CameraSource` is independent, but
  verify no shared-resource stall, e.g. the shared face/pose model sessions blocking).

### Thermal / 24-hour stability
- Log CPU package temp, GPU temp, and clocks continuously for 24 hours at the target
  camera count to rule out thermal throttling under the proposed 360mm AIO + case
  airflow.
- Watch for slow RAM growth (leak) across 24h — none is expected from the reviewed
  code (bounded deques throughout), but this should be empirically confirmed.

### Metrics to record at every step (summary table to fill in)

| Cameras | Avg GPU % | Peak VRAM (GB) | Avg CPU % | Peak CPU % (any core) | RAM (GB) | Avg per-camera decode FPS | Avg per-camera pose-cycle latency (ms) | Avg end-to-end latency (ms) | Dropped/stale frame rate | Notes |
|---:|---|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | | | |
| 5 | | | | | | | | | | |
| 10 | | | | | | | | | | |
| 15 | | | | | | | | | | |
| 20 | | | | | | | | | | |
| 25 | | | | | | | | | | |
| 30 | | | | | | | | | | |
| 35 | | | | | | | | | | |
| 40 | | | | | | | | | | |

The **maximum stable camera count** is the last row before either: CPU sustains
>85–90% for extended periods, per-camera end-to-end latency grows unbounded (queue
backing up), or pose-cycle latency per camera exceeds an operationally-acceptable
threshold (e.g. >10–15s between updates) for the deployment's actual needs.

---

## 20. PECHAAN 30-CAMERA VERDICT

### RTX 5080 16GB:
**YES**

### Ryzen 9 9950X:
**YES, CONDITIONAL on camera FPS scenario** — comfortable at 10–15fps (Scenarios
B/C); less margin at 30fps (Scenario A) where CPU is the more probable ceiling.

### 32GB RAM:
**YES**

### 2TB NVMe:
**YES WITH CONDITIONS** — sufficient for the pipeline as coded (no continuous
recording); **NOT sufficient** if 24/7 video recording is added as a future feature,
which would require separate, purpose-sized bulk storage.

### 850W PSU:
**YES**

### Overall:
**CAN reliably run 30 cameras on Build A or Build B**, under these exact assumptions:

> The RTX 5080 16GB can handle 30 cameras **because** PECHAAN's live pipeline runs
> small, process-wide-shared ONNX models (SCRFD `det_500m` + ArcFace `w600k_mbf` for
> faces, YOLOX-nano + RTMPose-m for pose) with no per-camera model duplication and no
> batching that would multiply GPU/VRAM load by camera count; face inference is
> unthrottled but shared/session-serialized, and pose/activity inference is
> explicitly capped to 2 concurrent inferences system-wide
> (`POSE_GLOBAL_MAX_INFLIGHT=2`) and to 0.30s intervals per RTSP camera — meaning
> the **GPU is never asked to do 30-cameras-worth of concurrent heavy work at once,
> by design**. The practical risk to "reliable 30-camera operation" is **not** GPU
> capacity but (a) the CPU load from software RTSP decoding (no NVDEC), JPEG
> encode/decode, and CPU-pinned YOLOX detection across ~120 threads in one process,
> and (b) the pose-concurrency cap causing per-camera activity/posture updates to
> refresh far less often than the raw interval config implies once camera count is
> high (CALCULATED as roughly one update per ~11 seconds per camera at 30 cameras,
> versus the configured 0.30s interval, if pose inference is enabled on all 30
> cameras simultaneously). Both of these are **software-level, config-level fixes**
> (raise the semaphore cap, add NVDEC decode) rather than reasons to buy different
> hardware — the proposed hardware has headroom for exactly this kind of tuning.

**Everything above the "hard" numbers (VRAM headroom estimate, CPU % estimates, GPU %
estimates) is ESTIMATED from architecture, not measured — run the benchmark in §19 on
the actual machine before committing to a production camera count.**
