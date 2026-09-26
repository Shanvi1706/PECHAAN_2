"""
Phase D tests — running every active open-vocab backend through the
OFFLINE video-analysis pipeline, keeping results SEPARATE per model
(unlike Phase C's live-feed merge), one annotated video + one JSON file
per model, with backward-compatible legacy paths for the primary
(first-active) backend so a single-backend job is unchanged.
"""
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from backend.video_analysis.config import load_config
from backend.video_analysis.writer import ArtifactWriter
from backend.services.adapters.object_detector import RawDetection


class _FakeDetector:
    def __init__(self, detections):
        self._detections = detections
        self.calls = 0

    def detect(self, frame, prompts, confidence=None):
        self.calls += 1
        return self._detections


# ── writer.py: write_all()'s per-backend split ──────────────────────────────

def _minimal_write_all_args():
    return dict(
        summary={"analysis_id": "t"}, tracks=[], events=[],
    )


@pytest.mark.smoke
def test_write_all_single_backend_writes_only_legacy_files():
    """The common case (one active backend, or none set) must produce
    byte-for-byte the same output directory as before this phase — no
    suffixed duplicate for the primary backend."""
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        cfg = load_config()
        writer = ArtifactWriter(tmp_dir, cfg)
        writer.open_timeline()
        writer.write_all(
            **_minimal_write_all_args(),
            object_detections=[{"class_label": "wrench", "detected_by": ["yolo_world"]}],
            object_detections_by_backend={},  # no non-primary backends
        )
        assert (tmp_dir / "data" / "object_detections.json").is_file()
        assert not any(tmp_dir.glob("data/object_detections_*.json"))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.mark.smoke
def test_write_all_multi_backend_writes_suffixed_files_for_non_primary():
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        cfg = load_config()
        writer = ArtifactWriter(tmp_dir, cfg)
        writer.open_timeline()
        writer.write_all(
            **_minimal_write_all_args(),
            object_detections=[{"class_label": "wrench", "detected_by": ["yolo_world"]}],
            object_detections_by_backend={
                "yoloe": [{"class_label": "hammer", "detected_by": ["yoloe"]}],
            },
        )
        assert (tmp_dir / "data" / "object_detections.json").is_file()
        with open(tmp_dir / "data" / "object_detections.json") as f:
            primary = json.load(f)
        assert primary == [{"class_label": "wrench", "detected_by": ["yolo_world"]}]

        yoloe_path = tmp_dir / "data" / "object_detections_yoloe.json"
        assert yoloe_path.is_file()
        with open(yoloe_path) as f:
            yoloe = json.load(f)
        assert yoloe == [{"class_label": "hammer", "detected_by": ["yoloe"]}]
        assert primary != yoloe  # genuinely different content, not duplicated
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@pytest.mark.smoke
def test_write_detector_backends_json():
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        cfg = load_config()
        writer = ArtifactWriter(tmp_dir, cfg)
        backends = [
            {"key": "yolo_world", "name": "YOLO-World", "primary": True},
            {"key": "yoloe", "name": "YOLOE", "primary": False},
        ]
        writer.write_detector_backends(backends)
        path = tmp_dir / "data" / "detector_backends.json"
        assert path.is_file()
        with open(path) as f:
            assert json.load(f) == backends
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── pipeline.py: real end-to-end run with 2 mocked backends ─────────────────

@pytest.mark.smoke
def test_pipeline_e2e_with_two_active_backends_produces_separate_outputs(monkeypatch):
    """Real pipeline.run() (synthetic video, same generation approach as
    test_pipeline_e2e in test_video_analysis.py), with two mocked active
    backends returning genuinely DIFFERENT detections. Confirms: both are
    called every cycle, two distinct objects videos exist (legacy +
    suffixed), detector_backends.json records both, and the two backends'
    JSON detection lists are NOT the same (proving separate buckets, not
    duplicated output)."""
    import cv2
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis import pipeline as pipeline_mod

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.object_detector.enabled = True
    cfg.object_detector.interval_seconds = 0.0

    yw = _FakeDetector([RawDetection(bbox=(10, 10, 50, 50), confidence=0.9, raw_class_name="wrench")])
    ye = _FakeDetector([RawDetection(bbox=(100, 100, 140, 140), confidence=0.9, raw_class_name="hammer")])
    monkeypatch.setattr(
        pipeline_mod, "get_active_detectors_with_keys",
        lambda: [("yolo_world", yw), ("yoloe", ye)],
    )

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "clip.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        vw = cv2.VideoWriter(str(video_path), fourcc, 10.0, (320, 240))
        for _ in range(10):
            vw.write(np.zeros((240, 320, 3), dtype=np.uint8) + 40)
        vw.release()

        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()
        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="phase-d-test", video_input_path=video_path, analysis_dir=analysis_dir,
        )
        pipeline.run()

        assert yw.calls > 0 and ye.calls > 0

        backends_path = analysis_dir / "data" / "detector_backends.json"
        assert backends_path.is_file()
        with open(backends_path) as f:
            backends = json.load(f)
        assert {b["key"] for b in backends} == {"yolo_world", "yoloe"}
        assert next(b for b in backends if b["key"] == "yolo_world")["primary"] is True
        assert next(b for b in backends if b["key"] == "yoloe")["primary"] is False

        assert (analysis_dir / "output" / "objects.mp4").is_file()          # legacy = primary (yolo_world)
        assert (analysis_dir / "output" / "objects_yoloe.mp4").is_file()    # suffixed

        with open(analysis_dir / "data" / "object_detections.json") as f:
            primary_dets = json.load(f)
        with open(analysis_dir / "data" / "object_detections_yoloe.json") as f:
            yoloe_dets = json.load(f)
        assert all(d["class_label"] == "wrench" for d in primary_dets)
        assert all(d["class_label"] == "hammer" for d in yoloe_dets)
        assert primary_dets != yoloe_dets
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── router.py: ?backend= param ───────────────────────────────────────────────

@pytest.mark.smoke
def test_router_backend_param_roundtrip_and_404():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.video_analysis import router as va_router

    client = TestClient(app)

    # No such analysis at all -> 404 regardless of backend param.
    r = client.get("/api/video-analysis/does-not-exist/video?kind=objects&backend=yoloe")
    assert r.status_code == 404

    r2 = client.get("/api/video-analysis/does-not-exist/object-detections?backend=yoloe")
    assert r2.status_code == 404

    # A real job directory that ran only yolo_world -> requesting yoloe 404s
    # with a clear "didn't run this backend" reason, not a generic 404.
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        class _FakeJobStore:
            def get_analysis_dir(self, analysis_id):
                return tmp_dir

        class _FakeService:
            job_store = _FakeJobStore()

        import backend.video_analysis.router as router_mod
        monkeypatch_target = router_mod.get_analysis_service
        router_mod.get_analysis_service = lambda: _FakeService()
        try:
            data_dir = tmp_dir / "data"
            data_dir.mkdir(parents=True)
            with open(data_dir / "detector_backends.json", "w") as f:
                json.dump([{"key": "yolo_world", "name": "YOLO-World", "primary": True}], f)
            with open(data_dir / "object_detections.json", "w") as f:
                json.dump([{"class_label": "wrench"}], f)

            r3 = client.get("/api/video-analysis/real-job/object-detections")
            assert r3.status_code == 200
            assert r3.json()["items"] == [{"class_label": "wrench"}]

            r4 = client.get("/api/video-analysis/real-job/object-detections?backend=yoloe")
            assert r4.status_code == 404
            assert "yoloe" in r4.json()["detail"]
        finally:
            router_mod.get_analysis_service = monkeypatch_target
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
