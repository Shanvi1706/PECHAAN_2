"""
SAM 3 concept-search router (PECHAAN 2.0 — optional, on-demand).

  GET  /api/sam3/status                     capability probe (installed / authed / device)
  POST /api/sam3/segment                    run one text-prompt query on a frame

The POST body picks a frame from one of:
  - an uploaded image           (multipart 'file')
  - {"source":"analysis","analysis_id":..., "timestamp": 12.3}
  - {"source":"snapshot","path":"activity_snapshots/…"}   (a Daily-Review crop)
plus 'prompt' and optional 'version' ("sam3" | "sam3.1").
"""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from ..config import STORAGE_DIR, logger
from ..services import sam3_service

router = APIRouter(prefix="/api/sam3", tags=["sam3"])
_pool = ThreadPoolExecutor(max_workers=1)  # one heavy query at a time


@router.get("/status")
async def sam3_status():
    return await run_in_threadpool(sam3_service.status)


def _frame_from_analysis(analysis_id: str, ts: float) -> np.ndarray:
    aid = Path(analysis_id).name  # traversal guard
    base = STORAGE_DIR / "analyses" / aid
    for rel in ("output/annotated.mp4", "output/web_annotated.mp4"):
        p = base / rel
        if p.is_file():
            vid = p
            break
    else:
        ins = list((base / "input").glob("*")) if (base / "input").is_dir() else []
        if not ins:
            raise HTTPException(404, "analysis video not found")
        vid = ins[0]
    cap = cv2.VideoCapture(str(vid))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(ts)) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok or frame is None:
            raise HTTPException(422, "could not read a frame from the analysis video")
        return frame
    finally:
        cap.release()


def _frame_from_snapshot(rel_path: str) -> np.ndarray:
    rel = Path(rel_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise HTTPException(400, "bad snapshot path")
    p = (STORAGE_DIR / rel).resolve()
    if not str(p).startswith(str(STORAGE_DIR.resolve())) or not p.is_file():
        raise HTTPException(404, "snapshot not found")
    img = cv2.imread(str(p))
    if img is None:
        raise HTTPException(422, "snapshot unreadable")
    return img


@router.post("/segment")
async def sam3_segment(
    prompt: str = Form(...),
    version: str = Form("sam3"),
    body: Optional[str] = Form(None),   # JSON string for the non-file sources
    file: Optional[UploadFile] = File(None),
):
    st = sam3_service.status()
    if not st["installed"]:
        raise HTTPException(503, st.get("note") or "SAM 3 not installed")
    if not st["authenticated"]:
        raise HTTPException(401, st.get("note") or "SAM 3 not authenticated")
    if not st.get("usable", True):
        raise HTTPException(503, st.get("note") or "SAM 3 needs an NVIDIA CUDA GPU")

    if file is not None:
        raw = await file.read()
        frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise HTTPException(422, "uploaded file is not an image")
    else:
        try:
            spec = json.loads(body or "{}")
        except json.JSONDecodeError:
            raise HTTPException(400, "body must be JSON")
        src = spec.get("source")
        if src == "analysis":
            frame = _frame_from_analysis(spec["analysis_id"], spec.get("timestamp", 0))
        elif src == "snapshot":
            frame = _frame_from_snapshot(spec["path"])
        else:
            raise HTTPException(400, "provide a file, or body.source = analysis|snapshot")

    try:
        result = await run_in_threadpool(sam3_service.segment, frame, prompt, version)
    except Exception as e:
        logger.warning(f"SAM 3 segment failed: {e!r}")
        raise HTTPException(500, f"SAM 3 inference failed: {e}")
    return result
