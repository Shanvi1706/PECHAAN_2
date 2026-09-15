"""
Activity Dashboard — real per-person identity + phone-usage flag.

Covers the two real gaps found while investigating why the Activity page
showed anonymous "Worker N" chips with no useful data:

1. The Level 9-15 pipeline (FactoryStateIntervalRecord/ContactEventRecord)
   is keyed only by an ephemeral worker_track_id, never resolved to a real
   Person — even though activity_classifier.ActivityManager.update()
   already computes person_id alongside track_id for every result. These
   tests confirm person_id/person_name now flow through
   hand_object_normalizer -> ContactEventTracker -> the persisted record
   shape, exactly the same track_id space object-detector association
   already uses (see camera_service.py's own worker_bboxes dict).
2. A new "phone (est.)" activity state, built the same way "smoking"
   already works (a rolling-buffer heuristic, openly disclosed as an
   estimate, engaging fast / releasing slow in the FSM) — fed by a
   'phone'-class object-detector association rather than a pose gesture.

Also regression-guards `_save_activity_snapshot` (confirmed working by
direct testing — the "0 rows in the live DB" finding during planning was
stale historical data predating the snapshot feature, not a live bug) and
`backend/main.py::_run_migrations`'s new idempotent column additions.
"""
import numpy as np
import pytest


# ── Reuse the exact synthetic-skeleton helpers established in
# test_smoking_and_percamera_pose.py, so this file's fixtures read the
# same way as that one. ──────────────────────────────────────────────────

def _base_standing():
    kp = np.zeros((17, 2), dtype=float)
    kp[0]  = [100, 40]
    kp[1]  = [95, 36];  kp[2] = [105, 36]
    kp[3]  = [90, 40];  kp[4] = [110, 40]
    kp[5]  = [84, 70];  kp[6] = [116, 70]
    kp[7]  = [80, 110]; kp[8] = [120, 110]
    kp[9]  = [78, 150]; kp[10] = [122, 150]
    kp[11] = [90, 150]; kp[12] = [110, 150]
    kp[13] = [90, 210]; kp[14] = [110, 210]
    kp[15] = [90, 265]; kp[16] = [110, 265]
    return kp


@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    """Mirrors test_smoking_and_percamera_pose.py's own isolation fixture
    — this file's tests never leave the real instance/runtime_config.json
    mutated."""
    from backend import config as cfg
    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


# ── 1. Phone-use gesture/state (activity_classifier.py) ──────────────────────

def test_phone_gesture_detected_when_sustained():
    from backend.services import activity_classifier as ac

    t = ac.Track(track_id=1)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    kp = _base_standing()
    for _ in range(20):
        t.add(kp, sc, v)
        t.phone_buf.append(True)

    assert t.is_phone_gesture() is True
    assert t.classify() == "phone"


def test_phone_gesture_not_triggered_by_a_single_blip():
    from backend.services import activity_classifier as ac

    t = ac.Track(track_id=2)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    kp = _base_standing()
    for i in range(20):
        t.add(kp, sc, v)
        t.phone_buf.append(i == 19)  # only the very last tick sees a phone

    assert t.is_phone_gesture() is False
    assert t.classify() != "phone"


def test_phone_flag_disabled_falls_back_to_normal_classification():
    from backend.services import activity_classifier as ac
    from backend import config as cfg

    cfg.set_phone_flag_enabled(False)
    t = ac.Track(track_id=3)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    kp = _base_standing()
    for _ in range(20):
        t.add(kp, sc, v)
        t.phone_buf.append(True)

    assert t.classify() != "phone"


def test_phone_fsm_engages_fast_and_reports_state():
    from backend.services import activity_classifier as ac

    fsm = ac.ActivityFSM()
    state = None
    for _ in range(4):
        state, _posture, long_idle, idle_s = fsm.update("phone", "standing")
    assert state == "phone"
    assert long_idle is False and idle_s == 0


def test_activity_manager_update_threads_phone_signal_by_track_id():
    """End-to-end through ActivityManager.update() itself (not just Track),
    confirming the phone_nearby_by_track_id -> track_id lookup actually
    happens where the plan says it does — after best_tid is resolved."""
    from backend.services import activity_classifier as ac

    mgr = ac.ActivityManager()
    kp = _base_standing()
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    skeletons = [((80, 30, 130, 270), kp, sc, v)]

    # First call creates track_id=1 with no phone signal yet.
    results = mgr.update(skeletons, [], [], phone_nearby_by_track=None)
    assert results[0]["track_id"] == 1
    assert results[0]["raw"] != "phone"

    # Repeat with a sustained phone-nearby signal for that same track.
    last_raw = None
    for _ in range(15):
        results = mgr.update(skeletons, [], [], phone_nearby_by_track={1: True})
        last_raw = results[0]["raw"]
    assert last_raw == "phone"


# ── 2. Real identity threading (hand_object_normalizer / contact tracker) ───

def test_hand_object_record_carries_person_identity():
    from backend.services.hand_object_normalizer import normalize
    from backend.services.adapters.hand_object_detector import HandObjectDetections

    detections = HandObjectDetections(
        hands=np.array([[0, 0, 10, 10, 0.9, 3, 0.0, 0.0, 0.0, 0]]),  # contact_state=3 -> 'P'
        objects=None, device="cpu",
    )
    records = normalize(
        detections, worker_track_id=7, crop_origin=(0, 0), camera_id=0,
        timestamp=1.0, person_id=42, person_name="Kinshuk",
    )
    assert len(records) == 1
    assert records[0].person_id == 42
    assert records[0].person_name == "Kinshuk"
    assert records[0].to_dict()["person_name"] == "Kinshuk"


def test_hand_object_record_identity_defaults_to_none():
    from backend.services.hand_object_normalizer import normalize
    from backend.services.adapters.hand_object_detector import HandObjectDetections

    detections = HandObjectDetections(
        hands=np.array([[0, 0, 10, 10, 0.9, 0, 0.0, 0.0, 0.0, 0]]),
        objects=None, device="cpu",
    )
    records = normalize(detections, worker_track_id=8, crop_origin=(0, 0), camera_id=0, timestamp=1.0)
    assert records[0].person_id is None
    assert records[0].person_name is None


def test_contact_event_carries_identity_captured_at_open():
    from backend.services.contact_event_tracker import ContactEventTracker
    from backend.services.hand_object_normalizer import HandObjectRecord

    tracker = ContactEventTracker(source="test", min_event_seconds=0.0, merge_gap_seconds=0.0)
    rec_open = HandObjectRecord(
        hand_id_local=0, side="L", bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state="P", object_bbox=None, object_confidence=None,
        worker_track_id=5, camera_id=0, timestamp=0.0,
        person_id=99, person_name="abhay",
    )
    tracker.record(rec_open)

    rec_close = HandObjectRecord(
        hand_id_local=0, side="L", bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state="N", object_bbox=None, object_confidence=None,
        worker_track_id=5, camera_id=0, timestamp=2.0,
    )
    tracker.record(rec_close)

    closed = tracker.pop_undrained()
    assert len(closed) == 1
    assert closed[0].person_id == 99
    assert closed[0].person_name == "abhay"
    assert closed[0].to_dict()["person_name"] == "abhay"


def test_contact_event_identity_refreshed_mid_interval():
    """A face match arriving a tick after the contact interval opened
    should still land on the closed event — see the "keep the identity
    fresh" comment in contact_event_tracker.py's continuing-interval
    branch."""
    from backend.services.contact_event_tracker import ContactEventTracker
    from backend.services.hand_object_normalizer import HandObjectRecord

    tracker = ContactEventTracker(source="test", min_event_seconds=0.0, merge_gap_seconds=0.0)
    tracker.record(HandObjectRecord(
        hand_id_local=0, side="R", bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state="F", object_bbox=None, object_confidence=None,
        worker_track_id=3, camera_id=0, timestamp=0.0,
    ))
    tracker.record(HandObjectRecord(
        hand_id_local=0, side="R", bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state="F", object_bbox=None, object_confidence=None,
        worker_track_id=3, camera_id=0, timestamp=1.0,
        person_id=7, person_name="Kinshuk",
    ))
    tracker.record(HandObjectRecord(
        hand_id_local=0, side="R", bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state="N", object_bbox=None, object_confidence=None,
        worker_track_id=3, camera_id=0, timestamp=2.0,
    ))
    closed = tracker.pop_undrained()
    assert closed[0].person_id == 7
    assert closed[0].person_name == "Kinshuk"


# ── 3. Persistence: migrations + DB round-trip ───────────────────────────────

def test_migrations_add_person_columns_idempotently():
    from sqlalchemy import inspect
    from backend.database import engine
    from backend.main import _run_migrations

    _run_migrations()
    _run_migrations()  # second run must be a no-op, not an error

    inspector = inspect(engine)
    ccols = {c['name'] for c in inspector.get_columns('contact_event_records')}
    fcols = {c['name'] for c in inspector.get_columns('factory_state_interval_records')}
    assert {'person_id', 'person_name'} <= ccols
    assert {'person_id', 'person_name'} <= fcols


def test_factory_state_interval_record_round_trips_person_fields():
    from backend.database import SessionLocal
    from backend.models import FactoryStateIntervalRecord

    db = SessionLocal()
    try:
        row = FactoryStateIntervalRecord(
            worker_track_id=555, camera_id=0, person_id=1, person_name="Kinshuk",
            state="VALUE_ADDED", start_ts=0.0, end_ts=1.0, duration=1.0,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        row_id = row.id
        fetched = db.query(FactoryStateIntervalRecord).filter_by(id=row_id).first()
        assert fetched.person_id == 1
        assert fetched.person_name == "Kinshuk"
    finally:
        db.query(FactoryStateIntervalRecord).filter_by(worker_track_id=555).delete()
        db.commit()
        db.close()


def test_intelligence_current_states_exposes_person_name(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.database import SessionLocal
    from backend.models import FactoryStateIntervalRecord

    db = SessionLocal()
    try:
        db.add(FactoryStateIntervalRecord(
            worker_track_id=777, camera_id=0, person_id=1, person_name="Kinshuk",
            state="IDLE", start_ts=100.0, end_ts=101.0, duration=1.0,
        ))
        db.commit()

        client = TestClient(app)
        r = client.get('/api/intelligence/current-states')
        assert r.status_code == 200
        row = next(item for item in r.json() if item['worker_track_id'] == 777)
        assert row['person_name'] == 'Kinshuk'
        assert row['person_id'] == 1
    finally:
        db.query(FactoryStateIntervalRecord).filter_by(worker_track_id=777).delete()
        db.commit()
        db.close()


# ── 4. Activity summary/timeline "phone" bucketing ───────────────────────────

def test_verdict_of_recognizes_phone_state():
    from backend.routers.activity import _verdict_of
    assert _verdict_of("phone", "phone") == "phone"


def test_totals_bucket_phone_seconds_separately():
    from backend.routers.activity import _totals

    effective = [
        {"start": "2026-01-01T09:00:00", "end": "2026-01-01T09:10:00", "verdict": "working"},
        {"start": "2026-01-01T09:10:00", "end": "2026-01-01T09:11:00", "verdict": "phone"},
        {"start": "2026-01-01T09:11:00", "end": "2026-01-01T09:15:00", "verdict": "not_working"},
    ]
    totals = _totals(effective)
    assert totals["phone_seconds"] == 60
    assert totals["working_seconds"] == 600
    assert totals["not_working_seconds"] == 240


# ── 5. ActivitySnapshot capture — regression guard, not a bug fix ────────────
# (Confirmed by direct testing during planning that this already works;
# the "0 rows in the live DB" finding was stale historical data predating
# the snapshot feature, not a live defect. This test guards against a
# future regression.)

def test_save_activity_snapshot_writes_row_and_file(tmp_path, monkeypatch):
    import numpy as np
    from backend.services import camera_service
    from backend.database import SessionLocal
    from backend.models import ActivitySnapshot

    monkeypatch.setattr(camera_service, 'STORAGE_DIR', tmp_path)

    cs = camera_service.CameraSource.__new__(camera_service.CameraSource)
    cs.source_id = 0
    cs.label = 'Camera 0'
    frame = np.zeros((480, 640, 3), dtype=np.uint8)

    db = SessionLocal()
    try:
        before = db.query(ActivitySnapshot).filter_by(person_id=999999).count()
    finally:
        db.close()

    cs._save_activity_snapshot(999999, frame, (100, 100, 300, 400), 'working', 'standing')

    db = SessionLocal()
    try:
        rows = db.query(ActivitySnapshot).filter_by(person_id=999999).all()
        assert len(rows) == before + 1
        saved_path = tmp_path / rows[-1].path
        assert saved_path.is_file()
    finally:
        db.query(ActivitySnapshot).filter_by(person_id=999999).delete()
        db.commit()
        db.close()
