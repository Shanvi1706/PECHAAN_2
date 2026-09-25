"""
YoloeAdapter — OpenVocabDetector backend using ultralytics.YOLOE (Ultralytics
"Real-Time Seeing Anything"). Text-prompt open-vocabulary detection via
set_classes()/get_text_pe(), same public shape as YOLO-World but a separate
model family (confirmed via the installed ultralytics==8.4.132 source:
`from ultralytics import YOLOE` is a distinct class from YOLOWorld, not the
same class loaded by filename convention).

Same lazy-singleton + inference-lock template as object_detector.py and its
sibling adapters. Requires a pre-staged local checkpoint under
models/object_detector/ (confirmed decision — consistent with how
yolov8s-worldv2.pt is staged today, keeps the app usable fully offline once
set up). The first set_classes() call additionally downloads a ~254MB text
encoder from the network — a one-time, unavoidable online step distinct from
the checkpoint file itself (Ultralytics' own docs: this asset isn't a model
checkpoint and can't be pre-staged the same way).
"""
import threading
from pathlib import Path
from typing import Optional

import numpy as np

from .object_detector import RawDetection
from .open_vocab_detector import OpenVocabDetector


def is_available(model_path: Optional[str] = None) -> bool:
    """Pure file-existence check — no ultralytics/torch import, mirrors
    object_detector.py's is_available()."""
    from ...config import OPEN_VOCAB_YOLOE_MODEL_PATH

    path = Path(model_path or OPEN_VOCAB_YOLOE_MODEL_PATH)
    return path.is_file()


class YoloeAdapter(OpenVocabDetector):
    _instance: Optional["YoloeAdapter"] = None
    _lock = threading.Lock()
    # Separate from _lock for the same reason as ObjectDetectorAdapter's
    # _infer_lock: held only around the actual predict() call, so
    # construction (rare) never serializes against inference (per-frame).
    _infer_lock = threading.Lock()

    def __init__(self, model_path: Optional[str] = None):
        from ...config import OPEN_VOCAB_YOLOE_MODEL_PATH

        path = model_path or OPEN_VOCAB_YOLOE_MODEL_PATH
        if not is_available(path):
            raise RuntimeError(f"YOLOE model not found at {path}")
        from ultralytics import YOLOE
        self._model = YOLOE(path)
        self._last_prompts: Optional[tuple] = None

    @property
    def class_names(self) -> dict:
        return dict(self._model.names)

    def detect(self, frame: np.ndarray, prompts: list, confidence: Optional[float] = None) -> list:
        from ...config import get_object_detector_confidence

        key = tuple(prompts or [])
        if key and key != self._last_prompts:
            self._model.set_classes(list(key))
            self._last_prompts = key
        conf = confidence if confidence is not None else get_object_detector_confidence()
        with self._infer_lock:
            results = self._model.predict(source=frame, conf=conf, verbose=False)
        if not results:
            return []
        r = results[0]
        if r.boxes is None or len(r.boxes) == 0:
            return []
        xyxy = r.boxes.xyxy.cpu().numpy()
        confs = r.boxes.conf.cpu().numpy()
        cls_ids = r.boxes.cls.cpu().numpy().astype(int)
        names = self.class_names
        return [
            RawDetection(
                bbox=(float(xyxy[i][0]), float(xyxy[i][1]), float(xyxy[i][2]), float(xyxy[i][3])),
                confidence=float(confs[i]),
                raw_class_name=names.get(int(cls_ids[i]), str(cls_ids[i])),
            )
            for i in range(len(xyxy))
        ]

    @classmethod
    def get(cls) -> "YoloeAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('yoloe_detector', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
