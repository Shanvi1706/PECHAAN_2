"""
image_analysis_store.py — ad-hoc: persistence for single-image "Test a
Single Image" results. Previously analyze_image() was purely synchronous
and stateless (by design — no job queue for a single frame), which also
meant its results vanished the moment the page was closed or refreshed,
with no history at all. This gives each image analysis a durable record
— mirrors JobStore's own filesystem-backed shape (one directory per
analysis, a meta.json, list/get/delete), simplified since there's no
job lifecycle (status/progress/cancel) to track — a single image result
is either fully saved or it doesn't exist.
"""
import base64
import datetime
import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

STORAGE_ROOT = Path("storage/image_analyses")


def _dir(analysis_id: str) -> Path:
    return STORAGE_ROOT / analysis_id


def save_result(
    source_filename: str,
    original_bytes: bytes,
    original_ext: str,
    result: Dict[str, Any],
    source_analysis_id: Optional[str] = None,
    detector_backends: Optional[List[str]] = None,
    detector_confidence: Optional[float] = None,
) -> str:
    """Persists one analyze_image() result: the original upload, the
    annotated PNG (decoded from result's base64), and a meta.json with
    the structured detections + timestamps. Returns the new analysis_id.

    Phase H: `source_analysis_id` (set only on a re-run, for provenance)
    and `detector_backends` (which backend(s) this analysis actually ran,
    when an explicit selection was made) are optional extra meta fields —
    a schema-less dict, so adding them needs no migration. Phase J:
    `detector_confidence` is the same kind of optional extra, recording
    the confidence threshold this analysis actually used when it was
    explicitly overridden."""
    now = datetime.datetime.now()
    analysis_id = f"{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    d = _dir(analysis_id)
    d.mkdir(parents=True, exist_ok=True)

    safe_ext = original_ext if original_ext.startswith(".") else f".{original_ext}"
    (d / f"original{safe_ext}").write_bytes(original_bytes)

    annotated_b64 = result.get("annotated_image_b64")
    if annotated_b64:
        (d / "annotated.png").write_bytes(base64.b64decode(annotated_b64))

    meta = {
        "analysis_id": analysis_id,
        "source_filename": source_filename,
        "created_at": now.isoformat(),
        "pose_detections": result.get("pose_detections", []),
        "hand_object_detections": result.get("hand_object_detections", []),
        "object_detections": result.get("object_detections", []),
    }
    if source_analysis_id:
        meta["source_analysis_id"] = source_analysis_id
    if detector_confidence is not None:
        meta["detector_confidence"] = detector_confidence
    if detector_backends is not None:
        meta["detector_backends"] = detector_backends
    (d / "meta.json").write_text(json.dumps(meta, indent=2))
    return analysis_id


def list_results() -> List[Dict[str, Any]]:
    """Newest first — summary only (no detection payload), mirrors
    JobStore.list_jobs()'s own "headline numbers only" shape."""
    if not STORAGE_ROOT.is_dir():
        return []
    items = []
    for d in STORAGE_ROOT.iterdir():
        if not d.is_dir():
            continue
        meta_path = d / "meta.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            continue
        items.append({
            "analysis_id": meta.get("analysis_id", d.name),
            "source_filename": meta.get("source_filename"),
            "created_at": meta.get("created_at"),
            "object_count": len(meta.get("object_detections", [])),
            "person_count": len(meta.get("pose_detections", [])),
            "hand_count": len(meta.get("hand_object_detections", [])),
        })
    items.sort(key=lambda i: i.get("created_at") or "", reverse=True)
    return items


def get_result(analysis_id: str) -> Optional[Dict[str, Any]]:
    d = _dir(analysis_id)
    meta_path = d / "meta.json"
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text())
    annotated_path = d / "annotated.png"
    if annotated_path.is_file():
        meta["annotated_image_b64"] = base64.b64encode(annotated_path.read_bytes()).decode("ascii")
    originals = list(d.glob("original.*"))
    meta["has_original"] = bool(originals)
    return meta


def get_original_path(analysis_id: str) -> Optional[Path]:
    d = _dir(analysis_id)
    originals = list(d.glob("original.*"))
    return originals[0] if originals else None


def delete_result(analysis_id: str) -> bool:
    analysis_id = (analysis_id or "").strip().strip("/").split("/")[-1]
    if not analysis_id or analysis_id in (".", ".."):
        return False
    d = _dir(analysis_id)
    if d.is_dir():
        shutil.rmtree(d, ignore_errors=True)
        return True
    return False
