<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:22d3ee,100:8b5cf6&height=240&section=header&text=PECHAAN%202.0&fontSize=72&fontColor=ffffff&fontAlignY=36&desc=AI-Powered%20Worker%20%26%20Factory%20Intelligence%20%E2%80%94%20Attendance%20%E2%80%A2%20Activity%20%E2%80%A2%20Productivity&descAlignY=56&descSize=18&animation=fadeIn" width="100%" />

<br/>

<img src="./frontend/src/assets/logo.png" alt="PECHAAN logo" width="140"
  style="border-radius:20px; margin: 10px 0;
    box-shadow: 0 8px 32px rgba(34,211,238,0.30);" />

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
<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=16&pause=1000&color=22D3EE&center=true&vCenter=true&width=800&lines=Who+is+present%2C+who+is+working%2C+who+is+idle+%E2%80%94+and+for+how+long;100%25+Offline+%C2%B7+No+Cloud+%C2%B7+Your+Data+Stays+Local;Face+Recognition+%2B+Body+Pose+on+Ordinary+CCTV+and+USB+Cameras;Working+%2F+Idle+Timelines%2C+Daily+Reports+%26+CSV%E2%82%ACExcel%E2%82%ACPDF+Exports;Super+Export+%2F+Super+Import+%E2%80%94+One-Zip+Backup+with+Safe+Merge;AI-Assisted+Estimates+Built+for+Human+Review" alt="Typing SVG" />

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

It watches your existing cameras (USB webcams or RTSP/CCTV streams) fully offline, recognises registered workers on sight, logs their presence automatically, and — when pose estimation is enabled — classifies what they are doing as **working** or **idle**, building shift timelines, daily summaries, and exportable reports.

Everything runs **locally**: camera or NVR → local PC → YOLOX person detection → RTMPose skeleton → face recognition → activity analysis → SQLite database → reports. No cloud, no subscriptions, and your video never leaves the machine.

> **A note on honesty:** PECHAAN's classifications are *AI-assisted estimates that support human review* — not infallible ground truth. A person detected on camera was *present*; whether they were *productive* is a judgement the reports make easy, but never decide for you.

---

## ✦ Features

### Implemented (verified in code)

| | | |
|---|---|---|
| 👁️ **Live Monitoring** (`/#live`) — multi-camera MJPEG grid | 🧠 **1:N Face Recognition** — SCRFD + ArcFace, offline ONNX Runtime | 🦴 **Pose & Skeleton Overlay** — RTMPose-m + YOLOX-nano (toggle in Settings) |
| 🏃 **Working / Idle Classification** — rule-based per role, smoothed by an FSM | 📊 **Activity Dashboard** (`/#activity`) — analytics only, no video | 📅 **Attendance Engine** — sessions, late arrivals, grace period, capped late deduction |
| 🧭 **Directional Premises** — entry/exit camera-aware inside/outside view | 🧑‍🏭 **Workers Directory** — register, edit, transfer, archive, audit trail | 🆔 **PEHCHAAN ID** — searchable role-path identity for every person |
| 📸 **Flexible Registration** — photos, webcam, bulk folders, Excel rosters | ⚡ **Quick Register from Live Feed** — one click on an unknown face | 🔔 **Restricted-Person Alerts** — instant popup when a flagged person is seen |
| 📤 **Report Exports** — CSV · Excel · PDF across workers, log, attendance, activity | 🌙 **Dark / Light Industrial-Glass Themes** | ♻️ **Data Retention** — 40–180 day auto-archive with pre-purge report generation |
| 💾 **Super Export / Super Import** — one-zip backup, non-destructive merge | 🔐 **Role-Based Access** — public / admin / superadmin with per-page toggles | 🖥️ **Live GPU Switch** — AUTO / GPU / CPU without restart |

### Planned / Future (not yet built)

| Feature | Status |
|---|---|
| Factory zone mapping (machine areas, corridors, entrances, dispatch…) with zone-wise reports | Planned |
| One-file **Daily Worker Report PDF** combining presence + activity + flags per worker | Partially covered today by the Attendance report + Activity export |
| Manual review queue for flagged intervals (confirm / reject / uncertain states) | Planned — today: restricted-person alerts are acknowledged live, and late-permission requests have an approve/reject flow |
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
│ PoseEstimator    YOLOX-nano person box → RTMPose-m 17-keypoint skeleton  │
│                  (runs on its own cadence; never blocks display)         │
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
                              ├─► Rule-based classifier (per assigned role)
                              ├─► Activity FSM (voting + dwell + idle grace)
                              └─► state transition ► ActivityLog (working / idle)
                                          │
                                          ▼
                          Time aggregation ► Daily summary ► Reports
```

### Backend services

| Service | Role |
|---|---|
| `camera_service` | USB/RTSP capture, streaming, snapshotting, activity-transition logging |
| `face_engine` / `recognition_service` | InsightFace model packs, embedding gallery, cosine matching |
| `pose_estimator` | YOLOX-nano detection + RTMPose-m SimCC keypoints (ONNX) |
| `activity_classifier` | Per-role rule classifier, FSM smoothing, track association |
| `attendance_settings_service` / `reports.py` | Grace/cutoff/deduction rules, session clustering, exports |
| `retention_service` | Scheduled nightly archive-and-purge with report generation |
| `backup_service` | Super Export archive creation, validation, non-destructive import |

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

# ── Pose estimation / activity ───────────────────────────
POSE_ENABLED=false                # true to enable skeleton + working/idle tracking
POSE_DET_MODEL=models/pose/yolox_nano.onnx
POSE_MODEL=models/pose/rtmpose_m.onnx
POSE_INTERVAL=0.15                # seconds; ~0.08 on GPU, ~0.15 on CPU
POSE_KPT_THRESH=0.3               # keypoint confidence (0..1)
IDLE_GRACE_SECONDS=180            # pause length before a worker counts as idle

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
- **Multi-Person Offline Processing**: Upload recorded shopfloor, warehouse, or office footage (MP4, AVI, MOV, MKV, WEBM).
- **Simultaneous Tracking**: Every person in frame is tracked (`ByteTrack`), gets a skeleton overlay, posture classification (`STANDING`, `SITTING`, `WALKING`, `BENDING`, `LYING`), and state machine evaluation (`ACTIVE`, `LOW_MOVEMENT`, `IDLE`, `PROLONGED_IDLE`).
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

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:8b5cf6,100:22d3ee&height=120&section=footer&animation=fadeIn" width="100%" />

<br/>

**PECHAAN 2.0** · CyberJoar AI — Fully offline · No cloud · Your data never leaves your machine

*AI-assisted worker visibility: who's present, who's working, who's idle — with humans making the final call.*

<br/>

</div>
