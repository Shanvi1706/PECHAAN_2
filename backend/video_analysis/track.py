from collections import deque, Counter
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Any
import numpy as np

from .config import VideoAnalysisConfig
from .features import (
    compute_scales, compute_body_speed, compute_limb_activity,
    compute_stability_radius, compute_hand_to_mouth
)
from .posture import classify_frame_posture, PostureSmoother
from .state_machine import ActivityStateMachine
from .gestures import SmokingDetector
from ..services.track_lifecycle import TrackLifecycle


@dataclass
class PersonTrack:
    track_id: int
    first_frame: int
    last_frame: int
    first_ts: float
    last_ts: float

    bbox_history: deque = field(default_factory=lambda: deque(maxlen=60))
    center_history: deque = field(default_factory=lambda: deque(maxlen=60))  # (t, cx, cy)
    keypoint_history: deque = field(default_factory=lambda: deque(maxlen=60))  # (t, kpts)

    speed_ema: float = 0.0
    limb_ema: float = 0.0
    stability: float = 0.0

    posture: str = "UNKNOWN"
    posture_source: str = "pose"
    state: str = "UNKNOWN"
    state_since_ts: float = 0.0
    quiet_seconds: float = 0.0
    combined_label: str = "UNKNOWN"

    total_active_s: float = 0.0
    total_low_movement_s: float = 0.0
    total_idle_s: float = 0.0
    total_prolonged_idle_s: float = 0.0

    total_walking_s: float = 0.0
    total_sitting_s: float = 0.0
    total_standing_s: float = 0.0
    total_bending_s: float = 0.0
    total_lying_s: float = 0.0
    total_unknown_s: float = 0.0

    # Universal working / not-working verdict (posture + movement, no job roles)
    working: bool = True
    work_reason: str = ""
    move_score: float = 0.0
    total_working_s: float = 0.0
    total_not_working_s: float = 0.0

    # Smoking / cigarette-pose ESTIMATE (overlays posture/state — not exclusive)
    is_smoking: bool = False
    total_smoking_s: float = 0.0
    smoking_episodes_count: int = 0

    posture_counts: Counter = field(default_factory=Counter)
    state_counts: Counter = field(default_factory=Counter)

    longest_idle_s: float = 0.0
    idle_episodes_count: int = 0
    missing_frames: int = 0
    lifecycle: TrackLifecycle = TrackLifecycle.NEW

    all_speeds: List[float] = field(default_factory=list)
    all_limbs: List[float] = field(default_factory=list)

    stationary_duration: float = 0.0
    walk_speed_duration: float = 0.0


class TrackManager:
    """
    Manages active and historical tracks across video frames.
    """

    def __init__(self, config: VideoAnalysisConfig):
        self.config = config
        self.active_tracks: Dict[int, PersonTrack] = {}
        self.all_tracks: Dict[int, PersonTrack] = {}
        self.posture_smoothers: Dict[int, PostureSmoother] = {}
        self.state_machines: Dict[int, ActivityStateMachine] = {}
        self.smoking_detectors: Dict[int, SmokingDetector] = {}

    def update(
        self,
        frame_idx: int,
        timestamp: float,
        detections: List[Dict[str, Any]],
        dt: float,
    ) -> List[PersonTrack]:
        """
        Updates tracks with detections from the current frame.
        Returns the list of updated active tracks for this frame.
        """
        detected_ids = set()
        updated_tracks: List[PersonTrack] = []

        for det in detections:
            track_id = det["track_id"]
            bbox = det["bbox"]
            conf = det["conf"]
            kpts = det["keypoints"]  # (17, 3)
            detected_ids.add(track_id)

            cx = (bbox[0] + bbox[2]) / 2.0
            cy = (bbox[1] + bbox[3]) / 2.0
            center = (cx, cy)

            if track_id not in self.all_tracks:
                track = PersonTrack(
                    track_id=track_id,
                    first_frame=frame_idx,
                    last_frame=frame_idx,
                    first_ts=timestamp,
                    last_ts=timestamp,
                )
                self.all_tracks[track_id] = track
                self.active_tracks[track_id] = track
                self.posture_smoothers[track_id] = PostureSmoother(
                    vote_window=self.config.posture.vote_window,
                    min_dwell_seconds=self.config.posture.min_dwell_seconds,
                )
                self.state_machines[track_id] = ActivityStateMachine(
                    cfg_state=self.config.state_machine,
                    cfg_movement=self.config.movement,
                    cfg_work=self.config.work,
                )
                self.smoking_detectors[track_id] = SmokingDetector(self.config.gesture)
            else:
                track = self.all_tracks[track_id]
                self.active_tracks[track_id] = track
                track.lifecycle = TrackLifecycle.ACTIVE

            track.last_frame = frame_idx
            track.last_ts = timestamp
            track.missing_frames = 0

            # Scale calculations
            body_scale, torso_scale, valid_kps_count = compute_scales(
                bbox=bbox,
                kpts=kpts,
                keypoint_conf=self.config.pose.keypoint_confidence,
            )

            # Movement feature calculations
            if len(track.center_history) > 0:
                prev_t, prev_cx, prev_cy = track.center_history[-1]
                prev_kpts = track.keypoint_history[-1][1]
                frame_dt = max(1e-4, timestamp - prev_t)

                raw_speed, track.speed_ema = compute_body_speed(
                    center_now=center,
                    center_prev=(prev_cx, prev_cy),
                    dt=frame_dt,
                    body_scale=body_scale,
                    current_ema=track.speed_ema,
                    alpha=self.config.sampling.ema_alpha,
                )

                raw_limb, track.limb_ema = compute_limb_activity(
                    kpts_now=kpts,
                    kpts_prev=prev_kpts,
                    center_now=center,
                    center_prev=(prev_cx, prev_cy),
                    dt=frame_dt,
                    torso_scale=torso_scale,
                    current_ema=track.limb_ema,
                    keypoint_conf=self.config.pose.keypoint_confidence,
                    alpha=self.config.sampling.ema_alpha,
                )
            else:
                raw_speed = 0.0
                raw_limb = 0.0

            track.all_speeds.append(track.speed_ema)
            track.all_limbs.append(track.limb_ema)

            track.bbox_history.append((timestamp, bbox))
            track.center_history.append((timestamp, cx, cy))
            track.keypoint_history.append((timestamp, kpts))

            # Stability
            track.stability = compute_stability_radius(
                center_history=list(track.center_history),
                body_scale=body_scale,
            )

            # Stationary & walk durations for posture conditions
            if track.speed_ema <= self.config.movement.stationary_speed:
                track.stationary_duration += dt
            else:
                track.stationary_duration = 0.0

            if track.speed_ema > self.config.movement.walk_speed:
                track.walk_speed_duration += dt
            else:
                track.walk_speed_duration = 0.0

            # Posture classification
            raw_posture, source = classify_frame_posture(
                bbox=bbox,
                kpts=kpts,
                speed_ema=track.speed_ema,
                stationary_duration=track.stationary_duration,
                walk_speed_duration=track.walk_speed_duration,
                cfg_posture=self.config.posture,
                cfg_movement=self.config.movement,
                keypoint_conf=self.config.pose.keypoint_confidence,
                min_valid_kps=self.config.pose.min_valid_keypoints,
            )
            track.posture_source = source
            track.posture = self.posture_smoothers[track_id].update(raw_posture, timestamp)
            track.posture_counts[track.posture] += 1

            # Activity State Machine
            state, quiet_sec, label = self.state_machines[track_id].update(
                timestamp=timestamp,
                speed_ema=track.speed_ema,
                limb_ema=track.limb_ema,
                posture=track.posture,
            )
            track.state = state
            track.quiet_seconds = quiet_sec
            track.combined_label = label
            track.state_counts[state] += 1

            # Universal working / not-working verdict
            sm = self.state_machines[track_id]
            track.working = sm.working
            track.work_reason = sm.work_reason
            track.move_score = sm.move_score
            if track.working:
                track.total_working_s += dt
            else:
                track.total_not_working_s += dt

            # Smoking / cigarette-pose ESTIMATE (hand-to-mouth gesture)
            hand_at_mouth = compute_hand_to_mouth(
                kpts=kpts,
                torso_scale=torso_scale,
                keypoint_conf=self.config.pose.keypoint_confidence,
                elbow_angle_max_deg=self.config.gesture.elbow_angle_max_deg,
                wrist_head_dist_torsos=self.config.gesture.wrist_head_dist_torsos,
            )
            was_smoking = track.is_smoking
            track.is_smoking = self.smoking_detectors[track_id].update(
                hand_at_mouth, track.speed_ema, track.limb_ema, timestamp
            )
            if track.is_smoking:
                track.total_smoking_s += dt
                track.combined_label = f"{track.combined_label} · SMOKING?"
                if not was_smoking:
                    track.smoking_episodes_count += 1

            # Accumulate time deltas
            if state == "ACTIVE":
                track.total_active_s += dt
            elif state == "LOW_MOVEMENT":
                track.total_low_movement_s += dt
            elif state == "IDLE":
                track.total_idle_s += dt
            elif state == "PROLONGED_IDLE":
                track.total_prolonged_idle_s += dt

            if track.posture == "WALKING":
                track.total_walking_s += dt
            elif track.posture == "SITTING":
                track.total_sitting_s += dt
            elif track.posture == "STANDING":
                track.total_standing_s += dt
            elif track.posture == "BENDING":
                track.total_bending_s += dt
            elif track.posture == "LYING":
                track.total_lying_s += dt
            else:
                track.total_unknown_s += dt

            updated_tracks.append(track)

        # Track expiry check for missing tracks
        expired_ids = []
        for tid, track in self.active_tracks.items():
            if tid not in detected_ids:
                track.missing_frames += 1
                track.lifecycle = TrackLifecycle.OCCLUDED
                time_missing = timestamp - track.last_ts
                if time_missing > self.config.state_machine.track_timeout_seconds:
                    track.lifecycle = TrackLifecycle.CLOSED
                    expired_ids.append(tid)

        for tid in expired_ids:
            self.active_tracks.pop(tid, None)

        return updated_tracks
