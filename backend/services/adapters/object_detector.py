"""
ObjectDetectorAdapter — pluggable YOLO-family object detector (LEVEL 6).

Wraps ultralytics.YOLO directly (already a dependency via the pose
pipeline). The model file at OBJECT_DETECTOR_MODEL_PATH is the single
source of truth for what classes can be detected — swapping in a future
custom-trained checkpoint (real industrial classes) is a config change,
not a code change. This adapter never remaps/filters class names; that's
object_detection_normalizer.py's job, mirroring the separation Level 4
used between this adapter layer and hand_object_normalizer.py.

Industrial/tool classes (screwdriver, wrench, drill, grinder, ...) don't
exist in the stock COCO-pretrained checkpoint's 80 classes at all — no
amount of confidence-threshold tuning surfaces a class the model was
never trained on. Two real ways to get them, and this adapter supports
both without further code changes:
  1. A custom-trained checkpoint (fine-tuned YOLO on a labeled industrial-
     tool dataset) — point OBJECT_DETECTOR_MODEL_PATH at it; highest
     accuracy, but needs a labeled dataset + training run this session
     can't produce on its own.
  2. An open-vocabulary "YOLO-World" checkpoint (ultralytics.YOLOWorld) —
     detects an arbitrary list of *text-prompted* class names with zero
     training, at real cost: lower precision/recall than a model actually
     trained on those classes, and a heavier model (extra ~26MB weights +
     a one-time ~340MB CLIP text-encoder download on first use). Selected
     automatically here when OBJECT_DETECTOR_MODEL_PATH's filename
     contains "world" (matching ultralytics' own naming convention for
     these checkpoints, e.g. yolov8s-worldv2.pt) — set_classes() is then
     called once at load time with OBJECT_DETECTOR_VOCAB.

Known gap: like HandObjectDetectorAdapter (LEVEL 1), device selection is
whatever ultralytics/torch auto-picks — it does not read from
RuntimeManager. Not patched here for the same reason as LEVEL 1's gap:
nothing forces the decision since OBJECT_DETECTOR_ENABLED defaults off.
"""
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np


def is_available(model_path: Optional[str] = None) -> bool:
    """Whether the configured model checkpoint exists on disk.

    Pure file-existence check — no ultralytics/torch import, safe to call
    speculatively without paying any model-loading cost."""
    from ...config import OBJECT_DETECTOR_MODEL_PATH

    path = Path(model_path or OBJECT_DETECTOR_MODEL_PATH)
    return path.is_file()


@dataclass
class RawDetection:
    """One detection straight from the model — bbox in frame coordinates,
    raw_class_name exactly as the checkpoint's own .names reports it (no
    remapping/filtering; that's the normalizer's job)."""

    bbox: tuple  # (x1, y1, x2, y2)
    confidence: float
    raw_class_name: str


class ObjectDetectorAdapter:
    """Lazy singleton wrapping ultralytics.YOLO for generic object
    detection. Mirrors HandObjectDetectorAdapter's lazy-singleton shape
    (.get()/.reset())."""

    _instance: Optional["ObjectDetectorAdapter"] = None
    _lock = threading.Lock()
    # Separate from _lock (which only guards the singleton get()/reset()
    # construction, held briefly and rarely). This one is held on every
    # detect() call, for the duration of the actual model inference —
    # ultralytics' own docs (Thread-Safe Inference guide) say sharing one
    # YOLO instance across threads without synchronization is unsafe, and
    # this class is a shared singleton reused by every camera thread via
    # .get(). Reusing _lock here would serialize inference against the
    # rare one-time construction path for no reason; kept separate.
    _infer_lock = threading.Lock()

    def __init__(self, model_path: Optional[str] = None, confidence: Optional[float] = None):
        from ...config import OBJECT_DETECTOR_MODEL_PATH, OBJECT_DETECTOR_CONFIDENCE, get_custom_detection_prompts

        path = model_path or OBJECT_DETECTOR_MODEL_PATH
        if not is_available(path):
            raise RuntimeError(f"object detector model not found at {path}")
        self.confidence = confidence if confidence is not None else OBJECT_DETECTOR_CONFIDENCE

        if 'world' in Path(path).name.lower():
            from ultralytics import YOLOWorld
            self._model = YOLOWorld(path)
            vocab = get_custom_detection_prompts()
            if vocab:
                self._model.set_classes(vocab)
        else:
            from ultralytics import YOLO
            self._model = YOLO(path)

    def set_vocab(self, prompts: list) -> bool:
        """Re-run set_classes() with a new prompt list on a YOLO-World
        checkpoint. No-op (returns False) on a plain YOLO checkpoint,
        which has no set_classes() method — mirrors __init__'s own
        'world' in filename gating, but checked via hasattr so this
        stays correct even if that naming convention changes."""
        if hasattr(self._model, 'set_classes'):
            self._model.set_classes(list(prompts))
            return True
        return False

    @property
    def class_names(self) -> dict:
        """The loaded checkpoint's own class names ({index: name}) — always
        reflects whatever model is actually loaded, never a hardcoded
        assumption about which classes exist."""
        return dict(self._model.names)

    def detect(self, frame: np.ndarray, confidence: Optional[float] = None) -> list:
        """`confidence` overrides self.confidence for this one call —
        lets callers read a live, Settings-adjustable threshold
        (config.get_object_detector_confidence()) without needing to
        reset/reload this singleton, mirroring every other live-settable
        value's "no restart needed" convention."""
        conf = confidence if confidence is not None else self.confidence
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
    def get(cls) -> "ObjectDetectorAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('object_detector', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
