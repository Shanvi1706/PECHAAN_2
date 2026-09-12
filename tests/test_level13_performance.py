"""
LEVEL 13 tests — performance & hardware optimization.

See LEVEL13_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers the RuntimeManager._GPU_PROVIDERS ordering fix (a direct
regression test for the bug this level found: TensorRT was listed
after plain CUDA, so it would never actually execute), the additive
get_providers_with_options() TensorRT-FP16 wrapping, gpu_memory's
graceful None behavior, resource_scheduler's tiering + cooldown, and
ReIDExtractorAdapter.extract_batch()'s equivalence with extract().
"""
import time

import numpy as np
import pytest

import backend.services.resource_scheduler as resource_scheduler
from backend.services.runtime_service import get_runtime_manager
from backend.services import gpu_memory
from backend import config
from backend.services.adapters.reid_extractor import is_available as reid_available

requires_reid_checkpoint = pytest.mark.skipif(
    not reid_available(), reason="ReID checkpoint not present/downloadable on this machine"
)


@pytest.fixture
def runtime_manager():
    """The RuntimeManager singleton, with mode + detected providers
    restored after the test — mirrors test_level1_inference_runtime.py's
    own fixture, extended to also restore _available_providers since
    these tests monkeypatch it directly."""
    rm = get_runtime_manager()
    original_mode = rm.mode
    original_providers = list(rm.available_providers)
    yield rm
    rm._mode = original_mode
    rm._available_providers = original_providers


@pytest.fixture(autouse=True)
def _reset_scheduler():
    resource_scheduler.reset()
    yield
    resource_scheduler.reset()


# ── RuntimeManager provider ordering / FP16 options ─────────────────────────


@pytest.mark.smoke
def test_tensorrt_ordered_before_cuda():
    """Direct regression test for the bug this level found: TensorRT
    must come before plain CUDA, or get_providers() would always pick
    CUDA for every op and TensorRT would never execute anything."""
    from backend.services.runtime_service import RuntimeManager

    trt_idx = RuntimeManager._GPU_PROVIDERS.index("TensorrtExecutionProvider")
    cuda_idx = RuntimeManager._GPU_PROVIDERS.index("CUDAExecutionProvider")
    assert trt_idx < cuda_idx


@pytest.mark.smoke
def test_get_providers_with_options_wraps_tensorrt_only(runtime_manager):
    runtime_manager._mode = "gpu"
    runtime_manager._available_providers = ["TensorrtExecutionProvider", "CUDAExecutionProvider"]

    plain = runtime_manager.get_providers()
    assert plain == ["TensorrtExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"]

    with_options = runtime_manager.get_providers_with_options()
    assert with_options[0] == ("TensorrtExecutionProvider", {"trt_fp16_enable": True})
    assert with_options[1] == "CUDAExecutionProvider"
    assert with_options[2] == "CPUExecutionProvider"


@pytest.mark.smoke
def test_get_providers_with_options_cpu_only_stays_plain_strings(runtime_manager):
    runtime_manager._mode = "cpu"
    runtime_manager._available_providers = ["CPUExecutionProvider"]
    assert runtime_manager.get_providers_with_options() == ["CPUExecutionProvider"]


# ── gpu_memory ───────────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_get_usage_ratio_returns_none_when_no_gpu_backend(monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: False)
    assert gpu_memory.get_usage_ratio() is None


@pytest.mark.smoke
def test_get_usage_ratio_never_raises_on_backend_errors(monkeypatch):
    """Both backends raising (e.g. a driver-level failure) must fall
    through to None, not propagate — this is a pressure *signal*, never
    allowed to crash the caller's per-tick loop."""
    import torch

    def _boom():
        raise RuntimeError("simulated backend failure")

    monkeypatch.setattr(torch.cuda, "is_available", _boom)
    monkeypatch.setattr(torch.backends.mps, "is_available", _boom)
    assert gpu_memory.get_usage_ratio() is None


# ── resource_scheduler ───────────────────────────────────────────────────────


@pytest.mark.smoke
def test_should_run_true_under_normal_pressure(monkeypatch):
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "normal")
    assert resource_scheduler.should_run("important", now=0.0) is True
    assert resource_scheduler.should_run("optional", now=0.0) is True


@pytest.mark.smoke
def test_important_tolerates_elevated_but_not_severe(monkeypatch):
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "elevated")
    assert resource_scheduler.should_run("important", now=0.0) is True

    resource_scheduler.reset()
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "severe")
    assert resource_scheduler.should_run("important", now=0.0) is False


@pytest.mark.smoke
def test_optional_disabled_under_elevated_or_severe(monkeypatch):
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "elevated")
    assert resource_scheduler.should_run("optional", now=0.0) is False

    resource_scheduler.reset()
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "severe")
    assert resource_scheduler.should_run("optional", now=0.0) is False


@pytest.mark.smoke
def test_cooldown_holds_tier_disabled_after_pressure_drops(monkeypatch):
    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "severe")
    assert resource_scheduler.should_run("important", now=0.0) is False

    monkeypatch.setattr(resource_scheduler, "get_pressure_level", lambda now=None: "normal")
    assert resource_scheduler.should_run("important", now=1.0) is False  # still cooling down

    past_cooldown = config.get_scheduler_cooldown_seconds() + 1.0
    assert resource_scheduler.should_run("important", now=past_cooldown) is True


@pytest.mark.smoke
def test_should_run_rejects_unknown_tier():
    with pytest.raises(ValueError):
        resource_scheduler.should_run("core", now=0.0)


# ── ReIDExtractorAdapter.extract_batch ───────────────────────────────────────


@requires_reid_checkpoint
@pytest.mark.smoke
def test_extract_batch_matches_extract_for_each_crop():
    from backend.services.adapters.reid_extractor import ReIDExtractorAdapter

    adapter = ReIDExtractorAdapter.get()
    crops = [np.random.randint(0, 255, (180, 90, 3), dtype=np.uint8) for _ in range(4)]

    batch_embeddings = adapter.extract_batch(crops)
    assert batch_embeddings.shape == (4, 512)

    for i, crop in enumerate(crops):
        single = adapter.extract(crop)
        assert np.allclose(batch_embeddings[i], single, atol=1e-4)


@requires_reid_checkpoint
@pytest.mark.smoke
def test_extract_batch_empty_input():
    from backend.services.adapters.reid_extractor import ReIDExtractorAdapter

    adapter = ReIDExtractorAdapter.get()
    result = adapter.extract_batch([])
    assert result.shape == (0, 512)
