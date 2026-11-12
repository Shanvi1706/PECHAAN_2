# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for the Pehchan backend (onedir, CPU-only, fully offline).

Run from the `windows-exe/` directory on Windows:
    pyinstaller packaging/pehchan-backend.spec --noconfirm

Consumes the build working tree produced by build_windows.ps1:
    build/run_server.py          ← entry (overlaid from overrides/)
    build/backend/               ← copied source + overrides + 1-line patch
    build/frontend/dist/         ← built React SPA
    build/models/buffalo_sc/     ← shipped model packs (offline)
    build/models/buffalo_l/
    resources/.env               ← bundled default config

Output: build/dist/pehchan-backend/pehchan-backend.exe (+ DLLs & data alongside).
"""
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

# ── Paths (resolved from the spec location) ──────────────────────────────────
# SPECPATH is the directory containing this spec file (PyInstaller injects it).
SPEC_DIR = os.path.dirname(SPECPATH) if os.path.isfile(SPECPATH) else SPECPATH
ROOT     = os.path.abspath(os.path.join(SPEC_DIR, '..')) if os.path.basename(SPEC_DIR) == 'packaging' else SPEC_DIR
BUILD_DIR   = os.path.join(ROOT, 'build')
RES_DIR     = os.path.join(ROOT, 'resources')

# collect_submodules() below does REAL imports via sys.path (unlike Analysis(),
# which only consults `pathex`), so BUILD_DIR must be on sys.path here too or
# `import backend` fails silently and collect_submodules('backend') returns [].
if BUILD_DIR not in sys.path:
    sys.path.insert(0, BUILD_DIR)

ENTRY = os.path.join(BUILD_DIR, 'run_server.py')

# ── Bundle the read-only assets the backend serves / loads ───────────────────
# Required — build fails loudly (via Analysis()) if these are missing, same as
# before.
datas = [
    (os.path.join(BUILD_DIR, 'frontend', 'dist'),        os.path.join('frontend', 'dist')),
    (os.path.join(BUILD_DIR, 'models', 'buffalo_sc'),    os.path.join('models', 'buffalo_sc')),
    # PECHAAN 2.0: Pose estimation models (live body-pose overlay)
    (os.path.join(BUILD_DIR, 'models', 'pose'),          os.path.join('models', 'pose')),
    # Staged by build_windows.ps1 from resources/default.env (".env" is git-ignored).
    (os.path.join(BUILD_DIR, '.env'),                    '.'),
    # Company logo for PDF report headers (export_service.py reads it via
    # config.RESOURCE_DIR / 'frontend' / 'src' / 'assets' / 'logo.png').
    (os.path.join(BUILD_DIR, 'frontend', 'src', 'assets', 'logo.png'),
     os.path.join('frontend', 'src', 'assets')),
]

# Optional-feature models (object_detector/*, reid/*, yolov8m-pose.pt,
# yolov8n-pose.pt, yolo11n.pt) are NO LONGER bundled here — they're
# downloaded on demand at runtime, writable DOWNLOADABLE_MODEL_DIR, from
# Settings → Models (see backend/services/model_catalog.py and
# backend/routers/system.py's /api/system/models endpoints). This keeps the
# installer small; only the two models the app is useless without (face
# recognition + the default pose engine, both in `datas` above) still ship.

# buffalo_l is optional — only bundled if build_windows.ps1 staged it.
if os.path.isdir(os.path.join(BUILD_DIR, 'models', 'buffalo_l')):
    datas.append((os.path.join(BUILD_DIR, 'models', 'buffalo_l'), os.path.join('models', 'buffalo_l')))

binaries = []
hiddenimports = []

# ── Heavy native packages need their data files + dynamic submodules ──────────
# torch/ultralytics: REQUIRED, not optional — backend/services/byte_face_tracker.py
# (imported at module level by camera_service.py, which every live camera depends
# on) does `from ultralytics.trackers... import ...` at the top of the file, which
# transitively imports torch. Previously excluded below (see `excludes=` further
# down) with torch/ultralytics absent from requirements-build.txt entirely — that
# combination meant the frozen backend would fail to import camera_service.py at
# all, the moment any camera tried to start. CPU-only torch is sufficient (this
# app already treats CUDA as an untested/unreachable path elsewhere, and the
# GPU-accelerated side of things goes through onnxruntime, not torch) — install it
# from the CPU wheel index (see requirements-build.txt) to avoid bundling torch's
# much larger CUDA-enabled build.
for pkg in ('insightface', 'onnxruntime', 'cv2', 'sklearn', 'skimage',
            'numpy', 'PIL', 'pillow_heif', 'torch', 'torchvision', 'ultralytics',
            'matplotlib', 'mediapipe'):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# CUDA runtime DLLs from onnxruntime-gpu's nvidia-*-cu12 dependencies.
for pkg in ('nvidia.cuda_runtime', 'nvidia.cublas', 'nvidia.cudnn',
            'nvidia.cufft', 'nvidia.curand', 'nvidia.cusolver',
            'nvidia.cusparse', 'nvidia.nvjitlink'):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# Dynamically-imported bits PyInstaller can miss.
hiddenimports += [
    'comtypes', 'pygrabber', 'pygrabber.dshow_graph',
    'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on',
    'sqlalchemy.dialects.sqlite',
    'multipart',
    'openpyxl', 'reportlab',
    'pillow_heif',
    # onnxruntime native modules
    'onnxruntime', 'onnxruntime.capi', 'onnxruntime.capi._pybind_state',
]
hiddenimports += collect_submodules('backend')

# Collect onnxruntime binaries (DLLs/SOs) for PyInstaller
try:
    from PyInstaller.utils.hooks import collect_all
    d, b, h = collect_all('onnxruntime')
    datas += d
    binaries += b
    hiddenimports += h
except Exception:
    pass


a = Analysis(
    [ENTRY],
    pathex=[BUILD_DIR],          # so `import backend.*` resolves
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[os.path.join(ROOT, 'overrides', 'onxruntime_preload.py')],
    # matplotlib: REQUIRED, not optional (same story as torch above) —
    # backend/services/pdf_charts.py and daily_review_report.py both import it
    # at module level to render report PDF bar charts; it's in root
    # requirements.txt but was missing from requirements-build.txt and
    # excluded here, which would have silently broken every PDF report with a
    # chart (Attendance/Premises download, Daily Review) in the frozen build.
    excludes=['tkinter', 'PyQt5', 'PySide2', 'tensorflow'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='pehchan-backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,               # no extra console window; Electron owns the UI
    icon=os.path.join(ROOT, 'desktop', 'icons', 'logo.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='pehchan-backend',
)
