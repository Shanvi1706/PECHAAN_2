"""
Normalizes raw 100DOH output into typed, pipeline-agnostic records (LEVEL 4).

Neither the live camera pipeline nor the offline video-analysis pipeline
needs to know 100DOH's raw column layout, the vendored contact-state/side
integer encoding, or the offset-vector-to-object-linking math — they call
`normalize()` and get back a list of `HandObjectRecord`. This is what makes
the LEVEL 4 exit criterion literal ("pipelines can consume normalized 100DOH
output without needing to know the original model implementation").

`hand_id_local` is a per-call index, not a persistent identity — the same
hand seen across frames is NOT guaranteed the same `hand_id_local` between
calls. Temporal hand/object tracking (persistent ids, contact-duration
events) is LEVEL 5's job; this module only turns one detector call into one
normalized snapshot.
"""
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from .adapters.hand_object_detector import HandObjectDetections

# Ported verbatim from the vendored viz code, the only place this mapping
# exists today: hand_object_detector_pytorch/handobdet/lib/model/utils/
# viz_hand_obj.py:80-84 (state_map2, side_map3). Kept here as plain dicts
# (not imported) so this module has zero import-time dependency on the
# vendored tree's visualization code (PIL/matplotlib) — only the lazy
# filter_object() import below touches the vendored package, and only when
# actually linking a hand to an object.
CONTACT_STATE_LABELS = {0: "N", 1: "S", 2: "O", 3: "P", 4: "F"}
HAND_SIDE_LABELS = {0: "L", 1: "R"}

_REPO_ROOT = Path(__file__).resolve().parents[2]
_HANDOBDET_ROOT = _REPO_ROOT / "hand_object_detector_pytorch"


@dataclass
class HandObjectRecord:
    """One normalized hand (+ its linked object, if any) from one 100DOH call.

    bbox / object_bbox are always in the ORIGINAL FRAME's coordinate space —
    normalize() translates out of whatever crop was actually fed to the
    detector, so callers never see crop-local coordinates.
    """

    hand_id_local: int
    side: str  # 'L' | 'R'
    bbox: tuple
    confidence: float
    contact_state: str  # 'N' | 'S' | 'O' | 'P' | 'F'
    object_bbox: Optional[tuple]
    object_confidence: Optional[float]
    worker_track_id: int
    camera_id: Optional[int]
    timestamp: float
    # Real identity, when the live pipeline's face recognition has already
    # matched this worker_track_id this tick (see ActivityManager.update()
    # in activity_classifier.py, which computes both together) — nullable,
    # since an unmatched track is a normal, expected case.
    person_id: Optional[int] = None
    person_name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "hand_id_local": self.hand_id_local,
            "side": self.side,
            "bbox": [round(float(c), 2) for c in self.bbox],
            "confidence": round(float(self.confidence), 2),
            "contact_state": self.contact_state,
            "object_bbox": (
                [round(float(c), 2) for c in self.object_bbox] if self.object_bbox is not None else None
            ),
            "object_confidence": (
                round(float(self.object_confidence), 2) if self.object_confidence is not None else None
            ),
            "worker_track_id": self.worker_track_id,
            "camera_id": self.camera_id,
            "timestamp": round(float(self.timestamp), 2),
            "person_id": self.person_id,
            "person_name": self.person_name,
        }


def _filter_object(objects: np.ndarray, hands: np.ndarray) -> list:
    """Lazily reuses the vendored hand-to-object spatial linking
    (net_utils.filter_object) instead of re-deriving its offset-vector
    decoding math. Returns one object-row-index per hand, or -1 for hands
    with no contact (contact_state <= 0) — exactly the vendored contract."""
    if str(_HANDOBDET_ROOT) not in sys.path:
        sys.path.insert(0, str(_HANDOBDET_ROOT))
    from handobdet.lib.model.utils.net_utils import filter_object

    return filter_object(objects, hands)


def normalize(
    detections: HandObjectDetections,
    worker_track_id: int,
    crop_origin: tuple,
    camera_id: Optional[int],
    timestamp: float,
    person_id: Optional[int] = None,
    person_name: Optional[str] = None,
) -> list:
    """Turn one HandObjectDetectorAdapter.detect() result into normalized,
    frame-coordinate HandObjectRecords. Returns [] when no hands were found
    — a valid, expected result on a frame with no hand content, not a
    failure the caller needs to guard against separately."""
    if detections.hands is None:
        return []

    ox, oy = crop_origin
    object_idx_per_hand = None
    if detections.objects is not None:
        object_idx_per_hand = _filter_object(detections.objects, detections.hands)

    records = []
    for i, row in enumerate(detections.hands):
        x1, y1, x2, y2, score, contact_state, _off_mag, _off_dx, _off_dy, side = row
        object_bbox = None
        object_confidence = None
        if object_idx_per_hand is not None:
            obj_idx = object_idx_per_hand[i]
            if obj_idx != -1:
                obj_row = detections.objects[obj_idx]
                object_bbox = (
                    float(obj_row[0]) + ox,
                    float(obj_row[1]) + oy,
                    float(obj_row[2]) + ox,
                    float(obj_row[3]) + oy,
                )
                object_confidence = float(obj_row[4])

        records.append(
            HandObjectRecord(
                hand_id_local=i,
                side=HAND_SIDE_LABELS.get(int(round(float(side))), "?"),
                bbox=(float(x1) + ox, float(y1) + oy, float(x2) + ox, float(y2) + oy),
                confidence=float(score),
                contact_state=CONTACT_STATE_LABELS.get(int(round(float(contact_state))), "?"),
                object_bbox=object_bbox,
                object_confidence=object_confidence,
                worker_track_id=worker_track_id,
                camera_id=camera_id,
                timestamp=timestamp,
                person_id=person_id,
                person_name=person_name,
            )
        )
    return records
