"""
OpenVocabDetector — shared interface + factory for pluggable open-vocabulary
object detection backends (Phase 1 of the multi-model tool-detection feature).

Three interchangeable backends implement this interface: YoloWorldAdapter
(wraps the existing ObjectDetectorAdapter), YoloeAdapter, and
GroundingDinoAdapter. All three produce the same RawDetection list
(object_detector.py's dataclass — bbox, confidence, raw_class_name), so
everything downstream (object_detection_normalizer.normalize/associate,
camera_service's live_object_detections, the /stream/status endpoint, the
frontend "Detected Objects" panel) is completely unaware of which backend is
active. Selected via config.get_open_vocab_detector_backend()
(OPEN_VOCAB_DETECTOR env var) and instantiated through get_open_vocab_detector()
below, which lazy-loads only the selected backend's model — the other two are
never constructed, so switching backends never pays more than one model's
memory/load cost at a time.
"""
from abc import ABC, abstractmethod
from typing import Optional

import numpy as np

from .object_detector import RawDetection


class OpenVocabDetector(ABC):
    """Common interface every open-vocabulary detection backend implements.

    `prompts` is passed on every call (not just baked in at construction)
    so the shared CUSTOM_DETECTION_PROMPTS vocabulary can change without
    rebuilding the underlying singleton — each implementation is
    responsible for only re-running its (often expensive) text-embedding
    step when the prompt list actually changed since the last call."""

    @abstractmethod
    def detect(self, frame: np.ndarray, prompts: list, confidence: Optional[float] = None) -> list:
        """Returns list[RawDetection] — never None, empty list when nothing
        is detected, mirroring ObjectDetectorAdapter.detect()'s contract."""
        raise NotImplementedError


def open_vocab_detector_available() -> bool:
    """Whether the CURRENTLY SELECTED backend
    (config.get_open_vocab_detector_backend()) is ready to use — delegates
    to that backend's own pure is_available() check without importing (and
    so without triggering the ultralytics/transformers imports of) the
    other two, unselected backends."""
    from ...config import get_open_vocab_detector_backend

    backend = get_open_vocab_detector_backend()
    if backend == 'yoloe':
        from .yoloe_adapter import is_available as yoloe_is_available
        return yoloe_is_available()
    if backend == 'grounding_dino':
        from .grounding_dino_adapter import is_available as grounding_dino_is_available
        return grounding_dino_is_available()
    from .object_detector import is_available as yolo_world_is_available
    return yolo_world_is_available()


def get_open_vocab_detector() -> OpenVocabDetector:
    """Factory: returns the singleton for whichever backend
    config.get_open_vocab_detector_backend() currently selects. Only the
    selected backend's adapter module is imported, so the other two
    backends' model weights are never loaded into memory.

    Still the only factory the live camera cycle and offline pipeline
    actually call (Phase B, below, only builds the multi-backend
    capability — Phase C is what switches those call sites over to
    get_active_detectors())."""
    from ...config import get_open_vocab_detector_backend

    backend = get_open_vocab_detector_backend()
    if backend == 'yoloe':
        from .yoloe_adapter import YoloeAdapter
        return YoloeAdapter.get()
    if backend == 'grounding_dino':
        from .grounding_dino_adapter import GroundingDinoAdapter
        return GroundingDinoAdapter.get()
    from .yolo_world_adapter import YoloWorldAdapter
    return YoloWorldAdapter.get()


def _get_backend_instance(backend: str) -> OpenVocabDetector:
    """One backend key -> its lazy singleton, same branching as
    get_open_vocab_detector() above but for an explicit key rather than
    whatever the single active-backend setting currently says."""
    if backend == 'yoloe':
        from .yoloe_adapter import YoloeAdapter
        return YoloeAdapter.get()
    if backend == 'grounding_dino':
        from .grounding_dino_adapter import GroundingDinoAdapter
        return GroundingDinoAdapter.get()
    from .yolo_world_adapter import YoloWorldAdapter
    return YoloWorldAdapter.get()


def get_active_detectors() -> list:
    """Phase B: every backend currently active per
    config.get_active_detector_backends(), each loaded (or reused, if
    already loaded — .get() is a lazy singleton per backend) via
    _get_backend_instance(). Returns list[OpenVocabDetector], in the same
    order active_detector_backends lists them. Used by the OFFLINE
    pipeline (Phase D) once wired — no live-eligibility filter, since an
    offline job can afford a slow model. For the LIVE camera cycle, use
    get_active_live_detectors() below instead."""
    from ...config import get_active_detector_backends

    return [_get_backend_instance(b) for b in get_active_detector_backends()]


# Phase C: Grounding DINO (~1.2-2.1s/call, confirmed twice — Phase 1's 4K
# benchmark and Phase B's fresh 720p one both put it ~25-30x slower than
# the other two) cannot run in the live camera cycle: that cycle is
# synchronous inside the same per-camera tick thread that also does face
# detection, pose estimation, and frame annotation
# (camera_service.py:_run_object_detector_cycle, called from the main
# tick) — a multi-second call there would freeze that camera's ENTIRE
# pipeline, not just object detection. Confirmed with the user: Grounding
# DINO's Settings toggle means "available for offline Analyse Video"
# only; live always runs at most these two, regardless of what else is
# toggled active.
LIVE_ELIGIBLE_BACKENDS = frozenset({'yolo_world', 'yoloe'})


def get_active_detectors_with_keys() -> list:
    """Like get_active_detectors(), but returns [(backend_key, instance), ...]
    — the key is what callers stamp onto ObjectDetectionRecord.detected_by
    (object_detection_normalizer.py) so a detection can be traced back to
    whichever model(s) produced it. Each backend's .get() is individually
    try/excepted so one broken/uninstalled backend can't prevent the
    others in the active set from running."""
    from ...config import get_active_detector_backends

    result = []
    for key in get_active_detector_backends():
        try:
            result.append((key, _get_backend_instance(key)))
        except Exception:
            continue
    return result


def get_detectors_with_keys(backend_keys: list) -> list:
    """Like get_active_detectors_with_keys(), but for an EXPLICIT list of
    backend keys rather than whatever config.get_active_detector_backends()
    currently says — the per-job override used by a specific Analyze-tab
    upload/re-run when the caller picked backends themselves instead of
    inheriting the global Settings toggles. Unknown keys are silently
    dropped (same validate-don't-raise convention as
    config.set_active_detector_backends()); a broken/uninstalled backend
    is individually try/excepted so one bad backend can't take the rest of
    the requested set down with it."""
    result = []
    for key in backend_keys or []:
        key = (key or '').lower()
        if key not in DETECTOR_BACKEND_INFO:
            continue
        try:
            result.append((key, _get_backend_instance(key)))
        except Exception:
            continue
    return result


def get_active_live_detectors() -> list:
    """Phase C: get_active_detectors_with_keys(), filtered to
    LIVE_ELIGIBLE_BACKENDS — what camera_service.py's
    _run_object_detector_cycle actually iterates over. Grounding DINO
    never appears here even if it's toggled active in Settings."""
    return [(k, d) for k, d in get_active_detectors_with_keys() if k in LIVE_ELIGIBLE_BACKENDS]


# Phase B: static per-backend metadata for the Settings "Detection Models"
# section — one source of truth server-side rather than duplicated in
# frontend JS. Speed figures are PHASE1_MULTIMODEL_DETECTION_STATUS.md's
# own reported numbers (CPU, one 2160x3840 frame from cigarette.mp4) —
# quoted, not re-derived from memory. Licenses as already confirmed
# there: YOLOE/YOLO-World ship via ultralytics (AGPL-3.0/GPL-3.0
# respectively), Grounding DINO via HuggingFace transformers (Apache-2.0).
DETECTOR_BACKEND_INFO = {
    'yolo_world': {
        'name': 'YOLO-World',
        'description': 'Open-vocabulary YOLO variant — fastest of the three, good for real-time use.',
        'license': 'GPL-3.0',
        'benchmark_ms': 85,
        'benchmark_note': '85ms/frame (CPU, 4K frame, Phase 1 benchmark)',
    },
    'yoloe': {
        'name': 'YOLOE',
        'description': 'Open-vocabulary YOLO variant with a separate text encoder — a middle ground on speed.',
        'license': 'AGPL-3.0',
        'benchmark_ms': 219,
        'benchmark_note': '219ms/frame (CPU, 4K frame, Phase 1 benchmark)',
    },
    'grounding_dino': {
        'name': 'Grounding DINO',
        'description': 'Transformer-based open-vocabulary detector — most accurate on unusual phrasing, far slower.',
        'license': 'Apache-2.0',
        'benchmark_ms': 2138,
        'benchmark_note': '2138ms/frame (CPU, 4K frame, Phase 1 benchmark) — ~25x slower than YOLO-World',
    },
}
