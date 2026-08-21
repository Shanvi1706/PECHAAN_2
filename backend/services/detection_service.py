"""
Face detector — thin wrapper over the shared InsightFace engine
(``buffalo_sc`` SCRFD ``det_500m`` by default).

Returns bounding boxes, confidence scores, and 5-point facial landmarks (kpss)
for downstream face alignment before embedding. The public ``detect()`` shape
is unchanged from the previous SCRFD-10G implementation, so every call site
(camera loop, enrolment, video analysis) keeps working without edits.
"""
import numpy as np

from ..config import logger
from . import face_engine


class FaceDetector:
    """Singleton facade over the shared engine's detection model."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        # Touch the shared engine so a clear error surfaces early if the model
        # pack is missing. The engine itself is the real singleton.
        face_engine.detect_model()
        logger.debug('FaceDetector ready (shared engine: %s)', face_engine.model_pack())

    def detect(self, img: np.ndarray) -> tuple[list, list, list]:
        """
        Returns (boxes, scores, kpss):
          boxes  — list of [x1, y1, x2, y2] ints
          scores — list of float confidence values
          kpss   — list of 5x2 landmark arrays (or None per face if unavailable)
        """
        det = face_engine.detect_model()
        bboxes, raw_kpss = det.detect(img, max_num=20, metric='default')
        boxes, scores, kpss = [], [], []
        for i, bbox in enumerate(bboxes):
            x1, y1, x2, y2, score = bbox
            boxes.append([int(x1), int(y1), int(x2), int(y2)])
            scores.append(float(score))
            kpss.append(raw_kpss[i] if raw_kpss is not None and i < len(raw_kpss) else None)
        return boxes, scores, kpss
