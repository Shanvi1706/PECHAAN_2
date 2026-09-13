"""
Ad-hoc (between LEVEL 16 and LEVEL 17) tests — per-job pipeline-stage
selection for the Video Analysis page, and the full object
re-identification (named-object) system.

See LEVEL_ADHOC_STATUS.md. Covers:
  1. VideoAnalysisPipeline._stage_enabled() — per-job override vs. the
     global config default, with zero model loading (constructed via
     __new__, mirroring how a pure-logic method can be tested without
     paying for MultiPersonPoseDetector's YOLO weights load).
  2. object_embedding_extractor — cosine-similarity behavior of the
     generic torchvision backbone, gated on real weights being
     downloadable on this machine (mirrors requires_object_detector/
     requires_reid_checkpoint's existing skip-marker pattern).
  3. named_object_registry — create/match/reinforce/delete, against an
     isolated in-memory SQLite DB (get_session monkeypatched — never the
     real instance/app.db), mirroring test_level14_backend_integration.py's
     own dependency-override precedent, adapted for a module that manages
     its own sessions internally (called from background threads, not
     just FastAPI routes).
  4. /api/video-analysis/analyze-image and /api/named-objects endpoints,
     via FastAPI's TestClient with get_session overridden.
"""
import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.video_analysis.pipeline import VideoAnalysisPipeline


# ── 1. Per-job stage selection ───────────────────────────────────────────────

def _bare_pipeline(enabled_stages=None) -> VideoAnalysisPipeline:
    """Constructs a VideoAnalysisPipeline instance without running __init__
    (which loads a real YOLO pose model) — _stage_enabled() only touches
    self.enabled_stages, so this is a safe, fast way to test it in
    isolation."""
    p = VideoAnalysisPipeline.__new__(VideoAnalysisPipeline)
    p.enabled_stages = enabled_stages or {}
    return p


@pytest.mark.smoke
def test_stage_enabled_falls_back_to_config_default_when_no_override():
    p = _bare_pipeline(enabled_stages=None)
    assert p._stage_enabled("hand_object", True) is True
    assert p._stage_enabled("hand_object", False) is False


@pytest.mark.smoke
def test_stage_enabled_override_wins_over_config_default():
    p = _bare_pipeline(enabled_stages={"hand_object": False, "object_detector": True})
    assert p._stage_enabled("hand_object", True) is False   # override wins even though default says on
    assert p._stage_enabled("object_detector", False) is True  # override wins even though default says off
    assert p._stage_enabled("pose", True) is True  # no override for this key -> default


# ── 2. Generic object-embedding extractor ───────────────────────────────────

def _embedding_extractor_available() -> bool:
    try:
        from backend.services.adapters.object_embedding_extractor import (
            ObjectEmbeddingExtractorAdapter, is_available,
        )
        if not is_available():
            return False
        ObjectEmbeddingExtractorAdapter.get()
        return True
    except Exception:
        return False


requires_object_embedding_extractor = pytest.mark.skipif(
    not _embedding_extractor_available(),
    reason="torchvision pretrained weights not downloadable on this machine (no network)",
)


@requires_object_embedding_extractor
def test_embedding_extractor_same_crop_has_similarity_one():
    from backend.services.adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter

    rng = np.random.default_rng(42)
    crop = rng.integers(0, 255, size=(64, 64, 3), dtype=np.uint8)

    extractor = ObjectEmbeddingExtractorAdapter.get()
    emb1 = extractor.extract(crop)
    emb2 = extractor.extract(crop)

    assert emb1.shape == (extractor.embedding_dim,)
    assert np.dot(emb1, emb2) == pytest.approx(1.0, abs=1e-4)
    # L2-normalized, per named_object_registry's own cosine-via-dot convention.
    assert np.linalg.norm(emb1) == pytest.approx(1.0, abs=1e-4)


@requires_object_embedding_extractor
def test_embedding_extractor_batch_matches_individual_calls():
    from backend.services.adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter

    rng = np.random.default_rng(7)
    crop_a = rng.integers(0, 255, size=(48, 48, 3), dtype=np.uint8)
    crop_b = rng.integers(0, 255, size=(48, 48, 3), dtype=np.uint8)

    extractor = ObjectEmbeddingExtractorAdapter.get()
    batch = extractor.extract_batch([crop_a, crop_b])
    individual_a = extractor.extract(crop_a)
    individual_b = extractor.extract(crop_b)

    assert np.allclose(batch[0], individual_a, atol=1e-5)
    assert np.allclose(batch[1], individual_b, atol=1e-5)


@pytest.mark.smoke
def test_embedding_extractor_batch_empty_input():
    from backend.services.adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter

    # extract_batch([]) must not require a loaded model at all — construct
    # via __new__ (skips __init__'s torch/torchvision model load) and set
    # only the one attribute the early-return path touches.
    bare = object.__new__(ObjectEmbeddingExtractorAdapter)
    bare.embedding_dim = 576
    result = ObjectEmbeddingExtractorAdapter.extract_batch(bare, [])
    assert result.shape == (0, 576)


# ── 3. named_object_registry (isolated DB) ──────────────────────────────────

@pytest.fixture
def registry(monkeypatch):
    """Isolates named_object_registry against a throwaway in-memory SQLite
    DB — never the real instance/app.db. Mirrors
    test_level12_multicamera.py's own in-memory-engine fixture shape,
    adapted for a module that calls get_session() directly (not via
    FastAPI Depends) since it's also called from background threads
    (camera_service.py, video_analysis/pipeline.py)."""
    import backend.services.named_object_registry as nor

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestSessionLocal = sessionmaker(bind=engine)
    monkeypatch.setattr(nor, "get_session", TestSessionLocal)

    nor._cache.clear()
    nor._names.clear()
    nor._cache_loaded = False
    yield nor


def _unit_embedding(seed: int, dim: int = 576) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = rng.normal(size=dim).astype(np.float32)
    return v / np.linalg.norm(v)


@pytest.mark.smoke
def test_create_named_object_then_match_finds_it(registry):
    emb = _unit_embedding(1)
    created = registry.create_named_object(name="Wrench #3", embedding=emb)
    assert created["embedding_count"] == 1

    match = registry.match_embedding(emb, threshold=0.6)
    assert match is not None
    assert match["named_object_id"] == created["id"]
    assert match["name"] == "Wrench #3"
    assert match["confidence"] == pytest.approx(1.0, abs=1e-4)


@pytest.mark.smoke
def test_unrelated_embedding_does_not_match(registry):
    registry.create_named_object(name="Wrench #3", embedding=_unit_embedding(1))
    unrelated = _unit_embedding(999)
    match = registry.match_embedding(unrelated, threshold=0.6)
    assert match is None


@pytest.mark.smoke
def test_reinforcement_embedding_still_matches(registry):
    created = registry.create_named_object(name="Phone", embedding=_unit_embedding(2))
    second_emb = _unit_embedding(3)
    ok = registry.add_embedding(created["id"], second_emb)
    assert ok is True

    # A query matching the SECOND reference photo (not the first) still resolves.
    match = registry.match_embedding(second_emb, threshold=0.6)
    assert match is not None
    assert match["named_object_id"] == created["id"]


@pytest.mark.smoke
def test_list_and_delete_named_object(registry):
    created = registry.create_named_object(name="Bin A", embedding=_unit_embedding(4))
    items = registry.list_named_objects()
    assert any(o["id"] == created["id"] and o["embedding_count"] == 1 for o in items)

    assert registry.delete_named_object(created["id"]) is True
    assert registry.delete_named_object(created["id"]) is False  # already gone
    assert registry.match_embedding(_unit_embedding(4), threshold=0.6) is None


@pytest.mark.smoke
def test_annotate_objects_fills_matched_name_on_records(registry, monkeypatch):
    """Exercises the shared crop/embed/match helper used by camera_service.py,
    video_analysis/pipeline.py, and the analyze-image endpoint — with the
    real embedding extractor swapped for a deterministic fake so this test
    doesn't depend on network access or torch."""
    class _FakeRecord:
        def __init__(self, bbox):
            self.bbox = bbox
            self.matched_name = None
            self.matched_confidence = None

    class _FakeExtractor:
        @staticmethod
        def extract_batch(crops):
            return np.stack([_unit_embedding(5) for _ in crops])

        @classmethod
        def get(cls):
            return cls()

    import backend.services.named_object_registry as nor
    monkeypatch.setattr(
        "backend.services.adapters.object_embedding_extractor.ObjectEmbeddingExtractorAdapter",
        _FakeExtractor,
    )
    monkeypatch.setattr(
        "backend.services.adapters.object_embedding_extractor.is_available", lambda: True,
    )

    created = registry.create_named_object(name="Named Thing", embedding=_unit_embedding(5))
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    records = [_FakeRecord(bbox=(10, 10, 60, 60))]

    nor.annotate_objects(records, frame)

    assert records[0].matched_name == "Named Thing"
    assert records[0].matched_confidence == pytest.approx(1.0, abs=1e-4)


# ── 4. API endpoints ─────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    """FastAPI TestClient against the real app, with named_object_registry's
    get_session swapped to an isolated in-memory DB — mirrors
    test_level14_backend_integration.py's own client fixture, adapted since
    named_objects.py's router calls named_object_registry functions
    directly rather than depending on get_session itself."""
    from fastapi.testclient import TestClient
    import backend.services.named_object_registry as nor
    from backend.main import app

    # TestClient dispatches requests on a different thread than the test
    # itself — StaticPool + check_same_thread=False keeps one shared,
    # cross-thread connection, mirroring
    # test_level14_backend_integration.py's own client_with_test_db fixture.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSessionLocal = sessionmaker(bind=engine)
    monkeypatch.setattr(nor, "get_session", TestSessionLocal)
    nor._cache.clear()
    nor._names.clear()
    nor._cache_loaded = False

    yield TestClient(app)


@pytest.mark.smoke
def test_analyze_image_endpoint_requires_at_least_one_stage(client):
    import io
    import cv2
    import numpy as np

    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", frame)
    files = {"file": ("test.png", io.BytesIO(buf.tobytes()), "image/png")}
    r = client.post("/api/video-analysis/analyze-image", files=files, data={"enabled_stages": "{}"})
    assert r.status_code == 400


@pytest.mark.smoke
def test_analyze_image_endpoint_rejects_bad_extension(client):
    import io

    files = {"file": ("test.txt", io.BytesIO(b"not an image"), "text/plain")}
    r = client.post("/api/video-analysis/analyze-image", files=files, data={"enabled_stages": '{"pose": true}'})
    assert r.status_code == 400


@pytest.mark.smoke
def test_named_objects_crud_roundtrip(client):
    import io
    import cv2
    import numpy as np

    frame = np.random.default_rng(0).integers(0, 255, size=(64, 64, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", frame)

    r = client.post(
        "/api/named-objects",
        data={"name": "Test Object"},
        files={"file": ("crop.png", io.BytesIO(buf.tobytes()), "image/png")},
    )
    if r.status_code == 503:
        pytest.skip("object embedding extractor unavailable on this machine")
    assert r.status_code == 201
    obj_id = r.json()["id"]

    r_list = client.get("/api/named-objects")
    assert r_list.status_code == 200
    assert any(o["id"] == obj_id for o in r_list.json()["items"])

    r_del = client.delete(f"/api/named-objects/{obj_id}")
    assert r_del.status_code == 200

    r_del_again = client.delete(f"/api/named-objects/{obj_id}")
    assert r_del_again.status_code == 404
