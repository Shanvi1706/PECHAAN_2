"""
Cross-camera worker handoff engine (LEVEL 12) — the "handoff rules"
build item and the exit criterion's literal wording: "a worker moving
between overlapping cameras can maintain a consistent global worker
association when evidence is sufficient."

Module-level, process-wide state — mirrors feature_cache.py's own
"genuinely global, cross-instance" precedent (the only prior module
that needed this shape), because handoff is inherently cross-camera,
unlike every per-camera tracker built so far (StationDwellTracker,
FactoryStateTracker, FactoryStateSmoother, ...).

Purely additive: nothing here rewrites any existing worker_track_id or
person_id field anywhere. A worker's "global identity" across cameras
stays a resolvable relationship (a confirmed link record pointing back
to the other camera's track_id) rather than a new id retrofitted onto
every existing system.

A single public entry point, observe(), does both jobs a naive
exit/entry split would need two calls for: a worker's point inside a
configured overlap zone is symmetric evidence — it's simultaneously a
candidate to resolve against the OTHER camera's pending observations,
and a fresh observation for the OTHER camera to resolve against later.
Treating both directions the same way avoids needing to know a priori
whether a given tick is "arriving" or "departing."
"""
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

Point = Tuple[float, float]

_MAX_PENDING_PER_CAMERA = 50
_MAX_CONFIRMED_LINKS = 200


@dataclass
class _PendingObservation:
    camera_id: Any
    track_id: Any
    point: Point
    embedding: Optional[np.ndarray]
    person_id: Optional[Any]
    timestamp: float


_pending_by_camera: Dict[Any, List[_PendingObservation]] = {}
_confirmed_links: List[dict] = []
_lock = threading.Lock()


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))


def _score(
    candidate: _PendingObservation, embedding: Optional[np.ndarray], person_id: Optional[Any],
    now: float, max_gap: float,
) -> Dict[str, Any]:
    time_gap = max(0.0, now - candidate.timestamp)
    recency = max(0.0, 1.0 - time_gap / max_gap) if max_gap > 0 else 0.0
    identity_match = person_id is not None and candidate.person_id is not None and person_id == candidate.person_id

    appearance = None
    if embedding is not None and candidate.embedding is not None:
        appearance = _cosine_similarity(embedding, candidate.embedding)

    if appearance is not None:
        confidence = 0.4 * recency + 0.6 * max(0.0, appearance)
    else:
        confidence = 0.3 * recency  # pure timing alone is deliberately insufficient

    evidence = [{"feature": "time_gap_seconds", "value": round(time_gap, 2)}]
    if appearance is not None:
        evidence.append({"feature": "appearance_cosine_similarity", "value": round(appearance, 3)})
    if identity_match:
        confidence = max(confidence, 0.9)
        evidence.append({"feature": "person_id_match", "value": True})

    return {"confidence": round(confidence, 3), "evidence": evidence, "time_gap": time_gap}


def observe(
    camera_id: Any,
    track_id: Any,
    point: Point,
    overlaps: List[dict],
    embedding: Optional[np.ndarray] = None,
    person_id: Optional[Any] = None,
    now: Optional[float] = None,
    min_confidence: float = 0.55,
) -> Optional[dict]:
    """Call once per worker per tick whose point falls inside a
    configured overlap zone for `camera_id` (the caller does the
    zone-membership check — this function doesn't know about geometry).
    Returns a confirmed link dict, or None when no pending observation
    from an overlapping camera meets `min_confidence` — the literal
    "when evidence is sufficient" exit criterion."""
    now = now if now is not None else time.time()
    relevant = [o for o in overlaps if camera_id in (o["camera_a_id"], o["camera_b_id"])]
    if not relevant:
        return None

    result = None
    with _lock:
        for overlap in relevant:
            other_camera = overlap["camera_b_id"] if camera_id == overlap["camera_a_id"] else overlap["camera_a_id"]
            max_gap = overlap.get("max_handoff_seconds", 8.0)
            pending = _pending_by_camera.get(other_camera, [])

            best_candidate, best_score = None, None
            for candidate in pending:
                if now - candidate.timestamp > max_gap:
                    continue
                score = _score(candidate, embedding, person_id, now, max_gap)
                if best_score is None or score["confidence"] > best_score["confidence"]:
                    best_candidate, best_score = candidate, score

            if result is None and best_candidate is not None and best_score["confidence"] >= min_confidence:
                result = {
                    "linked_from": {"camera_id": other_camera, "track_id": best_candidate.track_id},
                    "linked_to": {"camera_id": camera_id, "track_id": track_id},
                    "confidence": best_score["confidence"],
                    "evidence": best_score["evidence"],
                    "timestamp": now,
                }
                pending.remove(best_candidate)
                _confirmed_links.append(result)
                if len(_confirmed_links) > _MAX_CONFIRMED_LINKS:
                    del _confirmed_links[: len(_confirmed_links) - _MAX_CONFIRMED_LINKS]

        own_pending = _pending_by_camera.setdefault(camera_id, [])
        own_pending[:] = [p for p in own_pending if p.track_id != track_id]
        own_pending.append(
            _PendingObservation(
                camera_id=camera_id, track_id=track_id, point=point,
                embedding=embedding, person_id=person_id, timestamp=now,
            )
        )
        if len(own_pending) > _MAX_PENDING_PER_CAMERA:
            del own_pending[: len(own_pending) - _MAX_PENDING_PER_CAMERA]

    return result


def get_recent_links(limit: int = 50) -> List[dict]:
    """The most recent confirmed handoff links (newest last)."""
    with _lock:
        return list(_confirmed_links[-limit:])


def clear() -> None:
    """Drops everything — for tests, mirrors every other module-level
    cache's reset()."""
    global _pending_by_camera, _confirmed_links
    with _lock:
        _pending_by_camera = {}
        _confirmed_links = []
