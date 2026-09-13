"""
memory_watchdog.py — LEVEL 18 memory-leak detection: a single daemon
thread samples this process's RSS periodically into a bounded window,
so a sustained upward trend can be surfaced on the health endpoint
before it becomes an incident. Mirrors camera_service.py's own
lazy-single-thread-start pattern (_start_log_worker) and
resource_scheduler.py's own psutil-based signal reading.

Deliberately simple: a start-vs-end slope over the retained window, not
a statistical model — this is a first alarm bell for a human to look
at, not an automated remediation system. 'unknown' (not 'stable') is
returned until enough samples/time-span exist to say anything
meaningful, so a freshly-started backend never falsely claims to be
stable.
"""
import threading
import time
from collections import deque
from typing import Optional

_lock = threading.Lock()
_samples: deque = deque(maxlen=120)   # ~2 hours at the default 60s interval
_started = False
_running = False
_thread: Optional[threading.Thread] = None

SAMPLE_INTERVAL_SECONDS = 60.0
# Below this much wall-clock span between the oldest and newest retained
# sample, a slope is too noisy to call a trend — report 'unknown' instead.
_MIN_SPAN_HOURS_FOR_TREND = 5.0 / 60.0   # 5 minutes
# Sustained growth above this rate is flagged 'growing' — a hand-picked
# judgment call (same category as work_rule.STILL_GRACE_SECONDS), not
# tuned against a real leak (none exists to tune against in this session).
_GROWTH_THRESHOLD_MB_PER_HOUR = 20.0


def _sample_loop() -> None:
    while _running:
        try:
            import psutil
            rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
            with _lock:
                _samples.append((time.time(), rss_mb))
        except Exception:
            pass
        time.sleep(SAMPLE_INTERVAL_SECONDS)


def start() -> None:
    """Idempotent — safe to call from FastAPI's startup event even if
    something else already started it (e.g. a test)."""
    global _started, _running, _thread
    with _lock:
        if _started:
            return
        _started = True
        _running = True
    _thread = threading.Thread(target=_sample_loop, daemon=True, name='memory-watchdog')
    _thread.start()


def get_trend() -> dict:
    """{'current_mb', 'samples', 'trend': 'stable'|'growing'|'unknown',
    'growth_mb_per_hour'}."""
    with _lock:
        samples = list(_samples)

    if not samples:
        return {'current_mb': None, 'samples': 0, 'trend': 'unknown', 'growth_mb_per_hour': None}

    current_mb = round(samples[-1][1], 1)
    if len(samples) < 2:
        return {'current_mb': current_mb, 'samples': len(samples), 'trend': 'unknown', 'growth_mb_per_hour': None}

    t0, m0 = samples[0]
    t1, m1 = samples[-1]
    span_hours = (t1 - t0) / 3600.0
    if span_hours < _MIN_SPAN_HOURS_FOR_TREND:
        return {'current_mb': current_mb, 'samples': len(samples), 'trend': 'unknown', 'growth_mb_per_hour': None}

    growth_mb_per_hour = (m1 - m0) / span_hours
    trend = 'growing' if growth_mb_per_hour > _GROWTH_THRESHOLD_MB_PER_HOUR else 'stable'
    return {
        'current_mb': current_mb,
        'samples': len(samples),
        'trend': trend,
        'growth_mb_per_hour': round(growth_mb_per_hour, 1),
    }


def reset() -> None:
    """For tests — stops the sample loop (if running) and drops all
    samples/state so a test can exercise start()/_sample_loop() fresh."""
    global _started, _running
    with _lock:
        _running = False
        _started = False
        _samples.clear()
