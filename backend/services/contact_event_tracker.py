"""
Turns a sequence of per-call 100DOH snapshots (HandObjectRecord) into
durable contact intervals (LEVEL 5).

hand_id is derived, not detected: f"{camera_id}:{worker_track_id}:{side}".
Since each 100DOH call is already scoped to one worker crop (LEVEL 4) and a
person has exactly one left and one right hand, this is a trivially stable
identity — no re-identification algorithm needed.

object_id is interval-scoped, not globally tracked: assigned when a P/F
(object-contact) interval opens, retired when it closes. The same physical
object handed to another worker, or picked up again later, gets a new
object_id — there is no object-level Re-ID anywhere in this codebase yet.

Only two of the roadmap's six event types are ever persisted as full,
interval-shaped ContactEvent records (they're the only ones with a
meaningful start_ts/end_ts/duration):
  - CONTACT_ENDED     — a closed self/other-person contact (S/O)
  - OBJECT_INTERACTION — a closed object contact (P/F), i.e. one complete
                          acquire-to-release session
The other four (CONTACT_STARTED, CONTACT_CONTINUED, OBJECT_ACQUIRED,
OBJECT_RELEASED) are point-in-time ContactNotifications returned by
record() for the same call — available for a future live consumer, not
separately persisted.
"""
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .hand_object_normalizer import HandObjectRecord

_OBJECT_CONTACT_STATES = ("P", "F")


@dataclass
class ContactEvent:
    """A closed, finalized contact interval — the roadmap's exact field list."""

    event_id: str
    camera_id: Optional[int]
    worker_track_id: int
    hand_id: str
    object_id: Optional[str]
    event_type: str  # 'CONTACT_ENDED' | 'OBJECT_INTERACTION'
    start_ts: float
    end_ts: float
    duration: float
    confidence: float
    contact_state: str
    source: str
    # Captured at interval-open time (mirrors object_id's own "assigned
    # once, kept for the whole interval" shape) — nullable, an unmatched
    # track is a normal, expected case.
    person_id: Optional[int] = None
    person_name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "camera_id": self.camera_id,
            "worker_track_id": self.worker_track_id,
            "hand_id": self.hand_id,
            "object_id": self.object_id,
            "event_type": self.event_type,
            "start_ts": round(float(self.start_ts), 2),
            "end_ts": round(float(self.end_ts), 2),
            "duration": round(float(self.duration), 2),
            "confidence": round(float(self.confidence), 2),
            "contact_state": self.contact_state,
            "source": self.source,
            "person_id": self.person_id,
            "person_name": self.person_name,
        }


@dataclass
class ContactNotification:
    """A point-in-time signal — no start/end/duration, it isn't an interval."""

    event_type: str  # 'CONTACT_STARTED'|'CONTACT_CONTINUED'|'OBJECT_ACQUIRED'|'OBJECT_RELEASED'
    camera_id: Optional[int]
    worker_track_id: int
    hand_id: str
    object_id: Optional[str]
    timestamp: float
    contact_state: str
    source: str


@dataclass
class _OpenInterval:
    contact_state: str
    start_ts: float
    last_ts: float
    camera_id: Optional[int]
    worker_track_id: int
    object_id: Optional[str]
    confidences: List[float] = field(default_factory=list)
    person_id: Optional[int] = None
    person_name: Optional[str] = None


class ContactEventTracker:
    """One instance per camera (live) or per analysis job (offline). Feed it
    HandObjectRecords one at a time via record(); read results via
    live_events() (live, continuous) or finalize() (offline, once)."""

    def __init__(self, source: str, min_event_seconds: float, merge_gap_seconds: float):
        self.source = source
        self.min_event_seconds = min_event_seconds
        self.merge_gap_seconds = merge_gap_seconds
        self._open: Dict[str, _OpenInterval] = {}
        self._closed: Dict[str, List[ContactEvent]] = {}
        self._object_counters: Dict[str, int] = {}
        # LEVEL 14: newly-closed events awaiting a durable DB write —
        # additive, drained by pop_undrained(). Only genuinely NEW
        # ContactEvents land here, not merge-extended ones (see
        # pop_undrained()'s own docstring for the one known, minor gap
        # this implies).
        self._undrained: List[ContactEvent] = []

    @staticmethod
    def _hand_id(rec: HandObjectRecord) -> str:
        return f"{rec.camera_id}:{rec.worker_track_id}:{rec.side}"

    def _new_object_id(self, hand_id: str) -> str:
        n = self._object_counters.get(hand_id, 0) + 1
        self._object_counters[hand_id] = n
        return f"{hand_id}:obj:{n}"

    def _notif(self, event_type: str, rec: HandObjectRecord, contact_state: str, object_id: Optional[str]) -> ContactNotification:
        return ContactNotification(
            event_type=event_type,
            camera_id=rec.camera_id,
            worker_track_id=rec.worker_track_id,
            hand_id=self._hand_id(rec),
            object_id=object_id,
            timestamp=rec.timestamp,
            contact_state=contact_state,
            source=self.source,
        )

    def _close(self, hand_id: str, open_iv: _OpenInterval, end_ts: float) -> None:
        event_type = "OBJECT_INTERACTION" if open_iv.contact_state in _OBJECT_CONTACT_STATES else "CONTACT_ENDED"
        confidence = sum(open_iv.confidences) / len(open_iv.confidences) if open_iv.confidences else 0.0
        history = self._closed.setdefault(hand_id, [])

        if (
            history
            and history[-1].event_type == event_type
            and (open_iv.start_ts - history[-1].end_ts) <= self.merge_gap_seconds
        ):
            # Flicker within the merge window — extend the previous interval
            # in place rather than creating a second record. Keeps the
            # original object_id (same continuous session).
            prev = history[-1]
            prev.end_ts = end_ts
            prev.duration = prev.end_ts - prev.start_ts
            prev.confidence = (prev.confidence + confidence) / 2.0
            return

        new_event = ContactEvent(
            event_id=str(uuid.uuid4()),
            camera_id=open_iv.camera_id,
            worker_track_id=open_iv.worker_track_id,
            hand_id=hand_id,
            object_id=open_iv.object_id,
            event_type=event_type,
            start_ts=open_iv.start_ts,
            end_ts=end_ts,
            duration=end_ts - open_iv.start_ts,
            confidence=confidence,
            contact_state=open_iv.contact_state,
            source=self.source,
            person_id=open_iv.person_id,
            person_name=open_iv.person_name,
        )
        history.append(new_event)
        self._undrained.append(new_event)

    def pop_undrained(self) -> List[ContactEvent]:
        """Drains and returns genuinely NEW ContactEvents closed since
        the last call — for a durable DB write (LEVEL 14). Mirrors
        StationDwellTracker.pop_closed_visits()'s drain shape.

        Known, minor gap: a flicker-merge (_close()'s "extend the
        previous interval in place" branch, above) updates an existing
        ContactEvent's end_ts/duration/confidence without re-queuing it
        here. If that event was already drained and persisted before
        the merge happened, the DB row keeps its original (shorter)
        duration — only possible when a drain lands exactly between two
        merge-window flickers, a narrow timing coincidence. Documented,
        not engineered around, per LEVEL14_STATUS.md."""
        events, self._undrained = self._undrained, []
        return events

    def record(self, rec: HandObjectRecord) -> List[ContactNotification]:
        """Feed one HandObjectRecord. Returns the transient notifications
        (a subset of CONTACT_STARTED/CONTACT_CONTINUED/OBJECT_ACQUIRED/
        OBJECT_RELEASED) that fired for this call, if any."""
        hand_id = self._hand_id(rec)
        new_state = rec.contact_state
        notifications: List[ContactNotification] = []

        open_iv = self._open.get(hand_id)
        if open_iv is not None and open_iv.contact_state != new_state:
            self._close(hand_id, open_iv, rec.timestamp)
            if open_iv.contact_state in _OBJECT_CONTACT_STATES:
                notifications.append(self._notif("OBJECT_RELEASED", rec, open_iv.contact_state, open_iv.object_id))
            del self._open[hand_id]
            open_iv = None

        if new_state == "N":
            return notifications

        if open_iv is None:
            object_id = self._new_object_id(hand_id) if new_state in _OBJECT_CONTACT_STATES else None
            self._open[hand_id] = _OpenInterval(
                contact_state=new_state,
                start_ts=rec.timestamp,
                last_ts=rec.timestamp,
                camera_id=rec.camera_id,
                worker_track_id=rec.worker_track_id,
                object_id=object_id,
                confidences=[rec.confidence],
                person_id=rec.person_id,
                person_name=rec.person_name,
            )
            notifications.append(self._notif("CONTACT_STARTED", rec, new_state, object_id))
            if new_state in _OBJECT_CONTACT_STATES:
                notifications.append(self._notif("OBJECT_ACQUIRED", rec, new_state, object_id))
        else:
            open_iv.last_ts = rec.timestamp
            open_iv.confidences.append(rec.confidence)
            # A face match can arrive a tick or two after the interval
            # opened (or be lost then regained) — keep the identity fresh
            # rather than freezing whatever was known at open time.
            if rec.person_id is not None:
                open_iv.person_id = rec.person_id
                open_iv.person_name = rec.person_name
            notifications.append(self._notif("CONTACT_CONTINUED", rec, new_state, open_iv.object_id))

        return notifications

    def has_open_interval_for_worker(self, worker_track_id) -> bool:
        """True if either hand of this worker is currently mid-interval —
        exactly what the scheduler's hot/cold decision needs."""
        return any(iv.worker_track_id == worker_track_id for iv in self._open.values())

    def live_events(self, now: float) -> List[dict]:
        """Closed (merged) intervals plus still-open ones, filtered to
        min_event_seconds — a too-short contact simply never appears, since
        there's no 'end of job' moment to defer the filter to on the live
        path."""
        out = [ev.to_dict() for history in self._closed.values() for ev in history if ev.duration >= self.min_event_seconds]
        for hand_id, iv in self._open.items():
            duration = now - iv.start_ts
            if duration >= self.min_event_seconds:
                event_type = "OBJECT_INTERACTION" if iv.contact_state in _OBJECT_CONTACT_STATES else "CONTACT_ENDED"
                confidence = sum(iv.confidences) / len(iv.confidences) if iv.confidences else 0.0
                out.append(
                    {
                        "event_id": None,  # not yet finalized — no event_id until it closes
                        "camera_id": iv.camera_id,
                        "worker_track_id": iv.worker_track_id,
                        "hand_id": hand_id,
                        "object_id": iv.object_id,
                        "event_type": event_type,
                        "start_ts": round(iv.start_ts, 2),
                        "end_ts": round(now, 2),
                        "duration": round(duration, 2),
                        "confidence": round(confidence, 2),
                        "contact_state": iv.contact_state,
                        "source": self.source,
                        "ongoing": True,
                        "person_id": iv.person_id,
                        "person_name": iv.person_name,
                    }
                )
        return out

    def finalize(self, final_ts: float) -> List[dict]:
        """Force-close any still-open intervals and return the complete,
        merged, duration-filtered history — the offline pipeline's one-shot
        equivalent of EventManager.finalize()."""
        for hand_id, open_iv in list(self._open.items()):
            self._close(hand_id, open_iv, final_ts)
        self._open.clear()
        return [ev.to_dict() for history in self._closed.values() for ev in history if ev.duration >= self.min_event_seconds]
