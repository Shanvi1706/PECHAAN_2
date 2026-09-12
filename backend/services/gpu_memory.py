"""
Hardware-agnostic GPU memory pressure signal (LEVEL 13) — feeds
resource_scheduler.py's tiering decision. Distinct from
routers/system.py's existing GPU info: that's a 10s-cached,
subprocess-based (`nvidia-smi`/`sysctl`) snapshot for a Settings page;
this is meant to be cheap enough to call every tick from the live
camera loop.

get_usage_ratio() returns None (not 0.0) when no usage signal is
available — "no GPU pressure signal" and "GPU is idle" are different
facts, and callers must not conflate them.

CUDA path is code-complete but NOT benchmarked in this session — there
is no NVIDIA GPU reachable here to validate it against. Documented,
not hidden. See LEVEL13_STATUS.md.
"""
from typing import Optional


def get_usage_ratio() -> Optional[float]:
    """0..1 fraction of GPU memory currently in use by this process'
    torch allocator, or None if no GPU backend is available/active."""
    try:
        import torch
    except Exception:
        return None

    try:
        if torch.cuda.is_available():
            free, total = torch.cuda.mem_get_info()
            if total <= 0:
                return None
            return round(1.0 - (free / total), 4)
    except Exception:
        pass

    try:
        if torch.backends.mps.is_available():
            allocated = torch.mps.current_allocated_memory()
            driver_allocated = torch.mps.driver_allocated_memory()
            if driver_allocated <= 0:
                return None
            return round(allocated / driver_allocated, 4)
    except Exception:
        pass

    return None
