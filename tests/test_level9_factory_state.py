"""
LEVEL 9 tests — factory activity state engine.

See LEVEL9_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers classify()'s priority-ordered rule chain, its evidence/confidence
shape, and FactoryStateTracker's interval-boundary bookkeeping. Builds
FeatureVectors by hand (mirrors test_level8_feature_fusion.py's own
Feature/FeatureVector wrapper tests) so each rule can be exercised in
isolation, plus one full continuity check against the Levels 7/8
"Worker 17" scenario.
"""
import pytest

from backend.services.feature_fusion import (
    Feature, FeatureVector, HandMotionTracker, compute_feature_vector,
)
from backend.services.station_context import StationDwellTracker, compute_worker_station_context
from backend.services.factory_state_engine import (
    ABSENT, IDLE, NECESSARY_NVA, UNKNOWN, VALUE_ADDED, WAITING,
    FactoryStateTracker, classify,
)


def _fv(**overrides) -> FeatureVector:
    """A FeatureVector with sane 'nobody is doing anything notable'
    defaults, so each test only needs to override the fields its rule
    actually cares about."""
    defaults = {
        "person_presence": (True, 1.0, "activity_classifier"),
        "station_occupancy": (None, 0.0, "station_context"),
        "pose_state": (None, 0.7, "activity_classifier"),
        "body_motion": (0.0, 0.7, "activity_classifier"),
        "hand_motion": (0.0, 0.0, "feature_fusion"),
        "hand_object_contact": (False, 0.0, "hand_object_normalizer"),
        "object_presence": (False, 0.0, "object_detection_normalizer"),
        "tool_presence": (False, 0.0, "object_detection_normalizer"),
        "workpiece_presence": (False, 0.0, "object_detection_normalizer"),
        "machine_state": (None, 0.0, "station_context"),
        "distance_to_station": (None, 0.0, "station_context"),
        "distance_hand_to_object": (None, 0.0, "feature_fusion"),
        "cycle_phase": (None, 0.0, "feature_fusion"),
        "worker_track_confidence": (1.0, 1.0, "presence"),
        "identity_confidence": (None, 0.0, "unavailable"),
    }
    defaults.update(overrides)
    features = {name: Feature(value=v, timestamp=10.0, confidence=c, source=s) for name, (v, c, s) in defaults.items()}
    return FeatureVector(worker_track_id=17, camera_id=0, computed_at=10.0, features=features)


# ── Individual rules, in priority order ─────────────────────────────────────


@pytest.mark.smoke
def test_absent_when_person_presence_false():
    fv = _fv(**{"person_presence": (False, 1.0, "activity_classifier")})
    result = classify(fv)
    assert result["state"] == ABSENT
    assert result["confidence"] == 1.0
    assert result["evidence"][0]["feature"] == "person_presence"


@pytest.mark.smoke
def test_value_added_on_hand_object_contact():
    fv = _fv(**{"hand_object_contact": (True, 0.8, "hand_object_normalizer")})
    result = classify(fv)
    assert result["state"] == VALUE_ADDED
    assert result["evidence"][0]["feature"] == "hand_object_contact"


@pytest.mark.smoke
def test_idle_when_lying_even_with_active_machine():
    """The rule-priority-ordering test: LYING (rule 3) must win over
    machine-active-at-station (rule 4) — lying down is never working,
    regardless of what the machine is doing."""
    fv = _fv(
        **{
            "pose_state": ("LYING", 0.7, "activity_classifier"),
            "distance_to_station": (0.0, 1.0, "station_context"),
            "machine_state": ("active", 1.0, "station_context"),
        }
    )
    result = classify(fv)
    assert result["state"] == IDLE
    assert result["evidence"][0]["feature"] == "pose_state"


@pytest.mark.smoke
def test_value_added_when_machine_active_at_station_no_contact():
    fv = _fv(
        **{
            "distance_to_station": (0.0, 1.0, "station_context"),
            "machine_state": ("active", 1.0, "station_context"),
        }
    )
    result = classify(fv)
    assert result["state"] == VALUE_ADDED
    feature_names = {e["feature"] for e in result["evidence"]}
    assert feature_names == {"distance_to_station", "machine_state"}


@pytest.mark.smoke
def test_necessary_nva_when_moving_at_station_without_contact_or_active_machine():
    fv = _fv(
        **{
            "distance_to_station": (0.0, 1.0, "station_context"),
            "machine_state": ("idle", 1.0, "station_context"),
            "body_motion": (0.5, 0.7, "activity_classifier"),
        }
    )
    result = classify(fv)
    assert result["state"] == NECESSARY_NVA


@pytest.mark.smoke
def test_necessary_nva_when_walking_posture_regardless_of_score():
    fv = _fv(**{"pose_state": ("WALKING", 0.7, "activity_classifier"), "body_motion": (0.0, 0.7, "activity_classifier")})
    result = classify(fv)
    assert result["state"] == NECESSARY_NVA
    assert result["evidence"][0]["feature"] == "pose_state"


@pytest.mark.smoke
def test_necessary_nva_when_moving_away_from_any_station():
    fv = _fv(**{"body_motion": (0.5, 0.7, "activity_classifier")})
    result = classify(fv)
    assert result["state"] == NECESSARY_NVA
    assert result["evidence"][0]["feature"] == "body_motion"


@pytest.mark.smoke
def test_waiting_when_at_station_machine_inactive_not_moving_no_contact():
    fv = _fv(
        **{
            "distance_to_station": (0.0, 1.0, "station_context"),
            "machine_state": ("idle", 1.0, "station_context"),
        }
    )
    result = classify(fv)
    assert result["state"] == WAITING


@pytest.mark.smoke
def test_idle_when_not_at_station_not_moving_no_contact():
    fv = _fv()
    result = classify(fv)
    assert result["state"] == IDLE


@pytest.mark.smoke
def test_unknown_when_body_motion_is_genuinely_none_not_zero():
    """A real 0.0 movement score at a station reports WAITING; a missing
    body_motion signal reports UNKNOWN — these must not be conflated."""
    fv_zero = _fv(**{"body_motion": (0.0, 0.7, "activity_classifier")})
    assert classify(fv_zero)["state"] == IDLE

    fv_none = _fv(**{"body_motion": (None, 0.7, "activity_classifier")})
    result = classify(fv_none)
    assert result["state"] == UNKNOWN
    assert result["confidence"] < 0.5


@pytest.mark.smoke
def test_unknown_preempts_waiting_when_motion_missing_at_station():
    fv = _fv(
        **{
            "distance_to_station": (0.0, 1.0, "station_context"),
            "machine_state": ("idle", 1.0, "station_context"),
            "body_motion": (None, 0.7, "activity_classifier"),
        }
    )
    assert classify(fv)["state"] == UNKNOWN


# ── Confidence scaling ───────────────────────────────────────────────────────


@pytest.mark.smoke
def test_value_added_confidence_scales_with_contact_feature_confidence():
    low = classify(_fv(**{"hand_object_contact": (True, 0.1, "hand_object_normalizer")}))
    high = classify(_fv(**{"hand_object_contact": (True, 0.9, "hand_object_normalizer")}))
    assert low["confidence"] < high["confidence"]


# ── FactoryStateTracker ──────────────────────────────────────────────────────


@pytest.mark.smoke
def test_tracker_marks_new_interval_on_first_observation_and_state_change():
    tracker = FactoryStateTracker()

    r1 = tracker.update(17, IDLE, now=0.0)
    assert r1["is_new_interval"] is True
    assert r1["duration_so_far"] == 0.0

    r2 = tracker.update(17, IDLE, now=5.0)
    assert r2["is_new_interval"] is False
    assert r2["duration_so_far"] == pytest.approx(5.0)

    r3 = tracker.update(17, WAITING, now=7.0)
    assert r3["is_new_interval"] is True
    assert r3["duration_so_far"] == 0.0
    assert r3["start_ts"] == 7.0


@pytest.mark.smoke
def test_tracker_keys_independently_per_worker():
    tracker = FactoryStateTracker()
    tracker.update(17, IDLE, now=0.0)
    r = tracker.update(18, WAITING, now=0.0)
    assert r["is_new_interval"] is True
    assert r["state"] == WAITING


# ── Full continuity check: the Levels 7/8 "Worker 17" scenario ─────────────


@pytest.mark.smoke
def test_worker_17_scenario_classifies_value_added():
    """Same fixture shape as test_level8_feature_fusion.py's own Worker 17
    scenario: at Station A, hand in contact with a workpiece, machine
    active — the literal Level 7 exit criterion, now fed through the full
    Level 8 -> Level 9 stack."""
    stations = [
        {
            "id": 1,
            "name": "Station A",
            "camera_id": 0,
            "polygon": [(0, 0), (200, 0), (200, 200), (0, 200)],
            "cycle_seconds": None,
            "machine": {"id": 1, "name": "Press #1", "state": "active", "source": "manual"},
        }
    ]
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

    result = classify(fv)
    assert result["state"] == VALUE_ADDED
    assert result["evidence"][0]["feature"] == "hand_object_contact"

    tracker = FactoryStateTracker()
    interval = tracker.update(17, result["state"], now=10.0)
    assert interval["is_new_interval"] is True
    assert interval["state"] == VALUE_ADDED
