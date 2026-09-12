"""
Tests for the new PECHAAN 2.0 additions:
  1. hand-to-mouth "smoking" gesture estimate (live + offline heuristics)
  2. per-camera pose / activity isolation (shared model bundle, separate workers)

These exercise the pure heuristics only — no ONNX models, no camera, no clip.
"""
import numpy as np
import pytest


@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    """LEVEL 16: config._runtime now persists to instance/runtime_config.json
    (previously in-memory only, so mutating it here was harmless). Save/
    restore it around every test in this file so
    test_pose_engine_setting_roundtrip/test_get_pose_enabled_per_camera_optout
    (which call cfg.set_pose_engine/set_pose_enabled directly) never leave
    the real app's persisted settings mutated — including not leaving a
    fresh (even empty) runtime_config.json where none existed before."""
    from backend import config as cfg
    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


# ── COCO-17 synthetic skeletons ─────────────────────────────────────────────
def _base_standing():
    """A plausible standing skeleton, arms down at the sides."""
    kp = np.zeros((17, 2), dtype=float)
    kp[0]  = [100, 40]    # nose
    kp[1]  = [95, 36];  kp[2] = [105, 36]      # eyes
    kp[3]  = [90, 40];  kp[4] = [110, 40]      # ears
    kp[5]  = [84, 70];  kp[6] = [116, 70]      # shoulders
    kp[7]  = [80, 110]; kp[8] = [120, 110]     # elbows
    kp[9]  = [78, 150]; kp[10] = [122, 150]    # wrists (down)
    kp[11] = [90, 150]; kp[12] = [110, 150]    # hips
    kp[13] = [90, 210]; kp[14] = [110, 210]    # knees
    kp[15] = [90, 265]; kp[16] = [110, 265]    # ankles
    return kp


def _hand_to_mouth(kp):
    """Raise the right wrist to the mouth with a sharply bent elbow."""
    kp = kp.copy()
    kp[8]  = [118, 78]    # right elbow up near shoulder
    kp[10] = [104, 46]    # right wrist at the mouth/nose
    return kp


# ── 1a. live classifier: activity_classifier.Track ──────────────────────────
def test_live_smoking_gesture_detected_when_hand_held_at_mouth():
    from backend.services import activity_classifier as ac

    t = ac.Track(track_id=1)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    smoke_kp = _hand_to_mouth(_base_standing())
    for _ in range(20):
        t.add(smoke_kp, sc, v)
        f = t.features()
        if f is not None:
            t.smoke_buf.append((f["hand_at_mouth"], f["motion"] <= ac.SMOKING_MOTION_MAX))

    f = t.features()
    assert f["hand_at_mouth"] is True
    assert f["wrist_head"] < ac.SMOKING_WRIST_HEAD_DIST
    assert t.is_smoking_gesture() is True
    assert t.classify() == "smoking"


def test_live_smoking_not_triggered_for_normal_standing():
    from backend.services import activity_classifier as ac

    t = ac.Track(track_id=2)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    kp = _base_standing()
    for _ in range(20):
        t.add(kp, sc, v)
        f = t.features()
        if f is not None:
            t.smoke_buf.append((f["hand_at_mouth"], f["motion"] <= ac.SMOKING_MOTION_MAX))

    assert t.features()["hand_at_mouth"] is False
    assert t.is_smoking_gesture() is False
    assert t.classify() != "smoking"


def test_live_smoking_fsm_reports_smoking_state():
    from backend.services import activity_classifier as ac

    fsm = ac.ActivityFSM()
    state = None
    for _ in range(12):
        state, _posture, long_idle, idle_s = fsm.update("smoking", "standing")
    assert state == "smoking"
    assert long_idle is False and idle_s == 0


# ── 1b. offline heuristic: video_analysis.features.compute_hand_to_mouth ─────
def test_offline_compute_hand_to_mouth():
    from backend.video_analysis.features import compute_hand_to_mouth

    kp3 = np.concatenate([_base_standing(), np.ones((17, 1))], axis=1)  # (17,3)
    assert compute_hand_to_mouth(kp3, torso_scale=80.0) is False

    smoke = np.concatenate([_hand_to_mouth(_base_standing()), np.ones((17, 1))], axis=1)
    assert compute_hand_to_mouth(smoke, torso_scale=80.0) is True


def test_offline_smoking_detector_smooths():
    from backend.video_analysis.config import load_config
    from backend.video_analysis.gestures import SmokingDetector

    det = SmokingDetector(load_config().gesture)
    ts = 0.0
    for _ in range(60):
        ts += 0.1
        det.update(hand_at_mouth=True, body_speed=0.0, limb_speed=0.0, timestamp=ts)
    assert det.is_smoking is True
    # moving fast breaks it even with the hand up
    for _ in range(60):
        ts += 0.1
        det.update(hand_at_mouth=True, body_speed=5.0, limb_speed=5.0, timestamp=ts)
    assert det.is_smoking is False


# ── 2. per-camera pose / activity isolation ────────────────────────────────
def test_activity_managers_are_per_instance_but_roles_broadcast():
    from backend.services import activity_classifier as ac

    a = ac.create_activity_manager()
    b = ac.create_activity_manager()
    assert a is not b
    assert a.tracks is not b.tracks
    assert a.next_track_id == b.next_track_id == 1  # independent id spaces

    ac.set_person_role_global(42, "welder")
    assert a.get_person_role(42) == "welder"
    assert b.get_person_role(42) == "welder"   # shared role cache


def test_pose_estimator_workers_are_independent():
    from backend.services import pose_estimator as pe

    infer = lambda frame: []
    p1 = pe.PoseEstimator(infer, camera_id=1, interval=0.2, engine="rtmpose")
    p2 = pe.PoseEstimator(infer, camera_id=2, interval=0.3, engine="yolov8m")
    assert p1 is not p2
    assert p1._infer is p2._infer is infer     # shared inference fn / model
    assert p1._interval == 0.2 and p2._interval == 0.3
    assert p1.engine == "rtmpose" and p2.engine == "yolov8m"
    p1.submit("frameA"); p2.submit("frameB")
    assert p1._latest == "frameA" and p2._latest == "frameB"


def test_pose_engine_setting_roundtrip():
    from backend import config as cfg
    assert cfg.get_pose_engine() in cfg.POSE_ENGINES
    cfg.set_pose_engine("yolov8m")
    assert cfg.get_pose_engine() == "yolov8m"
    cfg.set_pose_engine("bogus")            # ignored
    assert cfg.get_pose_engine() == "yolov8m"
    cfg.set_pose_engine("rtmpose")


def test_lying_never_working_live_classifier():
    import numpy as np
    from backend.services import activity_classifier as ac
    t = ac.Track(track_id=9)
    sc = np.ones(17); v = np.ones(17, dtype=bool)
    # horizontal torso: shoulders left, hips far right, on one image row
    kp = np.zeros((17, 2))
    kp[ac.L_SH] = [100, 300]; kp[ac.R_SH] = [110, 305]
    kp[ac.L_HIP] = [300, 300]; kp[ac.R_HIP] = [305, 305]
    kp[ac.L_KN] = [400, 300]; kp[ac.R_KN] = [405, 305]
    kp[ac.L_AN] = [480, 300]; kp[ac.R_AN] = [485, 305]
    kp[ac.NOSE] = [80, 298]
    for _ in range(15):
        t.add(kp, sc, v)
    assert t.classify_posture_full(bbox=[70, 280, 500, 340]) == "LYING"
    assert t.classify(posture="LYING") == "idle"       # lying is never 'working'


def test_get_pose_enabled_per_camera_optout():
    from backend import config as cfg

    cfg.set_pose_enabled(True)
    cfg.set_pose_enabled_for(3, False)
    assert cfg.get_pose_enabled() is True
    assert cfg.get_pose_enabled(2) is True
    assert cfg.get_pose_enabled(3) is False
    cfg.set_pose_enabled(False)
    assert cfg.get_pose_enabled(2) is False  # master off wins


# ── job_store: broken/partial analyses stay identifiable + deletable ─────────
def test_jobstore_fills_missing_ids_and_supports_rename(tmp_path):
    import json
    from backend.video_analysis.config import load_config
    from backend.video_analysis.job_store import JobStore

    cfg = load_config()
    cfg.output.root = str(tmp_path)
    js = JobStore(cfg)

    (tmp_path / "20990101-000000-nometa").mkdir()
    partial = tmp_path / "20990102-000000-partial"
    partial.mkdir()
    (partial / "meta.json").write_text(json.dumps({"status": "CANCELLED"}))

    jobs = js.list_jobs()
    assert len(jobs) == 2
    assert all(j["analysis_id"] for j in jobs)          # never undefined
    assert all(j["source_filename"] for j in jobs)

    assert js.rename_job("20990102-000000-partial", "Renamed clip") is True
    assert js.get_meta("20990102-000000-partial")["display_name"] == "Renamed clip"
    assert js.delete_job("20990101-000000-nometa") is True
    assert js.delete_job("undefined") is False
    assert js.delete_job("../escape") is False          # path-traversal guard


def test_activity_snapshot_prune_removes_old(tmp_path, monkeypatch):
    import datetime
    from backend.services import camera_service as cs
    from backend.database import SessionLocal
    from backend.models import ActivitySnapshot, Person

    db = SessionLocal()
    try:
        person = db.query(Person).first()
        if person is None:
            pytest.skip("no person in DB")
        old = ActivitySnapshot(
            person_id=person.id, day="2000-01-01",
            taken_at=datetime.datetime(2000, 1, 1), verdict="working",
            posture="standing", camera_source="t", path="activity_snapshots/x/old.jpg",
        )
        db.add(old); db.commit()
        removed = cs.prune_activity_snapshots(days=1)
        assert removed >= 1
        assert db.query(ActivitySnapshot).filter_by(day="2000-01-01").count() == 0
    finally:
        db.close()


# ── SAM 3 concept-search: degrades gracefully when the package isn't installed ──
def test_sam3_status_and_segment_degrade_gracefully():
    from fastapi.testclient import TestClient
    import backend.main as m

    c = TestClient(m.app)
    s = c.get("/api/sam3/status")
    assert s.status_code == 200
    body = s.json()
    assert set(body) >= {"installed", "authenticated", "loaded", "chips", "device"}
    assert isinstance(body["chips"], list) and body["chips"]

    # with no image + no source -> 400 (unless SAM3 actually installed+authed, then 401/other)
    r = c.post("/api/sam3/segment", data={"prompt": "person", "version": "sam3"})
    assert r.status_code in (400, 401, 503)
