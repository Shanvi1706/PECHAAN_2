"""
HandObjectDetectorAdapter — stable wrapper around the vendored 100DOH
(hand_object_detector_pytorch) proof-of-concept.

LEVEL 1 scope: this adapter makes the 100DOH model importable and callable
with a typed, documented return shape instead of the vendored module's raw
undocumented tuple. It does NOT wire 100DOH into any router, camera stream,
video-analysis job, or database — that integration is LEVEL 4's job.

Known gap (see LEVEL1_STATUS.md): the underlying HandObjectDetector always
auto-picks cuda -> mps -> cpu on construction and has no way to be forced
onto CPU, so it does not respect RuntimeManager's global mode setting the
way every other adapter in this codebase does. Deferred to LEVEL 4 rather
than patched here, since nothing in the app calls this adapter yet.
"""
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[3]
_HANDOBDET_ROOT = _REPO_ROOT / "hand_object_detector_pytorch"
_CHECKPOINT = (
    _HANDOBDET_ROOT
    / "handobdet"
    / "models"
    / "res101_handobj_100K"
    / "pascal_voc"
    / "faster_rcnn_1_8_132028.pth"
)


def is_available() -> bool:
    """Whether the vendored 100DOH checkout + checkpoint are present on disk.

    Pure file-existence check — no torch/handobdet import, safe to call
    speculatively (e.g. from a future System Info page) without paying any
    model-loading cost.
    """
    return _HANDOBDET_ROOT.is_dir() and _CHECKPOINT.is_file()


@dataclass
class HandObjectDetections:
    """Typed result of one HandObjectDetectorAdapter.detect() call.

    hands / objects: the vendored detector's raw per-detection rows (bbox[4],
    score, contact_state, offset_vector[3], hand_side for hands; only the
    first 5 columns are meaningful for objects), or None when nothing cleared
    the confidence threshold — None is a valid, expected "no detection"
    result on a frame with no hand/object content, not a failure.
    device: the torch device string the underlying model actually loaded on
    (whatever it auto-picked — see the module docstring's known gap).
    """
    hands: Optional[np.ndarray]
    objects: Optional[np.ndarray]
    device: str


class HandObjectDetectorAdapter:
    """Lazy singleton wrapping handobdet.hand_object_detector.HandObjectDetector.

    Mirrors the lazy-singleton pattern already used by face_engine.get_app()
    and pose_estimator.get_pose_model_bundle() — construct once, reuse, and
    provide reset() for callers that need to force a rebuild.
    """

    _instance: Optional["HandObjectDetectorAdapter"] = None
    _lock = threading.Lock()
    # Separate from _lock (singleton get()/reset() construction only).
    # This vendored Faster-R-CNN-based detector documents no thread-safety
    # guarantee for concurrent detect() calls on a shared instance, and
    # this class is a shared singleton reused by every camera thread via
    # .get() — held only around the actual inference call below.
    _infer_lock = threading.Lock()

    def __init__(self, input_format: str = "BGR", thresh_obj: float = 0.5, thresh_hands: float = 0.5):
        if not is_available():
            raise RuntimeError(
                "hand_object_detector_pytorch/ (vendored, gitignored third-party "
                "checkout) or its checkpoint is missing on this machine."
            )
        if str(_HANDOBDET_ROOT) not in sys.path:
            sys.path.insert(0, str(_HANDOBDET_ROOT))
        from handobdet.hand_object_detector import HandObjectDetector

        self._detector = HandObjectDetector(
            input_format=input_format, tresh_obj=thresh_obj, thresh_hands=thresh_hands
        )

    @property
    def device(self) -> str:
        return str(self._detector.device)

    def detect(self, frame_bgr: np.ndarray) -> HandObjectDetections:
        with self._infer_lock:
            hand_dets, obj_dets = self._detector.detect(frame_bgr)
        return HandObjectDetections(hands=hand_dets, objects=obj_dets, device=self.device)

    @classmethod
    def get(cls) -> "HandObjectDetectorAdapter":
        """Get (or build once) the shared adapter instance."""
        if cls._instance is not None:
            return cls._instance
        with cls._lock:
            if cls._instance is None:
                from .. import model_load_diagnostics
                cls._instance = model_load_diagnostics.timed_load('hand_object', cls)
            return cls._instance

    @classmethod
    def reset(cls) -> None:
        """Drop the shared instance so the next get() rebuilds it.

        Not wired into RuntimeManager._reload_models() yet — this adapter
        doesn't respect the mode setting internally (see module docstring),
        so auto-resetting it on a mode change would be misleading. Revisit
        once/if LEVEL 4 makes the underlying device selection overridable.
        """
        with cls._lock:
            cls._instance = None
