"""
GroundingDinoAdapter — OpenVocabDetector backend using HuggingFace
transformers' native Grounding DINO (AutoModelForZeroShotObjectDetection +
IDEA-Research/grounding-dino-tiny), not the standalone groundingdino-py
package. groundingdino-py hasn't been updated on PyPI since May 2023, and
the official IDEA-Research repo's own README now points to a hosted
"Grounding DINO 1.5" API as its recommended successor, with the original
still requiring a from-source `pip install -e .` and a CUDA build step
(CPU fallback available but this is the exact heavy vendoring pattern the
now-removed SAM3 integration used). transformers' reimplementation is pure
PyTorch, actively maintained, and has a documented CPU path — a plain
`pip install transformers` new dependency instead.

Same lazy-singleton + inference-lock template as the other two adapters,
though there's no local-checkpoint pre-staging here: the ~172MB
grounding-dino-tiny checkpoint auto-downloads from the HF Hub on first
`.from_pretrained()` call and is cached under ~/.cache/huggingface — this
project already has HF_TOKEN configured in .env (previously used by the
now-removed SAM3 integration), so Hub auth is already in place if needed.
"""
import threading
from typing import Optional

import numpy as np
from PIL import Image

from .object_detector import RawDetection
from .open_vocab_detector import OpenVocabDetector

MODEL_ID = "IDEA-Research/grounding-dino-tiny"
# Not part of the shared confidence knob — Grounding DINO's own two-stage
# thresholding (box threshold + a separate text-matching threshold) needs
# both; only the box threshold maps onto the app's single confidence
# setting, this is the model's own documented default for the other one.
TEXT_THRESHOLD = 0.3


def is_available() -> bool:
    """Whether the `transformers` package is installed — there's no local
    checkpoint file to pre-stage here (unlike the YOLOE/YOLO-World
    adapters), since the model auto-downloads from the HF Hub on first
    use and is cached outside the repo."""
    import importlib.util
    return importlib.util.find_spec('transformers') is not None


class GroundingDinoAdapter(OpenVocabDetector):
    _instance: Optional["GroundingDinoAdapter"] = None
    _lock = threading.Lock()
    _infer_lock = threading.Lock()

    def __init__(self):
        if not is_available():
            raise RuntimeError("transformers is not installed — required for the grounding_dino backend")
        import torch
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

        self._torch = torch
        self._device = "cpu"  # consistent with USE_CUDA=0 throughout this project
        self._processor = AutoProcessor.from_pretrained(MODEL_ID)
        self._model = AutoModelForZeroShotObjectDetection.from_pretrained(MODEL_ID).to(self._device)
        self._model.eval()

    def detect(self, frame: np.ndarray, prompts: list, confidence: Optional[float] = None) -> list:
        from ...config import get_object_detector_confidence

        if not prompts:
            return []
        conf = confidence if confidence is not None else get_object_detector_confidence()
        # frame is BGR (opencv convention, matching every other adapter here); PIL expects RGB.
        image = Image.fromarray(frame[:, :, ::-1])
        with self._infer_lock:
            inputs = self._processor(images=image, text=[list(prompts)], return_tensors="pt").to(self._device)
            with self._torch.no_grad():
                outputs = self._model(**inputs)
            results = self._processor.post_process_grounded_object_detection(
                outputs,
                inputs.input_ids,
                threshold=conf,
                text_threshold=TEXT_THRESHOLD,
                target_sizes=[image.size[::-1]],
            )
        if not results:
            return []
        result = results[0]
        boxes = result["boxes"]
        scores = result["scores"]
        # Newer transformers versions return human-readable "text_labels";
        # fall back to "labels" for older ones (already phrase strings per
        # the documented usage this adapter follows).
        labels = result.get("text_labels", result.get("labels"))
        return [
            RawDetection(
                bbox=tuple(float(v) for v in boxes[i].tolist()),
                confidence=float(scores[i]),
                raw_class_name=str(labels[i]) if labels is not None else "unknown",
            )
            for i in range(len(boxes))
        ]

    @classmethod
    def get(cls) -> "GroundingDinoAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('grounding_dino_detector', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
