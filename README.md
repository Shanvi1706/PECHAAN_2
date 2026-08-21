# PECHAAN 2.0 — Face Recognition + Pose Estimation Platform

![PECHAAN 2.0](frontend/src/assets/logo.png)

## Overview

PECHAAN 2.0 extends the PECHAAN face recognition platform with **real-time pose estimation and activity recognition**. It adds a second AI pipeline that detects body posture (17 keypoints via RTMPose) and classifies worker activity as **working** or **idle** based on their assigned role (carpenter, welder, security, laborer).

### Key Features

| Feature | Description |
|---------|-------------|
| 🎯 **1:N Face Recognition** | Existing PECHAAN 1.0 — SCRFD + MobileFaceNet via ONNX Runtime |
| 🏃 **Pose Estimation** | RTMPose-m (SimCC) + YOLOX-nano person detector, Apache-2.0 licensed |
| 📊 **Activity Classification** | Rule-based (Phase 0) → TCN/LSTM (Phase 2) per role |
| 🔄 **Async Pipeline** | Pose runs in own thread, never blocks 30 fps display |
| 💾 **SQLite Storage** | Worker roles + activity state transitions (not per-frame) |
| 📈 **Dashboard** | Live activity, productivity summary, timeline, CSV/Excel/PDF export |
| 🔐 **Offline & Local** | 100% offline, no cloud, Apache-2.0 models only (₹0 software cost) |

## Architecture

```
Camera Frame → FrameReader (newest-frame-wins)
                ├─→ AsyncDetector (Face: SCRFD + MobileFaceNet)
                └─→ PoseEstimator (YOLOX-nano + RTMPose-m SimCC)
                     │
                     ├─→ Face↔Skeleton Association (IoU/centroid)
                     ├─→ Rolling Keypoint Buffer (30 frames)
                     ├─→ Rule Classifier (per role)
                     ├─→ Activity FSM (hysteresis + idle grace)
                     └─→ ActivityLog (state transitions only)
```

## Quick Start

### Prerequisites
- Python 3.10+
- Node.js 18+
- ONNX Runtime (GPU: `onnxruntime-gpu` with CUDA 12.x, CPU: `onnxruntime`)

### Setup

```bash
cd PECHAAN 2

# Backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Download pose models (place in models/pose/)
# yolox_nano.onnx + rtmpose_m.onnx from OpenMMLab ONNX SDK

# Frontend
cd frontend && npm install && cd ..

# Run (two terminals)
# Terminal A: Backend
source venv/bin/activate && python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal B: Frontend
cd frontend && npm run dev
```

Open http://localhost:5173

### Enable Pose Estimation

```bash
# In backend/.env
POSE_ENABLED=true
POSE_DET_MODEL=models/pose/yolox_nano.onnx
POSE_MODEL=models/pose/rtmpose_m.onnx
POSE_INTERVAL=0.08  # GPU: 0.08 (12-15 Hz), CPU: 0.15 (6-7 Hz)
```

### GPU Requirements
- VRAM: ~1.5 GB per camera
- 8 GB → 4 cameras, 16 GB → 8 cameras, 24 GB → 14+ cameras
- Install CUDA 12.x + cuDNN 9.x, then `pip install onnxruntime-gpu`

## Activity Roles

| Role | Working Indicators |
|------|-------------------|
| Carpenter | Wrist oscillation (hammer/saw), torso lean (measuring) |
| Welder | Steady crouch, low knee angle, low motion |
| Security | Patrolling (centroid displacement), alert standing |
| Laborer | Hip displacement (lifting), carrying (centroid) |

## API Endpoints (PECHAAN 2.0)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/activity/live` | Current activity per person |
| GET | `/api/activity/timeline/{id}` | Person timeline (date range) |
| GET | `/api/activity/summary` | Working/idle summary |
| POST | `/api/activity/roles` | Assign role to person |
| GET | `/api/activity/roles` | List role assignments |
| DELETE | `/api/activity/roles/{id}` | Remove role |
| GET | `/api/activity/export` | Export CSV/Excel/PDF |

## License

All models Apache-2.0 (RTMPose, YOLOX, MediaPipe, MoveNet). **No AGPL models used.**

## Legal (India)

DPDP Act 2023 applies — requires notice, consent, data minimisation (keypoints only, no raw video), aggregate analytics framing. Rules notified 13 Nov 2025, full enforcement 13 May 2027.