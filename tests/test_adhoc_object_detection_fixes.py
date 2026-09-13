"""
Ad-hoc fixes (post-LEVEL 18) — three user-reported issues:

1. The object detector's 'person' class duplicated the app's own
   dedicated person-tracking (face + pose + ByteTrack) — normalize()
   gained an exclude_classes param, wired to {'person'} at every real
   call site.
2. The object detector's confidence threshold is now live-settable
   (config.get/set_object_detector_confidence()) — real, everyday
   objects (phone, bottle) often score lower than a person with the
   stock nano checkpoint, so a user whose footage shows nothing may
   just need this lowered, not a code fix.
3. Single-image "Test a Single Image" results are now persisted
   (image_analysis_store.py) instead of vanishing on page refresh, and
   listed in History.

Also covers video_analysis/config.py's ObjectDetectorConfig.model_path
now resolving to an absolute path (a relative "models/..." string
silently breaks object detection whenever the backend's CWD isn't the
repo root) and that a YAML override for it still works despite the
default now being a factory function, not a plain literal.
"""
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from backend.services.object_detection_normalizer import normalize, RawDetection


# ── 1. 'person' exclusion ────────────────────────────────────────────────────

@pytest.mark.smoke
def test_exclude_classes_drops_person():
    dets = [
        RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="person"),
        RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="cell phone"),
    ]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={"cell phone": "phone"}, exclude_classes={"person"})
    labels = [r.class_label for r in records]
    assert "person" not in labels
    assert "phone" in labels


@pytest.mark.smoke
def test_exclude_classes_none_preserves_existing_behavior():
    """Default (exclude_classes=None) must reproduce exactly today's
    behavior for any test/caller not passing it explicitly."""
    dets = [RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="person")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={})
    assert records[0].class_label == "person"


@pytest.mark.smoke
def test_camera_service_and_pipeline_call_sites_exclude_person():
    """Real call sites must actually pass exclude_classes={'person'} —
    a regression here would silently bring back the duplicate-box bug."""
    import inspect
    import backend.services.camera_service as cs
    import backend.video_analysis.pipeline as vap
    import backend.video_analysis.image_analysis as ia

    for mod in (cs, vap, ia):
        src = inspect.getsource(mod)
        assert "exclude_classes={'person'}" in src, f"{mod.__name__} no longer excludes 'person'"


# ── 2. Live-settable confidence threshold ───────────────────────────────────

@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    from backend import config as cfg
    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    cfg._runtime = {}
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


@pytest.mark.smoke
def test_object_detector_confidence_default_and_roundtrip():
    from backend import config as cfg

    assert cfg.get_object_detector_confidence() == cfg.OBJECT_DETECTOR_CONFIDENCE
    cfg.set_object_detector_confidence(0.15)
    assert cfg.get_object_detector_confidence() == pytest.approx(0.15)
    cfg.set_object_detector_confidence(5.0)  # clamped
    assert cfg.get_object_detector_confidence() == pytest.approx(0.95)


@pytest.mark.smoke
def test_object_detector_adapter_detect_accepts_confidence_override():
    """detect()'s confidence param must override self.confidence for
    that one call, without needing to reset/reload the adapter."""
    from backend.services.adapters.object_detector import ObjectDetectorAdapter

    calls = {}

    class _FakeModel:
        def predict(self, source, conf, verbose):
            calls['conf'] = conf
            class _R:
                boxes = None
            return [_R()]

    adapter = object.__new__(ObjectDetectorAdapter)
    adapter.confidence = 0.4
    adapter._model = _FakeModel()

    import numpy as np
    adapter.detect(np.zeros((10, 10, 3), dtype=np.uint8), confidence=0.1)
    assert calls['conf'] == 0.1

    adapter.detect(np.zeros((10, 10, 3), dtype=np.uint8))
    assert calls['conf'] == 0.4


@pytest.mark.smoke
def test_sampling_settings_endpoint_includes_confidence():
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app)
    r = client.post('/api/system/sampling-settings', json={'object_detector_confidence': 0.2})
    assert r.status_code == 200
    assert r.json()['object_detector_confidence'] == pytest.approx(0.2)


# ── video_analysis/config.py: absolute model_path + YAML override still works ─

@pytest.mark.smoke
def test_object_detector_model_path_is_absolute_by_default():
    from backend.video_analysis.config import load_config

    cfg = load_config()
    assert Path(cfg.object_detector.model_path).is_absolute()


@pytest.mark.smoke
def test_object_detector_yaml_override_still_applies():
    """A relative default silently breaking whenever CWD != repo root was
    the actual reported bug candidate — this proves an explicit YAML
    override for model_path is still honored despite the default now
    coming from a factory function, not a plain literal (the merge
    filter switched from hasattr() to __dataclass_fields__ for exactly
    this reason)."""
    from backend.video_analysis.config import load_config, ObjectDetectorConfig

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        yaml_path = tmp_dir / "video_analysis.yaml"
        yaml_path.write_text("object_detector:\n  model_path: /custom/path/model.pt\n")
        cfg = load_config(str(yaml_path))
        assert cfg.object_detector.model_path == "/custom/path/model.pt"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── 3. Image-analysis persistence ───────────────────────────────────────────

@pytest.fixture
def isolated_image_store(monkeypatch, tmp_path):
    from backend.video_analysis import image_analysis_store as store
    monkeypatch.setattr(store, "STORAGE_ROOT", tmp_path / "image_analyses")
    return store


@pytest.mark.smoke
def test_save_and_list_image_result(isolated_image_store):
    store = isolated_image_store
    result = {
        "annotated_image_b64": None,
        "pose_detections": [{"track_id": 1, "confidence": 0.9}],
        "hand_object_detections": [],
        "object_detections": [{"class_label": "phone", "confidence": 0.5}],
    }
    analysis_id = store.save_result("test.jpg", b"fake-image-bytes", ".jpg", result)
    assert analysis_id

    items = store.list_results()
    assert len(items) == 1
    assert items[0]["analysis_id"] == analysis_id
    assert items[0]["source_filename"] == "test.jpg"
    assert items[0]["object_count"] == 1
    assert items[0]["person_count"] == 1


@pytest.mark.smoke
def test_get_and_delete_image_result(isolated_image_store):
    store = isolated_image_store
    result = {"annotated_image_b64": None, "pose_detections": [], "hand_object_detections": [], "object_detections": []}
    analysis_id = store.save_result("x.png", b"bytes", ".png", result)

    fetched = store.get_result(analysis_id)
    assert fetched is not None
    assert fetched["has_original"] is True

    assert store.get_result("does-not-exist") is None

    assert store.delete_result(analysis_id) is True
    assert store.get_result(analysis_id) is None
    assert store.delete_result(analysis_id) is False


@pytest.mark.smoke
def test_analyze_image_endpoint_persists_result(monkeypatch, tmp_path):
    import io
    import cv2
    import numpy as np
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.video_analysis import image_analysis_store as store

    monkeypatch.setattr(store, "STORAGE_ROOT", tmp_path / "image_analyses")

    client = TestClient(app)
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", frame)
    files = {"file": ("test.png", io.BytesIO(buf.tobytes()), "image/png")}
    r = client.post("/api/video-analysis/analyze-image", files=files, data={"enabled_stages": '{"pose": true}'})
    assert r.status_code == 200
    body = r.json()
    assert "analysis_id" in body

    r2 = client.get("/api/video-analysis/images")
    assert r2.status_code == 200
    assert any(item["analysis_id"] == body["analysis_id"] for item in r2.json())

    r3 = client.get(f"/api/video-analysis/images/{body['analysis_id']}")
    assert r3.status_code == 200

    r4 = client.get(f"/api/video-analysis/images/{body['analysis_id']}/original")
    assert r4.status_code == 200
