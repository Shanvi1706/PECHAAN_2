"""
Superadmin-only system configuration API.

GET  /api/system/runtime       — current provider mode + active provider
POST /api/system/runtime       — update provider mode (auto / gpu / cpu)
GET  /api/system/info          — full hardware info (CPU, RAM, GPU)
GET  /api/system/admin-features — which admin pages are enabled for admins
POST /api/system/admin-features — superadmin updates enabled admin pages
GET  /api/system/pose-settings  — current pose estimation settings
POST /api/system/pose-settings  — update pose estimation settings

LEVEL 16 — Settings & Runtime Controls. Each of these mirrors
/pose-settings' own GET/POST shape exactly; every value round-trips
through backend/config.py's persisted _runtime store (LEVEL 16 also
fixed that store itself to actually survive a restart — see
LEVEL16_STATUS.md). `requires_restart` is a static, per-setting fact
(not computed from current state): false where the setting is read
fresh every tick (no restart needed), true where it's only consulted
once, at a tracker's construction time inside CameraSource.__init__.

GET  /api/system/pipeline-settings     — hand_object/object_detector/reid enabled
POST /api/system/pipeline-settings
GET  /api/system/sampling-settings     — hand_object/object_detector/reid interval (seconds)
POST /api/system/sampling-settings
GET  /api/system/intelligence-settings — handoff/contact/factory-state thresholds
POST /api/system/intelligence-settings
GET  /api/system/scheduler-settings    — resource_scheduler pressure thresholds + cooldown
POST /api/system/scheduler-settings

GET    /api/system/models              — on-demand model catalog + download status
POST   /api/system/models/{id}/download — start a download (services/model_catalog.py)
DELETE /api/system/models/{id}          — remove a downloaded model
"""

import asyncio
import os
import platform
import subprocess
import threading
import time
from fastapi import APIRouter, Body, HTTPException

# Windows only: prevents subprocess.run() from flashing a visible console
# window when called from the frozen (console=False) backend .exe.
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if platform.system() == 'Windows' else 0

from ..services.runtime_service import get_runtime_manager
from ..services.admin_features_service import load_features, save_features
from ..services.attendance_settings_service import load_settings, save_settings
from ..config import (
    POSE_ENABLED, POSE_DET_MODEL, POSE_MODEL, POSE_INTERVAL,
    POSE_INPUT_SIZE, POSE_SIMCC_RATIO, POSE_KPT_THRESH, IDLE_GRACE_SECONDS,
    get_pose_enabled, set_pose_enabled, set_pose_enabled_for, get_pose_enabled_map,
    get_smoking_enabled, set_smoking_enabled,
    POSE_ENGINES, get_pose_engine, set_pose_engine,
    # LEVEL 16
    get_hand_object_enabled, set_hand_object_enabled,
    get_mp_hand_enabled, set_mp_hand_enabled,
    get_mp_holistic_enabled, set_mp_holistic_enabled,
    get_object_detector_enabled, set_object_detector_enabled,
    get_reid_enabled, set_reid_enabled,
    get_hand_object_interval, set_hand_object_interval,
    get_object_detector_interval, set_object_detector_interval,
    get_reid_interval, set_reid_interval,
    get_object_detector_confidence, set_object_detector_confidence,
    get_handoff_min_confidence, set_handoff_min_confidence,
    get_contact_min_event_seconds, set_contact_min_event_seconds,
    get_contact_merge_gap_seconds, set_contact_merge_gap_seconds,
    get_factory_state_min_segment_seconds, set_factory_state_min_segment_seconds,
    get_factory_state_unknown_grace_seconds, set_factory_state_unknown_grace_seconds,
    get_factory_state_min_confidence, set_factory_state_min_confidence,
    get_scheduler_cpu_severe_threshold, set_scheduler_cpu_severe_threshold,
    get_scheduler_cpu_elevated_threshold, set_scheduler_cpu_elevated_threshold,
    get_scheduler_ram_severe_threshold, set_scheduler_ram_severe_threshold,
    get_scheduler_ram_elevated_threshold, set_scheduler_ram_elevated_threshold,
    get_scheduler_gpu_severe_threshold, set_scheduler_gpu_severe_threshold,
    get_scheduler_gpu_elevated_threshold, set_scheduler_gpu_elevated_threshold,
    get_scheduler_cooldown_seconds, set_scheduler_cooldown_seconds,
    # Ad-hoc, post-LEVEL 16: named-object re-identification
    get_object_naming_enabled, set_object_naming_enabled,
    get_object_naming_interval, set_object_naming_interval,
    # Phase 1 (multi-model tool detection): shared open-vocab prompt list,
    # exposed so the zone-drawing UI can render a "relevant tools" picker.
    # Phase A: now also writable at runtime (free-text tool naming) — no
    # dedicated new endpoint needed, folded into pipeline-settings below.
    get_custom_detection_prompts, set_custom_detection_prompts,
    get_general_objects_enabled, set_general_objects_enabled,
)

router = APIRouter(prefix='/api/system', tags=['system'])


@router.get('/admin-features')
async def get_admin_features():
    """Page-access flags controlling which admin pages the `admin` role can see."""
    return load_features()


@router.post('/admin-features')
async def set_admin_features(body: dict = Body({})):
    """Superadmin (cyberjoar) enables/disables admin pages. Accepts a partial
    patch, e.g. {"premises": false}. Returns the full flag map."""
    return save_features(body)


@router.get('/runtime')
async def get_runtime():
    rm = get_runtime_manager()
    return {
        'mode':                rm.mode,
        'available_providers': rm.available_providers,
        'active_provider':     rm.active_provider_label(),
        'has_gpu':             rm.has_gpu(),
    }


@router.post('/runtime')
async def set_runtime(body: dict = Body({})):
    mode = body.get('mode', 'cpu')
    rm   = get_runtime_manager()
    try:
        rm.set_mode(mode)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        'mode':                rm.mode,
        'available_providers': rm.available_providers,
        'active_provider':     rm.active_provider_label(),
        'has_gpu':             rm.has_gpu(),
    }


# ── GPU info cache ─────────────────────────────────────────────────────────────
_gpu_info_cache: dict = {}
_gpu_info_ts: float = 0.0
_gpu_info_lock = threading.Lock()


def _gpu_info_windows() -> dict | None:
    """Detect any GPU on Windows via WMI (works for NVIDIA, AMD, Intel, etc.).
    Returns the first *discrete* GPU found, falling back to integrated."""
    try:
        ps = subprocess.run(
            ['powershell', '-NoProfile', '-Command',
             'Get-CimInstance Win32_VideoController | '
             'Select-Object Name, AdapterRAM, DriverVersion, VideoModeDescription, VideoProcessor | '
             'ConvertTo-Json'],
            capture_output=True, text=True, timeout=5,
            creationflags=_NO_WINDOW,
        )
        if ps.returncode != 0:
            return None
        import json
        data = json.loads(ps.stdout)
        if not data:
            return None
        controllers = data if isinstance(data, list) else [data]
        # Prefer discrete GPU (NVIDIA/AMD) over integrated (Intel/AMD)
        discrete = [c for c in controllers if any(
            kw in (c.get('Name', '') or '').lower()
            for kw in ('nvidia', 'radeon', 'rtx', 'gtx', 'quadro', 'tesla', 'firepro')
        )]
        chosen = discrete[0] if discrete else controllers[0]
        name = chosen.get('Name', '') or 'Unknown GPU'
        ram_bytes = chosen.get('AdapterRAM')
        mem_total_mb = round(ram_bytes / (1024 ** 2)) if ram_bytes else None
        return {
            'name':        name,
            'mem_total_mb': mem_total_mb,
            'mem_used_mb':  None,
            'temp_c':       None,
            'util_pct':     None,
        }
    except Exception:
        return None


def _gpu_info_nvidia() -> dict | None:
    """Query NVIDIA GPU via nvidia-smi (detailed stats: VRAM, temp, util)."""
    try:
        result = subprocess.run(
            [
                'nvidia-smi',
                '--query-gpu=name,memory.total,memory.used,temperature.gpu,utilization.gpu',
                '--format=csv,noheader,nounits',
            ],
            capture_output=True, text=True, timeout=3,
            creationflags=_NO_WINDOW,
        )
        if result.returncode == 0:
            parts = [p.strip() for p in result.stdout.strip().split(',')]
            if len(parts) >= 4:
                return {
                    'name':        parts[0],
                    'mem_total_mb': int(parts[1]) if parts[1].isdigit() else None,
                    'mem_used_mb':  int(parts[2]) if parts[2].isdigit() else None,
                    'temp_c':       int(parts[3]) if parts[3].isdigit() else None,
                    'util_pct':     int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else None,
                }
    except Exception:
        pass
    return None


def _gpu_info_darwin() -> dict | None:
    """Apple Silicon chip name via sysctl (GPU info via CoreML, no VRAM counters)."""
    try:
        import subprocess
        chip = subprocess.run(
            ['sysctl', '-n', 'machdep.cpu.brand_string'],
            capture_output=True, text=True, timeout=2,
        ).stdout.strip()
        if chip:
            return {
                'name': f'{chip} (integrated GPU via CoreML)',
                'mem_total_mb': None, 'mem_used_mb': None,
                'temp_c': None, 'util_pct': None,
            }
    except Exception:
        pass
    return None


def _detect_gpu() -> dict | None:
    """Detect GPU information across platforms. Cached for 10 seconds to
    avoid spawning subprocesses on every Settings page poll."""
    global _gpu_info_cache, _gpu_info_ts
    now = time.time()
    with _gpu_info_lock:
        if _gpu_info_cache and (now - _gpu_info_ts) < 10.0:
            return dict(_gpu_info_cache)

    gpu = _gpu_info_nvidia() or (_gpu_info_windows() if platform.system() == 'Windows' else None) \
        or (_gpu_info_darwin() if platform.system() == 'Darwin' else None)

    with _gpu_info_lock:
        _gpu_info_cache = dict(gpu) if gpu else {}
        _gpu_info_ts = now
    return gpu


@router.get('/info')
async def get_system_info():
    cpu_count = os.cpu_count() or 1

    ram_total = ram_used = ram_pct = None
    try:
        import psutil
        mem = psutil.virtual_memory()
        ram_total = f'{mem.total / (1024 ** 3):.1f} GB'
        ram_used  = f'{mem.used  / (1024 ** 3):.1f} GB'
        ram_pct   = round(mem.percent, 1)
    except ImportError:
        pass

    # _detect_gpu() shells out (nvidia-smi / PowerShell WMI query) and can take
    # seconds; run it off the event loop so it doesn't stall camera streams
    # and other requests while Settings polls this endpoint every 30s.
    gpu_info = await asyncio.to_thread(_detect_gpu)

    rm = get_runtime_manager()

    return {
        'os':              platform.system() + ' ' + platform.release(),
        'architecture':    platform.machine(),
        'python':          platform.python_version(),
        'cpu_cores':       cpu_count,
        'cpu_model':       platform.processor() or platform.machine() or 'N/A',
        'ram_total':       ram_total,
        'ram_used':        ram_used,
        'ram_pct':         ram_pct,
        'gpu':             gpu_info,
        'ort_providers':   rm.available_providers,
        'mode':            rm.mode,
        'active_provider': rm.active_provider_label(),
        'has_gpu':         rm.has_gpu(),
    }


# ── LEVEL 17: System Information / Explainability page ───────────────────────
# Everything below answers the roadmap's Runtime/Cameras/Pipeline/Per-model
# telemetry sections with the actual runtime state — never hardcoded
# marketing text. Where a genuinely real signal doesn't exist yet (e.g. a
# model that's never been called has no latency to report), the response
# says so explicitly rather than fabricating a number.

def _active_models_info() -> list:
    """Introspects each model adapter's own lazy-singleton `_instance`
    (never triggers a load — a model this deployment has never used stays
    correctly reported as not loaded) plus whatever device/version fields
    that adapter already exposes."""
    models = []

    # Face detection + recognition share one InsightFace engine.
    from ..services import face_engine
    models.append({
        'name': 'face_detection_recognition',
        'label': 'Face Detection + Recognition',
        'loaded': face_engine.is_loaded(),
        'device': face_engine.active_provider_label() if face_engine.is_loaded() else None,
        'version': face_engine.model_pack() if face_engine.is_loaded() else None,
    })

    # Live pose bundle (RTMPose) or per-engine YOLOv8-pose cache.
    from ..services import pose_estimator
    engine = get_pose_engine()
    if engine == 'rtmpose':
        loaded = pose_estimator._model_bundle is not None
        device = pose_estimator._model_bundle.pose_providers[0] if loaded else None
    else:
        cached = pose_estimator._yolo_models.get(engine)
        loaded = bool(cached and cached[0] is not None)
        device = cached[1] if loaded else None
    models.append({
        'name': 'pose',
        'label': f'Pose ({engine})',
        'loaded': loaded,
        'device': device,
        'version': POSE_ENGINES.get(engine, {}).get('file'),
    })

    from ..services.adapters.hand_object_detector import HandObjectDetectorAdapter
    inst = HandObjectDetectorAdapter._instance
    models.append({
        'name': 'hand_object',
        'label': 'Hand/Object Detection (100DOH)',
        'loaded': inst is not None,
        'device': inst.device if inst is not None else None,
        'version': 'res101_handobj_100K',
    })

    from ..services.adapters.object_detector import ObjectDetectorAdapter
    from ..config import OBJECT_DETECTOR_MODEL_PATH
    from pathlib import Path as _Path
    inst = ObjectDetectorAdapter._instance
    models.append({
        'name': 'object_detector',
        'label': 'Industrial Object Detection',
        'loaded': inst is not None,
        'device': 'auto (ultralytics-managed)' if inst is not None else None,
        'version': _Path(OBJECT_DETECTOR_MODEL_PATH).name,
    })

    from ..services.adapters.reid_extractor import ReIDExtractorAdapter
    inst = ReIDExtractorAdapter._instance
    models.append({
        'name': 'reid',
        'label': 'Cross-Camera Re-ID',
        'loaded': inst is not None,
        'device': inst.device if inst is not None else None,
        'version': 'osnet_x0_25_msmt17',
    })

    from ..services.adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter
    inst = ObjectEmbeddingExtractorAdapter._instance
    models.append({
        'name': 'object_naming',
        'label': 'Named-Object Re-Identification',
        'loaded': inst is not None,
        'device': inst.device if inst is not None else None,
        'version': 'mobilenet_v3_small (ImageNet-pretrained)',
    })

    from ..services.adapters import mediapipe_landmarkers as _mpl
    for cls, name, label, path_fn in (
        (_mpl.HandLandmarkerAdapter, 'mp_hand_landmarker', 'Hand Landmarks (MediaPipe)', _mpl.hand_model_path),
        (_mpl.HolisticLandmarkerAdapter, 'mp_holistic_landmarker', 'Holistic Landmarks (MediaPipe)', _mpl.holistic_model_path),
    ):
        inst = cls._instance
        models.append({
            'name': name,
            'label': label,
            'loaded': inst is not None,
            'device': inst.device if inst is not None else None,
            'version': path_fn().name,
        })

    return models


def _active_precision() -> str:
    """Derived, not a separate setting — no general FP16/FP32 toggle
    exists in this codebase. TensorRT (when active) requests FP16 (see
    RuntimeManager.get_providers_with_options()); the live pose model
    also attempts FP16 on CUDA (detector.py's model.model.half()).
    Everything else runs at whatever precision its own checkpoint ships
    in — reported honestly as fp32 (default) rather than guessed."""
    rm = get_runtime_manager()
    label = rm.active_provider_label()
    if 'TensorRT' in label:
        return 'fp16 (TensorRT)'
    if 'CUDA' in label:
        return 'fp16 (attempted on pose model; other models fp32)'
    return 'fp32'


# Static pipeline order (the roadmap's own diagram) — each stage's `enabled`
# reflects the ACTUAL current setting, not a hardcoded assumption. This is
# the live-camera pipeline; the offline Video Analysis job pipeline has its
# own per-job stage selection, shown on that page instead (ad-hoc,
# post-LEVEL 16).
def _pipeline_stages() -> list:
    return [
        {'name': 'capture', 'label': 'Frame captured', 'enabled': True},
        {'name': 'decode', 'label': 'Decode', 'enabled': True},
        {'name': 'buffer', 'label': 'Buffer (latest-frame-only)', 'enabled': True},
        {'name': 'tracking', 'label': 'Tracking', 'enabled': True},
        {'name': 'face', 'label': 'Face', 'enabled': True},
        {'name': 'pose', 'label': 'Pose', 'enabled': get_pose_enabled()},
        {'name': 'hand_object', 'label': 'Hand/Object', 'enabled': get_hand_object_enabled()},
        {'name': 'mp_hand', 'label': 'Hand Landmarks (MediaPipe)', 'enabled': get_mp_hand_enabled()},
        {'name': 'mp_holistic', 'label': 'Holistic Landmarks (MediaPipe)', 'enabled': get_mp_holistic_enabled()},
        {'name': 'object_detector', 'label': 'Object Detection', 'enabled': get_object_detector_enabled()},
        {'name': 'feature_fusion', 'label': 'Feature Fusion', 'enabled': True},
        {'name': 'temporal_model', 'label': 'Temporal Model (smoothing)', 'enabled': True},
        {'name': 'smoothing', 'label': 'Smoothing', 'enabled': True},
        {'name': 'state', 'label': 'State', 'enabled': True},
        {'name': 'analytics', 'label': 'Analytics', 'enabled': True},
        {'name': 'database', 'label': 'Database', 'enabled': True},
        {'name': 'ui', 'label': 'UI', 'enabled': True},
    ]


@router.get('/telemetry')
async def get_system_telemetry():
    from ..services.camera_service import get_camera_manager
    from ..services import telemetry, memory_watchdog, model_load_diagnostics

    return {
        'runtime': {
            'precision': _active_precision(),
            'active_models': _active_models_info(),
        },
        'cameras': get_camera_manager().telemetry(),
        'pipeline': _pipeline_stages(),
        'per_model': telemetry.snapshot(),
        # LEVEL 18
        'memory': memory_watchdog.get_trend(),
        'model_load_diagnostics': model_load_diagnostics.snapshot(),
    }


@router.get('/attendance-settings')
async def get_attendance_settings():
    """All attendance tunables — grace period, transit buffer, late fee, etc."""
    return load_settings()


@router.post('/attendance-settings')
async def set_attendance_settings(body: dict = Body({})):
    """Superadmin updates attendance settings (partial patch). Returns full set."""
    result = save_settings(body)
    return result


@router.get('/pose-settings')
async def get_pose_settings():
    """Current pose / body-detection + smoking-estimate configuration."""
    return {
        'enabled': get_pose_enabled(),                 # master switch (all cameras)
        'per_camera': get_pose_enabled_map(),          # {camera_id: bool} opt-outs
        'smoking_estimate': get_smoking_enabled(),
        'engine': get_pose_engine(),
        'engines': [{'id': k, 'label': v['label']} for k, v in POSE_ENGINES.items()],
        'det_model': POSE_DET_MODEL,
        'pose_model': POSE_MODEL,
        'interval': POSE_INTERVAL,
        'input_size': list(POSE_INPUT_SIZE),
        'simcc_ratio': POSE_SIMCC_RATIO,
        'kpt_threshold': POSE_KPT_THRESH,
        'idle_grace_seconds': IDLE_GRACE_SECONDS,
    }


@router.post('/pose-settings')
async def set_pose_settings(body: dict = Body({})):
    """Update body-detection settings at runtime (no restart).

    - {"enabled": bool}                      → master switch for all cameras
    - {"camera_id": int, "enabled": bool}    → per-camera opt-out
    - {"smoking_estimate": bool}             → toggle the smoking-pose estimate
    """
    enabled = body.get('enabled')
    camera_id = body.get('camera_id')
    if camera_id is not None and enabled is not None:
        set_pose_enabled_for(int(camera_id), bool(enabled))
    elif enabled is not None:
        set_pose_enabled(bool(enabled))
    if body.get('smoking_estimate') is not None:
        set_smoking_enabled(bool(body.get('smoking_estimate')))
    if body.get('engine'):
        set_pose_engine(str(body.get('engine')))
    return await get_pose_settings()


# ── LEVEL 16: Pipeline settings ───────────────────────────────────────────────

@router.get('/pipeline-settings')
async def get_pipeline_settings():
    from ..config import OBJECT_DETECTOR_VOCAB

    from ..services.adapters import mediapipe_landmarkers as _mpl

    return {
        'hand_object_enabled': get_hand_object_enabled(),
        'mp_hand_enabled': get_mp_hand_enabled(),
        'mp_holistic_enabled': get_mp_holistic_enabled(),
        # Whether each .task bundle is downloaded (Settings → Models) and
        # mediapipe is installed — the toggle is a no-op until it is.
        'mp_hand_available': _mpl.hand_available(),
        'mp_holistic_available': _mpl.holistic_available(),
        'object_detector_enabled': get_object_detector_enabled(),
        'reid_enabled': get_reid_enabled(),
        'object_naming_enabled': get_object_naming_enabled(),
        'custom_detection_prompts': get_custom_detection_prompts(),
        # Bug fix: the Settings UI needs this to tell a built-in default
        # tool apart from one the user typed themselves — the list itself
        # never changes at runtime (it's the hardcoded fallback
        # get_custom_detection_prompts() uses before anything's ever been
        # saved), so also doubles as the "Reset to defaults" target.
        'default_detection_prompts': OBJECT_DETECTOR_VOCAB,
        # Opt-in — merges a standard ~80-object vocabulary (phone, chair,
        # cup, ...) alongside the tool list above when on; off by default
        # since it costs Grounding DINO (no per-call caching) real latency
        # and can add false-positive noise some deployments don't want.
        'general_objects_enabled': get_general_objects_enabled(),
        'requires_restart': False,
    }


@router.post('/pipeline-settings')
async def set_pipeline_settings(body: dict = Body({})):
    """Update at runtime — no restart needed, read fresh every tick."""
    if body.get('hand_object_enabled') is not None:
        set_hand_object_enabled(bool(body['hand_object_enabled']))
    if body.get('mp_hand_enabled') is not None:
        set_mp_hand_enabled(bool(body['mp_hand_enabled']))
    if body.get('mp_holistic_enabled') is not None:
        set_mp_holistic_enabled(bool(body['mp_holistic_enabled']))
    if body.get('object_detector_enabled') is not None:
        set_object_detector_enabled(bool(body['object_detector_enabled']))
    if body.get('reid_enabled') is not None:
        set_reid_enabled(bool(body['reid_enabled']))
    if body.get('object_naming_enabled') is not None:
        set_object_naming_enabled(bool(body['object_naming_enabled']))
    if body.get('general_objects_enabled') is not None:
        set_general_objects_enabled(bool(body['general_objects_enabled']))
    if body.get('custom_detection_prompts') is not None:
        # Phase A: free-text tool naming — de-dupe case-insensitively
        # (preserving first-seen casing) since set_custom_detection_prompts()
        # itself only trims/strips, so "wrench" typed twice (or once via a
        # zone save and once already a preset) doesn't produce two entries
        # the detector would treat as separate vocabulary classes.
        seen = set()
        deduped = []
        for p in body['custom_detection_prompts']:
            p = str(p).strip()
            key = p.lower()
            if key and key not in seen:
                seen.add(key)
                deduped.append(p)
        set_custom_detection_prompts(deduped)
    return await get_pipeline_settings()


# ── Phase B: Detector backends (multi-model management) ───────────────────────

@router.get('/detector-backends')
async def get_detector_backends():
    """Static per-backend info (name/description/license/benchmarked
    speed) plus which are currently active — the Settings page's
    "Detection Models" section reads this. No restart needed either way:
    toggling here only changes which backends get_active_detectors()
    (open_vocab_detector.py) returns."""
    from ..config import get_active_detector_backends
    from ..services.adapters.open_vocab_detector import DETECTOR_BACKEND_INFO

    active = set(get_active_detector_backends())
    return {
        'backends': [
            {'key': key, 'active': key in active, **info}
            for key, info in DETECTOR_BACKEND_INFO.items()
        ],
        'requires_restart': False,
    }


@router.post('/detector-backends')
async def set_detector_backends(body: dict = Body({})):
    """Update at runtime — no restart needed, read fresh via
    get_active_detectors() whenever the detection cycle next calls it.

    Bug fix: both the live cycle and the offline pipeline gate on
    get_object_detector_enabled() (the older Pipeline-section master
    switch) BEFORE even looking at which backends are active — a user who
    only ever visits this newer Detection Models section, without knowing
    that older switch exists, could toggle a model "active" here and see
    it silently never run. Turning any backend on here is an unambiguous
    signal detection should run, so it also flips that master switch on.
    Deactivating everything does NOT flip it back off — the master switch
    remains its own independent "hard off," untouched, so someone using
    it that way isn't surprised either."""
    from ..config import set_active_detector_backends

    requested = body.get('active_backends')
    if requested is not None:
        set_active_detector_backends(requested)
        # NOTE: get_active_detector_backends() always falls back to a
        # single default when the stored list is empty/invalid, so it can
        # never be used here to detect "the user cleared everything" —
        # check the RAW request instead: a non-empty request is activating
        # something, an empty one is an explicit "turn it all off" that
        # must not silently re-enable the master switch.
        if requested:
            set_object_detector_enabled(True)
    return await get_detector_backends()


# ── LEVEL 16: Sampling settings ───────────────────────────────────────────────

@router.get('/sampling-settings')
async def get_sampling_settings():
    return {
        'hand_object_interval': get_hand_object_interval(),
        'object_detector_interval': get_object_detector_interval(),
        'reid_interval': get_reid_interval(),
        'object_naming_interval': get_object_naming_interval(),
        'object_detector_confidence': get_object_detector_confidence(),
        'requires_restart': False,
    }


@router.post('/sampling-settings')
async def set_sampling_settings(body: dict = Body({})):
    """Update at runtime — no restart needed, read fresh every tick."""
    if body.get('hand_object_interval') is not None:
        set_hand_object_interval(float(body['hand_object_interval']))
    if body.get('object_detector_interval') is not None:
        set_object_detector_interval(float(body['object_detector_interval']))
    if body.get('reid_interval') is not None:
        set_reid_interval(float(body['reid_interval']))
    if body.get('object_naming_interval') is not None:
        set_object_naming_interval(float(body['object_naming_interval']))
    if body.get('object_detector_confidence') is not None:
        set_object_detector_confidence(float(body['object_detector_confidence']))
    return await get_sampling_settings()


# ── LEVEL 16: Intelligence settings ──────────────────────────────────────────

@router.get('/intelligence-settings')
async def get_intelligence_settings():
    return {
        'handoff_min_confidence': {'value': get_handoff_min_confidence(), 'requires_restart': False},
        'contact_min_event_seconds': {'value': get_contact_min_event_seconds(), 'requires_restart': True},
        'contact_merge_gap_seconds': {'value': get_contact_merge_gap_seconds(), 'requires_restart': True},
        'factory_state_min_segment_seconds': {'value': get_factory_state_min_segment_seconds(), 'requires_restart': True},
        'factory_state_unknown_grace_seconds': {'value': get_factory_state_unknown_grace_seconds(), 'requires_restart': True},
        'factory_state_min_confidence': {'value': get_factory_state_min_confidence(), 'requires_restart': True},
    }


@router.post('/intelligence-settings')
async def set_intelligence_settings(body: dict = Body({})):
    """handoff_min_confidence takes effect immediately (read fresh every
    handoff-cycle tick). The other five are baked into ContactEventTracker/
    FactoryStateSmoother at CameraSource.__init__ construction time —
    saved here, but only take effect for cameras started/restarted after
    the change (see LEVEL16_STATUS.md)."""
    if body.get('handoff_min_confidence') is not None:
        set_handoff_min_confidence(float(body['handoff_min_confidence']))
    if body.get('contact_min_event_seconds') is not None:
        set_contact_min_event_seconds(float(body['contact_min_event_seconds']))
    if body.get('contact_merge_gap_seconds') is not None:
        set_contact_merge_gap_seconds(float(body['contact_merge_gap_seconds']))
    if body.get('factory_state_min_segment_seconds') is not None:
        set_factory_state_min_segment_seconds(float(body['factory_state_min_segment_seconds']))
    if body.get('factory_state_unknown_grace_seconds') is not None:
        set_factory_state_unknown_grace_seconds(float(body['factory_state_unknown_grace_seconds']))
    if body.get('factory_state_min_confidence') is not None:
        set_factory_state_min_confidence(float(body['factory_state_min_confidence']))
    return await get_intelligence_settings()


# ── LEVEL 16: Compute — resource scheduler settings ──────────────────────────

@router.get('/scheduler-settings')
async def get_scheduler_settings():
    return {
        'cpu_severe_threshold': get_scheduler_cpu_severe_threshold(),
        'cpu_elevated_threshold': get_scheduler_cpu_elevated_threshold(),
        'ram_severe_threshold': get_scheduler_ram_severe_threshold(),
        'ram_elevated_threshold': get_scheduler_ram_elevated_threshold(),
        'gpu_severe_threshold': get_scheduler_gpu_severe_threshold(),
        'gpu_elevated_threshold': get_scheduler_gpu_elevated_threshold(),
        'cooldown_seconds': get_scheduler_cooldown_seconds(),
        'requires_restart': False,
    }


@router.post('/scheduler-settings')
async def set_scheduler_settings(body: dict = Body({})):
    """Update at runtime — no restart needed, resource_scheduler reads
    every threshold fresh on every get_pressure_level()/should_run() call."""
    if body.get('cpu_severe_threshold') is not None:
        set_scheduler_cpu_severe_threshold(float(body['cpu_severe_threshold']))
    if body.get('cpu_elevated_threshold') is not None:
        set_scheduler_cpu_elevated_threshold(float(body['cpu_elevated_threshold']))
    if body.get('ram_severe_threshold') is not None:
        set_scheduler_ram_severe_threshold(float(body['ram_severe_threshold']))
    if body.get('ram_elevated_threshold') is not None:
        set_scheduler_ram_elevated_threshold(float(body['ram_elevated_threshold']))
    if body.get('gpu_severe_threshold') is not None:
        set_scheduler_gpu_severe_threshold(float(body['gpu_severe_threshold']))
    if body.get('gpu_elevated_threshold') is not None:
        set_scheduler_gpu_elevated_threshold(float(body['gpu_elevated_threshold']))
    if body.get('cooldown_seconds') is not None:
        set_scheduler_cooldown_seconds(float(body['cooldown_seconds']))
    return await get_scheduler_settings()


# ── LEVEL 18: detailed health endpoint ────────────────────────────────────────
# Deliberately separate from the top-level /health in main.py, which
# App.jsx polls every 5s for the online indicator and must stay fast/cheap.
# This one does real, slightly-more-expensive checks (DB round-trip, disk
# usage, directory access) for an operator who actually wants to know
# "is this deployment healthy," not just "is the process alive."

def _check_database() -> dict:
    try:
        from sqlalchemy import text
        from ..database import get_session
        db = get_session()
        try:
            db.execute(text('SELECT 1'))
        finally:
            db.close()
        return {'ok': True}
    except Exception as e:
        return {'ok': False, 'error': str(e)}


def _check_directory(path) -> dict:
    try:
        ok = path.is_dir() and os.access(str(path), os.W_OK)
        return {'ok': ok, 'path': str(path)}
    except Exception as e:
        return {'ok': False, 'path': str(path), 'error': str(e)}


def _check_disk_space(path) -> dict:
    try:
        import shutil as _shutil
        usage = _shutil.disk_usage(str(path))
        free_gb = round(usage.free / (1024 ** 3), 2)
        # Below 1 GB free is the same order-of-magnitude floor as a single
        # video-analysis upload's own max size guard elsewhere in this app.
        return {'ok': free_gb > 1.0, 'free_gb': free_gb}
    except Exception as e:
        return {'ok': False, 'error': str(e)}


def _check_model_loads() -> dict:
    from ..services import model_load_diagnostics
    snap = model_load_diagnostics.snapshot()
    recent_failures = {m: evs[-1] for m, evs in snap.items() if evs and not evs[-1]['success']}
    return {'ok': not recent_failures, 'recent_failures': recent_failures}


def _check_memory() -> dict:
    from ..services import memory_watchdog
    trend = memory_watchdog.get_trend()
    return {'ok': trend['trend'] != 'growing', **trend}


# ── Models — Settings → Models (on-demand downloads) ──────────────────────────

@router.get('/models')
async def list_downloadable_models():
    """Status of every optional, on-demand-downloadable model (pose/object/
    vehicle/reid checkpoints) — present/missing, size, and live download
    progress if one is in flight. Polled by Settings while a download runs."""
    from ..services import model_catalog
    return model_catalog.list_models()


@router.post('/models/{model_id}/download')
async def download_model(model_id: str):
    """Start (or report the status of an already-running) download for one
    model. Runs in a background thread — poll GET /api/system/models for
    progress."""
    from ..services import model_catalog
    try:
        return model_catalog.start_download(model_id)
    except KeyError:
        raise HTTPException(404, f'Unknown model id: {model_id}')


@router.delete('/models/{model_id}')
async def delete_downloaded_model(model_id: str):
    """Remove a downloaded model's file to free disk space."""
    from ..services import model_catalog
    try:
        model_catalog.delete_model(model_id)
    except KeyError:
        raise HTTPException(404, f'Unknown model id: {model_id}')
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    return {'ok': True}


@router.get('/health')
async def get_detailed_health():
    from ..config import STORAGE_DIR, INSTANCE_DIR, MODEL_DIR

    checks = {
        'database': _check_database(),
        'dir_storage': _check_directory(STORAGE_DIR),
        'dir_instance': _check_directory(INSTANCE_DIR),
        'dir_models': _check_directory(MODEL_DIR),
        'disk': _check_disk_space(STORAGE_DIR),
        'memory': _check_memory(),
        'model_loads': _check_model_loads(),
    }
    overall_ok = all(c.get('ok', True) for c in checks.values())
    return {'status': 'healthy' if overall_ok else 'degraded', 'checks': checks}
