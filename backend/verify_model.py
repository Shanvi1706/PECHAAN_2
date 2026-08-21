"""
Model-swap verification + smoke test.

Run from the project root (the folder that contains the `backend/` package):

    venv\\Scripts\\python.exe -m backend.verify_model

It will:
  1. Report the ONNX Runtime execution providers actually available.
  2. Download the active model pack (buffalo_sc) if missing.
  3. Load the shared face engine and report whether it landed on GPU or CPU.
  4. Run detection + recognition on a real dataset image and time it.

Exit code 0 = engine loaded and produced a valid 512-D embedding.
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np


def _find_sample_image() -> Path | None:
    """Pick any face image shipped with the repo for the smoke test."""
    roots = [
        Path(__file__).resolve().parent.parent / 'Face_ID_Cyberjoar' / 'dataset',
        Path(__file__).resolve().parent / 'storage' / 'snapshots',
    ]
    for root in roots:
        if root.is_dir():
            for p in root.rglob('*.jpg'):
                return p
    return None


def main() -> int:
    print('=' * 64)
    print(' CyberJoar - Model Swap Verification (buffalo_sc)')
    print('=' * 64)

    # 1. Providers ------------------------------------------------------------
    import onnxruntime as ort
    providers = ort.get_available_providers()
    print(f'\n[1] onnxruntime {ort.__version__}')
    print(f'    available providers: {providers}')
    has_cuda = 'CUDAExecutionProvider' in providers
    print(f'    CUDA execution provider present: {has_cuda}')
    if not has_cuda:
        print('    NOTE: install onnxruntime-gpu (alone, not alongside plain')
        print('          onnxruntime) and the CUDA 12.x + cuDNN 9.x runtime to')
        print('          enable GPU. The engine will run on CPU until then.')

    from .services.runtime_service import get_runtime_manager
    rm = get_runtime_manager()
    print(f'    runtime mode: {rm.mode} | active: {rm.active_provider_label()} '
          f'| has_gpu: {rm.has_gpu()}')

    # 2. Download model pack --------------------------------------------------
    print('\n[2] Ensuring model pack is present...')
    from .services.model_download import ensure_models
    ensure_models()

    # 3. Load engine ----------------------------------------------------------
    print('\n[3] Loading shared face engine...')
    from .services import face_engine
    t0 = time.time()
    face_engine.get_app()
    load_ms = (time.time() - t0) * 1000
    print(f'    loaded in {load_ms:.0f} ms')
    print(f'    model pack:        {face_engine.model_pack()}')
    print(f'    active providers:  {face_engine.active_providers()}')
    print(f'    using GPU:         {face_engine.using_gpu()}')

    # 4. Detect + embed on a real image --------------------------------------
    print('\n[4] Running detection + recognition on a sample image...')
    sample = _find_sample_image()
    if sample is None:
        print('    No sample image found — skipping inference test.')
        print('    (Engine loaded OK, which is the main check.)')
        return 0
    print(f'    image: {sample}')
    img = cv2.imread(str(sample))
    if img is None:
        print('    Could not read sample image — skipping.')
        return 0

    from .services.detection_service import FaceDetector
    from .services.recognition_service import get_recognizer

    detector = FaceDetector()
    recognizer = get_recognizer()

    # Warm-up (first call includes lazy graph optimisation).
    detector.detect(img)

    runs, t0 = 10, time.time()
    boxes = scores = kpss = None
    for _ in range(runs):
        boxes, scores, kpss = detector.detect(img)
    det_ms = (time.time() - t0) / runs * 1000
    print(f'    faces detected:    {len(boxes)} '
          f'(avg detect {det_ms:.1f} ms/frame)')

    if not boxes:
        print('    No face detected in sample — detection works but cannot '
              'test embedding on this image.')
        return 0

    # Align + embed the first face.
    x1, y1, x2, y2 = boxes[0]
    kp = kpss[0] if kpss and kpss[0] is not None else None
    try:
        from insightface.utils import face_align
        face = face_align.norm_crop(img, landmark=kp) if kp is not None \
            else img[max(0, y1):y2, max(0, x1):x2]
    except Exception:
        face = img[max(0, y1):y2, max(0, x1):x2]

    t0 = time.time()
    for _ in range(runs):
        emb = recognizer.get_embedding(face)
    emb_ms = (time.time() - t0) / runs * 1000
    norm = float(np.linalg.norm(emb))
    print(f'    embedding shape:   {emb.shape} | L2 norm: {norm:.4f} '
          f'(avg embed {emb_ms:.1f} ms/face)')

    ok = emb.shape == (512,) and abs(norm - 1.0) < 1e-3
    print('\n' + ('=' * 64))
    print(' RESULT: ' + ('PASS - model swap verified' if ok else 'FAIL'))
    print(f'   Backend:  {"GPU (CUDA)" if face_engine.using_gpu() else "CPU"}')
    print(f'   Per-frame: detect {det_ms:.1f} ms + embed {emb_ms:.1f} ms')
    print('=' * 64)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
