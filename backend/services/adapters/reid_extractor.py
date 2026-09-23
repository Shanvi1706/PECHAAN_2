"""
ReIDExtractorAdapter — appearance-embedding extractor for cross-camera
worker handoff (LEVEL 12). Wraps the vendored OSNet x0.25 architecture
(osnet_arch.py) with a real MSMT17-trained checkpoint.

Mirrors ObjectDetectorAdapter's lazy-singleton shape (.get()/.reset()).
Unlike HandObjectDetectorAdapter (LEVEL 1) and ObjectDetectorAdapter
(LEVEL 6), whose device selection is whatever the wrapped
library/model auto-picks (a documented gap in both), this adapter
builds and places the model itself, so it uses
RuntimeManager.get_torch_device() properly from the start — there's no
third-party auto-pick behavior to work around here.

Checkpoint: not committed (matches every other model file in this repo
— models/ is gitignored, downloaded on first use). If missing at
REID_MODEL_PATH, __init__ makes one best-effort attempt to fetch it
from the original author's own Hugging Face mirror
(huggingface.co/kaiyangzhou/osnet, MIT-licensed, plain HTTPS — no
Google Drive confirmation-page fragility) via the stdlib's
urllib.request, so no new dependency is needed just to fetch a file.
A failed download simply leaves is_available() False and the caller's
REID_ENABLED feature stays off — never a hard crash.
"""
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional

import numpy as np

from .osnet_arch import osnet_x0_25

_CHECKPOINT_URL = (
    "https://huggingface.co/kaiyangzhou/osnet/resolve/main/"
    "osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_"
    "b64_fb10_softmax_labelsmooth_flip_jitter.pth"
)
_INPUT_HEIGHT, _INPUT_WIDTH = 256, 128
_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)


def is_available(model_path: Optional[str] = None) -> bool:
    """Whether the checkpoint exists on disk (after a best-effort
    download attempt if it's missing) — pure file-existence check
    otherwise, no torch import, safe to call speculatively."""
    from ...config import REID_MODEL_PATH

    path = Path(model_path or REID_MODEL_PATH)
    if path.is_file():
        return True
    return _try_download_checkpoint(path)


def _try_download_checkpoint(path: Path) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(_CHECKPOINT_URL, tmp_path)
        tmp_path.rename(path)
        return True
    except (urllib.error.URLError, OSError):
        return False


class ReIDExtractorAdapter:
    """Lazy singleton wrapping the vendored OSNet x0.25 for appearance
    embeddings. Mirrors ObjectDetectorAdapter's shape."""

    _instance: Optional["ReIDExtractorAdapter"] = None
    _lock = threading.Lock()
    # Separate from _lock (singleton get()/reset() construction only).
    # PyTorch documents no guarantee that concurrent forward passes on a
    # shared nn.Module instance from multiple threads are safe, and this
    # class is a shared singleton reused by every camera thread via .get()
    # — held only around the actual model forward pass below.
    _infer_lock = threading.Lock()

    def __init__(self, model_path: Optional[str] = None):
        from ...config import REID_MODEL_PATH
        from ..runtime_service import get_runtime_manager

        path = model_path or REID_MODEL_PATH
        if not is_available(path):
            raise RuntimeError(f"ReID checkpoint not found and could not be downloaded to {path}")

        import torch

        self._device = torch.device(get_runtime_manager().get_torch_device())
        self._model = osnet_x0_25(num_classes=1)
        state_dict = torch.load(path, map_location="cpu", weights_only=False)
        model_dict = self._model.state_dict()
        filtered = {}
        for k, v in state_dict.items():
            k = k[7:] if k.startswith("module.") else k
            if k in model_dict and model_dict[k].shape == v.shape:
                filtered[k] = v
        model_dict.update(filtered)
        self._model.load_state_dict(model_dict)
        self._model.to(self._device)
        self._model.eval()

    @property
    def device(self) -> str:
        return str(self._device)

    @staticmethod
    def _preprocess(crop_bgr: np.ndarray) -> np.ndarray:
        """One BGR crop (any size) -> a (3, H, W) float32 CHW array,
        resized/normalized to OSNet's expected input. Shared by
        extract() and extract_batch() so both preprocess identically."""
        import cv2

        resized = cv2.resize(crop_bgr, (_INPUT_WIDTH, _INPUT_HEIGHT))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        rgb = (rgb - np.array(_IMAGENET_MEAN, dtype=np.float32)) / np.array(_IMAGENET_STD, dtype=np.float32)
        return rgb.transpose(2, 0, 1)

    def extract(self, crop_bgr: np.ndarray) -> np.ndarray:
        """One worker body crop (BGR, any size) -> a 512-d, L2-normalized
        appearance embedding. Cosine similarity of two such embeddings is
        the appearance-evidence signal worker_identity_link.py consumes."""
        return self.extract_batch([crop_bgr])[0]

    def extract_batch(self, crops_bgr: List[np.ndarray]) -> np.ndarray:
        """LEVEL 13: N worker body crops -> one (N, 512) L2-normalized
        embedding array via a single forward pass — a real win whenever
        more than one worker is in a handoff zone in the same tick,
        instead of N separate extract() calls. extract() is just
        extract_batch([crop])[0], so both stay in sync by construction."""
        import torch
        import torch.nn.functional as F

        if not crops_bgr:
            return np.zeros((0, 512), dtype=np.float32)

        batch = np.stack([self._preprocess(c) for c in crops_bgr])
        tensor = torch.from_numpy(batch).to(self._device)

        with torch.no_grad():
            with self._infer_lock:
                embeddings = self._model(tensor)
            embeddings = F.normalize(embeddings, p=2, dim=1)

        return embeddings.cpu().numpy()

    @classmethod
    def get(cls) -> "ReIDExtractorAdapter":
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('reid', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            cls._instance = None
