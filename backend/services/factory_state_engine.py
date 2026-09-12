"""
Factory activity-state engine (LEVEL 9) — classifies a worker's current
FeatureVector (Level 8) into the roadmap's richer taxonomy (VALUE_ADDED /
NECESSARY_NVA / WAITING / IDLE / ABSENT / UNKNOWN), replacing nothing:
work_rule.py's binary working/idle verdict keeps feeding ActivityLog /
attendance / Daily Review exactly as before. This is an additive,
read-only signal for future consumption (Level 10's temporal smoothing,
Level 11's analytics) — no DB writes here.

classify() is a pure, priority-ordered rule chain over an already-built
FeatureVector — no model calls, no I/O. Reuses work_rule.verdict's own
move_min=0.14 threshold for "is this worker moving" so the two engines
agree on what counts as movement, rather than inventing a new constant.
See LEVEL9_STATUS.md for the reasoning behind the exact rule ordering.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from . import work_rule
from .feature_fusion import FeatureVector

VALUE_ADDED = "VALUE_ADDED"
NECESSARY_NVA = "NECESSARY_NVA"
WAITING = "WAITING"
IDLE = "IDLE"
ABSENT = "ABSENT"
UNKNOWN = "UNKNOWN"

FACTORY_STATES = (VALUE_ADDED, NECESSARY_NVA, WAITING, IDLE, ABSENT, UNKNOWN)


def _evidence(fv: FeatureVector, *names: str) -> List[Dict[str, Any]]:
    out = []
    for name in names:
        f = fv.features.get(name)
        if f is not None:
            out.append({"feature": name, "value": f.value, "confidence": round(float(f.confidence), 2)})
    return out


def classify(fv: FeatureVector, *, move_min: float = 0.14) -> dict:
    """FeatureVector -> {state, confidence, evidence}. Pure function, no
    I/O — every input was already computed by Level 8."""
    f = fv.features

    presence = f.get("person_presence")
    if presence is None or presence.value is False:
        return {"state": ABSENT, "confidence": 1.0, "evidence": _evidence(fv, "person_presence")}

    contact = f.get("hand_object_contact")
    if contact is not None and contact.value is True:
        conf = round(min(1.0, 0.5 + 0.5 * contact.confidence), 2)
        return {"state": VALUE_ADDED, "confidence": conf, "evidence": _evidence(fv, "hand_object_contact")}

    pose = f.get("pose_state")
    p = (pose.value or "").upper() if pose and pose.value else ""

    if p == work_rule.LYING:
        return {"state": IDLE, "confidence": round(pose.confidence, 2), "evidence": _evidence(fv, "pose_state")}

    distance = f.get("distance_to_station")
    at_station = distance is not None and distance.value == 0.0

    machine = f.get("machine_state")
    machine_active = machine is not None and machine.value == "active"

    if at_station and machine_active:
        conf = round(min(1.0, 0.5 + 0.5 * (distance.confidence * machine.confidence)), 2)
        return {
            "state": VALUE_ADDED,
            "confidence": conf,
            "evidence": _evidence(fv, "distance_to_station", "machine_state"),
        }

    motion = f.get("body_motion")
    moving_by_posture = p in (work_rule.WALKING, work_rule.BENDING)
    moving_by_score = motion is not None and motion.value is not None and motion.value >= move_min

    if moving_by_posture or moving_by_score:
        if moving_by_posture:
            conf = round(pose.confidence, 2)
            evidence = _evidence(fv, "pose_state")
        else:
            conf = round(motion.confidence, 2)
            evidence = _evidence(fv, "body_motion")
        return {"state": NECESSARY_NVA, "confidence": conf, "evidence": evidence}

    if motion is None or motion.value is None:
        return {"state": UNKNOWN, "confidence": 0.3, "evidence": _evidence(fv, "body_motion", "pose_state")}

    if at_station and not machine_active:
        conf = round(distance.confidence, 2)
        return {
            "state": WAITING,
            "confidence": conf,
            "evidence": _evidence(fv, "distance_to_station", "machine_state"),
        }

    conf = round(motion.confidence, 2) if motion else 0.5
    return {"state": IDLE, "confidence": conf, "evidence": _evidence(fv, "body_motion", "distance_to_station")}


@dataclass
class _IntervalState:
    state: str
    start_ts: float


class FactoryStateTracker:
    """Draws an interval boundary on every state *change* for a worker —
    no merge/hysteresis (Level 10's named job). Mirrors
    StationDwellTracker's tiny per-worker-key shape."""

    def __init__(self):
        self._state: Dict[Any, _IntervalState] = {}

    def update(self, worker_track_id, state: str, now: float) -> dict:
        st = self._state.get(worker_track_id)
        is_new_interval = st is None or st.state != state
        if is_new_interval:
            st = _IntervalState(state=state, start_ts=now)
            self._state[worker_track_id] = st
        return {
            "state": st.state,
            "start_ts": st.start_ts,
            "duration_so_far": round(max(0.0, now - st.start_ts), 2),
            "is_new_interval": is_new_interval,
        }
