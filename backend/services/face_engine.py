"""
Shared face engine — InsightFace ``FaceAnalysis`` model pack (default
``buffalo_sc``: SCRFD ``det_500m`` detector + ArcFace ``w600k_mbf`` recogniser).

Why one shared engine?
----------------------
The old pipeline loaded the heavy ``det_10g.onnx`` (SCRFD-10G) detector *and*
a separate ArcFace ``w600k_r100`` / AdaFace ``ir50`` recogniser. ``buffalo_sc``
bundles a far lighter detector + recogniser that together run ~10x faster on
CPU and benefit even more from CUDA. Loading them once and sharing across the
whole backend (camera loop, enrolment, video analysis) avoids duplicate model
copies in memory and duplicate warm-up cost.

Execution providers come from :class:`RuntimeManager` so the Super-Admin
GPU/CPU/AUTO toggle actually drives inference. CUDA is attempted first and we
fall back to CPU automatically (and loudly) if the GPU session cannot be
created — the backend never crashes because a GPU is missing or misconfigured.
"""

import threading

import numpy as np

from ..config import MODEL_DIR, FACE_MODEL_PACK, DET_SIZE, logger

# Module-level singletons. Guarded by _lock for thread-safe lazy init/reset.
_app = None                 # insightface.app.FaceAnalysis
_active_providers: list = []
_active_pack: str = ''
_lock = threading.Lock()


def _runtime_providers() -> list:
    """Provider list from RuntimeManager (CUDA-first in auto/gpu when present)."""
    try:
        from .runtime_service import get_runtime_manager
        return get_runtime_manager().get_providers()
    except Exception:
        return ['CPUExecutionProvider']


def _preload_cuda_dlls() -> None:
    """Best-effort: make CUDA/cuDNN DLLs from the nvidia-*-cu12 pip wheels
    discoverable by onnxruntime, so GPU works without a system CUDA install."""
    try:
        import onnxruntime as ort
        if hasattr(ort, 'preload_dlls'):
            ort.preload_dlls()
    except Exception:
        pass


def _session_providers(app) -> dict:
    """Read the providers each sub-model's session is *actually* using.

    onnxruntime silently falls back to CPU when GPU libraries are missing
    instead of raising, so the only honest signal is each live session list —
    and detection/recognition can legitimately differ (see ``_build_app``).
    """
    out = {}
    for taskname, attr in (
        ('detection', getattr(app, 'det_model', None)),
        ('recognition', (app.models or {}).get('recognition')),
    ):
        sess = getattr(attr, 'session', None)
        if sess is not None:
            try:
                out[taskname] = list(sess.get_providers())
            except Exception:
                pass
    return out


_GPU_PROVIDERS = (
    'CUDAExecutionProvider',
    'TensorrtExecutionProvider',
    'DmlExecutionProvider',
    'CoreMLExecutionProvider',
    'ROCMExecutionProvider',
    'MIGraphXExecutionProvider',
    'OpenVINOExecutionProvider',
    'XnnpackExecutionProvider',
    'AclExecutionProvider',
)

# SCRFD's detection graph does its own multi-scale anchor filtering inside the
# ONNX graph, producing an output whose length varies frame-to-frame (however
# many candidate boxes clear the score threshold). CoreML compiles subgraphs
# against a single static output shape and throws at inference time the moment
# that count changes (observed in practice: a compiled shape of (1800,) vs. a
# runtime shape of (800,), every other frame) — CUDA/CPU handle this fine, only
# CoreML doesn't. So detection is always pinned to CPU under CoreML; the
# recognition model (fixed 112x112 in, fixed 512-d out, no dynamic ops) has no
# such issue and keeps the GPU/ANE acceleration.
_COREML_DETECTOR_UNSUPPORTED = True


def _build_app(providers: list):
    """Construct + prepare a FaceAnalysis app for the given provider list."""
    from insightface.app import FaceAnalysis

    use_gpu = any(p in providers for p in _GPU_PROVIDERS)
    app = FaceAnalysis(
        name=FACE_MODEL_PACK,
        root=str(MODEL_DIR.parent),          # models live in <root>/models/<pack>
        providers=providers,
        allowed_modules=['detection', 'recognition'],  # skip genderage/landmark
    )
    # insightface's model.prepare() forcibly overrides the session to
    # CPUExecutionProvider whenever ctx_id<0 — regardless of what providers
    # were requested above. ctx_id must be >= 0 to keep CUDA *or* CoreML.
    app.prepare(ctx_id=0 if use_gpu else -1, det_size=DET_SIZE)

    if _COREML_DETECTOR_UNSUPPORTED and 'CoreMLExecutionProvider' in providers:
        try:
            app.det_model.session.set_providers(['CPUExecutionProvider'])
            logger.info(
                'Face engine: detection pinned to CPU under CoreML '
                '(SCRFD dynamic-shape output isn\'t supported by the CoreML EP); '
                'recognition still runs on CoreML.'
            )
        except Exception as exc:
            logger.warning(f'Face engine: could not pin detector to CPU: {exc}')

    return app


def get_app():
    """Load (lazily, once) and return the shared FaceAnalysis app."""
    global _app, _active_providers, _active_pack
    if _app is not None:
        return _app

    with _lock:
        if _app is not None:
            return _app

        providers = _runtime_providers()
        if 'CUDAExecutionProvider' in providers:
            _preload_cuda_dlls()
        try:
            app = _build_app(providers)
        except Exception as exc:
            # GPU session failed hard (rare — usually ORT just falls back to
            # CPU). Rebuild CPU-only so the backend stays up.
            if providers != ['CPUExecutionProvider']:
                logger.warning(
                    f'Face engine: GPU init failed ({exc}); falling back to CPU'
                )
                app = _build_app(['CPUExecutionProvider'])
            else:
                raise

        # Trust the *actual* session providers, not what we requested — ORT
        # silently downgrades GPU→CPU when the GPU runtime is missing, and
        # detection/recognition can legitimately run different providers (see
        # _COREML_DETECTOR_UNSUPPORTED above).
        real = _session_providers(app)
        rec_real = real.get('recognition', [])
        det_real = real.get('detection', [])
        # Recognition is the authoritative signal for "is GPU actually helping"
        # since detection is deliberately CPU-pinned under CoreML.
        _active_providers = rec_real or det_real or providers
        _app = app
        _active_pack = FACE_MODEL_PACK

        if 'CUDAExecutionProvider' in providers and not using_gpu():
            logger.warning(
                'Face engine: CUDA was requested but the session is running on '
                'CPU — CUDA 12.x / cuDNN 9 runtime DLLs are missing. '
                'Install the nvidia-*-cu12 wheels or the CUDA Toolkit to enable GPU.'
            )
        elif 'CoreMLExecutionProvider' in providers and not using_gpu():
            logger.warning(
                'Face engine: CoreML was requested but the session fell back to '
                'CPU — this model/op combination isn\'t supported by the CoreML EP.'
            )
        elif any(p in providers for p in _GPU_PROVIDERS) and not using_gpu():
            logger.warning(
                'Face engine: GPU was requested but the session fell back to '
                'CPU — the GPU provider could not initialise on this hardware. '
                'Try switching to AUTO mode in Settings.'
            )
        logger.info(
            f'Face engine ready — pack={_active_pack} '
            f'detection={det_real or providers} recognition={_active_providers} '
            f'det_size={DET_SIZE}'
        )
        return _app


def reset() -> None:
    """Drop the loaded app so the next call rebuilds with fresh providers.

    Called when the Super-Admin switches GPU/CPU/AUTO mode at runtime.
    """
    global _app, _active_providers, _active_pack
    with _lock:
        _app = None
        _active_providers = []
        _active_pack = ''
    logger.info('Face engine reset — will reload on next use')


# ── Accessors used by detection_service / recognition_service ─────────────────

def detect_model():
    """The prepared SCRFD detection model (``.detect(img, max_num=...)``)."""
    return get_app().det_model


def recognition_model():
    """The ArcFace recognition model (``.get_feat(aligned_112)``)."""
    return get_app().models['recognition']


# ── Introspection (for status endpoints / Super-Admin) ────────────────────────

def is_loaded() -> bool:
    return _app is not None


def active_providers() -> list:
    return list(_active_providers)


def using_gpu() -> bool:
    return any(p in _active_providers for p in _GPU_PROVIDERS)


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

def active_provider_label() -> str:
    for p in _GPU_PROVIDERS:
        if p in _active_providers:
            return _PROVIDER_LABELS.get(p, f'{p.replace("ExecutionProvider", "")} (GPU)')
    return 'CPU'


def model_pack() -> str:
    return _active_pack or FACE_MODEL_PACK


def l2_normalize(arr: np.ndarray) -> np.ndarray:
    """L2-normalise a 1-D or 2-D embedding so cosine similarity == dot product."""
    arr = np.asarray(arr, dtype=np.float32)
    norm = np.linalg.norm(arr, axis=-1, keepdims=True)
    return arr / (norm + 1e-10)
