"""
Phase H tests — Analyze-tab rework: an explicit per-job detector-backend
selection (rather than always inheriting whatever's active in Settings),
re-running an already-uploaded video/image against its retained original
file, and upgrading single-image analysis to the same multi-backend
open-vocabulary system the offline video pipeline already uses.
"""
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from backend.video_analysis.config import load_config
from backend.services.adapters.object_detector import RawDetection
import backend.services.adapters.open_vocab_detector as ovd


class _FakeDetector:
    def __init__(self, detections):
        self._detections = detections
        self.calls = 0

    def detect(self, frame, prompts, confidence=None):
        self.calls += 1
        return self._detections


# ── open_vocab_detector.get_detectors_with_keys() ────────────────────────────

@pytest.mark.smoke
def test_get_detectors_with_keys_explicit_list_preserves_order(monkeypatch):
    monkeypatch.setattr(ovd, "_get_backend_instance", lambda key: f"instance:{key}")
    result = ovd.get_detectors_with_keys(["grounding_dino", "yolo_world"])
    assert result == [("grounding_dino", "instance:grounding_dino"), ("yolo_world", "instance:yolo_world")]


@pytest.mark.smoke
def test_get_detectors_with_keys_drops_unknown_and_lowercases(monkeypatch):
    monkeypatch.setattr(ovd, "_get_backend_instance", lambda key: f"instance:{key}")
    result = ovd.get_detectors_with_keys(["YOLO_WORLD", "not_a_real_backend", "yoloe"])
    assert [k for k, _ in result] == ["yolo_world", "yoloe"]


@pytest.mark.smoke
def test_get_detectors_with_keys_skips_a_broken_backend_without_dropping_others(monkeypatch):
    def _instance(key):
        if key == "yoloe":
            raise RuntimeError("model failed to load")
        return f"instance:{key}"
    monkeypatch.setattr(ovd, "_get_backend_instance", _instance)
    result = ovd.get_detectors_with_keys(["yolo_world", "yoloe", "grounding_dino"])
    assert [k for k, _ in result] == ["yolo_world", "grounding_dino"]


@pytest.mark.smoke
def test_get_detectors_with_keys_empty_or_none_returns_empty():
    assert ovd.get_detectors_with_keys(None) == []
    assert ovd.get_detectors_with_keys([]) == []


# ── pipeline.py: per-job detector_backends override ──────────────────────────

def _write_synthetic_video(path: Path, frames: int = 10):
    import cv2
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(path), fourcc, 10.0, (320, 240))
    for _ in range(frames):
        vw.write(np.zeros((240, 320, 3), dtype=np.uint8) + 40)
    vw.release()


@pytest.mark.smoke
def test_pipeline_explicit_detector_backends_overrides_global_active_set(monkeypatch):
    """A per-job override must be used INSTEAD of get_active_detectors_with_keys()
    — the global backend never even gets called — proving Settings' toggles
    don't clobber an explicit per-job selection."""
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis import pipeline as pipeline_mod

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.object_detector.enabled = True
    cfg.object_detector.interval_seconds = 0.0

    global_detector = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="hammer")])
    override_detector = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])

    monkeypatch.setattr(pipeline_mod, "get_active_detectors_with_keys", lambda: [("yolo_world", global_detector)])
    monkeypatch.setattr(
        pipeline_mod, "get_detectors_with_keys",
        lambda keys: [("yoloe", override_detector)] if keys == ["yoloe"] else [],
    )

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "clip.mp4"
        _write_synthetic_video(video_path)
        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="phase-h-test", video_input_path=video_path, analysis_dir=analysis_dir,
            detector_backends=["yoloe"],
        )
        pipeline.run()

        assert override_detector.calls > 0
        assert global_detector.calls == 0

        with open(analysis_dir / "data" / "object_detections.json") as f:
            dets = json.load(f)
        assert dets and all(d["class_label"] == "wrench" for d in dets)
        with open(analysis_dir / "data" / "detector_backends.json") as f:
            backends = json.load(f)
        assert [b["key"] for b in backends] == ["yoloe"]
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.mark.smoke
def test_pipeline_none_detector_backends_preserves_global_behavior(monkeypatch):
    """detector_backends=None (every caller before Phase H) must keep
    reading the global active-backends snapshot, unchanged."""
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis import pipeline as pipeline_mod

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.object_detector.enabled = True
    cfg.object_detector.interval_seconds = 0.0

    global_detector = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="hammer")])
    monkeypatch.setattr(pipeline_mod, "get_active_detectors_with_keys", lambda: [("yolo_world", global_detector)])

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "clip.mp4"
        _write_synthetic_video(video_path)
        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="phase-h-default", video_input_path=video_path, analysis_dir=analysis_dir,
        )
        assert pipeline.detector_backends is None
        pipeline.run()
        assert global_detector.calls > 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── service.py: resubmit_job() ────────────────────────────────────────────────

@pytest.mark.smoke
def test_resubmit_job_reuses_original_and_records_provenance(tmp_path, monkeypatch):
    from backend.video_analysis.service import VideoAnalysisService

    cfg = load_config()
    cfg.output.root = str(tmp_path)
    service = VideoAnalysisService(config=cfg)
    monkeypatch.setattr(service.executor, "submit", lambda fn, *args: None)

    source_id = service.submit_job("clip.mp4", b"fake-video-bytes")
    assert (tmp_path / source_id / "input" / "original.mp4").read_bytes() == b"fake-video-bytes"

    new_id = service.resubmit_job(source_id, backend_keys=["grounding_dino"])
    assert new_id != source_id

    new_input = tmp_path / new_id / "input" / "original.mp4"
    assert new_input.is_file()
    assert new_input.read_bytes() == b"fake-video-bytes"

    new_meta = service.job_store.get_meta(new_id)
    assert new_meta["source_analysis_id"] == source_id
    assert new_meta["detector_backends"] == ["grounding_dino"]
    assert new_meta["source_filename"] == "clip.mp4"

    # The source job's own meta/files are never touched by the re-run.
    source_meta = service.job_store.get_meta(source_id)
    assert "source_analysis_id" not in source_meta
    assert (tmp_path / source_id / "input" / "original.mp4").is_file()


@pytest.mark.smoke
def test_resubmit_job_raises_when_source_has_no_original(tmp_path):
    from backend.video_analysis.service import VideoAnalysisService

    cfg = load_config()
    cfg.output.root = str(tmp_path)
    service = VideoAnalysisService(config=cfg)

    with pytest.raises(FileNotFoundError):
        service.resubmit_job("does-not-exist")


# ── router.py: video /rerun ───────────────────────────────────────────────────

@pytest.mark.smoke
def test_video_rerun_endpoint_delegates_to_resubmit_job(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id} if analysis_id == "src-job" else None

    calls = {}

    class _FakeService:
        job_store = _FakeJobStore()

        def resubmit_job(self, source_analysis_id, backend_keys=None, enabled_stages=None, detector_confidence=None):
            calls["args"] = (source_analysis_id, backend_keys, enabled_stages)
            return "new-job-id"

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)

    r = client.post("/api/video-analysis/src-job/rerun", json={"backends": ["yolo_world"]})
    assert r.status_code == 201
    body = r.json()
    assert body["analysis_id"] == "new-job-id"
    assert body["source_analysis_id"] == "src-job"
    # enabled_stages defaults to "run everything" — omitting this (as a
    # bare {"backends": [...]} rerun request does) must NOT silently fall
    # back to the pipeline's own config default (object_detector: off),
    # which would make every backend selection look like it found nothing.
    assert calls["args"] == ("src-job", ["yolo_world"], {"pose": True, "hand_object": True, "object_detector": True})


@pytest.mark.smoke
def test_video_rerun_endpoint_inherits_source_jobs_own_enabled_stages(monkeypatch):
    """When the source job recorded its own enabled_stages (every real
    upload does), an omitted enabled_stages on the rerun request inherits
    THAT — not the blanket all-true default — so a job that deliberately
    ran with a stage off stays off on re-run unless the caller overrides it."""
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id, "enabled_stages": {"pose": True, "hand_object": False, "object_detector": True}}

    calls = {}

    class _FakeService:
        job_store = _FakeJobStore()

        def resubmit_job(self, source_analysis_id, backend_keys=None, enabled_stages=None, detector_confidence=None):
            calls["enabled_stages"] = enabled_stages
            return "new-job-id"

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/src-job/rerun", json={"backends": ["yolo_world"]})
    assert r.status_code == 201
    assert calls["enabled_stages"] == {"pose": True, "hand_object": False, "object_detector": True}


@pytest.mark.smoke
def test_video_rerun_endpoint_404_for_unknown_job(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return None

    class _FakeService:
        job_store = _FakeJobStore()

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/nope/rerun", json={})
    assert r.status_code == 404


@pytest.mark.smoke
def test_video_rerun_endpoint_404_when_original_file_gone(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    class _FakeJobStore:
        def get_meta(self, analysis_id):
            return {"analysis_id": analysis_id}

    class _FakeService:
        job_store = _FakeJobStore()

        def resubmit_job(self, *a, **k):
            raise FileNotFoundError()

    monkeypatch.setattr(router_mod, "get_analysis_service", lambda: _FakeService())
    client = TestClient(app)
    r = client.post("/api/video-analysis/src-job/rerun", json={})
    assert r.status_code == 404


@pytest.mark.smoke
def test_video_rerun_endpoint_rejects_non_list_backends(monkeypatch):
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
    r = client.post("/api/video-analysis/src-job/rerun", json={"backends": "yolo_world"})
    assert r.status_code == 400


# ── router.py: image /rerun ────────────────────────────────────────────────────

@pytest.mark.smoke
def test_image_rerun_endpoint_reruns_against_stored_original(monkeypatch, tmp_path):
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

    saved = {}

    def _fake_save_result(source_filename, content, ext, result, source_analysis_id=None, detector_backends=None,
                          detector_confidence=None):
        saved["source_filename"] = source_filename
        saved["source_analysis_id"] = source_analysis_id
        saved["detector_backends"] = detector_backends
        return "new-img-id"

    monkeypatch.setattr(router_mod.image_analysis_store, "save_result", _fake_save_result)

    def _fake_analyze_image(frame, stages, detector_backends=None, detector_confidence=None):
        assert stages == {"pose": True, "hand_object": True, "object_detector": True}
        assert detector_backends == ["yoloe"]
        return {"annotated_image_b64": None, "pose_detections": [], "hand_object_detections": [], "object_detections": []}

    monkeypatch.setattr(router_mod, "analyze_image", _fake_analyze_image)

    client = TestClient(app)
    r = client.post("/api/video-analysis/images/src-img/rerun", json={"backends": ["yoloe"]})
    assert r.status_code == 200
    body = r.json()
    assert body["analysis_id"] == "new-img-id"
    assert body["source_analysis_id"] == "src-img"
    assert saved["source_filename"] == "orig.png"
    assert saved["source_analysis_id"] == "src-img"
    assert saved["detector_backends"] == ["yoloe"]


@pytest.mark.smoke
def test_image_rerun_endpoint_404_when_no_original(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    import backend.video_analysis.router as router_mod

    monkeypatch.setattr(router_mod.image_analysis_store, "get_original_path", lambda aid: None)
    client = TestClient(app)
    r = client.post("/api/video-analysis/images/nope/rerun", json={})
    assert r.status_code == 404


# ── image_analysis.py: multi-backend tagging ──────────────────────────────────

@pytest.mark.smoke
def test_analyze_image_object_detector_tags_detections_by_backend(monkeypatch):
    import backend.video_analysis.image_analysis as ia

    yw = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(ia, "get_active_detectors_with_keys", lambda: [("yolo_world", yw)])
    monkeypatch.setattr(ia, "get_object_naming_enabled", lambda: False)

    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    result = ia.analyze_image(frame, {"object_detector": True})
    assert len(result["object_detections"]) == 1
    assert result["object_detections"][0]["detected_by"] == ["yolo_world"]
    assert result["object_detections"][0]["class_label"] == "wrench"


@pytest.mark.smoke
def test_analyze_image_explicit_backend_override_bypasses_global_active_set(monkeypatch):
    import backend.video_analysis.image_analysis as ia

    global_det = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="hammer")])
    override_det = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="wrench")])
    monkeypatch.setattr(ia, "get_active_detectors_with_keys", lambda: [("yolo_world", global_det)])
    monkeypatch.setattr(ia, "get_detectors_with_keys", lambda keys: [("yoloe", override_det)] if keys else [])
    monkeypatch.setattr(ia, "get_object_naming_enabled", lambda: False)

    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    result = ia.analyze_image(frame, {"object_detector": True}, detector_backends=["yoloe"])
    assert global_det.calls == 0
    assert override_det.calls == 1
    assert result["object_detections"][0]["class_label"] == "wrench"
    assert result["object_detections"][0]["detected_by"] == ["yoloe"]


@pytest.mark.smoke
def test_analyze_image_no_active_backends_yields_no_object_detections(monkeypatch):
    import backend.video_analysis.image_analysis as ia

    monkeypatch.setattr(ia, "get_active_detectors_with_keys", lambda: [])
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    result = ia.analyze_image(frame, {"object_detector": True})
    assert result["object_detections"] == []
