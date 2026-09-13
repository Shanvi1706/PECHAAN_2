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
from dataclasses import dataclass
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
