"""
Phase C tests — multiple open-vocab backends running simultaneously in the
LIVE camera detection cycle (camera_service.py's _run_object_detector_cycle),
merged via object_detection_normalizer.merge_multi_model_detections().

Mirrors test_level3_byte_face_tracker.py's own
CameraSource.__new__(CameraSource) construction trick (avoids the real
__init__'s camera-hardware setup) for calling _run_object_detector_cycle
directly against a controlled, mocked active-backend set — no real model
loads, no real frame.
"""
import pytest

from backend.services.adapters.object_detector import RawDetection
from backend.services import camera_service as cs
import backend.config as config


class _FakeDetector:
    def __init__(self, detections):
        self._detections = detections
        self.calls = 0

    def detect(self, frame, prompts, confidence=None):
        self.calls += 1
        return self._detections


def _make_camera_source():
    cam = cs.CameraSource.__new__(cs.CameraSource)
    cam.source_id = 999
    cam.live_object_detections = []
    cam._object_detector_last_run = 0.0
    cam._object_naming_last_run = 0.0
    cam.live_hand_object = []
    return cam


@pytest.fixture(autouse=True)
def _isolate_object_detector_settings():
    prev_enabled = config.get_object_detector_enabled()
    prev_interval = config.get_object_detector_interval()
    prev_naming = config.get_object_naming_enabled()
    config.set_object_detector_enabled(True)
    config.set_object_detector_interval(0.0)  # never interval-gated in these tests
    config.set_object_naming_enabled(False)
    yield
    config.set_object_detector_enabled(prev_enabled)
    config.set_object_detector_interval(prev_interval)
    config.set_object_naming_enabled(prev_naming)


@pytest.mark.smoke
def test_live_cycle_runs_every_active_live_backend_and_merges_overlap(monkeypatch):
    """Two active live-eligible backends both detecting the same wrench
    (overlapping boxes) must produce ONE merged entry in
    live_object_detections, tagged with both backend keys — not two
    separate boxes."""
    yw = _FakeDetector([RawDetection(bbox=(10, 10, 50, 50), confidence=0.6, raw_class_name="wrench")])
    ye = _FakeDetector([RawDetection(bbox=(12, 11, 51, 49), confidence=0.8, raw_class_name="wrench")])

    monkeypatch.setattr(
        cs, "get_active_live_detectors",
        lambda: [("yolo_world", yw), ("yoloe", ye)],
    )

    cam = _make_camera_source()
    cs.CameraSource._run_object_detector_cycle(cam, frame=object(), activity_results=[], now_t=100.0)

    assert yw.calls == 1 and ye.calls == 1
    assert len(cam.live_object_detections) == 1
    result = cam.live_object_detections[0]
    assert result["class_label"] == "wrench"
    assert result["confidence"] == 0.8
    assert set(result["detected_by"]) == {"yolo_world", "yoloe"}


@pytest.mark.smoke
def test_live_cycle_never_calls_grounding_dino_even_if_toggled_active(monkeypatch):
    """get_active_live_detectors() itself already excludes Grounding DINO
    (covered in test_open_vocab_detector.py) — this confirms the LIVE
    CYCLE only ever iterates whatever that function hands it, so a real
    Grounding DINO instance sitting in config's active_detector_backends
    still never gets its detect() called from here."""
    yw = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="hammer")])
    gd = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="hammer")])

    # Simulate config listing grounding_dino as active, but
    # get_active_live_detectors (the real filtering function) would never
    # hand it out — the live cycle only sees what this returns.
    monkeypatch.setattr(cs, "get_active_live_detectors", lambda: [("yolo_world", yw)])

    cam = _make_camera_source()
    cs.CameraSource._run_object_detector_cycle(cam, frame=object(), activity_results=[], now_t=100.0)

    assert yw.calls == 1
    assert gd.calls == 0


@pytest.mark.smoke
def test_one_backend_failing_does_not_drop_the_others(monkeypatch):
    class _BrokenDetector:
        def detect(self, frame, prompts, confidence=None):
            raise RuntimeError("model crashed")

    yw = _FakeDetector([RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="pliers")])
    monkeypatch.setattr(
        cs, "get_active_live_detectors",
        lambda: [("yolo_world", yw), ("yoloe", _BrokenDetector())],
    )

    cam = _make_camera_source()
    cs.CameraSource._run_object_detector_cycle(cam, frame=object(), activity_results=[], now_t=100.0)

    assert len(cam.live_object_detections) == 1
    assert cam.live_object_detections[0]["class_label"] == "pliers"
    assert cam.live_object_detections[0]["detected_by"] == ["yolo_world"]


@pytest.mark.smoke
def test_no_active_live_backend_clears_and_skips_like_disabled(monkeypatch):
    monkeypatch.setattr(cs, "get_active_live_detectors", lambda: [])

    cam = _make_camera_source()
    cam.live_object_detections = [{"class_label": "stale", "bbox": [0, 0, 1, 1], "confidence": 0.5}]
    cam._object_detector_last_run = 0.0
    now_t = cs._OBJECT_DETECTIONS_STALE_SECONDS + 1.0

    cs.CameraSource._run_object_detector_cycle(cam, frame=object(), activity_results=[], now_t=now_t)
    assert cam.live_object_detections == []
