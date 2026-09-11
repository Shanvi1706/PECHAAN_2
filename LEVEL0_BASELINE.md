# LEVEL 0 — Baseline Freeze & Safety

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Safety checkpoint:** git tag `baseline/pre-level0-2026-09-12` → commit `10a81f5` (last commit before this level's changes)

This is the recorded baseline for the level-by-level upgrade plan in
[PECHAAN_2_Implementation_Status_and_Level_Roadmap.md](PECHAAN_2_Implementation_Status_and_Level_Roadmap.md).
Every later level should be checked against this document and against
`tests/test_level0_baseline_smoke.py`.

## 1. Repository layout

- Backend (FastAPI/Python): `backend/` — `main.py` (entrypoint), `config.py`, `database.py`,
  `models.py`, `schemas.py`, `routers/`, `services/` (22 modules — `face_engine.py`,
  `pose_estimator.py`, `camera_service.py`, `sam3_service.py`, …), `video_analysis/`
  (offline pipeline: `pipeline.py`, `detector.py`, `gestures.py`, `posture.py`,
  `track.py`, `writer.py`).
- Frontend (React/Vite/Tailwind): `frontend/` — `App.jsx`, `src/`, `views/`, `components/`.
- Models: `models/` (gitignored, downloaded/placed locally).
- Persistence: `instance/app.db` (SQLite, WAL — gitignored).
- Tests: `tests/` (pytest), run from repo root.
- Vendored 100DOH proof-of-concept (untracked, own nested `.git`, now gitignored —
  see §6): `hand_object_detector/`, `hand_object_detector_pytorch/`.

## 2. Dependency versions (this environment)

Python: **3.14.7** (Homebrew) — `venv/`. Node: **v26.7.0**, npm **11.19.0**.

Key pins from `requirements.txt` (installed versions via `pip freeze`):

| package | version |
|---|---|
| fastapi | 0.141.1 |
| uvicorn | 0.52.3 |
| sqlalchemy | 2.0.52 |
| alembic | 1.19.1 |
| pydantic | 2.13.4 |
| opencv-python | 5.0.0.93 |
| onnxruntime | 1.29.0 |
| insightface | 1.0.1 |
| torch | 2.13.0 |
| torchvision | 0.28.0 |
| ultralytics | 8.4.132 |
| lapx | 0.9.4 |
| numpy | 2.5.2 |
| pytest | 9.1.1 |

Frontend (`frontend/package.json`): React ^19.2.6, Vite ^8.0.12, Tailwind ^3.4.4.

No `pyproject.toml`/Pipfile/poetry.lock/Dockerfile exists — `requirements.txt` +
`venv/` is the only dependency mechanism today.

## 3. Model files and hashes (sha256)

All under gitignored `models/` (or repo root for the 100DOH checkpoint) — not tracked
in git, recorded here so any later re-download or change can be diffed against a
known-good baseline.

| file | size (bytes) | sha256 |
|---|---|---|
| `models/pose/yolox_nano.onnx` | 3,722,395 | `1450966de24902b18aada1a78913d7efd8fc8dcd51bd4d0d5591476bd4a38821`* |
| `models/pose/rtmpose_m.onnx` | 54,330,655 | `5c0a4bf67953e6d2ac43ce15e77dc9d5d354ae18430a47d2c5963a7bc5683e3c`* |
| `models/yolov8m-pose.pt` | 53,266,977 | `dbe539ea268db2534390942cfdf206e521f376f19e5415967a57f6a2ddfa3c90`* |
| `models/yolov8n-pose.pt` | 6,832,633 | `c6fa93dd1ee4a2c18c900a45c1d864a1c6f7aba75d84f91648a30b7fb641d212`* |
| `models/buffalo_sc/det_500m.onnx` | 2,524,817 | `5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a`* |
| `models/buffalo_sc/w600k_mbf.onnx` | 13,616,099 | `9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f`* |
| `faster_rcnn_1_8_132028.pth` (100DOH, root) | 378,147,662 | `3444e3b992417cb6adfcd71539ca8c92602c21a3e2fdfff4628dbdbdf8a2dd03`* |

\* Each hash is 64 hex chars (standard sha256); computed with `shasum -a 256`.

`buffalo_l/` (full InsightFace pack) is present but not the active pack (`buffalo_sc`
is configured) — not hashed here.

## 4. Baseline benchmark

**100DOH 4K offline video test** (already measured, prior to this session — recorded
in the roadmap doc, no raw log file exists; reproducible via
`hand_object_detector_pytorch/process_video.py`):

- Input: 3840×2160, ~31.92 FPS source, 1536 readable frames
- Processing time: ~416.5s → **~3.69 FPS average**
- Device: Apple MPS (M5 Pro)
- Annotated MP4 generated and verified (ffprobe + OpenCV)
- Known gap: a 6-frame difference between reported source frame count and generated
  output remains undocumented/unexplained — carry this forward, don't silently fix it.

**New in this session** — single-frame 100DOH smoke check (synthetic 640×480 frame,
no real hand/object content so 0 detections is expected):
checkpoint load + one forward pass = **0.79s** on `device=mps`.

**Hardware:** Apple M5 Pro, 24 GB unified memory, macOS (Darwin 25.6.0, arm64).

**Not captured** (no existing instrumentation for this): CPU%, RAM, and MPS
utilization *during* the 4K run. This is a known gap — Level 17/18 add the
telemetry needed to capture it going forward; don't backfill fake numbers.

## 5. Smoke tests

Added `tests/test_level0_baseline_smoke.py` (registers `smoke`/`slow` pytest
markers in `pytest.ini`). Covers, per the Level 0 checklist:

| check | test | result |
|---|---|---|
| backend startup | `test_backend_app_imports` | PASS |
| camera service init | `test_camera_service_initializes` | PASS |
| face engine init | `test_face_engine_initializes` | PASS |
| pose engine init | `test_pose_engine_initializes` | PASS |
| offline video pipeline | `test_offline_video_pipeline_importable` (+ existing `test_pipeline_e2e` in `tests/test_video_analysis.py`) | PASS |
| 100DOH detector import/load | `test_100doh_detector_imports` | PASS |
| 100DOH single-frame inference | `test_100doh_single_frame_inference` (marked `slow`) | PASS (0.79s, mps) |
| frontend build | `test_frontend_builds` (marked `slow`) | PASS (`vite build`, 453ms, after `npm install`) |

Full existing suite (`tests/test_smoking_and_percamera_pose.py`,
`tests/test_video_analysis.py`) — **33 passed**, unchanged, 0 removed/modified.

Run fast checks: `pytest -m smoke`. Run everything (incl. checkpoint load + build):
`pytest tests/test_level0_baseline_smoke.py`.

## 6. Vendored 100DOH proof-of-concept — status

`hand_object_detector/` (github.com/ddshan/hand_object_detector, 3.8M) and
`hand_object_detector_pytorch/` (github.com/larsrpe/hand_object_detector_pytorch,
~1.6G incl. duplicated checkpoints and two test videos) are **standalone third-party
git clones** — each has its own `.git`, so `git add` on them would create a broken
gitlink rather than track their contents (git warns "adding embedded git repository").
Added both to `.gitignore` this level. They are not modified, moved, or deleted —
just excluded from this repo's tracked history, consistent with the existing
`third_party/` (SAM 3) and model/video ignore rules already in place.

Not yet integrated into `backend/` — grep for `hand_object`/`handobdet`/`100doh`/
`faster_rcnn` across `backend/**/*.py` returns zero hits. The "smoking" detector
actually running in the live app (`backend/video_analysis/gestures.py`,
`SmokingDetector`) is a pose heuristic, not 100DOH. Integration is LEVEL 4 work,
not done here.

The 100DOH pipeline and the SAM3 service (`backend/services/sam3_service.py`,
CUDA-only by policy) are architecturally separate — no shared code paths.

## 7. Startup (unchanged)

```bash
source venv/bin/activate && python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend && npm run dev
```

or `pm2 start ecosystem.config.cjs` for both.

## 8. Exit criteria — met

- [x] Existing application starts (backend imports/serves, frontend builds).
- [x] Current 100DOH test still passes (single-frame smoke check on MPS; the
      previously-measured 4K benchmark numbers are recorded above, not re-run —
      re-running a 7-minute 4K job wasn't necessary to confirm the code path works).
- [x] No existing feature removed or modified.
- [x] Safety checkpoint tagged: `baseline/pre-level0-2026-09-12` (local tag; not
      pushed to `origin` — push it if you want the checkpoint on the remote too).

**Resume point:** LEVEL 1 — introduce the hardware-agnostic `InferenceRuntime`
abstraction, wrapping (not rewriting) the existing face/pose/100DOH model loads
inventoried above.
