import os
import sys
import logging
from pathlib import Path
from dotenv import load_dotenv

# ──────────────────────────────────────────────────────────────────────────────
# Path resolution — works in 3 modes:
#   1. Dev (running from source)        → everything next to the repo (BASE_DIR)
#   2. Frozen by PyInstaller (onedir)   → read-only assets next to the exe / _MEIPASS
#   3. Packaged in the Electron app     → Electron injects PEHCHAN_RESOURCE_DIR
#                                          (read-only bundle) and PEHCHAN_DATA_DIR
#                                          (writable, e.g. %APPDATA%\Pehchan)
#
# RESOURCE_DIR : read-only, ships with the app → models/, frontend/dist, .env
# DATA_DIR     : writable, per-user           → instance/ (DB + JSON), storage/
# ──────────────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent


def _frozen_base() -> Path:
    """Directory of bundled read-only resources when frozen by PyInstaller."""
    # onedir build: data files sit next to the executable (sys._MEIPASS == that dir).
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        return Path(meipass)
    return BASE_DIR


_is_frozen = getattr(sys, 'frozen', False)

# Read-only resources (models, frontend, default .env).
_res_env = os.getenv('PEHCHAN_RESOURCE_DIR')
RESOURCE_DIR = Path(_res_env) if _res_env else (_frozen_base() if _is_frozen else BASE_DIR)

# Writable, per-user data (database, instance config, snapshots).
_data_env = os.getenv('PEHCHAN_DATA_DIR')
DATA_DIR = Path(_data_env) if _data_env else BASE_DIR

# Load the bundled default .env first, then any user .env in DATA_DIR (overrides).
for _ep in (RESOURCE_DIR / '.env', DATA_DIR / '.env'):
    if _ep.exists():
        load_dotenv(dotenv_path=_ep, override=True)

# Use all available CPU cores for ONNX Runtime, OpenCV, NumPy, and OpenMP
CPU_COUNT = os.cpu_count() or 1
for _var in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
             'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_var, str(CPU_COUNT))

# ── Recognition ───────────────────────────────────────────────────────────────
# InsightFace model pack used by the shared face engine.
#   'buffalo_sc' = lightweight SCRFD det_500m + ArcFace w600k_mbf — ~10x faster.
#   'buffalo_l'  = heavier det_10g + w600k_r50 — more accurate, slower.
FACE_MODEL_PACK       = os.getenv('FACE_MODEL_PACK', 'buffalo_sc').lower()
RECOGNITION_MODEL     = FACE_MODEL_PACK  # kept for status/back-compat display
# Detection input size — the frame is scaled so its long side fits this before
# detection. Bigger = small/distant faces keep enough pixels to be found
# (longer recognition range); smaller = faster. 960 is a good balance: detection
# runs in a background thread (AsyncDetector) so raising it does NOT lower the
# streamed FPS, only how often fresh detections arrive. Drop to 640 on weak CPUs.
_det = os.getenv('DET_SIZE', '960')
try:
    _d = int(_det)
    DET_SIZE = (_d, _d)
except ValueError:
    DET_SIZE = (960, 960)
# Resolution requested from USB webcams. Higher res = more pixels on a face at a
# given distance = it can be recognised from further away. Ignored by network /
# RTSP sources (their resolution is fixed by the stream). Set 0 to keep the
# driver default.
try:
    CAMERA_CAPTURE_WIDTH  = int(os.getenv('CAMERA_CAPTURE_WIDTH',  '1280'))
    CAMERA_CAPTURE_HEIGHT = int(os.getenv('CAMERA_CAPTURE_HEIGHT', '720'))
except ValueError:
    CAMERA_CAPTURE_WIDTH, CAMERA_CAPTURE_HEIGHT = 1280, 720
# Cosine-similarity threshold tuned for buffalo_sc / ArcFace embeddings (0..1).
# buffalo_sc clusters lower than AdaFace, so the default is ~0.42, not 0.68.
SIMILARITY_THRESHOLD  = float(os.getenv('SIMILARITY_THRESHOLD', '0.42'))
RECOGNITION_INTERVAL  = int(os.getenv('RECOGNITION_INTERVAL', '10'))
# Network cameras (phone webcam, RTSP) already carry network latency — run
# full recognition less often so inference doesn't compound the delay.
NETWORK_CAM_RECOGNITION_INTERVAL = int(os.getenv('NETWORK_CAM_RECOGNITION_INTERVAL', '5'))
# Box position smoothing (EMA factor toward each fresh detection, 0..1).
# Higher = the on-screen rectangle snaps to the face faster (less trailing);
# lower = smoother but laggier. Pure arithmetic, so tuning this does NOT affect
# stream FPS. Optical flow glides the box between detections regardless.
BOX_SMOOTHING = max(0.1, min(0.95, float(os.getenv('BOX_SMOOTHING', '0.6'))))

# ── Camera ────────────────────────────────────────────────────────────────────
CAMERA_INDEX  = int(os.getenv('CAMERA_INDEX', '0'))
_rtsp_raw     = os.getenv('CCTV_RTSP_URLS', '')
CCTV_RTSP_URLS = [u.strip() for u in _rtsp_raw.split(',') if u.strip()] if _rtsp_raw else []

# ── System ────────────────────────────────────────────────────────────────────
USE_CUDA     = os.getenv('USE_CUDA', '0') == '1'
# Read-only (ships with app). model_download.py uses MODEL_DIR.parent as the
# InsightFace root, so models must live at <RESOURCE_DIR>/models/<pack>/.
MODEL_DIR    = RESOURCE_DIR / 'models'
# Built React SPA served by main.py's catch-all.
FRONTEND_DIST = RESOURCE_DIR / 'frontend' / 'dist'
# Writable (per-user).
STORAGE_DIR  = DATA_DIR / 'storage'
INSTANCE_DIR = DATA_DIR / 'instance'

# Only the writable dirs need creating; MODEL_DIR ships pre-populated & read-only.
os.makedirs(STORAGE_DIR,  exist_ok=True)
os.makedirs(INSTANCE_DIR, exist_ok=True)

# ── Database ──────────────────────────────────────────────────────────────────
_db_path     = (INSTANCE_DIR / 'app.db').resolve()
DATABASE_URL = os.getenv('DATABASE_URL', f"sqlite:///{_db_path.as_posix()}")

# ── Logger ────────────────────────────────────────────────────────────────────
logger = logging.getLogger('cyberjoar')
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

# ── Runtime config (in-memory; resets on restart) ────────────────────────────
_runtime: dict = {}

def get_threshold() -> float:
    return float(_runtime.get('threshold', SIMILARITY_THRESHOLD))

def set_threshold(v: float) -> None:
    _runtime['threshold'] = round(max(0.30, min(0.99, float(v))), 3)
