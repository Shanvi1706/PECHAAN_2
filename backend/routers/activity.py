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
from typing import Optional, List

from fastapi import APIRouter, Query, Body, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from ..config import LONG_IDLE_THRESHOLD_SECONDS, logger
from ..database import get_session
from ..models import Person, WorkerRole, ActivityLog
from ..services.export_service import persons_to_csv, persons_to_xlsx, persons_to_pdf


router = APIRouter(prefix="/api/activity", tags=["activity"])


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
    idle_seconds: int
    working_pct: float
    standing_idle_seconds: Optional[int] = 0
    sitting_idle_seconds: Optional[int] = 0
    long_idle_count: Optional[int] = 0
    smoking_seconds: Optional[int] = 0        # estimated hand-to-mouth gesture time
    smoking_episodes: Optional[int] = 0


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
def live_activity(db: Session = Depends(get_session)):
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
                started_at=log.started_at.isoformat() if log.started_at else None
            ))
    return result


@router.get("/timeline/{person_id}", response_model=List[TimelineItem])
def timeline(
    person_id: int,
    start: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end: str = Query(..., description="End date (YYYY-MM-DD)"),
    db: Session = Depends(get_session),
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
            started_at=log.started_at.isoformat(),
            ended_at=log.ended_at.isoformat() if log.ended_at else None,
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
    db: Session = Depends(get_session),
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
        "standing_idle": 0.0, "sitting_idle": 0.0,
        "long_idle_count": 0,
        "smoking": 0.0, "smoking_ep": 0,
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
        else:
            agg[key]["idle"] += duration
            if log.posture == "standing":
                agg[key]["standing_idle"] += duration
            elif log.posture == "sitting":
                agg[key]["sitting_idle"] += duration
            if log.long_idle or duration >= LONG_IDLE_THRESHOLD_SECONDS:
                agg[key]["long_idle_count"] += 1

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
            working_pct=round(pct, 1),
            standing_idle_seconds=int(data["standing_idle"]),
            sitting_idle_seconds=int(data["sitting_idle"]),
            long_idle_count=int(data["long_idle_count"]),
            smoking_seconds=int(data["smoking"]),
            smoking_episodes=int(data["smoking_ep"]),
        ))
    
    return sorted(result, key=lambda x: x.person_name)


@router.post("/roles", response_model=RoleOut)
def assign_role(body: RoleAssign, db: Session = Depends(get_session)):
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
        assigned_at=existing.assigned_at.isoformat() if existing.assigned_at else ""
    )


@router.get("/roles", response_model=List[RoleOut])
def list_roles(db: Session = Depends(get_session)):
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
                assigned_at=r.assigned_at.isoformat() if r.assigned_at else ""
            ))
    return result


@router.delete("/roles/{person_id}")
def delete_role(person_id: int, db: Session = Depends(get_session)):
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
    db: Session = Depends(get_session),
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
    
    rows = []
    for log in logs:
        rows.append({
            "person_id": log.person_id or "",
            "person_name": log.person_name or "",
            "role": log.role or "",
            "activity": log.activity or "",
            "state": log.state or "",
            "posture": log.posture or "unclear",
            "smoking_estimate": "YES" if (log.activity == "smoking" or log.state == "smoking") else "NO",
            "long_idle": "YES (>5m)" if log.long_idle else "NO",
            "confidence": round(log.confidence or 0, 3),
            "camera_source": log.camera_source or "",
            "started_at": log.started_at.strftime("%d-%m-%Y %I:%M:%S %p") if log.started_at else "",
            "ended_at": log.ended_at.strftime("%d-%m-%Y %I:%M:%S %p") if log.ended_at else "",
            "duration_minutes": round((log.ended_at - log.started_at).total_seconds() / 60, 1) if log.ended_at else "",
        })
    
    stamp = datetime.datetime.now().strftime("%d%m%y")
    base = f"PECHAAN_activity_{stamp}"
    fmt = fmt.lower()
    
    try:
        if fmt == "xlsx":
            data = persons_to_xlsx(rows, group_by=None, filters={})
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"
        elif fmt == "pdf":
            data = persons_to_pdf(rows, group_by=None, filters={})
            media = "application/pdf"
            ext = "pdf"
        else:
            data = persons_to_csv(rows, group_by=None, filters={})
            media = "text/csv"
            ext = "csv"
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f"{fmt.upper()} export unavailable: {exc}")
    
    return StreamingResponse(
        io.BytesIO(data), media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{base}.{ext}"'}
    )