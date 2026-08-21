"""
Late-permission (fine-waiver) API.

Workflow (roles are enforced in the frontend; the backend, like the rest of this
app, is unauthenticated):

  POST /api/late-permissions            (PUBLIC)  submit a request → 'pending'
  GET  /api/late-permissions            list/filter requests (admin review)
  POST /api/late-permissions/{id}/verify          approve / reject a request

An APPROVED request for (person_id, date) causes the attendance/report engine to
treat that day's late fee as ₹0 (see reports.py::_apply_late_permissions).

Uploaded proof documents are saved under STORAGE_DIR/late_permissions/ and served
by the existing '/storage' static mount.
"""

import os
import re
import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Form, UploadFile, File, Query
from sqlalchemy.orm import Session

from ..config import STORAGE_DIR, logger
from ..database import get_session
from ..models import LatePermission, Person

router = APIRouter(prefix='/api/late-permissions', tags=['late-permissions'])

_PROOF_SUBDIR = 'late_permissions'
_VALID_STATUS = {'pending', 'approved', 'rejected'}


def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()


def _serialize(lp: LatePermission) -> dict:
    return {
        'id':           lp.id,
        'person_id':    lp.person_id,
        'person_name':  lp.person_name,
        'date':         lp.date,
        'reason':       lp.reason,
        'proof_path':   lp.proof_path,
        'proof_url':    f'/storage/{lp.proof_path}' if lp.proof_path else None,
        'status':       lp.status,
        'submitted_by': lp.submitted_by,
        'created_at':   lp.created_at.isoformat() if lp.created_at else None,
        'verified_by':  lp.verified_by,
        'verified_at':  lp.verified_at.isoformat() if lp.verified_at else None,
    }


def _safe_name(name: str) -> str:
    return re.sub(r'[^A-Za-z0-9._-]', '_', name or 'proof')


@router.post('')
@router.post('/')
async def create_late_permission(
    person_id:    int           = Form(...),
    date:         str           = Form(...),
    reason:       Optional[str] = Form(None),
    submitted_by: Optional[str] = Form(None),
    file:         Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """PUBLIC: submit a late-permission request. Creates a 'pending' record."""
    try:
        datetime.date.fromisoformat(date)
    except (ValueError, TypeError):
        raise HTTPException(400, 'Invalid date (expected YYYY-MM-DD)')

    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(404, 'Person not found')

    lp = LatePermission(
        person_id=person_id,
        person_name=person.name,
        date=date,
        reason=(reason or '').strip() or None,
        submitted_by=(submitted_by or '').strip() or None,
        status='pending',
    )
    db.add(lp)
    db.commit()
    db.refresh(lp)

    # Save optional proof document after we have the row id (for a unique name).
    if file is not None and file.filename:
        try:
            proof_dir = STORAGE_DIR / _PROOF_SUBDIR
            proof_dir.mkdir(parents=True, exist_ok=True)
            fname = f'{lp.id}_{_safe_name(file.filename)}'
            dest = proof_dir / fname
            with open(dest, 'wb') as out:
                out.write(await file.read())
            lp.proof_path = f'{_PROOF_SUBDIR}/{fname}'
            db.commit()
            db.refresh(lp)
        except Exception as exc:
            logger.warning(f'late-permission: failed to save proof file ({exc})')

    return _serialize(lp)


@router.get('')
@router.get('/')
async def list_late_permissions(
    status:    Optional[str] = Query(None),
    start:     Optional[str] = Query(None),
    end:       Optional[str] = Query(None),
    person_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    """List requests, newest first. Filter by status / date range / person."""
    q = db.query(LatePermission)
    if status:
        q = q.filter(LatePermission.status == status)
    if person_id is not None:
        q = q.filter(LatePermission.person_id == person_id)
    if start:
        q = q.filter(LatePermission.date >= start)
    if end:
        q = q.filter(LatePermission.date <= end)
    rows = q.order_by(LatePermission.created_at.desc()).all()
    return [_serialize(lp) for lp in rows]


@router.post('/{perm_id}/verify')
async def verify_late_permission(
    perm_id: int,
    status:      str           = Form(...),
    verified_by: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """ADMIN (frontend-gated): approve or reject a pending request."""
    if status not in _VALID_STATUS:
        raise HTTPException(400, "status must be 'approved', 'rejected' or 'pending'")
    lp = db.query(LatePermission).filter(LatePermission.id == perm_id).first()
    if not lp:
        raise HTTPException(404, 'Request not found')
    lp.status = status
    lp.verified_by = (verified_by or '').strip() or None
    lp.verified_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(lp)
    return _serialize(lp)
