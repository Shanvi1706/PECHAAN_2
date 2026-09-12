"""
LEVEL 4 tests — 100DOH normalization + pipeline wiring.

See LEVEL4_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers: the N/S/O/P/F and L/R label mappings match the vendored source,
normalize()'s no-hands/no-object/linked-object/coordinate-translation
behavior, round-robin worker selection, and (gated on the vendored checkout
being present) one real adapter call through the full normalize() path.
"""
from pathlib import Path

import numpy as np
import pytest

from backend.services.adapters.hand_object_detector import HandObjectDetections
from backend.services.hand_object_normalizer import (
    CONTACT_STATE_LABELS,
    HAND_SIDE_LABELS,
    HandObjectRecord,
    normalize,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDOBDET_ROOT = REPO_ROOT / "hand_object_detector_pytorch"

requires_handobdet = pytest.mark.skipif(
    not HANDOBDET_ROOT.is_dir(),
    reason="hand_object_detector_pytorch/ is a vendored, git-ignored third-party checkout",
)


def _hand_row(x1=10, y1=10, x2=50, y2=90, score=0.9, contact_state=0, off_mag=0.0, off_dx=0.0, off_dy=0.0, side=0):
    return [x1, y1, x2, y2, score, contact_state, off_mag, off_dx, off_dy, side]


@requires_handobdet
def test_contact_state_and_side_labels_match_vendored_mapping():
    """Guards against silent drift if the vendored viz module's mapping is
    ever changed without updating our ported copy."""
    import sys

    sys.path.insert(0, str(HANDOBDET_ROOT))
    from handobdet.lib.model.utils.viz_hand_obj import side_map3, state_map2

    assert CONTACT_STATE_LABELS == state_map2
    assert HAND_SIDE_LABELS == side_map3


@pytest.mark.smoke
def test_normalize_no_hands_returns_empty():
    dets = HandObjectDetections(hands=None, objects=None, device="cpu")
    assert normalize(dets, worker_track_id=1, crop_origin=(0, 0), camera_id=1, timestamp=0.0) == []


@pytest.mark.smoke
def test_normalize_hand_without_object():
    hands = np.array([_hand_row(contact_state=0, side=1)], dtype=np.float32)
    dets = HandObjectDetections(hands=hands, objects=None, device="cpu")
    records = normalize(dets, worker_track_id=7, crop_origin=(0, 0), camera_id=2, timestamp=1.5)

    assert len(records) == 1
    r = records[0]
    assert isinstance(r, HandObjectRecord)
    assert r.hand_id_local == 0
    assert r.side == "R"
    assert r.contact_state == "N"
    assert r.object_bbox is None
    assert r.object_confidence is None
    assert r.worker_track_id == 7
    assert r.camera_id == 2
    assert r.timestamp == 1.5
    assert r.bbox == (10.0, 10.0, 50.0, 90.0)
    # to_dict() must be JSON-serializable (no numpy scalars leaking through).
    d = r.to_dict()
    assert d["side"] == "R" and d["contact_state"] == "N"


@requires_handobdet
@pytest.mark.smoke
def test_normalize_hand_linked_to_object():
    """A hand with contact_state=P (portable object, index 3) whose offset
    vector points at a nearby object must get that object's bbox attached —
    exercises the reused vendored filter_object() linking end to end."""
    # Hand centered at (30, 50); offset (mag=0.001, dx=1, dy=0) projects the
    # contact point to (30 + 0.001*10000*1, 50 + 0.001*10000*0) = (40, 50) —
    # right next to an object centered at (45, 50).
    hands = np.array(
        [_hand_row(x1=10, y1=10, x2=50, y2=90, contact_state=3, off_mag=0.001, off_dx=1.0, off_dy=0.0)],
        dtype=np.float32,
    )
    objects = np.array(
        [[40.0, 40.0, 50.0, 60.0, 0.8, 0, 0, 0, 0, 0], [500.0, 500.0, 520.0, 520.0, 0.7, 0, 0, 0, 0, 0]],
        dtype=np.float32,
    )
    dets = HandObjectDetections(hands=hands, objects=objects, device="cpu")
    records = normalize(dets, worker_track_id=1, crop_origin=(0, 0), camera_id=1, timestamp=0.0)

    assert len(records) == 1
    r = records[0]
    assert r.contact_state == "P"
    assert r.object_bbox == (40.0, 40.0, 50.0, 60.0)
    assert r.object_confidence == pytest.approx(0.8)


@pytest.mark.smoke
def test_normalize_translates_crop_coordinates_to_frame():
    hands = np.array([_hand_row(x1=0, y1=0, x2=20, y2=30)], dtype=np.float32)
    dets = HandObjectDetections(hands=hands, objects=None, device="cpu")
    records = normalize(dets, worker_track_id=1, crop_origin=(100, 200), camera_id=None, timestamp=0.0)

    assert records[0].bbox == (100.0, 200.0, 120.0, 230.0)
    assert records[0].camera_id is None


@pytest.mark.smoke
def test_round_robin_worker_selection():
    """Mirrors the cursor-advance logic used at both pipeline call sites —
    a small standalone harness, since the real cursor lives on CameraSource
    (live) / a local variable (offline), not in this module."""

    def pick_and_advance(cursor, items):
        chosen = items[cursor % len(items)]
        return chosen, cursor + 1

    workers = ["a", "b", "c"]
    cursor = 0
    picked = []
    for _ in range(5):
        chosen, cursor = pick_and_advance(cursor, workers)
        picked.append(chosen)

    assert picked == ["a", "b", "c", "a", "b"]


@requires_handobdet
@pytest.mark.slow
def test_hand_object_adapter_crop_smoke():
    """One real adapter call on a worker-crop-sized synthetic frame, through
    the full normalize() path — also where the crop-size benchmark timing
    (see LEVEL4_STATUS.md) was measured."""
    import time

    from backend.services.adapters.hand_object_detector import HandObjectDetectorAdapter

    HandObjectDetectorAdapter.reset()
    try:
        adapter = HandObjectDetectorAdapter.get()
        crop = np.random.randint(0, 255, (600, 400, 3), dtype=np.uint8)  # ~worker-crop sized

        t0 = time.time()
        detections = adapter.detect(crop)
        elapsed = time.time() - t0

        records = normalize(detections, worker_track_id=1, crop_origin=(0, 0), camera_id=1, timestamp=0.0)
        assert isinstance(records, list)
        print(f"[LEVEL4] 100DOH crop (400x600) inference on device={adapter.device} took {elapsed:.2f}s")
    finally:
        HandObjectDetectorAdapter.reset()
