import os
import sys
import logging
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Path resolution — works in 3 modes ──────────────────────────────────────
#   1. Dev (running from source)        → everything next to the repo (BASE_DIR)
#   2. Frozen by PyInstaller (onedir)   → read-only assets next to the exe / _MEIPASS
#   3. Packaged in the Electron app     → Electron injects PEHCHAAN_RESOURCE_DIR
#                                          (read-only bundle) and PEHCHAN_DATA_DIR
#                                          (writable, e.g. %APPDATA%\Pehchan)
#
# RESOURCE_DIR: read-only, ships with the app (models/, frontend/dist, .env).
# DATA_DIR: writable, per-user (instance/, storage/, logs/).
#
# This used to live only in a separate windows-exe/overrides/backend/config.py
# that the Windows build Copy-Item'd OVER this entire file — meaning every
# setting below this point (and there are hundreds) silently did not exist in
# the packaged .exe, because that override was a stale, long-unmaintained
# snapshot of a much earlier version of this file. Merged inline instead, so
# there is exactly one config.py and it can't drift out of sync with itself.
def _frozen_base() -> Path:
    """Directory of bundled read-only resources when frozen by PyInstaller."""
    meipass = getattr(sys, '_MEIPASS', None)  # onedir build: data sits next to the exe
    return Path(meipass) if meipass else BASE_DIR


_is_frozen = getattr(sys, 'frozen', False)

_res_env = os.getenv('PEHCHAN_RESOURCE_DIR')
RESOURCE_DIR = Path(_res_env) if _res_env else (_frozen_base() if _is_frozen else BASE_DIR)

_data_env = os.getenv('PEHCHAN_DATA_DIR')
DATA_DIR = Path(_data_env) if _data_env else BASE_DIR

# Load the bundled default .env first, then any user .env in DATA_DIR (overrides).
# In dev, RESOURCE_DIR == DATA_DIR == BASE_DIR, so this is just BASE_DIR/.env
# loaded once — identical to this file's previous behavior.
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
# stream FPS.
BOX_SMOOTHING = max(0.1, min(0.95, float(os.getenv('BOX_SMOOTHING', '0.6'))))
# Minimum seconds between AsyncDetector face-detection+recognition cycles.
# 0 = no throttle (today's default — runs flat-out, paced only by inference
# latency and the single-slot fifo). Mirrors POSE_INTERVAL's pattern; no
# Settings UI yet, same as POSE_INTERVAL itself.
FACE_DETECT_INTERVAL = float(os.getenv('FACE_DETECT_INTERVAL', '0.0'))
# ByteTrack's track_buffer (frames a lost track is kept before removal), used
# by the live face tracker (byte_face_tracker.py). Frame-count based because
# the live async detector has no fixed fps; ~20 frames approximates the old
# 0.8s MAX_MISS grace period at a typical live detection cadence.
FACE_TRACK_BUFFER_FRAMES = int(os.getenv('FACE_TRACK_BUFFER_FRAMES', '20'))

# ── Camera ────────────────────────────────────────────────────────────────────
CAMERA_INDEX  = int(os.getenv('CAMERA_INDEX', '0'))
_rtsp_raw     = os.getenv('CCTV_RTSP_URLS', '')
CCTV_RTSP_URLS = [u.strip() for u in _rtsp_raw.split(',') if u.strip()] if _rtsp_raw else []

# ── System ────────────────────────────────────────────────────────────────────
USE_CUDA     = os.getenv('USE_CUDA', '0') == '1'
# Read-only, ships with the app (pre-populated model packs, built frontend).
MODEL_DIR     = RESOURCE_DIR / 'models'
FRONTEND_DIST = RESOURCE_DIR / 'frontend' / 'dist'   # built React SPA; main.py's catch-all serves this
# Writable, per-user (identical to RESOURCE_DIR-based paths in dev, where
# RESOURCE_DIR == DATA_DIR == BASE_DIR — this split only matters once frozen).
STORAGE_DIR  = DATA_DIR / 'storage'
INSTANCE_DIR = DATA_DIR / 'instance'
LOG_DIR      = DATA_DIR / 'logs'
# Writable, per-user home for models the user downloads on demand from
# Settings → Models (see services/model_catalog.py) — everything EXCEPT the
# bundled face-recognition pack and the default pose engine, which stay on
# the read-only MODEL_DIR above. In dev this is the same physical models/
# folder as MODEL_DIR (DATA_DIR == BASE_DIR), so nothing changes locally;
# only a frozen/packaged build sees the two diverge (MODEL_DIR → read-only
# RESOURCE_DIR, this → writable DATA_DIR).
DOWNLOADABLE_MODEL_DIR = DATA_DIR / 'models'

os.makedirs(MODEL_DIR,              exist_ok=True)
os.makedirs(DOWNLOADABLE_MODEL_DIR, exist_ok=True)
os.makedirs(STORAGE_DIR,            exist_ok=True)
os.makedirs(INSTANCE_DIR,           exist_ok=True)
os.makedirs(LOG_DIR,                exist_ok=True)

# ── Database ──────────────────────────────────────────────────────────────────
_db_path     = (INSTANCE_DIR / 'app.db').resolve()
DATABASE_URL = os.getenv('DATABASE_URL', f"sqlite:///{_db_path.as_posix()}")

# ── Logger ────────────────────────────────────────────────────────────────────
from logging.handlers import RotatingFileHandler

logger = logging.getLogger('cyberjoar')
if not logger.handlers:
    # Stream (console) handler
    _sh = logging.StreamHandler()
    _sh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    logger.addHandler(_sh)
    
    # Rotating file handler (10MB per file, max 10 backups)
    _fh = RotatingFileHandler(
        LOG_DIR / 'app.log',
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
        encoding='utf-8'
    )
    _fh.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    logger.addHandler(_fh)
    logger.setLevel(logging.INFO)

# ── Pose Estimation (PECHAAN 2.0) ──────────────────────────────────────────────
POSE_ENABLED         = os.getenv('POSE_ENABLED', 'false').lower() == 'true'
POSE_DET_MODEL       = os.getenv('POSE_DET_MODEL', str(MODEL_DIR / 'pose' / 'yolox_nano.onnx'))
POSE_MODEL           = os.getenv('POSE_MODEL', str(MODEL_DIR / 'pose' / 'rtmpose_m.onnx'))
# Inference interval (seconds) — how often to run pose estimation per camera.
# On GPU ~0.08 (12–15 Hz); on CPU ~0.15 (6–7 Hz).
POSE_INTERVAL        = float(os.getenv('POSE_INTERVAL', '0.15'))
# Confidence threshold for keypoints (0..1)
POSE_KPT_THRESH      = float(os.getenv('POSE_KPT_THRESH', '0.3'))
# Input size for RTMPose (width, height) — RTMPose-m uses 192x256
POSE_INPUT_SIZE      = (192, 256)
# SimCC split ratio (RTMPose uses 2.0)
POSE_SIMCC_RATIO     = 2.0
# Idle grace period (seconds) — how long to wait before marking a worker idle
IDLE_GRACE_SECONDS          = float(os.getenv('IDLE_GRACE_SECONDS', '180'))
# Minor-movement threshold (normalised motion units) — motion below this is non-productive / idle
MINOR_MOVEMENT_THRESHOLD    = float(os.getenv('MINOR_MOVEMENT_THRESHOLD', '0.035'))
# Long idle threshold (seconds) — continuous idle beyond this flags long_idle (default 5 min = 300s)
LONG_IDLE_THRESHOLD_SECONDS = float(os.getenv('LONG_IDLE_THRESHOLD_SECONDS', '300.0'))

# ── Per-camera pose performance safeguards (PECHAAN 2.0) ──────────────────────
# The pose worker is per-camera; these keep N cameras from melting the CPU.
POSE_MAX_PERSONS         = int(os.getenv('POSE_MAX_PERSONS', '4'))          # top-N largest boxes per frame
POSE_DOWNSCALE_LONGSIDE  = int(os.getenv('POSE_DOWNSCALE_LONGSIDE', '960')) # shrink frame before det+pose
POSE_INTERVAL_NETWORK    = float(os.getenv('POSE_INTERVAL_NETWORK', '0.30'))# slower cadence for RTSP/phone cams
POSE_SKIP_IF_NO_FACES    = os.getenv('POSE_SKIP_IF_NO_FACES', 'false').lower() == 'true'
POSE_GLOBAL_MAX_INFLIGHT = int(os.getenv('POSE_GLOBAL_MAX_INFLIGHT', '2'))  # concurrent heavy inferences across all cameras

# ── Hand/object detection — 100DOH (PECHAAN 2.0, LEVEL 4) ─────────────────────
# Off by default, same convention as POSE_ENABLED: this wires a genuinely new,
# heavy model (Faster R-CNN ResNet-101) into pipelines that didn't use it
# before, and its live-pipeline crop source (a worker's body bbox) only
# exists when pose is also enabled for that camera.
HAND_OBJECT_ENABLED  = os.getenv('HAND_OBJECT_ENABLED', 'false').lower() == 'true'
# Seconds between 100DOH calls per camera/job — one call per tick. LEVEL 5
# alternates hot (a worker currently mid-contact) / cold (plain round-robin)
# picks rather than pure round-robin, so cost still stays bounded to one
# call per tick regardless of how many workers are in frame, but a worker
# already in contact gets checked far more often than 1-in-N.
HAND_OBJECT_INTERVAL = float(os.getenv('HAND_OBJECT_INTERVAL', '1.0'))

# ── MediaPipe Hand / Holistic Landmarker ──────────────────────────────────────
# Fully offline (.task bundles run locally; no API key). Off by default like
# every other detector; the .task files are on-demand downloads from
# Settings → Models into DOWNLOADABLE_MODEL_DIR/mediapipe/. Hand Landmarker =
# 21 3D points + left/right per hand; Holistic = pose + face mesh + both
# hands for a single person. See services/adapters/mediapipe_landmarkers.py.
MP_HAND_LANDMARKER_ENABLED     = os.getenv('MP_HAND_LANDMARKER_ENABLED', 'false').lower() == 'true'
MP_HOLISTIC_LANDMARKER_ENABLED = os.getenv('MP_HOLISTIC_LANDMARKER_ENABLED', 'false').lower() == 'true'
MP_HAND_LANDMARKER_PATH     = os.getenv('MP_HAND_LANDMARKER_PATH', str(DOWNLOADABLE_MODEL_DIR / 'mediapipe' / 'hand_landmarker.task'))
MP_HOLISTIC_LANDMARKER_PATH = os.getenv('MP_HOLISTIC_LANDMARKER_PATH', str(DOWNLOADABLE_MODEL_DIR / 'mediapipe' / 'holistic_landmarker.task'))
MP_HAND_MAX_HANDS = int(os.getenv('MP_HAND_MAX_HANDS', '4'))
# GPU delegate is opt-in: measured on Apple Silicon (mediapipe 1.2.3) the
# Metal delegate dropped detections (1 of 2 hands; holistic found nothing)
# vs. the CPU/XNNPACK delegate, which is already ~5 ms/frame.
MP_USE_GPU = os.getenv('MP_USE_GPU', 'false').lower() == 'true'
# Seconds between MediaPipe calls per camera (both models are ~5 ms on GPU,
# so this can be fast; landmarks are reused/drawn between calls).
MP_LANDMARK_INTERVAL = float(os.getenv('MP_LANDMARK_INTERVAL', '0.1'))
# Landmarks older than this are dropped rather than drawn over a newer frame.
MP_LANDMARK_MAX_AGE = float(os.getenv('MP_LANDMARK_MAX_AGE', '0.5'))
# After this many failed calls in a row a landmarker is rebuilt (self-healing).
MP_MAX_CONSECUTIVE_ERRORS = int(os.getenv('MP_MAX_CONSECUTIVE_ERRORS', '3'))
# A USB/built-in camera that delivers no new frame for this long is treated
# as stalled: 'signal lost' frame shown, capture reopened with backoff.
USB_STALL_SECONDS = float(os.getenv('USB_STALL_SECONDS', '3.0'))

# ── Contact event debounce (PECHAAN 2.0, LEVEL 5) ─────────────────────────────
# A closed contact interval shorter than this is noise, not a real
# interaction — filtered out of both live exposure and the offline job's
# final output. A gap between two same-type intervals for the same hand
# shorter than the merge window is flicker — stitched into one interval
# instead of two. Naming mirrors EventsConfig's min_event_seconds/
# merge_gap_seconds in video_analysis/config.py.
CONTACT_MIN_EVENT_SECONDS = float(os.getenv('CONTACT_MIN_EVENT_SECONDS', '1.0'))
CONTACT_MERGE_GAP_SECONDS = float(os.getenv('CONTACT_MERGE_GAP_SECONDS', '2.0'))

# ── Industrial object detection (PECHAAN 2.0, LEVEL 6) ────────────────────────
# Off by default, same convention as HAND_OBJECT_ENABLED/POSE_ENABLED. The
# model file at OBJECT_DETECTOR_MODEL_PATH is the actual source of truth for
# what classes can be detected — a plain COCO-pretrained checkpoint (e.g.
# yolov8n.pt) covers almost none of a real industrial taxonomy (screwdriver,
# wrench, drill, grinder, ... — none exist in COCO's 80 classes). The
# default here is instead an open-vocabulary "YOLO-World" checkpoint (see
# adapters/object_detector.py's module docstring) with OBJECT_DETECTOR_VOCAB
# below as its text-prompted class list — zero-shot, so real precision/
# recall is lower than a model actually fine-tuned on these classes, but it
# needs no labeled training data and works today. Swapping in a future
# custom-trained checkpoint with real industrial classes (once one exists)
# is still just this path changing, not a code change. See LEVEL6_STATUS.md.
OBJECT_DETECTOR_ENABLED  = os.getenv('OBJECT_DETECTOR_ENABLED', 'false').lower() == 'true'
OBJECT_DETECTOR_MODEL_PATH = os.getenv('OBJECT_DETECTOR_MODEL_PATH', str(DOWNLOADABLE_MODEL_DIR / 'object_detector' / 'yolov8s-worldv2.pt'))
# Only consulted when OBJECT_DETECTOR_MODEL_PATH is a YOLO-World checkpoint
# (filename contains "world") — ignored by a plain YOLO checkpoint, which
# always reports its own fixed training classes instead. Edit this list (an
# env var, being a single string, is a poor fit for a class list — use
# set_object_detector_vocab() / the runtime override below) to match
# whatever tools/PPE actually matter on your floor; each entry is a free-text
# prompt, so multi-word phrases like "power drill" work fine.
OBJECT_DETECTOR_VOCAB = [
    'screwdriver', 'wrench', 'power drill', 'angle grinder', 'hammer',
    'pliers', 'hand saw', 'measuring tape', 'tool box', 'hard hat',
    'safety vest', 'safety goggles', 'ladder', 'fire extinguisher',
]
# Seconds between object-detector calls per camera/job — runs on the FULL
# frame (unlike HAND_OBJECT_INTERVAL's per-worker crop), since an industrial
# object isn't necessarily near any worker. No round-robin needed — there's
# no per-worker crop to select between.
OBJECT_DETECTOR_INTERVAL = float(os.getenv('OBJECT_DETECTOR_INTERVAL', '1.0'))
OBJECT_DETECTOR_CONFIDENCE = float(os.getenv('OBJECT_DETECTOR_CONFIDENCE', '0.4'))
# Max pixel distance (bbox-center to bbox-center) for associating a detected
# object with a worker track or an open hand contact — see
# object_detection_normalizer.py's associate().
OBJECT_ASSOCIATION_MAX_DISTANCE = float(os.getenv('OBJECT_ASSOCIATION_MAX_DISTANCE', '150'))
# Max pixel distance (worker's foot point to nearest station polygon edge)
# for the live Zone Work State card to label a worker "near <station>"
# rather than just "elsewhere" — a worker inside no zone but within this
# distance of one. Twice OBJECT_ASSOCIATION_MAX_DISTANCE above: station
# polygons are drawn much larger than a hand-object contact radius, so the
# same threshold would call almost everyone "elsewhere".
ZONE_NEARBY_MAX_DISTANCE = float(os.getenv('ZONE_NEARBY_MAX_DISTANCE', '300'))
# Config-driven remap from the loaded model's raw class names to the app's
# own taxonomy — this is the "make the class list model/config driven" the
# roadmap asks for. Only classes present here get remapped; everything else
# passes through under its raw model name unchanged. Edit this dict (or
# swap the model file above) rather than touching detector code.
OBJECT_CLASS_MAP = {
    'cell phone': 'phone',
    'scissors': 'hand_tool',
    'person': 'person',
}

# Standard COCO-80 class names (minus 'person', which is already its own
# separate pose-detection stage) — opt-in via get_general_objects_enabled(),
# merged onto the industrial OBJECT_DETECTOR_VOCAB/custom_detection_prompts
# list by get_effective_detection_prompts() below. Restores the general
# "phone, chair, cup, ..." detection a plain COCO-pretrained checkpoint used
# to give for free, before OBJECT_DETECTOR_MODEL_PATH switched to an
# open-vocabulary model restricted to the industrial-only vocabulary above —
# open-vocabulary backends only ever report classes they're explicitly told
# to look for, so without this list "phone"/"chair"/"cup" are structurally
# undetectable no matter how confident the model would otherwise be.
OBJECT_DETECTOR_GENERAL_VOCAB = [
    'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat',
    'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench',
    'bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra',
    'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee',
    'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat', 'baseball glove',
    'skateboard', 'surfboard', 'tennis racket', 'bottle', 'wine glass', 'cup',
    'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple', 'sandwich', 'orange',
    'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch',
    'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse',
    'remote', 'keyboard', 'cell phone', 'microwave', 'oven', 'toaster', 'sink',
    'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear',
    'hair drier', 'toothbrush',
]

# ── Multi-model open-vocabulary detection (Phase 1) ──────────────────────────
# Selects which OpenVocabDetector backend (adapters/open_vocab_detector.py)
# camera_service.py's detection cycle uses. All three produce the same
# RawDetection shape, so this is purely a swap of what runs inference —
# nothing downstream (normalizer, live_object_detections, the frontend
# panel) needs to know which one is active. Restart-only, like
# OBJECT_DETECTOR_MODEL_PATH — swapping model families is heavy (a
# different multi-hundred-MB model into memory), not a live toggle.
OPEN_VOCAB_DETECTOR_BACKENDS = ('yoloe', 'yolo_world', 'grounding_dino')
OPEN_VOCAB_DETECTOR = os.getenv('OPEN_VOCAB_DETECTOR', 'yolo_world')  # yoloe | yolo_world | grounding_dino
# Pre-staged local checkpoint for the yoloe backend (see yoloe_adapter.py) —
# same require-a-local-file convention as OBJECT_DETECTOR_MODEL_PATH, kept
# offline-friendly rather than falling back to ultralytics' own
# auto-download-on-first-use behavior.
OPEN_VOCAB_YOLOE_MODEL_PATH = os.getenv('OPEN_VOCAB_YOLOE_MODEL_PATH', str(DOWNLOADABLE_MODEL_DIR / 'object_detector' / 'yoloe-11s-seg.pt'))

# ── Named-object re-identification (ad-hoc, post-LEVEL 16) ───────────────────
# Off by default, same convention as HAND_OBJECT_ENABLED/OBJECT_DETECTOR_ENABLED.
# When enabled, a detected object's crop is embedded (see
# adapters/object_embedding_extractor.py — a generic ImageNet-pretrained
# torchvision backbone, NOT a model trained for object re-identification;
# an honest, disclosed accuracy limitation) and matched against the
# NamedObject/NamedObjectEmbedding tables (named_object_registry.py). Interval-
# gated the same way REID_INTERVAL gates Level 12's embedding extraction.
OBJECT_NAMING_ENABLED = os.getenv('OBJECT_NAMING_ENABLED', 'false').lower() == 'true'
OBJECT_NAMING_INTERVAL = float(os.getenv('OBJECT_NAMING_INTERVAL', '1.0'))
# Cosine-similarity floor for a match — mirrors SIMILARITY_THRESHOLD's role
# for face recognition.
NAMED_OBJECT_MATCH_THRESHOLD = float(os.getenv('NAMED_OBJECT_MATCH_THRESHOLD', '0.6'))

def get_object_naming_enabled() -> bool:
    return bool(_runtime.get('object_naming_enabled', OBJECT_NAMING_ENABLED))

def set_object_naming_enabled(v: bool) -> None:
    _runtime['object_naming_enabled'] = bool(v)
    _save_runtime()

def get_object_naming_interval() -> float:
    return float(_runtime.get('object_naming_interval', OBJECT_NAMING_INTERVAL))

def set_object_naming_interval(v: float) -> None:
    _runtime['object_naming_interval'] = max(0.1, float(v))
    _save_runtime()

# ── Multi-camera spatial intelligence (PECHAAN 2.0, LEVEL 12) ─────────────────
# Off by default, same convention as HAND_OBJECT_ENABLED/OBJECT_DETECTOR_ENABLED.
# A deployment with no CameraOverlap rows configured (the default) sees this
# whole level as a correct, cheap no-op regardless of this flag. The
# checkpoint at REID_MODEL_PATH is downloaded on first use if missing (see
# adapters/reid_extractor.py) — not committed, same as every other model file.
REID_ENABLED = os.getenv('REID_ENABLED', 'false').lower() == 'true'
REID_MODEL_PATH = os.getenv('REID_MODEL_PATH', str(DOWNLOADABLE_MODEL_DIR / 'reid' / 'osnet_x0_25_msmt17.pth'))
# Seconds between re-extracting an appearance embedding for the SAME worker
# while they dwell inside a handoff zone — avoids wasted repeated inference,
# mirrors HAND_OBJECT_INTERVAL.
REID_INTERVAL = float(os.getenv('REID_INTERVAL', '1.0'))
# Below this combined-evidence confidence, try_resolve_entry() returns no
# link — the literal "when evidence is sufficient" exit criterion.
HANDOFF_MIN_CONFIDENCE = float(os.getenv('HANDOFF_MIN_CONFIDENCE', '0.55'))

# ── Activity review snapshots (PECHAAN 2.0 — Daily Review filmstrip) ──────────
# Periodically save a small person-crop (with the skeleton + verdict badge burned
# in) per face-matched worker, so a reviewer can *see* whether they were working.
ACTIVITY_SNAPSHOT_ENABLED        = os.getenv('ACTIVITY_SNAPSHOT_ENABLED', 'true').lower() == 'true'
ACTIVITY_SNAPSHOT_INTERVAL       = float(os.getenv('ACTIVITY_SNAPSHOT_INTERVAL', '30'))   # seconds per person
ACTIVITY_SNAPSHOT_ON_TRANSITION  = os.getenv('ACTIVITY_SNAPSHOT_ON_TRANSITION', 'true').lower() == 'true'
ACTIVITY_SNAPSHOT_RETENTION_DAYS = int(os.getenv('ACTIVITY_SNAPSHOT_RETENTION_DAYS', '14'))
ACTIVITY_SNAPSHOT_MAX_WIDTH      = int(os.getenv('ACTIVITY_SNAPSHOT_MAX_WIDTH', '260'))

# ── Smoking / cigarette-pose estimate (PECHAAN 2.0) ──────────────────────────
# NOT cigarette object detection. A sustained hand-to-mouth gesture: a wrist held
# near the mouth/nose (normalised by torso length) with an acutely bent elbow,
# held across a rolling buffer, with low gross body motion. Approximate — an
# AI-assisted estimate for human review, never proof.
SMOKING_ENABLED          = os.getenv('SMOKING_ENABLED', 'true').lower() == 'true'
SMOKING_WRIST_HEAD_DIST  = float(os.getenv('SMOKING_WRIST_HEAD_DIST', '0.55'))   # * torso length
SMOKING_ELBOW_ANGLE_MAX  = float(os.getenv('SMOKING_ELBOW_ANGLE_MAX', '75'))     # degrees (more bent = smaller)
SMOKING_MOTION_MAX        = float(os.getenv('SMOKING_MOTION_MAX', '0.06'))       # normalised body-motion ceiling
SMOKING_MIN_HOLD_FRAC     = float(os.getenv('SMOKING_MIN_HOLD_FRAC', '0.45'))    # frac of recent frames hand-at-mouth
SMOKING_RELEASE_SECONDS   = float(os.getenv('SMOKING_RELEASE_SECONDS', '6.0'))   # dwell before leaving "smoking"

# ── Phone-use estimate (Activity Dashboard) ──────────────────────────────────
# NOT proof of phone use. A 'phone'-class object-detector hit (LEVEL 6,
# already maps COCO's 'cell phone' -> 'phone') associated with this worker's
# track, held across a rolling buffer the same way the smoking gesture is —
# a phone visible near someone doesn't prove they're using it, same caveat
# this codebase already discloses for smoking.
PHONE_FLAG_ENABLED       = os.getenv('PHONE_FLAG_ENABLED', 'true').lower() == 'true'
PHONE_MIN_HOLD_FRAC      = float(os.getenv('PHONE_MIN_HOLD_FRAC', '0.45'))       # frac of recent frames phone-nearby

# ── Runtime config (LEVEL 16: persisted to instance/runtime_config.json —
# previously in-memory only, resetting on every restart despite already
# having UI + real runtime effect; this was the actual gap Level 16's own
# "every setting must have persistence" line called out) ────────────────────
import json as _json

_RUNTIME_CONFIG_PATH = INSTANCE_DIR / 'runtime_config.json'
_runtime: dict = {}

def _load_runtime() -> None:
    global _runtime
    try:
        if _RUNTIME_CONFIG_PATH.exists():
            _runtime = _json.loads(_RUNTIME_CONFIG_PATH.read_text())
            # JSON object keys are always strings — pose_enabled_map's keys
            # are camera ids (ints) everywhere else in this module.
            if isinstance(_runtime.get('pose_enabled_map'), dict):
                _runtime['pose_enabled_map'] = {int(k): v for k, v in _runtime['pose_enabled_map'].items()}
    except Exception as e:
        logger.warning(f'config: could not load runtime_config.json: {e}')

def _save_runtime() -> None:
    try:
        _RUNTIME_CONFIG_PATH.write_text(_json.dumps(_runtime))
    except Exception as e:
        logger.warning(f'config: could not save runtime_config.json: {e}')

_load_runtime()

def get_threshold() -> float:
    return float(_runtime.get('threshold', SIMILARITY_THRESHOLD))

def set_threshold(v: float) -> None:
    _runtime['threshold'] = round(max(0.30, min(0.99, float(v))), 3)
    _save_runtime()

def get_pose_enabled(camera_id: int | None = None) -> bool:
    """Master pose switch, with optional per-camera opt-out.

    A camera runs pose when the master switch is on AND that camera is not
    explicitly disabled in the per-camera map.
    """
    master = bool(_runtime.get('pose_enabled', POSE_ENABLED))
    if not master or camera_id is None:
        return master
    return bool(_runtime.get('pose_enabled_map', {}).get(int(camera_id), True))

def set_pose_enabled(v: bool) -> None:
    _runtime['pose_enabled'] = bool(v)
    _save_runtime()

def set_pose_enabled_for(camera_id: int, v: bool) -> None:
    _runtime.setdefault('pose_enabled_map', {})[int(camera_id)] = bool(v)
    _save_runtime()

def get_pose_enabled_map() -> dict:
    return dict(_runtime.get('pose_enabled_map', {}))

def get_smoking_enabled() -> bool:
    return bool(_runtime.get('smoking_enabled', SMOKING_ENABLED))

def get_phone_flag_enabled() -> bool:
    return bool(_runtime.get('phone_flag_enabled', PHONE_FLAG_ENABLED))

def set_phone_flag_enabled(v: bool) -> None:
    _runtime['phone_flag_enabled'] = bool(v)
    _save_runtime()

def set_smoking_enabled(v: bool) -> None:
    _runtime['smoking_enabled'] = bool(v)
    _save_runtime()

# ── Live pose engine (which model runs the live #live overlay) ────────────────
#   'rtmpose'  = YOLOX-nano + RTMPose-m (ONNX)      — fastest, default
#   'yolov8m'  = YOLOv8-m Pose (ultralytics)        — most accurate, heavier
#   'yolov8n'  = YOLOv8-n Pose (ultralytics)        — light YOLO fallback
POSE_ENGINES = {
    'rtmpose': {'label': 'RTMPose-m (fast)',        'file': 'models/pose/rtmpose_m.onnx'},
    'yolov8m': {'label': 'YOLOv8-m Pose (accurate)', 'file': str(DOWNLOADABLE_MODEL_DIR / 'yolov8m-pose.pt')},
    'yolov8n': {'label': 'YOLOv8-n Pose (light)',    'file': str(DOWNLOADABLE_MODEL_DIR / 'yolov8n-pose.pt')},
}
POSE_ENGINE_DEFAULT = os.getenv('POSE_ENGINE', 'rtmpose').lower()

def get_pose_engine() -> str:
    e = _runtime.get('pose_engine', POSE_ENGINE_DEFAULT)
    return e if e in POSE_ENGINES else 'rtmpose'

def set_pose_engine(v: str) -> None:
    v = (v or '').lower()
    if v in POSE_ENGINES:
        _runtime['pose_engine'] = v
        _save_runtime()

# ── LEVEL 16: pipeline / sampling / intelligence / compute settings ──────────
# Each is a thin get/set wrapper over the same persisted _runtime dict,
# mirroring get_pose_enabled()'s own shape exactly. The existing
# HAND_OBJECT_ENABLED-style module constants stay as-is — they become each
# getter's fallback default, the same role POSE_ENABLED already plays for
# get_pose_enabled(). Restart-required settings are noted per group; see
# LEVEL16_STATUS.md for why (baked into a tracker's constructor, not re-read
# per tick).

# -- Pipeline (no restart needed — read fresh every tick) --
def get_hand_object_enabled() -> bool:
    return bool(_runtime.get('hand_object_enabled', HAND_OBJECT_ENABLED))

def set_hand_object_enabled(v: bool) -> None:
    _runtime['hand_object_enabled'] = bool(v)
    _save_runtime()

def get_mp_hand_enabled() -> bool:
    return bool(_runtime.get('mp_hand_enabled', MP_HAND_LANDMARKER_ENABLED))

def set_mp_hand_enabled(v: bool) -> None:
    _runtime['mp_hand_enabled'] = bool(v)
    _save_runtime()

def get_mp_holistic_enabled() -> bool:
    return bool(_runtime.get('mp_holistic_enabled', MP_HOLISTIC_LANDMARKER_ENABLED))

def set_mp_holistic_enabled(v: bool) -> None:
    _runtime['mp_holistic_enabled'] = bool(v)
    _save_runtime()

def get_object_detector_enabled() -> bool:
    return bool(_runtime.get('object_detector_enabled', OBJECT_DETECTOR_ENABLED))

def set_object_detector_enabled(v: bool) -> None:
    _runtime['object_detector_enabled'] = bool(v)
    _save_runtime()

def get_general_objects_enabled() -> bool:
    """Opt-in — off by default, same convention as every other detection
    toggle in this module. See OBJECT_DETECTOR_GENERAL_VOCAB above."""
    return bool(_runtime.get('general_objects_enabled', False))

def set_general_objects_enabled(v: bool) -> None:
    _runtime['general_objects_enabled'] = bool(v)
    _save_runtime()

def get_custom_detection_prompts() -> list:
    """Shared open-vocabulary prompt list used by ALL THREE open-vocab
    detector backends (YOLOE, YOLO-World, Grounding DINO — see
    adapters/open_vocab_detector.py), generalized from the YOLO-World-only
    get_object_detector_vocab() below (kept as a thin alias so existing
    callers and any already-persisted runtime_config.json keep working).
    Re-embedding a prompt list has real cost, so each adapter only
    re-runs its own set_classes()-equivalent step when this list actually
    changes between detect() calls — no manual reset() needed here,
    unlike the old vocab setter's YOLO-World-only caveat."""
    if 'custom_detection_prompts' in _runtime:
        return list(_runtime['custom_detection_prompts'])
    return list(_runtime.get('object_detector_vocab', OBJECT_DETECTOR_VOCAB))

def set_custom_detection_prompts(v: list) -> None:
    _runtime['custom_detection_prompts'] = [str(c).strip() for c in v if str(c).strip()]
    _save_runtime()

def get_effective_detection_prompts() -> list:
    """What detector.detect(prompts=...) should actually be called with —
    the custom/tool vocabulary, plus OBJECT_DETECTOR_GENERAL_VOCAB when
    get_general_objects_enabled() is on, de-duplicated (order preserved,
    custom prompts first). get_custom_detection_prompts() itself is left
    untouched so its existing callers/contract don't change."""
    prompts = list(get_custom_detection_prompts())
    if get_general_objects_enabled():
        prompts += OBJECT_DETECTOR_GENERAL_VOCAB
    seen = set()
    return [p for p in prompts if not (p in seen or seen.add(p))]

def get_object_detector_vocab() -> list:
    """Deprecated alias for get_custom_detection_prompts() — kept only so
    existing callers don't break; new code should call
    get_custom_detection_prompts() directly."""
    return get_custom_detection_prompts()

def set_object_detector_vocab(v: list) -> None:
    set_custom_detection_prompts(v)

def get_open_vocab_detector_backend() -> str:
    b = _runtime.get('open_vocab_detector_backend', OPEN_VOCAB_DETECTOR)
    return b if b in OPEN_VOCAB_DETECTOR_BACKENDS else 'yolo_world'

def set_open_vocab_detector_backend(v: str) -> None:
    v = (v or '').lower()
    if v in OPEN_VOCAB_DETECTOR_BACKENDS:
        _runtime['open_vocab_detector_backend'] = v
        _save_runtime()

def get_active_detector_backends() -> list:
    """Phase B: WHICH open-vocab backend(s) are active — plural, unlike
    get_open_vocab_detector_backend() above (that single-backend setting
    predates this one and is left untouched; Phase C's live-cycle rewrite
    is what switches call sites over to this list-based setting instead).
    Defaults to just the single backend already configured today, so an
    existing deployment's behavior never silently changes until someone
    opens Settings and actively toggles more backends on."""
    v = _runtime.get('active_detector_backends')
    if not isinstance(v, list) or not v:
        return [get_open_vocab_detector_backend()]
    valid = [b for b in v if b in OPEN_VOCAB_DETECTOR_BACKENDS]
    return valid or [get_open_vocab_detector_backend()]

def set_active_detector_backends(v: list) -> None:
    valid = [b for b in (v or []) if isinstance(b, str) and b.lower() in OPEN_VOCAB_DETECTOR_BACKENDS]
    valid = [b.lower() for b in valid]
    # De-dupe, preserve order — a repeated backend in the request body
    # should not somehow make that model "more active."
    seen = set()
    deduped = [b for b in valid if not (b in seen or seen.add(b))]
    _runtime['active_detector_backends'] = deduped
    _save_runtime()

def get_reid_enabled() -> bool:
    return bool(_runtime.get('reid_enabled', REID_ENABLED))

def set_reid_enabled(v: bool) -> None:
    _runtime['reid_enabled'] = bool(v)
    _save_runtime()

# -- Sampling (no restart needed — read fresh every tick) --
def get_hand_object_interval() -> float:
    return float(_runtime.get('hand_object_interval', HAND_OBJECT_INTERVAL))

def set_hand_object_interval(v: float) -> None:
    _runtime['hand_object_interval'] = max(0.1, float(v))
    _save_runtime()

def get_object_detector_interval() -> float:
    return float(_runtime.get('object_detector_interval', OBJECT_DETECTOR_INTERVAL))

def set_object_detector_interval(v: float) -> None:
    _runtime['object_detector_interval'] = max(0.1, float(v))
    _save_runtime()

def get_object_detector_confidence() -> float:
    """Live-settable — real, everyday objects (a phone, a bottle) often
    score noticeably lower than a person with the stock nano checkpoint;
    a user whose footage isn't showing objects may just need this
    lowered, not a code fix. No restart needed:
    ObjectDetectorAdapter.detect() reads this fresh every call."""
    return float(_runtime.get('object_detector_confidence', OBJECT_DETECTOR_CONFIDENCE))

def set_object_detector_confidence(v: float) -> None:
    _runtime['object_detector_confidence'] = round(max(0.05, min(0.95, float(v))), 3)
    _save_runtime()

def get_reid_interval() -> float:
    return float(_runtime.get('reid_interval', REID_INTERVAL))

def set_reid_interval(v: float) -> None:
    _runtime['reid_interval'] = max(0.1, float(v))
    _save_runtime()

# -- Intelligence --
# handoff_min_confidence: no restart needed — read fresh every tick.
def get_handoff_min_confidence() -> float:
    return float(_runtime.get('handoff_min_confidence', HANDOFF_MIN_CONFIDENCE))

def set_handoff_min_confidence(v: float) -> None:
    _runtime['handoff_min_confidence'] = round(max(0.0, min(1.0, float(v))), 3)
    _save_runtime()

# contact_* and factory_state_*: RESTART REQUIRED — baked into
# ContactEventTracker/FactoryStateSmoother at CameraSource.__init__
# construction time, not re-read per tick.
def get_contact_min_event_seconds() -> float:
    return float(_runtime.get('contact_min_event_seconds', CONTACT_MIN_EVENT_SECONDS))

def set_contact_min_event_seconds(v: float) -> None:
    _runtime['contact_min_event_seconds'] = max(0.0, float(v))
    _save_runtime()

def get_contact_merge_gap_seconds() -> float:
    return float(_runtime.get('contact_merge_gap_seconds', CONTACT_MERGE_GAP_SECONDS))

def set_contact_merge_gap_seconds(v: float) -> None:
    _runtime['contact_merge_gap_seconds'] = max(0.0, float(v))
    _save_runtime()

FACTORY_STATE_MIN_SEGMENT_SECONDS = float(os.getenv('FACTORY_STATE_MIN_SEGMENT_SECONDS', '3.0'))
FACTORY_STATE_UNKNOWN_GRACE_SECONDS = float(os.getenv('FACTORY_STATE_UNKNOWN_GRACE_SECONDS', '5.0'))
FACTORY_STATE_MIN_CONFIDENCE = float(os.getenv('FACTORY_STATE_MIN_CONFIDENCE', '0.35'))

def get_factory_state_min_segment_seconds() -> float:
    return float(_runtime.get('factory_state_min_segment_seconds', FACTORY_STATE_MIN_SEGMENT_SECONDS))

def set_factory_state_min_segment_seconds(v: float) -> None:
    _runtime['factory_state_min_segment_seconds'] = max(0.0, float(v))
    _save_runtime()

def get_factory_state_unknown_grace_seconds() -> float:
    return float(_runtime.get('factory_state_unknown_grace_seconds', FACTORY_STATE_UNKNOWN_GRACE_SECONDS))

def set_factory_state_unknown_grace_seconds(v: float) -> None:
    _runtime['factory_state_unknown_grace_seconds'] = max(0.0, float(v))
    _save_runtime()

def get_factory_state_min_confidence() -> float:
    return float(_runtime.get('factory_state_min_confidence', FACTORY_STATE_MIN_CONFIDENCE))

def set_factory_state_min_confidence(v: float) -> None:
    _runtime['factory_state_min_confidence'] = round(max(0.0, min(1.0, float(v))), 3)
    _save_runtime()

# -- Compute: resource_scheduler.py's pressure thresholds (LEVEL 13) --
# No restart needed — already read fresh inside get_pressure_level() every
# call; converting its module constants into these getters is this level's
# cleanest "immediate runtime effect" proof of all four categories.
SCHEDULER_CPU_SEVERE_THRESHOLD = float(os.getenv('SCHEDULER_CPU_SEVERE_THRESHOLD', '85.0'))
SCHEDULER_CPU_ELEVATED_THRESHOLD = float(os.getenv('SCHEDULER_CPU_ELEVATED_THRESHOLD', '70.0'))
SCHEDULER_RAM_SEVERE_THRESHOLD = float(os.getenv('SCHEDULER_RAM_SEVERE_THRESHOLD', '85.0'))
SCHEDULER_RAM_ELEVATED_THRESHOLD = float(os.getenv('SCHEDULER_RAM_ELEVATED_THRESHOLD', '70.0'))
SCHEDULER_GPU_SEVERE_THRESHOLD = float(os.getenv('SCHEDULER_GPU_SEVERE_THRESHOLD', '0.90'))
SCHEDULER_GPU_ELEVATED_THRESHOLD = float(os.getenv('SCHEDULER_GPU_ELEVATED_THRESHOLD', '0.75'))
SCHEDULER_COOLDOWN_SECONDS_DEFAULT = float(os.getenv('SCHEDULER_COOLDOWN_SECONDS', '5.0'))

def get_scheduler_cpu_severe_threshold() -> float:
    return float(_runtime.get('scheduler_cpu_severe_threshold', SCHEDULER_CPU_SEVERE_THRESHOLD))

def set_scheduler_cpu_severe_threshold(v: float) -> None:
    _runtime['scheduler_cpu_severe_threshold'] = float(v)
    _save_runtime()

def get_scheduler_cpu_elevated_threshold() -> float:
    return float(_runtime.get('scheduler_cpu_elevated_threshold', SCHEDULER_CPU_ELEVATED_THRESHOLD))

def set_scheduler_cpu_elevated_threshold(v: float) -> None:
    _runtime['scheduler_cpu_elevated_threshold'] = float(v)
    _save_runtime()

def get_scheduler_ram_severe_threshold() -> float:
    return float(_runtime.get('scheduler_ram_severe_threshold', SCHEDULER_RAM_SEVERE_THRESHOLD))

def set_scheduler_ram_severe_threshold(v: float) -> None:
    _runtime['scheduler_ram_severe_threshold'] = float(v)
    _save_runtime()

def get_scheduler_ram_elevated_threshold() -> float:
    return float(_runtime.get('scheduler_ram_elevated_threshold', SCHEDULER_RAM_ELEVATED_THRESHOLD))

def set_scheduler_ram_elevated_threshold(v: float) -> None:
    _runtime['scheduler_ram_elevated_threshold'] = float(v)
    _save_runtime()

def get_scheduler_gpu_severe_threshold() -> float:
    return float(_runtime.get('scheduler_gpu_severe_threshold', SCHEDULER_GPU_SEVERE_THRESHOLD))

def set_scheduler_gpu_severe_threshold(v: float) -> None:
    _runtime['scheduler_gpu_severe_threshold'] = float(v)
    _save_runtime()

def get_scheduler_gpu_elevated_threshold() -> float:
    return float(_runtime.get('scheduler_gpu_elevated_threshold', SCHEDULER_GPU_ELEVATED_THRESHOLD))

def set_scheduler_gpu_elevated_threshold(v: float) -> None:
    _runtime['scheduler_gpu_elevated_threshold'] = float(v)
    _save_runtime()

def get_scheduler_cooldown_seconds() -> float:
    return float(_runtime.get('scheduler_cooldown_seconds', SCHEDULER_COOLDOWN_SECONDS_DEFAULT))

def set_scheduler_cooldown_seconds(v: float) -> None:
    _runtime['scheduler_cooldown_seconds'] = max(0.0, float(v))
    _save_runtime()
