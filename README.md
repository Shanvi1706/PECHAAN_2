<div align="center">

<img src="https://readme-typing-svg.demolab.com?font=Inter&weight=800&size=54&pause=100000&color=22D3EE&center=true&vCenter=true&width=900&height=110&lines=PECHAAN+2.0" alt="PECHAAN 2.0" />

<h3>AI-Powered Worker &amp; Factory Intelligence — Attendance · Activity · Productivity</h3>

<img src="./frontend/src/assets/logo.png" alt="PECHAAN logo" width="120" />

<br/><br/>

<!-- Tech badges -->
<a href="https://python.org"><img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white&labelColor=1e293b" /></a>
<a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white&labelColor=1e293b" /></a>
<a href="https://react.dev"><img src="https://img.shields.io/badge/React-19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB&labelColor=1e293b" /></a>
<a href="https://onnxruntime.ai/"><img src="https://img.shields.io/badge/ONNX_Runtime-CPU_%7C_CUDA_%7C_CoreML-FF6F00?style=for-the-badge&logo=onnx&logoColor=white&labelColor=1e293b" /></a>
<img src="https://img.shields.io/badge/Pose-RTMPose%20%2B%20YOLOX-7c3aed?style=for-the-badge&labelColor=1e293b" />
<a href="https://sqlite.org/"><img src="https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white&labelColor=1e293b" /></a>

<br/>

<!-- Typing banner -->
<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=16&pause=1000&color=22D3EE&center=true&vCenter=true&width=820&lines=Who+is+present%2C+who+is+working%2C+who+is+idle+%E2%80%94+and+for+how+long;100%25+Offline+%C2%B7+No+Cloud+%C2%B7+Your+Data+Stays+Local;Face+Recognition+%2B+Body+Pose+on+Ordinary+CCTV+and+USB+Cameras;Working+%2F+Idle+Timelines%2C+Daily+Reports+%26+CSV+%2F+Excel+%2F+PDF+Exports;Smoking-Pose+Estimate+%E2%80%94+Hand-to-Mouth+Gesture+for+Human+Review;Super+Export+%2F+Super+Import+%E2%80%94+One-Zip+Backup+with+Safe+Merge" alt="Typing SVG" />

<br/>

<p align="center">
  <a href="#-overview"><kbd>✦ Overview</kbd></a> •
  <a href="#-features"><kbd>✦ Features</kbd></a> •
  <a href="#-how-it-works"><kbd>✦ How it works</kbd></a> •
  <a href="#-activity--idle-calculation"><kbd>✦ Activity</kbd></a> •
  <a href="#-backup--restore"><kbd>✦ Backup</kbd></a> •
  <a href="#-installation"><kbd>✦ Install</kbd></a> •
  <a href="#-quick-start"><kbd>✦ Quick start</kbd></a>
</p>

</div>

<br/>

---

## ✦ Overview

**PECHAAN 2.0** is an AI-powered **worker attendance, activity, and productivity intelligence platform** for factories, production floors, warehouses, and workshops.

It watches your existing cameras (USB webcams or RTSP/CCTV streams) fully offline, recognises registered workers on sight, logs their presence automatically, and — when body detection is enabled — overlays a skeleton on **every camera in the live grid** and classifies what each worker is doing as **working**, **idle**, or a **possible smoking break** (hand-to-mouth gesture estimate), building shift timelines, daily summaries, and exportable reports. Recorded footage can be dropped into the **Video Analysis** module for the same treatment offline.

Everything runs **locally**: camera or NVR → local PC → YOLOX person detection → RTMPose skeleton → face recognition → activity analysis → SQLite database → reports. No cloud, no subscriptions, and your video never leaves the machine.

> **A note on honesty:** PECHAAN's classifications are *AI-assisted estimates that support human review* — not infallible ground truth. A person detected on camera was *present*; whether they were *productive* is a judgement the reports make easy, but never decide for you.

---

## ✦ Features

### Implemented (verified in code)

| | | |
|---|---|---|
| 👁️ **Live Monitoring** (`/#live`) — multi-camera MJPEG grid, single / grid / fullscreen views | 🧠 **1:N Face Recognition** — SCRFD + ArcFace (InsightFace `buffalo_sc` / `buffalo_l`), offline ONNX Runtime | 🦴 **Per-Camera Body Detection** — YOLOX-nano + RTMPose-m 17-keypoint skeleton on **every** camera, one-click toggle in the Live header (also in Settings) |
| 🏃 **Working / Idle Classification** — rule-based per role (carpenter · welder · security · laborer), smoothed by a voting FSM | 🚬 **Smoking-Pose Estimate** — sustained hand-to-mouth gesture → `smoking` state + amber `SMOKING?` badge + dashboard KPI (approximate; for human review) | 🪑 **Posture** — standing vs sitting from torso-normalised keypoints; long-idle (> 5 min) alerting |
| 📊 **Activity Dashboard** (`/#activity`) — live state per worker, working-vs-idle summary, idle breakdown, smoking-break count, role assignment | 🎞️ **Offline Video Analysis** (`/#analyze`) — upload recorded footage → YOLOv8-pose + ByteTrack, posture / state / **smoking** timeline, annotated MP4, `report.md`, snapshots, CSV | 📅 **Attendance Engine** — camera-driven sessions, late arrivals, grace period, capped late deduction, late-permission approval flow |
| 🧭 **Directional Premises** — entry/exit camera-aware inside/outside view | 🧑‍🏭 **Workers Directory** — register, edit, promote, transfer (regenerates PEHCHAAN ID), archive, audit trail | 🆔 **PEHCHAAN ID** — searchable role-path identity for every person |
| 📸 **Flexible Registration** — photo upload, webcam capture, 360° face-scan video, bulk photo folders / ZIP, Excel roster import (preview → commit) | ⚡ **Quick Register from Live Feed** — one click builds a gallery from an unknown face | 🔔 **Restricted-Person Alerts** — instant Liquid-Glass popup + alarm when a flagged person is seen on any camera |
| 📤 **Report Exports** — CSV · Excel · PDF across workers, detection log, attendance, activity | 🗂️ **Log Management API + UI** (`/api/logs`) — view / search / download / flush / auto-save backend logs (PM2-style) | ♻️ **Data Retention** — nightly 02:00 auto archive-and-purge (40–180 day window) with pre-purge report generation |
| 💾 **Super Export / Super Import** (`/api/backup`) — one-zip full backup, dry-run preview, transactional non-destructive merge | 🔐 **Role-Based Access** — public / admin / superadmin with per-page admin-feature toggles | 🖥️ **Live Compute Switch** — AUTO / GPU (CUDA) / CPU / CoreML without restart |
| 🍏 **Liquid Glass UI** — macOS-style frosted panels, traffic-light windows, unified rounded icon set, SF-first type, dark / light themes | 🌐 **Bilingual User Guide** (EN / HI) covering every page and the data lifecycle | 🖥️ **Packaging** — two-process dev, single-process built SPA, PM2 (`ecosystem.config.cjs`), offline `.exe` / `.deb` installers |

### Planned / Future (not yet built)

| Feature | Status |
|---|---|
| Factory zone mapping (machine areas, corridors, entrances, dispatch…) with zone-wise reports | Planned |
| One-file **Daily Worker Report PDF** combining presence + activity + flags per worker | Partially covered today by the Attendance report + Activity export |
| Manual review queue for flagged intervals (confirm / reject / uncertain states) | Planned — today: restricted-person alerts are acknowledged live, and late-permission requests have an approve/reject flow |
| Trained cigarette **object** detector (vs today's hand-to-mouth gesture estimate) | Planned — needs a labelled dataset + a small detector model |
| Learned activity recognition (TCN/LSTM) beyond the rule-based classifier | Planned (Phase 2) |
| Multi-shift rosters and schedule templates | Planned |

---

## ✦ How It Works

### Camera pipeline (per camera)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ FrameReader      drains the capture buffer, newest-frame-wins            │
│ AsyncDetector    SCRFD face detect + ArcFace recognition, decoupled      │
│ Display Loop     optical-flow tracking fills between detections →        │
│                  smooth ~25–30 fps regardless of inference speed         │
│ PoseEstimator    per-camera worker: YOLOX-nano box → RTMPose-m skeleton  │
│                  (shared ONNX sessions; own cadence; never blocks video) │
│ ActivityManager  per-camera tracks → role rules → FSM → working/idle/    │
│                  smoking, drawn as a skeleton + badge on THIS stream     │
│ Log Worker       debounced writes to SQLite (30 s per person+camera)     │
└──────────────────────────────────────────────────────────────────────────┘
```

### Identity → activity pipeline

```
Camera frame ─► Person/body detection (YOLOX-nano)
                    │
                    ├─► Face detection + recognition ──► Worker identity
                    │
                    └─► RTMPose skeleton (17 keypoints)
                              │
                              ├─► Face↔skeleton association (head centroid ↔ face box)
                              ├─► Rolling keypoint buffer (~30 frames ≈ 1.5 s)
                              ├─► Hand-to-mouth gesture ring (~90 frames) ─► smoking?
                              ├─► Rule-based classifier (per assigned role)
                              ├─► Activity FSM (voting + dwell + idle grace)
                              └─► state transition ► ActivityLog (working / idle / smoking)
                                          │
                                          ▼
                          Time aggregation ► Daily summary ► Reports
```

> **Per-camera isolation:** the pose worker and activity manager are now
> instantiated **once per camera** (heavy ONNX sessions are shared), so
> skeletons and badges render on the correct stream and person tracks never
> bleed between cameras in the grid.

### Backend services

| Service | Role |
|---|---|
| `camera_service` | USB/RTSP capture, MJPEG streaming, snapshotting, per-camera pose worker + activity-transition logging |
| `face_engine` / `recognition_service` | InsightFace model packs, embedding gallery, cosine matching |
| `pose_estimator` | Shared `PoseModelBundle` (YOLOX-nano + RTMPose-m SimCC, ONNX) + per-camera `PoseEstimator` thread with downscale / max-persons / in-flight safeguards |
| `activity_classifier` | Per-role rule classifier, hand-to-mouth smoking heuristic, FSM smoothing, per-camera track association, process-wide role broadcast |
| `video_analysis/` | Offline pipeline: YOLOv8-pose + ByteTrack, posture / state machine / smoking gesture, annotated MP4, `summary.json` + `events.json` + `timeline.csv` + `report.md` |
| `attendance_settings_service` / `reports.py` | Grace/cutoff/deduction rules, session clustering, exports |
| `retention_service` | Scheduled nightly archive-and-purge with report generation |
| `backup_service` | Super Export archive creation, validation, non-destructive import |
| `logs.py` router | Backend log stats / search / download / flush / cleanup / auto-save to Downloads |

### Repository layout

```
PECHAAN_2/
├── backend/            FastAPI app — THE canonical backend
│   ├── main.py         entrypoint (uvicorn backend.main:app)
│   ├── routers/        cameras, activity, system, reports, retention, backup, logs, …
│   ├── services/       camera_service, pose_estimator, activity_classifier, work_rule, …
│   └── video_analysis/ offline YOLOv8-pose + ByteTrack pipeline
├── frontend/           Vite + React SPA — canonical UI lives in frontend/src/
│   └── src/            views/ (LiveFeed, ActivityDashboard, DailyReview, VideoAnalyze, …), components/
├── config/             video_analysis.yaml (offline pipeline tuning)
├── tests/              pytest suite
├── docs/               integration-guide.md and design notes
├── third_party/        vendored optional models (SAM 3) — git-ignored, clone locally
├── models/  buffalo_*/  instance/  storage/  logs/   (all git-ignored, created at runtime)
└── ecosystem.config.cjs  PM2 process config
```

> The old flattened copies at the repo root (`/main.py`, `/routers/`, `/services/`, …)
> were a stale 1.x mirror and have been removed — everything runs from `backend/`.

---

## ✦ Activity & Idle Calculation

**How activity is actually computed** (all of this is in `backend/services/activity_classifier.py`):

1. **YOLOX detects the person — it does *not* prove someone is working.** Body detection only says "a person is here"; work classification comes from the pose layer below.
2. RTMPose extracts **17 body keypoints** each pose tick (default every 0.15 s on CPU, ~0.08 s on GPU).
3. A rolling buffer of ~30 frames yields torso-normalised features: motion energy, wrist oscillation, elbow/knee angles, torso lean, hip displacement, centroid displacement. Normalising by torso length makes the rules zoom-invariant.
4. A **rule-based classifier per role** turns those features into a raw label. This is deliberately transparent heuristics, not deep action recognition:

   | Role | Examples of "working" evidence |
   |---|---|
   | Carpenter | wrist oscillation + motion (hammering/sawing), torso lean > 25° with movement (measuring) |
   | Welder | steady crouch — knee angle < 140°, low motion, lean > 15° |
   | Security | centroid displacement > 0.6 torso lengths (patrolling), upright stance (standing watch) |
   | Laborer | hip displacement > 0.15 (lifting/bending), centroid travel > 0.5 (carrying) |

5. An **FSM smooths the labels**: 6-of-10 frame voting, minimum 3 s dwell time, and an **idle grace period — default 180 s (`IDLE_GRACE_SECONDS`)** — so a short pause never flips someone to idle instantly.
6. Only **state transitions** are stored (`activity_logs` rows open on change, close at the next change), which the summary endpoint aggregates over any date range.

> **Do not treat every stationary worker as idle.** A worker standing still may be operating a machine, reading instructions, or waiting for material. The classifier encodes role-specific allowances for exactly this reason (e.g. a crouching welder counts as working). Thresholds are configurable via `.env` and should be calibrated from real observed shifts.

**The one formula the dashboard shows** (from `backend/routers/activity.py`):

```
working_pct = working_seconds ÷ (working_seconds + idle_seconds) × 100
```

That is an **activity ratio**, not a productivity score — PECHAAN deliberately does not claim to measure output.

### Smoking-pose estimate (`smoking` state)

Before the role branches, `classify()` checks for a **sustained hand-to-mouth gesture**: a wrist held within ~0.55 torso-lengths of the nose/mouth with the matching elbow bent past ~75°, held across a ~90-frame ring, while gross body motion stays low. If it holds for enough of the window, the raw label becomes `smoking`; the FSM engages it quickly and releases it slowly (drags have gaps).

- **This is not cigarette detection.** No cigarette object is found — drinking, phone calls and eating can trigger it. Every surface says so: the video badge reads `SMOKING?`, dashboard pills read `smoking (est.)`, exports get a `smoking_estimate` column, confidence is pinned low (~0.6).
- Smoking time is counted as **neither working nor idle** — it is excluded from `working_pct` and shown as its own KPI / column, and it never accrues "long idle".
- Tunables live in `.env` (`SMOKING_*`) and, for the offline module, `config/video_analysis.yaml` (`gesture:`). Both can be turned off (`SMOKING_ENABLED=false` / `POST /api/system/pose-settings {"smoking_estimate": false}`).
- **Never use it for automatic penalties** — it is a review nudge only.

---

## ✦ Production / Working-Hours Tracking

Four distinct concepts — do not conflate them:

| Concept | Where it comes from | Meaning |
|---|---|---|
| **Presence Time** | Detection logs → attendance session engine | How long the worker was detected on camera |
| **Working Time** | Pose/activity pipeline | Time classified as active/working by the activity system |
| **Idle Time** | Pose/activity pipeline | Time classified idle per configured rules (after the grace period) |
| **Unknown Time** | Gaps in both pipelines | Periods where identity or activity could not be reliably established |

**Presence ≠ Production.** Presence comes from seeing a face; production would require knowing output, which PECHAAN does not measure. The activity ratio (above) is computed only over time where the activity pipeline had data — periods where nobody matched a skeleton or a face simply don't count toward either bucket, and appear as unknown gaps instead.

Key attendance-engine defaults (all editable at runtime from **Settings → Attendance**, persisted in `instance/attendance_settings.json`):

| Knob | Default |
|---|---|
| Entry start time | 09:00 |
| Grace period | 15 min |
| Late cutoff | 60 min after start |
| Session break gap | 12 min |
| Late deduction (worker-type records) | ₹50 per 15-min window, capped at 4 blocks/day (₹200 max) |

On-roll employee records are exempt from the deduction — their lateness is still recorded, just at ₹0.

---

## ✦ Daily Worker Report

PECHAAN 2.0 is **daily-first**: managers review today, not month-end rollups.

**What a day looks like per worker, from the two dashboards together:**

- First detection ("entry") and last detection of the shift
- Total presence time (attendance session engine)
- Working-time and idle-time estimates (activity summary for that date)
- Current state right now (working / idle / off-camera) on the Activity page
- Flagged events: restricted-person sightings, late arrival / cutoff status, pending late-permission requests
- Unknown gaps: stretches with no reliable identity or activity

> **Illustrative example — these numbers are made up to show the shape of a report, not real output:**
>
> | Worker | First seen | Last seen | Presence | Working | Idle | Flags |
> |---|---|---|---|---|---|---|
> | R. Kumar (WRK) | 08:57 | 17:12 | 7h 45m | 6h 10m | 55m | — |
> | S. Devi (WRK) | 09:24 ⚠ late | 17:02 | 7h 05m | 5h 40m | 1h 05m | ₹100 late deduction (illustrative) |
> | A. Khan (EMP) | 08:41 | 16:58 | 7h 55m | 6h 55m | 20m | — |
>
> The ₹100 follows from the implemented ladder: arrival within the second 15-minute block past grace = 2 × ₹50 (cap ₹200/day).

**Why this is useful**

- **For a manager** — see at a glance who was present, who was active, who was idle and where, which zones/cameras carried activity, and what needs human review before payroll or appraisal decisions.
- **For a supervisor** — follow movement between cameras, spot anomalies (long unknown gaps, unusual idle streaks), and coach with specifics rather than impressions.
- **For management** — daily workforce utilisation trends built from consistent, timestamped data instead of hand-kept registers.

Every figure is an **estimate supporting human review** — the reports surface questions; people answer them.

---

## ✦ Backup & Restore

**Super Export** (Settings → Data Management, or `GET /api/backup/export`) produces one `.zip` with everything restorable:

```
PECHAAN_Backup_2026-08-22_18-45-00.zip
├── manifest.json          # product, version, backup_version, created_at, counts
├── metadata.json
├── database/
│   ├── workers.json           # all person records
│   ├── embeddings.json        # hex-encoded 512-d face vectors
│   ├── attendance.json        # detection/attendance logs
│   ├── activity.json          # working/idle transitions
│   ├── person_history.json    # audit trail
│   ├── late_permissions.json
│   └── worker_roles.json      # carpenter/welder/security/laborer assignments
├── configuration/
│   ├── cameras.json           # camera sources, labels, directions, order
│   ├── attendance_settings.json
│   ├── admin_features.json
│   ├── runtime_settings.json
│   └── retention.json
├── workers/
│   ├── images/                # face snapshots
│   └── recognition/info.json  # model/embedding metadata
├── reports/
└── README.txt                 # what's inside — and what is NOT
```

**Secrets are never exported.** No API keys, passwords, tokens, JWT secrets, DB credentials, and no `.env` file — configuration travels as sanitized metadata. The bundled `README.txt` inside every archive restates this.

**Super Import** (`POST /api/backup/import`, with `POST /api/backup/preview` used by the Settings UI) restores a backup with a hard guarantee:

> ### Never deletes existing data.
> Current DB has Workers A, B, C — backup has B, C, D, E → after import: **A, B, C, D, E**. A survives untouched; B/C are matched, not duplicated; D/E are added.

How matching and merging work:

- **Duplicate detection order:** `pehchaan_id` → type-appropriate ID number (employee ID / worker ID / visitor pass / restricted ref.) → phone. Two different workers sharing a name are *not* merged.
- **Existing record** → preserved; missing fields are filled in from the backup; nothing is overwritten wholesale.
- **Existing files** (snapshots) → never overwritten; only new files land on disk.
- **Existing settings** (`configuration/*.json`) → imported only if absent locally, otherwise the local file wins.
- **Idempotent re-import** → identical attendance/activity/history/permission rows are skipped, so restoring the same backup twice changes nothing.
- **Transactional** → validate archive → validate manifest → prepare → apply → commit. On failure the DB session rolls back; a failed import leaves no half-written records.

The Settings UI shows a preview (new / existing / conflicting workers, embeddings, log counts) before anything is written, then step-by-step progress and a success summary like *"12 workers added, 8 merged"* — always with the note that no existing data was deleted.

---

## ✦ Feature Status Table

| Feature | Status |
|---|---|
| Live multi-camera monitoring (USB / RTSP / phone IP webcam) | ✅ Implemented |
| Face detection + 1:N recognition, offline | ✅ Implemented |
| Person/body detection (YOLOX-nano) | ✅ Implemented |
| Pose skeleton overlay (RTMPose-m) | ✅ Implemented (toggleable) |
| Working / idle classification + FSM smoothing | ✅ Implemented (rule-based) |
| Activity timeline, per-person summary, date-range analytics | ✅ Implemented |
| Worker roles for classification (carpenter/welder/security/laborer) | ✅ Implemented |
| Attendance engine (sessions, grace, cutoff, capped deduction) | ✅ Implemented |
| Directional premises (inside/outside) | ✅ Implemented |
| Restricted-person live alerts | ✅ Implemented |
| Workers directory, archive, transfer, audit history | ✅ Implemented |
| Bulk imports (Excel roster, photo folders) + exports (CSV/XLSX/PDF) | ✅ Implemented |
| Super Export / Super Import with safe merge | ✅ Implemented |
| Data retention auto-archive | ✅ Implemented |
| Role-based access with per-page admin toggles | ✅ Implemented |
| Dark/light industrial-glass UI | ✅ Implemented |
| Daily attendance + activity reporting (separate pages) | ✅ Implemented |
| Single combined daily-worker-report document | 🟡 Partially (via Attendance + Activity exports) |
| Manual confirm/reject review of flagged intervals | 🟡 Partially (late permissions only) |
| Factory zones & zone-wise reports | 🕒 Planned |
| ML action recognition (TCN/LSTM) | 🕒 Planned |

---

## ✦ Installation

### Prerequisites

| | Linux | Windows | macOS |
|---|---|---|---|
| Python | 3.10+ | 3.10+ | 3.10+ (Homebrew) |
| Node.js | 18+ | 18+ | 18+ (Homebrew) |
| Build tools | `python3-dev`, `libgl1` | Visual C++ Build Tools 2019+ | Xcode Command Line Tools |

---

### 🍎 macOS (incl. Apple Silicon M1–M5)

```bash
# 0. One-time prerequisites (skip anything already installed)
xcode-select --install             # build deps for opencv/insightface
brew install python node           # https://brew.sh

# 1. Enter the project
cd ~/Downloads/"CYBERJOAR PROJECTS"/PECHAAN_2

# 2. Create & activate a virtualenv
python3 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install --upgrade pip && pip install -r requirements.txt
cd frontend && npm install && cd ..
```

> If `pip install` can't find a wheel for `onnxruntime`/`insightface` on a brand-new Python, install `python@3.12` via Homebrew and recreate the venv with `python3.12 -m venv venv`.

**Run (two terminals):**

| Terminal A — Backend | Terminal B — Frontend |
|---|---|
| `source venv/bin/activate`<br>`python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload` | `cd frontend && npm run dev` |

Open **http://localhost:5173**

- **Webcam permission:** macOS will prompt for Camera access for your terminal app the first time. Approve it, or grant later under System Settings → Privacy & Security → Camera.
- **Apple Silicon GPU:** plain `onnxruntime` ships Apple's **CoreML Execution Provider** — set the runtime toggle to AUTO/GPU in Settings to use it (see [Inference Providers](#-gpucpu-inference-providers)).

---

### 🪟 Windows

```powershell
# 1. Enter the project
cd C:\Users\YourName\Downloads\CYBERJOAR PROJECTS\PECHAAN_2

# 2. Create & activate virtualenv
python -m venv venv
.\venv\Scripts\Activate.ps1
# If script execution is blocked first run:
# Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# 3. Install dependencies
pip install --upgrade pip && pip install -r requirements.txt
cd frontend && npm install && cd ..
```

**Run (two terminals):**

| Terminal A — Backend | Terminal B — Frontend |
|---|---|
| `.\venv\Scripts\Activate.ps1`<br>`python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload` | `cd frontend && npm run dev` |

Open **http://localhost:5173**

> **Laggy webcam?** Add `CAMERA_BACKEND=dshow` to `.env`.

---

### 🐧 Linux (Ubuntu / Debian)

```bash
sudo apt update && sudo apt install -y python3-dev libgl1 python3-venv nodejs npm

cd /path/to/PECHAAN_2
python3 -m venv venv && source venv/bin/activate
pip install --upgrade pip && pip install -r requirements.txt
cd frontend && npm install && cd ..
```

**Run (two terminals):**

| Terminal A — Backend | Terminal B — Frontend |
|---|---|
| `source venv/bin/activate`<br>`python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload` | `cd frontend && npm run dev` |

Open **http://localhost:5173**

> **First run?** The face model pack downloads automatically (~50 MB) on first start; later runs are fully offline.

### Desktop installers (offline .exe / .deb)

This repo ships packaging pipelines that bundle backend + models + frontend into native installers:

| Platform | Script |
|---|---|
| Windows | `windows-exe/packaging/build_windows.ps1` |
| Linux | `linux-deb/packaging/build_linux.sh` |
| macOS | via the GitHub Actions workflow (`.github/workflows/build-desktop.yml`, macOS runner job) |

Each installer must be built on its own OS — PyInstaller cannot cross-compile.

---

## ✦ GPU/CPU Inference Providers

All AI inference runs through **ONNX Runtime**, locally and offline. There is no env-var for this — it's a **live toggle** (AUTO / GPU / CPU) in **Settings → Runtime Configuration**, persisted in `instance/runtime_settings.json` and switchable without restart:

| Mode | Behaviour |
|---|---|
| **AUTO** *(default)* | Uses a GPU provider whenever ONNX Runtime reports one available; falls back to CPU otherwise |
| **GPU** | Forces the best available provider — **CUDA** on Linux/Windows with NVIDIA GPUs, **CoreML** on Apple Silicon (M1–M5), plus DirectML/OpenVINO/ROCm where installed |
| **CPU** | Always CPU |

Check what's active anytime:

```bash
curl -s http://localhost:8000/api/system/runtime
# → { "mode": "auto", "active_provider": "CoreMLExecutionProvider", ... }
```

Pose models: YOLOX-nano and RTMPose-m are Apache-2.0 licensed; face models come from the InsightFace zoo. Place pose weights under `models/pose/` (`yolox_nano.onnx`, `rtmpose_m.onnx`).

---

## ✦ Third-Party Models — SAM 3 (optional, experimental)

[SAM 3](https://github.com/facebookresearch/sam3) (Meta "Segment Anything with Concepts") is an **optional** add-on for **on-demand text-prompt concept search** — e.g. type *"person lying down"* or *"person on phone"* and highlight matching people in a video frame or a Daily-Review snapshot. It is **not** part of the live pipeline and **not** an activity classifier.

**Hardware reality — SAM 3 is CUDA-only.** It has no MPS/Metal path and relies on
CUDA bf16 autocast for its scoring head. Forced onto CPU/MPS it *runs* but the
presence/class scores collapse (≈0.1 for everything) and MPS asserts on
unimplemented ops. So the service **refuses to run without an NVIDIA GPU** and the
panel says so. Everything is wired up — point it at a CUDA box and it just works.

**Setup (free):**

```bash
# 1. Vendored code (git-ignored — not committed)
git clone https://github.com/facebookresearch/sam3 third_party/sam3

# 2. Python deps — install the SAM 3 requirements file, THEN the package with
#    --no-deps so it can't downgrade numpy 2.x (opencv / onnxruntime need it)
./venv/bin/pip install -r requirements-sam3.txt
./venv/bin/pip install --no-deps -e third_party/sam3

# 3. Gated weights — accept the SAM License once, then authenticate
#    https://huggingface.co/facebook/sam3   (click "Agree and access repository")
#    https://huggingface.co/settings/tokens (create a READ token)
./venv/bin/pip install -U huggingface_hub
./venv/bin/hf auth login          # paste the token   (or set HF_TOKEN in .env)
```

First use downloads `sam3.pt` (~3 GB) into the HuggingFace cache. Without setup, the
SAM 3 panel shows the reason (not installed / not authenticated / no CUDA) and
nothing else is affected.

**Experiment without a GPU (optional, output is rough).** Set these in `.env` and
restart the backend — SAM 3 will then run on CPU/MPS and draw its best guesses,
but scores are unreliable so don't trust the results:

| `.env` var | value | effect |
|---|---|---|
| `SAM3_ALLOW_NON_CUDA` | `1` | let the service start without an NVIDIA GPU |
| `SAM3_DEVICE` | `cpu` \| `mps` \| *(blank)* | force a device; blank auto-detects. `cpu` avoids MPS "operator not supported" fallbacks |
| `SAM3_CONF` | `0.05` (default off-CUDA) → `0.0` | score cut-off for a match to be drawn; lower it if nothing shows |

---

## ✦ Environment Configuration

Copy `.env.example` → `.env` and adjust. Placeholder values shown — never commit real secrets:

```ini
# ── Face recognition ─────────────────────────────────────
FACE_MODEL_PACK=buffalo_sc        # 'buffalo_sc' fast default · 'buffalo_l' heavier/more accurate
SIMILARITY_THRESHOLD=0.42         # cosine threshold (0.30–0.99); tune ±0.05 for your site
DET_SIZE=960                      # detection input size; drop to 640 on weak CPUs
CAMERA_CAPTURE_WIDTH=1280         # requested USB capture resolution
CAMERA_CAPTURE_HEIGHT=720
RECOGNITION_INTERVAL=10           # frames between full recognitions (USB cams)
NETWORK_CAM_RECOGNITION_INTERVAL=5
BOX_SMOOTHING=0.6                 # EMA snap toward fresh detections

# ── Cameras ──────────────────────────────────────────────
CAMERA_INDEX=0                    # primary USB camera index
CCTV_RTSP_URLS=                   # comma-separated RTSP URLs (phone IP webcam works too)

# ── Body detection / activity (per-camera) ───────────────
POSE_ENABLED=false                # master switch; also toggled live from the Live header / Settings
POSE_DET_MODEL=models/pose/yolox_nano.onnx
POSE_MODEL=models/pose/rtmpose_m.onnx
POSE_INTERVAL=0.15               # seconds per USB camera; ~0.08 on GPU
POSE_INTERVAL_NETWORK=0.30       # slower cadence for RTSP / phone cameras
POSE_KPT_THRESH=0.3              # keypoint confidence (0..1)
POSE_MAX_PERSONS=4               # cap top-down pose cost per frame
POSE_DOWNSCALE_LONGSIDE=960      # shrink frame before det+pose (0 = off)
POSE_GLOBAL_MAX_INFLIGHT=2       # concurrent heavy inferences across ALL cameras
POSE_SKIP_IF_NO_FACES=false      # skip pose on cameras with nobody in view
IDLE_GRACE_SECONDS=180           # pause length before a worker counts as idle

# ── Smoking-pose estimate (hand-to-mouth gesture) ────────
SMOKING_ENABLED=true             # false to disable the 'smoking' state entirely
SMOKING_WRIST_HEAD_DIST=0.55     # wrist→mouth distance / torso length
SMOKING_ELBOW_ANGLE_MAX=75       # elbow must be at least this bent (deg)
SMOKING_MOTION_MAX=0.06          # gross-body-motion ceiling (normalised)
SMOKING_MIN_HOLD_FRAC=0.45       # fraction of the recent window hand-at-mouth
SMOKING_RELEASE_SECONDS=6.0      # dwell before leaving the 'smoking' state

# ── CPU threading ────────────────────────────────────────
OMP_NUM_THREADS=8                 # set ≈ your physical core count
MKL_NUM_THREADS=8
OPENBLAS_NUM_THREADS=8
NUMEXPR_NUM_THREADS=8
VECLIB_MAXIMUM_THREADS=8

USE_CUDA=0                        # legacy flag; prefer the live Runtime toggle in Settings
```

---

## ✦ Quick Start

Verified commands from a clean checkout:

```bash
git clone <your-repo-url> PECHAAN_2
cd PECHAAN_2

# Backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Frontend
cd frontend && npm install && cd ..

# Sanity-check the backend code compiles
python3 -m compileall backend

# Run
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload   # terminal A
cd frontend && npm run dev                                                  # terminal B
```

Open **http://localhost:5173** — add a camera on the **Cameras** page, register a few workers, and you're live. Interactive API docs: **http://localhost:8000/docs**.

---

## ✦ PECHAAN 2.0 Changelog

### Latest — SAM 3 concept search (optional)

- New **`/api/sam3/*`** + a `SAM 3 concept search` panel under the Analyse Video player and an **"Ask SAM 3"** button on Daily-Review snapshots. Type a short phrase (chips: `lying down`, `on a phone`, `sleeping`, `sitting on the floor`, `smoking`, or free text) → the current paused frame is sent to Meta's SAM 3, and every matching person is outlined on an overlay canvas with a confidence score.
- Fully **lazy + optional**: no `torch`/`sam3` import until you press Run; `cuda → mps → cpu` auto-detect; clear "not installed / not authenticated / no CUDA" state with the exact setup commands. Not part of the live pipeline. See *Third-Party Models — SAM 3*.
- **SAM 3 is CUDA-only** — verified it runs on Apple Silicon only behind a stack of compat shims (triton stub, `device="cuda"` redirect, fp32 forcing, `pin_memory` no-op) *and even then the scores are unusable*, so the service refuses non-CUDA by default. `.env` escape hatches for experimenting off-GPU: `SAM3_ALLOW_NON_CUDA=1`, `SAM3_DEVICE=cpu|mps`, `SAM3_CONF=0.0` (score cut-off). Works out of the box on an NVIDIA GPU with none of these set.

### Repo reorg

- Deleted the stale flattened **1.x mirror at the repo root** (`/main.py` v1.2.6, `/routers/`, `/services/`, `/config.py`, `/models.py`, …). Everything already ran from `backend/`; nothing imported the root copies.
- Vendored **SAM 3** moved to `third_party/sam3/` (inner `.git` removed) and **git-ignored** — clone it locally, see *Third-Party Models*.
- Design docs moved to `docs/`. `.gitignore` hardened (`third_party/`, `*.pt`/`*.pth`/`*.safetensors`, `buffalo_*/`, `.pytest_cache/`, `.ruff_cache/`, `*.crdownload`). `pytest.ini` now pins `testpaths = tests` so third-party test suites aren't collected.

### Daily-Review snapshots, Analyse Video cleanup, layout fixes

- **Daily-Review filmstrip** — the live camera loop now saves a small person-crop (skeleton + verdict badge burned in) per face-matched worker every ~30 s (and on every state change), into `storage/activity_snapshots/` + a new `activity_snapshots` table, pruned after `ACTIVITY_SNAPSHOT_RETENTION_DAYS` (14). Daily Review shows a whole-day filmstrip and, when you drag a span, the snapshots inside it — so you can *see* whether someone was working before marking it. New `GET /api/activity/daily/{id}/snapshots`.
- **Analyse Video — broken jobs & rename** — `list_jobs()` now always fills `analysis_id` / filename / status even for old or partial `meta.json`, so cancelled/failed rows are identifiable and deletable (the `DELETE /undefined` 404 is gone). Added row **checkboxes + "Delete selected"**, a **"Clear cancelled / failed"** button, per-row **✎ rename** (`PATCH /{id}` — label only), and `POST /bulk-delete`.
- **Analyse Video — layout** — video is now full width, the 106-person **Persons Breakdown is a bounded, scrollable grid below it**, the per-person timeline is capped + scrollable, and the whole page scrolls instead of running off-screen.
- **#live control bar** — Grid / Body Detection / Start / Snapshot / Model are one equal-height, equal-shape row; the model selector moved to the end.
- **#activity / #dailyreview** — header no longer clips; the page scrolls itself.

### Universal "working vs not working", live model switch, Daily Review

- **One universal work rule** (`backend/services/work_rule.py`), shared by the live and offline engines: **LYING is never working**; WALKING / BENDING is working; a SITTING / STANDING person is working while they keep moving even a little, and becomes **not working** only after ~15 s of true stillness. Job roles no longer gate the verdict.
- **`#analyze` formulas fixed** — the state machine no longer *starts* in ACTIVE, LYING detection is much looser (couch / reclined poses register), demo thresholds lowered so short clips classify correctly, and `activity_rate` / the report / the person cards are now **Working vs Not-Working** (a lying-still clip reads ~0 % working). Clicking a Persons-Breakdown card now **seeks and pauses**.
- **Live model switch** — a **Model** selector under the Live header toggles the pose engine per the running system: **RTMPose-m (fast)** / **YOLOv8-m Pose (accurate)** / **YOLOv8-n Pose (light)** (`POST /api/system/pose-settings {engine}`). The live overlay now matches `#analyze`: verdict-coloured box + skeleton, a multi-line `#id NAME · POSTURE / WORKING|NOT WORKING / move NN%` badge, and a bottom-left `working N | not working M | lying L` HUD.
- **Skeleton accuracy** — a `_clean_skeleton` gate drops garbage detections (needs ≥6 confident joints, a real torso, keypoints inside a plausible person box), fixing "lines drawn on random objects".
- **Activity dashboard rework** — header no longer clips; per-worker **daily timeline bars** (green working / red not-working / amber smoking), a **movement score + sparkline** per person, live **posture + seconds-since-movement**, and Working-vs-Not-Working framing instead of just "idle".
- **Daily Review** (new page, `/#dailyreview`) — pick a worker + day, drag across the timeline to mark a span **Working** / **Not working** with a note; overrides win in every total and in a downloadable **per-worker-per-day report** (CSV + PDF). Backed by a new `activity_overrides` table and `/api/activity/daily/*` endpoints.
- **Settings → Logs** — a **date filter** shows only that day's log lines.

### Body detection on every camera, smoking estimate, Liquid Glass

- **Per-camera body detection** — the pose worker and activity manager are now instantiated **once per camera** (heavy ONNX sessions shared process-wide via `PoseModelBundle`). Skeletons + working/idle badges now render correctly on **every** camera in the Live grid instead of bleeding between streams. Safeguards added: `POSE_MAX_PERSONS`, `POSE_DOWNSCALE_LONGSIDE`, a global in-flight semaphore, and a slower `POSE_INTERVAL_NETWORK` for RTSP/phone cameras.
- **Live "Body Detection" toggle** — one click in the Live Monitoring header turns the overlay on/off for all cameras (`POST /api/system/pose-settings`); a per-camera opt-out map is supported too. Master toggle also remains in Settings.
- **Smoking-pose estimate** — a new `smoking` activity state from a sustained **hand-to-mouth gesture** (wrist near mouth + bent elbow + low body motion, held over a ~90-frame ring). Wired end-to-end: `SMOKING?` video badge, `smoking (est.)` dashboard pills, a "Smoking breaks" KPI, a summary column, `smoking_estimate` export column, and — in the **offline Video Analysis** module — a `SMOKING` event type, snapshots, `gesture_seconds` in `summary.json`, a timeline column and a "Gesture Estimates" section in `report.md`. It is **not** cigarette detection (drinking / phone / eating can trigger it), counts as neither working nor idle, and is for human review only. Toggle via `SMOKING_ENABLED` / `{"smoking_estimate": false}`.
- **Liquid Glass UI pass** — macOS-style refinements: SF-first system font stack, richer frosted-glass blur, a `.mac-window` + traffic-light window primitive, keyboard focus rings, a single consistent rounded icon set (lucide) replacing the hand-rolled SVG switch, a redesigned frosted **boot splash**, a glass **Restricted-Person alert** window, and a proper `favicon.svg` (macOS squircle) + web manifest.
- Latent fix: the pose worker no longer gates on the static `POSE_ENABLED` constant, so the runtime toggle actually works without a restart.

### 2.0 — Worker-first direction

What changed in this release — real, verifiable changes:

- **Worker-first product direction** — the platform now presents itself around workers, shifts, attendance and productivity intelligence for factories, workshops and warehouses.
- **Old sector-specific wording removed** across registration, directories, filters, reports, alerts, guides and docs; categories re-labelled to factory roles mapped onto the same schema: **Employee · Worker · Visitor · Restricted** (stored values unchanged, old records keep working).
- **New reference data** — factory departments, grades (Manager / Supervisor / Operator) with matching designations, visitor types, and apprentice/contract/intern worker classes.
- **PEHCHAAN ID updates** — Visitor IDs now issue under `PEH/VIS/…`, restricted records under `PEH/RST/…`; grade codes `MGR/SUP/OPR` added (legacy codes still honoured).
- **Complete UI redesign — "Industrial Glass"**: translucent cards with backdrop blur, deep charcoal/navy surfaces, electric-cyan primary + violet secondary, soft layered shadows, ambient glows, floating glass sidebar, modern line icons, and Dark/Light glass themes replacing the old look.
- **Live vs Activity separation** — `/#live` is pure camera monitoring (streams, detections, skeletons); `/#activity` is analytics only (no video): current states, today-at-a-glance stats, working-vs-idle summaries, role assignment and exports.
- **Production-hours framing** — Presence vs Working vs Idle vs Unknown documented and surfaced honestly, with the exact activity-ratio formula and configurable thresholds (`IDLE_GRACE_SECONDS` etc.).
- **Super Export** — one-click full backup zip: workers, embeddings, attendance, activity, history, permissions, roles, camera config, settings, snapshots. Secrets excluded by design.
- **Super Import** — validated, transactional, **non-destructive merge** with duplicate prevention (PEHCHAAN ID → ID number → phone), idempotent log re-imports, existing files/settings preserved, and a pre-import preview dialog with counts and Cancel / Import & Merge actions.
- **Settings → Data Management** — polished Export/Import cards with staged progress feedback and result summaries.
- **Backend hardening** — backup service rollback-on-failure, corrected retention-settings filename, sanitised configuration export.

### Offline Video Analysis (New in 2.0)
- **Multi-Person Offline Processing**: Upload recorded shopfloor, warehouse, or office footage (MP4, AVI, MOV, MKV, WEBM, M4V; ≤ 2 GB).
- **Simultaneous Tracking**: Every person in frame is tracked (`ByteTrack`), gets a skeleton overlay, posture classification (`STANDING`, `SITTING`, `WALKING`, `BENDING`, `LYING`), state machine evaluation (`ACTIVE`, `LOW_MOVEMENT`, `IDLE`, `PROLONGED_IDLE`), and a **smoking-pose estimate** (`SMOKING` events + `gesture_seconds`).
- **Scale Invariance & Translation Cancellation**: Motion speed and limb activity are normalised by body scale and torso length, subtracting camera/walking translation so hands working are distinguished from idle standing.
- **Local Artifacts**: Generates `annotated.mp4`, `summary.json`, `tracks.json`, `events.json`, `timeline.csv`, snapshots, and written Markdown reports in `storage/analyses/<analysis_id>/`.
- **Configurable YAML**: Controlled by `config/video_analysis.yaml`.

> **Tuning note for production deployment:**
> The default values in `config/video_analysis.yaml` (e.g., `idle_seconds: 30`, `prolonged_idle_seconds: 90`) are configured for short demonstration clips. On real factory footage, raise `idle_seconds` toward **180–300 s** and `prolonged_idle_seconds` toward **600 s**. Never ship short demo thresholds to a live production site.

---

## ❓ FAQ & Troubleshooting

| Problem | Solution |
|---|---|
| **Webcam not detected** | Set `CAMERA_BACKEND=dshow` in `.env` (Windows). On Linux install `libgl1`. On macOS grant Camera permission to your terminal app. |
| **Too many false positives** | Raise `SIMILARITY_THRESHOLD` toward `0.50`. |
| **Too many unknowns** | Lower it toward `0.35`, add more/better photos for the affected workers. |
| **Everyone shows idle too quickly** | Increase `IDLE_GRACE_SECONDS` (default 180 s) or `idle_seconds` in `config/video_analysis.yaml`. |
| **GPU badge shows CPU** | Check Settings → Runtime Configuration is AUTO/GPU and that ONNX Runtime was installed on that machine. |
| **Port 8000 busy** | Start on another port (`--port 8001`) and update the proxy targets in `frontend/vite.config.js`. |
| **Import failed** | Nothing was deleted — the import rolls back cleanly. Fix the reported archive problem and retry. |
| **Model download fails** | First run needs internet once; afterwards everything stays offline. |

---

<div align="center">

<br/>

<img src="https://readme-typing-svg.demolab.com?font=Inter&weight=600&size=15&pause=100000&color=8B5CF6&center=true&vCenter=true&width=760&height=42&lines=Fully+offline+%C2%B7+No+cloud+%C2%B7+Your+data+never+leaves+your+machine" alt="Fully offline · No cloud · Your data never leaves your machine" />

<br/>

**PECHAAN 2.0** · CyberJoar AI

*AI-assisted worker visibility: who's present, who's working, who's idle — with humans making the final call.*

<br/>

</div>
