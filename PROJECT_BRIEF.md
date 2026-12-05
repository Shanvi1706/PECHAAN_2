# PECHAAN 2.0 — Project Brief

> Snapshot as of **2026-11-12** · branch `faridabad-factory-exe-changes` · last commit `d470179`

---

## 1. In one paragraph


**PECHAAN 2.0** is an offline, AI-powered **worker attendance, activity and productivity platform** for factories, workshops and warehouses (built by CyberJoar). It watches existing cameras (USB webcams or RTSP/CCTV/NVR streams), recognises registered workers by face, logs attendance automatically, tracks body pose, hands, tools and machine zones, and classifies what each worker is doing (working / idle / waiting / smoking-gesture estimate). It produces live dashboards, shift timelines, daily reviews and CSV/Excel/PDF reports. Recorded footage can be analysed offline the same way. **Everything runs locally**: no cloud, no subscriptions, no video leaves the machine.

---

## 2. Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.14 (venv), **FastAPI** + Uvicorn, SQLAlchemy + Alembic, **SQLite** |
| Frontend | **React 19** + **Vite**, Tailwind, hash-based routing (`frontend/src/App.jsx`), custom "Liquid Glass / Neumorph" UI kit |
| Vision / AI | OpenCV, ONNX Runtime (CPU · CUDA · TensorRT · CoreML), PyTorch, Ultralytics, InsightFace, **MediaPipe**, Transformers (Grounding DINO) |
| Hardware | Apple Silicon (M-series, CoreML / Metal / MPS) and NVIDIA (CUDA / TensorRT), selected through one runtime abstraction |
| Packaging | PyInstaller + Electron (Windows `.exe`), `.deb` (Linux), PM2 (`ecosystem.config.cjs`) |
| Tests | pytest: **498 tests** in `tests/` |

Codebase size: ~32k lines of Python (backend), ~22k lines of JS/JSX (frontend).

---

## 3. Main features (by page)

| Page (`/#…`) | What it does |
|---|---|
| **Live Monitoring** (`#live`) | Multi-camera grid / single / fullscreen view. Overlays: face boxes + names, body skeleton, activity badge, object/tool boxes, machine zones, **MediaPipe hand & holistic landmarks**. Side panels: live faces, activity, hands, detected objects, recent events. Draw machine zones directly on the feed. |
| **Register / Workers / Archived** | Register by photo, webcam, 360° face-scan video, bulk folder/ZIP or Excel roster. Edit, promote, transfer, archive, audit trail. Each person gets a searchable **PEHCHAAN ID**. |
| **Attendance / Check In-Out** | Camera-driven attendance sessions, late arrivals, grace period, late-permission approval flow. Fingerprint kiosk (Mantra MFS110). |
| **Activity Dashboard** (`#activity`) | Live state per worker, working vs idle, smoking-break count, role assignment. |
| **Daily Review** | Per-worker daily timeline with snapshots; working / not-working segments. |
| **Premises** | Entry/exit-camera-aware "who is inside" view. |
| **Analyse Video** (`#analyze`) | Upload footage or a single image → pose + tracking, posture/state timeline, smoking estimate, hand/object contacts, object detection (per model), MediaPipe hand/holistic landmarks, annotated MP4, report, snapshots, JSON/CSV. |
| **Vehicle Intelligence** | Vehicle detection + tracking + colour registry (YOLO11). |
| **Reports / Data Log** | CSV · Excel · PDF exports, detection log, work-zone reports. |
| **Settings** (`#system`) | Compute mode (AUTO/GPU/CPU), pose engine, pipeline toggles, sampling intervals, scheduler thresholds, detection models & prompts, **Models (on-demand downloads)**, retention, backup. |
| **System Info** | Hardware, active models + devices, per-camera fps / dropped frames / reconnects, pipeline stages, per-model latency & errors, memory trend. |

Also: restricted-person alerts (pop-up + alarm), nightly data retention (archive + purge), one-zip **Super Export / Super Import** backup, role-based UI (public / admin / superadmin), bilingual (EN/HI) user guide.

---

## 4. How the live pipeline works (per camera)

```
Camera (USB / RTSP)
  └─ _FrameReader thread ── keeps only the newest frame; reports stalls
       └─ CameraSource._loop (one thread per camera, ~30 fps)
            ├─ AsyncDetector thread ── SCRFD face detect + ArcFace recognition → ByteTrack face tracker
            ├─ PoseEstimator thread ── YOLOX + RTMPose (or YOLOv8-pose) → activity classifier (working / idle / smoking / posture)
            ├─ 100DOH hand-object contact (worker crop, interval-gated)
            ├─ Open-vocabulary object detection (YOLO-World / YOLOE / Grounding DINO)
            ├─ _MPLandmarkWorker thread ── MediaPipe Hand + Holistic landmarks
            ├─ Station / zone context → interaction tracker → work-zone state (WORKING / IDLE / WAITING)
            ├─ Feature fusion → factory state engine (VALUE_ADDED / NVA / WAITING / IDLE / ABSENT / UNKNOWN) → smoothing → analytics
            └─ Draw overlays → JPEG → WebSocket /ws/stream/{id} (and MJPEG /stream/{id})
  Status for the UI: GET /stream/status (polled every second)
```

- **Resource scheduler** (`services/resource_scheduler.py`) skips "optional" and then "important" work under high CPU/RAM/GPU load.
- **RuntimeManager** (`services/runtime_service.py`) picks the device (CUDA / MPS / CoreML / CPU) for every model from one AUTO/GPU/CPU setting.
- All model wrappers are lazy singletons shared across cameras.

---

## 5. AI models

| Model | Purpose | Where it comes from |
|---|---|---|
| InsightFace **buffalo_sc** (SCRFD + ArcFace) | Face detection + recognition | Bundled |
| **RTMPose-m + YOLOX-nano** (ONNX) | Default live body pose (17 keypoints) | Bundled |
| YOLOv8-n / YOLOv8-m pose | Alternative pose engines; offline video pose | On-demand download |
| **100DOH** Faster R-CNN ResNet-101 | Hand–object contact | Vendored checkout (`hand_object_detector_pytorch/`) |
| YOLOv8s-World / YOLOE-11s-seg / Grounding DINO / YOLOv8-n | Object & tool detection (open-vocabulary) | On-demand download |
| YOLO11n | Vehicle detection | On-demand download |
| OSNet x0.25 (MSMT17) | Cross-camera worker re-identification | On-demand download |
| MobileNetV3-small | Named-object re-identification | torchvision |
| **MediaPipe Hand Landmarker** | 21 hand points + left/right per hand | On-demand download (`models/mediapipe/`) |
| **MediaPipe Holistic Landmarker** | Body + 478-point face mesh + both hands (1 person) | On-demand download (`models/mediapipe/`) |

Licensing note: Ultralytics YOLO is AGPL-3.0. The project chose to use it anyway (see `docs/integration-guide.md` for the original warning).

---

## 6. Repository layout

```
backend/
  main.py                 FastAPI app, startup, persons/recognition routes, SPA serving
  config.py               All settings: env defaults + persisted runtime toggles (instance/runtime_config.json)
  models.py, database.py  SQLAlchemy models (Person, DetectionLog, Station, Zone, Machine, ContactEvent, …)
  routers/                cameras, system, activity, reports, stations, intelligence, auth, backup, logs,
                          retention, late_permissions, fingerprint_attendance, named_objects, persons
  services/               camera_service (live pipeline), face_engine, pose_estimator, activity_classifier,
                          work_rule, factory_state_*, station_*, interaction_tracker, feature_fusion,
                          runtime_service, resource_scheduler, telemetry, model_catalog, retention, backup …
  services/adapters/      model wrappers: hand_object_detector, object_detector, open_vocab_detector,
                          yolo_world / yoloe / grounding_dino, reid_extractor, object_embedding_extractor,
                          mediapipe_landmarkers
  video_analysis/         offline video + single-image analysis (pipeline, renderer, writer, router, service)
  vehicle_intel/          vehicle intelligence module
frontend/src/
  App.jsx                 shell, sidebar, hash routing, online check
  views/                  LiveFeed, Settings, VideoAnalyze, ActivityDashboard, DailyReview, Register, …
  components/             LiveStream (WebSocket video), Neumorph UI kit, SplashScreen, …
config/                   video_analysis.yaml, optional stations.yaml
models/                   downloadable models (git-ignored)
instance/                 SQLite DB, cameras.json, runtime_config.json, runtime_settings.json
storage/                  snapshots, analyses, uploads
tests/                    pytest suite
windows-exe/              PyInstaller spec, build script, Electron desktop shell
linux-deb/                Debian packaging
LEVEL*_STATUS.md, PHASE*_STATUS.md   per-milestone design + status records
```

---

## 7. Running it (development, macOS)

```bash
# one-time
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cd frontend && npm install && cd ..
cp .env.example .env        # set the SUPERADMIN/ADMIN credentials
```

```bash
# Terminal A: backend (run from your own terminal so macOS grants camera access)
venv/bin/python -m uvicorn backend.main:app --port 8000
```

```bash
# Terminal B: frontend
cd frontend && npm run dev
```

Open **http://localhost:5173**. The Vite dev server proxies `/api`, `/stream`, `/ws`, `/cameras`, … to the backend on port 8000.

- **Camera permission:** the process that starts the backend needs macOS camera access (System Settings → Privacy & Security → Camera).
- **Broken launcher:** `venv/bin/uvicorn` points at an old folder name (`PECHAAN 2`), so use `python -m uvicorn`. Recreating the venv fixes it.
- **Production / packaged app:** the backend serves the built SPA (`frontend/dist`) on port 8000. The Electron app loads `http://127.0.0.1:<port>/`.

---

## 8. Configuration

| Where | What |
|---|---|
| `.env` | Login credentials, ports, model paths, default on/off for every detector, intervals (e.g. `HAND_OBJECT_ENABLED`, `MP_HAND_LANDMARKER_ENABLED`, `MP_LANDMARK_INTERVAL`, `USB_STALL_SECONDS`, `CAMERA_CAPTURE_WIDTH/HEIGHT`) |
| `instance/runtime_config.json` | Live toggles changed from Settings (persist across restarts, no restart needed) |
| `instance/runtime_settings.json` | Compute mode (auto / gpu / cpu) |
| `instance/cameras.json` | Saved cameras (USB index or RTSP URL, label, type, position, enabled) |
| `config/video_analysis.yaml` | Offline analysis tuning (sampling fps, thresholds, per-stage options incl. `mp_hand` / `mp_holistic`) |

Useful MediaPipe settings: `MP_USE_GPU` (default false; Metal delegate dropped detections in testing), `MP_HAND_MAX_HANDS` (4), `MP_LANDMARK_INTERVAL` (0.1 s), `MP_LANDMARK_MAX_AGE` (0.5 s), `MP_MAX_CONSECUTIVE_ERRORS` (3).

---

## 9. API overview

| Prefix | Purpose |
|---|---|
| `/cameras`, `/stream/{id}`, `/ws/stream/{id}`, `/stream/status`, `/snapshot` | Camera CRUD/start/stop/discovery, live video (MJPEG + WebSocket), live status |
| `/api/system` | Runtime mode, pose settings, pipeline toggles, sampling, scheduler, detector backends, **models (download/delete)**, telemetry |
| `/api/video-analysis` | Upload video / analyse image, job status, artifacts (`hand-object`, `object-detections`, `mp-landmarks`, video, downloads) |
| `/api/activity`, `/api/intelligence`, `/api/stations`, `/api/reports` | Activity states, factory intervals & analytics, machine zones, report exports |
| `/api/attendance/fingerprint`, `/api/late-permissions`, `/api/auth` | Check-in kiosk, late-permission flow, server-side login (narrow scope) |
| `/api/backup`, `/retention`, `/api/logs`, `/api/named-objects`, `/api/vehicle-intel` | Backup/restore, data retention, log management, named objects, vehicles |

Interactive docs: http://localhost:8000/docs

---

## 10. Development history

- **PECHAAN 1 → 2.0:** worker-first direction, body detection on every camera, smoking-gesture estimate, Liquid Glass UI, Daily Review, live model switch.
- **20-level refactor roadmap** (`PECHAAN_2_Implementation_Status_and_Level_Roadmap.md`). Levels 0–18 done:
  - L0 baseline freeze
  - L1 hardware-agnostic runtime
  - L2 frame pipeline
  - L3 ByteTrack tracking
  - L4–5 100DOH hand-object contacts and contact events
  - L6 object detection
  - L7 stations/zones/machines
  - L8 feature fusion
  - L9 factory state engine
  - L10 temporal smoothing
  - L11 analytics
  - L12 multi-camera re-ID
  - L13 resource scheduler and hardware optimisation
  - L14 DB/API persistence
  - L15 real-time UI
  - L16 settings persistence
  - L17 System Info page
  - L18 observability, regression testing and hardening

  Level 19 is not started.
- **Ad-hoc:** per-stage video/image analysis + named-object re-ID.
- **Phases 1–5** (factory spec): multi-model open-vocabulary detection, polygon machine zones, tool-interaction flagging, WORKING/IDLE/WAITING states, reports.
- **Audit fixes:** ZipSlip, upload limits, async blocking, camera reader crash handling, locking.
- **Faridabad factory build:** factory-specific changes, Windows `.exe` installer fixes, on-demand model downloads (Settings → Models).

### Latest work (2026-11-12, commit `d470179`)

**MediaPipe Hand + Holistic Landmarkers**
- Integrated end to end, fully offline, no API key.
- Separate on/off switches in Settings → Pipeline; model downloads in Settings → Models.
- Overlays and a side panel in Live Feed; results, overlays and JSON in Analyse Video (video and image).
- Runs on the CPU by default (~6 ms hand, ~13 ms holistic per frame).

**Live feed reliability**
- **Duplicate frames:** the frame reader now hands out only new frames. It used to re-process the same frame ~10×, showing a fake "300+ fps".
- **Stall recovery:** after 3 s without frames (display plugged in, lid closed, camera grabbed by another app), the feed shows "Camera signal lost — reconnecting…", clears stale detections and reopens the camera with backoff. It used to take ~2 minutes.
- **macOS camera numbering:** cameras are re-found by name if macOS renumbers them.
- **MediaPipe worker thread:** MediaPipe runs in its own thread with self-healing model reset, so it never pauses the video.
- **Stale overlays:** landmarks older than 0.5 s are no longer drawn.
- **WebSocket video:** live video moved to WebSocket. Two dashboard windows (e.g. laptop + TV) used to exhaust the browser's 6-connection limit and freeze the status and detection panels.
- **Thread leak:** each camera Stop/Start leaked a face-detector thread; fixed.

---

## 11. Testing

```bash
venv/bin/python -m pytest -q
```

498 tests collected (`pytest.ini`: markers `smoke`, `slow`). Includes a reference-video regression test (`test_level18_regression_video.py`), live/offline multi-model wiring, settings persistence, camera stall recovery and MediaPipe tests. `tests/conftest.py` keeps the developer's real Settings file untouched during test runs.

---

## 12. Known issues & open items

- **Security (unresolved):**
  - Most backend routes have **no server-side authentication**.
  - The main login check runs in the browser, with default credentials in `frontend/src/views/Login.jsx`.
  - Only the attendance-window config uses real server tokens (`/api/auth`).
  - Treat the app as trusted-LAN only until this is scoped and fixed.
- **Secrets:** `.env` (untracked) contains a Hugging Face token. Keep it out of git and out of installers.
- **NVIDIA validation pending:** CUDA/TensorRT paths are code-complete but were not benchmarked on the RTX 5080 workstation (development happened on an Apple M5 Pro).
- **Single-person model:** MediaPipe Holistic tracks only one person and can invent off-screen limbs on close-ups. Hand Landmarker is the better choice for multi-worker floors.
- **Lid closed:** a MacBook's built-in camera turns off with the lid closed (e.g. clamshell mode on an external display/TV). The feed shows "signal lost" until it's opened.
- **Unused camera:** the saved camera "camera" (USB index 2) doesn't exist on this Mac and permanently shows "signal lost".
- **Broken uvicorn launcher:** `venv/bin/uvicorn` has a stale path. Use `python -m uvicorn` or recreate the venv.
- **Models:** industrial tools are detected zero-shot (open-vocabulary), not by a model trained on factory data. Precision/recall is lower than a custom-trained detector would give.
- **Roadmap:** Level 19 not started. The full Live-Feed overlay-toggle system and the learned temporal model (MS-TCN/ASFormer) are deferred.

---

## 13. Key documents

| File | Contents |
|---|---|
| `README.md` | Full user-facing documentation, install guides, FAQ |
| `PECHAAN_2_Implementation_Status_and_Level_Roadmap.md` | The 20-level architecture roadmap |
| `LEVEL0_BASELINE.md` … `LEVEL18_STATUS.md`, `LEVEL_ADHOC_STATUS.md` | Per-level design, decisions, gaps |
| `PHASE1…PHASE5_*_STATUS.md` | Factory-spec phases (detection, zones, interactions, states, reports) |
| `FACTORY_INTELLIGENCE_AUDIT.md` | Security / quality audit |
| `PECHAAN_30_CAMERA_HARDWARE_ANALYSIS.md` | Hardware sizing for 30 cameras |
| `docs/integration-guide.md` | Integration guidance and licensing notes |
