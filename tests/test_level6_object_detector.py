"""
LEVEL 6 tests — industrial object detection.

See LEVEL6_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers object_detection_normalizer.py's class-remap/allowlist/association
logic, and (gated on the downloaded checkpoint being present) one real
ObjectDetectorAdapter call with a benchmark timing.
"""
from pathlib import Path

import numpy as np
import pytest

from backend.services.adapters.object_detector import RawDetection, is_available
from backend.services.object_detection_normalizer import associate, normalize

REPO_ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = REPO_ROOT / "models" / "object_detector" / "yolov8n.pt"

requires_object_detector = pytest.mark.skipif(
    not MODEL_PATH.is_file(),
    reason="models/object_detector/yolov8n.pt not present on this machine (gitignored, downloaded once)",
)

_TEST_CLASS_MAP = {"cell phone": "phone", "scissors": "hand_tool"}


@pytest.mark.smoke
def test_class_map_remaps_known_classes():
    dets = [RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="cell phone")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map=_TEST_CLASS_MAP)
    assert records[0].class_label == "phone"
    assert records[0].raw_class_name == "cell phone"


@pytest.mark.smoke
def test_unmapped_class_passes_through_unchanged():
    dets = [RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="giraffe")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map=_TEST_CLASS_MAP)
    assert records[0].class_label == "giraffe"


@pytest.mark.smoke
def test_allowlist_filters_out_non_matching_classes():
    dets = [
        RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="cell phone"),
        RawDetection(bbox=(0, 0, 10, 10), confidence=0.9, raw_class_name="giraffe"),
    ]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map=_TEST_CLASS_MAP, class_allowlist={"phone"})
    assert len(records) == 1
    assert records[0].class_label == "phone"


@pytest.mark.smoke
def test_associate_links_nearby_worker():
    dets = [RawDetection(bbox=(100, 100, 120, 120), confidence=0.9, raw_class_name="phone")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={})
    associate(records, worker_bboxes={7: (90, 90, 130, 130)}, hand_bboxes={}, max_distance=50)
    assert records[0].worker_track_id == 7


@pytest.mark.smoke
def test_associate_leaves_far_object_unassociated():
    dets = [RawDetection(bbox=(1000, 1000, 1020, 1020), confidence=0.9, raw_class_name="phone")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={})
    associate(records, worker_bboxes={7: (90, 90, 130, 130)}, hand_bboxes={}, max_distance=50)
    assert records[0].worker_track_id is None


@pytest.mark.smoke
def test_associate_links_nearby_hand():
    dets = [RawDetection(bbox=(100, 100, 120, 120), confidence=0.9, raw_class_name="phone")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={})
    associate(records, worker_bboxes={}, hand_bboxes={"1:L": (95, 95, 115, 115)}, max_distance=50)
    assert records[0].hand_id == "1:L"


@pytest.mark.smoke
def test_associate_picks_nearest_when_multiple_within_range():
    dets = [RawDetection(bbox=(100, 100, 120, 120), confidence=0.9, raw_class_name="phone")]
    records = normalize(dets, camera_id=1, timestamp=0.0, class_map={})
    associate(
        records,
        worker_bboxes={1: (80, 80, 100, 100), 2: (105, 105, 115, 115)},
        hand_bboxes={},
        max_distance=100,
    )
    assert records[0].worker_track_id == 2  # closer center


@requires_object_detector
@pytest.mark.slow
def test_object_detector_adapter_real_frame_smoke():
    """One real .detect() call on a live-camera-sized synthetic frame,
    through the full normalize() path — also where the benchmark timing
    (see LEVEL6_STATUS.md) was measured. Explicitly constructed with
    `model_path` (not the ObjectDetectorAdapter.get() singleton, which
    follows whatever OBJECT_DETECTOR_MODEL_PATH the app is currently
    configured with, e.g. a YOLO-World checkpoint) — this test is
    specifically exercising the plain, lightweight yolov8n.pt path."""
    import time

    from backend.services.adapters.object_detector import ObjectDetectorAdapter

    adapter = ObjectDetectorAdapter(model_path=str(MODEL_PATH))
    frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)

    t0 = time.time()
    raw = adapter.detect(frame)
    elapsed = time.time() - t0

    records = normalize(raw, camera_id=1, timestamp=0.0)
    assert isinstance(records, list)
    print(f"[LEVEL6] yolov8n full-frame (1280x720) inference took {elapsed:.3f}s")


WORLD_MODEL_PATH = REPO_ROOT / "models" / "object_detector" / "yolov8s-worldv2.pt"

requires_world_model = pytest.mark.skipif(
    not WORLD_MODEL_PATH.is_file(),
    reason="models/object_detector/yolov8s-worldv2.pt not present on this machine (gitignored, downloaded once)",
)


@requires_world_model
@pytest.mark.slow
def test_object_detector_adapter_loads_world_model_with_custom_vocab():
    """Open-vocabulary industrial-tool detection (no COCO class covers
    'screwdriver'/'wrench'/etc.) — a YOLO-World checkpoint is selected by
    filename ('world' in the path) and set_classes() is called with
    OBJECT_DETECTOR_VOCAB, so `.class_names` reports the custom vocabulary
    instead of the checkpoint's own pretrained COCO-ish labels, and a real
    .detect() call doesn't raise."""
    from backend.services.adapters.object_detector import ObjectDetectorAdapter
    from backend import config as cfg

    # Monkeypatch the vocab getter (rather than the persisted runtime
    # config) so this test doesn't read or mutate instance/runtime_config.json.
    custom_vocab = ["screwdriver", "angle grinder", "power drill"]
    orig = cfg.get_object_detector_vocab
    cfg.get_object_detector_vocab = lambda: custom_vocab
    try:
        adapter = ObjectDetectorAdapter(model_path=str(WORLD_MODEL_PATH))
    finally:
        cfg.get_object_detector_vocab = orig

    assert set(adapter.class_names.values()) == set(custom_vocab)

    frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    raw = adapter.detect(frame, confidence=0.05)
    assert isinstance(raw, list)
