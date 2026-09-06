import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Any
import cv2
import numpy as np

from .config import VideoAnalysisConfig


@dataclass
class VideoEvent:
    event_id: str
    track_id: int
    type: str  # IDLE | PROLONGED_IDLE | LYING | SMOKING (SMOKING is an estimate)
    start_ts: float
    end_ts: float
    duration_seconds: float
    posture_during: str
    avg_speed: float
    avg_limb_activity: float
    confidence: float
    snapshot: Optional[str] = None
    speeds: List[float] = field(default_factory=list)
    limbs: List[float] = field(default_factory=list)
    postures: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "track_id": self.track_id,
            "type": self.type,
            "start_ts": round(self.start_ts, 2),
            "end_ts": round(self.end_ts, 2),
            "duration_seconds": round(self.duration_seconds, 2),
            "posture_during": self.posture_during,
            "avg_speed": round(self.avg_speed, 4),
            "avg_limb_activity": round(self.avg_limb_activity, 4),
            "confidence": round(self.confidence, 2),
            "snapshot": self.snapshot,
        }


class EventManager:
    """
    Debounced Event Manager.
    Collects continuous activity episodes, merges close gaps, discards noise,
    and captures snapshot images for incident review.
    """

    def __init__(self, config: VideoAnalysisConfig, snapshot_dir: Path):
        self.config = config
        self.snapshot_dir = snapshot_dir
        self.open_episodes: Dict[int, VideoEvent] = {}  # track_id -> open event
        self.open_smoking: Dict[int, VideoEvent] = {}   # track_id -> open SMOKING event
        self.completed_events: List[VideoEvent] = []
        self._event_counter = 1

    def update_track(
        self,
        track_id: int,
        state: str,
        posture: str,
        timestamp: float,
        speed: float,
        limb: float,
        frame: Optional[np.ndarray] = None,
        bbox: Optional[List[float]] = None,
        is_smoking: bool = False,
    ):
        """
        Updates event state for a given person track.
        """
        # SMOKING is an independent, overlapping estimate — track it in parallel.
        self._update_smoking(track_id, is_smoking, posture, timestamp, speed, limb, frame, bbox)

        trigger_state = None
        if posture == "LYING":
            trigger_state = "LYING"
        elif state in ("IDLE", "PROLONGED_IDLE"):
            trigger_state = state

        current_open = self.open_episodes.get(track_id)

        if trigger_state:
            if current_open is None:
                # Start new episode
                event_id = f"EVT-{self._event_counter:04d}"
                self._event_counter += 1

                snap_path = None
                if frame is not None and self.config.output.save_snapshots:
                    snap_path = self._save_snapshot(track_id, trigger_state, timestamp, frame, bbox)

                ev = VideoEvent(
                    event_id=event_id,
                    track_id=track_id,
                    type=trigger_state,
                    start_ts=timestamp,
                    end_ts=timestamp,
                    duration_seconds=0.0,
                    posture_during=posture,
                    avg_speed=speed,
                    avg_limb_activity=limb,
                    confidence=0.88,
                    snapshot=snap_path,
                )
                ev.speeds.append(speed)
                ev.limbs.append(limb)
                ev.postures.append(posture)
                self.open_episodes[track_id] = ev

            elif current_open.type == trigger_state:
                # Continue open episode
                current_open.end_ts = timestamp
                current_open.duration_seconds = max(0.0, timestamp - current_open.start_ts)
                current_open.speeds.append(speed)
                current_open.limbs.append(limb)
                current_open.postures.append(posture)

            else:
                # State type changed (e.g. from IDLE to PROLONGED_IDLE)
                self._close_episode(track_id, timestamp)
                # And start new one
                self.update_track(track_id, state, posture, timestamp, speed, limb, frame, bbox)

        else:
            # Active or quiet but not idle/lying
            if current_open is not None:
                self._close_episode(track_id, timestamp)

    def _update_smoking(self, track_id, is_smoking, posture, timestamp, speed, limb, frame, bbox):
        """Opens / extends / closes an overlapping SMOKING (estimate) episode."""
        current = self.open_smoking.get(track_id)
        if is_smoking:
            if current is None:
                event_id = f"EVT-{self._event_counter:04d}"
                self._event_counter += 1
                snap_path = None
                if frame is not None and self.config.output.save_snapshots \
                        and "SMOKING" in self.config.events.snapshot_on:
                    snap_path = self._save_snapshot(track_id, "SMOKING", timestamp, frame, bbox)
                ev = VideoEvent(
                    event_id=event_id, track_id=track_id, type="SMOKING",
                    start_ts=timestamp, end_ts=timestamp, duration_seconds=0.0,
                    posture_during=posture, avg_speed=speed, avg_limb_activity=limb,
                    confidence=0.55, snapshot=snap_path,
                )
                ev.speeds.append(speed); ev.limbs.append(limb); ev.postures.append(posture)
                self.open_smoking[track_id] = ev
            else:
                current.end_ts = timestamp
                current.duration_seconds = max(0.0, timestamp - current.start_ts)
                current.speeds.append(speed); current.limbs.append(limb); current.postures.append(posture)
        elif current is not None:
            self._close_smoking(track_id, timestamp)

    def _close_smoking(self, track_id: int, timestamp: float):
        ev = self.open_smoking.pop(track_id, None)
        if not ev:
            return
        ev.end_ts = timestamp
        ev.duration_seconds = max(0.0, ev.end_ts - ev.start_ts)
        if ev.speeds:
            ev.avg_speed = float(np.mean(ev.speeds))
        if ev.limbs:
            ev.avg_limb_activity = float(np.mean(ev.limbs))
        if ev.postures:
            from collections import Counter
            ev.posture_during = Counter(ev.postures).most_common(1)[0][0]
        self.completed_events.append(ev)

    def _close_episode(self, track_id: int, timestamp: float):
        ev = self.open_episodes.pop(track_id, None)
        if not ev:
            return

        ev.end_ts = timestamp
        ev.duration_seconds = max(0.0, ev.end_ts - ev.start_ts)

        if ev.speeds:
            ev.avg_speed = float(np.mean(ev.speeds))
        if ev.limbs:
            ev.avg_limb_activity = float(np.mean(ev.limbs))
        if ev.postures:
            from collections import Counter
            ev.posture_during = Counter(ev.postures).most_common(1)[0][0]

        self.completed_events.append(ev)

    def finalize(self, final_timestamp: float) -> List[Dict[str, Any]]:
        """Closes any remaining open episodes and performs merge + filter debouncing."""
        for tid in list(self.open_episodes.keys()):
            self._close_episode(tid, final_timestamp)
        for tid in list(self.open_smoking.keys()):
            self._close_smoking(tid, final_timestamp)

        # Merge episodes on same track with gap < merge_gap_seconds
        merged: List[VideoEvent] = []
        for ev in self.completed_events:
            if not merged:
                merged.append(ev)
                continue

            prev = merged[-1]
            if prev.track_id == ev.track_id and prev.type == ev.type:
                gap = ev.start_ts - prev.end_ts
                _merge_gap = (self.config.gesture.merge_gap_seconds
                              if ev.type == "SMOKING" else self.config.events.merge_gap_seconds)
                if gap <= _merge_gap:
                    # Merge into prev
                    prev.end_ts = ev.end_ts
                    prev.duration_seconds = max(0.0, prev.end_ts - prev.start_ts)
                    prev.speeds.extend(ev.speeds)
                    prev.limbs.extend(ev.limbs)
                    prev.postures.extend(ev.postures)
                    if prev.speeds:
                        prev.avg_speed = float(np.mean(prev.speeds))
                    if prev.limbs:
                        prev.avg_limb_activity = float(np.mean(prev.limbs))
                    continue

            merged.append(ev)

        # Filter out episodes shorter than their min_event_seconds
        def _min_len(ev):
            return (self.config.gesture.min_event_seconds
                    if ev.type == "SMOKING" else self.config.events.min_event_seconds)
        filtered = [ev for ev in merged if ev.duration_seconds >= _min_len(ev)]

        return [ev.to_dict() for ev in filtered]

    def _save_snapshot(
        self,
        track_id: int,
        event_type: str,
        timestamp: float,
        frame: np.ndarray,
        bbox: Optional[List[float]],
    ) -> str:
        """Saves a snapshot image to disk."""
        try:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            mins = int(timestamp // 60)
            secs = int(timestamp % 60)
            fname = f"track_{track_id:02d}_{event_type}_{mins:02d}-{secs:02d}.jpg"
            save_path = self.snapshot_dir / fname

            # Crop person with margin or annotate crop
            annotated = frame.copy()
            if bbox is not None:
                x1, y1, x2, y2 = [int(v) for v in bbox]
                h, w = frame.shape[:2]
                pad_x = int((x2 - x1) * 0.25)
                pad_y = int((y2 - y1) * 0.25)
                cx1 = max(0, x1 - pad_x)
                cy1 = max(0, y1 - pad_y)
                cx2 = min(w, x2 + pad_x)
                cy2 = min(h, y2 + pad_y)
                crop = annotated[cy1:cy2, cx1:cx2]
                if crop.size > 0:
                    cv2.imwrite(str(save_path), crop)
                    return f"snapshots/{fname}"

            cv2.imwrite(str(save_path), annotated)
            return f"snapshots/{fname}"
        except Exception:
            return ""
