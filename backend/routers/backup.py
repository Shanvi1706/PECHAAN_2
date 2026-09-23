"""
Super Export / Super Import Router — Complete PECHAAN backup and restore.

Endpoints:
- GET  /api/backup/export        — Download complete system backup as ZIP
- POST /api/backup/import        — Upload and merge a backup ZIP
- POST /api/backup/preview       — Preview what a backup import would do
"""
import io
from datetime import datetime
from fastapi import APIRouter, File, UploadFile, HTTPException, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..database import get_session
from ..services.backup_service import (
    create_super_export,
    super_import,
    get_import_preview,
    validate_backup_zip,
    ImportResult,
    MAX_BACKUP_ZIP_BYTES,
)

router = APIRouter(prefix="/api/backup", tags=["backup"])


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


@router.get("/export")
async def export_backup(db: Session = Depends(get_db)):
    """
    Create and download a complete PECHAAN system backup.

    Includes:
    - All worker records (personnel directory)
    - Face embeddings for recognition
    - Attendance/detection logs
    - Activity logs (working/idle classification)
    - Camera configurations
    - System settings (attendance, runtime, admin features, retention)
    - Person history (audit trail)
    - Late permission requests
    - Worker role assignments
    - Face snapshot images

    Does NOT include:
    - API keys, secrets, passwords (.env)
    - Database credentials
    - JWT secrets
    """
    try:
        zip_bytes = create_super_export(db)

        timestamp = datetime.utcnow().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"PECHAAN_Backup_{timestamp}.zip"

        return StreamingResponse(
            io.BytesIO(zip_bytes),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(len(zip_bytes)),
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@router.post("/import")
async def import_backup(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Import and merge a PECHAAN Super Export backup.

    MERGE BEHAVIOR (non-destructive):
    - Existing workers are preserved and updated with missing data from backup
    - New workers from backup are added
    - No existing records are ever deleted
    - Duplicate detection uses stable identifiers (PEHCHAAN ID, regimental/personal/VIP/suspect number, phone)
    - Face embeddings, attendance, activity, history, permissions, roles are merged
    - Images and configurations are imported if not already present
    """
    if not file.filename or not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="File must be a .zip archive")

    try:
        zip_bytes = await file.read()
        if len(zip_bytes) > MAX_BACKUP_ZIP_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Backup file too large — maximum accepted size is {MAX_BACKUP_ZIP_BYTES // (1024 * 1024)} MB",
            )
        if not zip_bytes:
            raise HTTPException(status_code=400, detail="Empty file uploaded")

        # Validate first
        try:
            validate_backup_zip(zip_bytes)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid backup file: {str(e)}")

        # Perform import
        result: ImportResult = super_import(zip_bytes, db)

        if result.errors:
            raise HTTPException(status_code=500, detail={
                "message": "Import completed with errors",
                "result": result.to_dict(),
            })

        return {
            "success": True,
            "message": "Backup imported and merged successfully",
            "result": result.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")


@router.post("/preview")
async def preview_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Preview what a Super Import would do without actually importing.

    Returns counts of new vs existing workers, and other statistics.
    """
    if not file.filename or not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="File must be a .zip archive")

    try:
        zip_bytes = await file.read()
        if len(zip_bytes) > MAX_BACKUP_ZIP_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Backup file too large — maximum accepted size is {MAX_BACKUP_ZIP_BYTES // (1024 * 1024)} MB",
            )
        if not zip_bytes:
            raise HTTPException(status_code=400, detail="Empty file uploaded")

        preview = get_import_preview(zip_bytes, db)
        return preview
    except HTTPException:
        # Without this, an HTTPException raised above (the size/empty-file
        # checks — pre-existing "Empty file uploaded" check included) falls
        # through to the generic `except Exception` below and gets
        # re-wrapped into a 500, discarding its real status code. Mirrors
        # import_backup's own existing `except HTTPException: raise` guard.
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid backup file: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preview failed: {str(e)}")