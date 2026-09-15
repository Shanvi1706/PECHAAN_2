"""
Analytics & productivity layer (LEVEL 11) — turns closed intervals/
events from Levels 5-10 into operational metrics. Every function here
is pure: it sums/groups already-computed `duration` fields from
already-captured interval dicts, never counts raw frames or ticks —
the roadmap's own "do not calculate productivity from raw frame counts"
rule, satisfied structurally rather than by convention.

"Reproducible from stored events": each function's output is a
deterministic function of the interval/event lists it's given. Real DB
persistence of those lists is Level 14's explicitly-named job
(activity intervals, state transitions, analytics resources) — this
level doesn't duplicate that, it just makes the computation itself a
pure, testable, reproducible function once such storage exists.

Inputs, and where each history comes from:
  - factory_state_intervals: closed FactoryStateSmoother intervals
    (Level 10's additive `closed_interval` field), each optionally
    tagged with `station_id` — a snapshot of the worker's station at
    the moment the interval closed (an honest approximation: a worker
    can change station mid-interval; this is not a true whole-interval
    dominant-station computation).
  - station_visits: closed StationDwellTracker visits (Level 7's
    additive `pop_closed_visits()`) — real physical-presence intervals,
    independent of activity state.
  - contact_events: ContactEventTracker.live_events()'s output
    (Level 5) — closed CONTACT_ENDED/OBJECT_INTERACTION intervals plus
    any still-open ones marked `ongoing`.
"""
import statistics
from typing import Any, Dict, List, Optional

from .factory_state_engine import VALUE_ADDED, WAITING

_STATE_TO_METRIC = {
    "VALUE_ADDED": "value_added_time",
    "NECESSARY_NVA": "necessary_nva_time",
    "WAITING": "waiting_time",
    "IDLE": "idle_time",
    "ABSENT": "absent_time",
    "UNKNOWN": "unknown_time",
}


def compute_activity_time_breakdown(factory_state_intervals: List[dict]) -> Dict[str, float]:
    """Total seconds per state, plus total_time — the roadmap's value-
    added/necessary-NVA/waiting/idle/absent/unknown time metrics."""
    totals = {metric: 0.0 for metric in _STATE_TO_METRIC.values()}
    for iv in factory_state_intervals:
        metric = _STATE_TO_METRIC.get(iv.get("state"))
        if metric:
            totals[metric] += float(iv.get("duration", 0.0))
    totals = {k: round(v, 2) for k, v in totals.items()}
    totals["total_time"] = round(sum(totals.values()), 2)
    return totals


def compute_worker_activity_distribution(factory_state_intervals: List[dict]) -> Dict[Any, Dict[str, float]]:
    """{worker_track_id: activity_time_breakdown} for every worker with
    at least one closed interval. Still keyed by worker_track_id (the only
    identity guaranteed present on every interval), but each entry also
    carries person_id/person_name when the interval resolved to a real
    person — never fabricated, omitted (None) for a genuinely unidentified
    track rather than guessed."""
    by_worker: Dict[Any, List[dict]] = {}
    for iv in factory_state_intervals:
        by_worker.setdefault(iv.get("worker_track_id"), []).append(iv)
    result = {}
    for wid, ivs in by_worker.items():
        breakdown = compute_activity_time_breakdown(ivs)
        # Most recent interval's identity wins if it ever changed mid-history.
        last = ivs[-1]
        breakdown["person_id"] = last.get("person_id")
        breakdown["person_name"] = last.get("person_name")
        result[wid] = breakdown
    return result


def compute_station_utilization(station_visits: List[dict]) -> Dict[Any, float]:
    """{station_id: total_occupied_seconds} from real physical-presence
    visits (StationDwellTracker), independent of activity state."""
    totals: Dict[Any, float] = {}
    for visit in station_visits:
        sid = visit.get("station_id")
        totals[sid] = totals.get(sid, 0.0) + float(visit.get("duration", 0.0))
    return {sid: round(v, 2) for sid, v in totals.items()}


def compute_cycle_duration(factory_state_intervals: List[dict]) -> Dict[Any, Dict[str, float]]:
    """{station_id: {count, avg_seconds, median_seconds}} over VALUE_ADDED
    intervals attributed to that station — an empirical cycle-time
    estimate, distinct from Station.cycle_seconds' configured value."""
    durations_by_station: Dict[Any, List[float]] = {}
    for iv in factory_state_intervals:
        if iv.get("state") != VALUE_ADDED or iv.get("station_id") is None:
            continue
        durations_by_station.setdefault(iv["station_id"], []).append(float(iv.get("duration", 0.0)))
    return {
        sid: {
            "count": len(durs),
            "avg_seconds": round(sum(durs) / len(durs), 2),
            "median_seconds": round(statistics.median(durs), 2),
        }
        for sid, durs in durations_by_station.items()
    }


def compute_bottleneck_candidates(factory_state_intervals: List[dict], top_n: int = 5) -> List[Dict[str, Any]]:
    """Stations ranked by total WAITING time, descending — a simple
    heuristic surfacing ('candidates'), not a predictive model."""
    waiting_by_station: Dict[Any, float] = {}
    for iv in factory_state_intervals:
        if iv.get("state") != WAITING or iv.get("station_id") is None:
            continue
        sid = iv["station_id"]
        waiting_by_station[sid] = waiting_by_station.get(sid, 0.0) + float(iv.get("duration", 0.0))
    ranked = sorted(waiting_by_station.items(), key=lambda kv: kv[1], reverse=True)
    return [{"station_id": sid, "waiting_seconds": round(secs, 2)} for sid, secs in ranked[:top_n]]


def compute_interaction_counts(contact_events: List[dict]) -> Dict[str, int]:
    """Counts of hand/object contact events, grouped by event_type."""
    counts: Dict[str, int] = {}
    for ev in contact_events:
        et = ev.get("event_type")
        counts[et] = counts.get(et, 0) + 1
    return counts


def compute_object_interaction_duration(contact_events: List[dict]) -> Dict[str, float]:
    """Total/avg duration of OBJECT_INTERACTION (P/F) contact events —
    the achievable aggregate. A tool-vs-workpiece split needs a real
    join between a ContactEvent and a YOLO class_label, which doesn't
    exist: ContactEventTracker (Level 5) and object_detection_normalizer
    (Level 6) run on independent, independently-gated cycles with no
    object-level Re-ID — documented known gap, deferred to Level 14's
    persisted object-detection history rather than approximated here."""
    durations = [float(ev.get("duration", 0.0)) for ev in contact_events if ev.get("event_type") == "OBJECT_INTERACTION"]
    if not durations:
        return {"count": 0, "total_seconds": 0.0, "avg_seconds": 0.0}
    return {
        "count": len(durations),
        "total_seconds": round(sum(durations), 2),
        "avg_seconds": round(sum(durations) / len(durations), 2),
    }


def compute_analytics_snapshot(
    factory_state_intervals: List[dict],
    station_visits: List[dict],
    contact_events: List[dict],
    now: float,
    top_n_bottlenecks: int = 5,
) -> Dict[str, Any]:
    """Composes every metric above into one dict — the exit criterion
    made concrete: a pure, deterministic function of three already-
    captured interval/event lists."""
    return {
        "computed_at": round(float(now), 2),
        "activity_time_breakdown": compute_activity_time_breakdown(factory_state_intervals),
        "worker_activity_distribution": compute_worker_activity_distribution(factory_state_intervals),
        "station_utilization": compute_station_utilization(station_visits),
        "cycle_duration": compute_cycle_duration(factory_state_intervals),
        "bottleneck_candidates": compute_bottleneck_candidates(factory_state_intervals, top_n_bottlenecks),
        "interaction_counts": compute_interaction_counts(contact_events),
        "object_interaction_duration": compute_object_interaction_duration(contact_events),
    }
