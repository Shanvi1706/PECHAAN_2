"""
model_load_diagnostics.py — LEVEL 18: records each model adapter's own
LOAD attempt (constructing its lazy singleton) — success/failure,
duration, error. Distinct from telemetry.py's per-INFERENCE-call
latency (LEVEL 17): loading is a much rarer, higher-stakes event — a
slow or failing load is itself an operational signal worth a dedicated
diagnostic trail, separate from steady-state inference cost.

Mirrors telemetry.py's own "genuinely global, dict + lock, never raise"
shape. A bounded list per model (not just the latest) so a flapping
model (fails, then succeeds after a retry) shows its actual history,
not just its current state.
"""
import threading
import time
from typing import Any, Dict, List, Optional

_lock = threading.Lock()
_events: Dict[str, List[dict]] = {}
_MAX_EVENTS_PER_MODEL = 10


def record_load(model: str, success: bool, duration_seconds: float, error: Optional[str] = None) -> None:
    try:
        with _lock:
            events = _events.setdefault(model, [])
            events.append({
                'timestamp': time.time(),
                'success': bool(success),
                'duration_ms': round(max(0.0, duration_seconds) * 1000.0, 1),
                'error': str(error)[:300] if error else None,
            })
            if len(events) > _MAX_EVENTS_PER_MODEL:
                del events[: len(events) - _MAX_EVENTS_PER_MODEL]
    except Exception:
        pass


def timed_load(model: str, build_fn):
    """Call build_fn() (typically `cls`, a no-arg constructor), recording
    a load event either way, then re-raise on failure exactly as the
    caller's own unguarded `cls()` call would have — this must never
    change error-handling behavior, only observe it."""
    t0 = time.time()
    try:
        result = build_fn()
        record_load(model, True, time.time() - t0)
        return result
    except Exception as e:
        record_load(model, False, time.time() - t0, str(e))
        raise


def snapshot() -> Dict[str, List[dict]]:
    """A shallow copy of every model's recorded load events — a model
    never loaded yet simply has no entry, not a fabricated 'never
    failed' record."""
    with _lock:
        return {k: list(v) for k, v in _events.items()}


def reset() -> None:
    with _lock:
        _events.clear()
