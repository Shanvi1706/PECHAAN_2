"""
YoloWorldAdapter — OpenVocabDetector wrapper around the existing, already-
working ObjectDetectorAdapter (LEVEL 6). Deliberately does NOT reimplement
YOLO-World loading: object_detector.py already does this correctly (lazy
singleton, inference lock, set_classes() on load), so this class only
adds the shared-prompts re-embedding step and delegates everything else.
"""
import threading
from typing import Optional

import numpy as np

from .object_detector import ObjectDetectorAdapter
from .open_vocab_detector import OpenVocabDetector


class YoloWorldAdapter(OpenVocabDetector):
    _instance: Optional["YoloWorldAdapter"] = None
    _lock = threading.Lock()

    def __init__(self):
        self._inner = ObjectDetectorAdapter.get()
        self._last_prompts: Optional[tuple] = None

    def detect(self, frame: np.ndarray, prompts: list, confidence: Optional[float] = None) -> list:
        key = tuple(prompts or [])
        if key and key != self._last_prompts:
            if self._inner.set_vocab(list(key)):
                self._last_prompts = key
        return self._inner.detect(frame, confidence=confidence)

    @classmethod
    def get(cls) -> "YoloWorldAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
        ObjectDetectorAdapter.reset()
