"""
Phase 3 tests — machine-zone tool interaction flagging
(interaction_tracker.py).

Mirrors test_level5_contact_events.py-equivalent conventions for
ContactEventTracker: unit tests for open/close semantics against the
in-memory tracker directly, plus one end-to-end integration test (in
tests/test_level14_backend_integration.py) proving the full API -> DB ->
cache -> detection path.
"""
import pytest

from backend.services.interaction_tracker import InteractionTracker

_STATION_A = {"id": 1, "name": "CNC Machine #3", "relevant_prompts": ["wrench"]}
_STATION_B = {"id": 2, "name": "Drill Press", "relevant_prompts": ["screwdriver"]}


@pytest.mark.smoke
def test_no_interaction_when_no_station():
    """Worker not in any station never opens an interaction, even with a
    matching tool detected nearby (station=None short-circuits it)."""
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=None, matched_tool_labels={"wrench"}, now=0.0)
    assert t.is_interacting(1) is False
    assert t.pop_undrained() == []


@pytest.mark.smoke
def test_no_interaction_when_in_station_but_no_matching_tool():
    """Explicit negative case: in a zone, but no relevant tool detected
    nearby — must NOT fire, per the original spec's own instruction not
    to just assume the positive case proves the logic."""
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels=set(), now=0.0)
    assert t.is_interacting(1) is False
    assert t.pop_undrained() == []


@pytest.mark.smoke
def test_interaction_opens_when_in_station_with_matching_tool():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=10.0)
    assert t.is_interacting(1) is True
    assert t.active_tool_labels(1) == ["wrench"]
    # Still open — nothing drained yet.
    assert t.pop_undrained() == []


@pytest.mark.smoke
def test_interaction_closes_and_drains_when_tool_disappears():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=10.0)
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels=set(), now=15.0)
    assert t.is_interacting(1) is False

    events = t.pop_undrained()
    assert len(events) == 1
    ev = events[0]
    assert ev.station_id == 1
    assert ev.station_name == "CNC Machine #3"
    assert ev.tool_labels == ["wrench"]
    assert ev.start_ts == 10.0
    assert ev.end_ts == 15.0
    assert ev.duration == 5.0


@pytest.mark.smoke
def test_interaction_closes_when_worker_leaves_station():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=10.0)
    t.update(worker_track_id=1, station=None, matched_tool_labels=set(), now=20.0)
    events = t.pop_undrained()
    assert len(events) == 1
    assert events[0].duration == 10.0
    assert t.is_interacting(1) is False


@pytest.mark.smoke
def test_switching_station_mid_interaction_closes_old_and_opens_new():
    """A worker who walks from Station A straight into Station B with a
    matching tool at each should get two separate, correctly-bounded
    intervals — not one interval silently relabeled."""
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=0.0)
    t.update(worker_track_id=1, station=_STATION_B, matched_tool_labels={"screwdriver"}, now=8.0)

    closed = t.pop_undrained()
    assert len(closed) == 1
    assert closed[0].station_id == 1
    assert closed[0].tool_labels == ["wrench"]
    assert closed[0].duration == 8.0

    assert t.is_interacting(1) is True
    assert t.active_tool_labels(1) == ["screwdriver"]


@pytest.mark.smoke
def test_multiple_tools_accumulate_on_the_same_open_interval():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=0.0)
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"hammer"}, now=5.0)
    t.update(worker_track_id=1, station=None, matched_tool_labels=set(), now=10.0)

    events = t.pop_undrained()
    assert len(events) == 1
    assert events[0].tool_labels == ["hammer", "wrench"]  # sorted


@pytest.mark.smoke
def test_pop_undrained_only_returns_new_events():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=0.0)
    t.update(worker_track_id=1, station=None, matched_tool_labels=set(), now=5.0)
    first = t.pop_undrained()
    assert len(first) == 1
    assert t.pop_undrained() == []  # already drained, nothing new


@pytest.mark.smoke
def test_finalize_force_closes_open_intervals():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=0.0)
    finalized = t.finalize(final_ts=30.0)
    assert len(finalized) == 1
    assert finalized[0]["duration"] == 30.0
    assert t.is_interacting(1) is False


@pytest.mark.smoke
def test_person_identity_captured_and_refreshed():
    t = InteractionTracker(source="test")
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=0.0,
             person_id=None, person_name=None)
    # A face match arrives a tick later — identity should refresh in place,
    # same reasoning ContactEventTracker.record() already applies.
    t.update(worker_track_id=1, station=_STATION_A, matched_tool_labels={"wrench"}, now=1.0,
             person_id=42, person_name="Kinshuk")
    t.update(worker_track_id=1, station=None, matched_tool_labels=set(), now=2.0)
    events = t.pop_undrained()
    assert events[0].person_id == 42
    assert events[0].person_name == "Kinshuk"
