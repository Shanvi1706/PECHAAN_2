"""
LEVEL 2 tests — shared frame pipeline & scheduler.

See LEVEL2_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers: CameraManager._event_queue is bounded, the live face tracker's
cull() returns dropped ids (so CameraSource can evict its _unknown_seq_map),
AsyncDetector's configurable interval defaults to "no throttle", and the
dead duplicate recognition path (_process / CameraSource._run_recognition)
is gone for good.

NOTE: the tracker under test here was _FaceTracker at the time this file was
written; LEVEL 3 replaced it with ByteTrackFaceTracker (see
tests/test_level3_byte_face_tracker.py for that level's own, more thorough
coverage) but preserved the exact same cull()-returns-dropped-ids contract
these tests check, so they were updated in place rather than deleted.
"""
import queue

import pytest

from backend.config import FACE_DETECT_INTERVAL
from backend.services.byte_face_tracker import ByteTrackFaceTracker
from backend.services.camera_service import AsyncDetector, CameraManager, CameraSource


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
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=5)
    now = 100.0
    tracker.update([(10, 10, 50, 50)], [None], now)
    assert len(tracker.active()) == 1
    live_id = tracker.active()[0].track_id

    # Not stale yet — nothing dropped.
    dropped = tracker.cull(now)
    assert dropped == []
    assert len(tracker.active()) == 1

    # ByteTrack's own track_buffer expiry is frame-count driven (inside
    # update()), not wall-clock driven — so "past the grace period" means
    # enough empty update() calls, not a later `now`.
    for _ in range(10):
        now += 0.1
        tracker.update([], [], now)
    dropped = tracker.cull(now)
    assert dropped == [live_id]
    assert tracker.active() == []


@pytest.mark.smoke
def test_unknown_seq_map_evicted_via_cull_contract():
    """Exercise the exact pattern CameraSource._loop uses at the cull() call
    site, without constructing a full CameraSource (which would spin up real
    capture/pose threads) — a dict standing in for _unknown_seq_map must lose
    exactly the entries whose track just got dropped."""
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=5)
    now = 0.0
    tracker.update([(0, 0, 10, 10), (100, 100, 110, 110)], [None, None], now)
    ids = [t.track_id for t in tracker.active()]
    unknown_seq_map = {tid: i for i, tid in enumerate(ids)}

    # Only the second track keeps getting detections; the first goes stale
    # over enough empty-detection update() calls to exceed track_buffer.
    for _ in range(10):
        now += 0.1
        tracker.update([(100, 100, 110, 110)], [None], now)
    for dead_id in tracker.cull(now):
        unknown_seq_map.pop(dead_id, None)

    surviving_id = tracker.active()[0].track_id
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
    AsyncDetector + the live face tracker is the only live path now."""
    assert not hasattr(CameraSource, '_process')
    assert '_run_recognition' not in vars(CameraSource)
