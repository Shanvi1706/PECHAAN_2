"""
Phase J tests — per-job object-detector confidence override. Real footage
often needs a confidence well below the global default to find anything
with these zero-shot backends (confirmed empirically this session:
Grounding DINO found real objects at 0.33-0.4, YOLO-World needed ~0.05 on
the same image) — this lets a specific upload/re-run/image test lower it
without touching global Settings, mirroring the existing per-job
detector_backends override exactly.
"""
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from backend.video_analysis.config import load_config
from backend.services.adapters.object_detector import RawDetection


class _ConfidenceRecordingDetector:
    def __init__(self, detections):
        self._detections = detections
        self.calls = []

    def detect(self, frame, prompts, confidence=None):
        self.calls.append(confidence)
        return self._detections


def _write_synthetic_video(path: Path, frames: int = 10):
    import cv2
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(path), fourcc, 10.0, (320, 240))
    for _ in range(frames):
        vw.write(np.zeros((240, 320, 3), dtype=np.uint8) + 40)
    vw.release()


# ── pipeline.py: per-job detector_confidence override ────────────────────────

@pytest.mark.smoke
def test_pipeline_explicit_confidence_overrides_global_default(monkeypatch):
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis import pipeline as pipeline_mod

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.object_detector.enabled = True
    cfg.object_detector.interval_seconds = 0.0

    detector = _ConfidenceRecordingDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(pipeline_mod, "get_active_detectors_with_keys", lambda: [("yolo_world", detector)])
    monkeypatch.setattr(pipeline_mod, "get_object_detector_confidence", lambda: 0.4)

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "clip.mp4"
        _write_synthetic_video(video_path)
        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="phase-j-test", video_input_path=video_path, analysis_dir=analysis_dir,
            detector_confidence=0.05,
        )
        pipeline.run()

        assert detector.calls
        assert all(c == 0.05 for c in detector.calls)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.mark.smoke
def test_pipeline_none_confidence_uses_global_default(monkeypatch):
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis import pipeline as pipeline_mod

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.object_detector.enabled = True
    cfg.object_detector.interval_seconds = 0.0

    detector = _ConfidenceRecordingDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(pipeline_mod, "get_active_detectors_with_keys", lambda: [("yolo_world", detector)])
    monkeypatch.setattr(pipeline_mod, "get_object_detector_confidence", lambda: 0.4)

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "clip.mp4"
        _write_synthetic_video(video_path)
        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="phase-j-default", video_input_path=video_path, analysis_dir=analysis_dir,
        )
        assert pipeline.detector_confidence is None
        pipeline.run()

        assert detector.calls
        assert all(c == 0.4 for c in detector.calls)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── image_analysis.py: per-call detector_confidence override ─────────────────

@pytest.mark.smoke
def test_analyze_image_explicit_confidence_overrides_global_default(monkeypatch):
    import backend.video_analysis.image_analysis as ia

    detector = _ConfidenceRecordingDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(ia, "get_active_detectors_with_keys", lambda: [("yolo_world", detector)])
    monkeypatch.setattr(ia, "get_object_detector_confidence", lambda: 0.4)
    monkeypatch.setattr(ia, "get_object_naming_enabled", lambda: False)

    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    ia.analyze_image(frame, {"object_detector": True}, detector_confidence=0.05)
    assert detector.calls == [0.05]


@pytest.mark.smoke
def test_analyze_image_none_confidence_uses_global_default(monkeypatch):
    import backend.video_analysis.image_analysis as ia

    detector = _ConfidenceRecordingDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(ia, "get_active_detectors_with_keys", lambda: [("yolo_world", detector)])
    monkeypatch.setattr(ia, "get_object_detector_confidence", lambda: 0.4)
    monkeypatch.setattr(ia, "get_object_naming_enabled", lambda: False)

    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    ia.analyze_image(frame, {"object_detector": True})
    assert detector.calls == [0.4]


# ── router.py: confidence validation + threading ──────────────────────────────

@pytest.mark.smoke
def test_video_rerun_endpoint_threads_valid_confidence(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id}

    calls = {}

    class _FakeService:
        job_store = _FakeJobStore()

        def resubmit_job(self, source_analysis_id, backend_keys=None, enabled_stages=None, detector_confidence=None):
            calls["detector_confidence"] = detector_confidence
            return "new-job-id"

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/src-job/rerun", json={"confidence": 0.1})
    assert r.status_code == 201
    assert calls["detector_confidence"] == 0.1


@pytest.mark.smoke
def test_video_rerun_endpoint_rejects_out_of_range_confidence(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id}

    class _FakeService:
        job_store = _FakeJobStore()

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)

    r = client.post("/api/video-analysis/src-job/rerun", json={"confidence": 1.5})
    assert r.status_code == 400

    r2 = client.post("/api/video-analysis/src-job/rerun", json={"confidence": 0.0})
    assert r2.status_code == 400


@pytest.mark.smoke
def test_video_rerun_endpoint_rejects_non_numeric_confidence(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id}

    class _FakeService:
        job_store = _FakeJobStore()

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/src-job/rerun", json={"confidence": "not-a-number"})
    assert r.status_code == 400


@pytest.mark.smoke
def test_video_rerun_endpoint_omitted_confidence_is_none(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id}

    calls = {}

    class _FakeService:
        job_store = _FakeJobStore()

        def resubmit_job(self, source_analysis_id, backend_keys=None, enabled_stages=None, detector_confidence=None):
            calls["detector_confidence"] = detector_confidence
            return "new-job-id"

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/src-job/rerun", json={})
    assert r.status_code == 201
    assert calls["detector_confidence"] is None


@pytest.mark.smoke
def test_image_rerun_endpoint_threads_confidence(monkeypatch, tmp_path):
    import cv2
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    frame = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", frame)
    original_path = tmp_path / "original.png"
    original_path.write_bytes(buf.tobytes())

    monkeypatch.setattr(router_mod.image_analysis_store, "get_original_path", lambda aid: original_path)
    monkeypatch.setattr(router_mod.image_analysis_store, "get_result", lambda aid: {"source_filename": "orig.png"})
    monkeypatch.setattr(router_mod.image_analysis_store, "save_result", lambda *a, **k: "new-img-id")

    def _fake_analyze_image(frame, stages, detector_backends=None, detector_confidence=None):
        assert detector_confidence == 0.07
        return {"annotated_image_b64": None, "pose_detections": [], "hand_object_detections": [], "object_detections": []}

    monkeypatch.setattr(router_mod, "analyze_image", _fake_analyze_image)

    client = TestClient(app)
    r = client.post("/api/video-analysis/images/src-img/rerun", json={"confidence": 0.07})
    assert r.status_code == 200


@pytest.mark.smoke
def test_image_rerun_endpoint_rejects_out_of_range_confidence(monkeypatch, tmp_path):
    import cv2
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    frame = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", frame)
    original_path = tmp_path / "original.png"
    original_path.write_bytes(buf.tobytes())
    monkeypatch.setattr(router_mod.image_analysis_store, "get_original_path", lambda aid: original_path)

    client = TestClient(app)
    r = client.post("/api/video-analysis/images/src-img/rerun", json={"confidence": 3.0})
    assert r.status_code == 400
