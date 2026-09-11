"""
LEVEL 0 baseline smoke tests.

See PECHAAN_2_Implementation_Status_and_Level_Roadmap.md for the full plan.
These exist so every later level can be checked against a known-good starting
point: backend startup, camera/face/pose engine init, 100DOH import + a single
inference, and the offline video pipeline must all keep working.

Run the fast subset only:   pytest -m smoke
Run everything (incl. the 378MB 100DOH checkpoint load + a frontend build):
                             pytest tests/test_level0_baseline_smoke.py
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDOBDET_ROOT = REPO_ROOT / "hand_object_detector_pytorch"

requires_handobdet = pytest.mark.skipif(
    not HANDOBDET_ROOT.is_dir(),
    reason=(
        "hand_object_detector_pytorch/ is a vendored, git-ignored third-party "
        "checkout (github.com/larsrpe/hand_object_detector_pytorch) and isn't "
        "present in this checkout"
    ),
)


@pytest.mark.smoke
def test_backend_app_imports():
    """Backend starts: the FastAPI app builds and answers a request."""
    from backend.main import app

    assert app is not None
    from fastapi.testclient import TestClient

    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code < 500


@pytest.mark.smoke
def test_camera_service_initializes():
    """Camera service module imports and CameraManager constructs cleanly.

    Deliberately does not call ensure_ready() — that opens real camera
    devices / RTSP streams and persists instance/cameras.json, which a smoke
    test must not touch.
    """
    from backend.services.camera_service import CameraManager

    mgr = CameraManager()
    assert mgr._sources == {}
    assert mgr._ready is False


@pytest.mark.smoke
def test_face_engine_initializes():
    """InsightFace buffalo_sc detection+recognition models load from the
    local models/ cache."""
    from backend.services import face_engine

    face_engine.reset()
    try:
        app = face_engine.get_app()
        assert app is not None
        assert face_engine.is_loaded()
    finally:
        face_engine.reset()


@pytest.mark.smoke
def test_pose_engine_initializes():
    """YOLOX-nano + RTMPose-m ONNX sessions load from the local
    models/pose/ cache."""
    from backend.services import pose_estimator

    pose_estimator.reset_pose_models()
    try:
        bundle = pose_estimator.get_pose_model_bundle()
        assert bundle is not None
        assert bundle.det is not None
        assert bundle.pose is not None
    finally:
        pose_estimator.reset_pose_models()


@pytest.mark.smoke
def test_offline_video_pipeline_importable():
    """The offline YOLOv8m-pose + ByteTrack analysis pipeline module imports
    cleanly. Full execution against a synthetic video is covered by
    test_pipeline_e2e in tests/test_video_analysis.py."""
    from backend.video_analysis.pipeline import VideoAnalysisPipeline

    assert VideoAnalysisPipeline is not None


@requires_handobdet
@pytest.mark.smoke
def test_100doh_detector_imports():
    """The vendored 100DOH package imports cleanly. This fork uses
    torchvision.ops.nms instead of a compiled CUDA extension, so import alone
    doesn't require a build step."""
    sys.path.insert(0, str(HANDOBDET_ROOT))
    try:
        from handobdet.hand_object_detector import HandObjectDetector

        assert HandObjectDetector is not None
    finally:
        sys.path.remove(str(HANDOBDET_ROOT))


@requires_handobdet
@pytest.mark.slow
def test_100doh_single_frame_inference():
    """The 100DOH Faster R-CNN (ResNet-101) checkpoint loads and runs one
    forward pass on a synthetic frame. Heaviest check here (loads a 378MB
    checkpoint) - marked slow, run explicitly with `pytest -m slow` or a plain
    full-suite run."""
    sys.path.insert(0, str(HANDOBDET_ROOT))
    try:
        from handobdet.hand_object_detector import HandObjectDetector

        t0 = time.time()
        detector = HandObjectDetector(input_format="BGR", tresh_obj=0.5, thresh_hands=0.5)
        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        result = detector.detect(frame)
        elapsed = time.time() - t0

        # A random-noise frame legitimately clears no confidence threshold, so
        # hand_dets/obj_dets are None on "no detection" — that's correct
        # behavior, not a failure. The check here is that the checkpoint loads
        # and the forward pass completes without raising.
        assert isinstance(result, tuple) and len(result) == 2
        hand_dets, obj_dets = result
        assert hand_dets is None or (hand_dets.ndim == 2 and hand_dets.shape[-1] == 10)
        assert obj_dets is None or (obj_dets.ndim == 2 and obj_dets.shape[-1] == 10)
        print(f"[LEVEL0] 100DOH single-frame inference on device={detector.device} took {elapsed:.2f}s")
    finally:
        sys.path.remove(str(HANDOBDET_ROOT))


@pytest.mark.slow
def test_frontend_builds():
    """The Vite/React/Tailwind frontend still produces a production build.
    Skipped when npm or frontend/node_modules aren't available."""
    frontend_dir = REPO_ROOT / "frontend"
    if shutil.which("npm") is None or not (frontend_dir / "node_modules").is_dir():
        pytest.skip("npm or frontend/node_modules not available in this environment")

    result = subprocess.run(
        ["npm", "run", "build"],
        cwd=frontend_dir,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (result.stdout[-4000:] + result.stderr[-4000:])
    assert (frontend_dir / "dist" / "index.html").is_file()
