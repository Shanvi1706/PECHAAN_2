"""
Data retention router.

Endpoints (superadmin-facing, surfaced in System Settings):
  GET  /retention/settings      — current settings + next purge + warning level
  PUT  /retention/settings      — update retention days + export path
  POST /retention/archive-now   — archive + purge old logs immediately
  POST /retention/test-purge    — full archive+wipe now + verification report
  GET  /retention/status        — last archive run info
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_session
from ..services import retention_service as rs

router = APIRouter(prefix='/retention', tags=['retention'])


def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()


class RetentionSettingsIn(BaseModel):
    retention_days: int
    export_path: str | None = None


@router.get('/settings')
async def get_settings(db: Session = Depends(get_db)):
    return rs.get_retention_info(db)


@router.put('/settings')
async def put_settings(payload: RetentionSettingsIn, db: Session = Depends(get_db)):
    try:
        rs.save_settings(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return rs.get_retention_info(db)


@router.post('/archive-now')
async def archive_now(db: Session = Depends(get_db)):
    settings = rs.load_settings()
    try:
        return rs.archive_and_purge(db, settings['export_path'], settings['retention_days'])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'Archive failed: {exc}')


@router.post('/test-purge')
async def test_purge(db: Session = Depends(get_db)):
    """Archive + delete ALL detection logs now and return a verification report."""
    try:
        return rs.test_purge(db)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f'Test purge failed: {exc}')


@router.get('/status')
async def get_status():
    return rs.load_status()
