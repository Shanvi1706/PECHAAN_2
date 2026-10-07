"""
Composes station/zone/machine data with the perception streams from
Levels 3-6 into one answer per worker: which station, how long they've
been there, machine state, and nearby workpiece/tool (LEVEL 7).

compute_worker_station_context() is the literal embodiment of this level's
exit criterion — "the system can answer: Worker 17 is at Station A, has a
hand in contact with a workpiece, and the machine is active."

Dwell tracking is in-memory only (per camera live / per job offline),
mirroring ContactEventTracker's precedent (Level 5) of deferring formal
event-log persistence to Level 14 — only station *definitions* need real
persistence, not yet the visit history.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .station_geometry import distance_to_polygon, point_in_polygon, polygon_centroid

_OBJECT_CONTACT_STATES = ("P", "F")
_WORKPIECE_LABELS = {"workpiece", "raw_material", "finished_part"}
_TOOL_LABELS = {"hand_tool", "screwdriver", "wrench", "drill"}


@dataclass
class _DwellState:
    station_id: Optional[int]
    since: float


class StationDwellTracker:
    """Tracks how long each worker has been continuously inside the SAME
    station. Dwell resets to 0 the instant they leave or switch stations —
    it is not a cumulative visit total.

    LEVEL 11 additive note: every time a worker's station changes (the
    same instant dwell resets to 0), the just-ended visit is retained
    internally and drainable via pop_closed_visits() — the only history
    of completed station visits anywhere in the codebase (update()'s own
    signature/return value are unchanged). Mirrors ContactEventTracker's
    closed/drain shape (Level 5); feeds factory_analytics.py's
    station_utilization metric."""

    def __init__(self):
        self._state: Dict[Any, _DwellState] = {}
        self._closed_visits: List[dict] = []

    def update(self, worker_track_id, station_id: Optional[int], now: float) -> float:
        st = self._state.get(worker_track_id)
        if st is None or st.station_id != station_id:
            if st is not None and st.station_id is not None:
                self._closed_visits.append({
                    "worker_track_id": worker_track_id,
                    "station_id": st.station_id,
                    "start_ts": st.since,
                    "end_ts": now,
                    "duration": round(max(0.0, now - st.since), 2),
                })
            st = _DwellState(station_id=station_id, since=now)
            self._state[worker_track_id] = st
        if station_id is None:
            return 0.0
        return max(0.0, now - st.since)

    def pop_closed_visits(self) -> List[dict]:
        """Drains and returns station visits closed since the last call."""
        visits, self._closed_visits = self._closed_visits, []
        return visits


def _find_station_for_point(point, stations: List[dict], camera_id) -> Optional[dict]:
    for station in stations:
        if camera_id is not None and station.get("camera_id") is not None and station["camera_id"] != camera_id:
            continue
        if point_in_polygon(point, station["polygon"]):
            return station
    return None


def _nearest_station_distance(point, stations: List[dict], camera_id) -> Optional[float]:
    candidates = [
        s for s in stations
        if camera_id is None or s.get("camera_id") is None or s["camera_id"] == camera_id
    ]
    if not candidates:
        return None
    return min(distance_to_polygon(point, s["polygon"]) for s in candidates)


def _nearest_station(point, stations: List[dict], camera_id) -> "tuple[Optional[int], Optional[float]]":
    """Same candidate set as _nearest_station_distance, but also returns
    WHICH station was closest — needed so a worker who isn't inside any
    zone can still be reported as "near <station name>" (a live-UI need
    that plain distance-only output can't answer)."""
    candidates = [
        s for s in stations
        if camera_id is None or s.get("camera_id") is None or s["camera_id"] == camera_id
    ]
    if not candidates:
        return None, None
    best_id, best_dist = None, None
    for s in candidates:
        d = distance_to_polygon(point, s["polygon"])
        if best_dist is None or d < best_dist:
            best_id, best_dist = s["id"], d
    return best_id, best_dist


def compute_worker_station_context(
    worker_track_id,
    worker_point,
    stations: List[dict],
    dwell_tracker: StationDwellTracker,
    hand_object_records: List[dict],
    object_detection_records: List[dict],
    now: float,
    camera_id: Optional[int] = None,
) -> dict:
    """Returns a dict answering the exit criterion for one worker:
    {"worker_track_id", "station" (name or None), "station_id",
    "nearest_station_id" (only set when station_id is None — which zone
    this worker is closest to, for a live "near <zone>" UI label),
    "dwell_seconds", "distance_to_nearest_station", "machine_name",
    "machine_state", "hand_contact_with_workpiece", "nearby_workpiece",
    "nearby_tool", "relevant_prompts"}. All perception inputs are
    optional/nullable — with zero stations configured (the default), this
    reports station=None for everyone, a correct, cheap no-op.

    Phase 3: relevant_prompts is the station's own CUSTOM_DETECTION_PROMPTS
    subset (Station.relevant_prompts_json) — passed through here so the
    interaction-flagging cycle has everything it needs about "which
    station is this worker in" from one call, rather than re-querying
    station_registry a second time."""
    station = _find_station_for_point(worker_point, stations, camera_id)
    station_id = station["id"] if station else None
    dwell = dwell_tracker.update(worker_track_id, station_id, now)
    nearest_id, nearest_dist = (None, 0.0) if station else _nearest_station(worker_point, stations, camera_id)
    distance = nearest_dist

    machine = station.get("machine") if station else None

    hand_contact_with_workpiece = any(
        r.get("worker_track_id") == worker_track_id and r.get("contact_state") in _OBJECT_CONTACT_STATES
        for r in hand_object_records
    )

    nearby_workpiece = next(
        (
            r.get("class_label")
            for r in object_detection_records
            if r.get("worker_track_id") == worker_track_id and r.get("class_label") in _WORKPIECE_LABELS
        ),
        None,
    )
    nearby_tool = next(
        (
            r.get("class_label")
            for r in object_detection_records
            if r.get("worker_track_id") == worker_track_id and r.get("class_label") in _TOOL_LABELS
        ),
        None,
    )

    return {
        "worker_track_id": worker_track_id,
        "station": station["name"] if station else None,
        "station_id": station_id,
        "nearest_station_id": nearest_id if not station else None,
        "cycle_seconds": station.get("cycle_seconds") if station else None,
        "dwell_seconds": round(dwell, 2),
        "distance_to_nearest_station": round(distance, 2) if distance is not None else None,
        "machine_name": machine["name"] if machine else None,
        "machine_state": machine["state"] if machine else None,
        "hand_contact_with_workpiece": hand_contact_with_workpiece,
        "nearby_workpiece": nearby_workpiece,
        "nearby_tool": nearby_tool,
        "relevant_prompts": list(station.get("relevant_prompts") or []) if station else [],
    }
