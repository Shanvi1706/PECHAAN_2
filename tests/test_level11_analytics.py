"""
LEVEL 11 tests — analytics & productivity layer.

See LEVEL11_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers factory_analytics.py's pure metric functions (hand-built interval/
visit/event lists, mirroring test_level9/test_level10's own style), the
additive FactoryStateSmoother.closed_interval field, and the additive
StationDwellTracker.pop_closed_visits().
"""
import pytest

from backend.services.factory_state_engine import ABSENT, IDLE, NECESSARY_NVA, UNKNOWN, VALUE_ADDED, WAITING
from backend.services.factory_state_smoother import FactoryStateSmoother
from backend.services.station_context import StationDwellTracker
from backend.services.factory_analytics import (
    compute_activity_time_breakdown,
    compute_analytics_snapshot,
    compute_bottleneck_candidates,
    compute_cycle_duration,
    compute_interaction_counts,
    compute_object_interaction_duration,
    compute_station_utilization,
    compute_worker_activity_distribution,
)


# ── FactoryStateSmoother.closed_interval (additive) ─────────────────────────


@pytest.mark.smoke
def test_closed_interval_is_none_on_first_observation_and_while_stable():
    s = FactoryStateSmoother()
    r1 = s.update(17, IDLE, 0.9, now=0.0)
    assert r1["closed_interval"] is None

    r2 = s.update(17, IDLE, 0.9, now=1.0)
    assert r2["closed_interval"] is None


@pytest.mark.smoke
def test_closed_interval_populated_on_confirmed_transition():
    s = FactoryStateSmoother(min_segment_seconds=3.0)
    s.update(17, IDLE, 0.9, now=0.0)
    s.update(17, WAITING, 0.9, now=1.0)  # candidate starts

    r = s.update(17, WAITING, 0.9, now=4.5)  # confirms
    closed = r["closed_interval"]
    assert closed["worker_track_id"] == 17
    assert closed["state"] == IDLE
    assert closed["start_ts"] == 0.0
    assert closed["end_ts"] == 1.0
    assert closed["duration"] == pytest.approx(1.0)


@pytest.mark.smoke
def test_closed_interval_populated_on_absent_and_unknown_degrade():
    s_absent = FactoryStateSmoother()
    s_absent.update(17, VALUE_ADDED, 0.9, now=0.0)
    r = s_absent.update(17, ABSENT, 1.0, now=2.0)
    assert r["closed_interval"]["state"] == VALUE_ADDED
    assert r["closed_interval"]["end_ts"] == 2.0

    s_unknown = FactoryStateSmoother(unknown_grace_seconds=5.0)
    s_unknown.update(17, VALUE_ADDED, 0.9, now=0.0)
    s_unknown.update(17, UNKNOWN, 0.9, now=1.0)
    r2 = s_unknown.update(17, UNKNOWN, 0.9, now=6.5)
    assert r2["closed_interval"]["state"] == VALUE_ADDED
    assert r2["closed_interval"]["end_ts"] == 1.0  # backdated to when UNKNOWN actually started


# ── StationDwellTracker.pop_closed_visits (additive) ────────────────────────


@pytest.mark.smoke
def test_pop_closed_visits_empty_until_station_changes_then_drains():
    tracker = StationDwellTracker()
    tracker.update(17, station_id=1, now=0.0)
    assert tracker.pop_closed_visits() == []

    tracker.update(17, station_id=1, now=5.0)  # still at station 1
    assert tracker.pop_closed_visits() == []

    tracker.update(17, station_id=2, now=10.0)  # switches — visit to station 1 closes
    visits = tracker.pop_closed_visits()
    assert len(visits) == 1
    assert visits[0] == {
        "worker_track_id": 17, "station_id": 1, "start_ts": 0.0, "end_ts": 10.0, "duration": 10.0,
    }
    assert tracker.pop_closed_visits() == []  # drained


@pytest.mark.smoke
def test_update_return_value_and_signature_unchanged():
    """Non-breaking check: update() still returns a plain float dwell,
    same as before this level's additive change."""
    tracker = StationDwellTracker()
    dwell = tracker.update(17, station_id=1, now=0.0)
    assert isinstance(dwell, float)
    assert dwell == 0.0


# ── factory_analytics pure functions ────────────────────────────────────────


def _iv(worker_track_id, state, duration, station_id=None):
    return {"worker_track_id": worker_track_id, "state": state, "duration": duration, "station_id": station_id}


@pytest.mark.smoke
def test_activity_time_breakdown_sums_duration_by_state():
    intervals = [_iv(17, VALUE_ADDED, 10.0), _iv(17, WAITING, 5.0), _iv(18, VALUE_ADDED, 3.0), _iv(18, IDLE, 2.0)]
    result = compute_activity_time_breakdown(intervals)
    assert result["value_added_time"] == 13.0
    assert result["waiting_time"] == 5.0
    assert result["idle_time"] == 2.0
    assert result["necessary_nva_time"] == 0.0
    assert result["total_time"] == 20.0


@pytest.mark.smoke
def test_worker_activity_distribution_groups_by_worker():
    intervals = [_iv(17, VALUE_ADDED, 10.0), _iv(18, IDLE, 4.0)]
    dist = compute_worker_activity_distribution(intervals)
    assert dist[17]["value_added_time"] == 10.0
    assert dist[17]["total_time"] == 10.0
    assert dist[18]["idle_time"] == 4.0


@pytest.mark.smoke
def test_station_utilization_sums_visit_durations_per_station():
    visits = [
        {"worker_track_id": 17, "station_id": 1, "duration": 30.0},
        {"worker_track_id": 18, "station_id": 1, "duration": 20.0},
        {"worker_track_id": 19, "station_id": 2, "duration": 5.0},
    ]
    result = compute_station_utilization(visits)
    assert result[1] == 50.0
    assert result[2] == 5.0


@pytest.mark.smoke
def test_cycle_duration_only_counts_value_added_with_station_id():
    intervals = [
        _iv(17, VALUE_ADDED, 20.0, station_id=1),
        _iv(17, VALUE_ADDED, 30.0, station_id=1),
        _iv(17, VALUE_ADDED, 15.0, station_id=None),  # no station — excluded
        _iv(17, WAITING, 100.0, station_id=1),  # wrong state — excluded
    ]
    result = compute_cycle_duration(intervals)
    assert result[1]["count"] == 2
    assert result[1]["avg_seconds"] == 25.0
    assert result[1]["median_seconds"] == 25.0


@pytest.mark.smoke
def test_bottleneck_candidates_ranks_stations_by_waiting_time_descending():
    intervals = [
        _iv(17, WAITING, 100.0, station_id=1),
        _iv(18, WAITING, 20.0, station_id=2),
        _iv(19, VALUE_ADDED, 500.0, station_id=1),  # not WAITING — excluded
    ]
    result = compute_bottleneck_candidates(intervals, top_n=5)
    assert result[0] == {"station_id": 1, "waiting_seconds": 100.0}
    assert result[1] == {"station_id": 2, "waiting_seconds": 20.0}


@pytest.mark.smoke
def test_interaction_counts_groups_by_event_type():
    events = [
        {"event_type": "OBJECT_INTERACTION", "duration": 5.0},
        {"event_type": "OBJECT_INTERACTION", "duration": 3.0},
        {"event_type": "CONTACT_ENDED", "duration": 1.0},
    ]
    counts = compute_interaction_counts(events)
    assert counts["OBJECT_INTERACTION"] == 2
    assert counts["CONTACT_ENDED"] == 1


@pytest.mark.smoke
def test_object_interaction_duration_only_counts_object_interaction_events():
    events = [
        {"event_type": "OBJECT_INTERACTION", "duration": 5.0},
        {"event_type": "OBJECT_INTERACTION", "duration": 3.0},
        {"event_type": "CONTACT_ENDED", "duration": 100.0},  # not an object interaction — excluded
    ]
    result = compute_object_interaction_duration(events)
    assert result["count"] == 2
    assert result["total_seconds"] == 8.0
    assert result["avg_seconds"] == 4.0


@pytest.mark.smoke
def test_object_interaction_duration_handles_empty_input():
    assert compute_object_interaction_duration([]) == {"count": 0, "total_seconds": 0.0, "avg_seconds": 0.0}


@pytest.mark.smoke
def test_analytics_snapshot_composes_every_metric():
    intervals = [_iv(17, VALUE_ADDED, 10.0, station_id=1), _iv(17, WAITING, 5.0, station_id=1)]
    visits = [{"worker_track_id": 17, "station_id": 1, "duration": 15.0}]
    events = [{"event_type": "OBJECT_INTERACTION", "duration": 2.0}]

    snapshot = compute_analytics_snapshot(intervals, visits, events, now=100.0)
    assert snapshot["computed_at"] == 100.0
    assert snapshot["activity_time_breakdown"]["value_added_time"] == 10.0
    assert snapshot["worker_activity_distribution"][17]["waiting_time"] == 5.0
    assert snapshot["station_utilization"][1] == 15.0
    assert snapshot["cycle_duration"][1]["count"] == 1
    assert snapshot["bottleneck_candidates"][0]["station_id"] == 1
    assert snapshot["interaction_counts"]["OBJECT_INTERACTION"] == 1
    assert snapshot["object_interaction_duration"]["total_seconds"] == 2.0
