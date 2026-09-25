"""
Intelligence API Router (LEVEL 14) — the newly-durable historical
resources (contacts, activity intervals / state transitions, model/
runtime telemetry) plus an analytics endpoint computed over them.

Endpoints:
- GET /api/intelligence/contacts             — closed hand/object contact events
- GET /api/intelligence/activity-intervals   — closed factory-state intervals
- GET /api/intelligence/current-states       — most recent factory state per worker (LEVEL 15)
- GET /api/intelligence/analytics            — computed metrics over a time range
- GET /api/intelligence/work-zone-states     — most recent WORKING/IDLE/WAITING state per worker (Phase 4)
- GET /api/intelligence/work-zone-analytics  — WORKING/IDLE/WAITING time breakdown over a time range (Phase 4)
- GET /api/intelligence/runtime-telemetry    — RuntimeManager mode-change history

Read-only by design: these are pipeline-logged facts, not user-editable
resources — mirrors DetectionLog/ActivityLog's own GET-only precedent
(neither has a PATCH/DELETE route). Pagination follows cameras.py's
{total, page, page_size, items} envelope convention.

Known limitation, disclosed in LEVEL14_STATUS.md: station visits
(StationDwellTracker's closed dwell intervals) are not yet persisted,
so /analytics' station_utilization is always empty here — it's a
correct reflection of what's actually durable today, not a bug.
"""
import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from ..database import get_session
from ..models import ContactEventRecord, FactoryStateIntervalRecord, RuntimeTelemetryEvent, WorkZoneStateIntervalRecord
from ..services.factory_analytics import compute_analytics_snapshot

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


def get_db():
    """`get_session()` is a plain (non-generator) function — passing it to
    `Depends()` directly never closes the session, leaking a pooled
    connection per request until the pool (10 + 20 overflow) is exhausted.
    This wrapper is the same fix every other router in this codebase
    already applies (see cameras.py/reports.py/retention.py/
    late_permissions.py's own local get_db())."""
    db = get_session()
    try:
        yield db
    finally:
        db.close()


# ── Schemas ──────────────────────────────────────────────────────────────────

class ContactEventRead(BaseModel):
    event_id: str
    camera_id: Optional[int]
    worker_track_id: int
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    hand_id: str
    object_id: Optional[str]
    event_type: str
    start_ts: float
    end_ts: float
    duration: float
    confidence: float
    contact_state: str
    source: str

    class Config:
        from_attributes = True


class ContactEventListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ContactEventRead]


class ActivityIntervalRead(BaseModel):
    worker_track_id: int
    camera_id: Optional[int]
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    state: str
    station_id: Optional[int]
    start_ts: float
    end_ts: float
    duration: float

    class Config:
        from_attributes = True


class ActivityIntervalListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ActivityIntervalRead]


class CurrentStateRead(BaseModel):
    worker_track_id: int
    camera_id: Optional[int]
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    state: str
    station_id: Optional[int]
    start_ts: float
    end_ts: float
    duration: float

    class Config:
        from_attributes = True


class WorkZoneStateRead(BaseModel):
    worker_track_id: int
    camera_id: Optional[int]
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    state: str  # WORKING | IDLE | WAITING (Phase 4 — distinct from CurrentStateRead's 6-state taxonomy)
    station_id: Optional[int]
    start_ts: float
    end_ts: float
    duration: float

    class Config:
        from_attributes = True


class RuntimeTelemetryRead(BaseModel):
    mode: str
    active_provider_label: Optional[str]
    changed_at: datetime.datetime

    class Config:
        from_attributes = True


class RuntimeTelemetryListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[RuntimeTelemetryRead]


# ── Contacts ─────────────────────────────────────────────────────────────────

@router.get("/contacts", response_model=ContactEventListResponse)
def list_contacts(
    camera_id: Optional[int] = Query(None),
    worker_track_id: Optional[int] = Query(None),
    start_ts_from: Optional[float] = Query(None),
    start_ts_to: Optional[float] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(ContactEventRecord)
    if camera_id is not None:
        q = q.filter(ContactEventRecord.camera_id == camera_id)
    if worker_track_id is not None:
        q = q.filter(ContactEventRecord.worker_track_id == worker_track_id)
    if start_ts_from is not None:
        q = q.filter(ContactEventRecord.start_ts >= start_ts_from)
    if start_ts_to is not None:
        q = q.filter(ContactEventRecord.start_ts <= start_ts_to)

    total = q.count()
    offset = (page - 1) * page_size
    items = q.order_by(ContactEventRecord.start_ts.desc()).offset(offset).limit(page_size).all()
    return ContactEventListResponse(total=total, page=page, page_size=page_size, items=items)


# ── Activity intervals / state transitions ──────────────────────────────────

@router.get("/activity-intervals", response_model=ActivityIntervalListResponse)
def list_activity_intervals(
    camera_id: Optional[int] = Query(None),
    worker_track_id: Optional[int] = Query(None),
    station_id: Optional[int] = Query(None),
    state: Optional[str] = Query(None),
    start_ts_from: Optional[float] = Query(None),
    start_ts_to: Optional[float] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(FactoryStateIntervalRecord)
    if camera_id is not None:
        q = q.filter(FactoryStateIntervalRecord.camera_id == camera_id)
    if worker_track_id is not None:
        q = q.filter(FactoryStateIntervalRecord.worker_track_id == worker_track_id)
    if station_id is not None:
        q = q.filter(FactoryStateIntervalRecord.station_id == station_id)
    if state is not None:
        q = q.filter(FactoryStateIntervalRecord.state == state)
    if start_ts_from is not None:
        q = q.filter(FactoryStateIntervalRecord.start_ts >= start_ts_from)
    if start_ts_to is not None:
        q = q.filter(FactoryStateIntervalRecord.start_ts <= start_ts_to)

    total = q.count()
    offset = (page - 1) * page_size
    items = q.order_by(FactoryStateIntervalRecord.start_ts.desc()).offset(offset).limit(page_size).all()
    return ActivityIntervalListResponse(total=total, page=page, page_size=page_size, items=items)


# ── Current states (LEVEL 15) ───────────────────────────────────────────────

@router.get("/current-states", response_model=List[CurrentStateRead])
def list_current_states(db: Session = Depends(get_db)):
    """Each worker's most recently CLOSED factory-state interval — the
    same "most-recent-row-per-key" pattern activity.py's own /live
    endpoint already uses against ActivityLog, applied here against
    FactoryStateIntervalRecord. Caveat, same tolerance the existing
    Activity Dashboard already has for "current" state: this reflects
    a worker's last completed transition, so it can lag by however
    long their current (still-open, not-yet-persisted) interval has
    been running."""
    subq = (
        db.query(
            FactoryStateIntervalRecord.worker_track_id,
            func.max(FactoryStateIntervalRecord.start_ts).label("max_start_ts"),
        )
        .group_by(FactoryStateIntervalRecord.worker_track_id)
        .subquery()
    )
    rows = (
        db.query(FactoryStateIntervalRecord)
        .join(
            subq,
            and_(
                FactoryStateIntervalRecord.worker_track_id == subq.c.worker_track_id,
                FactoryStateIntervalRecord.start_ts == subq.c.max_start_ts,
            ),
        )
        .all()
    )
    return rows


# ── Work-zone states (Phase 4) ──────────────────────────────────────────────

@router.get("/work-zone-states", response_model=List[WorkZoneStateRead])
def list_work_zone_states(db: Session = Depends(get_db)):
    """Each worker's most recently CLOSED WORKING/IDLE/WAITING interval —
    same "most-recent-row-per-key" pattern as /current-states, applied to
    WorkZoneStateIntervalRecord instead. A DIFFERENT table/taxonomy from
    /current-states (confirmed with the user not to merge the two) — same
    "can lag behind a still-open interval" caveat applies here too."""
    subq = (
        db.query(
            WorkZoneStateIntervalRecord.worker_track_id,
            func.max(WorkZoneStateIntervalRecord.start_ts).label("max_start_ts"),
        )
        .group_by(WorkZoneStateIntervalRecord.worker_track_id)
        .subquery()
    )
    rows = (
        db.query(WorkZoneStateIntervalRecord)
        .join(
            subq,
            and_(
                WorkZoneStateIntervalRecord.worker_track_id == subq.c.worker_track_id,
                WorkZoneStateIntervalRecord.start_ts == subq.c.max_start_ts,
            ),
        )
        .all()
    )
    return rows


@router.get("/work-zone-analytics")
def get_work_zone_analytics(
    start_ts_from: Optional[float] = Query(None, description="Defaults to 24h before now"),
    start_ts_to: Optional[float] = Query(None, description="Defaults to now"),
    db: Session = Depends(get_db),
):
    """WORKING/IDLE/WAITING time breakdown over a time range. A dedicated,
    small aggregation rather than reusing factory_analytics.py's
    compute_analytics_snapshot()/_STATE_TO_METRIC: that map hardcodes the
    6-state taxonomy's exact names, and "IDLE"/"WAITING" happen to be
    spelled identically in both systems — feeding this phase's intervals
    through it would silently blend two unrelated taxonomies' seconds
    into the same bucket. Kept separate on purpose."""
    now = start_ts_to if start_ts_to is not None else datetime.datetime.now(datetime.timezone.utc).timestamp()
    since = start_ts_from if start_ts_from is not None else now - 86400.0

    intervals = (
        db.query(WorkZoneStateIntervalRecord)
        .filter(WorkZoneStateIntervalRecord.start_ts >= since, WorkZoneStateIntervalRecord.start_ts <= now)
        .all()
    )

    totals = {"working_time": 0.0, "idle_time": 0.0, "waiting_time": 0.0}
    per_worker: Dict[int, Dict[str, Any]] = {}
    _METRIC = {"WORKING": "working_time", "IDLE": "idle_time", "WAITING": "waiting_time"}
    for iv in intervals:
        metric = _METRIC.get(iv.state)
        if metric is None:
            continue
        totals[metric] += float(iv.duration or 0.0)
        bucket = per_worker.setdefault(iv.worker_track_id, {
            "person_id": iv.person_id, "person_name": iv.person_name,
            "working_time": 0.0, "idle_time": 0.0, "waiting_time": 0.0,
        })
        bucket[metric] += float(iv.duration or 0.0)

    totals = {k: round(v, 2) for k, v in totals.items()}
    totals["total_time"] = round(sum(totals.values()), 2)
    for w in per_worker.values():
        for k in ("working_time", "idle_time", "waiting_time"):
            w[k] = round(w[k], 2)

    return {
        "computed_at": now,
        "work_zone_time_breakdown": totals,
        "worker_work_zone_distribution": per_worker,
    }


# ── Analytics ────────────────────────────────────────────────────────────────

@router.get("/analytics")
def get_analytics(
    start_ts_from: Optional[float] = Query(None, description="Defaults to 24h before now"),
    start_ts_to: Optional[float] = Query(None, description="Defaults to now"),
    db: Session = Depends(get_db),
):
    now = start_ts_to if start_ts_to is not None else datetime.datetime.now(datetime.timezone.utc).timestamp()
    since = start_ts_from if start_ts_from is not None else now - 86400.0

    intervals = (
        db.query(FactoryStateIntervalRecord)
        .filter(FactoryStateIntervalRecord.start_ts >= since, FactoryStateIntervalRecord.start_ts <= now)
        .all()
    )
    contacts = (
        db.query(ContactEventRecord)
        .filter(ContactEventRecord.start_ts >= since, ContactEventRecord.start_ts <= now)
        .all()
    )

    interval_dicts = [
        {
            "worker_track_id": iv.worker_track_id,
            "state": iv.state,
            "station_id": iv.station_id,
            "start_ts": iv.start_ts,
            "end_ts": iv.end_ts,
            "duration": iv.duration,
        }
        for iv in intervals
    ]
    contact_dicts = [
        {"event_type": ev.event_type, "duration": ev.duration}
        for ev in contacts
    ]

    # station_visits: not yet persisted (LEVEL14_STATUS.md) — station_utilization
    # is correctly empty rather than fabricated from unavailable data.
    return compute_analytics_snapshot(interval_dicts, [], contact_dicts, now)


# ── Model/runtime telemetry ──────────────────────────────────────────────────

@router.get("/runtime-telemetry", response_model=RuntimeTelemetryListResponse)
def list_runtime_telemetry(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(RuntimeTelemetryEvent)
    total = q.count()
    offset = (page - 1) * page_size
    items = q.order_by(RuntimeTelemetryEvent.changed_at.desc()).offset(offset).limit(page_size).all()
    return RuntimeTelemetryListResponse(total=total, page=page, page_size=page_size, items=items)
