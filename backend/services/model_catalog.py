"""
On-demand model catalog — Settings → Models.

The app ships with two models bundled (face recognition `buffalo_sc` and the
default pose engine RTMPose+YOLOX-nano, both under the read-only MODEL_DIR —
see model_download.py and pose_estimator.py). Every other model — the two
alternate pose engines, the three object-detection checkpoints, the vehicle-
intel checkpoint, and the re-ID checkpoint — is optional and downloaded on
demand from here into the writable DOWNLOADABLE_MODEL_DIR, instead of being
staged into the Windows installer (see windows-exe/packaging/).

Two download mechanisms:
  - 'ultralytics': official YOLO-family checkpoints, fetched via ultralytics'
    own asset downloader (attempt_download_asset) — robust against the exact
    GitHub release tag changing between ultralytics versions, but gives no
    programmatic progress callback, so these report an indeterminate state
    rather than a percentage.
  - 'url': a plain HTTPS file, streamed with real byte-count progress.

Downloads run in a background thread; progress is polled via list_models()
(GET /api/system/models), the same idiom this app already uses for
/stream/status — no separate progress endpoint.
"""
import os
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from ..config import DOWNLOADABLE_MODEL_DIR, logger
from .adapters.reid_extractor import _CHECKPOINT_URL as _REID_CHECKPOINT_URL

_CATALOG = [
    {
        'id': 'pose-yolov8n', 'category': 'pose',
        'label': 'YOLOv8-n Pose (light)',
        'description': 'Lightweight alternate pose engine, selectable in Settings → Pose Model.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'yolov8n-pose.pt',
        'approx_size_mb': 6.5, 'source': 'ultralytics', 'filename': 'yolov8n-pose.pt',
    },
    {
        'id': 'pose-yolov8m', 'category': 'pose',
        'label': 'YOLOv8-m Pose (accurate)',
        'description': 'Heavier, more accurate alternate pose engine, selectable in Settings → Pose Model.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'yolov8m-pose.pt',
        'approx_size_mb': 51, 'source': 'ultralytics', 'filename': 'yolov8m-pose.pt',
    },
    {
        'id': 'object-yolov8n', 'category': 'object',
        'label': 'YOLOv8-n (basic object detector)',
        'description': 'Plain COCO-trained object detector — 80 general classes.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'object_detector' / 'yolov8n.pt',
        'approx_size_mb': 6.5, 'source': 'ultralytics', 'filename': 'yolov8n.pt',
    },
    {
        'id': 'object-yolov8s-world', 'category': 'object',
        'label': 'YOLOv8s-World (open-vocabulary)',
        'description': 'Default industrial object detector — text-prompted classes (tools/PPE), configurable vocabulary.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'object_detector' / 'yolov8s-worldv2.pt',
        'approx_size_mb': 25, 'source': 'ultralytics', 'filename': 'yolov8s-worldv2.pt',
    },
    {
        'id': 'object-yoloe-11s-seg', 'category': 'object',
        'label': 'YOLOE-11s-seg (open-vocabulary, segmentation)',
        'description': 'Alternate open-vocabulary object detector backend.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'object_detector' / 'yoloe-11s-seg.pt',
        'approx_size_mb': 27, 'source': 'ultralytics', 'filename': 'yoloe-11s-seg.pt',
    },
    {
        'id': 'vehicle-yolo11n', 'category': 'vehicle',
        'label': 'YOLO11n (vehicle detection)',
        'description': 'Used by Vehicle Intelligence to detect and track vehicles.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'yolo11n.pt',
        'approx_size_mb': 5.4, 'source': 'ultralytics', 'filename': 'yolo11n.pt',
    },
    {
        'id': 'reid-osnet', 'category': 'reid',
        'label': 'OSNet x0.25 (cross-camera re-identification)',
        'description': 'Used to hand off a worker between overlapping camera zones (Camera Controls → overlaps).',
        'dest': DOWNLOADABLE_MODEL_DIR / 'reid' / 'osnet_x0_25_msmt17.pth',
        'approx_size_mb': 8.9, 'source': 'url', 'url': _REID_CHECKPOINT_URL,
    },
    {
        'id': 'mp-hand-landmarker', 'category': 'mediapipe',
        'label': 'MediaPipe Hand Landmarker',
        'description': '21 3D hand landmarks + left/right handedness per hand. Toggle in Settings → Pipeline.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'mediapipe' / 'hand_landmarker.task',
        'approx_size_mb': 7.8, 'source': 'url',
        'url': 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
    },
    {
        'id': 'mp-holistic-landmarker', 'category': 'mediapipe',
        'label': 'MediaPipe Holistic Landmarker',
        'description': 'Body pose, face mesh and both hands in one model (single person). Toggle in Settings → Pipeline.',
        'dest': DOWNLOADABLE_MODEL_DIR / 'mediapipe' / 'holistic_landmarker.task',
        'approx_size_mb': 14, 'source': 'url',
        'url': 'https://storage.googleapis.com/mediapipe-models/holistic_landmarker/holistic_landmarker/float16/latest/holistic_landmarker.task',
    },
]
_BY_ID = {m['id']: m for m in _CATALOG}

# model_id -> {'status': 'idle'|'downloading'|'done'|'error', 'progress': 0-100, 'error': str|None}
_state: dict = {}
_lock = threading.Lock()


def _set_state(model_id: str, **kw):
    with _lock:
        s = _state.setdefault(model_id, {'status': 'idle', 'progress': 0, 'error': None})
        s.update(kw)


def _get_state(model_id: str) -> dict:
    with _lock:
        return dict(_state.get(model_id, {'status': 'idle', 'progress': 0, 'error': None}))


def _download_url(url: str, dest: Path, model_id: str):
    """Stream a plain HTTPS file to `dest` with real byte-count progress."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + '.part')
    with urllib.request.urlopen(url) as resp:
        total = int(resp.headers.get('Content-Length', 0) or 0)
        read = 0
        with open(tmp, 'wb') as f:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                read += len(chunk)
                if total:
                    _set_state(model_id, progress=round(read / total * 100))
    tmp.rename(dest)


def _download_ultralytics(filename: str, dest: Path, model_id: str):
    """Official ultralytics checkpoint — downloaded via ultralytics' own
    asset fetcher, which already knows the right GitHub release tag for the
    installed ultralytics version. No programmatic progress callback is
    exposed by this path, so the caller reports an indeterminate state."""
    from ultralytics.utils.downloads import attempt_download_asset
    dest.parent.mkdir(parents=True, exist_ok=True)
    attempt_download_asset(str(dest))
    # attempt_download_asset resolves by filename, not by our full dest path,
    # when dest's parent isn't its own cache dir — if it landed elsewhere
    # (e.g. CWD), move it into place.
    if not dest.is_file():
        fallback = Path.cwd() / filename
        if fallback.is_file():
            shutil.move(str(fallback), str(dest))


def _run_download(model_id: str):
    spec = _BY_ID[model_id]
    dest = spec['dest']
    try:
        _set_state(model_id, status='downloading', progress=0, error=None)
        if spec['source'] == 'ultralytics':
            _download_ultralytics(spec['filename'], dest, model_id)
        else:
            _download_url(spec['url'], dest, model_id)
        if not dest.is_file():
            raise RuntimeError('download finished but the file is missing')
        _set_state(model_id, status='done', progress=100, error=None)
    except Exception as exc:
        logger.warning(f'[models] download failed for {model_id}: {exc}')
        _set_state(model_id, status='error', progress=0, error=str(exc))


def list_models() -> list:
    out = []
    for spec in _CATALOG:
        dest: Path = spec['dest']
        present = dest.is_file()
        state = _get_state(spec['id'])
        out.append({
            'id': spec['id'],
            'category': spec['category'],
            'label': spec['label'],
            'description': spec['description'],
            'approx_size_mb': spec['approx_size_mb'],
            'size_mb': round(dest.stat().st_size / (1024 * 1024), 1) if present else None,
            'present': present,
            'progress_known': spec['source'] == 'url',
            **state,
        })
    return out


def start_download(model_id: str) -> dict:
    if model_id not in _BY_ID:
        raise KeyError(model_id)
    state = _get_state(model_id)
    if state['status'] == 'downloading':
        return state
    t = threading.Thread(target=_run_download, args=(model_id,), daemon=True)
    t.start()
    return _get_state(model_id)


def delete_model(model_id: str) -> None:
    if model_id not in _BY_ID:
        raise KeyError(model_id)
    if _get_state(model_id)['status'] == 'downloading':
        raise RuntimeError('cannot delete while a download is in progress')
    dest: Path = _BY_ID[model_id]['dest']
    if dest.is_file():
        dest.unlink()
    _set_state(model_id, status='idle', progress=0, error=None)
