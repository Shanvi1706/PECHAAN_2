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


def _parse_backend_keys(raw: Optional[str]) -> Optional[List[str]]:
    """Phase H: the upload/analyze-image form's optional `backends` field —
    a JSON array of backend keys, e.g. '["yolo_world"]', overriding which
    detector(s) run for this job/image only. Same "malformed/empty is no
    override" convention as _parse_enabled_stages above — None means
    "inherit whatever's active in Settings", not "run nothing"."""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(k) for k in parsed]
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def _parse_confidence(raw) -> Optional[float]:
    """Phase J: per-job object-detector confidence override — accepted from
    either a form field (string) or a JSON body field (float/int already).
    Unlike enabled_stages/backends (silently ignored if malformed), an
    explicitly-provided confidence that's unparseable or outside
    config.set_object_detector_confidence()'s own [0.05, 0.95] clamp range
    is rejected with a 400 — a value the user is deliberately tuning
    should never silently do nothing. None/empty means "inherit whatever
    Settings currently has," same convention as the other overrides."""
    if raw is None or raw == '':
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="'confidence' must be a number")
    if not (0.05 <= value <= 0.95):
        raise HTTPException(status_code=400, detail="'confidence' must be between 0.05 and 0.95")
    return value


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_video(
    file: UploadFile = File(...), enabled_stages: Optional[str] = Form(None),
    backends: Optional[str] = Form(None), confidence: Optional[str] = Form(None),
):
    """
    Multipart video upload.
    Validates file format and video stream readability, saves to disk,
    and automatically triggers the background analysis pipeline.

    enabled_stages (ad-hoc, post-LEVEL 16): optional JSON-encoded form
    field selecting which pipeline stages run for this job, e.g.
    '{"pose": true, "hand_object": true, "object_detector": false}'.
    Omitted or malformed -> every stage falls back to its own config
    default (exactly today's behavior).

    backends (Phase H): optional JSON-encoded form field naming exactly
    which detector backend(s) run object detection for THIS job, e.g.
    '["yolo_world"]' to test a single model. Omitted -> inherits whatever
    is toggled active in Settings, exactly today's behavior.

    confidence (Phase J): optional form field overriding the object-
    detector confidence threshold for THIS job only (0.05-0.95). Omitted
    -> inherits whatever Settings currently has.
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
        detector_backends=_parse_backend_keys(backends),
        detector_confidence=_parse_confidence(confidence),
    )

    return {
        "analysis_id": analysis_id,
        "filename": safe_filename,
        "status": "QUEUED",
        "message": "Video uploaded successfully. Analysis started automatically.",
    }


@router.post("/analyze-image")
async def analyze_image_endpoint(
    file: UploadFile = File(...), enabled_stages: Optional[str] = Form(None),
    backends: Optional[str] = Form(None), confidence: Optional[str] = Form(None),
):
    """
    Synchronous single-image analysis (ad-hoc, post-LEVEL 16) — "test a
    single image" on the Video Analysis page. Runs the selected stages
    once and returns an annotated image + structured detections
    immediately. No job queue, no polling — deliberately separate from
    /upload's background video-job path (see image_analysis.py's
    docstring for why).

    backends (Phase H): optional JSON-encoded form field, same as
    /upload's — overrides which detector backend(s) run object detection
    for this one image. Omitted -> inherits whatever's active in Settings.

    confidence (Phase J): optional form field overriding the object-
    detector confidence threshold for this one image (0.05-0.95).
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
    from ..config import get_mp_hand_enabled, get_mp_holistic_enabled
    # MediaPipe stages fall back to the global Settings toggles when absent.
    mp_on = stages.get("mp_hand", get_mp_hand_enabled()) or stages.get("mp_holistic", get_mp_holistic_enabled())
    if not any(stages.values()) and not mp_on:
        raise HTTPException(status_code=400, detail="Select at least one pipeline stage to run")

    backend_keys = _parse_backend_keys(backends)
    conf = _parse_confidence(confidence)
    result = analyze_image(frame, stages, detector_backends=backend_keys, detector_confidence=conf)

    # Ad-hoc: persist so "Test a Single Image" results survive a page
    # refresh and show up in History — previously purely ephemeral.
    try:
        safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', Path(file.filename).name)
        analysis_id = image_analysis_store.save_result(
            safe_filename, content, suffix, result, detector_backends=backend_keys, detector_confidence=conf,
        )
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


@router.post("/images/{analysis_id}/rerun")
async def rerun_image_analysis(analysis_id: str, body: dict = Body(default={})):
    """Phase H: re-runs a past single-image analysis against its retained
    original file — e.g. with a different backend selection — with no
    re-upload needed. Creates a NEW image-analysis record (the source one
    is left untouched); `body.backends` (optional list of backend keys),
    `body.confidence` (Phase J, optional 0.05-0.95 override), and
    `body.enabled_stages` (optional {"pose":..,"hand_object":..,
    "object_detector":..} dict, defaulting to all three, matching the
    original upload's own default) mirror /analyze-image's own fields."""
    original_path = image_analysis_store.get_original_path(analysis_id)
    if original_path is None:
        raise HTTPException(status_code=404, detail="Original image not found for this analysis")

    backend_keys = body.get("backends")
    if backend_keys is not None and not isinstance(backend_keys, list):
        raise HTTPException(status_code=400, detail="'backends' must be a list of backend keys")
    conf = _parse_confidence(body.get("confidence"))

    raw_stages = body.get("enabled_stages")
    if raw_stages is not None and not isinstance(raw_stages, dict):
        raise HTTPException(status_code=400, detail="'enabled_stages' must be an object")
    stages = {str(k): bool(v) for k, v in raw_stages.items()} if raw_stages else {
        "pose": True, "hand_object": True, "object_detector": True,
    }

    content = original_path.read_bytes()
    frame = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Could not decode the stored original image")

    result = analyze_image(frame, stages, detector_backends=backend_keys, detector_confidence=conf)

    source_meta = image_analysis_store.get_result(analysis_id)
    safe_filename = (source_meta or {}).get("source_filename") or original_path.name
    new_analysis_id = image_analysis_store.save_result(
        safe_filename, content, original_path.suffix, result,
        source_analysis_id=analysis_id, detector_backends=backend_keys, detector_confidence=conf,
    )
    result["analysis_id"] = new_analysis_id
    result["source_analysis_id"] = analysis_id
    return result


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


@router.post("/{analysis_id}/rerun", status_code=status.HTTP_201_CREATED)
async def rerun_analysis(analysis_id: str, body: dict = Body(default={})):
    """Phase H: re-runs an already-uploaded video against its retained
    input/original.<ext> file — e.g. with a different backend selection —
    without a fresh upload. Creates a brand-new job; the source job's own
    results/history are left completely untouched. `body.backends`
    (optional list of backend keys), `body.confidence` (Phase J, optional
    0.05-0.95 override), and `body.enabled_stages` (optional per-stage
    override dict) mirror /upload's own fields."""
    service = get_analysis_service()
    source_meta = service.job_store.get_meta(analysis_id)
    if not source_meta:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found")

    backend_keys = body.get("backends")
    if backend_keys is not None and not isinstance(backend_keys, list):
        raise HTTPException(status_code=400, detail="'backends' must be a list of backend keys")
    conf = _parse_confidence(body.get("confidence"))
    raw_stages = body.get("enabled_stages")
    if raw_stages is not None and not isinstance(raw_stages, dict):
        raise HTTPException(status_code=400, detail="'enabled_stages' must be an object")
    # Default to whatever stages the SOURCE job itself ran — a faithful
    # "run this video again," not a silent fall-back to the pipeline's own
    # config default (object_detector: off), which would make every
    # backend selection here look like it found nothing. Every real upload
    # already records its own enabled_stages (see /upload); a pre-existing
    # job with none recorded falls back to "run everything," same as a
    # fresh upload's own default.
    if raw_stages:
        enabled_stages = {str(k): bool(v) for k, v in raw_stages.items()}
    else:
        enabled_stages = source_meta.get("enabled_stages") or {
            "pose": True, "hand_object": True, "object_detector": True,
        }

    try:
        new_analysis_id = service.resubmit_job(
            analysis_id, backend_keys=backend_keys, enabled_stages=enabled_stages,
            detector_confidence=conf,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Original video not found for this analysis")

    return {
        "analysis_id": new_analysis_id,
        "source_analysis_id": analysis_id,
        "status": "QUEUED",
        "message": "Re-run started.",
    }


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
        # Phase D: [] for any job before this phase, or one whose
        # object-detector stage was disabled — the frontend renders no
        # per-model tabs in either case, same as today.
        "detector_backends": _get_job_detector_backends(analysis_id),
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


def _get_job_detector_backends(analysis_id: str) -> list:
    """Phase D: the backend list a job actually ran with (snapshotted once
    at job start by pipeline.py, written immediately so even a cancelled
    job has it) — `[{"key","name","primary"}, ...]`, or `[]` for a job
    that predates this phase, or one whose object-detector stage was
    disabled. Used to validate a `?backend=` query param against what
    this SPECIFIC job actually ran, not whatever Settings says right now
    (which may have changed since)."""
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    path = analysis_dir / "data" / "detector_backends.json"
    if not path.is_file():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _resolve_backend_param(analysis_id: str, backend: Optional[str]) -> tuple:
    """Shared validation for the `?backend=` param on the video/object-
    detections endpoints below. Returns (is_primary, backend_key) —
    `backend=None` (the default, and every pre-Phase-D job) means "use
    the legacy unsuffixed file," which is also what a job's own PRIMARY
    backend already writes to. Raises 404 if `backend` names a key this
    specific job never ran."""
    if backend is None:
        return True, None
    backends = _get_job_detector_backends(analysis_id)
    matches = [b for b in backends if b.get("key") == backend]
    if not matches:
        raise HTTPException(status_code=404, detail=f"This analysis did not run backend '{backend}'")
    return bool(matches[0].get("primary")), backend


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


@router.get("/{analysis_id}/mp-landmarks")
async def get_analysis_mp_landmarks(analysis_id: str):
    """Per-job MediaPipe Hand / Holistic Landmarker samples. Either list is
    empty when that stage was off or found nothing."""
    service = get_analysis_service()
    data_dir = service.job_store.get_analysis_dir(analysis_id) / "data"
    out = {}
    for key, name in (("hands", "mp_hands.json"), ("holistic", "mp_holistic.json")):
        p = data_dir / name
        out[key] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
    return out


@router.get("/{analysis_id}/contact-events")
async def get_analysis_contact_events(analysis_id: str):
    """Per-job closed contact events (LEVEL 5) — durable
    ContactEvent intervals for the whole job, from
    ContactEventTracker.finalize()."""
    return {"items": _read_job_json_artifact(analysis_id, "contact_events.json", "Contact events")}


@router.get("/{analysis_id}/object-detections")
async def get_analysis_object_detections(analysis_id: str, backend: Optional[str] = None):
    """Per-job industrial object detections (LEVEL 6) — normalized
    ObjectDetectionRecord dicts. Phase D: pass `?backend=<key>` to read a
    specific non-primary backend's own results (each detection's
    detected_by is always exactly that one key — this endpoint never
    merges across models); omit it for the legacy/primary file, same as
    every job before this phase."""
    is_primary, key = _resolve_backend_param(analysis_id, backend)
    filename = "object_detections.json" if is_primary else f"object_detections_{key}.json"
    return {"items": _read_job_json_artifact(analysis_id, filename, "Object detections")}


@router.get("/{analysis_id}/video")
async def stream_annotated_video(
    analysis_id: str,
    range: Optional[str] = Header(None),
    kind: str = Query("pose", pattern="^(pose|objects)$"),
    backend: Optional[str] = None,
):
    """
    Streams an output video with HTTP 206 Partial Content Range support to
    ensure seamless HTML5 video player seeking. `kind=pose` (default) is the
    body/pose-skeleton video; `kind=objects` is the object-detection-only
    video — both come from the same upload/job. Phase D: when `kind=objects`,
    an optional `backend=<key>` selects a specific non-primary model's own
    video (validated against what this job actually ran); omitted, it's the
    legacy/primary file, same as every job before this phase. `backend` is
    ignored for `kind=pose` — there's only ever one pose video per job.
    """
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    if kind == "pose":
        filename = "annotated.mp4"
    else:
        is_primary, key = _resolve_backend_param(analysis_id, backend)
        filename = "objects.mp4" if is_primary else f"objects_{key}.mp4"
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
    # Phase D: every non-primary backend this job actually ran gets its own
    # downloadable video, same as "objects" already is for the primary one.
    for b in _get_job_detector_backends(analysis_id):
        if not b.get("primary"):
            key = b["key"]
            artifact_map[f"objects_{key}"] = (
                analysis_dir / "output" / f"objects_{key}.mp4", f"objects_{key}.mp4", "video/mp4",
            )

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
