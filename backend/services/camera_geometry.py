"""
Camera-to-floor-plane geometry helpers (LEVEL 12) — the "common
coordinate system" build item. Uses cv2 (already a hard dependency
throughout this codebase for video decode) for the homography math
itself, rather than hand-rolling perspective-transform math the way
station_geometry.py hand-rolls point-in-polygon (that one avoided a new
dependency; here cv2 already IS the dependency, so using its own
battle-tested implementation is the smaller-surface choice).

Zone/overlap membership reuses station_geometry.point_in_polygon
directly — imported, not duplicated.
"""
from typing import List, Optional, Tuple

import cv2
import numpy as np

Point = Tuple[float, float]
Homography = List[List[float]]  # 3x3 matrix, JSON-serializable


def compute_homography(image_points: List[Point], floor_points: List[Point]) -> Homography:
    """Derives a homography mapping this camera's image-pixel points to
    floor-plane world points, from >=4 point correspondences. Used only
    by an offline calibration helper — never in the per-tick hot path."""
    if len(image_points) < 4 or len(image_points) != len(floor_points):
        raise ValueError("compute_homography needs >=4 matching image/floor point pairs")
    src = np.array(image_points, dtype=np.float32)
    dst = np.array(floor_points, dtype=np.float32)
    matrix, _ = cv2.findHomography(src, dst)
    if matrix is None:
        raise ValueError("cv2.findHomography could not derive a homography from these points")
    return matrix.tolist()


def apply_homography(point: Point, homography: Homography) -> Optional[Point]:
    """Maps one image-pixel point to its floor-plane coordinate. Returns
    None if the homography is degenerate at this point (a point at
    infinity after the perspective divide) rather than raising —
    callers treat that the same as "no floor-plane point available"."""
    matrix = np.array(homography, dtype=np.float64)
    src = np.array([[point]], dtype=np.float64)  # cv2.perspectiveTransform wants (N,1,2)
    dst = cv2.perspectiveTransform(src, matrix)
    x, y = float(dst[0, 0, 0]), float(dst[0, 0, 1])
    if not (np.isfinite(x) and np.isfinite(y)):
        return None
    return (x, y)
