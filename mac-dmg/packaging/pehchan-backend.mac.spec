# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for the PECHAAN 2.0 backend on macOS (onedir, fully offline).

Run from the `mac-dmg/` directory on macOS (build_mac.sh does this):
    pyinstaller packaging/pehchan-backend.mac.spec --noconfirm

Consumes the build working tree produced by build_mac.sh:
    build/run_server.py          <- entry (overlaid from overrides/)
    build/backend/               <- copied source + 1-line main.py patch
    build/frontend/dist/         <- built React SPA
    build/models/buffalo_sc/     <- face recognition (required)
    build/models/buffalo_l/      <- optional, bundled only if staged
    build/models/pose/           <- default live pose engine (required)
    build/.env                   <- bundled default config

Output: build/dist/pehchan-backend/pehchan-backend (Mach-O + _internal/).

Mirrors windows-exe/packaging/pehchan-backend.spec (the up-to-date PECHAAN 2.0
spec) minus Windows-only bits: no comtypes/pygrabber hidden imports, no
onnxruntime DLL-preload runtime hook, no CUDA DLL collection, no .ico.
Optional-feature models (object detectors, re-ID, YOLO pose, MediaPipe .task)
are NOT bundled — they download on demand from Settings → Models.
"""
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

# ── Paths (resolved from the spec location) ──────────────────────────────────
SPEC_DIR = os.path.dirname(SPECPATH) if os.path.isfile(SPECPATH) else SPECPATH
ROOT     = os.path.abspath(os.path.join(SPEC_DIR, '..')) if os.path.basename(SPEC_DIR) == 'packaging' else SPEC_DIR
BUILD_DIR = os.path.join(ROOT, 'build')

# collect_submodules() below does REAL imports via sys.path (unlike Analysis(),
# which only consults `pathex`), so BUILD_DIR must be on sys.path here too or
# `import backend` fails silently and collect_submodules('backend') returns [].
if BUILD_DIR not in sys.path:
    sys.path.insert(0, BUILD_DIR)

ENTRY = os.path.join(BUILD_DIR, 'run_server.py')

# ── Bundle the read-only assets the backend serves / loads ───────────────────
datas = [
    (os.path.join(BUILD_DIR, 'frontend', 'dist'),     os.path.join('frontend', 'dist')),
    (os.path.join(BUILD_DIR, 'models', 'buffalo_sc'), os.path.join('models', 'buffalo_sc')),
    (os.path.join(BUILD_DIR, 'models', 'pose'),       os.path.join('models', 'pose')),
    (os.path.join(BUILD_DIR, '.env'),                 '.'),
    # Company logo for PDF report headers (export_service.py reads it via
    # config.RESOURCE_DIR / 'frontend' / 'src' / 'assets' / 'logo.png').
    (os.path.join(BUILD_DIR, 'frontend', 'src', 'assets', 'logo.png'),
     os.path.join('frontend', 'src', 'assets')),
]
if os.path.isdir(os.path.join(BUILD_DIR, 'models', 'buffalo_l')):
    datas.append((os.path.join(BUILD_DIR, 'models', 'buffalo_l'), os.path.join('models', 'buffalo_l')))
# config/video_analysis.yaml is deliberately NOT shipped: its
# model.pose_weights is a CWD-relative "models/..." path that would point
# inside the app bundle. Without the file, load_config() uses the dataclass
# defaults, which resolve pose weights in the writable downloaded-models dir.

binaries = []
hiddenimports = []

# ── Heavy native packages need their data files + dynamic submodules ──────────
# torch/ultralytics are REQUIRED: byte_face_tracker.py (imported by
# camera_service.py, which every live camera needs) imports ultralytics'
# tracker at module level. matplotlib is required by the PDF report charts.
for pkg in ('insightface', 'onnxruntime', 'cv2', 'sklearn', 'skimage',
            'numpy', 'PIL', 'torch', 'torchvision', 'ultralytics',
            'matplotlib', 'mediapipe', 'lap'):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

# Dynamically-imported bits PyInstaller can miss (macOS set).
hiddenimports += [
    'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on',
    'sqlalchemy.dialects.sqlite',
    'multipart',
    'openpyxl', 'reportlab',
    'onnxruntime', 'onnxruntime.capi', 'onnxruntime.capi._pybind_state',
]
hiddenimports += collect_submodules('backend')


a = Analysis(
    [ENTRY],
    pathex=[BUILD_DIR],          # so `import backend.*` resolves
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],            # win32-only onnxruntime preload not needed on macOS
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
    console=True,                # headless Mach-O launched by Electron; stdout piped to logs
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='pehchan-backend',
)
