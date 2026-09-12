"""
Small, dependency-free 2D geometry helpers for station/zone polygons
(LEVEL 7). This codebase already hand-rolls its own simple geometry
(centroid-distance matching in activity_classifier.py and
object_detection_normalizer.py) rather than pulling in a library for it —
point-in-polygon (ray-casting) is the same kind of small, well-understood
algorithm, so no new dependency (e.g. Shapely) was added for it.
"""
import math
from typing import List, Tuple

Point = Tuple[float, float]
Polygon = List[Point]


def point_in_polygon(point: Point, polygon: Polygon) -> bool:
    """Ray-casting point-in-polygon test. `polygon` is a list of (x, y)
    vertices in order (open — no need to repeat the first point at the end).
    Points exactly on an edge may go either way (standard ray-casting
    ambiguity) — acceptable for this use case (worker presence, not a
    precision measurement)."""
    if len(polygon) < 3:
        return False
    x, y = point
    inside = False
    n = len(polygon)
    x1, y1 = polygon[-1]
    for i in range(n):
        x2, y2 = polygon[i]
        if (y1 > y) != (y2 > y):
            x_intersect = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_intersect:
                inside = not inside
        x1, y1 = x2, y2
    return inside


def _point_to_segment_distance(p: Point, a: Point, b: Point) -> float:
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    proj_x, proj_y = ax + t * dx, ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def distance_to_polygon(point: Point, polygon: Polygon) -> float:
    """0.0 if point is inside the polygon, else the minimum distance from
    point to any polygon edge."""
    if point_in_polygon(point, polygon):
        return 0.0
    if len(polygon) < 2:
        return math.inf
    n = len(polygon)
    return min(
        _point_to_segment_distance(point, polygon[i], polygon[(i + 1) % n])
        for i in range(n)
    )


def polygon_centroid(polygon: Polygon) -> Point:
    """Simple vertex-average centroid (not area-weighted) — sufficient for
    a 'roughly here' fallback point, not a precision measurement."""
    if not polygon:
        return (0.0, 0.0)
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def bbox_bottom_center(bbox) -> Point:
    """The 'feet point' of a body bbox (x1, y1, x2, y2) — a more physically
    accurate stand-in for 'where is this person standing' than the bbox
    center Level 4/6 use for their own (different) association purposes."""
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, y2)
