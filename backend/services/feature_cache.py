"""
Small, bounded, cross-camera store of the latest FeatureVector per worker
(LEVEL 8) — the exit criterion's "cached features": a future temporal-
intelligence consumer (Levels 9/10) reads from here without knowing which
camera a worker is on or re-invoking any perception model.

Bounded via prune() — every prior level bounded its own state (Level 2's
event-queue fix, Level 5's interval-scoped object_id); this cache is no
exception. Nothing prunes it automatically yet (no background scheduler
exists for this) — callers should prune() periodically, same as any other
cache in this codebase that relies on an explicit refresh/cull call
(RuntimeManager, StationDwellTracker's implicit per-key overwrite, etc.).
"""
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from .feature_fusion import FeatureVector

_lock = threading.Lock()
_store: Dict[Tuple[Any, Any], FeatureVector] = {}


def put(fv: FeatureVector) -> None:
    """Keyed on (camera_id, worker_track_id). Offline callers should pass
    each job's own analysis_id as `camera_id` (not None) — this is the
    first genuinely cross-instance/global store in this codebase (Levels
    4-7's caches were always per-CameraSource/per-job); without a real
    per-job key, two concurrent offline jobs' same-numbered worker tracks
    would silently overwrite each other's entries here."""
    with _lock:
        _store[(fv.camera_id, fv.worker_track_id)] = fv


def get(camera_id: Any, worker_track_id) -> Optional[FeatureVector]:
    with _lock:
        return _store.get((camera_id, worker_track_id))


def get_all(camera_id: Any = None) -> List[FeatureVector]:
    """All cached feature vectors. camera_id=None (the default) means "no
    filter" — every worker across every camera/job. Pass a real camera_id
    (a live int) or analysis_id (an offline job's string id) to scope to
    just that source's workers."""
    with _lock:
        if camera_id is None:
            return list(_store.values())
        return [fv for (cid, _), fv in _store.items() if cid == camera_id]


def prune(max_age_seconds: float, now: Optional[float] = None) -> int:
    """Evicts entries whose computed_at is older than max_age_seconds —
    a worker who left frame stops getting new put() calls, so their old
    entry would otherwise sit here forever. Returns the number evicted."""
    now = now if now is not None else time.time()
    with _lock:
        stale = [k for k, fv in _store.items() if now - fv.computed_at > max_age_seconds]
        for k in stale:
            del _store[k]
        return len(stale)


def clear() -> None:
    """Drops everything — for tests, mirrors every other cache's reset()."""
    with _lock:
        _store.clear()
