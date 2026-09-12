"""
LEVEL 8 tests — feature fusion layer.

See LEVEL8_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers Feature/FeatureVector's wrapper semantics, compute_feature_vector's
15 named fields (including the documented live-vs-offline
worker_track_confidence asymmetry), HandMotionTracker, and FeatureCache's
put/get/prune.
"""
import pytest

import backend.services.feature_cache as feature_cache
from backend.services.feature_fusion import Feature, FeatureVector, HandMotionTracker, compute_feature_vector
from backend.services.station_context import StationDwellTracker, compute_worker_station_context


@pytest.fixture(autouse=True)
def _clear_cache():
    feature_cache.clear()
    yield
    feature_cache.clear()


def _station_a(cycle_seconds=None):
    return {
        "id": 1,
        "name": "Station A",
        "camera_id": 0,
        "polygon": [(0, 0), (200, 0), (200, 200), (0, 200)],
        "cycle_seconds": cycle_seconds,
        "machine": {"id": 1, "name": "Press #1", "state": "active", "source": "manual"},
    }


def _worker_17_scenario(cycle_seconds=None):
    stations = [_station_a(cycle_seconds)]
    hand_object_records = [
        {
            "worker_track_id": 17,
            "side": "L",
            "bbox": (40, 40, 60, 60),
            "confidence": 0.9,
            "contact_state": "P",
            "object_bbox": (55, 55, 75, 75),
            "object_confidence": 0.7,
        }
    ]
    object_detection_records = [{"worker_track_id": 17, "class_label": "workpiece", "confidence": 0.65}]
    dwell_tracker = StationDwellTracker()
    station_context = compute_worker_station_context(
        worker_track_id=17,
        worker_point=(50, 50),
        stations=stations,
        dwell_tracker=dwell_tracker,
        hand_object_records=hand_object_records,
        object_detection_records=object_detection_records,
        now=10.0,
        camera_id=0,
    )
    act = {"track_id": 17, "person_id": 42, "posture": "STANDING", "state": "working", "move_score": 0.12}
    return station_context, act, hand_object_records, object_detection_records


# ── Feature / FeatureVector wrapper ─────────────────────────────────────────


@pytest.mark.smoke
def test_feature_freshness_and_to_dict():
    f = Feature(value=1.0, timestamp=10.0, confidence=0.9, source="test")
    assert f.freshness(15.0) == pytest.approx(5.0)
    d = f.to_dict(now=15.0)
    assert d == {"value": 1.0, "timestamp": 10.0, "confidence": 0.9, "source": "test", "freshness": 5.0}


@pytest.mark.smoke
def test_feature_vector_to_dict_shape():
    fv = FeatureVector(
        worker_track_id=17, camera_id=1, computed_at=10.0, features={"x": Feature(1, 10.0, 0.5, "s")}
    )
    d = fv.to_dict()
    assert d["worker_track_id"] == 17
    assert d["features"]["x"]["value"] == 1


# ── compute_feature_vector: the full exit-criterion scenario, wrapped ──────


@pytest.mark.smoke
def test_all_15_fields_present_and_correctly_sourced():
    station_context, act, hand_object_records, object_detection_records = _worker_17_scenario()
    fv = compute_feature_vector(
        worker_track_id=17,
        camera_id=0,
        act=act,
        identity_sim_by_pid={42: 0.81},
        hand_object_records=hand_object_records,
        object_detection_records=object_detection_records,
        station_context=station_context,
        all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(),
        now=10.0,
        worker_confidence=1.0,
        worker_confidence_source="presence",
    )

    expected_fields = {
        "person_presence", "station_occupancy", "pose_state", "body_motion", "hand_motion",
        "hand_object_contact", "object_presence", "tool_presence", "workpiece_presence",
        "machine_state", "distance_to_station", "distance_hand_to_object", "cycle_phase",
        "worker_track_confidence", "identity_confidence",
    }
    assert set(fv.features.keys()) == expected_fields

    # The literal exit criterion: Worker 17 is at Station A, hand contact
    # with a workpiece, machine active.
    assert fv.features["machine_state"].value == "active"
    assert fv.features["hand_object_contact"].value is True
    assert fv.features["workpiece_presence"].value is True
    assert fv.features["distance_to_station"].value == 0.0
    assert fv.features["identity_confidence"].value == 0.81
    assert fv.features["identity_confidence"].source == "byte_face_tracker"


@pytest.mark.smoke
def test_no_hand_or_object_records_reports_false_and_zero_confidence():
    station_context, act, _, _ = _worker_17_scenario()
    fv = compute_feature_vector(
        worker_track_id=17,
        camera_id=0,
        act=act,
        identity_sim_by_pid={},
        hand_object_records=[],
        object_detection_records=[],
        station_context=station_context,
        all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(),
        now=10.0,
        worker_confidence=1.0,
        worker_confidence_source="presence",
    )
    assert fv.features["hand_object_contact"].value is False
    assert fv.features["hand_object_contact"].confidence == 0.0
    assert fv.features["object_presence"].value is False
    assert fv.features["tool_presence"].value is False
    assert fv.features["workpiece_presence"].value is False
    assert fv.features["identity_confidence"].value is None
    assert fv.features["identity_confidence"].source == "unavailable"


@pytest.mark.smoke
def test_cycle_phase_present_only_when_station_has_cycle_seconds():
    station_context, act, hand_object_records, object_detection_records = _worker_17_scenario(cycle_seconds=None)
    fv = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act, identity_sim_by_pid={},
        hand_object_records=hand_object_records, object_detection_records=object_detection_records,
        station_context=station_context, all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    assert fv.features["cycle_phase"].value is None

    station_context2, act2, hor2, odr2 = _worker_17_scenario(cycle_seconds=20.0)
    fv2 = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act2, identity_sim_by_pid={},
        hand_object_records=hor2, object_detection_records=odr2,
        station_context=station_context2, all_station_contexts=[station_context2],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    assert fv2.features["cycle_phase"].value is not None
    assert 0.0 <= fv2.features["cycle_phase"].value < 1.0


@pytest.mark.smoke
def test_distance_hand_to_object_only_when_object_bbox_present():
    station_context, act, hand_object_records, object_detection_records = _worker_17_scenario()
    fv = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act, identity_sim_by_pid={},
        hand_object_records=hand_object_records, object_detection_records=object_detection_records,
        station_context=station_context, all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    assert fv.features["distance_hand_to_object"].value == pytest.approx(21.21, abs=0.01)

    no_object_records = [{"worker_track_id": 17, "side": "L", "bbox": (0, 0, 10, 10), "confidence": 0.9, "contact_state": "S", "object_bbox": None, "object_confidence": None}]
    fv2 = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act, identity_sim_by_pid={},
        hand_object_records=no_object_records, object_detection_records=[],
        station_context=station_context, all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    assert fv2.features["distance_hand_to_object"].value is None


@pytest.mark.smoke
def test_worker_track_confidence_asymmetry_is_caller_driven():
    """The module never guesses this value — callers pass their own best
    real signal (live: presence-only 1.0; offline: real YOLO conf)."""
    station_context, act, hor, odr = _worker_17_scenario()
    fv_live = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act, identity_sim_by_pid={},
        hand_object_records=hor, object_detection_records=odr,
        station_context=station_context, all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    fv_offline = compute_feature_vector(
        worker_track_id=17, camera_id="job-1", act=act, identity_sim_by_pid={},
        hand_object_records=hor, object_detection_records=odr,
        station_context=station_context, all_station_contexts=[station_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=0.88, worker_confidence_source="yolo_detection",
    )
    assert fv_live.features["worker_track_confidence"].value == 1.0
    assert fv_live.features["worker_track_confidence"].source == "presence"
    assert fv_offline.features["worker_track_confidence"].value == 0.88
    assert fv_offline.features["worker_track_confidence"].source == "yolo_detection"


@pytest.mark.smoke
def test_station_occupancy_counts_other_workers_at_same_station():
    station_context, act, hor, odr = _worker_17_scenario()
    other_worker_context = dict(station_context)
    other_worker_context["worker_track_id"] = 18

    fv = compute_feature_vector(
        worker_track_id=17, camera_id=0, act=act, identity_sim_by_pid={},
        hand_object_records=hor, object_detection_records=odr,
        station_context=station_context, all_station_contexts=[station_context, other_worker_context],
        hand_motion_tracker=HandMotionTracker(), now=10.0,
        worker_confidence=1.0, worker_confidence_source="presence",
    )
    assert fv.features["station_occupancy"].value == 1


# ── HandMotionTracker ────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_hand_motion_tracker_zero_on_first_sight_then_real_velocity():
    tracker = HandMotionTracker()
    v1 = tracker.update("h1", (0, 0, 10, 10), now=0.0)
    assert v1 == 0.0

    v2 = tracker.update("h1", (10, 0, 20, 10), now=1.0)  # moved 10px in 1s
    assert v2 == pytest.approx(10.0, abs=0.01)


# ── FeatureCache ─────────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_feature_cache_put_get_get_all():
    fv = FeatureVector(worker_track_id=17, camera_id=1, computed_at=10.0, features={})
    feature_cache.put(fv)
    assert feature_cache.get(1, 17) is fv
    assert fv in feature_cache.get_all()
    assert fv in feature_cache.get_all(camera_id=1)
    assert feature_cache.get_all(camera_id=2) == []


@pytest.mark.smoke
def test_feature_cache_prune_evicts_stale_keeps_fresh():
    stale = FeatureVector(worker_track_id=1, camera_id=1, computed_at=0.0, features={})
    fresh = FeatureVector(worker_track_id=2, camera_id=1, computed_at=19.0, features={})
    feature_cache.put(stale)
    feature_cache.put(fresh)

    evicted = feature_cache.prune(max_age_seconds=10.0, now=20.0)
    assert evicted == 1
    remaining = feature_cache.get_all()
    assert len(remaining) == 1
    assert remaining[0].worker_track_id == 2


@pytest.mark.smoke
def test_feature_cache_distinguishes_concurrent_offline_jobs():
    """The exact collision this cache's keying was designed to avoid: two
    jobs' same-numbered worker tracks must not overwrite each other."""
    fv_job_a = FeatureVector(worker_track_id=17, camera_id="job-a", computed_at=1.0, features={})
    fv_job_b = FeatureVector(worker_track_id=17, camera_id="job-b", computed_at=1.0, features={})
    feature_cache.put(fv_job_a)
    feature_cache.put(fv_job_b)
    assert feature_cache.get("job-a", 17) is fv_job_a
    assert feature_cache.get("job-b", 17) is fv_job_b
