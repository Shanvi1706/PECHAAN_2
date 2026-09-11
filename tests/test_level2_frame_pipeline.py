"""
LEVEL 2 tests — shared frame pipeline & scheduler.

See LEVEL2_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers: CameraManager._event_queue is bounded, _FaceTracker.cull() returns
dropped ids (so CameraSource can evict its _unknown_seq_map), AsyncDetector's
new configurable interval defaults to "no throttle", and the dead duplicate
recognition path (_process / CameraSource._run_recognition) is gone for good.
"""
import queue

import pytest

from backend.config import FACE_DETECT_INTERVAL
from backend.services.camera_service import AsyncDetector, CameraManager, CameraSource, _FaceTracker


@pytest.mark.smoke
def test_event_queue_is_bounded():
    """The camera hotplug / suspect-alert notification bus must have a hard
    cap — it's a real queue with real producers, unlike the model-frame
    buffers which are single-slot and structurally can't grow."""
    mgr = CameraManager()
    q = mgr.get_event_queue()
    assert isinstance(q, queue.Queue)
    assert q.maxsize > 0
    for _ in range(q.maxsize):
        q.put_nowait({'type': 'test'})
    assert q.full()
    with pytest.raises(queue.Full):
        q.put_nowait({'type': 'overflow'})


@pytest.mark.smoke
def test_face_tracker_cull_returns_dropped_ids():
    """cull() must report which track ids it dropped so CameraSource can
    evict the corresponding _unknown_seq_map entry — otherwise that dict
    grows for the lifetime of the process on any camera with foot traffic."""
    tracker = _FaceTracker()
    now = 100.0
    tracker.update([(10, 10, 50, 50)], [None], now)
    assert len(tracker.active()) == 1
    live_id = tracker.active()[0].id

    # Not stale yet — nothing dropped.
    dropped = tracker.cull(now + 0.1)
    assert dropped == []
    assert len(tracker.active()) == 1

    # Past MAX_MISS with no fresh detection — the track goes stale and its id
    # comes back so a caller can pop it from any external per-track map.
    dropped = tracker.cull(now + _FaceTracker.MAX_MISS + 0.5)
    assert dropped == [live_id]
    assert tracker.active() == []


@pytest.mark.smoke
def test_unknown_seq_map_evicted_via_cull_contract():
    """Exercise the exact pattern CameraSource._loop uses at the cull() call
    site, without constructing a full CameraSource (which would spin up real
    capture/pose threads) — a dict standing in for _unknown_seq_map must lose
    exactly the entries whose track just got dropped."""
    tracker = _FaceTracker()
    now = 0.0
    tracker.update([(0, 0, 10, 10)], [None], now)
    tracker.update([(100, 100, 110, 110)], [None], now)
    ids = [t.id for t in tracker.active()]
    unknown_seq_map = {tid: i for i, tid in enumerate(ids)}

    # Only the second track keeps getting detections; the first goes stale.
    now += _FaceTracker.MAX_MISS + 0.5
    tracker.update([(100, 100, 110, 110)], [None], now)
    for dead_id in tracker.cull(now):
        unknown_seq_map.pop(dead_id, None)

    surviving_id = tracker.active()[0].id
    assert list(unknown_seq_map.keys()) == [surviving_id]


@pytest.mark.smoke
def test_face_detect_interval_default_is_zero():
    """FACE_DETECT_INTERVAL defaults to 0.0 (no throttle) when unset, so
    AsyncDetector's default behavior is unchanged from before this level."""
    assert FACE_DETECT_INTERVAL == 0.0


@pytest.mark.smoke
def test_async_detector_interval_override():
    """An explicit interval overrides the config default; None falls back
    to it."""
    ad_default = AsyncDetector(detector=None, recognizer=None)
    try:
        assert ad_default._interval == FACE_DETECT_INTERVAL
    finally:
        ad_default.stop()

    ad_explicit = AsyncDetector(detector=None, recognizer=None, interval=0.25)
    try:
        assert ad_explicit._interval == 0.25
    finally:
        ad_explicit.stop()


@pytest.mark.smoke
def test_dead_recognition_path_removed():
    """The old duplicated recognition path (_process / CameraSource's own
    _run_recognition / _recog_cache / _recognition_interval) must stay gone —
    AsyncDetector + _FaceTracker is the only live path now."""
    assert not hasattr(CameraSource, '_process')
    assert '_run_recognition' not in vars(CameraSource)
