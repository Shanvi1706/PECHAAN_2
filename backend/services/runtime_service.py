"""
RuntimeManager — dynamic ONNX Execution Provider management.

Lets superadmin switch between AUTO / GPU / CPU modes at runtime without
restarting the backend. The selected mode is persisted to a JSON file so
it survives restarts.

AUTO: use the best available GPU provider (CUDA → DirectML → CoreML →
      ROCm → OpenVINO), fall back to CPU.
GPU:  force GPU (uses whatever GPU provider(s) are available).
CPU:  always use CPU only.
"""

import json
import threading
from pathlib import Path

from ..config import INSTANCE_DIR, logger

_SETTINGS_PATH = INSTANCE_DIR / 'runtime_settings.json'
_VALID_MODES   = frozenset({'auto', 'gpu', 'cpu'})


class RuntimeManager:
    _instance = None
    _class_lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._class_lock:
                if cls._instance is None:
                    inst = super().__new__(cls)
                    # AUTO = use GPU when CUDA is available, else CPU. This makes
                    # GPU acceleration automatic on capable machines without any
                    # manual toggle, while staying safe on CPU-only boxes.
                    inst._mode = 'auto'
                    inst._available_providers: list = []
                    inst._op_lock = threading.Lock()
                    inst._load()
                    inst._detect_providers()
                    cls._instance = inst
        return cls._instance

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load(self) -> None:
        try:
            if _SETTINGS_PATH.exists():
                data = json.loads(_SETTINGS_PATH.read_text())
                mode = data.get('mode', 'cpu')
                if mode in _VALID_MODES:
                    self._mode = mode
        except Exception as e:
            logger.warning(f'RuntimeManager: could not load settings: {e}')

    def _save(self) -> None:
        try:
            _SETTINGS_PATH.write_text(json.dumps({'mode': self._mode}))
        except Exception as e:
            logger.warning(f'RuntimeManager: could not save settings: {e}')

    # ── Provider detection ────────────────────────────────────────────────────

    @staticmethod
    def _cuda_runtime_loadable() -> bool:
        """Silently check whether the CUDA runtime DLL/SO is present on this machine.

        ORT's get_available_providers() reflects what the *build* supports, not
        what's installed on the current machine. Without this probe, a GPU-capable
        ORT build on a CPU-only machine spews CUDA DLL errors to stderr before
        falling back to CPU. We check the runtime library ourselves first so we
        can exclude the provider before ORT ever tries to load it.
        """
        try:
            import ctypes
            import ctypes.util
            import platform

            if platform.system() == 'Windows':
                for name in ('cudart64_12.dll', 'cudart64_11.dll', 'cudart64_120.dll'):
                    try:
                        ctypes.CDLL(name)
                        return True
                    except OSError:
                        pass
                return False
            else:
                lib = ctypes.util.find_library('cudart')
                if lib:
                    return True
                import os
                for path in (
                    '/usr/local/cuda/lib64/libcudart.so',
                    '/usr/local/cuda/lib/libcudart.so',
                    '/usr/lib/x86_64-linux-gnu/libcudart.so',
                ):
                    if os.path.exists(path):
                        return True
                return False
        except Exception:
            return False

    def _detect_providers(self) -> None:
        try:
            import onnxruntime as ort
            providers = ort.get_available_providers()
            # Filter out CUDA/TensorRT when the CUDA runtime isn't actually
            # installed — avoids DLL-missing errors on CPU-only machines while
            # still enabling GPU on machines that have CUDA.
            # CoreMLExecutionProvider needs no such probe: it ships inside the
            # onnxruntime macOS wheel itself and talks straight to the OS
            # Accelerate/Metal stack, so if ORT reports it, it works.
            cuda_providers = {'CUDAExecutionProvider', 'TensorrtExecutionProvider'}
            if any(p in providers for p in cuda_providers):
                if not self._cuda_runtime_loadable():
                    providers = [p for p in providers if p not in cuda_providers]
            self._available_providers = providers
        except Exception:
            self._available_providers = ['CPUExecutionProvider']
        logger.info(f'ONNX providers available: {self._available_providers}')

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def available_providers(self) -> list:
        return list(self._available_providers)

    # Ordered by preference — first one present in _available_providers wins.
    # TensorRT (NVIDIA, fused/optimized kernels) beats plain CUDA (NVIDIA,
    # generic) beats DirectML (Windows DX12, all GPUs) beats CoreML (Apple
    # Silicon GPU/ANE, macOS) beats OpenVINO (Intel) etc. A machine only
    # ever has one or two of these available.
    #
    # LEVEL 13: TensorRT was previously listed AFTER CUDA — since
    # get_providers() returns every available GPU provider in this order
    # and ONNX Runtime tries providers left-to-right per op, plain CUDA
    # would win every op whenever both are available and TensorRT would
    # never actually execute anything, contradicting the roadmap's own
    # "TensorRT FP16 where stable... CUDA fallback" wording (fallback
    # implies CUDA is second). Fixed here; see LEVEL13_STATUS.md.
    _GPU_PROVIDERS = (
        'TensorrtExecutionProvider',
        'CUDAExecutionProvider',
        'DmlExecutionProvider',
        'CoreMLExecutionProvider',
        'ROCMExecutionProvider',
        'MIGraphXExecutionProvider',
        'OpenVINOExecutionProvider',
        'XnnpackExecutionProvider',
        'AclExecutionProvider',
    )

    def has_gpu(self) -> bool:
        return any(p in self._available_providers for p in self._GPU_PROVIDERS)

    def _gpu_provider(self) -> str | None:
        for p in self._GPU_PROVIDERS:
            if p in self._available_providers:
                return p
        return None

    def get_providers(self) -> list:
        if self._mode in ('gpu', 'auto') and self.has_gpu():
            # Return ALL available GPU providers (ordered by preference), with
            # CPU as final fallback — ONNX tries each in order.
            available = [p for p in self._GPU_PROVIDERS if p in self._available_providers]
            return available + ['CPUExecutionProvider']
        return ['CPUExecutionProvider']

    def get_providers_with_options(self) -> list:
        """LEVEL 13: same list as get_providers(), except
        TensorrtExecutionProvider (when present) becomes a
        (name, options) tuple with FP16 enabled — "TensorRT FP16 where
        stable" from the roadmap. onnxruntime.InferenceSession(providers=...)
        accepts a mixed list of plain strings and (name, options_dict)
        tuples, so this is purely additive: every existing caller using
        plain get_providers() is unaffected; this is an opt-in for a
        future TensorRT-aware call site. Not benchmarked on real NVIDIA
        hardware in this session (none available) — see LEVEL13_STATUS.md."""
        providers = self.get_providers()
        return [
            (p, {'trt_fp16_enable': True}) if p == 'TensorrtExecutionProvider' else p
            for p in providers
        ]

    def get_torch_device(self) -> str:
        """PyTorch device string ('cuda:0' / 'mps' / 'cpu'), mode-aware.

        Mirrors get_providers()'s ONNX-EP logic for the torch-backed models
        (pose_estimator's yolo engine, video_analysis's offline pipeline) —
        same auto/gpu/cpu mode, same cpu-forces-cpu behavior. Matches the
        exact string convention both call sites already use.

        Note: unlike get_providers(), this only probes CUDA/MPS. A GPU that
        ONNX reaches via DirectML/ROCm/OpenVINO (so has_gpu() is True) still
        resolves to 'cpu' here — torch has no generic availability check for
        those backends. Pre-existing blind spot in both call sites this
        wraps, not introduced by this method. See LEVEL1_STATUS.md.
        """
        if self._mode == 'cpu':
            return 'cpu'
        import torch
        if torch.cuda.is_available():
            return 'cuda:0'
        if torch.backends.mps.is_available():
            return 'mps'
        return 'cpu'

    _PROVIDER_LABELS = {
        'CUDAExecutionProvider':    'CUDA (NVIDIA GPU)',
        'TensorrtExecutionProvider':'TensorRT (NVIDIA GPU)',
        'DmlExecutionProvider':     'DirectML (GPU)',
        'CoreMLExecutionProvider':  'CoreML (Apple GPU/ANE)',
        'ROCMExecutionProvider':    'ROCm (AMD GPU)',
        'MIGraphXExecutionProvider':'MIGraphX (AMD GPU)',
        'OpenVINOExecutionProvider':'OpenVINO (Intel GPU)',
        'XnnpackExecutionProvider': 'XNNPACK (GPU/CPU)',
        'AclExecutionProvider':     'ACL (ARM GPU)',
    }

    def active_provider_label(self) -> str:
        # Prefer the engine's *real* providers once it's loaded — ORT silently
        # downgrades GPU→CPU when the GPU runtime is missing, so the requested
        # list can lie. Fall back to the requested list before first load.
        try:
            from . import face_engine
            if face_engine.is_loaded():
                return face_engine.active_provider_label()
        except Exception:
            pass
        provider = self._gpu_provider() if self.has_gpu() else None
        requested = self.get_providers()
        if provider and provider in requested:
            return self._PROVIDER_LABELS.get(provider, f'{provider.replace("ExecutionProvider", "")} (GPU)')
        return 'CPU'

    def set_mode(self, mode: str) -> None:
        if mode not in _VALID_MODES:
            raise ValueError(f"Invalid mode '{mode}'. Must be one of {sorted(_VALID_MODES)}.")
        with self._op_lock:
            self._mode = mode
            self._save()
        self._reload_models()
        label = self.active_provider_label()
        logger.info(f'RuntimeManager: mode → {mode} | active → {label}')
        self._log_telemetry(mode, label)

    def _log_telemetry(self, mode: str, active_provider_label: str) -> None:
        """LEVEL 14: append-only audit log of mode changes — mirrors
        PersonHistory's own already-established pattern. Never lets a
        logging failure block the mode change itself."""
        try:
            from ..database import SessionLocal
            from ..models import RuntimeTelemetryEvent

            db = SessionLocal()
            try:
                db.add(RuntimeTelemetryEvent(mode=mode, active_provider_label=active_provider_label))
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.warning(f'RuntimeManager: failed to log telemetry event: {e!r}')

    # ── Model reload ──────────────────────────────────────────────────────────

    def _reload_models(self) -> None:
        """Reset model singletons so they re-initialise with the new provider list."""
        # The shared engine owns the actual ONNX sessions — resetting it forces
        # detection + recognition to rebuild together with the new providers.
        try:
            from . import face_engine
            face_engine.reset()
        except Exception:
            pass
        try:
            from . import detection_service as ds
            ds.FaceDetector._instance = None
        except Exception:
            pass
        try:
            from . import recognition_service as rs
            rs._recognizer_singleton = None
        except Exception:
            pass
        # Drop the shared pose model bundle so per-camera pose workers rebuild
        # their sessions with the new provider list on the next frame.
        try:
            from . import pose_estimator as pe
            pe.reset_pose_models()
        except Exception:
            pass
        # MediaPipe landmarkers pick GPU vs CPU delegate from the mode at build time.
        try:
            from .adapters import mediapipe_landmarkers as mpl
            mpl.reset_all()
        except Exception:
            pass


def get_runtime_manager() -> RuntimeManager:
    return RuntimeManager()
