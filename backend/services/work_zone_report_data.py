"""
Phase 5 — shared per-person aggregation over Phase 3/4's zone-tracking
tables (InteractionEventRecord, WorkZoneStateIntervalRecord), consumed by
both backend/routers/reports.py (attendance/premises family) and
backend/routers/activity.py (export()/person_report()) so the aggregation
query and flag/sentence logic exist in exactly one place.

Both source tables carry a nullable person_id populated from the same
face-recognition identity that writes ActivityLog.person_id elsewhere
(confirmed in camera_service.py's _run_interaction_cycle/
_run_work_zone_state_cycle — both read self._latest_person_by_track, the
same source ActivityLog writes from) — so filtering by person_id here
lines up with every other report's Person identity, no new join table
needed. A person_id absent from a result means zero zone-tracked time in
the range: expected for anyone not camera-tracked at a station, not an
error.
"""
import json
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from ..models import InteractionEventRecord, WorkZoneStateIntervalRecord

EXTENDED_IDLE_DEFAULT_SECONDS = 300.0  # 5 min — matches the Activity
# Dashboard's own existing "Long Idle >5m" bucket, so this flag means the
# same thing a reviewer already sees elsewhere in the app.


def get_work_zone_summary_by_person(
    db: Session,
    person_ids: Iterable[int],
    epoch_from: float,
    epoch_to: float,
    extended_idle_threshold_seconds: float = EXTENDED_IDLE_DEFAULT_SECONDS,
) -> Dict[int, dict]:
    """Per-person WORKING/IDLE/WAITING totals + tool-interaction summary +
    derived flags for [epoch_from, epoch_to). Returns {person_id: {
        'working_seconds', 'idle_seconds', 'waiting_seconds',
        'tool_labels' (sorted distinct list), 'interaction_count',
        'flags' (list[str]),
    }}. person_ids not present in the result had zero zone-tracked
    activity in the range — callers should default to zeros, not treat
    it as missing data."""
    ids = list(person_ids)
    if not ids:
        return {}

    totals: Dict[int, dict] = {}

    state_rows = (
        db.query(WorkZoneStateIntervalRecord)
        .filter(
            WorkZoneStateIntervalRecord.person_id.in_(ids),
            WorkZoneStateIntervalRecord.start_ts >= epoch_from,
            WorkZoneStateIntervalRecord.start_ts < epoch_to,
        )
        .all()
    )
    _METRIC = {"WORKING": "working_seconds", "IDLE": "idle_seconds", "WAITING": "waiting_seconds"}
    for iv in state_rows:
        metric = _METRIC.get(iv.state)
        if metric is None or iv.person_id is None:
            continue
        bucket = totals.setdefault(iv.person_id, {
            "working_seconds": 0.0, "idle_seconds": 0.0, "waiting_seconds": 0.0,
            "tool_labels": set(), "interaction_count": 0,
        })
        bucket[metric] += float(iv.duration or 0.0)

    interaction_rows = (
        db.query(InteractionEventRecord)
        .filter(
            InteractionEventRecord.person_id.in_(ids),
            InteractionEventRecord.start_ts >= epoch_from,
            InteractionEventRecord.start_ts < epoch_to,
        )
        .all()
    )
    for ev in interaction_rows:
        if ev.person_id is None:
            continue
        bucket = totals.setdefault(ev.person_id, {
            "working_seconds": 0.0, "idle_seconds": 0.0, "waiting_seconds": 0.0,
            "tool_labels": set(), "interaction_count": 0,
        })
        bucket["interaction_count"] += 1
        try:
            labels = json.loads(ev.tool_labels_json) or []
        except (TypeError, ValueError):
            labels = []
        bucket["tool_labels"].update(labels)

    result: Dict[int, dict] = {}
    for pid, bucket in totals.items():
        flags: List[str] = []
        if bucket["idle_seconds"] >= extended_idle_threshold_seconds:
            flags.append("Extended Idle")
        if (bucket["working_seconds"] + bucket["idle_seconds"]) > 0 and bucket["interaction_count"] == 0:
            flags.append("No Interaction")
        result[pid] = {
            "working_seconds": round(bucket["working_seconds"], 2),
            "idle_seconds": round(bucket["idle_seconds"], 2),
            "waiting_seconds": round(bucket["waiting_seconds"], 2),
            "tool_labels": sorted(bucket["tool_labels"]),
            "interaction_count": bucket["interaction_count"],
            "flags": flags,
        }
    return result


def get_current_work_zone_state_by_person(db: Session, person_ids: Iterable[int]) -> Dict[int, str]:
    """Most-recent WORKING/IDLE/WAITING state per person_id — for a live
    "who's here now" snapshot. Mirrors intelligence.py's work-zone-states
    most-recent-per-worker pattern, grouped by person_id instead of
    worker_track_id. person_ids with no interval history at all are
    absent from the result (caller treats as unknown, not a state)."""
    ids = list(person_ids)
    if not ids:
        return {}
    rows = (
        db.query(WorkZoneStateIntervalRecord)
        .filter(WorkZoneStateIntervalRecord.person_id.in_(ids))
        .order_by(WorkZoneStateIntervalRecord.end_ts.desc())
        .all()
    )
    result: Dict[int, str] = {}
    for iv in rows:
        if iv.person_id is not None and iv.person_id not in result:
            result[iv.person_id] = iv.state
    return result


def _fmt_hm(seconds: float) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def build_work_zone_summary_sentence(
    working_seconds: float,
    tracked_seconds: float,
    tool_labels: List[str],
    idle_seconds: float,
    flags: List[str],
    shift_seconds: Optional[float] = None,
) -> str:
    """The natural-language line for Phase 5 item 3, e.g. "Worked 6h 20m
    of 8h shift using wrench, screwdriver; 40m idle in machine zones; no
    flags." `working_seconds`/`tracked_seconds` are the EXISTING
    ActivityLog-based totals (not the new zone data) so the headline
    "worked X of Y" figure matches what attendance/payroll already relies
    on elsewhere; `idle_seconds` and `tool_labels` are the NEW zone data,
    reported as supplementary detail. Pass `shift_seconds` when a fixed
    shift length is known (reports.py's person-detail, which already has
    shift_start_h/shift_end_h); omit it for an arbitrary date range
    (activity.py's person_report(), which has no shift concept) — the
    denominator then falls back to the tracked total itself."""
    denom = shift_seconds if shift_seconds is not None else tracked_seconds
    worked_part = f"Worked {_fmt_hm(working_seconds)} of {_fmt_hm(denom)} {'shift' if shift_seconds is not None else 'tracked'}"
    tool_part = f" using {', '.join(tool_labels)}" if tool_labels else ""
    idle_part = f"; {_fmt_hm(idle_seconds)} idle in machine zones" if idle_seconds > 0 else ""
    flags_part = f"; {', '.join(flags)}" if flags else "; no flags"
    return f"{worked_part}{tool_part}{idle_part}{flags_part}."
