"""
Superadmin-only system configuration API.

GET  /api/system/runtime       — current provider mode + active provider
POST /api/system/runtime       — update provider mode (auto / gpu / cpu)
GET  /api/system/info          — full hardware info (CPU, RAM, GPU)
GET  /api/system/admin-features — which admin pages are enabled for admins
POST /api/system/admin-features — superadmin updates enabled admin pages
GET  /api/system/pose-settings  — current pose estimation settings
POST /api/system/pose-settings  — update pose estimation settings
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
