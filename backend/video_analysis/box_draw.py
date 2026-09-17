"""Shared bbox+label drawing — was duplicated ad-hoc inside image_analysis.py
(the "Test a Single Image" synchronous path); factored out here so the video
job's object-detection-only output video (renderer.py's render_object_frame)
draws boxes the exact same way instead of a second copy of this logic."""
import cv2
import numpy as np

BOX_COLORS = {
    "pose": (34, 197, 94),      # green
    "hand": (59, 130, 246),     # blue
    "object": (14, 165, 233),   # cyan
    "named": (217, 70, 239),    # magenta — a matched named object
}


def draw_box(frame: np.ndarray, bbox, color, label: str) -> None:
    x1, y1, x2, y2 = [int(c) for c in bbox]
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
    if label:
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(frame, (x1, max(0, y1 - th - 8)), (x1 + tw + 6, y1), color, -1)
        cv2.putText(frame, label, (x1 + 3, max(12, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
