"""
Consolidates every Level 3-7 output into one stable, per-worker feature
vector (LEVEL 8) — the roadmap's named fields, each wrapped with
timestamp/confidence/source/freshness, so a future temporal-intelligence
level can read a worker's current state without rerunning any perception
model. compute_feature_vector() is a pure function over already-computed
inputs (activity_results, live_hand_object, live_object_detections,
live_station_context) — no model calls, no I/O.

Known, documented asymmetry (see LEVEL8_STATUS.md): activity_results'
'confidence' field is a fixed heuristic tied to activity-classification
quality (0.85/0.6/0.3 by recognized activity type), not a real tracking
confidence — using it as worker_track_confidence would be misleading.
Callers pass the best real signal they actually have (see camera_service.py
vs. pipeline.py's call sites) via worker_confidence/worker_confidence_source
rather than this module guessing.
"""
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .station_context import _OBJECT_CONTACT_STATES, _TOOL_LABELS, _WORKPIECE_LABELS


@dataclass
class Feature:
    value: Any
    timestamp: float
    confidence: float
    source: str

    def freshness(self, now: float) -> float:
        """Seconds since this value was computed — computed at read time,
        since staleness changes every tick even when the value doesn't."""
        return max(0.0, now - self.timestamp)

    def to_dict(self, now: float) -> dict:
        return {
            "value": self.value,
            "timestamp": round(float(self.timestamp), 2),
            "confidence": round(float(self.confidence), 2),
            "source": self.source,
            "freshness": round(self.freshness(now), 2),
        }


@dataclass
class FeatureVector:
    worker_track_id: Any
    camera_id: Any
    computed_at: float
    features: Dict[str, Feature] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "worker_track_id": self.worker_track_id,
            "camera_id": self.camera_id,
            "computed_at": round(float(self.computed_at), 2),
            "features": {name: f.to_dict(self.computed_at) for name, f in self.features.items()},
        }


class HandMotionTracker:
    """Pixel-distance-per-second between consecutive hand positions for the
    same hand_id — a real signal (not a placeholder), mirrors
    StationDwellTracker's tiny per-key-state shape."""

    def __init__(self):
        self._last: Dict[str, tuple] = {}  # hand_id -> (cx, cy, ts)

    def update(self, hand_id: str, bbox: tuple, now: float) -> float:
        cx, cy = (bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0
        prev = self._last.get(hand_id)
        self._last[hand_id] = (cx, cy, now)
        if prev is None:
            return 0.0
        px, py, pt = prev
        dt = max(1e-3, now - pt)
        return math.hypot(cx - px, cy - py) / dt


def _hand_id(camera_id, worker_track_id, side) -> str:
    return f"{camera_id}:{worker_track_id}:{side}"


def compute_feature_vector(
    worker_track_id,
    camera_id: Any,
    act: dict,
    identity_sim_by_pid: Dict[Any, float],
    hand_object_records: List[dict],
    object_detection_records: List[dict],
    station_context: Optional[dict],
    all_station_contexts: List[dict],
    hand_motion_tracker: HandMotionTracker,
    now: float,
    worker_confidence: float,
    worker_confidence_source: str,
) -> FeatureVector:
    """Builds all 15 roadmap-named features for one worker from already-
    computed upstream outputs. `station_context` is this worker's own
    entry (or None); `all_station_contexts` is every currently-tracked
    worker's context, used for station_occupancy."""
    worker_hand_records = [r for r in hand_object_records if r.get("worker_track_id") == worker_track_id]
    worker_object_records = [r for r in object_detection_records if r.get("worker_track_id") == worker_track_id]

    contact_records = [r for r in worker_hand_records if r.get("contact_state") in _OBJECT_CONTACT_STATES]
    hand_object_contact = len(contact_records) > 0

    workpiece_rec = next((r for r in worker_object_records if r.get("class_label") in _WORKPIECE_LABELS), None)
    tool_rec = next((r for r in worker_object_records if r.get("class_label") in _TOOL_LABELS), None)

    hand_motion = 0.0
    for r in worker_hand_records:
        hid = _hand_id(camera_id, worker_track_id, r.get("side"))
        hand_motion = max(hand_motion, hand_motion_tracker.update(hid, tuple(r["bbox"]), now))

    distance_hand_to_object = None
    contact_with_object = next((r for r in contact_records if r.get("object_bbox")), None)
    if contact_with_object is not None:
        hb, ob = contact_with_object["bbox"], contact_with_object["object_bbox"]
        hcx, hcy = (hb[0] + hb[2]) / 2.0, (hb[1] + hb[3]) / 2.0
        ocx, ocy = (ob[0] + ob[2]) / 2.0, (ob[1] + ob[3]) / 2.0
        distance_hand_to_object = math.hypot(hcx - ocx, hcy - ocy)

    station_occupancy = None
    if station_context and station_context.get("station_id") is not None:
        sid = station_context["station_id"]
        station_occupancy = sum(
            1 for c in all_station_contexts
            if c.get("station_id") == sid and c.get("worker_track_id") != worker_track_id
        )

    cycle_phase = None
    if station_context and station_context.get("cycle_seconds"):
        cycle_seconds = station_context["cycle_seconds"]
        dwell = station_context.get("dwell_seconds") or 0.0
        if cycle_seconds > 0:
            cycle_phase = (dwell % cycle_seconds) / cycle_seconds

    identity_sim = identity_sim_by_pid.get(act.get("person_id"))

    def feat(value, confidence, source) -> Feature:
        return Feature(value=value, timestamp=now, confidence=confidence, source=source)

    features = {
        "person_presence": feat(True, 1.0, "activity_classifier"),
        "station_occupancy": feat(station_occupancy, 1.0 if station_context else 0.0, "station_context"),
        "pose_state": feat(act.get("posture") or act.get("state"), 0.7, "activity_classifier"),
        "body_motion": feat(act.get("move_score"), 0.7, "activity_classifier"),
        "hand_motion": feat(round(hand_motion, 2), 0.6 if worker_hand_records else 0.0, "feature_fusion"),
        "hand_object_contact": feat(hand_object_contact, 0.8 if worker_hand_records else 0.0, "hand_object_normalizer"),
        "object_presence": feat(len(worker_object_records) > 0, 0.8 if worker_object_records else 0.0, "object_detection_normalizer"),
        "tool_presence": feat(tool_rec is not None, tool_rec["confidence"] if tool_rec else 0.0, "object_detection_normalizer"),
        "workpiece_presence": feat(workpiece_rec is not None, workpiece_rec["confidence"] if workpiece_rec else 0.0, "object_detection_normalizer"),
        "machine_state": feat(
            station_context.get("machine_state") if station_context else None,
            1.0 if station_context and station_context.get("machine_state") else 0.0,
            "station_context",
        ),
        "distance_to_station": feat(
            0.0 if (station_context and station_context.get("station")) else (station_context.get("distance_to_nearest_station") if station_context else None),
            1.0 if station_context else 0.0,
            "station_context",
        ),
        "distance_hand_to_object": feat(
            round(distance_hand_to_object, 2) if distance_hand_to_object is not None else None,
            0.8 if distance_hand_to_object is not None else 0.0,
            "feature_fusion",
        ),
        "cycle_phase": feat(round(cycle_phase, 3) if cycle_phase is not None else None, 0.5 if cycle_phase is not None else 0.0, "feature_fusion"),
        "worker_track_confidence": feat(worker_confidence, worker_confidence, worker_confidence_source),
        "identity_confidence": feat(identity_sim, identity_sim if identity_sim is not None else 0.0, "byte_face_tracker" if identity_sim is not None else "unavailable"),
    }

    return FeatureVector(worker_track_id=worker_track_id, camera_id=camera_id, computed_at=now, features=features)
