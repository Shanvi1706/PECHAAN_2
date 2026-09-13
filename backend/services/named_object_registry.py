"""
named_object_registry — create/list/match named objects (ad-hoc, post-
LEVEL 16). The object equivalent of storage_service.py (store/load
FaceEmbedding) + recognition_service.py (match_embedding), retargeted at
NamedObject/NamedObjectEmbedding.

A module-level cache of {named_object_id: [np.ndarray]} is kept, refreshed
on write — mirrors worker_identity_link.py's own "genuinely global,
cross-instance" precedent, since this registry is read from both the live
camera pipeline (camera_service.py) and the offline video-analysis
pipeline (video_analysis/pipeline.py) as well as the synchronous
analyze-image endpoint, all in different threads.

Every embedding must already be L2-normalized (both
ReIDExtractorAdapter.extract() and ObjectEmbeddingExtractorAdapter.extract()
guarantee this) so cosine similarity == np.dot, same convention
recognition_service.match_embedding() relies on.
"""
import threading
from typing import Dict, List, Optional

import numpy as np

from ..database import get_session
from ..models import NamedObject, NamedObjectEmbedding

_cache: Dict[int, List[np.ndarray]] = {}
_names: Dict[int, str] = {}
_cache_lock = threading.Lock()
_cache_loaded = False


def _ensure_cache_loaded() -> None:
    global _cache_loaded
    if _cache_loaded:
        return
    with _cache_lock:
        if _cache_loaded:
            return
        _reload_cache_locked()
        _cache_loaded = True


def _reload_cache_locked() -> None:
    db = get_session()
    try:
        _cache.clear()
        _names.clear()
        for obj in db.query(NamedObject).all():
            _names[obj.id] = obj.name
        for emb in db.query(NamedObjectEmbedding).all():
            arr = np.frombuffer(emb.embedding, dtype=np.float32)
            _cache.setdefault(emb.named_object_id, []).append(arr)
    finally:
        db.close()


def refresh_cache() -> None:
    """Force a reload from disk — call after any write below, mirrors
    every other module-level cache's own refresh-on-write convention."""
    global _cache_loaded
    with _cache_lock:
        _reload_cache_locked()
        _cache_loaded = True


def create_named_object(
    name: str, embedding: np.ndarray, notes: Optional[str] = None, source_image_path: Optional[str] = None,
) -> dict:
    db = get_session()
    try:
        obj = NamedObject(name=name.strip()[:200], notes=notes)
        db.add(obj)
        db.commit()
        db.refresh(obj)
        emb_row = NamedObjectEmbedding(
            named_object_id=obj.id,
            embedding=embedding.astype(np.float32).tobytes(),
            source_image_path=source_image_path,
        )
        db.add(emb_row)
        db.commit()
        result = {"id": obj.id, "name": obj.name, "notes": obj.notes, "embedding_count": 1}
    finally:
        db.close()
    refresh_cache()
    return result


def add_embedding(named_object_id: int, embedding: np.ndarray, source_image_path: Optional[str] = None) -> bool:
    """Reinforcement — add another reference photo of the same object."""
    db = get_session()
    try:
        obj = db.query(NamedObject).filter(NamedObject.id == named_object_id).first()
        if obj is None:
            return False
        db.add(NamedObjectEmbedding(
            named_object_id=named_object_id,
            embedding=embedding.astype(np.float32).tobytes(),
            source_image_path=source_image_path,
        ))
        db.commit()
    finally:
        db.close()
    refresh_cache()
    return True


def list_named_objects() -> List[dict]:
    db = get_session()
    try:
        objs = db.query(NamedObject).order_by(NamedObject.created_at.desc()).all()
        return [
            {
                "id": o.id,
                "name": o.name,
                "notes": o.notes,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "embedding_count": len(o.embeddings),
            }
            for o in objs
        ]
    finally:
        db.close()


def delete_named_object(named_object_id: int) -> bool:
    db = get_session()
    try:
        obj = db.query(NamedObject).filter(NamedObject.id == named_object_id).first()
        if obj is None:
            return False
        db.delete(obj)
        db.commit()
    finally:
        db.close()
    refresh_cache()
    return True


def match_embedding(query_emb: np.ndarray, threshold: Optional[float] = None) -> Optional[dict]:
    """Compare query_emb (L2-normalized) against every stored named-object
    embedding via cosine similarity. Returns {"named_object_id", "name",
    "confidence"} for the best match at or above threshold, else None —
    mirrors recognition_service.match_embedding()'s convention, simplified
    to a single best-match-or-none (no 'uncertain' tier, since this is
    disclosed as approximate already)."""
    if threshold is None:
        from ..config import NAMED_OBJECT_MATCH_THRESHOLD
        threshold = NAMED_OBJECT_MATCH_THRESHOLD

    _ensure_cache_loaded()
    best_id, best_sim = None, 0.0
    with _cache_lock:
        for oid, embs in _cache.items():
            for emb in embs:
                sim = float(np.dot(query_emb, emb))
                if sim > best_sim:
                    best_sim, best_id = sim, oid
        name = _names.get(best_id) if best_id is not None else None

    if best_id is not None and best_sim >= threshold and name:
        return {"named_object_id": best_id, "name": name, "confidence": round(best_sim, 3)}
    return None


def annotate_objects(records: List, frame: np.ndarray) -> None:
    """Mutates `records` (ObjectDetectionRecord-like — anything with a
    `.bbox` and settable `.matched_name`/`.matched_confidence`) in place:
    crops each record's bbox out of `frame`, embeds every crop in one
    batched forward pass (mirrors ReID's own batching precedent from
    LEVEL 13), and fills in a match when one clears
    NAMED_OBJECT_MATCH_THRESHOLD. Shared by camera_service.py (live),
    video_analysis/pipeline.py (offline), and the synchronous
    analyze-image endpoint — one place this crop/embed/match sequence
    lives, instead of three copies. Never raises — the caller decides
    whether/when to call this (gated by OBJECT_NAMING_ENABLED + an
    interval), same convention as every other optional pipeline stage."""
    from .adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter, is_available

    if not records or not is_available():
        return
    try:
        h, w = frame.shape[:2]
        crops, valid_records = [], []
        for rec in records:
            x1, y1, x2, y2 = [int(c) for c in rec.bbox]
            cx1, cy1 = max(0, x1), max(0, y1)
            cx2, cy2 = min(w, x2), min(h, y2)
            if cx2 - cx1 < 8 or cy2 - cy1 < 8:
                continue
            crops.append(frame[cy1:cy2, cx1:cx2])
            valid_records.append(rec)
        if not crops:
            return
        embeddings = ObjectEmbeddingExtractorAdapter.get().extract_batch(crops)
        for rec, emb in zip(valid_records, embeddings):
            match = match_embedding(emb)
            if match:
                rec.matched_name = match["name"]
                rec.matched_confidence = match["confidence"]
    except Exception:
        pass
