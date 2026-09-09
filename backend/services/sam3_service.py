"""
SAM 3 concept-search service (PECHAAN 2.0 — OPTIONAL, on-demand).

Wraps Meta's Segment Anything Model 3 for a single job: given an image + a short
text phrase ("person lying down", "person on phone", ...), return the matching
person masks/boxes/scores. This is a *perception* helper for human review — it is
NOT part of the live pipeline and NOT an activity classifier.

Everything is lazy: no torch/sam3 import until the user actually runs a query, and
every failure (not installed / not authenticated / no weights) degrades to a clear
status message instead of a crash.

Setup: see README "Third-Party Models — SAM 3".
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Optional

# must be set before torch is imported anywhere for the MPS CPU-fallback to apply
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from ..config import logger

_lock = threading.Lock()
_state: Dict[str, Any] = {"model": None, "processor": None, "version": None, "device": None, "error": None}

# curated prompt chips surfaced in the UI
PROMPT_CHIPS = [
    "person lying down",
    "person on a phone",
    "person sleeping",
    "person sitting on the floor",
    "person smoking",
    "person",
]


# SAM 3 is a CUDA-only model. It *runs* off-CUDA with the compat shims below, but
# the presence/class scoring collapses (~0.1 for everything) and MPS asserts on
# unimplemented ops — so non-CUDA is gated behind an explicit opt-in and clearly
# labelled unreliable. Both are read live from the environment.
def _allow_non_cuda() -> bool:
    return os.getenv("SAM3_ALLOW_NON_CUDA", "0").strip().lower() in ("1", "true", "yes", "on")


def _forced_device() -> Optional[str]:
    d = os.getenv("SAM3_DEVICE", "").strip().lower()
    return d if d in ("cuda", "mps", "cpu") else None


def _conf_threshold(device: str) -> float:
    """Score cut-off for a detection to be returned. On CUDA the presence/class
    scoring is calibrated (~0.5 is right). Off CUDA it collapses to ~0.1 for
    everything, so 0.5 filters out *every* match and you see nothing — drop it
    right down so at least the top guesses draw. Override with SAM3_CONF."""
    env = os.getenv("SAM3_CONF", "").strip()
    if env:
        try:
            return max(0.0, min(1.0, float(env)))
        except ValueError:
            pass
    return 0.5 if device == "cuda" else 0.05


def _detect_device() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def _pick_device() -> str:
    return _forced_device() or _detect_device()


def _usable() -> tuple[bool, str]:
    """Is SAM 3 in a state that produces trustworthy results here?"""
    dev = _pick_device()
    if dev == "cuda":
        return True, ""
    if _allow_non_cuda():
        return True, (f"SAM3_ALLOW_NON_CUDA is on — running on {dev}. SAM 3 is CUDA-only; "
                      "scores are unreliable (~0.1 for everything) and it is slow. "
                      "For real use, run on an NVIDIA GPU.")
    return False, ("SAM 3 needs an NVIDIA CUDA GPU — this machine has none. "
                   "It's wired up and will work when you point it at a CUDA box. "
                   "To experiment anyway (low-confidence output), set SAM3_ALLOW_NON_CUDA=1 "
                   "in .env and restart the backend.")


def status() -> Dict[str, Any]:
    """Cheap capability probe — never imports torch heavily, never builds the model."""
    info: Dict[str, Any] = {
        "installed": False,
        "authenticated": False,
        "loaded": _state["model"] is not None,
        "version": _state["version"],
        "device": _state["device"] or _pick_device(),
        "chips": PROMPT_CHIPS,
        "error": _state["error"],
        "note": None,
    }
    try:
        import importlib.util
        info["installed"] = (
            importlib.util.find_spec("sam3") is not None
            and importlib.util.find_spec("torch") is not None
        )
    except Exception:
        info["installed"] = False
    if not info["installed"]:
        info["note"] = "SAM 3 not installed. See README → Third-Party Models."
        return info
    # auth: a token in env or the HF cache login
    try:
        from huggingface_hub import get_token
        info["authenticated"] = bool(get_token() or os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN"))
    except Exception:
        info["authenticated"] = bool(os.getenv("HF_TOKEN"))
    if not info["authenticated"]:
        info["note"] = "Accept the SAM license on huggingface.co/facebook/sam3 and run `hf auth login`."
    ok, why = _usable()
    info["usable"] = ok and info["installed"] and info["authenticated"]
    if why:
        info["note"] = (info["note"] + "  " if info["note"] else "") + why
    return info


def _install_triton_shim():
    """SAM 3 hard-imports `triton` (CUDA-only) at module load even for the image
    predictor. On non-CUDA hosts, register a stub so the import chain succeeds —
    the triton kernels (an EDT used only by interactive video refinement) are
    never executed on the image concept-search path; we also swap in a
    cv2.distanceTransform fallback just in case."""
    import sys
    try:
        import triton  # noqa: F401  (real triton present — nothing to do)
        return
    except Exception:
        pass
    import types
    import importlib.abc
    import importlib.machinery

    class _Stub:
        def __getattr__(self, k):
            return _Stub()
        def __call__(self, *a, **k):
            if len(a) == 1 and callable(a[0]) and not k:
                return a[0]
            return _Stub()
        def __getitem__(self, k):
            return self

    def _mk(name):
        m = types.ModuleType(name)
        m.__file__ = f"<{name}-stub>"
        m.__spec__ = None
        m.__loader__ = None
        m.__path__ = []
        _s = _Stub()
        m.__getattr__ = lambda k, _s=_s: _s
        if name == "triton":
            m.jit = lambda fn=None, **kw: (fn if callable(fn) else (lambda f: f))
            m.autotune = m.heuristics = lambda *a, **k: (lambda f: f)
            m.Config = lambda *a, **k: None
            m.cdiv = lambda a, b: -(-a // b)
        return m

    class _Loader(importlib.abc.Loader):
        def create_module(self, spec):
            return _mk(spec.name)
        def exec_module(self, module):
            if module.__name__ == "triton":
                module.language = sys.modules.setdefault("triton.language", _mk("triton.language"))

    class _Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name == "triton" or name.startswith("triton."):
                return importlib.machinery.ModuleSpec(name, _Loader())
            return None

    if not any(type(f).__name__ == "_Finder" for f in sys.meta_path):
        sys.meta_path.insert(0, _Finder())


class _redirect_cuda:
    """SAM 3's model code has hard-coded `device="cuda"` in tensor factories. On a
    non-CUDA host, transparently remap those to the real device for the duration
    of the block (build + inference). Only touches torch.* factory functions —
    restored on exit."""
    _NAMES = ("zeros", "ones", "empty", "full", "tensor", "arange",
              "zeros_like", "ones_like", "eye", "linspace", "as_tensor")

    def __init__(self, dev: str):
        self.dev = dev
        self._orig: Dict[str, Any] = {}

    def __enter__(self):
        if self.dev == "cuda":
            return self
        import torch
        for n in self._NAMES:
            f = getattr(torch, n, None)
            if f is None:
                continue
            self._orig[n] = f

            def wrap(fn):
                def inner(*a, **k):
                    d = k.get("device")
                    if d is not None and str(d).startswith("cuda"):
                        k["device"] = self.dev
                    return fn(*a, **k)
                return inner
            setattr(torch, n, wrap(f))

        # .pin_memory() is a CUDA host-memory op — no-op it off-CUDA
        self._orig["Tensor.pin_memory"] = torch.Tensor.pin_memory
        torch.Tensor.pin_memory = lambda self, *a, **k: self
        # .cuda() -> .to(target)
        self._orig["Tensor.cuda"] = torch.Tensor.cuda
        _dev = self.dev
        torch.Tensor.cuda = lambda self, *a, **k: self.to(_dev)
        # .to(..., device="cuda", non_blocking=True) -> retarget + drop non_blocking
        self._orig["Tensor.to"] = torch.Tensor.to
        _to = self._orig["Tensor.to"]

        def _to_patched(self, *a, **k):
            k.pop("non_blocking", None)
            a = tuple(_dev if (isinstance(x, str) and x.startswith("cuda")) else x for x in a)
            if isinstance(k.get("device"), str) and k["device"].startswith("cuda"):
                k["device"] = _dev
            return _to(self, *a, **k)
        torch.Tensor.to = _to_patched
        return self

    def __exit__(self, *exc):
        import torch
        for n, f in self._orig.items():
            if n == "Tensor.pin_memory":
                torch.Tensor.pin_memory = f
            elif n == "Tensor.cuda":
                torch.Tensor.cuda = f
            elif n == "Tensor.to":
                torch.Tensor.to = f
            else:
                setattr(torch, n, f)
        return False


def _patch_edt_cpu():
    try:
        import cv2
        import numpy as np
        import torch
        import sam3.model.edt as _edt

        def _edt_cpu(data: "torch.Tensor"):
            d = (data.detach().cpu().numpy() != 0).astype(np.uint8)  # (B,H,W)
            out = np.stack([cv2.distanceTransform(x, cv2.DIST_L2, 0) for x in d])
            return torch.from_numpy(out).to(data.device, dtype=torch.float32)

        _edt.edt_triton = _edt_cpu
        import sam3.model.sam3_tracker_utils as _tu
        if hasattr(_tu, "edt_triton"):
            _tu.edt_triton = _edt_cpu
    except Exception:
        pass


def _ensure_model(version: str = "sam3"):
    """Build + cache the model for `version` ('sam3' | 'sam3.1'). Raises on failure."""
    ok, why = _usable()
    if not ok:
        raise RuntimeError(why)
    with _lock:
        if _state["model"] is not None and _state["version"] == version:
            return _state["model"], _state["processor"]

        import torch
        if not torch.cuda.is_available():
            _install_triton_shim()
        from sam3.model_builder import build_sam3_image_model
        from sam3.model.sam3_image_processor import Sam3Processor
        _patch_edt_cpu()

        device = _pick_device()
        logger.info(f"SAM 3: building image model ({version}) on {device} — first call downloads weights (~2-4 GB)")
        t0 = time.time()
        with _redirect_cuda(device):
            # builder only .cuda()s for device=='cuda'; move to mps/cpu ourselves
            model = build_sam3_image_model(device="cuda" if device == "cuda" else "cpu",
                                           load_from_HF=True)
            if device != "cuda":
                # SAM 3 ships mixed bf16/fp32 tensors and relies on CUDA autocast to
                # reconcile them; that autocast is a no-op off-CUDA. Force fp32
                # weights AND coerce every layer's input to its weight dtype so a
                # stray bf16 activation can't crash F.linear.
                model = model.float()
                try:
                    model = model.to(device)
                except Exception as e:
                    logger.warning(f"SAM 3: .to('{device}') failed ({e}) — using CPU")
                    device = "cpu"
                    model = model.to("cpu")

                def _coerce_input_dtype(mod, args):
                    if not args:
                        return None
                    x = args[0]
                    w = getattr(mod, "weight", None)
                    if (torch.is_tensor(x) and w is not None
                            and x.is_floating_point() and x.dtype != w.dtype):
                        return (x.to(w.dtype),) + tuple(args[1:])
                    return None

                for _m in model.modules():
                    if isinstance(_m, (torch.nn.Linear, torch.nn.LayerNorm,
                                       torch.nn.Conv2d, torch.nn.Conv1d)):
                        _m.register_forward_pre_hook(_coerce_input_dtype)
        conf = _conf_threshold(device)
        logger.info(f"SAM 3: confidence_threshold={conf} (device={device})")
        processor = Sam3Processor(model, device=device, confidence_threshold=conf)
        _state.update(model=model, processor=processor, version=version, device=device, error=None)
        logger.info(f"SAM 3: model ready in {time.time() - t0:.1f}s")
        return model, processor


def _masks_to_polygons(mask_bool, max_points: int = 60) -> List[List[List[int]]]:
    """One binary mask -> list of simplified [x,y] polygons for canvas drawing."""
    import cv2
    import numpy as np
    m = (mask_bool.astype(np.uint8) * 255)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out: List[List[List[int]]] = []
    for c in cnts:
        if cv2.contourArea(c) < 40:
            continue
        eps = 0.004 * cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
        if len(approx) > max_points:
            step = len(approx) / max_points
            approx = approx[[int(i * step) for i in range(max_points)]]
        out.append([[int(x), int(y)] for x, y in approx])
    return out


def segment(image_bgr, prompt: str, version: str = "sam3", max_dets: int = 40) -> Dict[str, Any]:
    """Run one concept query. `image_bgr` is an OpenCV BGR ndarray."""
    import cv2
    import numpy as np
    from PIL import Image

    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("empty prompt")

    _, processor = _ensure_model(version)
    h, w = image_bgr.shape[:2]
    pil = Image.fromarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))

    t0 = time.time()
    with _redirect_cuda(_state["device"] or "cpu"):
        st = processor.set_image(pil)
        st = processor.set_text_prompt(prompt, st)
    elapsed = round((time.time() - t0) * 1000)

    boxes = st.get("boxes")
    scores = st.get("scores")
    masks = st.get("masks")
    dets: List[Dict[str, Any]] = []
    if boxes is not None and len(boxes) > 0:
        b = boxes.detach().float().cpu().numpy()
        s = scores.detach().float().cpu().numpy() if scores is not None else np.ones(len(b))
        order = np.argsort(-s)[:max_dets]
        m = masks.detach().cpu().numpy() if masks is not None else None
        for i in order:
            x1, y1, x2, y2 = [float(v) for v in b[i]]
            d = {
                "box": [max(0, x1), max(0, y1), min(w, x2), min(h, y2)],
                "score": round(float(s[i]), 3),
                "polygons": [],
            }
            if m is not None and i < len(m):
                d["polygons"] = _masks_to_polygons(m[i])
            dets.append(d)

    dev = _state["device"] or "cpu"
    return {
        "prompt": prompt,
        "version": version,
        "device": dev,
        "image_w": w,
        "image_h": h,
        "count": len(dets),
        "elapsed_ms": elapsed,
        "detections": dets,
        "threshold": _conf_threshold(dev),
        "low_confidence": dev != "cuda",
    }


def reset():
    with _lock:
        _state.update(model=None, processor=None, version=None, device=None, error=None)
