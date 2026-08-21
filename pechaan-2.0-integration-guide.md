# PECHAAN 2.0 — Integrating Pose Estimation & Activity Recognition into Your Face-Recognition Platform

**A hands-on integration + run guide for Kinshuk Saxena / CyberJoar AI**
Date: July 25, 2026

---

## TL;DR

- **Use RTMPose (OpenMMLab, Apache-2.0) as your pose model, run it via ONNX Runtime exactly like your face models.** It exports cleanly to ONNX, runs with no PyTorch/mmcv needed at runtime (use the `rtmlib` code as reference), is multi-person capable in a top-down pipeline with a tiny person detector, and its Apache-2.0 licence lets you ship a closed-source .exe/.deb/.dmg.
- **Do NOT use YOLOv8 / YOLO11 / YOLO26-Pose** — they are AGPL-3.0 and would force you to open-source all of PECHAAN or buy an Ultralytics Enterprise licence.
- **For Phase 0, use a rule-based classifier on keypoint sequences (zero training data needed)**, smoothed by a state machine with hysteresis. Upgrade to a small TCN/LSTM trained on recorded keypoints (Phase 2) once you have labelled clips. Store keypoints, never raw video.
- **Legally you can do this in India, but only with posted notice, worker consent, data minimisation, and framing it as aggregate analytics.** The DPDP Act 2023 is now live — the DPDP Rules 2025 were notified 13 Nov 2025, and the heavy Data Fiduciary duties become enforceable 13 May 2027.
- **All models and software cost ₹0.** You only pay for hardware. See Appendices A–C.

---

## Table of Contents

1. [What we are building](#1-what-we-are-building)
2. [Model choice and why](#2-model-choice-and-why)
3. [Getting the model files](#3-getting-the-model-files)
4. [Pre-processing and post-processing (SimCC)](#4-pre-processing-and-post-processing-simcc)
5. [The new pose service](#5-the-new-pose-service)
6. [Associating a skeleton with an identified face](#6-associating-a-skeleton-with-an-identified-face)
7. [Rolling buffer + Phase-0 rule classifier](#7-rolling-buffer--phase-0-rule-classifier)
8. [Activity state machine with hysteresis](#8-activity-state-machine-with-hysteresis)
9. [Database migration](#9-database-migration)
10. [New FastAPI router](#10-new-fastapi-router)
11. [Frontend integration](#11-frontend-integration)
12. [Run and test end to end](#12-run-and-test-end-to-end)
13. [Packaging](#13-packaging)
14. [Phase 2 — training a real classifier](#14-phase-2--training-a-real-classifier)
15. [Common failure modes and fixes](#15-common-failure-modes-and-fixes)
16. [Ethics and Indian law](#16-ethics-and-indian-law)
17. [Phased checklist / timeline](#17-phased-checklist--timeline)
18. [Copy-pasteable build prompt](#18-copy-pasteable-build-prompt)
- [Appendix A — Free models only (₹0)](#appendix-a--free-models-only-0)
- [Appendix B — System requirements (GPU)](#appendix-b--system-requirements-gpu-deployment)
- [Appendix C — Costing in INR](#appendix-c--costing-in-inr)
- [Appendix D — Summary in plain English](#appendix-d--summary-in-plain-english)
- [Appendix E — Summary in Hinglish](#appendix-e--summary-in-hinglish)

---

## 1. What we are building

PECHAAN 1.0 answers **"who is here?"**
PECHAAN 2.0 adds **"are they working?"** — inferred from body posture and motion, interpreted per job role (carpenter / welder / security guard / general laborer).

Role comes from **identity** (a new `worker_roles` table keyed to the recognized person), never guessed from posture.

### Pose estimation vs face recognition — the plain difference

| | Face recognition (you already have this) | Pose estimation (new) |
|---|---|---|
| Input | Cropped face | Full person box |
| Output | 512-dim embedding → a name | 17 body joints (x, y, confidence) |
| Question answered | Who is this? | What shape is their body in? |
| Then what? | Match against database | Watch how the skeleton moves over 1–2 seconds → activity label |

Both run **on the same camera frame**. The frame is read once; the face detector and the pose estimator each consume it in their own decoupled worker threads; the results are fused by matching each face box to the nearest skeleton.

```mermaid
flowchart LR
  A[Camera FrameReader<br/>newest-frame-wins] --> B[Shared latest frame]
  B --> C[AsyncDetector<br/>face det + recog]
  B --> D[PoseEstimator<br/>YOLOX-nano + RTMPose]
  C --> E[Face boxes + identity]
  D --> F[Skeletons]
  E --> G[Fuse: match face to skeleton]
  F --> G
  G --> H[Rolling keypoint buffer per person]
  H --> I[Rule classifier + state machine]
  I --> J[activity_logs SQLite]
  G --> K[Display loop + activity badge]
```

---

## 2. Model choice and why

Your hard constraints — offline, ONNX Runtime, bundleable in PyInstaller/Electron, **closed-source-compatible licence**, multi-person — knock out most "best" models.

### The licence problem (read this first)

Ultralytics states plainly: if you use their YOLO code, models, architectures, training pipelines, or trained/fine-tuned models, you must **either open-source your entire project under AGPL-3.0, or obtain an Ultralytics Enterprise License**. Since PECHAAN ships as a closed `.exe` / `.deb` / `.dmg`, **YOLOv8-Pose, YOLO11-Pose and YOLO26-pose are rejected.**

### Comparison

| Model | Licence | ONNX export | Speed | Multi-person | Keypoints | Fine-tune | Size | Maintenance |
|---|---|---|---|---|---|---|---|---|
| **RTMPose-m** | Apache-2.0 | Clean (MMDeploy / rtmlib) | ~11 ms/person on CPU (i7-11700, 1 thread); "90+ FPS on an Intel i7-11700 CPU" | Yes (top-down + detector) | 17 or 26 | Easy | ~54 MB | mmpose stable, rtmlib active |
| **RTMPose-s** | Apache-2.0 | Clean | ~4.5 ms/person, 72.2% AP | Yes | 17/26 | Easy | ~22 MB | same |
| RTMPose-t | Apache-2.0 | Clean | ~3.2 ms/person | Yes | 17/26 | Easy | ~14 MB* | same |
| RTMO-s/m/l (1-stage) | Apache-2.0 | Clean | No official CPU ms published | Yes (no detector) | 17 | Medium | med | same |
| RF-DETR Keypoint | Apache-2.0 | Yes (`rfdetr[onnx]`) | No published CPU figure; heavy DINOv2 backbone | Yes | custom | Easy (Roboflow) | med-large | Active, but **Preview** |
| YOLOv8/11/26-Pose | **AGPL-3.0** ❌ | Yes | Fast | Yes | 17 | Easy | small | Active |
| MediaPipe BlazePose | Apache-2.0 | Yes (TFLite→ONNX) | Fast | Weak (per-crop) | 33 | Hard | small | Active |
| MoveNet MultiPose | Apache-2.0 | TFLite→ONNX | Fast | Up to 6 | 17 | Hard | ~9 MB | Low |
| ViTPose | Apache-2.0 | Yes | Slow on CPU, fine on GPU | Yes | 17+ | Medium | large | Low |
| HRNet | MIT | Yes | Slow | Yes | 17 | Medium | large | Low |

\* computed from parameter count, not an official listing.

### Final recommendation

> **RTMDet-nano (or YOLOX-nano) person detector + RTMPose-m @ 256×192, top-down, ONNX Runtime.**
> Use RTMPose-s if compute is tight. Fallback: MediaPipe BlazePose for single-worker close-up stations.
> Copy the pre/post-processing math from `rtmlib` (Apache-2.0) rather than depending on mmpose/mmcv at runtime.

Since you are deploying on **GPU**, you can comfortably use RTMPose-m or even RTMPose-l @ 384×288 — see Appendix B.

---

## 3. Getting the model files

### RTMPose path (recommended)

Pre-converted ONNX weights come as SDK `.zip` bundles from the OpenMMLab download server. Each zip contains an `end2end.onnx`.

| Model | Purpose | URL |
|---|---|---|
| YOLOX-nano (HumanArt+COCO, 416×416, ~3.6 MB) | Person detector | `https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/yolox_nano_8xb8-300e_humanart-40f6f0d0.zip` |
| RTMPose-m body7 (256×192, ~54 MB) | Pose, 17 kpts | `https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip` |
| RTMPose-m Halpe26 (256×192) | Pose, 26 kpts (adds feet/head) | `.../rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.zip` |
| RTMPose-s (256×192, ~22 MB) | Lighter pose | same server, `rtmpose-s...` bundle |

### Self-converting with MMDeploy (full control over opset/shape)

```bash
cd mmdeploy
python tools/deploy.py \
  configs/mmpose/pose-detection_simcc_onnxruntime_dynamic.py \
  ../mmpose/projects/rtmpose/rtmpose/body_2d_keypoint/rtmpose-m_8xb256-420e_coco-256x192.py \
  https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/rtmpose-m_simcc-aic-coco_pt-aic-coco_420e-256x192-63eb25f7_20230126.pth \
  demo/resources/human-pose.jpg \
  --work-dir rtmpose-ort/rtmpose-m --device cpu --dump-info
# output: rtmpose-ort/rtmpose-m/end2end.onnx
```

### File sizes and input resolutions

- RTMPose-s ≈ 22 MB · RTMPose-m ≈ 54 MB · RTMPose-l ≈ 111 MB · RTMPose-x ≈ 200 MB · YOLOX-nano ≈ 3.6 MB
- RTMPose body models: **256×192** (t/s/m) or **384×288** (l/x)
- Person detector: **416×416** or **320×320**
- Params: t=3.51M, s=5.70M, m=13.93M, l=28.11M

### Why a person detector is needed

RTMPose is **top-down**: it needs a box per person, then estimates the skeleton inside that crop. Pipeline = **detector → for each box → RTMPose**.

### Avoiding the second detector (bottom-up / single-stage)

- **RTMO** (Apache-2.0, one-stage). Its paper notes it "matches RTMPose in speed with approximately four people using ONNXRuntime, and becomes quicker with two or more people when utilizing TensorRT FP16." RTMO-l attains 74.8% AP and 141 FPS on a single V100. **Its published latencies are GPU-only (V100)** — benchmark CPU yourself.
- **MoveNet MultiPose Lightning** — one model, up to 6 people, 17 keypoints, input 256×256, ONNX via `Xenova/movenet-multipose-lightning`. Single-pose Lightning input is 192×192, Thunder 256×256, output `[1,1,17,3]` as (y, x, score) normalised 0–1.

### RF-DETR Keypoint path (future option)

```bash
pip install "rfdetr[train,onnx]>=1.8.3" "supervision>=0.29.1"
```
Train with `RFDETRKeypointPreview` on a COCO-Keypoint dataset, then `model.export(format="onnx")` (Roboflow says the ONNX path is "more stable and better tested" than TFLite). As of mid-2026 there are **no pretrained pose weights** — you must fine-tune — and the class is still literally named `...Preview`.

### MediaPipe path (fallback)

Download `pose_landmarker_lite/full/heavy.task` from Google AI Edge, or use the ONNX conversion `opencv/pose_estimation_mediapipe` on Hugging Face (Apache-2.0). 33 landmarks, single pose per crop.

---

## 4. Pre-processing and post-processing (SimCC)

This is the part most guides skip. **RTMPose uses SimCC decoding, not heatmaps.** SimCC treats keypoint localization as two independent 1-D classification tasks — one for X, one for Y. The model outputs `simcc_x (K, Wx)` and `simcc_y (K, Wy)`, where `Wx = input_w × simcc_split_ratio` and `simcc_split_ratio = 2.0`. Take the argmax of each, divide by 2.0, then map back to image coordinates.

### Preprocessing

```python
import cv2, numpy as np

MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
STD  = np.array([58.395, 57.12, 57.375], dtype=np.float32)

def bbox_xyxy2cs(bbox, padding=1.25):
    x1, y1, x2, y2 = bbox
    center = np.array([(x1+x2)/2, (y1+y2)/2], dtype=np.float32)
    scale  = np.array([x2-x1, y2-y1], dtype=np.float32) * padding
    return center, scale

def top_down_affine(input_size, center, scale, img):
    w, h = input_size            # e.g. (192, 256)
    aspect = w / h
    bw, bh = scale
    if bw > aspect * bh:
        bh = bw / aspect
    else:
        bw = bh * aspect
    scale = np.array([bw, bh], dtype=np.float32)
    warp_size = (int(w), int(h))
    src = np.zeros((3, 2), np.float32)
    dst = np.zeros((3, 2), np.float32)
    src[0] = center
    src[1] = center + np.array([0, -scale[1]*0.5], np.float32)
    src[2] = center + np.array([-scale[0]*0.5, 0], np.float32)
    dst[0] = [w*0.5, h*0.5]
    dst[1] = [w*0.5, 0]
    dst[2] = [0, h*0.5]
    M = cv2.getAffineTransform(src, dst)
    out = cv2.warpAffine(img, M, warp_size, flags=cv2.INTER_LINEAR)
    return out, scale

def preprocess(img, bbox, input_size=(192, 256)):
    center, scale = bbox_xyxy2cs(bbox)
    resized, scale = top_down_affine(input_size, center, scale, img)
    x = (resized.astype(np.float32) - MEAN) / STD
    x = x.transpose(2, 0, 1)[None]          # NCHW
    return x, center, scale
```

### Postprocessing (SimCC decode)

```python
def get_simcc_maximum(simcc_x, simcc_y):
    # simcc_x: (K, Wx), simcc_y: (K, Wy)
    x_locs = np.argmax(simcc_x, axis=1).astype(np.float32)
    y_locs = np.argmax(simcc_y, axis=1).astype(np.float32)
    locs = np.stack([x_locs, y_locs], axis=-1)       # (K, 2)
    max_x = np.amax(simcc_x, axis=1)
    max_y = np.amax(simcc_y, axis=1)
    scores = 0.5 * (max_x + max_y)
    locs[scores <= 0.] = -1
    return locs, scores

def postprocess(outputs, model_input_size, center, scale, simcc_split_ratio=2.0):
    simcc_x, simcc_y = outputs                        # each (1, K, W)
    locs, scores = get_simcc_maximum(simcc_x[0], simcc_y[0])
    keypoints = locs / simcc_split_ratio
    w, h = model_input_size
    keypoints = keypoints / [w, h] * scale
    keypoints = keypoints + center - scale / 2
    return keypoints, scores        # (K,2) image coords, (K,) confidences
```

Filter with `scores > 0.3` (tune on your footage).

**COCO-17 keypoint order:** 0 nose, 1–2 eyes, 3–4 ears, 5–6 shoulders, 7–8 elbows, 9–10 wrists, 11–12 hips, 13–14 knees, 15–16 ankles.

---

## 5. The new pose service

`backend/services/pose_estimator.py` mirrors your existing `AsyncDetector` pattern: one decoupled worker thread, newest-frame-wins, shares the camera's latest frame with the face detector (camera read once), runs at a lower cadence than display, and reuses the ONNX Runtime session options already configured.

> **Note:** ONNX Runtime often ignores `OMP_NUM_THREADS` in modern builds. Set `intra_op_num_threads` explicitly in `SessionOptions` — that is the master switch.

```python
import threading, time, os
import numpy as np, onnxruntime as ort

def make_session(model_path, num_threads, providers):
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.intra_op_num_threads = num_threads
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return ort.InferenceSession(model_path, sess_options=so, providers=providers)

class PoseEstimator(threading.Thread):
    def __init__(self, det_path, pose_path, providers, num_threads=None, interval=0.15):
        super().__init__(daemon=True)
        n = num_threads or int(os.getenv("OMP_NUM_THREADS", os.cpu_count() or 2))
        self.det  = make_session(det_path,  n, providers)
        self.pose = make_session(pose_path, n, providers)
        self._latest = None
        self._lock = threading.Lock()
        self._result = []              # list of (bbox, keypoints, scores)
        self._interval = interval      # ~6-7 Hz on CPU; 15-20 Hz on GPU
        self._running = True

    def submit(self, frame):           # called by FrameReader; never blocks
        with self._lock:
            self._latest = frame

    def get(self):
        with self._lock:
            return list(self._result)

    def stop(self):
        self._running = False

    def run(self):
        while self._running:
            with self._lock:
                frame = None if self._latest is None else self._latest.copy()
            if frame is None:
                time.sleep(0.005)
                continue
            t0 = time.time()
            boxes = self._detect_people(frame)      # YOLOX / RTMDet decode
            out = []
            for b in boxes:
                x, c, s = preprocess(frame, b)
                sx, sy = self.pose.run(None, {self.pose.get_inputs()[0].name: x})
                kpts, sc = postprocess((sx, sy), (192, 256), c, s)
                out.append((b, kpts, sc))
            with self._lock:
                self._result = out
            dt = time.time() - t0
            time.sleep(max(0.0, self._interval - dt))
```

**Important:** `providers` must come from your existing `runtime_service.py` toggle (AUTO / GPU / CPU) so the pose model honours the same execution provider as the face model. Do **not** hardcode `CPUExecutionProvider`.

The display loop (Thread 3) never calls the model — it just calls `pose.get()` and draws the last known skeletons, exactly like it already draws optical-flow-shifted face boxes.

---

## 6. Associating a skeleton with an identified face

Match each face box (which carries identity) to a skeleton using the skeleton's head keypoints (nose / eyes / ears / shoulders).

Two robust methods:

1. **IoU / containment** — build a small head-box around nose+eyes+ears; take the face box with highest IoU.
2. **Nearest-centroid** — compare face-box center to the skeleton's nose (or shoulder midpoint); pick the nearest within a threshold (e.g. < 0.5 × torso length).

Maintain **track IDs** across frames (greedy nearest-neighbour on skeleton centroids + a small motion gate).

**Carry identity forward when the face disappears** — critical for welders (helmet) and workers turning their back. Keep the last identity bound to the track for up to N seconds; drop it only when the track dies.

```python
def match_face_to_skeleton(face_boxes, skeletons):
    pairs = {}
    for si, (_, kpts, sc) in enumerate(skeletons):
        head_idx = [0, 1, 2, 3, 4]                    # nose, eyes, ears
        head = kpts[head_idx][sc[head_idx] > 0.3]
        if len(head) == 0:
            continue
        hc = head.mean(0)
        best, bestd = None, 1e9
        for fi, fb in enumerate(face_boxes):
            fc = np.array([(fb[0]+fb[2])/2, (fb[1]+fb[3])/2])
            d = np.linalg.norm(fc - hc)
            if d < bestd:
                bestd, best = d, fi
        if best is not None and bestd < 120:          # px; scale by torso if needed
            pairs[si] = best
    return pairs
```

---

## 7. Rolling buffer + Phase-0 rule classifier

Keep a per-track deque of the last ~30 frames (≈1.5 s at 20 Hz). **Normalise everything by torso length** (shoulder-to-hip distance) so results don't depend on distance or zoom.

```python
from collections import deque, Counter
import numpy as np

L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 5, 6, 7, 8, 9, 10
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 11, 12, 13, 14, 15, 16
NOSE = 0

def torso_len(kp):
    sh  = (kp[L_SH] + kp[R_SH]) / 2
    hip = (kp[L_HIP] + kp[R_HIP]) / 2
    return max(np.linalg.norm(sh - hip), 1e-3)

def angle(a, b, c):                       # angle at b, in degrees
    ba, bc = a - b, c - b
    cos = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-6)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))

class Track:
    def __init__(self):
        self.buf = deque(maxlen=30)

    def add(self, kp, sc):
        self.buf.append((kp.copy(), sc.copy()))

    def features(self):
        kps = [k for k, _ in self.buf]
        if len(kps) < 5:
            return None
        T = torso_len(kps[-1])

        # motion energy: mean per-joint velocity, normalised by torso
        vel = [np.linalg.norm(kps[i] - kps[i-1], axis=1) for i in range(1, len(kps))]
        motion = float(np.mean(vel)) / T

        # wrist oscillation (hammering / sawing)
        wr_y = np.array([(k[L_WR][1] + k[R_WR][1]) / 2 for k in kps])
        wrist_osc = float(np.std(wr_y)) / T

        # elbow & knee angles (last frame)
        k = kps[-1]
        elbow = min(angle(k[L_SH], k[L_EL], k[L_WR]), angle(k[R_SH], k[R_EL], k[R_WR]))
        knee  = min(angle(k[L_HIP], k[L_KN], k[L_AN]), angle(k[R_HIP], k[R_KN], k[R_AN]))

        # torso lean from vertical
        sh  = (k[L_SH] + k[R_SH]) / 2
        hip = (k[L_HIP] + k[R_HIP]) / 2
        lean = angle(sh + np.array([0, -1.0]), hip, sh)

        # vertical hip displacement (lifting / bending)
        hip_y = np.array([(k2[L_HIP][1] + k2[R_HIP][1]) / 2 for k2 in kps])
        hip_disp = float(hip_y.max() - hip_y.min()) / T

        # centroid displacement (walking / patrolling)
        cen = np.array([k2[[L_HIP, R_HIP, L_SH, R_SH]].mean(0) for k2 in kps])
        centroid_disp = float(np.linalg.norm(cen[-1] - cen[0])) / T

        return dict(motion=motion, wrist_osc=wrist_osc, elbow=elbow,
                    knee=knee, lean=lean, hip_disp=hip_disp, centroid=centroid_disp)
```

### Per-role rule sets

Thresholds below are **starting points** — tune them on your own footage.

```python
def classify(role, f):
    if f is None:
        return "unknown"

    if role == "carpenter":
        if f["wrist_osc"] > 0.08 and f["motion"] > 0.05: return "working"   # hammer / saw
        if f["lean"] > 25 and f["motion"] > 0.03:        return "working"   # measuring / fitting
        if f["motion"] < 0.015:                          return "idle"
        return "working"

    if role == "welder":
        if f["knee"] < 140 and f["motion"] < 0.03 and f["lean"] > 15:
            return "working"                                                # steady crouch, torch
        if f["motion"] < 0.012:                          return "idle"
        return "working"

    if role == "security":
        if f["centroid"] > 0.6:                          return "working"   # patrolling
        if f["lean"] < 15 and f["motion"] < 0.02:        return "working"   # standing watch (alert)
        if f["motion"] < 0.01:                           return "idle"      # slouched / phone
        return "idle"

    if role == "laborer":
        if f["hip_disp"] > 0.15 or f["lean"] > 30:       return "working"   # lifting / bending
        if f["centroid"] > 0.5:                          return "working"   # carrying
        if f["motion"] < 0.015:                          return "idle"
        return "working"

    return "unknown"
```

**How to tune:** record 10–15 minutes per role, log each feature value alongside a ground-truth label you watch yourself, then pick each threshold at the value that best separates working from idle. A histogram per feature makes the split obvious.

---

## 8. Activity state machine with hysteresis

Raw per-frame labels flicker. Smooth with **N-of-M voting**, a **minimum dwell time**, and an **idle grace period** (2–5 min) so a legitimate pause isn't flagged.

```python
import time
from collections import deque, Counter

class ActivityFSM:
    def __init__(self, n=6, m=10, min_dwell=3.0, idle_grace=180.0):
        self.window = deque(maxlen=m)
        self.n, self.min_dwell, self.idle_grace = n, min_dwell, idle_grace
        self.state = "unknown"
        self.since = time.time()
        self.idle_start = None

    def update(self, raw):
        self.window.append(raw)
        cand, cnt = Counter(self.window).most_common(1)[0]
        now = time.time()

        if cand != self.state and cnt >= self.n and (now - self.since) >= self.min_dwell:
            if cand == "idle":
                self.idle_start = self.idle_start or now
                if now - self.idle_start < self.idle_grace:
                    return self.state           # still within grace — keep prior state
            else:
                self.idle_start = None
            self.state, self.since = cand, now

        if cand != "idle":
            self.idle_start = None
        return self.state
```

---

## 9. Database migration

Add these to the same `_run_migrations()` list in `backend/main.py`, following your existing auto-migration pattern.

```sql
CREATE TABLE IF NOT EXISTS worker_roles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  person_id INTEGER NOT NULL,
  role TEXT NOT NULL,                 -- carpenter | welder | security | laborer
  assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(person_id) REFERENCES persons(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_worker_roles_person ON worker_roles(person_id);

CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  person_id INTEGER,
  person_name TEXT,
  role TEXT,
  activity TEXT,                      -- working | idle | unknown (+ optional sub-label)
  state TEXT,                         -- smoothed FSM state
  confidence REAL,
  camera_source TEXT,
  started_at TIMESTAMP,
  ended_at TIMESTAMP,
  FOREIGN KEY(person_id) REFERENCES persons(id)
);
CREATE INDEX IF NOT EXISTS ix_activity_person_time ON activity_logs(person_id, started_at);
CREATE INDEX IF NOT EXISTS ix_activity_time ON activity_logs(started_at);
```

> **Log state transitions (start/end rows), not every frame.** Otherwise the DB grows by millions of rows per day.

---

## 10. New FastAPI router

`backend/routers/activity.py`:

```python
from fastapi import APIRouter, Query
from pydantic import BaseModel
from typing import Optional, List

router = APIRouter(prefix="/api/activity", tags=["activity"])

class LiveActivity(BaseModel):
    person_id: int
    person_name: str
    role: str
    activity: str
    confidence: float
    camera_source: str

class TimelineItem(BaseModel):
    activity: str
    started_at: str
    ended_at: Optional[str]
    confidence: float

class ProductivitySummary(BaseModel):
    person_id: int
    person_name: str
    role: str
    working_seconds: int
    idle_seconds: int
    working_pct: float

class RoleAssign(BaseModel):
    person_id: int
    role: str

@router.get("/live", response_model=List[LiveActivity])
def live_activity(): ...

@router.get("/timeline/{person_id}", response_model=List[TimelineItem])
def timeline(person_id: int, start: str, end: str): ...

@router.get("/summary", response_model=List[ProductivitySummary])
def summary(start: str, end: str, role: Optional[str] = None): ...

@router.post("/roles")
def assign_role(body: RoleAssign): ...

@router.get("/roles")
def list_roles(): ...

@router.delete("/roles/{person_id}")
def delete_role(person_id: int): ...

@router.get("/export")
def export(fmt: str = Query("csv"), start: str = "", end: str = ""): ...
```

Register with `app.include_router(activity.router)` in `backend/main.py`, exactly like your other routers. Reuse your existing CSV/Excel/PDF export helpers for `/export`.

---

## 11. Frontend integration

### Where to draw the skeleton — server-side vs client-side

Your streams are **MJPEG** (`GET /stream/{id}`). Two options:

| Approach | Pros | Cons | Verdict |
|---|---|---|---|
| **Server-side drawing** on the frame (like your existing face boxes) | Simplest; consistent with current architecture; works in any `<img>` | Slightly more CPU/GPU on the server | ✅ **Recommended** |
| Client-side SVG overlay | Crisper lines, toggleable | Needs a separate keypoint websocket/poll; pixel-perfect alignment with MJPEG is fiddly and drifts | ❌ Skip |

Draw the skeleton and an activity badge onto the frame in the display loop, before JPEG encoding. Badge colours: green **WORKING**, amber **IDLE**, grey **—**.

### New / modified views

- **`frontend/src/views/ActivityDashboard.jsx`** — per-person working% bars + timeline. Fetch `/api/activity/summary` and `/api/activity/timeline/{id}`.
- **`frontend/src/views/PersonsList.jsx`** — add a role dropdown per person → `POST /api/activity/roles`.
- **`frontend/src/App.jsx`** — register the `/activity` route and sidebar item, exactly like `AttendanceReport`.

---

## 12. Run and test end to end

```bash
# 1. dependencies (GPU build — see Appendix B)
pip uninstall -y onnxruntime
pip install onnxruntime-gpu opencv-python numpy

# 2. put models here (git-ignored, like buffalo_sc)
mkdir -p models/pose
# download & unzip the YOLOX-nano + RTMPose-m bundles into models/pose/*.onnx

# 3. .env additions
echo "POSE_ENABLED=true"                            >> .env
echo "POSE_DET_MODEL=models/pose/yolox_nano.onnx"   >> .env
echo "POSE_MODEL=models/pose/rtmpose_m.onnx"        >> .env
echo "POSE_INTERVAL=0.08"                           >> .env   # 0.15 on CPU, 0.08 on GPU
echo "IDLE_GRACE_SECONDS=180"                       >> .env
```

### Standalone test script (verify ONNX works before touching the app)

```python
import cv2, numpy as np, onnxruntime as ort, time

img  = cv2.imread("test.jpg")
pose = ort.InferenceSession("models/pose/rtmpose_m.onnx",
                            providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
print("providers:", pose.get_providers())

x, c, s = preprocess(img, [0, 0, img.shape[1], img.shape[0]])
t = time.time()
sx, sy = pose.run(None, {pose.get_inputs()[0].name: x})
print("ms", (time.time() - t) * 1000)

kp, sc = postprocess((sx, sy), (192, 256), c, s)
for (px, py), cf in zip(kp, sc):
    if cf > 0.3:
        cv2.circle(img, (int(px), int(py)), 3, (0, 255, 0), -1)
cv2.imwrite("out.jpg", img)
```

### Expected performance

Published CPU figures (RTMPose paper, i7-11700, 1 thread, per person): RTMPose-t ~3.2 ms, RTMPose-s ~4.5 ms, RTMPose-m ~11 ms pose-only; full RTMDet-nano + RTMPose-m pipeline ~26 ms. RTMPose-m reaches "90+ FPS on an Intel i7-11700 CPU" pose-only.

**On CPU** (for reference — you are going GPU):

| Cameras | Result |
|---|---|
| 1 | 25–30 fps display holds comfortably |
| 2 | OK with lower pose cadence |
| 4 | Drop to RTMPose-s, `POSE_INTERVAL` 0.25 |
| 6 | CPU saturates — GPU needed |

**On GPU** — see Appendix B. Benchmark: wrap `pose.run` in a timer and log p50/p95 per camera on the real target machine.

---

## 13. Packaging

- Add ONNX files to PyInstaller `datas` in each spec, like the buffalo packs:
  ```python
  datas += [("models/pose/rtmpose_m.onnx", "models/pose"),
            ("models/pose/yolox_nano.onnx", "models/pose")]
  ```
- The onnxruntime native-DLL problem is common under PyInstaller ("DLL Load Failed When Importing onnxruntime_pybind11_state"). Fix with `--collect-all onnxruntime` on the CLI, or in the spec:
  ```python
  from PyInstaller.utils.hooks import collect_all
  datas2, bins2, hidden2 = collect_all('onnxruntime')
  ```
  and merge into `datas` / `binaries` / `hiddenimports`. Add hidden imports `onnxruntime`, `onnxruntime.capi`, `onnxruntime.capi._pybind_state`.
- Add the pose pack to the existing GitHub release used by CI:
  ```bash
  gh release upload models-v1 models/pose/pose_pack.zip
  ```
  and have CI fetch + unzip into `models/pose/`.
- **GPU builds:** see Appendix B.5 for the CUDA bundling decision.

---

## 14. Phase 2 — training a real classifier

Once rules plateau, train a small **TCN or LSTM** on recorded keypoint sequences. **Store keypoints, not video.**

- **Dataset format:** one `.npy` per clip, shape `(T, 17, 3)` (x, y, conf) + a label + a `worker_id`. Normalise by torso length; centre on hip midpoint.
- **Split BY WORKER, not by clip** — otherwise the model memorises a person's gait and accuracy is misleadingly high. This is the standard cross-subject protocol in skeleton HAR.
- **Augment:** horizontal flip (swap L/R joint indices), small rotation/scale jitter, temporal crop, joint dropout, Gaussian coordinate noise.

```python
import torch, torch.nn as nn

class TCN(nn.Module):
    def __init__(self, in_ch=51, classes=3):        # 17 joints × 3
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(in_ch, 64, 3, padding=1), nn.ReLU(), nn.BatchNorm1d(64),
            nn.Conv1d(64, 64, 3, padding=2, dilation=2), nn.ReLU(), nn.BatchNorm1d(64),
            nn.AdaptiveAvgPool1d(1))
        self.fc = nn.Linear(64, classes)

    def forward(self, x):                            # x: (B, 51, T)
        return self.fc(self.net(x).squeeze(-1))

# export to ONNX so it loads next to RTMPose
model.eval()
dummy = torch.randn(1, 51, 30)
torch.onnx.export(model, dummy, "models/pose/activity_tcn.onnx",
                  input_names=["seq"], output_names=["logits"],
                  dynamic_axes={"seq": {0: "batch", 2: "time"}},
                  opset_version=17)
```

Load it in ONNX Runtime alongside RTMPose, feed it the same rolling buffer, argmax the logits, then run the result through the same FSM.

For a bigger step later, **ST-GCN** is the standard graph model for skeleton HAR; construction-site ST-GCN studies report 79%–99% depending on class count and data quality.

### Realistic accuracy expectations

| Clips per class | Expected | Notes |
|---|---|---|
| ~100 | ~60–70% | Overfits; prototype only |
| ~300 | ~75–85% | On clean, well-separated classes |
| ~1000 | ~88–95% | For well-separated activities; confusable pairs (idle-standing vs alert-standing) stay lower |

*Extrapolated from published skeleton-HAR literature, not measured on your data.*

---

## 15. Common failure modes and fixes

| Problem | Fix |
|---|---|
| **Occlusion by workbenches / machinery** | Rely on upper-body keypoints; drop low-confidence joints; widen the FSM window |
| **Welding helmet breaks face ID** | Carry identity forward on the track; fall back to last-known identity + station location; consider a PPE detector later |
| **Camera placement conflict** (face-forward chest-height vs full-body) | Use two views if possible, or mount higher/wider; prioritise full-body for activity and accept face ID only when workers face the camera |
| **Lighting / welding-arc glare** | Auto-exposure lock or HDR camera; skip frames with blown-out regions; body7-trained RTMPose handles varied lighting reasonably |
| **Class imbalance** | Class weights / focal loss in Phase 2 |
| **Compute saturation** (face + pose together) | Raise `POSE_INTERVAL`, use RTMPose-s, stagger per-camera pose so not all cameras fire the same tick |
| **Skeleton flicker** | EMA smoothing on keypoints + confidence gating |

---

## 16. Ethics and Indian law

India's **DPDP Act 2023** is now operational. The **DPDP Rules 2025 were notified by MeitY on 13 November 2025** via Gazette **G.S.R. 846(E)** under Section 40 of the Act. Rollout is phased:

- Rules 1, 2 and 17–21 — effective immediately
- Consent Manager rule — from 13 Nov 2026
- **Comprehensive Data Fiduciary duties (notice, security safeguards, breach notification) — enforceable 13 May 2027**

Body-posture data tied to an identified worker **is personal data**, and CyberJoar / the deploying employer is the **Data Fiduciary**.

### Practical duties

- **Notice + consent** — post visible "under CCTV / monitoring" signage and give each worker a plain-language notice (English or an Eighth-Schedule language) describing what is collected and why. Get consent, ideally on a standalone form separate from the employment contract.
- **Purpose limitation + data minimisation** — use it for aggregate productivity/safety analytics, not individual punitive surveillance. **Store keypoints, not raw video.** Keep dashboards role/aggregate-first.
- **Security + rights** — restrict access using your existing role system; allow access/correction/erasure requests; publish a grievance contact.
- **No private areas** — restrooms, changing rooms are prohibited.

Enforcement is by the **Data Protection Board of India** (constituted 13 Nov 2025; appeals to TDSAT, then the Supreme Court). Penalties under the Schedule to the Act reach **up to ₹250 crore** for failure to take reasonable security safeguards (Section 8(5)) and a separate **up to ₹200 crore** for failure to notify a breach (Section 8(6)). *Puttaswamy* sets the three-fold test — legality, necessity, proportionality — so monitoring is lawful when disclosed, necessary and proportionate.

> This is a summary for planning, not legal advice. Get a qualified Indian data-protection lawyer to review your notices and consent forms before deployment.

---

## 17. Phased checklist / timeline

| Week | Deliverable |
|---|---|
| **1** | Standalone RTMPose ONNX test script working on images; confirm latency on the target machine |
| **2** | `pose_estimator.py` thread + face↔skeleton fusion; draw skeleton server-side |
| **3** | Rolling buffer + rule classifier + FSM; `worker_roles` / `activity_logs` migration; role UI |
| **4** | `activity.py` router + `ActivityDashboard.jsx` + exports |
| **5** | Packaging (PyInstaller datas + onnxruntime collect-all, CI model pack), multi-camera benchmarking, threshold tuning |
| **6+** | Collect labelled keypoint clips; train Phase-2 TCN; swap in when it beats the rules |

---

## 18. Copy-pasteable build prompt

Paste the block below into Claude Code (or a similar agentic coding tool) inside your PECHAAN repo.

---

> **PROJECT**: Add pose-estimation-based activity recognition ("PECHAAN 2.0") to an existing FastAPI + React face-recognition app. Work incrementally; do not break existing face recognition.
>
> **EXISTING STACK**: Python 3.10+, FastAPI/uvicorn backend; ONNX Runtime inference with a runtime EP toggle (AUTO/GPU/CPU) stored in `instance/runtime_settings.json` and served by `backend/services/runtime_service.py`; InsightFace buffalo_sc models (SCRFD det_500m + MobileFaceNet w600k_mbf, 512-dim embeddings). Four-thread-per-camera pipeline: FrameReader (newest-frame-wins), AsyncDetector (face det+recog), Display loop (Lucas-Kanade optical flow, 25-30 fps), Log Worker (async SQLite). Backend layout: `backend/main.py` (has `_run_migrations()`), `config.py` (.env loader incl. OMP_NUM_THREADS), `database.py`, `models.py` (Pydantic), `schemas.py` (table defs), `init_db.py`, `logging_config.py`; `routers/` (cameras, config, detections, persons, recognition, reports, streams); `services/` (camera, detector, recognizer, tracker, runtime_service). Frontend: React+Vite, `frontend/src/views/*` (LiveFeed.jsx, AttendanceReport.jsx, PersonsList.jsx, Register.jsx…), MJPEG streams via `GET /stream/{id}`, Vite proxies `/api` to :8000. SQLite tables: persons, person_history, face_embeddings, detection_logs. New columns are added at startup via `_run_migrations()`. Packaging: PyInstaller+Electron specs per OS (windows-exe/, linux-deb/, mac-dmg/) plus a build-desktop.yml CI; `models/` is git-ignored and fetched from a `models-v1` GitHub release, bundled via PyInstaller `datas`.
>
> **GOAL**: On the same camera frame already used for face recognition, run a person detector (YOLOX-nano/RTMDet-nano) + RTMPose-m (Apache-2.0, SimCC ONNX) via ONNX Runtime, associate each skeleton with an identified face, classify each worker as working/idle using role-specific rules + a hysteresis state machine, log state transitions, and show it in the UI. Role comes from identity via a new `worker_roles` table (carpenter/welder/security/laborer).
>
> **CREATE**:
> - `backend/services/pose_estimator.py`: a daemon thread mirroring `AsyncDetector` — newest-frame-wins `submit()`, non-blocking `get()`, runs det+pose every `POSE_INTERVAL` seconds. Build ONNX sessions with `intra_op_num_threads` = OMP_NUM_THREADS, `inter_op_num_threads=1`, `ORT_ENABLE_ALL`, and **providers taken from runtime_service** (do NOT hardcode CPU). Include RTMPose SimCC preprocess (mean [123.675,116.28,103.53], std [58.395,57.12,57.375], top-down affine warp to 192×256, NCHW) and postprocess (argmax simcc_x/simcc_y ÷ 2.0, map back to image coords). Copy the math from rtmlib (Apache-2.0). Include a YOLOX/RTMDet decode for the person boxes. On GPU, batch all person crops into one inference call.
> - `backend/services/activity_classifier.py`: rolling per-track keypoint deque (maxlen 30), torso-normalised features (motion energy, wrist oscillation, elbow/knee angles, torso lean, hip vertical displacement, centroid displacement), per-role `classify(role, features)`, and an `ActivityFSM` (N-of-M vote, min dwell, configurable idle grace `IDLE_GRACE_SECONDS`). Include the face↔skeleton association helper.
> - `backend/routers/activity.py`: endpoints `/api/activity/live`, `/timeline/{person_id}`, `/summary`, `POST/GET/DELETE /roles`, `/export` (reuse existing CSV/Excel/PDF export helpers). Pydantic models LiveActivity, TimelineItem, ProductivitySummary, RoleAssign.
> - `frontend/src/views/ActivityDashboard.jsx`: per-person working% bars + a timeline; fetch `/api/activity/summary` and `/timeline`.
>
> **MODIFY**:
> - `backend/main.py`: add `worker_roles` and `activity_logs` `CREATE TABLE IF NOT EXISTS` + indexes to `_run_migrations()`; `include_router(activity.router)`; start a `PoseEstimator` per camera and feed it the SAME frame the face detector receives.
> - `backend/config.py`: add `POSE_ENABLED`, `POSE_DET_MODEL`, `POSE_MODEL`, `POSE_INTERVAL`, `IDLE_GRACE_SECONDS`.
> - Display loop / stream drawing: draw skeleton + green/amber activity badge next to the existing face box (server-side, before JPEG encode).
> - `frontend/src/views/PersonsList.jsx`: add a role dropdown per person → `POST /api/activity/roles`.
> - `frontend/src/App.jsx`: register `/activity` route + sidebar item like `AttendanceReport`.
> - PyInstaller specs: add pose ONNX files to `datas`; add `collect_all('onnxruntime')` and hidden imports `onnxruntime.capi._pybind_state`; CI fetches the pose pack from the `models-v1` release.
>
> **CONVENTIONS**: match existing code style, router prefix pattern, Pydantic model style, async SQLite logging (log transitions only, never per-frame), and the runtime EP toggle. Keep everything 100% offline, no telemetry.
>
> **DO NOT BREAK**: existing face detection/recognition, the four-thread pipeline, MJPEG streaming, existing routers/tables/migrations, offline packaging. Pose must run in its own thread and never block the display loop. If `POSE_ENABLED=false`, the app must behave EXACTLY as before. Keep a working CPU fallback if CUDA is unavailable.
>
> **ACCEPTANCE CRITERIA**: (1) with `POSE_ENABLED=false`, zero behavioural change; (2) with it true, LiveFeed shows skeletons + activity badges while holding 25-30 fps display; (3) assigning a role in PersonsList persists to `worker_roles`; (4) ActivityDashboard shows working% for a date range; (5) `activity_logs` gets transition rows, not per-frame spam; (6) app still builds into .exe/.deb/.dmg with pose models bundled and runs fully offline; (7) if the GPU/driver is missing, the app logs a clear warning and falls back to CPU instead of crashing.
>
> **ORDER OF IMPLEMENTATION**: (1) migrations + config; (2) `pose_estimator.py` + standalone test on one image; (3) wire PoseEstimator into one camera, draw skeletons; (4) face↔skeleton association; (5) `activity_classifier.py` + FSM; (6) `activity.py` router; (7) frontend dashboard + role UI + route; (8) packaging. Test after each step.

---

# Appendix A — Free Models Only (₹0)

**Every model in the recommended pipeline is free, open-source, and commercially usable in a closed-source product.** You pay nothing for any model, weight file, or runtime. Total software licence cost: **₹0**.

## A.1 Models you will actually use — all FREE

| # | Model | Job in the pipeline | Licence | Cost | Where to get it |
|---|---|---|---|---|---|
| 1 | **YOLOX-nano** (HumanArt+COCO) | Person detector (finds each worker's box) | Apache-2.0 | **Free** | `download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/` |
| 2 | **RTMDet-nano** | Alternative person detector | Apache-2.0 | **Free** | OpenMMLab / rtmlib releases |
| 3 | **RTMPose-s / -m / -l** ⭐ | Pose estimation (17 or 26 keypoints) | Apache-2.0 | **Free** | OpenMMLab ONNX SDK zips |
| 4 | **RTMO-s / -m / -l** | One-stage pose (no separate detector) — good on GPU | Apache-2.0 | **Free** | OpenMMLab / rtmlib |
| 5 | **MediaPipe Pose Landmarker** | Fallback, 33 keypoints, single person | Apache-2.0 | **Free** | Google AI Edge / HF `opencv/pose_estimation_mediapipe` |
| 6 | **MoveNet Lightning / Thunder / MultiPose** | Ultra-light fallback | Apache-2.0 | **Free** | TF Hub / HF `Xenova/movenet-multipose-lightning` |
| 7 | **ViTPose** | Max-accuracy option (GPU only) | Apache-2.0 | **Free** | HF / OpenMMLab |
| 8 | **HRNet / Lite-HRNet** | Offline batch accuracy option | MIT | **Free** | OpenMMLab |
| 9 | **RF-DETR Keypoint** | Future custom-skeleton option (still Preview) | Apache-2.0 | **Free** | `pip install rfdetr` |
| 10 | **ST-GCN / 2s-AGCN / MS-G3D** | Phase-3 skeleton action classifier | BSD / Apache-2.0 | **Free** | mmaction2 |
| 11 | **Your own TCN / LSTM** | Phase-2 activity classifier | Yours | **Free** | You train it |
| 12 | **InsightFace buffalo_sc / buffalo_l** | Face det + recog (already in PECHAAN) | MIT (code) | **Free** | Already bundled |

⭐ = the one to actually build on.

## A.2 Free supporting software — also ₹0

| Software | Purpose | Licence | Cost |
|---|---|---|---|
| ONNX Runtime / onnxruntime-gpu | Inference engine | MIT | Free |
| PyTorch | Phase-2 training only (not shipped) | BSD-3 | Free |
| OpenCV | Image processing | Apache-2.0 | Free |
| FastAPI + Uvicorn | Backend | MIT | Free |
| React + Vite + Electron | Frontend + desktop app | MIT | Free |
| SQLite | Database | Public domain | Free |
| `rtmlib` | Reference pre/post-processing code | Apache-2.0 | Free |
| MMPose / MMDeploy | ONNX conversion (dev machine only) | Apache-2.0 | Free |
| CVAT (self-hosted) | Labelling tool for Phase 2 | MIT | Free |
| CUDA Toolkit + cuDNN | GPU runtime | NVIDIA EULA (free to use) | Free |
| Ubuntu 22.04 / 24.04 LTS | OS | GPL | Free |

## A.3 Paid / restricted — DO NOT USE

| Thing | Why avoid | Cost |
|---|---|---|
| **YOLOv8 / YOLO11 / YOLO26-Pose** (Ultralytics) | AGPL-3.0 — forces you to open-source **all of PECHAAN**, or buy an Enterprise licence | Enterprise licence is quote-only (not publicly listed) — expect a recurring annual fee |
| **Roboflow hosted training / annotation (paid tiers)** | Optional convenience only; the RF-DETR *model* itself is free | USD subscription |
| **CVAT.ai cloud** | Self-hosted CVAT is free and does the same job | Subscription |
| **Windows 11 Pro licence** | Only if the customer insists on Windows | ₹12,000 – ₹18,000 per machine |

> **Bottom line:** stick to rows 1–12 in A.1 and you spend **₹0 on models and software**. Your entire cost is **hardware**.

---

# Appendix B — System Requirements (GPU Deployment)

You are deploying on GPU. That removes almost every performance limit discussed earlier and lets you use bigger, more accurate models.

## B.1 What changes when you move to GPU

**1. Install `onnxruntime-gpu`, not `onnxruntime`.** They conflict — uninstall the CPU one first:
```bash
pip uninstall -y onnxruntime
pip install onnxruntime-gpu
```

**2. Your existing runtime toggle already handles this.** Set runtime mode to `AUTO` or `GPU` in Admin → System Settings; `runtime_service.py` picks `CUDAExecutionProvider`. Pass the same providers into `PoseEstimator` — do not hardcode CPU.

**3. Batch the person crops.** Instead of calling RTMPose once per worker, stack all detected crops into one batch `(N, 3, 256, 192)` and run a single inference. **This is the single biggest GPU speed win.**

**4. You can size up.** Use **RTMPose-m or RTMPose-l @ 384×288** instead of RTMPose-s. Accuracy goes up, latency stays fine.

**5. Consider RTMO** (one-stage, no separate person detector). Its paper notes it "matches RTMPose in speed with approximately four people using ONNXRuntime, and becomes quicker with two or more people when utilizing TensorRT FP16" — so with many workers in frame on GPU, RTMO wins.

**6. Lower `POSE_INTERVAL`.** On CPU you ran pose at ~6–7 Hz. On GPU run 15–20 Hz — this makes motion features (wrist oscillation, motion energy) much more reliable.

**7. Optional 2–3× more speed: TensorRT.** Convert the ONNX to a TensorRT engine and use `TensorrtExecutionProvider`. Do this only after CUDA works — TensorRT engines are hardware-specific and must be rebuilt per GPU model, which complicates your installer.

**8. Cap VRAM per session** so pose and face don't fight over memory:
```python
providers = [("CUDAExecutionProvider", {
    "device_id": 0,
    "gpu_mem_limit": 2 * 1024**3,          # 2 GB cap for this session
    "cudnn_conv_algo_search": "HEURISTIC",
    "arena_extend_strategy": "kSameAsRequested",
}), "CPUExecutionProvider"]
```

## B.2 VRAM budget (rough, FP32)

| Component | VRAM per camera |
|---|---|
| SCRFD face detection (existing) | ~250 – 400 MB |
| MobileFaceNet recognition (existing) | ~150 – 250 MB |
| YOLOX-nano person detector | ~200 – 350 MB |
| RTMPose-m @ 256×192 (batch 4) | ~500 – 800 MB |
| ORT CUDA arena overhead | ~300 – 500 MB (shared) |
| **Total per camera** | **≈ 1.2 – 1.8 GB** |

> **Rule of thumb: ~1.5 GB VRAM per camera.**
> 8 GB → 4 cameras · 12 GB → 6–8 · 16 GB → 8–10 · 24 GB → 14–16
> Using FP16 roughly halves this.

## B.3 Hardware tiers

### Tier 1 — Development / Pilot (1–2 cameras)

| Part | Spec |
|---|---|
| **GPU** | **NVIDIA RTX 3050 8 GB** or **RTX 4060 8 GB** (min 8 GB VRAM, CUDA compute ≥ 7.5) |
| CPU | Intel i5-12400 / AMD Ryzen 5 5600 (6 cores) |
| RAM | 16 GB DDR4 |
| Storage | 512 GB NVMe SSD |
| PSU | 550–650 W 80+ Bronze |
| OS | Ubuntu 22.04 LTS or Windows 11 |

### Tier 2 — Production Warehouse (4–8 cameras) ← **recommended for you**

| Part | Spec |
|---|---|
| **GPU** | **NVIDIA RTX 4060 Ti 16 GB** or **RTX 4070 12 GB** |
| CPU | Intel i7-13700 / AMD Ryzen 7 7700 (8+ cores — still needed to decode 8 RTSP streams) |
| RAM | 32 GB DDR4/DDR5 |
| Storage | 1 TB NVMe SSD (snapshots + keypoint logs) |
| Network | Gigabit LAN + PoE switch for IP cameras |
| PSU | 750 W 80+ Gold |
| Cooling | Good airflow — this box runs 24/7 |
| UPS | 1 kVA |
| OS | Ubuntu 22.04 LTS (recommended) or Windows 11 Pro |

### Tier 3 — Large Site (12–16+ cameras)

| Part | Spec |
|---|---|
| **GPU** | **RTX 4090 24 GB** or **RTX A4000 16 GB** (A-series = better for 24/7, blower cooling, workstation drivers) |
| CPU | Intel i9-14900 / Ryzen 9 7950X / Xeon E-2400 |
| RAM | 64 GB |
| Storage | 2 TB NVMe + 4 TB HDD for archives |
| PSU | 1000 W 80+ Gold |
| UPS | 2 kVA |
| OS | Ubuntu 22.04 LTS Server |

### Edge option — per-station box (1–2 cameras, no PC)

| Part | Spec |
|---|---|
| **Device** | **NVIDIA Jetson Orin Nano 8 GB** (~40 TOPS) or **Jetson Orin NX 16 GB** (~100 TOPS) |
| Storage | 256 GB NVMe |
| OS | JetPack 6.x (Ubuntu-based) |
| Note | Use TensorRT here; ONNX Runtime GPU on Jetson needs a Jetson-specific build |

## B.4 Software stack (GPU)

| Layer | Version |
|---|---|
| NVIDIA driver | ≥ 550 (Linux) / ≥ 552 (Windows) |
| CUDA Toolkit | 12.x |
| cuDNN | 9.x |
| onnxruntime-gpu | Latest release matching your CUDA 12.x build |
| Python | 3.10 or 3.11 |
| Node.js | 18+ |

> ⚠️ **Always check the official ONNX Runtime CUDA compatibility matrix before installing.** ORT versions are pinned to specific CUDA/cuDNN combinations, and a mismatch is the single most common `CUDAExecutionProvider not available` error.

**Verify the GPU is actually being used:**
```python
import onnxruntime as ort
print(ort.get_available_providers())
# must contain 'CUDAExecutionProvider'
```
```bash
watch -n 1 nvidia-smi   # GPU util should rise when cameras are live
```

## B.5 Packaging warning for GPU builds

Your `.exe` / `.deb` bundles must handle CUDA. Two options:

| Option | Installer size | Trade-off | Verdict |
|---|---|---|---|
| **A. Require the customer to install NVIDIA driver + CUDA runtime** | ~500 MB | Needs a one-time setup step at the site | ✅ **Recommended** |
| **B. Bundle the CUDA/cuDNN DLLs** | ~3–4 GB | Must respect NVIDIA redistribution terms | Only if the site has zero internet |

Either way, **keep the CPU fallback working** — if the GPU is busy or the driver breaks, PECHAAN should degrade to CPU, not crash. Add a pre-flight check that shows a clear message when CUDA is missing.

## B.6 Training machine (Phase 2 — one-time, not at customer site)

| Part | Spec |
|---|---|
| GPU | RTX 4070 / 4080 / 4090 (12–24 GB) — or just use the Tier-2 box after hours |
| RAM | 32–64 GB |
| Storage | 1 TB NVMe |

Your Phase-2 TCN/LSTM is tiny — it trains in minutes on any of the above. **You do not need a separate training rig**; the deployment box is enough.

---

# Appendix C — Costing in INR

> **All prices are indicative Indian street prices as of mid-2026 and will vary by city, vendor, GST, and import duty. Get live quotes before purchase.**

## C.1 Software & models

| Item | Cost |
|---|---|
| All pose models (RTMPose, YOLOX, RTMO, MediaPipe, MoveNet) | **₹0** |
| ONNX Runtime, PyTorch, OpenCV, FastAPI, React, SQLite | **₹0** |
| CUDA, cuDNN, NVIDIA driver | **₹0** |
| Ubuntu 22.04 LTS | **₹0** |
| CVAT (self-hosted labelling) | **₹0** |
| **TOTAL SOFTWARE** | **₹0** |

*(Optional: Windows 11 Pro licence ₹12,000–18,000 per machine, only if the site insists on Windows.)*

## C.2 Tier 1 — Development / Pilot box (1–2 cameras)

| Part | Indicative INR |
|---|---|
| GPU — RTX 3050 8 GB | 20,000 – 25,000 |
| CPU — i5-12400 / Ryzen 5 5600 | 11,000 – 14,000 |
| Motherboard (B660 / B550) | 8,000 – 12,000 |
| RAM 16 GB DDR4 | 3,500 – 4,500 |
| NVMe SSD 512 GB | 3,500 – 4,500 |
| PSU 650 W 80+ Bronze | 5,000 – 7,000 |
| Cabinet + fans | 3,500 – 6,000 |
| **Subtotal** | **₹55,000 – ₹73,000** |

## C.3 Tier 2 — Production warehouse box (4–8 cameras) ← recommended

| Part | Indicative INR |
|---|---|
| GPU — RTX 4060 Ti 16 GB | 45,000 – 52,000 |
| CPU — i7-13700 / Ryzen 7 7700 | 26,000 – 38,000 |
| Motherboard (B760 / B650) | 12,000 – 18,000 |
| RAM 32 GB | 7,000 – 9,000 |
| NVMe SSD 1 TB | 6,000 – 8,000 |
| PSU 750 W 80+ Gold | 8,000 – 11,000 |
| Cabinet + cooling | 5,000 – 8,000 |
| UPS 1 kVA (24/7 uptime) | 5,000 – 8,000 |
| **Subtotal** | **₹1,14,000 – ₹1,52,000** |

## C.4 Tier 3 — Large site (12–16 cameras)

| Part | Indicative INR |
|---|---|
| GPU — RTX 4090 24 GB | 1,80,000 – 2,20,000 |
| *(or RTX A4000 16 GB — better for 24/7)* | *80,000 – 95,000* |
| CPU — i9 / Ryzen 9 | 45,000 – 58,000 |
| Motherboard (Z790 / X670) | 22,000 – 35,000 |
| RAM 64 GB DDR5 | 18,000 – 24,000 |
| NVMe 2 TB + HDD 4 TB | 18,000 – 24,000 |
| PSU 1000 W 80+ Gold | 13,000 – 18,000 |
| Cabinet + cooling | 8,000 – 12,000 |
| UPS 2 kVA | 12,000 – 18,000 |
| **Subtotal** | **₹3,16,000 – ₹4,09,000** |

## C.5 Edge / per-station option

| Part | Indicative INR |
|---|---|
| Jetson Orin Nano 8 GB dev kit | 45,000 – 58,000 |
| Jetson Orin NX 16 GB module + carrier | 90,000 – 1,20,000 |
| 256 GB NVMe + enclosure + PSU | 5,000 – 8,000 |

## C.6 Cameras & network (per camera)

| Item | Indicative INR |
|---|---|
| IP camera 2 MP PoE (CP Plus / Hikvision / Dahua) | 2,500 – 4,500 |
| IP camera 4 MP PoE (better for full-body pose) | 4,500 – 8,000 |
| Cat-6 cable + connectors + conduit per run | 1,500 – 4,000 |
| Mounting bracket + installation labour | 800 – 2,000 |
| **Per camera** | **₹5,000 – ₹14,000** |
| 8-port PoE switch (shared) | 5,000 – 9,000 |
| 16-port PoE switch (shared) | 12,000 – 20,000 |

> ⚠️ **Budget for extra / repositioned cameras.** Face recognition wants a face-forward chest-height camera; pose wants full-body visibility from higher up. These are often **not the same position**, so a site survey may add 30–50% more cameras than PECHAAN 1.0 needed.

## C.7 Recurring costs

| Item | Indicative INR / month |
|---|---|
| Electricity — Tier 2 box @ ~400 W, 24/7 (≈288 kWh) @ ₹7–9/unit | 2,000 – 2,600 |
| Electricity — Tier 3 box @ ~700 W, 24/7 | 3,500 – 4,500 |
| Internet (optional — system is offline; only for updates) | 800 – 1,500 |
| Cloud GPU for Phase-2 training (optional) | Colab Pro ≈ 900 · rented RTX 4090 ≈ ₹40–70/hour |

## C.8 One-time project costs (non-hardware)

| Item | Indicative INR |
|---|---|
| Phase-1 site survey (travel + time) | 10,000 – 30,000 |
| Data labelling — ~1,000 clips/role × 4 roles | 40,000 – 1,50,000 |
| Legal / DPDP compliance review (consent notices, policy) | 25,000 – 75,000 |
| Your own engineering time | *internal* |

## C.9 Total project cost — realistic scenarios

| Scenario | Hardware | Cameras | Software | **TOTAL** |
|---|---|---|---|---|
| **Dev / demo** (your desk, 2 cameras) | ₹55k – 73k | ₹10k – 28k | ₹0 | **₹65,000 – ₹1,01,000** |
| **Single warehouse pilot** (1 box, 6 cameras) | ₹1.14L – 1.52L | ₹30k – 84k + switch ₹5k–9k | ₹0 | **₹1,49,000 – ₹2,45,000** |
| **Full site** (1 box, 14 cameras) | ₹3.16L – 4.09L | ₹70k – 1.96L + switch ₹12k–20k | ₹0 | **₹3,98,000 – ₹6,25,000** |
| **Add Phase-2 labelling + legal** | — | — | — | **+ ₹65,000 – ₹2,25,000** |

> **Cheapest viable production setup: about ₹1.5 lakh** (Tier-2 box + 6 cameras).
> **All model and software cost is ₹0** — you are only buying hardware.

---

# Appendix D — Summary in Plain English

**What we are building.**
PECHAAN already knows *who* a person is, using their face. We are adding a second AI model that looks at a person's *body* — shoulders, elbows, wrists, hips, knees — and draws a stick-figure skeleton on them. By watching how that skeleton moves over 1–2 seconds, the system decides whether the worker is **working** or **idle**, based on the job role we assigned to them (carpenter, welder, security guard, or general laborer).

**Which model.**
Use **RTMPose** together with a small **YOLOX-nano** person detector. Both are free, Apache-2.0 licensed, and run through ONNX Runtime — the exact same engine PECHAAN already uses for face recognition. **Do not use YOLOv8 / YOLO11-Pose** — they are AGPL-licensed and would legally force you to open-source all of PECHAAN.

**How it fits in.**
The camera is read once. The frame goes to two workers at the same time: your existing face detector, and the new pose estimator. Each skeleton is matched to a face (so we know whose body it is), the keypoints go into a 1–2 second rolling buffer, simple rules decide working vs idle, and a smoothing state machine stops the label from flickering. Only state *changes* are written to the database.

**What to build first.**
Start with **Phase 0** — rule-based classification. It needs **zero training data** and works immediately. Only after that, collect footage, label it, and train a small TCN model (Phase 2) for better accuracy.

**Cost.**
Every model and every piece of software is **free — ₹0**. You only pay for hardware. A practical production setup is one PC with an **RTX 4060 Ti 16 GB GPU, i7 CPU, 32 GB RAM** (about ₹1.15–1.5 lakh) plus about ₹5,000–14,000 per camera. A working 6-camera pilot lands around **₹1.5–2.5 lakh** total.

**GPU rule of thumb.**
Roughly **1.5 GB of VRAM per camera**. 8 GB handles 4 cameras, 16 GB handles 8, 24 GB handles 14+. Install `onnxruntime-gpu` (not plain `onnxruntime`), CUDA 12.x, and cuDNN 9.x — and always keep the CPU fallback working.

**Legal.**
This is worker monitoring, so India's DPDP Act 2023 applies. You need posted notice, written consent, storage of keypoints instead of raw video, and presentation as team-level productivity analytics — not individual punishment. Penalties are large, so do this properly before go-live.

**Timeline.**
About **6 weeks** for a solo developer to reach a working Phase-0 system, then ongoing data collection for the trained model.

---

# Appendix E — Summary in Hinglish (आसान भाषा में)

**Kya bana rahe hain.**
PECHAAN abhi sirf ye batata hai ki *kaun* aaya — face se. Ab hum ek aur AI model add kar rahe hain jo banda ka *body* dekhega — kandha, kohni, kalai, kamar, ghutna — aur uske upar ek stick-figure skeleton banayega. Us skeleton ki movement ko 1–2 second tak dekh kar system decide karega ki worker **kaam kar raha hai** ya **khali baitha hai**, uske assigned role ke hisaab se (carpenter, welder, security guard, ya general labour).

**Kaunsa model lena hai.**
**RTMPose** + chhota **YOLOX-nano** person detector. Dono **bilkul free** hain, Apache-2.0 licence hai, aur ONNX Runtime pe chalte hain — wahi engine jo PECHAAN already face recognition ke liye use karta hai. **YOLOv8 / YOLO11-Pose mat use karna** — wo AGPL licence pe hai, uska matlab poora PECHAAN ka code public karna padega. Ye bilkul nahi karna.

**Kaise fit hoga.**
Camera se frame ek hi baar padha jayega. Wahi frame do jagah jayega — purana face detector, aur naya pose estimator. Phir har skeleton ko uske face se match karenge (taaki pata chale ye body kiski hai), keypoints ko 1–2 second ke buffer mein daalenge, simple rules se decide karenge working ya idle, aur ek smoothing state machine lagayenge taaki label baar-baar flicker na kare. Database mein sirf **state change** likhenge, har frame nahi.

**Pehle kya banana hai.**
Sabse pehle **Phase 0** — rule-based system. Isme **training data ki zaroorat hi nahi**, turant chalu ho jayega. Uske baad footage record karo, label karo, aur ek chhota TCN model train karo (Phase 2) better accuracy ke liye.

**Kitna kharcha aayega.**
Saare models aur saara software **free hai — ₹0**. Paisa sirf hardware mein lagega. Practical production setup: ek PC jisme **RTX 4060 Ti 16 GB GPU, i7 CPU, 32 GB RAM** ho (lagbhag **₹1.15–1.5 lakh**), aur har camera ka **₹5,000–14,000**. 6 camera ka chalu pilot lagbhag **₹1.5–2.5 lakh** mein ban jayega.

**GPU ka simple hisaab.**
Har camera ke liye lagbhag **1.5 GB VRAM** chahiye. 8 GB = 4 camera, 16 GB = 8 camera, 24 GB = 14+ camera. `onnxruntime-gpu` install karna (plain `onnxruntime` nahi), CUDA 12.x aur cuDNN 9.x chahiye — aur CPU fallback hamesha kaam karta rehna chahiye, taaki GPU fail ho to app crash na ho.

**Legal baat.**
Ye worker monitoring hai, to India ka **DPDP Act 2023** lagta hai. Site pe notice board lagana padega, workers se likhit consent lena padega, raw video ki jagah sirf keypoints store karna, aur ise **team-level productivity report** ki tarah dikhana — kisi ek bande ko pakadne ke liye nahi. Penalty bahut badi hai, isliye deployment se pehle ye kaam theek se karna.

**Kitna time lagega.**
Akele developer ko Phase-0 working system tak pahunchne mein lagbhag **6 hafte**. Uske baad data collection chalta rahega trained model ke liye.

---

# Quick Reference Card

| Question | Answer |
|---|---|
| Which pose model? | **RTMPose-m** (+ YOLOX-nano detector) |
| Licence? | Apache-2.0 — safe for closed-source commercial |
| Model cost? | **₹0** |
| Software cost? | **₹0** |
| Minimum GPU? | RTX 3050 8 GB (dev) |
| Recommended GPU? | **RTX 4060 Ti 16 GB** (4–8 cameras) |
| VRAM per camera? | ~1.5 GB |
| Minimum RAM? | 16 GB (dev) / **32 GB** (production) |
| CPU? | i5 (dev) / **i7 or Ryzen 7** (production) |
| Production box cost? | **₹1.14 – 1.52 lakh** |
| Per camera cost? | ₹5,000 – 14,000 |
| Total 6-camera pilot? | **₹1.5 – 2.5 lakh** |
| Runtime? | `onnxruntime-gpu` + CUDA 12.x + cuDNN 9.x |
| Training data for Phase 0? | **None** |
| Time to working system? | ~6 weeks |
| Legal requirement? | DPDP Act 2023 — notice + consent + keypoints-only storage |

---

## Caveats

- **RTMO and RF-DETR Keypoint have no officially published CPU latency numbers** — benchmark them yourself. All their headline numbers are GPU (V100 / T4 TensorRT).
- **RTMPose-t / YOLOX-tiny / RTMDet-nano exact ONNX file sizes** are computed from parameter counts, not read off an official listing. RTMPose-s/m/l sizes (~22/54/111 MB) are from Hugging Face mirrors.
- **mmpose is effectively in maintenance mode** (no new PyPI release in 12+ months) but RTMPose weights and the Apache-2.0 licence are stable, and `rtmlib` is a live, dependency-light runtime path.
- **All rule thresholds are starting points** — they WILL need tuning on your camera angles and workers.
- **Accuracy expectations** are extrapolated from published skeleton-HAR studies, not measured on your data.
- **All INR prices are indicative** for mid-2026 India and change frequently. Get live quotes.
- **DPDP enforcement is phased** — confirm the exact obligations in force at your go-live date, since some duties activate on 13 May 2027. This document is not legal advice.
