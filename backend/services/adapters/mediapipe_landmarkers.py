"""
MediaPipe Hand Landmarker + Holistic Landmarker adapters.

Both run fully offline from a local `.task` bundle (no API key, no network
at inference time). The bundles are on-demand downloads from
Settings → Models (model_catalog ids `mp-hand-landmarker` /
`mp-holistic-landmarker`) into DOWNLOADABLE_MODEL_DIR/mediapipe/.

  - HandLandmarkerAdapter: up to MP_HAND_MAX_HANDS hands per frame, each with
    21 landmarks (wrist, knuckles, fingertips) and a Left/Right label.
  - HolisticLandmarkerAdapter: one person per frame — 33 pose landmarks,
    478 face-mesh landmarks and 21 landmarks per hand.

Device: CPU (XNNPACK) by default — ~5 ms/frame for either model. The GPU
delegate (Metal on Apple Silicon) is opt-in via MP_USE_GPU=true because,
measured with mediapipe 1.2.3 on Apple Silicon, it silently dropped
detections (hand: 1 of 2 hands found; holistic: no person found) on images
the CPU delegate handled correctly. When opted in it is still skipped in
RuntimeManager 'cpu' mode, warmed up once, and falls back to CPU on error.
The GPU delegate only accepts 4-channel (RGBA) input; CPU gets RGB.

Both adapters use IMAGE running mode: each call is independent, so one
shared singleton can serve every camera thread and the offline job without
VIDEO mode's strictly-increasing-timestamp requirement. Calls are
serialised by a per-adapter inference lock.
"""
import threading
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np

from ... import config


def hand_model_path() -> Path:
    return Path(config.MP_HAND_LANDMARKER_PATH)


def holistic_model_path() -> Path:
    return Path(config.MP_HOLISTIC_LANDMARKER_PATH)


def _mediapipe_importable() -> bool:
    try:
        import mediapipe  # noqa: F401
        return True
    except Exception:
        return False


def hand_available() -> bool:
    """Model file present and mediapipe installed. Cheap — no model load."""
    return hand_model_path().is_file() and _mediapipe_importable()


def holistic_available() -> bool:
    return holistic_model_path().is_file() and _mediapipe_importable()


def _to_mp_image(frame_bgr: np.ndarray, device: str = 'cpu'):
    import mediapipe as mp
    if device == 'gpu':
        data = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGBA)
        fmt = mp.ImageFormat.SRGBA
    else:
        data = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        fmt = mp.ImageFormat.SRGB
    return mp.Image(image_format=fmt, data=np.ascontiguousarray(data))


def _want_gpu() -> bool:
    if not config.MP_USE_GPU:
        return False
    try:
        from ..runtime_service import get_runtime_manager
        return get_runtime_manager().mode != 'cpu'
    except Exception:
        return False


def _build(create_fn, model_path: Path):
    """create_fn(delegate) -> landmarker. Returns (landmarker, device_str)."""
    from mediapipe.tasks import python as mp_python
    Delegate = mp_python.BaseOptions.Delegate
    if _want_gpu():
        try:
            lm = create_fn(Delegate.GPU)
            # Warm-up: some platforms only fail on the first Process() call.
            lm.detect(_to_mp_image(np.zeros((64, 64, 3), np.uint8), 'gpu'))
            return lm, 'gpu'
        except Exception as e:
            config.logger.info(f'MediaPipe GPU delegate unavailable for {model_path.name} ({e!s:.120}); using CPU')
    return create_fn(Delegate.CPU), 'cpu'


def _lm_px(lms, w: int, h: int, with_vis: bool = False) -> List[List[float]]:
    out = []
    for p in lms:
        row = [round(p.x * w, 1), round(p.y * h, 1), round(float(p.z), 4)]
        if with_vis:
            row.append(round(float(getattr(p, 'visibility', 0.0) or 0.0), 3))
        out.append(row)
    return out


def _bbox(points: List[List[float]], w: int, h: int) -> Optional[List[int]]:
    """Bounding box of the landmarks, clipped to the frame (pose landmarks
    are extrapolated off-screen for body parts out of view)."""
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x1, y1 = max(0, int(min(xs))), max(0, int(min(ys)))
    x2, y2 = min(w - 1, int(max(xs))), min(h - 1, int(max(ys)))
    if x2 <= x1 or y2 <= y1:
        return None
    return [x1, y1, x2, y2]


class HandLandmarkerAdapter:
    _instance: Optional['HandLandmarkerAdapter'] = None
    _lock = threading.Lock()
    _infer_lock = threading.Lock()

    def __init__(self):
        path = hand_model_path()
        if not hand_available():
            raise RuntimeError(f'MediaPipe hand landmarker unavailable (model file {path} or mediapipe missing)')
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        def create(delegate):
            opts = vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(path), delegate=delegate),
                running_mode=vision.RunningMode.IMAGE,
                num_hands=config.MP_HAND_MAX_HANDS,
            )
            return vision.HandLandmarker.create_from_options(opts)

        self._lm, self._device = _build(create, path)

    @property
    def device(self) -> str:
        return self._device

    def detect(self, frame_bgr: np.ndarray) -> List[Dict]:
        """List of hands: {handedness, score, landmarks[21][x,y,z] (pixels), bbox}."""
        h, w = frame_bgr.shape[:2]
        img = _to_mp_image(frame_bgr, self._device)
        with self._infer_lock:
            res = self._lm.detect(img)
        hands = []
        for i, lms in enumerate(res.hand_landmarks or []):
            cat = res.handedness[i][0] if res.handedness and i < len(res.handedness) and res.handedness[i] else None
            pts = _lm_px(lms, w, h)
            hands.append({
                'handedness': cat.category_name if cat else 'Unknown',
                'score': round(float(cat.score), 3) if cat else 0.0,
                'landmarks': pts,
                'bbox': _bbox(pts, w, h),
            })
        return hands

    @classmethod
    def get(cls) -> 'HandLandmarkerAdapter':
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('mp_hand_landmarker', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            inst, cls._instance = cls._instance, None
        if inst is not None:
            # Wait out any in-flight detect() on another thread before
            # closing the native graph underneath it.
            with cls._infer_lock:
                try:
                    inst._lm.close()
                except Exception:
                    pass


class HolisticLandmarkerAdapter:
    _instance: Optional['HolisticLandmarkerAdapter'] = None
    _lock = threading.Lock()
    _infer_lock = threading.Lock()

    def __init__(self):
        path = holistic_model_path()
        if not holistic_available():
            raise RuntimeError(f'MediaPipe holistic landmarker unavailable (model file {path} or mediapipe missing)')
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        def create(delegate):
            opts = vision.HolisticLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(path), delegate=delegate),
                running_mode=vision.RunningMode.IMAGE,
            )
            return vision.HolisticLandmarker.create_from_options(opts)

        self._lm, self._device = _build(create, path)

    @property
    def device(self) -> str:
        return self._device

    def detect(self, frame_bgr: np.ndarray) -> Dict:
        """{present, pose[33][x,y,z,vis], face[478][x,y,z], left_hand[21], right_hand[21], bbox}.
        Single person only (the model's own limit)."""
        h, w = frame_bgr.shape[:2]
        img = _to_mp_image(frame_bgr, self._device)
        with self._infer_lock:
            res = self._lm.detect(img)
        pose = _lm_px(res.pose_landmarks or [], w, h, with_vis=True)
        face = _lm_px(res.face_landmarks or [], w, h)
        left = _lm_px(res.left_hand_landmarks or [], w, h)
        right = _lm_px(res.right_hand_landmarks or [], w, h)
        return {
            'present': bool(pose or face or left or right),
            'pose': pose,
            'face': face,
            'left_hand': left,
            'right_hand': right,
            'bbox': _bbox(pose or face or left or right, w, h),
        }

    @classmethod
    def get(cls) -> 'HolisticLandmarkerAdapter':
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('mp_holistic_landmarker', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            inst, cls._instance = cls._instance, None
        if inst is not None:
            # Wait out any in-flight detect() on another thread before
            # closing the native graph underneath it.
            with cls._infer_lock:
                try:
                    inst._lm.close()
                except Exception:
                    pass


def reset_all() -> None:
    HandLandmarkerAdapter.reset()
    HolisticLandmarkerAdapter.reset()


# ── Summaries (compact, JSON-friendly; for /stream/status and job summaries) ──

def summarize_hands(hands: List[Dict]) -> List[Dict]:
    return [{'handedness': h['handedness'], 'score': h['score'], 'bbox': h['bbox']} for h in hands]


def summarize_holistic(res: Optional[Dict]) -> Dict:
    if not res:
        return {'present': False}
    return {
        'present': res['present'],
        'pose': bool(res['pose']),
        'face': bool(res['face']),
        'left_hand': bool(res['left_hand']),
        'right_hand': bool(res['right_hand']),
        'bbox': res['bbox'],
    }


# ── Drawing (OpenCV, in-place on a BGR frame) ─────────────────────────────────

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
]
POSE_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8), (9, 10),
    (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]
_LEFT_COLOR = (255, 170, 0)    # BGR: azure
_RIGHT_COLOR = (0, 200, 255)   # BGR: amber
_POSE_COLOR = (120, 255, 120)
_FACE_COLOR = (230, 230, 230)

_face_contours: Optional[List[tuple]] = None


def _get_face_contours() -> List[tuple]:
    global _face_contours
    if _face_contours is None:
        try:
            from mediapipe.tasks.python import vision
            _face_contours = [(c.start, c.end) for c in vision.FaceLandmarksConnections.FACE_LANDMARKS_CONTOURS]
        except Exception:
            _face_contours = []
    return _face_contours


def _pt(p) -> tuple:
    return int(p[0]), int(p[1])


def _draw_hand(frame: np.ndarray, pts: List[List[float]], color, label: Optional[str] = None) -> None:
    if len(pts) < 21:
        return
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, _pt(pts[a]), _pt(pts[b]), color, 2, cv2.LINE_AA)
    for p in pts:
        cv2.circle(frame, _pt(p), 3, (255, 255, 255), -1, cv2.LINE_AA)
    if label:
        x, y = _pt(pts[0])
        cv2.putText(frame, label, (x - 10, y + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA)


def draw_hands(frame: np.ndarray, hands: List[Dict]) -> None:
    for hd in hands or []:
        color = _LEFT_COLOR if hd.get('handedness') == 'Left' else _RIGHT_COLOR
        _draw_hand(frame, hd.get('landmarks') or [], color, f"{hd.get('handedness', '?')} {hd.get('score', 0):.2f}")


def draw_holistic(frame: np.ndarray, res: Optional[Dict]) -> None:
    if not res or not res.get('present'):
        return
    pose = res.get('pose') or []
    if len(pose) >= 33:
        for a, b in POSE_CONNECTIONS:
            if pose[a][3] > 0.3 and pose[b][3] > 0.3:
                cv2.line(frame, _pt(pose[a]), _pt(pose[b]), _POSE_COLOR, 2, cv2.LINE_AA)
    face = res.get('face') or []
    if face:
        n = len(face)
        for a, b in _get_face_contours():
            if a < n and b < n:
                cv2.line(frame, _pt(face[a]), _pt(face[b]), _FACE_COLOR, 1, cv2.LINE_AA)
    _draw_hand(frame, res.get('left_hand') or [], _LEFT_COLOR, 'L')
    _draw_hand(frame, res.get('right_hand') or [], _RIGHT_COLOR, 'R')
