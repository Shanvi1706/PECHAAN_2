"""
Check In / Check Out — Fingerprint Attendance Router.

Endpoints:
- GET  /api/attendance/fingerprint/config           — public (window + server-computed open/closed)
- POST /api/attendance/fingerprint/config           — SuperAdmin only (real backend-enforced)
- GET  /api/attendance/fingerprint/scanner/status    — proxies the active biometric adapter
- POST /api/attendance/fingerprint/scanner/capture   — triggers a capture, returns an opaque scan_id
- POST /api/attendance/fingerprint/identify          — matches a capture against enrolled persons
- POST /api/attendance/fingerprint/check-in
- POST /api/attendance/fingerprint/check-out
- POST /api/attendance/fingerprint/enroll/{person_id}
- GET  /api/attendance/fingerprint/enrolled-persons  — dev/mock-only "simulate scan as" picker source
- GET  /api/attendance/fingerprint/history

Never returns raw template bytes in any response — only identity
results (name/employee_id/department/designation) and attendance
outcomes, per the feature's own explicit privacy requirement.
"""
import threading
import time
import uuid
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..database import get_session
from ..models import Person, FingerprintEnrollment
from ..services import auth_service, biometric_service, fingerprint_attendance_service

router = APIRouter(prefix="/api/attendance/fingerprint", tags=["fingerprint-attendance"])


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


# In-memory scan-result cache: capture() runs synchronously and stores its
# result under an opaque scan_id for a subsequent /identify call to consume.
# Bounded + time-limited so a client that never calls /identify doesn't leak
# memory — mirrors this codebase's own "bounded queue" convention.
_SCAN_TTL_SECONDS = 60
_scan_lock = threading.Lock()
_scans: dict = {}


def _store_scan(template: bytes) -> str:
    scan_id = uuid.uuid4().hex
    with _scan_lock:
        now = time.time()
        # Opportunistic cleanup of stale entries.
        for k in [k for k, v in _scans.items() if now - v[1] > _SCAN_TTL_SECONDS]:
            del _scans[k]
        _scans[scan_id] = (template, now)
    return scan_id


def _take_scan(scan_id: str) -> Optional[bytes]:
    with _scan_lock:
        entry = _scans.pop(scan_id, None)
    if entry is None:
        return None
    template, ts = entry
    if time.time() - ts > _SCAN_TTL_SECONDS:
        return None
    return template


@router.get("/config")
async def get_config():
    config = fingerprint_attendance_service.get_window_config()
    config["adapter_kind"] = biometric_service.get_adapter().get_status().get("adapter")
    return config


@router.post("/config")
async def set_config(body: dict = Body({}), session: dict = Depends(auth_service.require_role("superadmin"))):
    return fingerprint_attendance_service.set_window_config(body, changed_by=session["username"])


@router.get("/scanner/status")
async def scanner_status():
    return biometric_service.get_adapter().get_status()


@router.post("/scanner/capture")
async def scanner_capture(body: dict = Body({})):
    adapter = biometric_service.get_adapter()
    simulate_person_id = body.get("simulate_person_id")
    try:
        result = await run_in_threadpool(adapter.capture, simulate_person_id=simulate_person_id)
    except NotImplementedError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    scan_id = _store_scan(result.template)
    return {"scan_id": scan_id, "quality": result.quality}


@router.post("/identify")
async def identify(body: dict = Body(...)):
    scan_id = body.get("scan_id")
    template = _take_scan(scan_id) if scan_id else None
    if template is None:
        raise HTTPException(status_code=400, detail="Unknown or expired scan_id")

    person_id = await run_in_threadpool(biometric_service.identify_person, template)
    if person_id is None:
        return {"matched": False}

    person = await run_in_threadpool(fingerprint_attendance_service.get_eligible_person, person_id)
    if person is None:
        return {"matched": False}

    return {"matched": True, **fingerprint_attendance_service.person_info(person)}


@router.post("/check-in")
async def check_in(body: dict = Body(...)):
    person_id = body.get("person_id")
    if person_id is None:
        raise HTTPException(status_code=400, detail="person_id is required")
    return fingerprint_attendance_service.check_in(int(person_id), device_id=body.get("device_id"))


@router.post("/check-out")
async def check_out(body: dict = Body(...)):
    person_id = body.get("person_id")
    if person_id is None:
        raise HTTPException(status_code=400, detail="person_id is required")
    return fingerprint_attendance_service.check_out(int(person_id), device_id=body.get("device_id"))


@router.post("/auto-mark")
async def auto_mark(body: dict = Body(...)):
    """The kiosk's single action once a finger is identified — decides
    check-in vs. check-out itself from today's attendance state and the
    current window, so the frontend never presents a Check In / Check
    Out choice to press."""
    person_id = body.get("person_id")
    if person_id is None:
        raise HTTPException(status_code=400, detail="person_id is required")
    return fingerprint_attendance_service.auto_mark(int(person_id), device_id=body.get("device_id"))


@router.get("/roster")
async def roster(date: Optional[str] = None):
    """Every active person's today status — who is checked in, checked
    out, or not yet checked in — for the kiosk's own attendance view."""
    return {"items": fingerprint_attendance_service.get_roster(date)}


@router.post("/enroll/{person_id}")
async def enroll(person_id: int, body: dict = Body({}), db: Session = Depends(get_db)):
    person = await run_in_threadpool(
        lambda: db.query(Person).filter(Person.id == person_id, Person.is_archived == 0).first()
    )
    if person is None:
        raise HTTPException(status_code=404, detail="Person not found")

    adapter = biometric_service.get_adapter()
    simulate_person_id = body.get("simulate_person_id", person_id)
    try:
        result = await run_in_threadpool(adapter.capture, simulate_person_id=simulate_person_id)
    except NotImplementedError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))

    enrollment_id = await run_in_threadpool(biometric_service.enroll_template, person_id, result.template)
    return {"status": "ENROLLED", "person_id": person_id, "enrollment_id": enrollment_id}


@router.get("/enrolled-persons")
async def enrolled_persons(db: Session = Depends(get_db)):
    """Dev/mock convenience only — lets the kiosk UI's "Simulate scan
    as…" picker (visible only when the mock adapter is active) list who
    can be simulated. A real scanner has no equivalent concept."""
    rows = (
        db.query(Person)
        .join(FingerprintEnrollment, FingerprintEnrollment.person_id == Person.id)
        .filter(Person.is_archived == 0)
        .distinct()
        .all()
    )
    return [fingerprint_attendance_service.person_info(p) for p in rows]


@router.get("/history")
async def history(person_id: Optional[int] = None, date: Optional[str] = None):
    return {"items": fingerprint_attendance_service.list_history(person_id=person_id, date=date)}
