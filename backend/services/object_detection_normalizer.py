"""
Normalizes raw object-detector output into typed records and associates
them with worker tracks / open hand contacts (LEVEL 6).

Mirrors the LEVEL 4 split between adapter (raw model output) and normalizer
(typed, pipeline-agnostic records): backend/services/adapters/object_detector.py
returns RawDetection rows straight from whatever checkpoint is loaded; this
module remaps/filters class names via the config-driven OBJECT_CLASS_MAP and
performs the separate, explicit association step the roadmap's exit
criterion asks for ("can be associated with worker tracks and hands").

Association is nearest-bbox-center-distance, the same pattern already used
by activity_classifier.py's match_face_to_skeleton() — not a new mechanism.

CRITICAL: this module only ever produces evidence (typed records with
optional associations). Nothing here writes to any working/idle state —
that stays activity_classifier.py's/state_machine.py's job, untouched.
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .adapters.object_detector import RawDetection


@dataclass
class ObjectDetectionRecord:
    class_label: str  # after OBJECT_CLASS_MAP remap
    raw_class_name: str  # exactly as the model reported it
    bbox: tuple
    confidence: float
    camera_id: Optional[int]
    timestamp: float
    worker_track_id: Optional[int] = None
    hand_id: Optional[str] = None
    # Ad-hoc, post-LEVEL 16: filled in by named-object re-identification
    # (named_object_registry.match_embedding()) when OBJECT_NAMING_ENABLED —
    # additive, defaults None, no existing consumer breaks.
    matched_name: Optional[str] = None
    matched_confidence: Optional[float] = None
    # Phase C: which open-vocab backend(s) (open_vocab_detector.py backend
    # keys, e.g. "yolo_world") produced this detection. Set by the CALLER
    # right after normalize() returns (not by normalize() itself, which
    # stays single-backend-agnostic and unchanged) — see
    # camera_service.py's _run_object_detector_cycle. A record surviving
    # merge_multi_model_detections() below carries every backend that
    # independently found it. Defaults to empty, not None, so existing
    # single-backend callers (the offline pipeline, until Phase D) that
    # never set this still serialize a valid (empty) list rather than null.
    detected_by: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "class_label": self.class_label,
            "raw_class_name": self.raw_class_name,
            "bbox": [round(float(c), 2) for c in self.bbox],
            "confidence": round(float(self.confidence), 2),
            "camera_id": self.camera_id,
            "timestamp": round(float(self.timestamp), 2),
            "worker_track_id": self.worker_track_id,
            "hand_id": self.hand_id,
            "matched_name": self.matched_name,
            "matched_confidence": self.matched_confidence,
            "detected_by": list(self.detected_by or []),
        }


def _center(bbox: tuple) -> tuple:
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def _distance(a: tuple, b: tuple) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def normalize(
    raw_detections: List[RawDetection],
    camera_id: Optional[int],
    timestamp: float,
    class_map: Optional[Dict[str, str]] = None,
    class_allowlist: Optional[set] = None,
    exclude_classes: Optional[set] = None,
) -> List[ObjectDetectionRecord]:
    """Remap raw class names via class_map (default: OBJECT_CLASS_MAP from
    config — pass explicitly in tests to avoid depending on global config),
    optionally filter to class_allowlist (checked against the REMAPPED
    class_label, the app-facing taxonomy). Unmapped classes pass through
    under their raw name unchanged — this module never drops information
    silently, only on an explicit allowlist/exclude_classes.

    exclude_classes (checked against the REMAPPED class_label, same as
    class_allowlist) is the opposite of an allowlist — every real caller
    in this app passes exclude_classes={'person'}: this app already has
    dedicated, better person-tracking (face detection + pose + ByteTrack),
    so the generic object detector's own 'person' class is pure redundant
    noise for this app's purpose, not a useful "object." Defaults to None
    (no exclusion) so existing tests calling normalize() directly are
    unaffected."""
    if class_map is None:
        from ..config import OBJECT_CLASS_MAP as _default_map

        class_map = _default_map

    records = []
    for det in raw_detections:
        label = class_map.get(det.raw_class_name, det.raw_class_name)
        if class_allowlist is not None and label not in class_allowlist:
            continue
        if exclude_classes is not None and label in exclude_classes:
            continue
        records.append(
            ObjectDetectionRecord(
                class_label=label,
                raw_class_name=det.raw_class_name,
                bbox=det.bbox,
                confidence=det.confidence,
                camera_id=camera_id,
                timestamp=timestamp,
            )
        )
    return records


def associate(
    records: List[ObjectDetectionRecord],
    worker_bboxes: Dict[int, tuple],
    hand_bboxes: Dict[str, tuple],
    max_distance: float,
) -> List[ObjectDetectionRecord]:
    """Mutates and returns records with worker_track_id/hand_id filled in
    where a nearby worker/hand bbox exists within max_distance — both
    independent, optional associations, since many objects (a bin in the
    corner) won't be near anyone."""
    worker_centers = {tid: _center(bb) for tid, bb in worker_bboxes.items()}
    hand_centers = {hid: _center(bb) for hid, bb in hand_bboxes.items()}

    for rec in records:
        oc = _center(rec.bbox)

        best_worker, best_wd = None, max_distance
        for tid, wc in worker_centers.items():
            d = _distance(oc, wc)
            if d <= best_wd:
                best_worker, best_wd = tid, d
        rec.worker_track_id = best_worker

        best_hand, best_hd = None, max_distance
        for hid, hc in hand_centers.items():
            d = _distance(oc, hc)
            if d <= best_hd:
                best_hand, best_hd = hid, d
        rec.hand_id = best_hand

    return records


def _iou(a: tuple, b: tuple) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def merge_multi_model_detections(
    records: List[ObjectDetectionRecord],
    iou_threshold: float = 0.5,
) -> List[ObjectDetectionRecord]:
    """Phase C: when more than one open-vocab backend is active live, each
    produces its own independent detections for the same frame — this
    collapses ones that are clearly the same physical object (same
    REMAPPED class_label, overlapping boxes) into a single record rather
    than showing duplicate boxes/chips. Not a general multi-object
    tracker: a simple greedy single-pass grouping is enough for this
    UI-legibility purpose (spec's own "not cluttered" requirement), not a
    safety-critical association.

    The merged record keeps the highest-confidence group member's
    bbox/confidence, and detected_by becomes the union of the whole
    group's — so "wrench, found by yolo_world and yoloe" reads as one
    entry, not two. Records that don't overlap anything (the common case
    with one active model) pass through unchanged, each still carrying
    its own single-model detected_by from the caller."""
    used = [False] * len(records)
    merged: List[ObjectDetectionRecord] = []

    for i, r in enumerate(records):
        if used[i]:
            continue
        used[i] = True
        group = [r]
        for j in range(i + 1, len(records)):
            if used[j]:
                continue
            other = records[j]
            if other.class_label == r.class_label and _iou(r.bbox, other.bbox) >= iou_threshold:
                group.append(other)
                used[j] = True

        if len(group) == 1:
            merged.append(r)
            continue

        best = max(group, key=lambda g: g.confidence)
        detected_by: List[str] = []
        for g in group:
            for backend in (g.detected_by or []):
                if backend not in detected_by:
                    detected_by.append(backend)
        merged.append(ObjectDetectionRecord(
            class_label=best.class_label,
            raw_class_name=best.raw_class_name,
            bbox=best.bbox,
            confidence=best.confidence,
            camera_id=best.camera_id,
            timestamp=best.timestamp,
            detected_by=detected_by,
        ))

    return merged
