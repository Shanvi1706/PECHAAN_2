import csv
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, List
import cv2
import numpy as np

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Header, Response, status, Body, Query
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse

from .service import get_analysis_service
from .image_analysis import analyze_image
from . import image_analysis_store
from ..config import logger

router = APIRouter(prefix="/api/video-analysis", tags=["Video Analysis"])

ALLOWED_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _parse_enabled_stages(raw: Optional[str]) -> Optional[Dict[str, bool]]:
    """Ad-hoc, post-LEVEL 16: the upload form's optional enabled_stages
    field is a JSON string (e.g. '{"pose": true, "hand_object": false}') —
    a malformed or empty value is treated as "no override" (None), never a
    400, since this field is optional and the pipeline's own config
    defaults are always a valid fallback."""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): bool(v) for k, v in parsed.items()}
    except (json.JSONDecodeError, TypeError):
        pass
    return None


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_video(file: UploadFile = File(...), enabled_stages: Optional[str] = Form(None)):
    """
    Multipart video upload.
    Validates file format and video stream readability, saves to disk,
    and automatically triggers the background analysis pipeline.

    enabled_stages (ad-hoc, post-LEVEL 16): optional JSON-encoded form
    field selecting which pipeline stages run for this job, e.g.
    '{"pose": true, "hand_object": true, "object_detector": false}'.
    Omitted or malformed -> every stage falls back to its own config
    default (exactly today's behavior).
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{suffix}'. Supported formats: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    service = get_analysis_service()
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    if len(content) > service.config.output.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds maximum allowed upload size (2 GB)")

    # Sanitize filename
    safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', Path(file.filename).name)

    # Validate video with cv2.VideoCapture using a temporary file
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
        source_filename=safe_filename,
        file_bytes=content,
        enabled_stages=_parse_enabled_stages(enabled_stages),
    )

    return {
        "analysis_id": analysis_id,
        "filename": safe_filename,
        "status": "QUEUED",
        "message": "Video uploaded successfully. Analysis started automatically.",
    }


@router.post("/analyze-image")
async def analyze_image_endpoint(file: UploadFile = File(...), enabled_stages: Optional[str] = Form(None)):
    """
    Synchronous single-image analysis (ad-hoc, post-LEVEL 16) — "test a
    single image" on the Video Analysis page. Runs the selected stages
    once and returns an annotated image + structured detections
    immediately. No job queue, no polling — deliberately separate from
    /upload's background video-job path (see image_analysis.py's
    docstring for why).
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image format '{suffix}'. Supported formats: {', '.join(ALLOWED_IMAGE_EXTENSIONS)}"
        )

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    frame = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Invalid image: cannot decode file")

    stages = _parse_enabled_stages(enabled_stages) or {}
    if not any(stages.values()):
        raise HTTPException(status_code=400, detail="Select at least one pipeline stage to run")

    result = analyze_image(frame, stages)

    # Ad-hoc: persist so "Test a Single Image" results survive a page
    # refresh and show up in History — previously purely ephemeral.
    try:
        safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', Path(file.filename).name)
        analysis_id = image_analysis_store.save_result(safe_filename, content, suffix, result)
        result["analysis_id"] = analysis_id
    except Exception as e:
        logger.warning(f"Could not persist image analysis: {e!r}")

    return result


@router.get("/images")
async def list_image_analyses():
    """List all past single-image analyses (newest first)."""
    return image_analysis_store.list_results()


@router.get("/images/{analysis_id}")
async def get_image_analysis(analysis_id: str):
    result = image_analysis_store.get_result(analysis_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Image analysis '{analysis_id}' not found")
    return result


@router.get("/images/{analysis_id}/original")
async def get_image_analysis_original(analysis_id: str):
    path = image_analysis_store.get_original_path(analysis_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Original image not found")
    return FileResponse(str(path))


@router.delete("/images/{analysis_id}")
async def delete_image_analysis(analysis_id: str):
    if not image_analysis_store.delete_result(analysis_id):
        raise HTTPException(status_code=404, detail=f"Image analysis '{analysis_id}' not found")
    return {"status": "DELETED", "analysis_id": analysis_id}


@router.get("")
async def list_analyses():
    """List all past video analyses (newest first) with summary metrics."""
    service = get_analysis_service()
    return service.job_store.list_jobs()


@router.get("/{analysis_id}/status")
async def get_analysis_status(analysis_id: str):
    """Poll the real-time processing progress and status of a video analysis job."""
    service = get_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")
    return meta


@router.post("/{analysis_id}/cancel")
async def cancel_analysis(analysis_id: str):
    """Cancel an ongoing video analysis job."""
    service = get_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")
    service.cancel_job(analysis_id)
    return {"status": "CANCELLED", "analysis_id": analysis_id}


@router.get("/{analysis_id}")
async def get_analysis_details(analysis_id: str):
    """Retrieve full summary, events, and markdown report for completed analysis."""
    service = get_analysis_service()
    meta = service.job_store.get_meta(analysis_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")

    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    data_dir = analysis_dir / "data"
    report_dir = analysis_dir / "report"

    summary = {}
    events = []
    report_md = ""

    summary_file = data_dir / "summary.json"
    if summary_file.is_file():
        try:
            with open(summary_file, "r", encoding="utf-8") as f:
                summary = json.load(f)
        except Exception:
            pass

    events_file = data_dir / "events.json"
    if events_file.is_file():
        try:
            with open(events_file, "r", encoding="utf-8") as f:
                events = json.load(f)
        except Exception:
            pass

    report_file = report_dir / "report.md"
    if report_file.is_file():
        try:
            with open(report_file, "r", encoding="utf-8") as f:
                report_md = f.read()
        except Exception:
            pass

    return {
        "meta": meta,
        "summary": summary,
        "events": events,
        "report_md": report_md,
    }


@router.get("/{analysis_id}/timeline")
async def get_analysis_timeline(analysis_id: str, limit: int = 5000, offset: int = 0):
    """Retrieve timeline per-frame detections for all persons."""
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    csv_path = analysis_dir / "data" / "timeline.csv"
    if not csv_path.is_file():
        raise HTTPException(status_code=404, detail="Timeline data not found")

    rows = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            if i < offset:
                continue
            if len(rows) >= limit:
                break
            rows.append(row)

    return {"total_rows": len(rows), "offset": offset, "limit": limit, "rows": rows}


def _read_job_json_artifact(analysis_id: str, filename: str, label: str) -> list:
    """LEVEL 15: read one of the per-job JSON files writer.py::write_all()
    already writes (hand_object.json / contact_events.json /
    object_detections.json — Levels 4/5/6) and return it directly.
    Mirrors get_analysis_timeline's own "read a stored file, return
    JSON" shape. These files have existed since Level 4/5/6 but had
    zero API exposure until now — write_all() only writes them when
    non-empty, so a 404 here can mean either "no such job" or
    "genuinely nothing detected," same ambiguity every other
    only-when-non-empty artifact in this app already has."""
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    json_path = analysis_dir / "data" / filename
    if not json_path.is_file():
        raise HTTPException(status_code=404, detail=f"{label} data not found")
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


@router.get("/{analysis_id}/hand-object")
async def get_analysis_hand_object(analysis_id: str):
    """Per-job hand/object detections (LEVEL 4) — normalized
    HandObjectRecord dicts, one 100DOH call's worth per entry."""
    return {"items": _read_job_json_artifact(analysis_id, "hand_object.json", "Hand/object")}


@router.get("/{analysis_id}/contact-events")
async def get_analysis_contact_events(analysis_id: str):
    """Per-job closed contact events (LEVEL 5) — durable
    ContactEvent intervals for the whole job, from
    ContactEventTracker.finalize()."""
    return {"items": _read_job_json_artifact(analysis_id, "contact_events.json", "Contact events")}


@router.get("/{analysis_id}/object-detections")
async def get_analysis_object_detections(analysis_id: str):
    """Per-job industrial object detections (LEVEL 6) — normalized
    ObjectDetectionRecord dicts."""
    return {"items": _read_job_json_artifact(analysis_id, "object_detections.json", "Object detections")}


@router.get("/{analysis_id}/video")
async def stream_annotated_video(
    analysis_id: str,
    range: Optional[str] = Header(None),
    kind: str = Query("pose", pattern="^(pose|objects)$"),
):
    """
    Streams an output video with HTTP 206 Partial Content Range support to
    ensure seamless HTML5 video player seeking. `kind=pose` (default) is the
    body/pose-skeleton video; `kind=objects` is the object-detection-only
    video — both come from the same upload/job.
    """
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    filename = "annotated.mp4" if kind == "pose" else "objects.mp4"
    video_path = analysis_dir / "output" / filename

    # Fallback to original input if annotated not ready (objects.mp4 has no
    # such fallback — no objects video simply means "not available yet").
    if not video_path.is_file() and kind == "pose":
        input_files = list((analysis_dir / "input").glob("original.*"))
        if input_files:
            video_path = input_files[0]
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
            return StreamingResponse(
                iter_file_range(video_path, start, chunk_size),
                status_code=206,
                headers=headers,
            )

    return FileResponse(
        str(video_path),
        media_type=content_type,
        headers={"Accept-Ranges": "bytes"},
    )


@router.get("/{analysis_id}/snapshot/{name}")
async def get_snapshot(analysis_id: str, name: str):
    """Serves a snapshot image."""
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    safe_name = Path(name).name
    snap_path = analysis_dir / "snapshots" / safe_name
    if not snap_path.is_file():
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return FileResponse(str(snap_path), media_type="image/jpeg")


@router.get("/{analysis_id}/download/{artifact}")
async def download_artifact(analysis_id: str, artifact: str):
    """
    Download specific analysis artifacts:
    annotated | summary | events | timeline | report
    """
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    if not analysis_dir.is_dir():
        raise HTTPException(status_code=404, detail="Analysis not found")

    artifact_map = {
        "annotated": (analysis_dir / "output" / "annotated.mp4", "annotated.mp4", "video/mp4"),
        "objects": (analysis_dir / "output" / "objects.mp4", "objects.mp4", "video/mp4"),
        "summary": (analysis_dir / "data" / "summary.json", "summary.json", "application/json"),
        "events": (analysis_dir / "data" / "events.json", "events.json", "application/json"),
        "timeline": (analysis_dir / "data" / "timeline.csv", "timeline.csv", "text/csv"),
        "report": (analysis_dir / "report" / "report.md", "report.md", "text/markdown"),
    }

    if artifact not in artifact_map:
        raise HTTPException(status_code=400, detail=f"Invalid artifact '{artifact}'. Choose from: {list(artifact_map.keys())}")

    file_path, download_name, media_type = artifact_map[artifact]
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact file '{artifact}' does not exist")

    return FileResponse(
        path=str(file_path),
        filename=f"{analysis_id}_{download_name}",
        media_type=media_type,
    )


@router.delete("/{analysis_id}")
async def delete_analysis(analysis_id: str):
    """Deletes analysis directory, generated video, and all stored data."""
    service = get_analysis_service()
    if analysis_id in ("undefined", "null", ""):
        raise HTTPException(status_code=400, detail="Missing analysis id")
    deleted = service.delete_job(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"status": "DELETED", "analysis_id": analysis_id}


@router.patch("/{analysis_id}")
async def rename_analysis(analysis_id: str, body: dict = Body(...)):
    """Give an analysis a human-friendly name (does not touch the stored file)."""
    service = get_analysis_service()
    name = (body or {}).get("display_name", "")
    if not service.rename_job(analysis_id, name):
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"status": "RENAMED", "analysis_id": analysis_id, "display_name": name}


@router.post("/purge")
async def purge_analyses(body: dict = Body(default={})):
    """Bulk-delete jobs by status. Body: {"statuses": ["CANCELLED", "FAILED"]}."""
    service = get_analysis_service()
    statuses = (body or {}).get("statuses") or ["CANCELLED", "FAILED"]
    removed = service.purge_jobs(statuses)
    return {"status": "PURGED", "removed": removed}


@router.post("/bulk-delete")
async def bulk_delete_analyses(body: dict = Body(...)):
    """Delete a specific set of analyses. Body: {"ids": ["<analysis_id>", ...]}."""
    service = get_analysis_service()
    ids = [str(i) for i in (body or {}).get("ids", []) if i and str(i) not in ("undefined", "null")]
    removed = sum(1 for i in ids if service.delete_job(i))
    return {"status": "DELETED", "removed": removed, "requested": len(ids)}
