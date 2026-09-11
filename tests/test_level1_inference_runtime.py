"""
LEVEL 1 tests — hardware-agnostic inference layer.

See LEVEL1_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers: RuntimeManager.get_torch_device() mode-awareness, that the two
call sites routed through it preserve every explicit override, and the new
100DOH adapter.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

from backend.services.runtime_service import get_runtime_manager

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDOBDET_ROOT = REPO_ROOT / "hand_object_detector_pytorch"

requires_handobdet = pytest.mark.skipif(
    not HANDOBDET_ROOT.is_dir(),
    reason=(
        "hand_object_detector_pytorch/ is a vendored, git-ignored third-party "
        "checkout and isn't present in this checkout"
    ),
)


@pytest.fixture
def runtime_manager():
    """The RuntimeManager singleton, with its mode restored after the test."""
    rm = get_runtime_manager()
    original_mode = rm.mode
    yield rm
    rm._mode = original_mode


@pytest.mark.smoke
def test_get_torch_device_modes(runtime_manager):
    """get_torch_device() returns a valid device string in every mode, and
    'cpu' mode always returns 'cpu' regardless of hardware."""
    for mode in ("cpu", "auto", "gpu"):
        runtime_manager._mode = mode
        dev = runtime_manager.get_torch_device()
        assert dev in {"cuda:0", "mps", "cpu"}
        if mode == "cpu":
            assert dev == "cpu"


@pytest.mark.smoke
def test_get_torch_device_consistent_with_has_gpu(runtime_manager):
    """When has_gpu() is False, auto/gpu mode must still resolve to 'cpu' —
    get_torch_device() only knows about CUDA/MPS, so on a GPU-less machine
    (or one whose only GPU is behind a non-torch ONNX provider) it can't
    return anything but cpu."""
    if runtime_manager.has_gpu():
        pytest.skip("this machine reports a GPU-capable ONNX provider")
    for mode in ("auto", "gpu"):
        runtime_manager._mode = mode
        assert runtime_manager.get_torch_device() == "cpu"


@pytest.mark.smoke
def test_resolve_device_explicit_override_unchanged(runtime_manager):
    """MultiPersonPoseDetector._resolve_device must pass explicit (non-'auto')
    device values straight through, unaffected by RuntimeManager's mode —
    this is a config-level user override and must never be second-guessed."""
    from backend.video_analysis.config import load_config
    from backend.video_analysis.detector import MultiPersonPoseDetector

    cfg = load_config()
    cfg.model.pose_weights = "models/yolov8n-pose.pt"

    for forced_mode in ("cpu", "auto", "gpu"):
        runtime_manager._mode = forced_mode
        for explicit in ("cpu", "cuda:0"):
            resolved = MultiPersonPoseDetector._resolve_device(None, explicit)
            assert resolved == explicit


@pytest.mark.smoke
def test_resolve_device_auto_uses_runtime_manager(runtime_manager, monkeypatch):
    """The 'auto' branch must delegate to RuntimeManager.get_torch_device(),
    not re-implement its own cuda/mps/cpu probe."""
    from backend.video_analysis.detector import MultiPersonPoseDetector

    monkeypatch.setattr(runtime_manager, "get_torch_device", lambda: "mps")
    resolved = MultiPersonPoseDetector._resolve_device(None, "auto")
    assert resolved == "mps"


@requires_handobdet
@pytest.mark.smoke
def test_hand_object_adapter_availability():
    """is_available() reflects on-disk reality without importing torch."""
    from backend.services.adapters.hand_object_detector import is_available

    assert is_available() is True


@requires_handobdet
@pytest.mark.slow
def test_hand_object_adapter_detect_smoke():
    """One synthetic-frame detect() call returns a well-typed
    HandObjectDetections. Heaviest test here (loads the 378MB checkpoint) —
    mirrors tests/test_level0_baseline_smoke.py::test_100doh_single_frame_inference."""
    from backend.services.adapters.hand_object_detector import (
        HandObjectDetectorAdapter,
        HandObjectDetections,
    )

    HandObjectDetectorAdapter.reset()
    try:
        adapter = HandObjectDetectorAdapter.get()
        assert adapter.device in {"cuda:0", "cuda", "mps", "cpu"}

        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        result = adapter.detect(frame)

        assert isinstance(result, HandObjectDetections)
        assert result.device == adapter.device
        assert result.hands is None or (result.hands.ndim == 2 and result.hands.shape[-1] == 10)
        assert result.objects is None or (result.objects.ndim == 2 and result.objects.shape[-1] == 10)
    finally:
        HandObjectDetectorAdapter.reset()
