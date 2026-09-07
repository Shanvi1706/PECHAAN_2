import math
from collections import deque, Counter
from typing import List, Tuple, Optional
import numpy as np

from .config import PostureConfig, MovementConfig
from .features import (
    NOSE, L_SH, R_SH, L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN,
    euclidean_dist
)


def angle_2d(a: np.ndarray | Tuple[float, float], b: np.ndarray | Tuple[float, float], c: np.ndarray | Tuple[float, float]) -> float:
    """Computes the interior angle at vertex b in degrees for 2D points a-b-c."""
    ba = np.array([a[0] - b[0], a[1] - b[1]], dtype=float)
    bc = np.array([c[0] - b[0], c[1] - b[1]], dtype=float)
    norm_ba = np.linalg.norm(ba)
    norm_bc = np.linalg.norm(bc)
    if norm_ba < 1e-5 or norm_bc < 1e-5:
        return 180.0
    cos_val = np.dot(ba, bc) / (norm_ba * norm_bc + 1e-6)
    cos_val = float(np.clip(cos_val, -1.0, 1.0))
    return float(np.degrees(np.arccos(cos_val)))


def angle_from_vertical(v: np.ndarray | Tuple[float, float]) -> float:
    """
    Computes the angle in degrees between vector v (shoulder to hip) and the vertical axis.
    0° = perfectly upright/vertical, 90° = horizontal.
    In image space, y increases downwards, so vertical is (0, 1).
    """
    vx, vy = float(v[0]), float(v[1])
    length = math.hypot(vx, vy)
    if length < 1e-5:
        return 0.0
    # Vector vertical down is (0, 1)
    cos_val = vy / length
    cos_val = max(-1.0, min(1.0, cos_val))
    return float(np.degrees(np.arccos(cos_val)))


def classify_frame_posture(
    bbox: List[float],
    kpts: np.ndarray,
    speed_ema: float,
    stationary_duration: float,
    walk_speed_duration: float,
    cfg_posture: PostureConfig,
    cfg_movement: MovementConfig,
    keypoint_conf: float = 0.35,
    min_valid_kps: int = 4,
) -> Tuple[str, str]:
    """
    Classifies instantaneous posture for a single frame.
    Returns: (posture_label, posture_source) where source is 'pose' or 'bbox_fallback'.
    """
    x1, y1, x2, y2 = bbox
    bbox_w = max(1.0, float(x2 - x1))
    bbox_h = max(1.0, float(y2 - y1))
    aspect_ratio = bbox_w / bbox_h

    scores = kpts[:, 2] if kpts.shape[1] >= 3 else np.ones(17)

    # Check keypoint availability for upper and lower body
    sh_valid = scores[L_SH] >= keypoint_conf and scores[R_SH] >= keypoint_conf
    hip_valid = scores[L_HIP] >= keypoint_conf and scores[R_HIP] >= keypoint_conf
    lower_kps = [L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN]
    valid_lower_count = sum(1 for k in lower_kps if scores[k] >= keypoint_conf)

    # If keypoints are insufficient, fall back to bbox geometry
    if not (sh_valid and hip_valid) or valid_lower_count < min_valid_kps:
        return _classify_bbox_fallback(aspect_ratio, speed_ema, cfg_movement)

    # Calculate key body geometry
    sh_mid = (kpts[L_SH, :2] + kpts[R_SH, :2]) / 2.0
    hip_mid = (kpts[L_HIP, :2] + kpts[R_HIP, :2]) / 2.0
    torso_vec = hip_mid - sh_mid
    torso_len = max(5.0, float(np.linalg.norm(torso_vec)))
    torso_angle = angle_from_vertical(torso_vec)

    # Knee angles
    knee_angles = []
    if scores[L_HIP] >= keypoint_conf and scores[L_KN] >= keypoint_conf and scores[L_AN] >= keypoint_conf:
        knee_angles.append(angle_2d(kpts[L_HIP, :2], kpts[L_KN, :2], kpts[L_AN, :2]))
    if scores[R_HIP] >= keypoint_conf and scores[R_KN] >= keypoint_conf and scores[R_AN] >= keypoint_conf:
        knee_angles.append(angle_2d(kpts[R_HIP, :2], kpts[R_KN, :2], kpts[R_AN, :2]))

    mean_knee_angle = float(np.mean(knee_angles)) if knee_angles else 180.0

    # Vertical order checks in image space (y grows downwards)
    hips_y = hip_mid[1]
    knees_y = []
    if scores[L_KN] >= keypoint_conf:
        knees_y.append(kpts[L_KN, 1])
    if scores[R_KN] >= keypoint_conf:
        knees_y.append(kpts[R_KN, 1])
    mean_knees_y = float(np.mean(knees_y)) if knees_y else hips_y + torso_len

    ankles_y = []
    if scores[L_AN] >= keypoint_conf:
        ankles_y.append(kpts[L_AN, 1])
    if scores[R_AN] >= keypoint_conf:
        ankles_y.append(kpts[R_AN, 1])
    mean_ankles_y = float(np.mean(ankles_y)) if ankles_y else mean_knees_y + torso_len

    # Vertical span from shoulders to ankles, normalised by torso — a lying person
    # is "collapsed" vertically even when the bbox aspect ratio is ambiguous.
    body_v_span = (mean_ankles_y - sh_mid[1]) / torso_len

    # Rules evaluated in strict order:
    # 1. LYING — reclined/horizontal torso. Catches couch/bed/floor poses that the
    #    old (angle>65 AND aspect>1.2 AND stationary) rule missed.
    lying_now = (
        torso_angle > 70.0                                   # torso ~horizontal
        or (torso_angle > 50.0 and aspect_ratio > 1.05)      # leaning + wide bbox
        or (torso_angle > 45.0 and body_v_span < 1.6         # short vertical body
            and stationary_duration >= 2.0)
    )
    if lying_now:
        return "LYING", "pose"

    # 2. BENDING: 35° < torso_angle <= 65° and hips above knees in image space (hips_y < knees_y)
    if cfg_posture.torso_upright_max_deg < torso_angle <= cfg_posture.torso_bending_max_deg and hips_y < mean_knees_y:
        return "BENDING", "pose"

    # 3. SITTING: torso_angle <= 35° and knee_angle < 120° and vertical span hip->ankle < 1.2 * torso_len
    hip_ankle_span = mean_ankles_y - hips_y
    if torso_angle <= cfg_posture.torso_upright_max_deg + 5.0 and mean_knee_angle < cfg_posture.sitting_knee_angle_max_deg and hip_ankle_span < 1.4 * torso_len:
        return "SITTING", "pose"

    # 4. WALKING: standing geometry and speed_ema > walk_speed sustained >= 0.5s
    if torso_angle <= cfg_posture.torso_upright_max_deg and mean_knee_angle > 130.0 and speed_ema > cfg_movement.walk_speed and walk_speed_duration >= 0.5:
        return "WALKING", "pose"

    # 5. STANDING: torso_angle <= 30° and knee_angle > 150° and hip above knee above ankle
    if torso_angle <= cfg_posture.torso_upright_max_deg and mean_knee_angle >= cfg_posture.standing_knee_angle_min_deg and hips_y <= mean_knees_y <= mean_ankles_y + 10.0:
        return "STANDING", "pose"

    # Secondary standing check if upright but knees partially bent or slightly occluded
    if torso_angle <= cfg_posture.torso_upright_max_deg and mean_knee_angle >= 135.0:
        return "STANDING", "pose"

    return "UNKNOWN", "pose"


def _classify_bbox_fallback(aspect_ratio: float, speed_ema: float, cfg_movement: MovementConfig) -> Tuple[str, str]:
    """Fallback when pose keypoints are occluded or too distant."""
    if aspect_ratio > 1.10:            # clearly wider than tall = lying
        return "LYING", "bbox_fallback"
    if speed_ema > cfg_movement.walk_speed:
        return "WALKING", "bbox_fallback"
    if aspect_ratio >= 0.85 and speed_ema <= cfg_movement.stationary_speed:
        return "SITTING", "bbox_fallback"
    return "STANDING", "bbox_fallback"


class PostureSmoother:
    """
    Temporal posture smoother with majority voting buffer and minimum dwell time filter.
    Eliminates frame-to-frame posture flickering.
    """

    def __init__(self, vote_window: int = 7, min_dwell_seconds: float = 0.8):
        self.vote_window = vote_window
        self.min_dwell_seconds = min_dwell_seconds
        self.votes: deque = deque(maxlen=vote_window)
        self.current_posture: str = "UNKNOWN"
        self.candidate_posture: Optional[str] = None
        self.candidate_since_ts: float = 0.0

    def update(self, raw_posture: str, timestamp: float) -> str:
        self.votes.append(raw_posture)
        if not self.votes:
            return self.current_posture

        # Majority vote in window
        counts = Counter(self.votes)
        majority_posture, majority_count = counts.most_common(1)[0]

        if self.current_posture == "UNKNOWN":
            self.current_posture = majority_posture
            self.candidate_posture = None
            return self.current_posture

        if majority_posture == self.current_posture:
            self.candidate_posture = None
            return self.current_posture

        # New majority candidate detected
        if self.candidate_posture != majority_posture:
            self.candidate_posture = majority_posture
            self.candidate_since_ts = timestamp
        else:
            if (timestamp - self.candidate_since_ts) >= self.min_dwell_seconds:
                self.current_posture = majority_posture
                self.candidate_posture = None

        return self.current_posture
