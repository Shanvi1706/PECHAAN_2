"""
LEVEL 10 tests — temporal segmentation & smoothing.

See LEVEL10_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers FactoryStateSmoother's hysteresis/minimum-segment-duration,
confidence gating, UNKNOWN grace period, and the ABSENT immediate-
transition rule — each exercised in isolation with synthetic
worker_track_id/raw_state/raw_confidence ticks (mirrors how
test_level9_factory_state.py drives FactoryStateTracker directly).
"""
import pytest

from backend.services.factory_state_engine import ABSENT, IDLE, NECESSARY_NVA, UNKNOWN, VALUE_ADDED, WAITING
from backend.services.factory_state_smoother import FactoryStateSmoother


@pytest.mark.smoke
def test_first_observation_is_confirmed_immediately():
    s = FactoryStateSmoother()
    r = s.update(17, IDLE, 0.9, now=0.0)
    assert r["state"] == IDLE
    assert r["is_new_interval"] is True
    assert r["duration_so_far"] == 0.0


@pytest.mark.smoke
def test_brief_flicker_shorter_than_min_segment_does_not_confirm():
    """A single-tick blip to a different state, followed by a return to
    the original before min_segment_seconds elapses, must never surface
    as a reported transition — this is the literal 'no high-frequency
    flickering' exit criterion."""
    s = FactoryStateSmoother(min_segment_seconds=3.0)
    s.update(17, IDLE, 0.9, now=0.0)

    r1 = s.update(17, WAITING, 0.9, now=1.0)  # candidate starts
    assert r1["state"] == IDLE
    assert r1["is_new_interval"] is False

    r2 = s.update(17, IDLE, 0.9, now=1.5)  # flickers back before confirming
    assert r2["state"] == IDLE
    assert r2["is_new_interval"] is False

    r3 = s.update(17, WAITING, 0.9, now=2.0)  # new candidate, clock restarts
    assert r3["state"] == IDLE


@pytest.mark.smoke
def test_candidate_sustained_past_min_segment_confirms_and_backdates_start():
    s = FactoryStateSmoother(min_segment_seconds=3.0)
    s.update(17, IDLE, 0.9, now=0.0)
    s.update(17, WAITING, 0.9, now=1.0)  # candidate since 1.0
    s.update(17, WAITING, 0.9, now=3.0)  # still pending (2.0s so far)

    r = s.update(17, WAITING, 0.9, now=4.5)  # 3.5s since candidate started
    assert r["state"] == WAITING
    assert r["is_new_interval"] is True
    assert r["start_ts"] == 1.0  # backdated to when the candidate actually started
    assert r["duration_so_far"] == pytest.approx(3.5)


@pytest.mark.smoke
def test_low_confidence_reading_is_ignored_not_acted_on():
    s = FactoryStateSmoother(min_segment_seconds=3.0, min_confidence=0.35)
    s.update(17, IDLE, 0.9, now=0.0)
    s.update(17, WAITING, 0.9, now=1.0)  # real candidate starts

    r = s.update(17, WAITING, 0.1, now=2.0)  # too weak to count as evidence
    assert r["reason"] == "ignored:low_confidence"
    assert r["state"] == IDLE  # unaffected — neither confirmed nor reset

    r2 = s.update(17, WAITING, 0.9, now=4.5)  # candidate clock wasn't reset by the ignored tick
    assert r2["state"] == WAITING
    assert r2["is_new_interval"] is True


@pytest.mark.smoke
def test_unknown_within_grace_period_holds_last_confirmed_state():
    s = FactoryStateSmoother(unknown_grace_seconds=5.0)
    s.update(17, VALUE_ADDED, 0.9, now=0.0)

    r = s.update(17, UNKNOWN, 0.9, now=2.0)  # within grace
    assert r["state"] == VALUE_ADDED
    assert r["is_new_interval"] is False
    assert r["reason"] == "grace:unknown"
    assert r["raw_state"] == UNKNOWN  # raw signal still visible for debugging


@pytest.mark.smoke
def test_unknown_sustained_past_grace_degrades_and_backdates():
    s = FactoryStateSmoother(unknown_grace_seconds=5.0)
    s.update(17, VALUE_ADDED, 0.9, now=0.0)
    s.update(17, UNKNOWN, 0.9, now=1.0)  # unknown_since = 1.0

    r = s.update(17, UNKNOWN, 0.9, now=6.5)  # 5.5s of continuous UNKNOWN
    assert r["state"] == UNKNOWN
    assert r["is_new_interval"] is True
    assert r["start_ts"] == 1.0


@pytest.mark.smoke
def test_real_reading_resets_the_unknown_grace_clock():
    s = FactoryStateSmoother(unknown_grace_seconds=5.0)
    s.update(17, VALUE_ADDED, 0.9, now=0.0)
    s.update(17, UNKNOWN, 0.9, now=1.0)
    s.update(17, VALUE_ADDED, 0.9, now=2.0)  # real signal returns, resets the clock

    r = s.update(17, UNKNOWN, 0.9, now=3.0)  # only 1s into a NEW unknown grace window
    assert r["state"] == VALUE_ADDED
    assert r["reason"] == "grace:unknown"


@pytest.mark.smoke
def test_absent_is_immediate_regardless_of_pending_candidate():
    s = FactoryStateSmoother(min_segment_seconds=3.0)
    s.update(17, NECESSARY_NVA, 0.9, now=0.0)
    s.update(17, IDLE, 0.9, now=1.0)  # candidate pending, not yet confirmed

    r = s.update(17, ABSENT, 1.0, now=1.5)  # worker vanishes mid-candidate
    assert r["state"] == ABSENT
    assert r["is_new_interval"] is True
    assert r["reason"] == "immediate:absent"


@pytest.mark.smoke
def test_returning_from_absent_goes_through_normal_hysteresis():
    s = FactoryStateSmoother(min_segment_seconds=3.0)
    s.update(17, ABSENT, 1.0, now=0.0)

    r1 = s.update(17, IDLE, 0.9, now=1.0)  # worker reappears
    assert r1["state"] == ABSENT  # not yet confirmed — subject to normal hysteresis
    assert r1["is_new_interval"] is False

    r2 = s.update(17, IDLE, 0.9, now=4.5)  # sustained past min_segment_seconds
    assert r2["state"] == IDLE
    assert r2["is_new_interval"] is True


@pytest.mark.smoke
def test_independent_state_per_worker():
    s = FactoryStateSmoother()
    s.update(17, IDLE, 0.9, now=0.0)
    r = s.update(18, WAITING, 0.9, now=0.0)
    assert r["state"] == WAITING
    assert r["is_new_interval"] is True
