"""
Activity API Router — PECHAAN 2.0 endpoints for pose-based activity recognition.

Endpoints:
- GET  /api/activity/live           — Current activity state per person
- GET  /api/activity/timeline/{id}  — Activity timeline for a person
- GET  /api/activity/summary        — Working/idle summary for a date range
- POST /api/activity/roles          — Assign role to a person
- GET  /api/activity/roles          — List all role assignments
- DELETE /api/activity/roles/{id}   — Remove role assignment
- GET  /api/activity/export         — Export activity logs (CSV/Excel/PDF)
"""
import datetime
import io
import json
import os
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Query, Body, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from ..config import LONG_IDLE_THRESHOLD_SECONDS, logger
from ..database import get_session
from ..models import Person, WorkerRole, ActivityLog, ActivityOverride, ActivitySnapshot, ContactEventRecord, InteractionEventRecord, WorkZoneStateIntervalRecord
from ..services.work_zone_report_data import get_work_zone_summary_by_person, build_work_zone_summary_sentence


def _tz_offset_minutes() -> int:
    """Same env var + default (IST, +330) as reports.py's own
    _tz_offset_minutes() — duplicated here, matching this codebase's own
    "self-contained, default literal duplicated" convention (see
    fingerprint_attendance_service.py's own copy)."""
    env = os.getenv('ATTENDANCE_TZ_OFFSET_MIN')
    if env is not None:
        try:
            return int(env)
        except ValueError:
            pass
    return 330


def _to_local(dt: datetime.datetime) -> datetime.datetime:
    """Every DateTime column this router reads (ActivityLog.started_at/
    ended_at) is stored naive-UTC (see _out_iso's own docstring). The JSON
    endpoints are safe as-is because _out_iso appends 'Z', so the browser's
    own Date parsing converts to local automatically — but server-rendered
    exports (CSV/XLSX/PDF) have no such client-side conversion, so a raw
    .strftime() on these columns prints the UTC clock time mislabeled as
    if it were local. Mirrors reports.py's own _to_local()."""
    return dt + datetime.timedelta(minutes=_tz_offset_minutes())
from ..services.export_service import (
    generic_to_csv, generic_to_xlsx, activity_log_to_pdf,
    person_activity_report_csv, person_activity_report_xlsx, person_activity_report_pdf,
)


router = APIRouter(prefix="/api/activity", tags=["activity"])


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


# ── Pydantic Models ─────────────────────────────────────────────────────────────

class LiveActivity(BaseModel):
    person_id: int
    person_name: str
    role: str
    activity: str
    confidence: float
    camera_source: str
    state: str
    posture: Optional[str] = "unclear"
    idle_seconds: Optional[int] = 0
    long_idle: Optional[bool] = False
    started_at: Optional[str] = None


class TimelineItem(BaseModel):
    activity: str
    state: Optional[str] = None
    posture: Optional[str] = "unclear"
    long_idle: Optional[bool] = False
    started_at: str
    ended_at: Optional[str]
    confidence: float
    camera_source: str


class ProductivitySummary(BaseModel):
    person_id: int
    person_name: str
    role: str
    working_seconds: int
    idle_seconds: int                         # = not_working_seconds (kept name for back-compat)
    not_working_seconds: Optional[int] = 0
    working_pct: float
    standing_idle_seconds: Optional[int] = 0
    sitting_idle_seconds: Optional[int] = 0
    lying_seconds: Optional[int] = 0
    long_idle_count: Optional[int] = 0
    smoking_seconds: Optional[int] = 0        # estimated hand-to-mouth gesture time
    smoking_episodes: Optional[int] = 0
    phone_seconds: Optional[int] = 0          # estimated phone-nearby time
    phone_episodes: Optional[int] = 0
    manual_override_seconds: Optional[int] = 0  # time reclassified by a human reviewer


class RoleAssign(BaseModel):
    person_id: int
    role: str


class RoleOut(BaseModel):
    person_id: int
    person_name: str
    role: str
    assigned_at: str


# ── Helpers ─────────────────────────────────────────────────────────────────────

VALID_ROLES = {"carpenter", "welder", "security", "laborer"}

def _validate_role(role: str) -> str:
    role = role.lower().strip()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of: {', '.join(VALID_ROLES)}")
    return role


def _parse_date(date_str: str) -> datetime.datetime:
    """Parse ISO date string (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)."""
    try:
        if 'T' in date_str:
            return datetime.datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        return datetime.datetime.fromisoformat(date_str + 'T00:00:00')
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid date format: {date_str}. Use YYYY-MM-DD or ISO format.")


# ── Endpoints ───────────────────────────────────────────────────────────────────

@router.get("/live", response_model=List[LiveActivity])
def live_activity(db: Session = Depends(get_db)):
    """Current activity and posture state for all tracked persons."""
    # Get latest activity per person from activity_logs (most recent state)
    subq = db.query(
        ActivityLog.person_id,
        func.max(ActivityLog.started_at).label('max_started')
    ).group_by(ActivityLog.person_id).subquery()
    
    latest = db.query(ActivityLog).join(
        subq,
        and_(
            ActivityLog.person_id == subq.c.person_id,
            ActivityLog.started_at == subq.c.max_started
        )
    ).all()
    
    now_utc = datetime.datetime.utcnow()
    
    # Join with persons for names
    result = []
    for log in latest:
        person = db.query(Person).filter(Person.id == log.person_id).first()
        if person:
            is_active = (log.ended_at is None)
            if log.state == "idle":
                duration = int((now_utc - log.started_at).total_seconds()) if is_active else int((log.ended_at - log.started_at).total_seconds())
                is_long = bool(log.long_idle) or (duration >= LONG_IDLE_THRESHOLD_SECONDS)
            else:
                # working / smoking / unknown carry no idle duration
                duration = 0
                is_long = False
                
            result.append(LiveActivity(
                person_id=log.person_id,
                person_name=person.name,
                role=log.role,
                activity=log.activity,
                confidence=log.confidence or 0.0,
                camera_source=log.camera_source or "",
                state=log.state,
                posture=log.posture or "unclear",
                idle_seconds=max(0, duration),
                long_idle=is_long,
                started_at=_out_iso(log.started_at) if log.started_at else None
            ))
    return result


@router.get("/timeline/{person_id}", response_model=List[TimelineItem])
def timeline(
    person_id: int,
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    """Activity timeline for a person within a date range."""
    start_dt = _parse_date(start)
    end_dt = _parse_date(end) + datetime.timedelta(days=1)  # inclusive end
    
    logs = db.query(ActivityLog).filter(
        ActivityLog.person_id == person_id,
        ActivityLog.started_at >= start_dt,
        ActivityLog.started_at < end_dt
    ).order_by(ActivityLog.started_at).all()
    
    return [
        TimelineItem(
            activity=log.activity,
            state=log.state,
            posture=log.posture or "unclear",
            long_idle=bool(log.long_idle),
            started_at=_out_iso(log.started_at),
            ended_at=_out_iso(log.ended_at) if log.ended_at else None,
            confidence=log.confidence or 0.0,
            camera_source=log.camera_source or ""
        )
        for log in logs
    ]


@router.get("/summary", response_model=List[ProductivitySummary])
def summary(
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    role: Optional[str] = Query(None, description="Filter by role"),
    db: Session = Depends(get_db),
):
    """Working/idle summary per person for a date range with posture and long-idle breakdown."""
    start_dt = _parse_date(start)
    end_dt = _parse_date(end) + datetime.timedelta(days=1)
    
    # Base query for activity logs in range
    query = db.query(ActivityLog).filter(
        ActivityLog.started_at >= start_dt,
        ActivityLog.started_at < end_dt
    )
    
    if isinstance(role, str) and role:
        role = _validate_role(role)
        query = query.filter(ActivityLog.role == role)
    
    logs = query.all()
    
    # Aggregate by person
    from collections import defaultdict
    agg = defaultdict(lambda: {
        "working": 0.0, "idle": 0.0,
        "standing_idle": 0.0, "sitting_idle": 0.0, "lying": 0.0,
        "long_idle_count": 0,
        "smoking": 0.0, "smoking_ep": 0,
        "phone": 0.0, "phone_ep": 0, "manual": 0.0,
        "name": "", "role": ""
    })

    now_utc = datetime.datetime.utcnow()

    for log in logs:
        if log.person_id is None:
            continue
        key = log.person_id
        agg[key]["name"] = log.person_name or ""
        agg[key]["role"] = log.role or ""

        # Calculate duration
        if log.ended_at:
            duration = (log.ended_at - log.started_at).total_seconds()
        else:
            # Ongoing — cap at now
            duration = (now_utc - log.started_at).total_seconds()
        duration = max(0.0, duration)

        if log.activity == "working" or log.state == "working":
            agg[key]["working"] += duration
        elif log.activity == "smoking" or log.state == "smoking":
            # Estimated gesture — counted as neither productive nor idle time
            agg[key]["smoking"] += duration
            agg[key]["smoking_ep"] += 1
        elif log.activity == "phone" or log.state == "phone":
            # Estimated phone-nearby time — same "neither productive nor
            # idle" bucket as smoking, same disclosed caveat.
            agg[key]["phone"] += duration
            agg[key]["phone_ep"] += 1
        else:
            agg[key]["idle"] += duration
            if log.posture == "standing":
                agg[key]["standing_idle"] += duration
            elif log.posture == "sitting":
                agg[key]["sitting_idle"] += duration
            elif log.posture == "lying":
                agg[key]["lying"] += duration
            if log.long_idle or duration >= LONG_IDLE_THRESHOLD_SECONDS:
                agg[key]["long_idle_count"] += 1

    # Apply manual Daily-Review overrides (human corrections win).
    ov_rows = db.query(ActivityOverride).filter(
        ActivityOverride.start_ts >= start_dt, ActivityOverride.start_ts < end_dt,
    ).all()
    for o in ov_rows:
        if o.person_id not in agg:
            continue
        dur = max(0.0, (o.end_ts - o.start_ts).total_seconds())
        agg[o.person_id]["manual"] += dur
        if o.verdict == "working":
            agg[o.person_id]["idle"] = max(0.0, agg[o.person_id]["idle"] - dur)
            agg[o.person_id]["working"] += dur
        else:
            agg[o.person_id]["working"] = max(0.0, agg[o.person_id]["working"] - dur)
            agg[o.person_id]["idle"] += dur

    result = []
    for pid, data in agg.items():
        total = data["working"] + data["idle"]
        pct = (data["working"] / total * 100) if total > 0 else 0.0
        result.append(ProductivitySummary(
            person_id=pid,
            person_name=data["name"],
            role=data["role"],
            working_seconds=int(data["working"]),
            idle_seconds=int(data["idle"]),
            not_working_seconds=int(data["idle"]),
            working_pct=round(pct, 1),
            standing_idle_seconds=int(data["standing_idle"]),
            sitting_idle_seconds=int(data["sitting_idle"]),
            lying_seconds=int(data["lying"]),
            long_idle_count=int(data["long_idle_count"]),
            smoking_seconds=int(data["smoking"]),
            smoking_episodes=int(data["smoking_ep"]),
            phone_seconds=int(data["phone"]),
            phone_episodes=int(data["phone_ep"]),
            manual_override_seconds=int(data["manual"]),
        ))
    
    return sorted(result, key=lambda x: x.person_name)


@router.post("/roles", response_model=RoleOut)
def assign_role(body: RoleAssign, db: Session = Depends(get_db)):
    """Assign or update a worker's role."""
    role = _validate_role(body.role)
    
    person = db.query(Person).filter(Person.id == body.person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")
    
    # Upsert worker_roles
    existing = db.query(WorkerRole).filter(WorkerRole.person_id == body.person_id).first()
    if existing:
        existing.role = role
        existing.assigned_at = datetime.datetime.utcnow()
    else:
        existing = WorkerRole(person_id=body.person_id, role=role)
        db.add(existing)
    
    # Sync the role to every live per-camera activity manager
    from ..services.activity_classifier import set_person_role_global
    set_person_role_global(body.person_id, role)
    
    db.commit()
    db.refresh(existing)
    
    return RoleOut(
        person_id=existing.person_id,
        person_name=person.name,
        role=existing.role,
        assigned_at=_out_iso(existing.assigned_at) if existing.assigned_at else ""
    )


@router.get("/roles", response_model=List[RoleOut])
def list_roles(db: Session = Depends(get_db)):
    """List all worker role assignments."""
    roles = db.query(WorkerRole).all()
    result = []
    for r in roles:
        person = db.query(Person).filter(Person.id == r.person_id).first()
        if person:
            result.append(RoleOut(
                person_id=r.person_id,
                person_name=person.name,
                role=r.role,
                assigned_at=_out_iso(r.assigned_at) if r.assigned_at else ""
            ))
    return result


@router.delete("/roles/{person_id}")
def delete_role(person_id: int, db: Session = Depends(get_db)):
    """Remove a worker's role assignment."""
    existing = db.query(WorkerRole).filter(WorkerRole.person_id == person_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Role assignment not found")
    
    db.delete(existing)
    db.commit()
    
    # Reset the role to default across every live per-camera activity manager
    from ..services.activity_classifier import set_person_role_global
    set_person_role_global(person_id, "laborer")
    
    return {"detail": f"Role removed for person {person_id}"}


@router.get("/export")
def export(
    fmt: str = Query("csv", description="Export format: csv, xlsx, pdf"),
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    role: Optional[str] = Query(None, description="Filter by role"),
    db: Session = Depends(get_db),
):
    """Export activity logs as CSV, Excel, or PDF with posture and long-idle annotations."""
    start_dt = _parse_date(start)
    end_dt = _parse_date(end) + datetime.timedelta(days=1)
    
    query = db.query(ActivityLog).filter(
        ActivityLog.started_at >= start_dt,
        ActivityLog.started_at < end_dt
    )
    
    if isinstance(role, str) and role:
        role = _validate_role(role)
        query = query.filter(ActivityLog.role == role)
    
    logs = query.order_by(ActivityLog.started_at).all()

    # Phase 3: layer tool-interaction flags onto each row the same way
    # Smoking/Phone/Long Idle already are — one query for the whole date
    # range (not per-row) to avoid an N+1, keyed by person_id, then an
    # in-Python interval-overlap check per log row below. Same UTC-epoch
    # conversion convention as person_report()'s ContactEventRecord query.
    epoch_from = start_dt.replace(tzinfo=datetime.timezone.utc).timestamp()
    epoch_to = end_dt.replace(tzinfo=datetime.timezone.utc).timestamp()
    interaction_rows = db.query(InteractionEventRecord).filter(
        InteractionEventRecord.person_id.isnot(None),
        InteractionEventRecord.start_ts >= epoch_from,
        InteractionEventRecord.start_ts < epoch_to,
    ).all()
    interactions_by_person: Dict[int, list] = {}
    for ev in interaction_rows:
        try:
            labels = json.loads(ev.tool_labels_json) or []
        except (TypeError, ValueError):
            labels = []
        interactions_by_person.setdefault(ev.person_id, []).append((ev.start_ts, ev.end_ts, labels))

    def _tool_flags_for(log) -> List[str]:
        if log.person_id is None or log.person_id not in interactions_by_person:
            return []
        log_start = log.started_at.replace(tzinfo=datetime.timezone.utc).timestamp()
        log_end = (log.ended_at or datetime.datetime.utcnow()).replace(tzinfo=datetime.timezone.utc).timestamp()
        labels_seen = []
        for ev_start, ev_end, labels in interactions_by_person[log.person_id]:
            if ev_start < log_end and ev_end > log_start:  # interval overlap
                for label in labels:
                    if label not in labels_seen:
                        labels_seen.append(label)
        return [f"Tool: {label}" for label in labels_seen]

    # Phase 5: this export is per-activity-log-SEGMENT (one row per state
    # transition), not per-person-aggregated — so a "Zone State" column
    # showing whichever WORKING/IDLE/WAITING interval overlaps that
    # segment's own time window is the natural fit (same interval-overlap
    # technique as _tool_flags_for above), rather than a totals column.
    # "Extended Idle"/"No Interaction" ARE period-level judgments, so
    # those append to _flags() from one whole-range summary query instead.
    person_ids_in_range = {log.person_id for log in logs if log.person_id is not None}
    zone_summary_by_person = get_work_zone_summary_by_person(db, person_ids_in_range, epoch_from, epoch_to)

    zone_state_rows = db.query(WorkZoneStateIntervalRecord).filter(
        WorkZoneStateIntervalRecord.person_id.in_(person_ids_in_range) if person_ids_in_range else False,
        WorkZoneStateIntervalRecord.start_ts >= epoch_from,
        WorkZoneStateIntervalRecord.start_ts < epoch_to,
    ).all() if person_ids_in_range else []
    zone_states_by_person: Dict[int, list] = {}
    for iv in zone_state_rows:
        zone_states_by_person.setdefault(iv.person_id, []).append((iv.start_ts, iv.end_ts, iv.state))

    def _zone_state_for(log) -> str:
        if log.person_id is None or log.person_id not in zone_states_by_person:
            return "—"
        log_start = log.started_at.replace(tzinfo=datetime.timezone.utc).timestamp()
        log_end = (log.ended_at or datetime.datetime.utcnow()).replace(tzinfo=datetime.timezone.utc).timestamp()
        for iv_start, iv_end, state in zone_states_by_person[log.person_id]:
            if iv_start < log_end and iv_end > log_start:  # interval overlap
                return state
        return "—"

    def _flags(log) -> str:
        parts = []
        if log.activity == "smoking" or log.state == "smoking":
            parts.append("Smoking")
        if log.activity == "phone" or log.state == "phone":
            parts.append("Phone")
        if log.long_idle:
            parts.append("Long Idle")
        parts.extend(_tool_flags_for(log))
        if log.person_id is not None and log.person_id in zone_summary_by_person:
            parts.extend(zone_summary_by_person[log.person_id]["flags"])
        return ", ".join(parts) if parts else "—"

    # headers/rows are a plain list-of-lists (not the Person-record-shaped
    # dict rows persons_to_csv/xlsx/pdf expect) — this export is activity
    # LOG data (state transitions), which has none of the PERSON_COLUMNS
    # fields (pehchaan_id, rank, ...), so the previous persons_to_* calls
    # silently produced a table of entirely blank columns. generic_to_csv/
    # xlsx/activity_log_to_pdf render exactly the headers/rows given, and
    # the PDF path gets the same CyberJoar-branded header as Detection Log.
    headers = ["#", "Person", "Role", "Activity", "Posture", "Zone State", "Flags",
               "Confidence", "Camera", "Started", "Ended", "Duration (min)"]
    rows = []
    for i, log in enumerate(logs, 1):
        rows.append([
            i, log.person_name or "", log.role or "", log.activity or "",
            log.posture or "unclear", _zone_state_for(log), _flags(log),
            f"{round((log.confidence or 0) * 100)}%",
            log.camera_source or "",
            _to_local(log.started_at).strftime("%d-%m-%Y %I:%M %p") if log.started_at else "",
            _to_local(log.ended_at).strftime("%d-%m-%Y %I:%M %p") if log.ended_at else "—",
            round((log.ended_at - log.started_at).total_seconds() / 60, 1) if log.ended_at else "—",
        ])

    filters = {"Date range": f"{start} to {end}", "Role": role or ""}
    stamp = datetime.datetime.now().strftime("%d%m%y")
    base = f"PECHAAN_activity_{stamp}"
    fmt = fmt.lower()

    try:
        if fmt == "xlsx":
            data = generic_to_xlsx(headers, rows, title="Activity Log", filters=filters)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"
        elif fmt == "pdf":
            data = activity_log_to_pdf(headers, rows, title="Activity Log", filters=filters)
            media = "application/pdf"
            ext = "pdf"
        else:
            data = generic_to_csv(headers, rows, title="Activity Log", filters=filters)
            media = "text/csv"
            ext = "csv"
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"{fmt.upper()} export unavailable: {exc}")

    return StreamingResponse(
        io.BytesIO(data), media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{base}.{ext}"'}
    )


@router.get("/person/{person_id}/report")
def person_report(
    person_id: int,
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    fmt: str = Query("pdf", description="Export format: csv, xlsx, pdf"),
    db: Session = Depends(get_db),
):
    """One worker's full activity report over a date range — working/not-
    working/posture time, smoking/phone estimates, and object & machine
    interaction time (from the hand/object contact pipeline) — for a
    reviewer who wants everything about one person in one document,
    rather than reading them off the multi-person summary table."""
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")

    start_dt = _parse_date(start)
    end_dt = _parse_date(end) + datetime.timedelta(days=1)

    logs = db.query(ActivityLog).filter(
        ActivityLog.person_id == person_id,
        ActivityLog.started_at >= start_dt,
        ActivityLog.started_at < end_dt,
    ).all()

    role_row = db.query(WorkerRole).filter(WorkerRole.person_id == person_id).first()
    role = role_row.role if role_row else (logs[0].role if logs else "laborer")

    agg = {"working": 0.0, "idle": 0.0, "standing_idle": 0.0, "sitting_idle": 0.0,
           "lying": 0.0, "long_idle_count": 0, "smoking": 0.0, "smoking_ep": 0,
           "phone": 0.0, "phone_ep": 0}
    now_utc = datetime.datetime.utcnow()
    for log in logs:
        duration = max(0.0, ((log.ended_at or now_utc) - log.started_at).total_seconds())
        if log.activity == "working" or log.state == "working":
            agg["working"] += duration
        elif log.activity == "smoking" or log.state == "smoking":
            agg["smoking"] += duration
            agg["smoking_ep"] += 1
        elif log.activity == "phone" or log.state == "phone":
            agg["phone"] += duration
            agg["phone_ep"] += 1
        else:
            agg["idle"] += duration
            if log.posture == "standing":
                agg["standing_idle"] += duration
            elif log.posture == "sitting":
                agg["sitting_idle"] += duration
            elif log.posture == "lying":
                agg["lying"] += duration
            if log.long_idle or duration >= LONG_IDLE_THRESHOLD_SECONDS:
                agg["long_idle_count"] += 1

    manual = 0.0
    ov_rows = db.query(ActivityOverride).filter(
        ActivityOverride.person_id == person_id,
        ActivityOverride.start_ts >= start_dt, ActivityOverride.start_ts < end_dt,
    ).all()
    for o in ov_rows:
        dur = max(0.0, (o.end_ts - o.start_ts).total_seconds())
        manual += dur
        if o.verdict == "working":
            agg["idle"] = max(0.0, agg["idle"] - dur)
            agg["working"] += dur
        else:
            agg["working"] = max(0.0, agg["working"] - dur)
            agg["idle"] += dur

    total = agg["working"] + agg["idle"]
    totals = {
        "working_seconds": int(agg["working"]), "not_working_seconds": int(agg["idle"]),
        "working_pct": round(agg["working"] / total * 100, 1) if total > 0 else 0.0,
        "standing_idle_seconds": int(agg["standing_idle"]), "sitting_idle_seconds": int(agg["sitting_idle"]),
        "lying_seconds": int(agg["lying"]), "long_idle_count": int(agg["long_idle_count"]),
        "smoking_seconds": int(agg["smoking"]), "smoking_episodes": int(agg["smoking_ep"]),
        "phone_seconds": int(agg["phone"]), "phone_episodes": int(agg["phone_ep"]),
        "manual_override_seconds": int(manual),
    }

    # ContactEventRecord.start_ts/end_ts are real UTC epoch seconds
    # (time.time(), see camera_service.py's analytics cycle) — start_dt/
    # end_dt above are naive-UTC-valued datetimes, so treat them as UTC
    # explicitly when converting rather than using the naive .timestamp()
    # (which would apply the *server's local* offset).
    epoch_from = start_dt.replace(tzinfo=datetime.timezone.utc).timestamp()
    epoch_to = end_dt.replace(tzinfo=datetime.timezone.utc).timestamp()
    contact_rows = db.query(ContactEventRecord).filter(
        ContactEventRecord.person_id == person_id,
        ContactEventRecord.start_ts >= epoch_from,
        ContactEventRecord.start_ts < epoch_to,
    ).all()
    # contact_state is the 100DOH grasp-classification taxonomy (see
    # hand_object_normalizer.py's CONTACT_STATE_LABELS) — 'P'/'F' events
    # are grouped into ContactEventRecord as OBJECT_INTERACTION, 'S'/'O'
    # as CONTACT_ENDED. object_id itself is NOT a specific object class
    # (no "phone"/"screwdriver" label survives to this table — see
    # contact_event_tracker.py's own docstring: "there is no object-level
    # Re-ID anywhere in this codebase yet"); it's a per-session synthetic
    # id, so grouping by it would just produce a list of meaningless
    # tokens. contact_state is the most specific thing this pipeline
    # actually persists about *what* was touched.
    _STATE_LABEL = {
        "P": "Portable object / tool (phone, part, etc.)",
        "F": "Fixed machine / surface",
        "O": "Another person",
        "S": "Self (e.g. adjusting clothing/PPE)",
    }
    by_state = {}
    for ev in contact_rows:
        label = _STATE_LABEL.get(ev.contact_state, ev.contact_state or "Unknown")
        bucket = by_state.setdefault(label, {"label": label, "episodes": 0, "duration_seconds": 0.0})
        bucket["episodes"] += 1
        bucket["duration_seconds"] += max(0.0, ev.duration or 0.0)
    interactions = sorted(by_state.values(), key=lambda x: -x["duration_seconds"])

    # Phase 3: tool-class interactions (person in a machine zone + a
    # relevant tool detected nearby) — a separate, additive section from
    # the hand-contact one above, since that table has no tool/class
    # identity at all (confirmed via contact_event_tracker.py's own
    # docstring, quoted above). InteractionEventRecord.start_ts/end_ts are
    # the same real UTC epoch-seconds convention as ContactEventRecord.
    interaction_rows = db.query(InteractionEventRecord).filter(
        InteractionEventRecord.person_id == person_id,
        InteractionEventRecord.start_ts >= epoch_from,
        InteractionEventRecord.start_ts < epoch_to,
    ).all()
    by_tool: Dict[str, Dict[str, Any]] = {}
    for ev in interaction_rows:
        try:
            labels = json.loads(ev.tool_labels_json) or []
        except (TypeError, ValueError):
            labels = []
        # An event can carry more than one simultaneous tool label; each
        # gets the full episode/duration credit for that event (the same
        # "good enough evidence" simplicity contact_state grouping above
        # already accepts, not a new precision claim).
        for label in (labels or ["(unspecified)"]):
            bucket = by_tool.setdefault(label, {"label": label, "episodes": 0, "duration_seconds": 0.0})
            bucket["episodes"] += 1
            bucket["duration_seconds"] += max(0.0, ev.duration or 0.0)
    tool_interactions = sorted(by_tool.values(), key=lambda x: -x["duration_seconds"])

    # Phase 5: WORKING/IDLE/WAITING zone totals + a natural-language
    # summary line, from the same shared aggregator export() uses. No
    # shift_seconds here — person_report() is an arbitrary date range
    # with no shift concept, so the sentence's denominator falls back to
    # this person's own tracked (working+idle) total from ActivityLog.
    work_zone_totals = get_work_zone_summary_by_person(db, [person_id], epoch_from, epoch_to).get(person_id, {
        "working_seconds": 0.0, "idle_seconds": 0.0, "waiting_seconds": 0.0,
        "tool_labels": [], "interaction_count": 0, "flags": [],
    })
    summary_text = build_work_zone_summary_sentence(
        working_seconds=totals["working_seconds"],
        tracked_seconds=totals["working_seconds"] + totals["not_working_seconds"],
        tool_labels=work_zone_totals["tool_labels"],
        idle_seconds=work_zone_totals["idle_seconds"],
        flags=work_zone_totals["flags"],
    )

    person_info = {"name": person.name, "pehchaan_id": getattr(person, "pehchaan_id", "") or "", "role": role}
    date_range = {"start": start, "end": end}
    fmt = fmt.lower()
    safe_name = person.name.replace(" ", "_")

    try:
        if fmt == "xlsx":
            data = person_activity_report_xlsx(person_info, date_range, totals, interactions, tool_interactions,
                                                work_zone_totals=work_zone_totals, summary_text=summary_text)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"
        elif fmt == "csv":
            data = person_activity_report_csv(person_info, date_range, totals, interactions, tool_interactions,
                                               work_zone_totals=work_zone_totals, summary_text=summary_text)
            media = "text/csv"
            ext = "csv"
        else:
            data = person_activity_report_pdf(person_info, date_range, totals, interactions, tool_interactions,
                                               work_zone_totals=work_zone_totals, summary_text=summary_text)
            media = "application/pdf"
            ext = "pdf"
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"{fmt.upper()} export unavailable: {exc}")

    return StreamingResponse(
        io.BytesIO(data), media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_{start}_{end}_activity.{ext}"'}
    )


# ════════════════════════════════════════════════════════════════════════════
#  DAILY REVIEW — per-person day timeline + manual working/not-working override
# ════════════════════════════════════════════════════════════════════════════

def _verdict_of(state: str, activity: str) -> str:
    s = (state or activity or "").lower()
    if s == "working":
        return "working"
    if s == "smoking":
        return "smoking"
    if s == "phone":
        return "phone"
    return "not_working"


def _day_bounds(date_str: str):
    """The requested `date` means the caller's LOCAL calendar day (that's
    the only sensible reading of a bare date picker in the UI) — convert
    that local midnight-to-midnight span into the equivalent naive-UTC
    range, since every timestamp column queried against this range
    (ActivityLog.started_at, ActivitySnapshot.taken_at) is stored in UTC.
    Previously this treated the date string as if it were already a UTC
    day, which happened to look "fine" for ActivityLog (both sides were
    at least self-consistently UTC) but was a real, confirmed ~5.5h (IST)
    bug for ActivitySnapshot — see camera_service.py's own
    _save_activity_snapshot docstring for the write side of this fix."""
    d = _parse_date(date_str)
    local_start = d.replace(hour=0, minute=0, second=0, microsecond=0)
    offset = datetime.timedelta(minutes=_tz_offset_minutes())
    utc_start = local_start - offset
    return utc_start, utc_start + datetime.timedelta(days=1)


def _out_iso(dt) -> str:
    """Every timestamp this module deals with (ActivityLog/ActivitySnapshot/
    ActivityOverride columns, and the local-day -> UTC range _day_bounds
    computes) is a naive Python datetime that is UTC-*valued*.
    `datetime.isoformat()` on a naive datetime omits any offset, and
    JavaScript's `new Date("...")` treats an offset-less ISO string as
    LOCAL browser time, not UTC — so every timestamp this router sent to
    the frontend was silently misread as local when it was actually UTC,
    shifting every displayed time by the browser's UTC offset (confirmed:
    ~5.5h for IST). This appends the explicit 'Z' so the frontend parses
    it correctly and its own Date-based local-time formatting works as
    intended. Only call this at the JSON response boundary — internal
    recomputation (_apply_overrides, _totals) re-parses the plain
    (non-'Z') isoformat() strings _auto_segments emits, and must keep
    doing so."""
    if isinstance(dt, str):
        return dt if (dt.endswith('Z') or '+' in dt[10:]) else dt + 'Z'
    return dt.isoformat() + 'Z'


def _add_missing_gaps(segs, day_start, day_end, min_gap_seconds=120):
    """Any stretch of the day with **no** ActivityLog row at all — meaning
    this person wasn't recognized on camera at all, not merely idle —
    becomes its own 'missing' segment once the gap reaches
    `min_gap_seconds` (the user's own "not detected for more than 2
    minutes" threshold). Runs on the *auto* segments, before manual
    overrides are applied, so a reviewer can still override a
    wrongly-flagged missing span exactly like any other auto segment.
    Never marks time after "now" as missing — that time simply hasn't
    happened yet."""
    now = datetime.datetime.utcnow()
    cap = min(day_end, now)
    if cap <= day_start:
        return segs
    ordered = sorted(segs, key=lambda s: s["start"])
    out = []
    cursor = day_start
    for s in ordered:
        s_start = datetime.datetime.fromisoformat(s["start"])
        s_end = datetime.datetime.fromisoformat(s["end"])
        if s_start > cursor:
            gap_end = min(s_start, cap)
            if (gap_end - cursor).total_seconds() >= min_gap_seconds:
                out.append({
                    "start": cursor.isoformat(), "end": gap_end.isoformat(),
                    "verdict": "missing", "posture": "", "state": "missing",
                    "camera": "", "source": "auto",
                })
        out.append(s)
        if s_end > cursor:
            cursor = s_end
    if cap > cursor and (cap - cursor).total_seconds() >= min_gap_seconds:
        out.append({
            "start": cursor.isoformat(), "end": cap.isoformat(),
            "verdict": "missing", "posture": "", "state": "missing",
            "camera": "", "source": "auto",
        })
    return out


def _auto_segments(db: Session, person_id: int, day_start, day_end):
    """ActivityLog rows for the day -> [{start,end,verdict,posture,state,source}]."""
    rows = db.query(ActivityLog).filter(
        ActivityLog.person_id == person_id,
        ActivityLog.started_at < day_end,
        or_(ActivityLog.ended_at == None, ActivityLog.ended_at > day_start),  # noqa: E711
    ).order_by(ActivityLog.started_at).all()
    now = datetime.datetime.utcnow()
    segs = []
    for r in rows:
        s = max(r.started_at, day_start)
        e = min(r.ended_at or now, day_end)
        if e <= s:
            continue
        segs.append({
            "start": s.isoformat(), "end": e.isoformat(),
            "verdict": _verdict_of(r.state, r.activity),
            "posture": r.posture or "", "state": r.state or "",
            "camera": r.camera_source or "", "source": "auto",
        })
    return segs


def _apply_overrides(segments, overrides):
    """Overrides win: clip auto segments where an override covers them, then add
    the override spans. Returns the effective timeline sorted by start."""
    ov = [{
        "start": o.start_ts, "end": o.end_ts, "verdict": o.verdict,
        "source": "manual", "note": o.note or "", "id": o.id,
    } for o in overrides]

    def _dt(x):
        return x if isinstance(x, datetime.datetime) else datetime.datetime.fromisoformat(x)

    eff = []
    for seg in segments:
        pieces = [(_dt(seg["start"]), _dt(seg["end"]))]
        for o in ov:
            os_, oe = _dt(o["start"]), _dt(o["end"])
            nxt = []
            for ps, pe in pieces:
                if oe <= ps or os_ >= pe:
                    nxt.append((ps, pe))
                    continue
                if ps < os_:
                    nxt.append((ps, os_))
                if oe < pe:
                    nxt.append((oe, pe))
            pieces = nxt
        for ps, pe in pieces:
            if pe > ps:
                eff.append({**seg, "start": ps.isoformat(), "end": pe.isoformat()})
    for o in ov:
        eff.append({
            "start": _dt(o["start"]).isoformat(), "end": _dt(o["end"]).isoformat(),
            "verdict": o["verdict"], "source": "manual", "note": o["note"], "id": o["id"],
        })
    eff.sort(key=lambda s: s["start"])
    return eff


def _totals(effective):
    def _dur(s):
        a = datetime.datetime.fromisoformat(s["start"])
        b = datetime.datetime.fromisoformat(s["end"])
        return max(0.0, (b - a).total_seconds())
    working = sum(_dur(s) for s in effective if s["verdict"] == "working")
    smoking = sum(_dur(s) for s in effective if s["verdict"] == "smoking")
    phone = sum(_dur(s) for s in effective if s["verdict"] == "phone")
    notw = sum(_dur(s) for s in effective if s["verdict"] == "not_working")
    missing = sum(_dur(s) for s in effective if s["verdict"] == "missing")
    manual = sum(_dur(s) for s in effective if s.get("source") == "manual")
    denom = working + notw
    return {
        "working_seconds": int(working),
        "not_working_seconds": int(notw),
        "smoking_seconds": int(smoking),
        "phone_seconds": int(phone),
        "missing_seconds": int(missing),
        "manual_override_seconds": int(manual),
        "working_pct": round(working / denom * 100, 1) if denom > 0 else 0.0,
    }


class OverrideIn(BaseModel):
    date: str
    start: str
    end: str
    verdict: str            # working | not_working
    note: Optional[str] = ""
    reviewed_by: Optional[str] = ""


def _build_daily_review(db: Session, person: Person, date: str) -> dict:
    """Shared by the single-person `/daily/{person_id}` endpoint and the
    batched `/daily-all` endpoint (Premises-style "all persons" Daily
    Review view) — one person's full day assembled once, no duplication
    between the two call sites."""
    person_id = person.id
    day_start, day_end = _day_bounds(date)
    segs = _auto_segments(db, person_id, day_start, day_end)
    segs = _add_missing_gaps(segs, day_start, day_end)
    overrides = db.query(ActivityOverride).filter(
        ActivityOverride.person_id == person_id, ActivityOverride.day == date,
    ).order_by(ActivityOverride.start_ts).all()
    effective = _apply_overrides(segs, overrides)
    totals = _totals(effective)

    def _seg_out(s):
        return {**s, "start": _out_iso(s["start"]), "end": _out_iso(s["end"])}

    return {
        "person": {"id": person.id, "name": person.name, "pehchaan_id": getattr(person, "pehchaan_id", "")},
        "date": date,
        "day_start": _out_iso(day_start), "day_end": _out_iso(day_end),
        "auto_segments": [_seg_out(s) for s in segs],
        "overrides": [{
            "id": o.id, "start": _out_iso(o.start_ts), "end": _out_iso(o.end_ts),
            "verdict": o.verdict, "note": o.note or "", "reviewed_by": o.reviewed_by or "",
            "created_at": _out_iso(o.created_at) if o.created_at else "",
        } for o in overrides],
        "effective": [_seg_out(s) for s in effective],
        "totals": totals,
    }


@router.get("/daily/{person_id}")
def daily_review(person_id: int, date: str = Query(..., description="YYYY-MM-DD"),
                 db: Session = Depends(get_db)):
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(404, "Person not found")
    return _build_daily_review(db, person, date)


@router.get("/daily-all")
def daily_review_all(date: str = Query(..., description="YYYY-MM-DD"),
                     include_archived: bool = Query(False),
                     db: Session = Depends(get_db)):
    """Every non-archived person's full daily_review() for one date, in a
    single call — the Premises-style "all persons" Daily Review view needs
    one card per person and would otherwise cost N round trips (Premises'
    own /api/reports/premises is exactly this same batched shape)."""
    q = db.query(Person)
    if not include_archived:
        q = q.filter(Person.is_archived == 0)
    persons = q.order_by(Person.name).all()
    return [_build_daily_review(db, p, date) for p in persons]


@router.post("/daily/{person_id}/override")
def add_override(person_id: int, body: OverrideIn, db: Session = Depends(get_db)):
    if body.verdict not in ("working", "not_working"):
        raise HTTPException(400, "verdict must be 'working' or 'not_working'")
    if not db.query(Person).filter(Person.id == person_id).first():
        raise HTTPException(404, "Person not found")
    try:
        st = datetime.datetime.fromisoformat(body.start.replace("Z", "+00:00")).replace(tzinfo=None)
        et = datetime.datetime.fromisoformat(body.end.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(400, "start/end must be ISO datetimes")
    if et <= st:
        raise HTTPException(400, "end must be after start")
    row = ActivityOverride(
        person_id=person_id, day=body.date, start_ts=st, end_ts=et,
        verdict=body.verdict, note=(body.note or "")[:500], reviewed_by=(body.reviewed_by or "")[:120],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id}


@router.get("/daily/{person_id}/snapshots")
def daily_snapshots(person_id: int, date: str = Query(...),
                    start: Optional[str] = Query(None), end: Optional[str] = Query(None),
                    limit: int = Query(60, ge=1, le=400),
                    db: Session = Depends(get_db)):
    """Person-crop filmstrip for the Daily-Review timeline. Optionally clip to a
    [start, end] ISO window (used when the reviewer drags a span)."""
    day_start, day_end = _day_bounds(date)
    lo, hi = day_start, day_end
    if start:
        try: lo = datetime.datetime.fromisoformat(start.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError: pass
    if end:
        try: hi = datetime.datetime.fromisoformat(end.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError: pass
    rows = db.query(ActivitySnapshot).filter(
        ActivitySnapshot.person_id == person_id,
        ActivitySnapshot.taken_at >= lo, ActivitySnapshot.taken_at < hi,
    ).order_by(ActivitySnapshot.taken_at).all()
    # thin evenly if there are more than `limit`
    if len(rows) > limit:
        step = len(rows) / float(limit)
        rows = [rows[int(i * step)] for i in range(limit)]
    return [{
        "id": r.id, "ts": _out_iso(r.taken_at),
        "url": f"/storage/{r.path}", "verdict": r.verdict or "",
        "posture": r.posture or "", "camera": r.camera_source or "",
    } for r in rows]


@router.delete("/daily/override/{override_id}")
def delete_override(override_id: int, db: Session = Depends(get_db)):
    row = db.query(ActivityOverride).filter(ActivityOverride.id == override_id).first()
    if not row:
        raise HTTPException(404, "Override not found")
    db.delete(row)
    db.commit()
    return {"detail": "deleted"}


@router.get("/daily/{person_id}/report")
def daily_report(person_id: int, date: str = Query(...), fmt: str = Query("csv"),
                 db: Session = Depends(get_db)):
    data = daily_review(person_id, date, db)  # reuse the assembler
    name = data["person"]["name"]
    totals = data["totals"]
    fmt = fmt.lower()

    def hms(sec):
        sec = int(sec); return f"{sec // 3600}h {sec % 3600 // 60}m {sec % 60}s"

    def local_hms(iso_str):
        # iso_str is _out_iso()'s naive-UTC isoformat + 'Z' — parse it back
        # to a naive datetime and shift to local before slicing out HH:MM:SS,
        # same fix as the /export endpoint's _to_local() (see its docstring).
        dt = datetime.datetime.fromisoformat(iso_str.rstrip("Z"))
        return _to_local(dt).strftime("%H:%M:%S")

    if fmt == "pdf":
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.units import mm
            from reportlab.pdfgen import canvas as pdfcanvas
        except ImportError:
            raise HTTPException(503, "PDF export unavailable (reportlab not installed)")
        buf = io.BytesIO()
        c = pdfcanvas.Canvas(buf, pagesize=A4)
        W, H = A4
        y = H - 25 * mm
        c.setFont("Helvetica-Bold", 16); c.drawString(20 * mm, y, "PECHAAN 2.0 — Daily Work Review")
        y -= 9 * mm
        c.setFont("Helvetica", 11)
        for line in [
            f"Worker: {name}   ({data['person'].get('pehchaan_id','')})",
            f"Date: {date}",
            f"Working: {hms(totals['working_seconds'])}   ({totals['working_pct']}%)",
            f"Not working: {hms(totals['not_working_seconds'])}",
            f"Smoking (est.): {hms(totals['smoking_seconds'])}",
            f"Phone (est.): {hms(totals['phone_seconds'])}",
            f"Manually reviewed span: {hms(totals['manual_override_seconds'])}",
        ]:
            c.drawString(20 * mm, y, line); y -= 7 * mm
        y -= 4 * mm
        c.setFont("Helvetica-Bold", 12); c.drawString(20 * mm, y, "Effective timeline"); y -= 7 * mm
        c.setFont("Helvetica", 9)
        for s in data["effective"]:
            if y < 20 * mm:
                c.showPage(); y = H - 20 * mm; c.setFont("Helvetica", 9)
            st = local_hms(s["start"]); en = local_hms(s["end"])
            tag = "MANUAL" if s.get("source") == "manual" else ""
            c.drawString(20 * mm, y, f"{st} – {en}   {s['verdict'].replace('_',' ').upper():<12} {s.get('note','')} {tag}")
            y -= 5.5 * mm
        c.showPage(); c.save()
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="daily_review_{name}_{date}.pdf"'})

    # CSV
    import csv as _csv
    sio = io.StringIO()
    w = _csv.writer(sio)
    w.writerow(["PECHAAN 2.0 Daily Work Review"])
    w.writerow(["Worker", name, "PEHCHAAN ID", data["person"].get("pehchaan_id", "")])
    w.writerow(["Date", date])
    w.writerow(["Working seconds", totals["working_seconds"], "Working %", totals["working_pct"]])
    w.writerow(["Not-working seconds", totals["not_working_seconds"]])
    w.writerow(["Smoking (est.) seconds", totals["smoking_seconds"]])
    w.writerow(["Phone (est.) seconds", totals["phone_seconds"]])
    w.writerow(["Manually reviewed seconds", totals["manual_override_seconds"]])
    w.writerow([])
    w.writerow(["start", "end", "verdict", "source", "posture", "camera", "note"])
    for s in data["effective"]:
        w.writerow([s["start"], s["end"], s["verdict"], s.get("source", "auto"),
                    s.get("posture", ""), s.get("camera", ""), s.get("note", "")])
    return StreamingResponse(io.BytesIO(sio.getvalue().encode()), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="daily_review_{name}_{date}.csv"'})