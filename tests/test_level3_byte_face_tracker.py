"""
LEVEL 3 tests — robust person tracking & worker association.

See LEVEL3_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers the new ByteTrackFaceTracker: the _DetectionsView duck-type contract,
lifecycle transitions (NEW/ACTIVE/OCCLUDED/LOST/CLOSED), identity persistence
through a recognition gap (the level's exit criterion), occlusion + recovery
under the same track_id, cull()'s reconciliation, velocity being genuinely
derived from the Kalman filter, and that track ids are globally unique across
camera instances despite ultralytics' shared BaseTrack._count.
"""
import numpy as np
import pytest

from backend.services.byte_face_tracker import (
    ByteTrackFaceTracker,
    _DetectionsView,
    LABEL_HOLD,
    REEVAL,
)
from backend.services.track_lifecycle import TrackLifecycle


@pytest.mark.smoke
def test_detections_view_contract():
    view = _DetectionsView.from_xyxy([(0, 0, 10, 10), (20, 20, 40, 40)], [0.9, 0.5])
    assert len(view) == 2
    assert view.xywh.shape == (2, 4)
    mask = np.array([True, False])
    sliced = view[mask]
    assert len(sliced) == 1
    assert sliced.conf[0] == pytest.approx(0.9)

    empty = _DetectionsView.from_xyxy([], None)
    assert len(empty) == 0


@pytest.mark.smoke
def test_new_track_gets_lifecycle_new_then_active():
    tracker = ByteTrackFaceTracker(camera_id=100, track_buffer=10)
    now = 0.0
    # A tracker's very first frame confirms immediately (ByteTrack's own
    # frame_id==1 special case) — burn one frame first so the SECOND track
    # created genuinely starts as NEW, one frame before ACTIVE.
    tracker.update([], [], now)
    now += 0.1
    tracker.update([(10, 10, 50, 50)], [None], now)
    track = tracker.active()[0]
    assert track.lifecycle == TrackLifecycle.NEW

    now += 0.1
    tracker.update([(12, 10, 52, 50)], [None], now)
    track = next(t for t in tracker.active() if t.track_id == track.track_id)
    assert track.lifecycle == TrackLifecycle.ACTIVE


@pytest.mark.smoke
def test_identity_persists_through_recognition_gap():
    """The level's exit criterion: a worker stays associated with the same
    track even when recognition briefly fails, as long as it's within the
    green-hold window — recognition labels the track, it never decides
    which detection is which track (that's ByteTrack's job now)."""
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=30)
    now = 0.0
    known_info = {"status": "known", "name": "Alice", "sim": 0.85, "pid": 7, "person_type": "worker"}

    tracker.update([(10, 10, 50, 50)], [known_info], now)
    track_id = tracker.active()[0].track_id
    assert tracker.active()[0].status == "known"
    assert tracker.active()[0].name == "Alice"

    # Several frames where recognition returns "unknown" (e.g. a bad angle),
    # well within LABEL_HOLD — identity must not flicker.
    for _ in range(5):
        now += 1.0
        tracker.update([(10, 10, 50, 50)], [{"status": "unknown"}], now)
        track = next(t for t in tracker.active() if t.track_id == track_id)
        assert track.status == "known", "identity flickered during a recognition gap inside the hold window"
        assert track.name == "Alice"

    assert now < LABEL_HOLD  # sanity: we stayed inside the hold window


@pytest.mark.smoke
def test_occlusion_then_recovery_keeps_same_track_id():
    """A face that briefly disappears (occlusion, momentary detector miss)
    and reappears near its predicted position must keep the same track_id —
    this is ByteTrack's actual job, and is the concrete version of "person
    tracking survives more than one frame of trouble"."""
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=15)
    now = 0.0
    tracker.update([(100, 100, 140, 140)], [None], now)
    original_id = tracker.active()[0].track_id

    # A short gap — fewer empty updates than track_buffer.
    for _ in range(5):
        now += 0.1
        tracker.update([], [], now)
    occluded = [t for t in tracker.active() if t.track_id == original_id]
    assert occluded, "track should still be reported (OCCLUDED) during a short gap"
    assert occluded[0].lifecycle in (TrackLifecycle.OCCLUDED, TrackLifecycle.LOST)

    # Recovery: a fresh detection near the (Kalman-predicted) position.
    now += 0.1
    tracker.update([(101, 101, 141, 141)], [None], now)
    recovered_ids = {t.track_id for t in tracker.active()}
    assert original_id in recovered_ids, "recovery after a short occlusion allocated a new id instead of reusing it"


@pytest.mark.smoke
def test_cull_reconciles_removed_tracks():
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=5)
    now = 0.0
    tracker.update([(10, 10, 50, 50)], [None], now)
    track_id = tracker.active()[0].track_id

    for _ in range(10):
        now += 0.1
        tracker.update([], [], now)

    dropped = tracker.cull(now)
    assert dropped == [track_id]
    assert tracker.active() == []


@pytest.mark.smoke
def test_global_id_counter_shared_across_cameras():
    """Track ids come from ultralytics' process-wide BaseTrack._count —
    intentional: two cameras' trackers must never issue overlapping ids."""
    cam_a = ByteTrackFaceTracker(camera_id=1, track_buffer=10)
    cam_b = ByteTrackFaceTracker(camera_id=2, track_buffer=10)
    now = 0.0
    cam_a.update([(0, 0, 10, 10), (20, 20, 30, 30)], [None, None], now)
    cam_b.update([(0, 0, 10, 10)], [None], now)

    ids_a = {t.track_id for t in cam_a.active()}
    ids_b = {t.track_id for t in cam_b.active()}
    assert ids_a.isdisjoint(ids_b)
    for t in cam_a.active():
        assert t.camera_id == 1
    for t in cam_b.active():
        assert t.camera_id == 2


@pytest.mark.smoke
def test_velocity_reported_from_kalman_state():
    """velocity comes from the Kalman filter's state estimate (mean[4:6]),
    not a hand-rolled calculation — after consistent motion in one
    direction, it should point the same way."""
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=10)
    now = 0.0
    x = 10.0
    tracker.update([(x, 10, x + 40, 50)], [None], now)
    for _ in range(5):
        now += 0.1
        x += 5.0  # moving right at a steady rate
        tracker.update([(x, 10, x + 40, 50)], [None], now)

    track = tracker.active()[0]
    vx, vy = track.velocity
    assert vx > 0, f"expected rightward velocity, got vx={vx}"


@pytest.mark.smoke
def test_reeval_throttles_after_hold_expires():
    """Past LABEL_HOLD, an unknown result is only adopted at most once per
    REEVAL seconds — mirrors the old _Track._apply()'s throttle exactly."""
    tracker = ByteTrackFaceTracker(camera_id=1, track_buffer=60)
    now = 0.0
    known_info = {"status": "known", "name": "Bob", "sim": 0.9, "pid": 3, "person_type": "worker"}
    tracker.update([(10, 10, 50, 50)], [known_info], now)
    track_id = tracker.active()[0].track_id

    # Jump past the green hold, then feed "unknown" faster than REEVAL twice.
    now += LABEL_HOLD + 0.5
    tracker.update([(10, 10, 50, 50)], [{"status": "unknown"}], now)
    first = next(t for t in tracker.active() if t.track_id == track_id)
    assert first.status == "unknown"
    first_eval = first.last_eval

    now += 0.5  # well under REEVAL
    tracker.update([(10, 10, 50, 50)], [{"status": "unknown"}], now)
    second = next(t for t in tracker.active() if t.track_id == track_id)
    assert second.last_eval == first_eval, "re-evaluated before REEVAL elapsed"
    assert REEVAL > 0.5
