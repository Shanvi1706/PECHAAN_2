"""
Phase 4 tests — WORKING/IDLE/WAITING classification
(interaction_tracker.classify_work_zone_state, and the debounce/grace
behavior built from it via a real InteractionTracker + FactoryStateSmoother
pair, mirroring how camera_service.py/pipeline.py actually wire them).
"""
import pytest

from backend.services.interaction_tracker import (
    InteractionTracker,
    classify_work_zone_state,
    WORK_ZONE_WORKING,
    WORK_ZONE_IDLE,
    WORK_ZONE_WAITING,
    WORK_ZONE_INTERACTION_GRACE_SECONDS,
)
from backend.services.factory_state_smoother import FactoryStateSmoother

_STATION = {"id": 1, "name": "CNC Machine #3", "relevant_prompts": ["wrench"]}


# ── classify_work_zone_state (pure function) ────────────────────────────────

@pytest.mark.smoke
def test_not_in_station_is_waiting_regardless_of_interaction():
    assert classify_work_zone_state(
        in_station=False, is_interacting=True, last_active_ts=0.0, now=0.0,
    ) == WORK_ZONE_WAITING


@pytest.mark.smoke
def test_in_station_currently_interacting_is_working():
    assert classify_work_zone_state(
        in_station=True, is_interacting=True, last_active_ts=10.0, now=10.0,
    ) == WORK_ZONE_WORKING


@pytest.mark.smoke
def test_in_station_no_interaction_ever_is_idle():
    assert classify_work_zone_state(
        in_station=True, is_interacting=False, last_active_ts=None, now=10.0,
    ) == WORK_ZONE_IDLE


@pytest.mark.smoke
def test_in_station_within_grace_period_after_interaction_is_still_working():
    assert classify_work_zone_state(
        in_station=True, is_interacting=False, last_active_ts=100.0,
        now=100.0 + WORK_ZONE_INTERACTION_GRACE_SECONDS - 1,
    ) == WORK_ZONE_WORKING


@pytest.mark.smoke
def test_in_station_past_grace_period_after_interaction_is_idle():
    assert classify_work_zone_state(
        in_station=True, is_interacting=False, last_active_ts=100.0,
        now=100.0 + WORK_ZONE_INTERACTION_GRACE_SECONDS + 1,
    ) == WORK_ZONE_IDLE


@pytest.mark.smoke
def test_grace_period_boundary_is_inclusive():
    """Exactly at the grace boundary still counts as WORKING (<=, not <) —
    an explicit boundary case since off-by-one here would silently flip a
    worker to IDLE one tick earlier than intended."""
    assert classify_work_zone_state(
        in_station=True, is_interacting=False, last_active_ts=100.0,
        now=100.0 + WORK_ZONE_INTERACTION_GRACE_SECONDS,
    ) == WORK_ZONE_WORKING


# ── End-to-end through a real InteractionTracker + FactoryStateSmoother ────

@pytest.mark.smoke
def test_full_pipeline_working_then_grace_then_idle_then_waiting():
    """Drives a synthetic worker through in-zone-interacting ->
    in-zone-idle (after grace expires) -> left-zone, confirming the
    persisted-shape closed_interval boundaries are correct at each
    transition. Uses a smoother with a short min_segment_seconds so the
    test doesn't need to wait through the real 3s default."""
    tracker = InteractionTracker(source="test")
    smoother = FactoryStateSmoother(min_segment_seconds=1.0)
    tid = 42

    def tick(now, station, matched_tools):
        tracker.update(tid, station, matched_tools, now, camera_id=0)
        raw = classify_work_zone_state(
            in_station=station is not None,
            is_interacting=tracker.is_interacting(tid),
            last_active_ts=tracker.last_active_ts(tid),
            now=now,
        )
        return smoother.update(tid, raw, 1.0, now)

    # t=0: first reading, in-zone + interacting -> confirmed WORKING immediately (initial reading).
    r = tick(0.0, _STATION, {"wrench"})
    assert r["state"] == WORK_ZONE_WORKING

    # t=5: interaction stops, but still within the 15s grace -> stays WORKING.
    r = tick(5.0, _STATION, set())
    assert r["state"] == WORK_ZONE_WORKING
    assert r["closed_interval"] is None

    # t=25: well past the grace period -> raw state is IDLE; needs
    # min_segment_seconds (1.0 here) of continuous IDLE candidacy to confirm.
    r = tick(25.0, _STATION, set())
    assert r["closed_interval"] is None  # candidate just reset, not confirmed yet
    r = tick(26.5, _STATION, set())
    assert r["state"] == WORK_ZONE_IDLE
    assert r["closed_interval"]["state"] == WORK_ZONE_WORKING  # the interval that just ended

    # t=40: worker leaves the zone entirely -> WAITING (again needs the
    # debounce window to confirm).
    tick(40.0, None, set())
    r = tick(41.5, None, set())
    assert r["state"] == WORK_ZONE_WAITING
    assert r["closed_interval"]["state"] == WORK_ZONE_IDLE


@pytest.mark.smoke
def test_full_pipeline_never_reports_working_without_a_matching_tool():
    """Explicit negative case at the integration level, not just the pure
    function: a worker who stands in a zone but whose only nearby
    detection never matches the zone's relevant_prompts must never be
    reported WORKING."""
    tracker = InteractionTracker(source="test")
    smoother = FactoryStateSmoother(min_segment_seconds=1.0)
    tid = 7

    # "hammer" is not in _STATION's relevant_prompts (["wrench"]) — the
    # caller (camera_service.py/pipeline.py) is responsible for the
    # intersection; simulate that here by passing an empty matched set,
    # exactly what the real cycle would compute for a non-matching tool.
    r = None
    for t in (0.0, 1.5, 3.0):
        tracker.update(tid, _STATION, set(), t, camera_id=0)  # no matched tools
        raw = classify_work_zone_state(
            in_station=True,
            is_interacting=tracker.is_interacting(tid),
            last_active_ts=tracker.last_active_ts(tid),
            now=t,
        )
        r = smoother.update(tid, raw, 1.0, t)
    assert r["state"] == WORK_ZONE_IDLE
