"""
ObjectEmbeddingExtractorAdapter — generic appearance-embedding extractor
for named-object re-identification (ad-hoc, post-LEVEL 16).

Mirrors ReIDExtractorAdapter's exact lazy-singleton shape (.get()/.reset(),
extract()/extract_batch(), RuntimeManager.get_torch_device()). Unlike
ReIDExtractorAdapter (which wraps a checkpoint actually trained for person
re-identification on MSMT17), there is no equivalent trained-for-object-
re-id checkpoint available here. This adapter instead uses a standard
torchvision ImageNet-pretrained backbone (MobileNetV3-Small) with its
classification head removed, as a generic visual-similarity feature
extractor — torchvision is already an installed dependency (see
requirements.txt), so this adds zero new dependency.

HONEST, DISCLOSED LIMITATION: this is a generic appearance-similarity
signal, not a model trained for object re-identification. Two visually
near-identical objects (e.g. two identical wrenches) may not be reliably
distinguished. The user explicitly chose this "full re-identification"
feature knowing this trade-off (no object-specific re-id
dataset/checkpoint exists to source instead). See LEVEL_ADHOC_STATUS.md.

Pretrained weights download on first use (torchvision's own weights URL,
cached under the standard torch hub cache dir) — not committed, same
"downloaded on first use" convention as every other model file in this repo.
"""
import threading
from typing import List, Optional

import numpy as np

_INPUT_SIZE = 224
_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)


def is_available() -> bool:
    """Whether torchvision is importable — pure import check, no download,
    safe to call speculatively. The pretrained-weights download itself is
    attempted lazily on first ObjectEmbeddingExtractorAdapter.get() call and
    can fail (no network) without this check catching it — mirrors
    ReIDExtractorAdapter's own is_available()/construction split, except the
    failure mode here is "no internet" rather than "checkpoint missing"."""
    try:
        import torchvision  # noqa: F401
        return True
    except ImportError:
        return False


class ObjectEmbeddingExtractorAdapter:
    """Lazy singleton wrapping a torchvision MobileNetV3-Small backbone
    (classification head removed) for generic appearance embeddings.
    Mirrors ReIDExtractorAdapter's shape."""

    _instance: Optional["ObjectEmbeddingExtractorAdapter"] = None
    _lock = threading.Lock()
    # Separate from _lock (singleton get()/reset() construction only).
    # PyTorch documents no guarantee that concurrent forward passes on a
    # shared nn.Module instance from multiple threads are safe, and this
    # class is a shared singleton reused by every caller via .get() —
    # held only around the actual backbone forward pass below.
    _infer_lock = threading.Lock()

    def __init__(self):
        from ..runtime_service import get_runtime_manager
        import torch
        import torchvision
        from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights

        self._device = torch.device(get_runtime_manager().get_torch_device())
        model = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1)
        # Drop the classification head — .features + global average pool
        # gives a 576-d pooled feature vector, the standard "backbone as
        # embedding extractor" pattern.
        self._backbone = model.features
        self._pool = torch.nn.AdaptiveAvgPool2d(1)
        self._backbone.to(self._device)
        self._backbone.eval()
        self.embedding_dim = 576

    @property
    def device(self) -> str:
        return str(self._device)

    @staticmethod
    def _preprocess(crop_bgr: np.ndarray) -> np.ndarray:
        import cv2

        resized = cv2.resize(crop_bgr, (_INPUT_SIZE, _INPUT_SIZE))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        rgb = (rgb - np.array(_IMAGENET_MEAN, dtype=np.float32)) / np.array(_IMAGENET_STD, dtype=np.float32)
        return rgb.transpose(2, 0, 1)

    def extract(self, crop_bgr: np.ndarray) -> np.ndarray:
        """One object crop (BGR, any size) -> a 576-d, L2-normalized
        generic appearance embedding."""
        return self.extract_batch([crop_bgr])[0]

    def extract_batch(self, crops_bgr: List[np.ndarray]) -> np.ndarray:
        import torch
        import torch.nn.functional as F

        if not crops_bgr:
            return np.zeros((0, self.embedding_dim), dtype=np.float32)

        batch = np.stack([self._preprocess(c) for c in crops_bgr])
        tensor = torch.from_numpy(batch).to(self._device)

        with torch.no_grad():
            with self._infer_lock:
                features = self._backbone(tensor)
            pooled = self._pool(features).flatten(1)
            pooled = F.normalize(pooled, p=2, dim=1)

        return pooled.cpu().numpy()

    @classmethod
    def get(cls) -> "ObjectEmbeddingExtractorAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('object_naming', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
