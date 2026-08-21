"""
Persistent camera configuration store.

Camera sources (USB index / RTSP / RTMP URLs) are saved to
``instance/cameras.json`` so the configured cameras survive a backend restart
and auto-start on boot. Mirrors the JSON-file pattern used by
``retention_service`` and ``runtime_service``.

Entry schema (one dict per camera)::

    {
        "id":           0,             # stable source id
        "source":       0,             # int → USB index, str → rtsp://… / rtmp://… / http://…
        "label":        "Front Door",  # human-readable name shown in the UI
        "enabled":      true,          # auto-start on boot; toggled by stop/start
        "camera_type":  "entry",       # 'entry' | 'exit' | 'both' (default 'both')
    }
"""

import json

from ..config import INSTANCE_DIR, logger

CAMERAS_FILE = INSTANCE_DIR / 'cameras.json'

VALID_CAMERA_TYPES = ('entry', 'exit', 'both')


def _normalize(entry: dict) -> dict | None:
    """Coerce a raw dict into a valid camera entry, or None if unusable."""
    try:
        sid = int(entry['id'])
    except (KeyError, ValueError, TypeError):
        return None
    source = entry.get('source')
    # Keep USB indices as ints and URLs as strings.
    if isinstance(source, bool):
        return None
    if not isinstance(source, (int, str)):
        return None
    label = str(entry.get('label') or f'Camera {sid}')
    enabled = bool(entry.get('enabled', True))
    out = {'id': sid, 'source': source, 'label': label, 'enabled': enabled}
    # Camera type for directional attendance (entry/exit/both).
    raw_type = entry.get('camera_type', 'both')
    out['camera_type'] = raw_type if raw_type in VALID_CAMERA_TYPES else 'both'
    # Display order in the grid / camera list (optional; lower = earlier).
    try:
        out['position'] = int(entry['position'])
    except (KeyError, ValueError, TypeError):
        pass
    return out


def load_cameras() -> list[dict]:
    """Read saved cameras, returning [] on missing/corrupt file."""
    try:
        if CAMERAS_FILE.exists():
            data = json.loads(CAMERAS_FILE.read_text(encoding='utf-8'))
            if isinstance(data, list):
                cams = [c for c in (_normalize(e) for e in data if isinstance(e, dict)) if c]
                return cams
    except Exception as exc:
        logger.warning(f'cameras: bad config file, ignoring ({exc})')
    return []


def save_cameras(cams: list[dict]) -> None:
    """Persist the camera list to instance/cameras.json."""
    try:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        clean = [c for c in (_normalize(e) for e in cams) if c]
        CAMERAS_FILE.write_text(json.dumps(clean, indent=2), encoding='utf-8')
    except Exception as exc:
        logger.error(f'cameras: failed to save config ({exc})')
