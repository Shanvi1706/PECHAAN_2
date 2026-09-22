"""
ByteTrackFaceTracker — LEVEL 3 live face tracker.

Replaces the old ad-hoc centroid-gated _FaceTracker with a real ByteTrack
integration (ultralytics.trackers.byte_tracker.BYTETracker), reusing its
Kalman filter for motion prediction — which replaces optical-flow gliding —
and its lost/removed bookkeeping for track lifecycle, while keeping face
recognition's identity logic (green-hold, re-eval throttle) exactly as it
worked before: recognition labels a track, it never decides association.

HARD RULE: never call .reset() / reset_id() on a ByteTrackFaceTracker (or
its internal BYTETracker) after construction. BaseTrack._count
(ultralytics/trackers/basetrack.py) is a class-level counter shared by
EVERY STrack/BYTETracker instance in this process — resetting one camera's
tracker zeroes the ID counter for every other camera's tracker too,
colliding with their already-issued track IDs. This is also *why* track
IDs come out globally unique across cameras for free — don't fight it.
"""
import threading
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

import numpy as np
from ultralytics.trackers.basetrack import TrackState
from ultralytics.trackers.byte_tracker import BYTETracker

from ..config import FACE_TRACK_BUFFER_FRAMES
from .track_lifecycle import TrackLifecycle

# Every BYTETracker instance mutates the same process-wide BaseTrack._count
# via next_id(), which is an unsynchronized `+=`. One shared lock around
# each camera's update() call, rather than relying on GIL happenstance.
_ID_LOCK = threading.Lock()

LABEL_HOLD = 10.0   # s a known/uncertain label stays locked — same as the old _Track
REEVAL = 8.0        # s between identity re-evaluations per track — same as before

# Exponential moving average factor for the drawn box position — the raw
# per-frame detector box jitters by a few pixels frame to frame even for a
# perfectly still face (ordinary model inference noise), which read as a
# flickering/unstable box on screen. Blending each new box with the
# previous one smooths that jitter into a steady glide; ByteTrack's own
# Kalman filter (which drives *association*, not what's drawn) is a
# separate concern and stays untouched. Lower = smoother but more lag,
# higher = snappier but more jitter; 0.45 favours smoothness while still
# tracking a real, fast head turn within a couple of frames.
BOX_SMOOTHING_ALPHA = 0.45


def _default_bytetrack_args(track_buffer: int) -> SimpleNamespace:
    """Mirrors ultralytics' own bytetrack.yaml defaults — the same tuning the
    offline pipeline (video_analysis/detector.py) already trusts — except
    track_buffer, which is ours (frame-count based, see config.py)."""
    return SimpleNamespace(
        track_high_thresh=0.25,
        track_low_thresh=0.1,
        new_track_thresh=0.25,
        track_buffer=track_buffer,
        match_thresh=0.8,
        fuse_score=True,
    )


@dataclass
class _DetectionsView:
    """Minimal duck-typed stand-in for the ultralytics Results/Boxes object
    BYTETracker.update() expects. Confirmed by reading byte_tracker.py's
    _split_detections/init_track and utils/stracks.py's parse_bboxes: only
    .conf, .xywh, .cls, len(), and boolean-mask __getitem__ are ever read —
    nothing else, so there's no need for ultralytics' own heavier Boxes."""

    xywh: np.ndarray
    conf: np.ndarray
    cls: np.ndarray

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, mask) -> "_DetectionsView":
        return _DetectionsView(self.xywh[mask], self.conf[mask], self.cls[mask])

    @classmethod
    def from_xyxy(cls, boxes, scores=None) -> "_DetectionsView":
        if not boxes:
            empty = np.zeros((0,), dtype=np.float32)
            return cls(xywh=np.zeros((0, 4), dtype=np.float32), conf=empty, cls=empty)
        xyxy = np.asarray(boxes, dtype=np.float32)
        xywh = np.empty_like(xyxy)
        xywh[:, 0] = (xyxy[:, 0] + xyxy[:, 2]) / 2.0
        xywh[:, 1] = (xyxy[:, 1] + xyxy[:, 3]) / 2.0
        xywh[:, 2] = xyxy[:, 2] - xyxy[:, 0]
        xywh[:, 3] = xyxy[:, 3] - xyxy[:, 1]
        if scores is not None and len(scores):
            conf = np.asarray(scores, dtype=np.float32)
        else:
            conf = np.ones(len(boxes), dtype=np.float32)
        return cls(xywh=xywh, conf=conf, cls=np.zeros(len(boxes), dtype=np.float32))


@dataclass
class FaceTrack:
    """One tracked face — the LEVEL 3 field list (camera_id, confidence,
    velocity, lifecycle) plus the identity fields the old _Track already
    carried (pid, name, sim, person_type, status, green_until, last_eval).
    `sim` doubles as identity confidence, exactly the role it played before."""

    track_id: int
    camera_id: int
    box: tuple  # (x1, y1, x2, y2), ints
    confidence: float = 0.0
    velocity: tuple = (0.0, 0.0)
    last_seen: float = 0.0
    lifecycle: TrackLifecycle = TrackLifecycle.NEW

    pid: Optional[int] = None
    name: Optional[str] = None
    sim: float = 0.0
    person_type: Optional[str] = None
    status: str = "unknown"  # known | uncertain | unknown
    green_until: float = 0.0
    last_eval: float = 0.0


def _xyxy_int(xyxy) -> tuple:
    return (int(xyxy[0]), int(xyxy[1]), int(xyxy[2]), int(xyxy[3]))


def _lifecycle_of(strack, frame_id: int, occluded_frames: int) -> TrackLifecycle:
    if strack.state == TrackState.Removed:
        return TrackLifecycle.CLOSED
    if strack.state == TrackState.Lost:
        return TrackLifecycle.OCCLUDED if (frame_id - strack.end_frame) <= occluded_frames else TrackLifecycle.LOST
    return TrackLifecycle.ACTIVE if strack.is_activated else TrackLifecycle.NEW


class ByteTrackFaceTracker:
    """Drop-in replacement for the old _FaceTracker — same public shape:
    update(boxes, face_info, now), cull(now) -> [dropped track_ids],
    active() -> list[FaceTrack]. See module docstring for the shared-global-
    counter hard rule."""

    def __init__(self, camera_id: int, track_buffer: Optional[int] = None):
        self.camera_id = camera_id
        buf = track_buffer or FACE_TRACK_BUFFER_FRAMES
        self._bt = BYTETracker(_default_bytetrack_args(buf))
        self._extra: dict[int, FaceTrack] = {}
        # Half the buffer window counts as "recently lost" (OCCLUDED) rather
        # than "lost a while" (LOST) — a deliberate heuristic split; ByteTrack
        # itself only natively distinguishes Tracked/Lost/Removed.
        self._occluded_frames = max(1, buf // 2)

    def update(self, boxes, face_info, now: float) -> None:
        view = _DetectionsView.from_xyxy(boxes)
        with _ID_LOCK:
            self._bt.update(view)

        strack_by_id = {s.track_id: s for s in self._bt.tracked_stracks}
        strack_by_id.update({s.track_id: s for s in self._bt.lost_stracks})

        for tid, strack in strack_by_id.items():
            ft = self._extra.get(tid)
            if ft is None:
                ft = FaceTrack(track_id=tid, camera_id=self.camera_id, box=_xyxy_int(strack.xyxy))
                self._extra[tid] = ft
            matched_this_frame = strack.state == TrackState.Tracked
            self._merge_strack(ft, strack, now, update_last_seen=matched_this_frame)
            ft.lifecycle = _lifecycle_of(strack, self._bt.frame_id, self._occluded_frames)

            if matched_this_frame:
                # .idx was corrected back to full-index space by BYTETracker
                # itself (byte_tracker.py:277-279) — it safely correlates to
                # the face_info/boxes list passed into THIS call, because
                # every entry in tracked_stracks was matched or newly
                # activated this frame (merge_track_pools moves anything
                # unmatched into lost_stracks via mark_lost() before we get
                # here — confirmed by tracing the association pipeline).
                idx = int(strack.idx)
                info = face_info[idx] if face_info and 0 <= idx < len(face_info) else None
                if info is not None:
                    self._apply_identity(ft, info, now)

        # Anything ultralytics has already fully removed this call won't be
        # in strack_by_id at all — cull() picks those up next.

    @staticmethod
    def _merge_strack(ft: FaceTrack, strack, now: float, update_last_seen: bool) -> None:
        raw_box = _xyxy_int(strack.xyxy)
        if ft.box is None:
            ft.box = raw_box
        else:
            a = BOX_SMOOTHING_ALPHA
            ft.box = tuple(int(round(a * r + (1 - a) * p)) for r, p in zip(raw_box, ft.box))
        ft.confidence = float(strack.score)
        if strack.mean is not None and len(strack.mean) >= 6:
            ft.velocity = (float(strack.mean[4]), float(strack.mean[5]))
        if update_last_seen:
            ft.last_seen = now

    @staticmethod
    def _apply_identity(ft: FaceTrack, info: dict, now: float) -> None:
        """Ported verbatim from the old _Track._apply() — recognition labels
        the track, it never decides which detection belongs to which track."""
        status = info.get("status")
        if status in ("known", "uncertain"):
            ft.name = info.get("name")
            ft.sim = float(info.get("sim") or 0.0)
            ft.person_type = info.get("person_type")
            ft.pid = info.get("pid")
            ft.status = status
            ft.green_until = now + LABEL_HOLD
            ft.last_eval = now
            return
        # Unknown result.
        if now < ft.green_until:
            return  # inside green hold -> ignore, exactly as before
        if ft.last_eval != 0.0 and (now - ft.last_eval) < REEVAL:
            return  # throttle re-evaluation, exactly as before
        ft.last_eval = now
        ft.status = "unknown"
        ft.name = None
        ft.sim = 0.0
        ft.person_type = None

    def cull(self, now: float) -> list:
        """Reconcile against ByteTrack's own pools and report dropped ids.

        `now` is accepted (unused) purely to keep this method's signature
        identical to the old _FaceTracker.cull(now) call site in _loop —
        ByteTrack's own track_buffer expiry is frame-count-driven inside
        update() (via _remove_stale_lost, keyed off self._bt.frame_id), not
        wall-clock-driven, so there's nothing for `now` to do here."""
        alive_ids = {s.track_id for s in self._bt.tracked_stracks} | {
            s.track_id for s in self._bt.lost_stracks
        }
        dropped = [tid for tid in self._extra if tid not in alive_ids]
        for tid in dropped:
            del self._extra[tid]
        return dropped

    def active(self) -> list:
        return list(self._extra.values())
