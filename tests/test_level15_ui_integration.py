"""
LEVEL 15 tests — real-time UI integration (backend side).

See LEVEL15_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
The frontend additions (ActivityDashboard.jsx, VideoAnalyze.jsx) have
no JS test suite in this repo and are verified live in a browser
instead (per this level's own verification steps) — this file covers
the two new backend surfaces: /api/intelligence/current-states and the
video-analysis router's three newly-exposed per-job JSON artifacts
(hand_object.json / contact_events.json / object_detections.json,
already written by writer.py since Levels 4/5/6, with zero API
exposure until this level).
"""
import json
import shutil

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.models import FactoryStateIntervalRecord


# ── /api/intelligence/current-states ────────────────────────────────────────


@pytest.fixture
def client_with_test_db():
    """FastAPI TestClient against the real app, but with intelligence.py's
    own DB dependency overridden to a throwaway in-memory DB — must never
    touch the real instance/app.db.

    intelligence.py defines its own local `get_db()` generator (each
    router in this codebase does — see cameras.py/reports.py/etc.), so
    the override must target that exact function object, not
    `database.get_session`: overriding the latter no longer reaches this
    router now that it wraps `get_session()` in its own closing
    generator instead of passing the bare function to `Depends()`
    directly (the fix for a real connection-pool leak — see
    intelligence.py's own get_db docstring)."""
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.routers import intelligence

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSessionLocal = sessionmaker(bind=engine)

    def _override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[intelligence.get_db] = _override_get_db
    try:
        yield TestClient(app), TestSessionLocal
    finally:
        app.dependency_overrides.pop(intelligence.get_db, None)


@pytest.mark.smoke
def test_current_states_empty_by_default(client_with_test_db):
    client, _ = client_with_test_db
    resp = client.get("/api/intelligence/current-states")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.smoke
def test_current_states_returns_most_recent_interval_per_worker(client_with_test_db):
    client, TestSessionLocal = client_with_test_db
    seed = TestSessionLocal()
    # Worker 17: two intervals — only the later one should be returned.
    seed.add(FactoryStateIntervalRecord(
        worker_track_id=17, camera_id=0, state="WAITING", station_id=1,
        start_ts=0.0, end_ts=5.0, duration=5.0,
    ))
    seed.add(FactoryStateIntervalRecord(
        worker_track_id=17, camera_id=0, state="VALUE_ADDED", station_id=1,
        start_ts=5.0, end_ts=9.0, duration=4.0,
    ))
    # Worker 42: one interval.
    seed.add(FactoryStateIntervalRecord(
        worker_track_id=42, camera_id=1, state="IDLE", station_id=None,
        start_ts=2.0, end_ts=6.0, duration=4.0,
    ))
    seed.commit()
    seed.close()

    resp = client.get("/api/intelligence/current-states")
    assert resp.status_code == 200
    by_worker = {row["worker_track_id"]: row for row in resp.json()}
    assert len(by_worker) == 2
    assert by_worker[17]["state"] == "VALUE_ADDED"
    assert by_worker[17]["start_ts"] == 5.0
    assert by_worker[42]["state"] == "IDLE"


# ── Video-analysis per-job JSON artifact endpoints ──────────────────────────


@pytest.fixture
def fixture_job_dir():
    """Creates a real job directory under the actual analysis storage
    root (mirrors how a completed job's data/ dir would look), seeds
    the three JSON artifacts, and removes the whole directory
    afterward — never touches any other job's data."""
    from backend.video_analysis.service import get_analysis_service

    analysis_id = "test-level15-fixture-job"
    service = get_analysis_service()
    analysis_dir = service.job_store.get_analysis_dir(analysis_id)
    data_dir = analysis_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    hand_object = [{"hand_id_local": 0, "side": "L", "contact_state": "P", "worker_track_id": 1}]
    contact_events = [{"event_id": "evt-1", "event_type": "OBJECT_INTERACTION", "duration": 3.0}]
    object_detections = [{"class_label": "workpiece", "confidence": 0.7}]

    (data_dir / "hand_object.json").write_text(json.dumps(hand_object))
    (data_dir / "contact_events.json").write_text(json.dumps(contact_events))
    (data_dir / "object_detections.json").write_text(json.dumps(object_detections))

    yield analysis_id, hand_object, contact_events, object_detections

    shutil.rmtree(analysis_dir, ignore_errors=True)


@pytest.mark.smoke
def test_hand_object_endpoint_returns_seeded_artifact(fixture_job_dir):
    from fastapi.testclient import TestClient
    from backend.main import app

    analysis_id, hand_object, _, _ = fixture_job_dir
    client = TestClient(app)
    resp = client.get(f"/api/video-analysis/{analysis_id}/hand-object")
    assert resp.status_code == 200
    assert resp.json() == {"items": hand_object}


@pytest.mark.smoke
def test_contact_events_endpoint_returns_seeded_artifact(fixture_job_dir):
    from fastapi.testclient import TestClient
    from backend.main import app

    analysis_id, _, contact_events, _ = fixture_job_dir
    client = TestClient(app)
    resp = client.get(f"/api/video-analysis/{analysis_id}/contact-events")
    assert resp.status_code == 200
    assert resp.json() == {"items": contact_events}


@pytest.mark.smoke
def test_object_detections_endpoint_returns_seeded_artifact(fixture_job_dir):
    from fastapi.testclient import TestClient
    from backend.main import app

    analysis_id, _, _, object_detections = fixture_job_dir
    client = TestClient(app)
    resp = client.get(f"/api/video-analysis/{analysis_id}/object-detections")
    assert resp.status_code == 200
    assert resp.json() == {"items": object_detections}


@pytest.mark.smoke
def test_hand_object_endpoint_404s_when_artifact_missing():
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app)
    resp = client.get("/api/video-analysis/definitely-nonexistent-job-id/hand-object")
    assert resp.status_code == 404
