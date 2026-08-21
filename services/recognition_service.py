"""
Recognition service — thin wrapper over the shared InsightFace engine.

Uses the recognition model from the active model pack (``buffalo_sc`` by
default → ArcFace ``w600k_mbf``, 512-D). Loading the *same* FaceAnalysis app as
the detector means detection and recognition share one warm model in memory and
one execution-provider configuration (CUDA-first, CPU fallback).

All embeddings are L2-normalised before storage and comparison, so cosine
similarity between two stored vectors == ``np.dot(a, b)``.
"""
import cv2
import numpy as np

from ..config import SIMILARITY_THRESHOLD, logger
from . import face_engine


# ── Recognizer ────────────────────────────────────────────────────────────────

class BuffaloRecognizer:
    """Embeds an aligned face crop using the shared engine's ArcFace model."""

    def get_embedding(self, face_img: np.ndarray) -> np.ndarray:
        """Return an L2-normalised 512-D embedding for an aligned face crop."""
        rec = face_engine.recognition_model()
        face = cv2.resize(face_img, (112, 112))
        feat = rec.get_feat(face)            # (1, 512), un-normalised
        return face_engine.l2_normalize(feat).squeeze()


_recognizer_singleton: BuffaloRecognizer | None = None


def get_recognizer() -> BuffaloRecognizer:
    """Return the shared recognizer (cached module-level singleton)."""
    global _recognizer_singleton
    if _recognizer_singleton is None:
        # Touch the engine so a missing model pack fails fast and clearly.
        face_engine.recognition_model()
        _recognizer_singleton = BuffaloRecognizer()
        logger.info('Recognizer ready (shared engine: %s)', face_engine.model_pack())
    return _recognizer_singleton


def loaded_model_name() -> str:
    """Human-readable name of the active recognition model pack."""
    if _recognizer_singleton is None and not face_engine.is_loaded():
        return 'not loaded'
    return face_engine.model_pack()


# ── Matching ──────────────────────────────────────────────────────────────────

def match_embedding(
    query_emb: np.ndarray,
    stored_embeddings: dict,   # {person_id: [np.ndarray]}
    persons_map: dict,          # {person_id: str name}
    threshold: float = SIMILARITY_THRESHOLD,
) -> tuple:
    """
    Compare query_emb against every stored embedding.
    Returns (person_id, name, similarity, status)
    status: 'known' | 'uncertain' | 'unknown'

    Both query_emb and stored vectors must be L2-normalised.
    Cosine sim == np.dot for unit vectors.
    """
    best_id, best_name, best_sim = None, None, 0.0

    for pid, embs in stored_embeddings.items():
        name = persons_map.get(pid)
        if not name:
            continue
        for emb in embs:
            sim = float(np.dot(query_emb, emb))
            if sim > best_sim:
                best_sim = sim
                best_id   = pid
                best_name = name

    uncertain_floor = threshold - 0.08

    if best_sim >= threshold and best_name:
        return best_id, best_name, best_sim, 'known'
    if best_sim >= uncertain_floor and best_name:
        return best_id, best_name, best_sim, 'uncertain'
    return None, None, best_sim, 'unknown'


# ── Helpers ───────────────────────────────────────────────────────────────────

def _l2_norm(arr: np.ndarray) -> np.ndarray:
    """Back-compat shim — prefer face_engine.l2_normalize."""
    return face_engine.l2_normalize(arr)


# Back-compat alias so older imports (FaceRecognizer) keep resolving.
class FaceRecognizer(BuffaloRecognizer):
    def embed(self, face_img: np.ndarray) -> np.ndarray:
        return self.get_embedding(face_img)
