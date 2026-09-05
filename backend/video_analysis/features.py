import math
from typing import List, Tuple, Optional
import numpy as np


# Keypoint indices (COCO-17)
NOSE = 0
L_EYE, R_EYE = 1, 2
L_EAR, R_EAR = 3, 4
L_SH, R_SH = 5, 6
L_EL, R_EL = 7, 8
L_WR, R_WR = 9, 10
L_HIP, R_HIP = 11, 12
L_KN, R_KN = 13, 14
L_AN, R_AN = 15, 16

LIMB_KPS = [L_EL, R_EL, L_WR, R_WR]


def euclidean_dist(p1: np.ndarray | Tuple[float, float], p2: np.ndarray | Tuple[float, float]) -> float:
    """Euclidean distance between two 2D points."""
    return float(math.hypot(p1[0] - p2[0], p1[1] - p2[1]))


def compute_scales(
    bbox: List[float],
    kpts: np.ndarray,
    keypoint_conf: float = 0.35,
) -> Tuple[float, float, int]:
    """
    Computes body_scale (bbox height) and torso_scale (shoulder-hip distance).
    Returns (body_scale, torso_scale, valid_keypoints_count).
    """
    x1, y1, x2, y2 = bbox
    bbox_h = max(1.0, float(y2 - y1))
    body_scale = max(bbox_h, 1.0)

    # Check keypoint validity
    scores = kpts[:, 2] if kpts.shape[1] >= 3 else np.ones(17, dtype=float)
    valid_count = int(np.sum(scores >= keypoint_conf))

    torso_len = 0.0
    if scores[L_SH] >= keypoint_conf and scores[R_SH] >= keypoint_conf and \
       scores[L_HIP] >= keypoint_conf and scores[R_HIP] >= keypoint_conf:
        sh_mid = (kpts[L_SH, :2] + kpts[R_SH, :2]) / 2.0
        hip_mid = (kpts[L_HIP, :2] + kpts[R_HIP, :2]) / 2.0
        torso_len = euclidean_dist(sh_mid, hip_mid)

    torso_scale = torso_len if torso_len > 5.0 else bbox_h * 0.30
    return body_scale, torso_scale, valid_count


def compute_body_speed(
    center_now: Tuple[float, float],
    center_prev: Tuple[float, float],
    dt: float,
    body_scale: float,
    current_ema: float,
    alpha: float = 0.30,
) -> Tuple[float, float]:
    """
    Computes normalised whole-body speed (body-heights / second) and its EMA.
    """
    if dt <= 1e-6:
        return 0.0, current_ema

    dist_px = euclidean_dist(center_now, center_prev)
    raw_speed = (dist_px / dt) / max(body_scale, 1.0)
    new_ema = alpha * raw_speed + (1.0 - alpha) * current_ema
    return float(raw_speed), float(new_ema)


def compute_limb_activity(
    kpts_now: np.ndarray,
    kpts_prev: np.ndarray,
    center_now: Tuple[float, float],
    center_prev: Tuple[float, float],
    dt: float,
    torso_scale: float,
    current_ema: float,
    keypoint_conf: float = 0.35,
    alpha: float = 0.30,
) -> Tuple[float, float]:
    """
    Computes limb activity (elbows + wrists) in torso-lengths / second with
    whole-body translation removed, preventing walking from appearing as arm work.
    """
    if dt <= 1e-6:
        return 0.0, current_ema

    scores_now = kpts_now[:, 2] if kpts_now.shape[1] >= 3 else np.ones(17)
    scores_prev = kpts_prev[:, 2] if kpts_prev.shape[1] >= 3 else np.ones(17)

    valid_kps = [
        k for k in LIMB_KPS
        if scores_now[k] >= keypoint_conf and scores_prev[k] >= keypoint_conf
    ]

    if not valid_kps:
        # Hold last EMA value if keypoints unavailable
        return current_ema, current_ema

    body_dx = center_now[0] - center_prev[0]
    body_dy = center_now[1] - center_prev[1]

    dists = []
    for k in valid_kps:
        curr_x = kpts_now[k, 0] - body_dx
        curr_y = kpts_now[k, 1] - body_dy
        prev_x = kpts_prev[k, 0]
        prev_y = kpts_prev[k, 1]
        dists.append(math.hypot(curr_x - prev_x, curr_y - prev_y))

    mean_dist = sum(dists) / len(dists)
    raw_limb = (mean_dist / dt) / max(torso_scale, 1.0)
    new_ema = alpha * raw_limb + (1.0 - alpha) * current_ema
    return float(raw_limb), float(new_ema)


def compute_stability_radius(
    center_history: List[Tuple[float, float, float]],
    body_scale: float,
) -> float:
    """
    Computes the positional stability (std deviation of normalised center positions).
    center_history contains tuples: (timestamp, cx, cy)
    """
    if len(center_history) < 3 or body_scale <= 1.0:
        return 0.0

    pts = np.array([[c[1], c[2]] for c in center_history], dtype=np.float32) / body_scale
    std_xy = np.std(pts, axis=0)
    return float(math.hypot(std_xy[0], std_xy[1]))
