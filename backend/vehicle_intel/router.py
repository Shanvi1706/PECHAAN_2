import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Optional

import cv2
from fastapi import APIRouter, Body, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse

from .service import get_vehicle_analysis_service

logger = logging.getLogger("pechaan.vehicle_intel.router")

router = APIRouter(prefix="/api/vehicle-intel", tags=["Vehicle Intelligence"])

ALLOWED_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}


def _parse_confidence(raw: Optional[str]) -> Optional[float]:
    """Optional per-upload override of the vehicle detector's confidence
    threshold (0.02-0.9). None/empty inherits VehicleAnalysisConfig's own
    default. Hard footage (nadir drone/aerial shots especially — confirmed
    via direct testing to score real cars as low as 0.06 confidence) often
    needs pushing this well below that default; unlike the silently-
    ignored-if-malformed enabled_stages/backends fields elsewhere in this
    codebase, a value the user is deliberately tuning is rejected with a
    400 rather than silently doing nothing."""
    if raw is None or raw == '':
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="'confidence' must be a number")
    if not (0.02 <= value <= 0.9):
        raise HTTPException(status_code=400, detail="'confidence' must be between 0.02 and 0.9")
    return value


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_video(file: UploadFile = File(...), confidence: Optional[str] = Form(None)):
    """Multipart video upload — validates format + decodability, then
    submits it to the background vehicle-detection/tracking pipeline.

    confidence: optional form field (0.02-0.9) overriding the detector's
    confidence threshold for THIS job only. Omitted -> the pipeline's own
    default (VehicleAnalysisConfig.confidence)."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{suffix}'. Supported formats: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    service = get_vehicle_analysis_service()
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > service.config.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds maximum allowed upload size (2 GB)")

    safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', Path(file.filename).name)

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise HTTPException(status_code=400, detail="Invalid video stream: cannot decode video file")
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        if frame_count <= 0:
            raise HTTPException(status_code=400, detail="Invalid video file: zero frames found")
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    analysis_id = service.submit_job(
        source_filename=safe_filename, file_bytes=content,
        confidence=_parse_confidence(confidence),
    )
    return {
        "analysis_id": analysis_id,
        "filename": safe_filename,
        "status": "QUEUED",
        "message": "Video uploaded successfully. Vehicle analysis started automatically.",
    }


@router.get("")
async def list_analyses():
    """List all past vehicle-analysis jobs (newest first)."""
    service = get_vehicle_analysis_service()
    return service.job_store.list_jobs()


@router.get("/{analysis_id}/status")
async def get_analysis_status(analysis_id: str):
    service = get_vehicle_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")
    return meta


@router.get("/{analysis_id}")
async def get_analysis_details(analysis_id: str):
    service = get_vehicle_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")
    return {"meta": meta}


@router.post("/{analysis_id}/cancel")
async def cancel_analysis(analysis_id: str):
    service = get_vehicle_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")
    service.cancel_job(analysis_id)
    return {"status": "CANCELLED", "analysis_id": analysis_id}


@router.get("/{analysis_id}/video")
async def stream_annotated_video(analysis_id: str, range: Optional[str] = Header(None)):
    """Streams output/annotated.mp4 with HTTP 206 Range support, same
    approach as video_analysis/router.py's stream_annotated_video."""
    service = get_vehicle_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    video_path = analysis_dir / "output" / "annotated.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Video file not found")

    file_size = video_path.stat().st_size
    content_type = "video/mp4"

    if range:
        range_match = re.match(r"bytes=(\d+)-(\d*)", range)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
            start = max(0, start)
            end = min(file_size - 1, end)
            chunk_size = (end - start) + 1

            def iter_file_range(path: Path, offset: int, length: int):
                with open(path, "rb") as f:
                    f.seek(offset)
                    remaining = length
                    while remaining > 0:
                        read_len = min(remaining, 64 * 1024)
                        data = f.read(read_len)
                        if not data:
                            break
                        remaining -= len(data)
                        yield data

            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_size),
                "Content-Type": content_type,
            }
            return StreamingResponse(iter_file_range(video_path, start, chunk_size), status_code=206, headers=headers)

    return FileResponse(str(video_path), media_type=content_type, headers={"Accept-Ranges": "bytes"})


@router.get("/{analysis_id}/download")
async def download_annotated_video(analysis_id: str):
    service = get_vehicle_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    video_path = analysis_dir / "output" / "annotated.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Video file not found")
    return FileResponse(str(video_path), media_type="video/mp4", filename=f"{analysis_id}_annotated.mp4")


@router.patch("/{analysis_id}")
async def rename_analysis(analysis_id: str, body: dict = Body(...)):
    service = get_vehicle_analysis_service()
    name = (body or {}).get("display_name", "")
    if not service.rename_job(analysis_id, name):
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"status": "RENAMED", "analysis_id": analysis_id, "display_name": name}


@router.delete("/{analysis_id}")
async def delete_analysis(analysis_id: str):
    service = get_vehicle_analysis_service()
    if analysis_id in ("undefined", "null", ""):
        raise HTTPException(status_code=400, detail="Missing analysis id")
    deleted = service.delete_job(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"status": "DELETED", "analysis_id": analysis_id}
