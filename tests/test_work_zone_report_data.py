"""
Phase 5 tests — backend/services/work_zone_report_data.py's per-person
aggregation over WorkZoneStateIntervalRecord (Phase 4) and
InteractionEventRecord (Phase 3), consumed by both reports.py and
activity.py's report/export endpoints.
"""
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.models import InteractionEventRecord, WorkZoneStateIntervalRecord
from backend.services.work_zone_report_data import (
    get_work_zone_summary_by_person,
    get_current_work_zone_state_by_person,
    build_work_zone_summary_sentence,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def _state_row(person_id, state, start_ts, end_ts, worker_track_id=1):
    return WorkZoneStateIntervalRecord(
        worker_track_id=worker_track_id, camera_id=0, person_id=person_id,
        person_name="Test Worker", state=state, station_id=1,
        start_ts=start_ts, end_ts=end_ts, duration=end_ts - start_ts,
    )


def _interaction_row(person_id, start_ts, end_ts, tool_labels, worker_track_id=1):
    return InteractionEventRecord(
        event_id=f"evt-{start_ts}", camera_id=0, worker_track_id=worker_track_id,
        person_id=person_id, person_name="Test Worker", station_id=1, station_name="Station 1",
        tool_labels_json=json.dumps(tool_labels), start_ts=start_ts, end_ts=end_ts,
        duration=end_ts - start_ts, source="test",
    )


@pytest.mark.smoke
def test_summary_totals_and_tool_labels(db_session):
    db_session.add_all([
        _state_row(1, "WORKING", 0, 60),
        _state_row(1, "IDLE", 60, 120),
        _state_row(1, "WAITING", 120, 150),
        _interaction_row(1, 0, 30, ["wrench"]),
        _interaction_row(1, 30, 60, ["screwdriver", "wrench"]),
    ])
    db_session.commit()

    result = get_work_zone_summary_by_person(db_session, [1], 0, 200)
    assert result[1]["working_seconds"] == 60.0
    assert result[1]["idle_seconds"] == 60.0
    assert result[1]["waiting_seconds"] == 30.0
    assert result[1]["tool_labels"] == ["screwdriver", "wrench"]
    assert result[1]["interaction_count"] == 2


@pytest.mark.smoke
def test_missing_person_id_is_absent_not_error(db_session):
    result = get_work_zone_summary_by_person(db_session, [999], 0, 100)
    assert result == {}


@pytest.mark.smoke
def test_extended_idle_flag_threshold_boundary(db_session):
    db_session.add(_state_row(1, "IDLE", 0, 299))
    db_session.add(_state_row(2, "IDLE", 0, 300))
    db_session.add(_state_row(3, "IDLE", 0, 301))
    db_session.commit()

    result = get_work_zone_summary_by_person(db_session, [1, 2, 3], 0, 1000)
    assert "Extended Idle" not in result[1]["flags"]  # 299s: just under
    assert "Extended Idle" in result[2]["flags"]      # 300s: exactly at threshold, inclusive
    assert "Extended Idle" in result[3]["flags"]       # 301s: over


@pytest.mark.smoke
def test_no_interaction_flag_requires_zone_presence(db_session):
    # Person 1: in a zone (working+idle > 0) but never interacted.
    db_session.add(_state_row(1, "IDLE", 0, 60))
    # Person 2: never in a zone at all (waiting only) — should NOT get
    # "No Interaction" since there was no presence to fail to act on.
    db_session.add(_state_row(2, "WAITING", 0, 60))
    db_session.commit()

    result = get_work_zone_summary_by_person(db_session, [1, 2], 0, 1000)
    assert "No Interaction" in result[1]["flags"]
    assert "No Interaction" not in result[2]["flags"]


@pytest.mark.smoke
def test_a_person_can_have_both_flags_or_neither(db_session):
    # Person 1: long idle AND no interaction -> both flags.
    db_session.add(_state_row(1, "IDLE", 0, 600))
    # Person 2: working with an interaction, short idle -> neither flag.
    db_session.add(_state_row(2, "WORKING", 0, 60))
    db_session.add(_interaction_row(2, 0, 60, ["wrench"]))
    db_session.commit()

    result = get_work_zone_summary_by_person(db_session, [1, 2], 0, 1000)
    assert set(result[1]["flags"]) == {"Extended Idle", "No Interaction"}
    assert result[2]["flags"] == []


@pytest.mark.smoke
def test_current_state_returns_most_recent_per_person(db_session):
    db_session.add_all([
        _state_row(1, "WORKING", 0, 60),
        _state_row(1, "IDLE", 60, 180),  # most recent for person 1
        _state_row(2, "WAITING", 0, 30),
    ])
    db_session.commit()

    result = get_current_work_zone_state_by_person(db_session, [1, 2])
    assert result[1] == "IDLE"
    assert result[2] == "WAITING"


@pytest.mark.smoke
def test_current_state_absent_for_untracked_person(db_session):
    result = get_current_work_zone_state_by_person(db_session, [42])
    assert 42 not in result


@pytest.mark.smoke
def test_summary_sentence_with_shift_seconds():
    sentence = build_work_zone_summary_sentence(
        working_seconds=6 * 3600 + 20 * 60, tracked_seconds=7 * 3600,
        tool_labels=["wrench", "screwdriver"], idle_seconds=40 * 60,
        flags=[], shift_seconds=8 * 3600,
    )
    assert sentence == "Worked 6h 20m of 8h shift using wrench, screwdriver; 40m idle in machine zones; no flags."


@pytest.mark.smoke
def test_summary_sentence_without_shift_seconds_falls_back_to_tracked():
    sentence = build_work_zone_summary_sentence(
        working_seconds=6 * 3600 + 20 * 60, tracked_seconds=7 * 3600,
        tool_labels=["wrench"], idle_seconds=0, flags=["Extended Idle"],
    )
    assert sentence == "Worked 6h 20m of 7h tracked using wrench; Extended Idle."


@pytest.mark.smoke
def test_summary_sentence_no_tools_no_idle_no_flags():
    sentence = build_work_zone_summary_sentence(
        working_seconds=3600, tracked_seconds=3600,
        tool_labels=[], idle_seconds=0, flags=[],
    )
    assert sentence == "Worked 1h of 1h tracked; no flags."
