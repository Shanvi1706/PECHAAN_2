"""
SAM 3 concept-search service (PECHAAN 2.0 — OPTIONAL, on-demand).

Wraps Meta's Segment Anything Model 3 for a single job: given an image + a short
text phrase ("person lying down", "person on phone", ...), return the matching
person masks/boxes/scores. This is a *perception* helper for human review — it is
NOT part of the live pipeline and NOT an activity classifier.

Everything is lazy: no torch/sam3 import until the user actually runs a query, and
every failure (not installed / not authenticated / no weights) degrades to a clear
status message instead of a crash.

Setup: see README "Third-Party Models — SAM 3".
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Optional

from ..config import logger

_lock = threading.Lock()
_state: Dict[str, Any] = {"model": None, "processor": None, "version": None, "device": None, "error": None}

# curated prompt chips surfaced in the UI
PROMPT_CHIPS = [
    "person lying down",
    "person on a phone",
    "person sleeping",
    "person sitting on the floor",
    "person smoking",
    "person",
]


def _pick_device() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def status() -> Dict[str, Any]:
    """Cheap capability probe — never imports torch heavily, never builds the model."""
    info: Dict[str, Any] = {
        "installed": False,
        "authenticated": False,
        "loaded": _state["model"] is not None,
        "version": _state["version"],
        "device": _state["device"] or _pick_device(),
        "chips": PROMPT_CHIPS,
        "error": _state["error"],
        "note": None,
    }
    try:
        import importlib.util
        info["installed"] = (
            importlib.util.find_spec("sam3") is not None
            and importlib.util.find_spec("torch") is not None
        )
    except Exception:
        info["installed"] = False
    if not info["installed"]:
        info["note"] = "SAM 3 not installed. See README → Third-Party Models."
        return info
    # auth: a token in env or the HF cache login
    try:
        from huggingface_hub import get_token
        info["authenticated"] = bool(get_token() or os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN"))
    except Exception:
        info["authenticated"] = bool(os.getenv("HF_TOKEN"))
    if not info["authenticated"]:
        info["note"] = "Accept the SAM license on huggingface.co/facebook/sam3 and run `hf auth login`."
    if info["device"] != "cuda":
        info["note"] = (info["note"] + "  " if info["note"] else "") + \
            f"Running on {info['device']} — expect a few seconds per query (no NVIDIA GPU)."
    return info


def _ensure_model(version: str = "sam3"):
    """Build + cache the model for `version` ('sam3' | 'sam3.1'). Raises on failure."""
    with _lock:
        if _state["model"] is not None and _state["version"] == version:
            return _state["model"], _state["processor"]

        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
        import torch
        from sam3.model_builder import build_sam3_image_model
        from sam3.model.sam3_image_processor import Sam3Processor

        device = _pick_device()
        logger.info(f"SAM 3: building image model ({version}) on {device} — first call downloads weights (~2-4 GB)")
        t0 = time.time()
        # builder only .cuda()s for device=='cuda'; move to mps/cpu ourselves
        model = build_sam3_image_model(device="cuda" if device == "cuda" else "cpu",
                                       load_from_HF=True)
        if device == "mps":
            try:
                model = model.to("mps")
            except Exception as e:
                logger.warning(f"SAM 3: .to('mps') failed ({e}) — falling back to CPU")
                device = "cpu"
        processor = Sam3Processor(model, device=device, confidence_threshold=0.5)
        _state.update(model=model, processor=processor, version=version, device=device, error=None)
        logger.info(f"SAM 3: model ready in {time.time() - t0:.1f}s")
        return model, processor


def _masks_to_polygons(mask_bool, max_points: int = 60) -> List[List[List[int]]]:
    """One binary mask -> list of simplified [x,y] polygons for canvas drawing."""
    import cv2
    import numpy as np
    m = (mask_bool.astype(np.uint8) * 255)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out: List[List[List[int]]] = []
    for c in cnts:
        if cv2.contourArea(c) < 40:
            continue
        eps = 0.004 * cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
        if len(approx) > max_points:
            step = len(approx) / max_points
            approx = approx[[int(i * step) for i in range(max_points)]]
        out.append([[int(x), int(y)] for x, y in approx])
    return out


def segment(image_bgr, prompt: str, version: str = "sam3", max_dets: int = 40) -> Dict[str, Any]:
    """Run one concept query. `image_bgr` is an OpenCV BGR ndarray."""
    import cv2
    import numpy as np
    from PIL import Image

    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("empty prompt")

    _, processor = _ensure_model(version)
    h, w = image_bgr.shape[:2]
    pil = Image.fromarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))

    t0 = time.time()
    st = processor.set_image(pil)
    st = processor.set_text_prompt(prompt, st)
    elapsed = round((time.time() - t0) * 1000)

    boxes = st.get("boxes")
    scores = st.get("scores")
    masks = st.get("masks")
    dets: List[Dict[str, Any]] = []
    if boxes is not None and len(boxes) > 0:
        b = boxes.detach().float().cpu().numpy()
        s = scores.detach().float().cpu().numpy() if scores is not None else np.ones(len(b))
        order = np.argsort(-s)[:max_dets]
        m = masks.detach().cpu().numpy() if masks is not None else None
        for i in order:
            x1, y1, x2, y2 = [float(v) for v in b[i]]
            d = {
                "box": [max(0, x1), max(0, y1), min(w, x2), min(h, y2)],
                "score": round(float(s[i]), 3),
                "polygons": [],
            }
            if m is not None and i < len(m):
                d["polygons"] = _masks_to_polygons(m[i])
            dets.append(d)

    return {
        "prompt": prompt,
        "version": version,
        "device": _state["device"],
        "image_w": w,
        "image_h": h,
        "count": len(dets),
        "elapsed_ms": elapsed,
        "detections": dets,
    }


def reset():
    with _lock:
        _state.update(model=None, processor=None, version=None, device=None, error=None)
