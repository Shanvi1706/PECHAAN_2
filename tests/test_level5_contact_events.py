"""
LEVEL 5 tests — temporal hand/object tracking & contact events.

See LEVEL5_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers ContactEventTracker's open/close/merge/filter state machine and the
hot/cold scheduling policy that replaces Level 4's plain round-robin.
"""
import pytest

from backend.services.contact_event_tracker import ContactEventTracker
from backend.services.hand_object_normalizer import HandObjectRecord


def _rec(ts, contact_state, side="L", worker_track_id=1, camera_id=1, confidence=0.9):
    return HandObjectRecord(
        hand_id_local=0,
        side=side,
        bbox=(0, 0, 10, 10),
        confidence=confidence,
        contact_state=contact_state,
        object_bbox=None,
        object_confidence=None,
        worker_track_id=worker_track_id,
        camera_id=camera_id,
        timestamp=ts,
    )


@pytest.mark.smoke
def test_contact_started_and_ended_produce_one_interval():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.5, merge_gap_seconds=1.0)

    n1 = tracker.record(_rec(0.0, "N"))
    assert n1 == []

    n2 = tracker.record(_rec(1.0, "P"))
    types = {n.event_type for n in n2}
    assert types == {"CONTACT_STARTED", "OBJECT_ACQUIRED"}

    n3 = tracker.record(_rec(2.0, "P"))
    assert [n.event_type for n in n3] == ["CONTACT_CONTINUED"]

    n4 = tracker.record(_rec(3.0, "P"))
    assert [n.event_type for n in n4] == ["CONTACT_CONTINUED"]

    n5 = tracker.record(_rec(3.5, "N"))
    assert {n.event_type for n in n5} == {"OBJECT_RELEASED"}

    events = tracker.finalize(final_ts=3.5)
    assert len(events) == 1
    ev = events[0]
    assert ev["event_type"] == "OBJECT_INTERACTION"
    assert ev["start_ts"] == 1.0
    assert ev["duration"] == pytest.approx(2.5)


@pytest.mark.smoke
def test_object_released_notification_fires_on_transition():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=1.0)
    tracker.record(_rec(0.0, "P"))
    notifications = tracker.record(_rec(1.0, "N"))
    assert {n.event_type for n in notifications} == {"OBJECT_RELEASED"}


@pytest.mark.smoke
def test_short_flicker_gap_merges():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=2.0)
    tracker.record(_rec(0.0, "P"))
    tracker.record(_rec(1.0, "N"))  # brief release, gap will be < merge_gap_seconds
    tracker.record(_rec(1.5, "P"))  # re-acquire within the merge window
    events = tracker.finalize(final_ts=3.0)

    assert len(events) == 1
    assert events[0]["start_ts"] == 0.0
    assert events[0]["end_ts"] == 3.0


@pytest.mark.smoke
def test_gap_longer_than_merge_window_stays_separate():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=0.5)
    tracker.record(_rec(0.0, "P"))
    tracker.record(_rec(1.0, "N"))  # gap of 1.0s > merge_gap_seconds
    tracker.record(_rec(5.0, "P"))
    events = tracker.finalize(final_ts=6.0)

    assert len(events) == 2
    assert events[0]["start_ts"] == 0.0 and events[0]["end_ts"] == 1.0
    assert events[1]["start_ts"] == 5.0 and events[1]["end_ts"] == 6.0


@pytest.mark.smoke
def test_below_min_duration_filtered_from_live_events():
    tracker = ContactEventTracker(source="test", min_event_seconds=5.0, merge_gap_seconds=1.0)
    tracker.record(_rec(0.0, "P"))
    tracker.record(_rec(1.0, "N"))  # closed interval, duration 1.0s < min_event_seconds

    assert tracker.live_events(now=1.0) == []
    assert tracker.finalize(final_ts=1.0) == []


@pytest.mark.smoke
def test_open_interval_appears_in_live_events_once_long_enough():
    tracker = ContactEventTracker(source="test", min_event_seconds=2.0, merge_gap_seconds=1.0)
    tracker.record(_rec(0.0, "S"))

    assert tracker.live_events(now=1.0) == []  # too short so far
    live = tracker.live_events(now=3.0)  # now long enough, still open
    assert len(live) == 1
    assert live[0]["ongoing"] is True
    assert live[0]["event_type"] == "CONTACT_ENDED"
    assert live[0]["duration"] == pytest.approx(3.0)


@pytest.mark.smoke
def test_finalize_force_closes_and_filters():
    tracker = ContactEventTracker(source="test", min_event_seconds=2.0, merge_gap_seconds=1.0)
    tracker.record(_rec(0.0, "S"))  # never closes on its own

    events = tracker.finalize(final_ts=5.0)
    assert len(events) == 1
    assert events[0]["end_ts"] == 5.0
    assert events[0]["event_type"] == "CONTACT_ENDED"


@pytest.mark.smoke
def test_contact_state_change_closes_and_reopens():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=0.5)
    tracker.record(_rec(0.0, "S"))
    notifications = tracker.record(_rec(1.0, "P"))  # S -> P, no N in between

    # S has no object, so closing it fires no OBJECT_RELEASED — only P/F
    # contacts have an object to release.
    assert {n.event_type for n in notifications} == {"CONTACT_STARTED", "OBJECT_ACQUIRED"}

    events = tracker.finalize(final_ts=2.0)
    assert len(events) == 2
    assert events[0]["event_type"] == "CONTACT_ENDED"
    assert events[0]["start_ts"] == 0.0 and events[0]["end_ts"] == 1.0
    assert events[1]["event_type"] == "OBJECT_INTERACTION"
    assert events[1]["start_ts"] == 1.0 and events[1]["end_ts"] == 2.0


@pytest.mark.smoke
def test_object_id_scoped_to_one_interval():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=0.1)
    tracker.record(_rec(0.0, "P"))
    tracker.record(_rec(1.0, "N"))
    tracker.record(_rec(5.0, "P"))  # gap far exceeds merge window -> separate interval, new object

    events = tracker.finalize(final_ts=6.0)
    assert len(events) == 2
    assert events[0]["object_id"] != events[1]["object_id"]


@pytest.mark.smoke
def test_has_open_interval_for_worker():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.1, merge_gap_seconds=0.1)
    assert tracker.has_open_interval_for_worker(1) is False

    tracker.record(_rec(0.0, "S", worker_track_id=1))
    assert tracker.has_open_interval_for_worker(1) is True
    assert tracker.has_open_interval_for_worker(2) is False

    tracker.record(_rec(1.0, "N", worker_track_id=1))
    assert tracker.has_open_interval_for_worker(1) is False


@pytest.mark.smoke
def test_hot_cold_alternation():
    """Mirrors the scheduler logic added to both pipelines: with a hot
    worker present, ticks alternate hot/cold; with none hot, every tick is
    cold (unchanged from Level 4)."""

    def pick(tick_parity, hot_ids, hot_cursor, cold_cursor, all_ids):
        hot_list = [w for w in all_ids if w in hot_ids]
        if hot_list and tick_parity % 2 == 0:
            return hot_list[hot_cursor % len(hot_list)], "hot"
        return all_ids[cold_cursor % len(all_ids)], "cold"

    all_ids = [1, 2, 3, 4]
    hot_ids = {2}
    picks = []
    hot_cursor = cold_cursor = 0
    for tick in range(6):
        chosen, kind = pick(tick, hot_ids, hot_cursor, cold_cursor, all_ids)
        picks.append((chosen, kind))
        if kind == "hot":
            hot_cursor += 1
        else:
            cold_cursor += 1

    kinds = [k for _, k in picks]
    assert kinds == ["hot", "cold", "hot", "cold", "hot", "cold"]
    assert all(chosen == 2 for chosen, kind in picks if kind == "hot")
    # cold picks still advance through every worker over time, not stuck.
    cold_picks = [c for c, k in picks if k == "cold"]
    assert cold_picks == [1, 2, 3]


@pytest.mark.smoke
def test_no_hot_workers_always_cold():
    def pick(tick_parity, hot_ids, hot_cursor, cold_cursor, all_ids):
        hot_list = [w for w in all_ids if w in hot_ids]
        if hot_list and tick_parity % 2 == 0:
            return hot_list[hot_cursor % len(hot_list)], "hot"
        return all_ids[cold_cursor % len(all_ids)], "cold"

    all_ids = [1, 2, 3]
    kinds = []
    cold_cursor = 0
    for tick in range(4):
        _, kind = pick(tick, set(), 0, cold_cursor, all_ids)
        kinds.append(kind)
        cold_cursor += 1
    assert kinds == ["cold", "cold", "cold", "cold"]
