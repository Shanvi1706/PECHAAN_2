"""
Phase 1 tests — multi-model open-vocabulary detection backend factory
(adapters/open_vocab_detector.py). Covers backend-selection dispatch and
the shared RawDetection contract that lets normalize_objects() stay
completely unaware of which of the three backends (YOLOE, YOLO-World,
Grounding DINO) produced a detection. Heavier per-adapter real-model
smoke tests live alongside each backend's own file/README notes and are
gated on their checkpoints/packages actually being present, mirroring
test_level6_object_detector.py's convention — these tests are fast/smoke
and never load a real model.
"""
import pytest

from backend import config as cfg
from backend.services.adapters.object_detector import RawDetection
from backend.services.object_detection_normalizer import normalize


@pytest.mark.smoke
def test_factory_dispatches_to_configured_backend(monkeypatch):
    """get_open_vocab_detector() must route to whichever backend
    config.get_open_vocab_detector_backend() currently reports — without
    constructing (and so without loading the model weights of) the other
    two, unselected backends. Patches each adapter's .get() classmethod
    to a sentinel so this stays a fast, model-free smoke test."""
    from backend.services.adapters import open_vocab_detector as ovd
    from backend.services.adapters.grounding_dino_adapter import GroundingDinoAdapter
    from backend.services.adapters.yolo_world_adapter import YoloWorldAdapter
    from backend.services.adapters.yoloe_adapter import YoloeAdapter

    sentinel_world, sentinel_yoloe, sentinel_dino = object(), object(), object()
    monkeypatch.setattr(YoloWorldAdapter, 'get', classmethod(lambda cls: sentinel_world))
    monkeypatch.setattr(YoloeAdapter, 'get', classmethod(lambda cls: sentinel_yoloe))
    monkeypatch.setattr(GroundingDinoAdapter, 'get', classmethod(lambda cls: sentinel_dino))

    monkeypatch.setattr(cfg, 'get_open_vocab_detector_backend', lambda: 'yolo_world')
    assert ovd.get_open_vocab_detector() is sentinel_world

    monkeypatch.setattr(cfg, 'get_open_vocab_detector_backend', lambda: 'yoloe')
    assert ovd.get_open_vocab_detector() is sentinel_yoloe

    monkeypatch.setattr(cfg, 'get_open_vocab_detector_backend', lambda: 'grounding_dino')
    assert ovd.get_open_vocab_detector() is sentinel_dino


@pytest.mark.smoke
def test_get_active_detectors_returns_every_active_backend_instance(monkeypatch):
    """Phase B: unlike get_open_vocab_detector() (always exactly one),
    get_active_detectors() returns one instance per backend currently
    listed in config.get_active_detector_backends(), in that order — the
    capability the Settings page's toggles act on (Phase C is what wires
    this into the actual live/offline detection cycles). Same
    sentinel-patched .get() classmethods as the single-backend factory
    test above, so this never loads a real model."""
    from backend.services.adapters import open_vocab_detector as ovd
    from backend.services.adapters.grounding_dino_adapter import GroundingDinoAdapter
    from backend.services.adapters.yolo_world_adapter import YoloWorldAdapter
    from backend.services.adapters.yoloe_adapter import YoloeAdapter

    sentinel_world, sentinel_yoloe, sentinel_dino = object(), object(), object()
    monkeypatch.setattr(YoloWorldAdapter, 'get', classmethod(lambda cls: sentinel_world))
    monkeypatch.setattr(YoloeAdapter, 'get', classmethod(lambda cls: sentinel_yoloe))
    monkeypatch.setattr(GroundingDinoAdapter, 'get', classmethod(lambda cls: sentinel_dino))

    monkeypatch.setattr(cfg, 'get_active_detector_backends', lambda: ['yolo_world'])
    assert ovd.get_active_detectors() == [sentinel_world]

    monkeypatch.setattr(cfg, 'get_active_detector_backends', lambda: ['yoloe', 'grounding_dino'])
    assert ovd.get_active_detectors() == [sentinel_yoloe, sentinel_dino]

    monkeypatch.setattr(cfg, 'get_active_detector_backends', lambda: ['yolo_world', 'yoloe', 'grounding_dino'])
    assert ovd.get_active_detectors() == [sentinel_world, sentinel_yoloe, sentinel_dino]


@pytest.mark.smoke
def test_detector_backend_info_covers_all_three_backends_with_real_benchmark_numbers():
    """The Settings 'Detection Models' section reads this dict directly —
    confirms all three backends are described and the speed figures match
    PHASE1_MULTIMODEL_DETECTION_STATUS.md's own reported numbers (quoted,
    not re-derived), so the UI never silently drifts from the one
    real measurement this project has."""
    from backend.services.adapters.open_vocab_detector import DETECTOR_BACKEND_INFO

    assert set(DETECTOR_BACKEND_INFO.keys()) == {'yolo_world', 'yoloe', 'grounding_dino'}
    for key, info in DETECTOR_BACKEND_INFO.items():
        assert info['name'] and info['description'] and info['license']
        assert isinstance(info['benchmark_ms'], (int, float)) and info['benchmark_ms'] > 0
    assert DETECTOR_BACKEND_INFO['yolo_world']['benchmark_ms'] == 85
    assert DETECTOR_BACKEND_INFO['yoloe']['benchmark_ms'] == 219
    assert DETECTOR_BACKEND_INFO['grounding_dino']['benchmark_ms'] == 2138


@pytest.mark.smoke
def test_get_active_live_detectors_excludes_grounding_dino(monkeypatch):
    """Phase C: Grounding DINO must never appear in the LIVE set, even
    when it's toggled active in Settings — it's ~25-30x slower than the
    other two and the live camera cycle is synchronous, so a multi-second
    call there would freeze that camera's whole pipeline (face/pose/
    annotation), not just object detection. get_active_detectors()
    (Phase B, unfiltered — used by the offline pipeline) still includes
    it; only the live-filtered variant excludes it."""
    from backend.services.adapters import open_vocab_detector as ovd
    from backend.services.adapters.grounding_dino_adapter import GroundingDinoAdapter
    from backend.services.adapters.yolo_world_adapter import YoloWorldAdapter
    from backend.services.adapters.yoloe_adapter import YoloeAdapter

    sentinel_world, sentinel_yoloe, sentinel_dino = object(), object(), object()
    monkeypatch.setattr(YoloWorldAdapter, 'get', classmethod(lambda cls: sentinel_world))
    monkeypatch.setattr(YoloeAdapter, 'get', classmethod(lambda cls: sentinel_yoloe))
    monkeypatch.setattr(GroundingDinoAdapter, 'get', classmethod(lambda cls: sentinel_dino))

    monkeypatch.setattr(cfg, 'get_active_detector_backends',
                         lambda: ['yolo_world', 'yoloe', 'grounding_dino'])

    assert ovd.get_active_detectors() == [sentinel_world, sentinel_yoloe, sentinel_dino]
    assert ovd.get_active_live_detectors() == [('yolo_world', sentinel_world), ('yoloe', sentinel_yoloe)]


@pytest.mark.smoke
def test_get_active_live_detectors_survives_one_backend_failing_to_load(monkeypatch):
    """One broken/uninstalled backend must not prevent the other active
    live-eligible backends from running."""
    from backend.services.adapters import open_vocab_detector as ovd
    from backend.services.adapters.yolo_world_adapter import YoloWorldAdapter
    from backend.services.adapters.yoloe_adapter import YoloeAdapter

    sentinel_world = object()
    monkeypatch.setattr(YoloWorldAdapter, 'get', classmethod(lambda cls: sentinel_world))

    def _broken_get(cls):
        raise RuntimeError("checkpoint missing")
    monkeypatch.setattr(YoloeAdapter, 'get', classmethod(_broken_get))

    monkeypatch.setattr(cfg, 'get_active_detector_backends', lambda: ['yolo_world', 'yoloe'])

    assert ovd.get_active_live_detectors() == [('yolo_world', sentinel_world)]


@pytest.mark.smoke
def test_open_vocab_detector_backend_getter_rejects_invalid_value():
    """Mirrors get_pose_engine()'s own convention: an invalid persisted
    value falls back to a safe default rather than propagating garbage
    into the factory's dispatch dict (which would KeyError)."""
    orig = dict(cfg._runtime)
    try:
        cfg.set_open_vocab_detector_backend('not_a_real_backend')
        assert cfg.get_open_vocab_detector_backend() != 'not_a_real_backend'
        assert cfg.get_open_vocab_detector_backend() in cfg.OPEN_VOCAB_DETECTOR_BACKENDS
    finally:
        cfg._runtime = orig
        cfg._save_runtime()


@pytest.mark.smoke
def test_raw_detection_shape_identical_across_backends():
    """All three OpenVocabDetector backends produce the SAME RawDetection
    dataclass imported from object_detector.py — none of them reimplement
    their own result type. This is the core Phase 1 design guarantee that
    lets normalize_objects()/associate_objects(), camera_service.py's
    live_object_detections, the /stream/status endpoint, and the
    frontend's "Detected Objects" panel stay completely unaware of which
    backend is active."""
    from backend.services.adapters.grounding_dino_adapter import RawDetection as DinoRawDetection
    from backend.services.adapters.yoloe_adapter import RawDetection as YoloeRawDetection

    assert YoloeRawDetection is RawDetection
    assert DinoRawDetection is RawDetection

    dets = [
        RawDetection(bbox=(10, 10, 50, 50), confidence=0.8, raw_class_name="wrench"),
        RawDetection(bbox=(60, 60, 90, 90), confidence=0.6, raw_class_name="screwdriver"),
    ]
    records = normalize(dets, camera_id=2, timestamp=123.0)
    assert [r.class_label for r in records] == ["wrench", "screwdriver"]
    assert all(r.camera_id == 2 and r.timestamp == 123.0 for r in records)

    d = records[0].to_dict()
    assert set(d.keys()) == {
        "class_label", "raw_class_name", "bbox", "confidence", "camera_id",
        "timestamp", "worker_track_id", "hand_id", "matched_name", "matched_confidence",
        "detected_by",
    }


@pytest.mark.smoke
def test_custom_detection_prompts_shared_and_backward_compatible():
    """CUSTOM_DETECTION_PROMPTS (Phase 1) is the shared vocabulary read by
    all three backends; get_object_detector_vocab()/set_object_detector_vocab()
    (pre-Phase-1 names) must keep working as thin aliases so nothing
    calling them directly breaks."""
    orig = dict(cfg._runtime)
    try:
        cfg.set_custom_detection_prompts(["wrench", "welding torch"])
        assert cfg.get_custom_detection_prompts() == ["wrench", "welding torch"]
        assert cfg.get_object_detector_vocab() == ["wrench", "welding torch"]

        cfg.set_object_detector_vocab(["forklift"])
        assert cfg.get_custom_detection_prompts() == ["forklift"]
    finally:
        cfg._runtime = orig
        cfg._save_runtime()
