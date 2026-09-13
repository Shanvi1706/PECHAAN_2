"""
telemetry.py — lightweight, in-memory, process-wide per-model runtime
telemetry (LEVEL 17). Answers the roadmap's literal "per-model telemetry:
FPS, latency, queue wait, execution device, utilization, errors" —
latency (EWMA, milliseconds), call count, and error count/last-error are
genuinely cheap to record at each model's existing call site; FPS,
execution device, and utilization are derived elsewhere (camera FPS
counters, RuntimeManager/adapter device fields, psutil) rather than
duplicated here — see routers/system.py's /telemetry endpoint, which
merges this module's snapshot() with those other real sources.

Mirrors feature_cache.py's/worker_identity_link.py's own "genuinely
global, cross-instance, dict + lock" shape — the closest existing
precedent for process-wide, thread-written state in this codebase.

Purely additive instrumentation: record_latency()/record_error() never
raise and never gate/alter any pipeline behavior — a telemetry failure
must never break inference.
"""
import threading
import time
from typing import Any, Dict, Optional

_lock = threading.Lock()
_stats: Dict[str, Dict[str, Any]] = {}

# Exponential moving average smoothing factor for latency — same role
# SamplingConfig.ema_alpha already plays elsewhere in this codebase for
# smoothing a noisy per-tick signal into a stable one.
_EWMA_ALPHA = 0.2


def _blank() -> dict:
    return {
        'calls': 0,
        'errors': 0,
        'latency_ms_ewma': None,
        'last_call_ts': None,
        'last_error': None,
        'last_error_ts': None,
    }


def record_latency(model: str, seconds: float) -> None:
    """Call once per successful inference call, with the wall-clock
    duration of that call. Never raises."""
    try:
        with _lock:
            s = _stats.setdefault(model, _blank())
            s['calls'] += 1
            s['last_call_ts'] = time.time()
            ms = max(0.0, seconds) * 1000.0
            prev = s['latency_ms_ewma']
            s['latency_ms_ewma'] = ms if prev is None else (_EWMA_ALPHA * ms + (1 - _EWMA_ALPHA) * prev)
    except Exception:
        pass


def record_error(model: str, error: str) -> None:
    """Call from an existing except block when a model call fails. Never
    raises — a telemetry-recording bug must never mask or replace the
    original error the caller is already handling."""
    try:
        with _lock:
            s = _stats.setdefault(model, _blank())
            s['errors'] += 1
            s['last_error'] = str(error)[:300]
            s['last_error_ts'] = time.time()
    except Exception:
        pass


def snapshot() -> Dict[str, dict]:
    """A shallow copy of every model's stats recorded so far — models
    never called yet (e.g. a disabled stage) simply have no entry, which
    routers/system.py's /telemetry endpoint reports as 'no calls yet',
    not a fabricated zero."""
    with _lock:
        return {k: dict(v) for k, v in _stats.items()}


def reset() -> None:
    """Drops everything — for tests, mirrors every other module-level
    cache's own reset()."""
    with _lock:
        _stats.clear()
