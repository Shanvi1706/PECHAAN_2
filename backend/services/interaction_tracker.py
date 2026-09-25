"""
Turns per-tick (station membership, matched tool labels) snapshots into
durable interaction intervals (Phase 3 — machine-zone tool interaction
flagging).

An interaction is active for a worker when they're inside a Station
(Phase 2) AND at least one object detection already associated with that
same worker_track_id (Phase 1's detection pipeline ->
object_detection_normalizer.associate(), gated by the existing
OBJECT_ASSOCIATION_MAX_DISTANCE) has a class_label in that station's
relevant_prompts. No new proximity threshold is introduced here — "nearby"
is exactly what associate() already decided before this tracker ever sees
a detection.

Keyed by worker_track_id alone, not per-hand like ContactEventTracker —
station membership is exclusive (a worker is in at most one station at a
time, per station_context.py's _find_station_for_point), so one open
interval per worker is sufficient. Mirrors ContactEventTracker's
_closed/_undrained two-list shape (LEVEL 5/14's established pattern) so
both live incremental DB writes (pop_undrained()) and one-shot offline
finalization (finalize()) work the same way that tracker's already do.
"""
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

# Phase 4: the simple WORKING/IDLE/WAITING taxonomy built on top of this
# tracker's output — defined here (not duplicated in camera_service.py and
# video_analysis/pipeline.py, the two places that classify against them)
# so both the live and offline paths can never drift out of sync on the
# literal state strings. Distinct from and additive alongside
# factory_state_engine.py's richer 6-state system.
WORK_ZONE_WORKING = 'WORKING'
WORK_ZONE_IDLE = 'IDLE'
WORK_ZONE_WAITING = 'WAITING'
# How long after an interaction ends a worker still counts as WORKING —
# confirmed with the user: long enough to survive a brief pause without
# masking a real stop, short enough that someone who's actually walked
# away reads as not-working within one glance.
WORK_ZONE_INTERACTION_GRACE_SECONDS = 15.0


def classify_work_zone_state(
    in_station: bool,
    is_interacting: bool,
    last_active_ts: Optional[float],
    now: float,
    grace_seconds: float = WORK_ZONE_INTERACTION_GRACE_SECONDS,
) -> str:
    """The raw (pre-smoothing) Phase 4 classification — a small pure
    function so it's directly unit-testable without constructing a full
    CameraSource/Pipeline instance. Both the live (camera_service.py) and
    offline (video_analysis/pipeline.py) cycles call this identically,
    rather than duplicating the same three-line if/else in each place.

    WAITING if not in any station; WORKING if in a station and either
    currently interacting or was within `grace_seconds`; IDLE otherwise
    (in a station, no active/recent interaction)."""
    if not in_station:
        return WORK_ZONE_WAITING
    recently_active = last_active_ts is not None and (now - last_active_ts) <= grace_seconds
    if is_interacting or recently_active:
        return WORK_ZONE_WORKING
    return WORK_ZONE_IDLE


@dataclass
class InteractionEvent:
    """A closed, finalized interaction interval."""

    event_id: str
    camera_id: Optional[int]
    worker_track_id: int
    station_id: int
    station_name: str
    tool_labels: List[str]
    start_ts: float
    end_ts: float
    duration: float
    source: str
    person_id: Optional[int] = None
    person_name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "camera_id": self.camera_id,
            "worker_track_id": self.worker_track_id,
            "station_id": self.station_id,
            "station_name": self.station_name,
            "tool_labels": list(self.tool_labels),
            "start_ts": round(float(self.start_ts), 2),
            "end_ts": round(float(self.end_ts), 2),
            "duration": round(float(self.duration), 2),
            "source": self.source,
            "person_id": self.person_id,
            "person_name": self.person_name,
        }


@dataclass
class _OpenInteraction:
    station_id: int
    station_name: str
    start_ts: float
    tool_labels: Set[str]
    camera_id: Optional[int]
    worker_track_id: int
    person_id: Optional[int] = None
    person_name: Optional[str] = None


class InteractionTracker:
    """One instance per camera (live) or per analysis job (offline). Feed
    it per-tick snapshots via update(); read results via pop_undrained()
    (live, incremental DB writes) or finalize() (offline, once)."""

    def __init__(self, source: str):
        self.source = source
        self._open: Dict[int, _OpenInteraction] = {}
        self._closed: List[InteractionEvent] = []
        self._undrained: List[InteractionEvent] = []
        # Phase 4: when a worker was last actively interacting — kept even
        # after the interval closes (unlike _open, which only tracks
        # CURRENTLY-open intervals), so a WORKING/IDLE/WAITING classifier
        # can grant a short grace period after a tool interaction ends
        # without needing its own separate bookkeeping.
        self._last_active_ts: Dict[int, float] = {}

    def _close(self, worker_track_id, open_iv: _OpenInteraction, end_ts: float) -> None:
        new_event = InteractionEvent(
            event_id=str(uuid.uuid4()),
            camera_id=open_iv.camera_id,
            worker_track_id=worker_track_id,
            station_id=open_iv.station_id,
            station_name=open_iv.station_name,
            tool_labels=sorted(open_iv.tool_labels),
            start_ts=open_iv.start_ts,
            end_ts=end_ts,
            duration=end_ts - open_iv.start_ts,
            source=self.source,
            person_id=open_iv.person_id,
            person_name=open_iv.person_name,
        )
        self._closed.append(new_event)
        self._undrained.append(new_event)

    def update(
        self,
        worker_track_id,
        station: Optional[dict],
        matched_tool_labels: Set[str],
        now: float,
        camera_id: Optional[int] = None,
        person_id: Optional[int] = None,
        person_name: Optional[str] = None,
    ) -> None:
        """`station` is the station dict (station_registry.py's shape,
        with at least "id"/"name") this worker is currently inside, or
        None. `matched_tool_labels` is the set of class_labels detected
        near this worker (already associated by object_detection_normalizer
        .associate()) that intersect that station's relevant_prompts —
        the caller does that intersection, this tracker only opens/closes
        intervals based on the result."""
        is_interacting = station is not None and bool(matched_tool_labels)
        if is_interacting:
            self._last_active_ts[worker_track_id] = now
        open_iv = self._open.get(worker_track_id)

        if open_iv is not None:
            # A station switch mid-interaction closes the old interval and
            # (if still interacting) opens a fresh one at the new station —
            # mirrors StationDwellTracker's own reset-on-switch semantics
            # rather than silently carrying the old station_id forward.
            same_station = is_interacting and station["id"] == open_iv.station_id
            if not same_station:
                self._close(worker_track_id, open_iv, now)
                del self._open[worker_track_id]
                open_iv = None

        if not is_interacting:
            return

        if open_iv is None:
            self._open[worker_track_id] = _OpenInteraction(
                station_id=station["id"],
                station_name=station.get("name", ""),
                start_ts=now,
                tool_labels=set(matched_tool_labels),
                camera_id=camera_id,
                worker_track_id=worker_track_id,
                person_id=person_id,
                person_name=person_name,
            )
        else:
            open_iv.tool_labels |= set(matched_tool_labels)
            # A face match can arrive a tick or two after the interval
            # opened — keep identity fresh rather than freezing it at open
            # time, same reasoning ContactEventTracker.record() already
            # applies to its own open intervals.
            if person_id is not None:
                open_iv.person_id = person_id
                open_iv.person_name = person_name

    def pop_undrained(self) -> List[InteractionEvent]:
        """Drains and returns genuinely NEW InteractionEvents closed since
        the last call — for a durable DB write. Mirrors
        ContactEventTracker.pop_undrained()'s exact shape."""
        events, self._undrained = self._undrained, []
        return events

    def is_interacting(self, worker_track_id) -> bool:
        """For the live UI badge — True if this worker currently has an
        open interaction."""
        return worker_track_id in self._open

    def active_tool_labels(self, worker_track_id) -> List[str]:
        iv = self._open.get(worker_track_id)
        return sorted(iv.tool_labels) if iv else []

    def last_active_ts(self, worker_track_id) -> Optional[float]:
        """Phase 4: when this worker was last seen actively interacting
        (station membership + a matching tool detected), regardless of
        whether that interval has since closed — the input a
        WORKING/IDLE/WAITING classifier needs to grant a short grace
        period after an interaction ends. None if never seen interacting
        at all."""
        return self._last_active_ts.get(worker_track_id)

    def finalize(self, final_ts: float) -> List[dict]:
        """Force-close any still-open intervals and return the complete
        history — the offline pipeline's one-shot equivalent of
        ContactEventTracker.finalize()."""
        for worker_track_id, open_iv in list(self._open.items()):
            self._close(worker_track_id, open_iv, final_ts)
        self._open.clear()
        return [ev.to_dict() for ev in self._closed]
