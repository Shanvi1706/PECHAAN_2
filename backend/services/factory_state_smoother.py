"""
Temporal segmentation & smoothing (LEVEL 10) — stabilizes Level 9's raw,
tick-by-tick factory-state signal into meaningful continuous intervals,
per the roadmap's own "start with deterministic smoothing/state machine"
guidance. The roadmap names an ML temporal model (MS-TCN++/ASFormer/a
later streaming segmentation model) as a *subsequent* step, not this
level's requirement — deliberately deferred (see LEVEL10_STATUS.md),
mirroring Level 1's own deferral of a `TemporalModel` adapter for the
identical reason: no consumer to wrap yet, and this level's exit
criterion ("no high-frequency flickering, meaningful continuous
intervals") is met by deterministic smoothing alone.

Purely additive: Level 9's raw live_factory_state/latest_factory_state
(one entry per worker per tick, straight from classify()) is left
untouched. This module adds a second, smoothed signal
(live_factory_state_smoothed/latest_factory_state_smoothed) on top of
it. Causal and tick-by-tick — no lookahead — so the identical algorithm
works for both the live camera stream and the offline frame loop.

Mechanisms, mapped onto the roadmap's own named list:
  - minimum segment duration / hysteresis: a candidate state must
    persist continuously for `min_segment_seconds` before it is
    confirmed and reported — a single flickering tick never changes
    the exposed state.
  - grace period / unknown state: a raw UNKNOWN reading doesn't
    immediately override a confirmed real state — the last confirmed
    state is held for up to `unknown_grace_seconds` (a missing-signal
    grace window) before actually degrading to UNKNOWN.
  - confidence thresholds: a raw reading below `min_confidence` is
    treated as "no valid evidence" — it neither confirms nor resets a
    candidate, it is simply skipped.
  - transition rules: ABSENT is trusted immediately, bypassing
    hysteresis — a worker leaving is a discrete, non-noisy signal (the
    same "no debounce for this one state" precedent as work_rule.py's
    unconditional LYING rule). Returning from ABSENT goes through the
    normal candidate/hysteresis path like any other transition.

LEVEL 11 additive note: update()'s result now also carries a
`closed_interval` key — None on every tick except the one where a
transition is actually confirmed, when it holds the interval that just
ended ({worker_track_id, state, start_ts, end_ts, duration}). This is
the only history of completed factory-state intervals anywhere in the
codebase (FactoryStateSmoother itself only ever tracks the *current*
one) — factory_analytics.py's activity-time/worker-distribution/cycle-
duration metrics are built by the caller accumulating these as they
appear, exactly like ContactEventTracker's own closed-interval capture.
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .factory_state_engine import ABSENT, UNKNOWN

MIN_SEGMENT_SECONDS = 3.0
UNKNOWN_GRACE_SECONDS = 5.0
MIN_CONFIDENCE = 0.35


@dataclass
class _SmoothState:
    confirmed: str
    confirmed_since: float
    candidate: Optional[str] = None
    candidate_since: Optional[float] = None
    unknown_since: Optional[float] = None


class FactoryStateSmoother:
    """Per-worker causal smoother over Level 9's raw classify() output.
    One instance per camera (live) / per job (offline) — mirrors every
    prior tracker's per-instance ownership (StationDwellTracker,
    FactoryStateTracker, ...) so state never leaks across cameras/jobs."""

    def __init__(
        self,
        min_segment_seconds: float = MIN_SEGMENT_SECONDS,
        unknown_grace_seconds: float = UNKNOWN_GRACE_SECONDS,
        min_confidence: float = MIN_CONFIDENCE,
    ):
        self._min_segment_seconds = min_segment_seconds
        self._unknown_grace_seconds = unknown_grace_seconds
        self._min_confidence = min_confidence
        self._state: Dict[Any, _SmoothState] = {}

    def update(self, worker_track_id, raw_state: str, raw_confidence: float, now: float) -> dict:
        st = self._state.get(worker_track_id)

        if st is None:
            st = _SmoothState(confirmed=raw_state, confirmed_since=now)
            self._state[worker_track_id] = st
            return self._result(st, now, True, raw_state, raw_confidence, "initial", None)

        # Transition rule: ABSENT is trusted immediately — no grace/hysteresis.
        if raw_state == ABSENT:
            changed = st.confirmed != ABSENT
            closed = None
            if changed:
                closed = self._closed_interval(worker_track_id, st.confirmed, st.confirmed_since, now)
                st.confirmed = ABSENT
                st.confirmed_since = now
                st.candidate = None
                st.candidate_since = None
                st.unknown_since = None
            return self._result(st, now, changed, raw_state, raw_confidence, "immediate:absent", closed)

        # Confidence gate: too weak a reading to act on either way.
        if raw_confidence < self._min_confidence:
            return self._result(st, now, False, raw_state, raw_confidence, "ignored:low_confidence", None)

        if raw_state == UNKNOWN:
            if st.confirmed == UNKNOWN:
                return self._result(st, now, False, raw_state, raw_confidence, "unknown", None)
            if st.unknown_since is None:
                st.unknown_since = now
            if now - st.unknown_since >= self._unknown_grace_seconds:
                closed = self._closed_interval(worker_track_id, st.confirmed, st.confirmed_since, st.unknown_since)
                st.confirmed = UNKNOWN
                st.confirmed_since = st.unknown_since
                st.candidate = None
                st.candidate_since = None
                return self._result(st, now, True, raw_state, raw_confidence, "degraded:unknown", closed)
            return self._result(st, now, False, raw_state, raw_confidence, "grace:unknown", None)

        st.unknown_since = None  # any real reading resets the unknown-grace clock

        if raw_state == st.confirmed:
            st.candidate = None
            st.candidate_since = None
            return self._result(st, now, False, raw_state, raw_confidence, "stable", None)

        if st.candidate != raw_state:
            st.candidate = raw_state
            st.candidate_since = now
            return self._result(st, now, False, raw_state, raw_confidence, "candidate:reset", None)

        if now - st.candidate_since >= self._min_segment_seconds:
            closed = self._closed_interval(worker_track_id, st.confirmed, st.confirmed_since, st.candidate_since)
            st.confirmed = raw_state
            st.confirmed_since = st.candidate_since
            st.candidate = None
            st.candidate_since = None
            return self._result(st, now, True, raw_state, raw_confidence, "confirmed:transition", closed)

        return self._result(st, now, False, raw_state, raw_confidence, "candidate:pending", None)

    @staticmethod
    def _closed_interval(worker_track_id, state: str, start_ts: float, end_ts: float) -> Dict[str, Any]:
        return {
            "worker_track_id": worker_track_id,
            "state": state,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "duration": round(max(0.0, end_ts - start_ts), 2),
        }

    @staticmethod
    def _result(
        st: _SmoothState,
        now: float,
        is_new_interval: bool,
        raw_state: str,
        raw_confidence: float,
        reason: str,
        closed_interval: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {
            "state": st.confirmed,
            "start_ts": st.confirmed_since,
            "duration_so_far": round(max(0.0, now - st.confirmed_since), 2),
            "is_new_interval": is_new_interval,
            "raw_state": raw_state,
            "raw_confidence": round(float(raw_confidence), 2),
            "reason": reason,
            "closed_interval": closed_interval,
        }
