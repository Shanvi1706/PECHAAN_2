"""
LEVEL 12 tests — multi-camera spatial intelligence.

See LEVEL12_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers camera_geometry's homography round-trip, camera_registry's caching
+ YAML bootstrap (mirrors test_level7_station_context.py's own fixture
shapes), and worker_identity_link.observe()'s handoff-confidence rules.
Real ReID inference (requires the downloaded OSNet checkpoint) is
exercised only behind requires_reid_checkpoint, mirroring the existing
requires_handobdet/requires_object_detector skip-marker pattern.
"""
import json

import numpy as np
import pytest
import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.services.camera_registry as camera_registry
import backend.services.worker_identity_link as worker_identity_link
from backend.database import Base
from backend.models import CameraCalibration, CameraOverlap
from backend.services.camera_geometry import apply_homography, compute_homography
from backend.services.adapters.reid_extractor import is_available as reid_available

requires_reid_checkpoint = pytest.mark.skipif(
    not reid_available(), reason="ReID checkpoint not present/downloadable on this machine"
)


@pytest.fixture
def db_session():
    """A throwaway in-memory SQLite session — never touches instance/app.db."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def _reset_caches():
    camera_registry.refresh()
    worker_identity_link.clear()
    yield
    camera_registry.refresh()
    worker_identity_link.clear()


# ── camera_geometry ──────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_compute_and_apply_homography_round_trip():
    image_pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    floor_pts = [(0, 0), (200, 0), (200, 200), (0, 200)]
    h = compute_homography(image_pts, floor_pts)

    for img_pt, floor_pt in zip(image_pts, floor_pts):
        mapped = apply_homography(img_pt, h)
        assert mapped == pytest.approx(floor_pt, abs=1e-6)

    mid = apply_homography((50, 50), h)
    assert mid == pytest.approx((100, 100), abs=1e-6)


@pytest.mark.smoke
def test_compute_homography_requires_at_least_4_points():
    with pytest.raises(ValueError):
        compute_homography([(0, 0), (1, 1)], [(0, 0), (2, 2)])


# ── camera_registry ──────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_get_calibrations_and_overlaps_empty_by_default(db_session):
    assert camera_registry.get_calibrations(db_session=db_session) == []
    assert camera_registry.get_overlaps(db_session=db_session) == []


@pytest.mark.smoke
def test_calibration_and_overlap_round_trip_through_db(db_session):
    db_session.add(CameraCalibration(camera_id=0, homography_json=json.dumps([[1, 0, 0], [0, 1, 0], [0, 0, 1]])))
    db_session.add(
        CameraOverlap(
            camera_a_id=0, camera_b_id=1,
            exit_zone_polygon_json=json.dumps([[600, 0], [640, 0], [640, 480], [600, 480]]),
            entry_zone_polygon_json=json.dumps([[0, 0], [40, 0], [40, 480], [0, 480]]),
            max_handoff_seconds=5.0,
        )
    )
    db_session.commit()

    cals = camera_registry.get_calibrations(db_session=db_session)
    assert cals[0]["camera_id"] == 0
    assert cals[0]["homography"] == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]

    overlaps = camera_registry.get_overlaps(db_session=db_session)
    assert overlaps[0]["camera_a_id"] == 0
    assert overlaps[0]["camera_b_id"] == 1
    assert overlaps[0]["max_handoff_seconds"] == 5.0
    assert overlaps[0]["exit_zone_polygon"] == [[600, 0], [640, 0], [640, 480], [600, 480]]


@pytest.mark.smoke
def test_get_calibration_for_camera_returns_none_when_absent(db_session):
    assert camera_registry.get_calibration_for_camera(0, db_session=db_session) is None


@pytest.mark.smoke
def test_yaml_bootstrap_only_fires_when_tables_are_empty(db_session, tmp_path, monkeypatch):
    yaml_path = tmp_path / "camera_overlap.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "calibrations": [{"camera_id": 0, "homography": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}],
                "overlaps": [
                    {
                        "camera_a_id": 0, "camera_b_id": 1,
                        "exit_zone_polygon": [[600, 0], [640, 480]],
                        "entry_zone_polygon": [[0, 0], [40, 480]],
                        "max_handoff_seconds": 6.0,
                    }
                ],
            }
        )
    )
    monkeypatch.setattr(camera_registry, "_find_overlap_yaml", lambda: yaml_path)

    overlaps = camera_registry.get_overlaps(db_session=db_session)
    assert len(overlaps) == 1
    assert overlaps[0]["max_handoff_seconds"] == 6.0

    camera_registry.refresh()
    overlaps_again = camera_registry.get_overlaps(db_session=db_session)
    assert len(overlaps_again) == 1  # no duplication on a second load


# ── worker_identity_link ─────────────────────────────────────────────────────

_OVERLAPS = [{"camera_a_id": 0, "camera_b_id": 1, "max_handoff_seconds": 8.0}]


def _unit(v):
    v = np.array(v, dtype=np.float64)
    return v / np.linalg.norm(v)


@pytest.mark.smoke
def test_observe_returns_none_with_no_pending_observation():
    result = worker_identity_link.observe(camera_id=1, track_id=42, point=(10, 10), overlaps=_OVERLAPS, now=0.0)
    assert result is None


@pytest.mark.smoke
def test_observe_links_on_high_appearance_similarity_within_window():
    emb_a = _unit([1.0, 0.0, 0.0])
    emb_b = _unit([0.95, 0.31, 0.0])  # cosine ~0.95 with emb_a

    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, embedding=emb_a, now=10.0)
    result = worker_identity_link.observe(camera_id=1, track_id=99, point=(10, 10), overlaps=_OVERLAPS, embedding=emb_b, now=11.0)

    assert result is not None
    assert result["linked_from"] == {"camera_id": 0, "track_id": 7}
    assert result["linked_to"] == {"camera_id": 1, "track_id": 99}
    assert result["confidence"] >= 0.55


@pytest.mark.smoke
def test_observe_returns_none_past_max_handoff_seconds():
    emb = _unit([1.0, 0.0, 0.0])
    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, embedding=emb, now=0.0)
    result = worker_identity_link.observe(camera_id=1, track_id=99, point=(10, 10), overlaps=_OVERLAPS, embedding=emb, now=20.0)
    assert result is None


@pytest.mark.smoke
def test_observe_returns_none_on_low_similarity_and_no_identity_match():
    emb_a = _unit([1.0, 0.0, 0.0])
    emb_c = _unit([0.0, 1.0, 0.0])  # orthogonal — low cosine similarity
    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, embedding=emb_a, now=0.0)
    result = worker_identity_link.observe(camera_id=1, track_id=99, point=(10, 10), overlaps=_OVERLAPS, embedding=emb_c, now=1.0)
    assert result is None


@pytest.mark.smoke
def test_observe_links_on_person_id_match_alone_with_no_embedding():
    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, person_id=555, now=0.0)
    result = worker_identity_link.observe(camera_id=1, track_id=99, point=(10, 10), overlaps=_OVERLAPS, person_id=555, now=2.0)
    assert result is not None
    assert result["confidence"] >= 0.55
    assert any(e["feature"] == "person_id_match" for e in result["evidence"])


@pytest.mark.smoke
def test_observe_ignores_camera_with_no_configured_overlap():
    emb = _unit([1.0, 0.0, 0.0])
    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, embedding=emb, now=0.0)
    # Camera 2 has no overlap in _OVERLAPS at all.
    result = worker_identity_link.observe(camera_id=2, track_id=99, point=(10, 10), overlaps=_OVERLAPS, embedding=emb, now=1.0)
    assert result is None


@pytest.mark.smoke
def test_get_recent_links_reflects_confirmed_links():
    worker_identity_link.observe(camera_id=0, track_id=7, point=(630, 10), overlaps=_OVERLAPS, person_id=555, now=0.0)
    worker_identity_link.observe(camera_id=1, track_id=99, point=(10, 10), overlaps=_OVERLAPS, person_id=555, now=1.0)
    links = worker_identity_link.get_recent_links()
    assert len(links) == 1
    assert links[0]["linked_to"]["track_id"] == 99


# ── ReID extractor (needs a real, downloaded checkpoint) ────────────────────


@requires_reid_checkpoint
@pytest.mark.smoke
def test_reid_extractor_same_crop_gives_identical_embedding():
    from backend.services.adapters.reid_extractor import ReIDExtractorAdapter

    adapter = ReIDExtractorAdapter.get()
    crop = np.random.randint(0, 255, (180, 90, 3), dtype=np.uint8)
    emb_a = adapter.extract(crop)
    emb_b = adapter.extract(crop.copy())
    assert emb_a.shape == (512,)
    assert np.linalg.norm(emb_a) == pytest.approx(1.0, abs=1e-4)
    assert float(np.dot(emb_a, emb_b)) == pytest.approx(1.0, abs=1e-4)
