"""
Resource-aware scheduler (LEVEL 13) — the CORE/IMPORTANT/OPTIONAL/
BACKGROUND tiering the roadmap names, deferred here explicitly by
Level 2 ("a literal cross-camera Scheduler class... deferred to
Level 13").

CORE (person detection/tracking) is deliberately not a parameter to
should_run() — it's the backbone every other cycle depends on and is
never gated by this scheduler, by design, not by omission.
IMPORTANT (pose, object/100DOH) and OPTIONAL (face recognition,
temporal model, high-resolution analytics) map onto existing
per-camera cycle methods in camera_service.py — see LEVEL13_STATUS.md
for the exact mapping and its one disclosed gap (pose's own gating is
inline in _loop(), not yet wired here). BACKGROUND (historical
analysis, exports) already runs as separate jobs/threads outside the
live per-camera tick loop — get_pressure_level() is exposed generically
enough for a future job-admission point to consult, not force-wired
into video_analysis/pipeline.py this level.

Module-level, process-wide state — resource pressure is a system-wide
fact, not per-camera, same reasoning as RuntimeManager/feature_cache
being process-wide singletons/global stores.

Thresholds are hand-picked constants (same category of judgment call
as work_rule.STILL_GRACE_SECONDS), not tuned against a real load test
(none exists to tune against in this session).
"""
import threading
import time
from typing import Optional

from . import gpu_memory

CPU_SEVERE_THRESHOLD = 85.0
CPU_ELEVATED_THRESHOLD = 70.0
RAM_SEVERE_THRESHOLD = 85.0
RAM_ELEVATED_THRESHOLD = 70.0
GPU_SEVERE_THRESHOLD = 0.90
GPU_ELEVATED_THRESHOLD = 0.75

# Once a tier is disabled under pressure, it stays disabled for at
# least this long even if pressure drops immediately after — avoids
# rapid enable/disable thrashing on a noisy CPU/RAM reading. Mirrors
# Level 10's hysteresis lesson, applied minimally (no candidate/
# confirm machinery needed for a two-state on/off signal like this).
SCHEDULER_COOLDOWN_SECONDS = 5.0

_lock = threading.Lock()
_disabled_until = {"important": 0.0, "optional": 0.0}


def _read_signals() -> dict:
    try:
        import psutil

        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
    except Exception:
        cpu, ram = 0.0, 0.0
    return {"cpu": cpu, "ram": ram, "gpu": gpu_memory.get_usage_ratio()}


def get_pressure_level(now: Optional[float] = None) -> str:
    """'normal' | 'elevated' | 'severe' — the worst of CPU%, RAM%, and
    GPU memory usage ratio (when a GPU signal is available at all;
    None is not treated as 0% pressure, it's simply not consulted)."""
    signals = _read_signals()
    cpu, ram, gpu = signals["cpu"], signals["ram"], signals["gpu"]

    if cpu >= CPU_SEVERE_THRESHOLD or ram >= RAM_SEVERE_THRESHOLD or (gpu is not None and gpu >= GPU_SEVERE_THRESHOLD):
        return "severe"
    if cpu >= CPU_ELEVATED_THRESHOLD or ram >= RAM_ELEVATED_THRESHOLD or (gpu is not None and gpu >= GPU_ELEVATED_THRESHOLD):
        return "elevated"
    return "normal"


def should_run(tier: str, now: Optional[float] = None) -> bool:
    """Whether an IMPORTANT or OPTIONAL-tier cycle should run this tick.
    `important` tolerates 'elevated' pressure (only 'severe' disables
    it); `optional` disables under either 'elevated' or 'severe'."""
    if tier not in _disabled_until:
        raise ValueError(f"Unknown tier {tier!r} — expected 'important' or 'optional'")
    now = now if now is not None else time.time()
    level = get_pressure_level(now)

    with _lock:
        should_disable_now = level == "severe" if tier == "important" else level in ("elevated", "severe")

        if should_disable_now:
            _disabled_until[tier] = now + SCHEDULER_COOLDOWN_SECONDS
            return False

        if now < _disabled_until[tier]:
            return False  # still cooling down from a recent disable

        return True


def reset() -> None:
    """Clears any active cooldowns — for tests, mirrors every other
    module-level state's reset()/clear()."""
    global _disabled_until
    with _lock:
        _disabled_until = {"important": 0.0, "optional": 0.0}
