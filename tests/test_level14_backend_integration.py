"""
LEVEL 14 tests — backend/API/database integration.

See LEVEL14_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers ContactEventTracker.pop_undrained() (the additive drain method
feeding durable persistence), the three new tables round-tripping
through an in-memory SQLite session (mirrors
test_level7_station_context.py's db_session fixture), the stations.py
and intelligence.py routers end-to-end via FastAPI's TestClient with
get_session overridden to a throwaway DB (never the real
instance/app.db), and — the literal exit criterion — that historical
intelligence records survive a simulated backend restart (a fresh
engine/session reopened against the same on-disk SQLite file).
"""
import os
import tempfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.models import ContactEventRecord, FactoryStateIntervalRecord, RuntimeTelemetryEvent
from backend.services.hand_object_normalizer import HandObjectRecord
from backend.services.contact_event_tracker import ContactEventTracker


# ── ContactEventTracker.pop_undrained() ──────────────────────────────────────


def _rec(worker_track_id=1, side="L", contact_state="N", timestamp=0.0, camera_id=0):
    return HandObjectRecord(
        hand_id_local=0, side=side, bbox=(0, 0, 10, 10), confidence=0.9,
        contact_state=contact_state, object_bbox=None, object_confidence=None,
        worker_track_id=worker_track_id, camera_id=camera_id, timestamp=timestamp,
    )


@pytest.mark.smoke
def test_pop_undrained_returns_only_new_events_and_drains():
    tracker = ContactEventTracker(source="test", min_event_seconds=0.0, merge_gap_seconds=0.0)

    tracker.record(_rec(contact_state="S", timestamp=0.0))
    assert tracker.pop_undrained() == []  # still open, nothing closed yet

    tracker.record(_rec(contact_state="N", timestamp=1.0))  # closes the S interval
    drained = tracker.pop_undrained()
    assert len(drained) == 1
    assert drained[0].event_type == "CONTACT_ENDED"
    assert drained[0].duration == pytest.approx(1.0)

    assert tracker.pop_undrained() == []  # already drained, nothing new


@pytest.mark.smoke
def test_pop_undrained_does_not_change_existing_behavior():
    """update()/record()/live_events() keep working exactly as before —
    pop_undrained() is purely additive."""
    tracker = ContactEventTracker(source="test", min_event_seconds=0.0, merge_gap_seconds=0.0)
    tracker.record(_rec(contact_state="P", timestamp=0.0))
    tracker.record(_rec(contact_state="N", timestamp=2.0))

    live = tracker.live_events(now=2.0)
    assert len(live) == 1
    assert live[0]["event_type"] == "OBJECT_INTERACTION"

    # pop_undrained() draining doesn't remove it from _closed / live_events().
    tracker.pop_undrained()
    assert len(tracker.live_events(now=2.0)) == 1


# ── New tables round-trip (in-memory SQLite) ────────────────────────────────


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.mark.smoke
def test_contact_event_record_round_trip(db_session):
    db_session.add(ContactEventRecord(
        event_id="evt-1", camera_id=0, worker_track_id=17, hand_id="0:17:L",
        object_id=None, event_type="CONTACT_ENDED", start_ts=0.0, end_ts=2.0,
        duration=2.0, confidence=0.8, contact_state="S", source="camera:0",
    ))
    db_session.commit()

    row = db_session.query(ContactEventRecord).filter_by(event_id="evt-1").first()
    assert row is not None
    assert row.worker_track_id == 17
    assert row.duration == 2.0


@pytest.mark.smoke
def test_factory_state_interval_record_round_trip(db_session):
    db_session.add(FactoryStateIntervalRecord(
        worker_track_id=17, camera_id=0, state="VALUE_ADDED", station_id=1,
        start_ts=0.0, end_ts=10.0, duration=10.0,
    ))
    db_session.commit()

    row = db_session.query(FactoryStateIntervalRecord).filter_by(worker_track_id=17).first()
    assert row is not None
    assert row.state == "VALUE_ADDED"
    assert row.station_id == 1


@pytest.mark.smoke
def test_runtime_telemetry_event_round_trip(db_session):
    db_session.add(RuntimeTelemetryEvent(mode="gpu", active_provider_label="CoreML (Apple GPU/ANE)"))
    db_session.commit()

    row = db_session.query(RuntimeTelemetryEvent).first()
    assert row is not None
    assert row.mode == "gpu"
    assert row.changed_at is not None


# ── Router tests (TestClient, DB dependency overridden — never the real DB) ─


@pytest.fixture
def client_with_test_db():
    """FastAPI TestClient against the real app, but with stations.py's and
    intelligence.py's own DB dependencies overridden to a throwaway
    in-memory DB — must never touch the real instance/app.db.

    Each router in this codebase defines its own local `get_db()`
    generator (see cameras.py/reports.py/etc.), so the override must
    target those exact function objects rather than `database.get_session`:
    overriding the latter no longer reaches these routers now that they
    wrap `get_session()` in their own closing generator instead of
    passing the bare function to `Depends()` directly (the fix for a
    real connection-pool leak — see stations.py/intelligence.py's own
    get_db docstrings)."""
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.routers import stations, intelligence

    # TestClient dispatches requests on a different thread than the test
    # itself; a plain sqlite:///:memory: engine gives each new connection
    # its own blank DB and refuses to cross threads. StaticPool +
    # check_same_thread=False keeps one shared, cross-thread connection
    # (the standard pattern for testing FastAPI + in-memory SQLite).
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

    app.dependency_overrides[stations.get_db] = _override_get_db
    app.dependency_overrides[intelligence.get_db] = _override_get_db
    try:
        yield TestClient(app), TestSessionLocal
    finally:
        app.dependency_overrides.pop(stations.get_db, None)
        app.dependency_overrides.pop(intelligence.get_db, None)


@pytest.mark.smoke
def test_stations_router_full_crud_path(client_with_test_db):
    client, _ = client_with_test_db

    create_resp = client.post("/api/stations", json={
        "name": "Station A", "camera_id": 0,
        "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
    })
    assert create_resp.status_code == 201
    station_id = create_resp.json()["id"]

    list_resp = client.get("/api/stations")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    get_resp = client.get(f"/api/stations/{station_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["name"] == "Station A"

    patch_resp = client.patch(f"/api/stations/{station_id}", json={"name": "Station A2"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Station A2"

    delete_resp = client.delete(f"/api/stations/{station_id}")
    assert delete_resp.status_code == 204

    assert client.get(f"/api/stations/{station_id}").status_code == 404


@pytest.mark.smoke
def test_intelligence_contacts_and_intervals_endpoints(client_with_test_db):
    client, TestSessionLocal = client_with_test_db
    seed = TestSessionLocal()
    seed.add(ContactEventRecord(
        event_id="evt-x", camera_id=0, worker_track_id=17, hand_id="0:17:L",
        object_id=None, event_type="OBJECT_INTERACTION", start_ts=5.0, end_ts=8.0,
        duration=3.0, confidence=0.7, contact_state="P", source="camera:0",
    ))
    seed.add(FactoryStateIntervalRecord(
        worker_track_id=17, camera_id=0, state="VALUE_ADDED", station_id=1,
        start_ts=5.0, end_ts=8.0, duration=3.0,
    ))
    seed.commit()
    seed.close()

    contacts_resp = client.get("/api/intelligence/contacts")
    assert contacts_resp.status_code == 200
    assert contacts_resp.json()["total"] == 1
    assert contacts_resp.json()["items"][0]["event_id"] == "evt-x"

    filtered_resp = client.get("/api/intelligence/contacts", params={"worker_track_id": 99})
    assert filtered_resp.json()["total"] == 0

    intervals_resp = client.get("/api/intelligence/activity-intervals")
    assert intervals_resp.status_code == 200
    assert intervals_resp.json()["total"] == 1
    assert intervals_resp.json()["items"][0]["state"] == "VALUE_ADDED"

    analytics_resp = client.get("/api/intelligence/analytics", params={"start_ts_from": 0.0, "start_ts_to": 100.0})
    assert analytics_resp.status_code == 200
    body = analytics_resp.json()
    assert body["activity_time_breakdown"]["value_added_time"] == 3.0
    assert body["object_interaction_duration"]["total_seconds"] == 3.0


@pytest.mark.smoke
def test_intelligence_runtime_telemetry_endpoint(client_with_test_db):
    client, TestSessionLocal = client_with_test_db
    seed = TestSessionLocal()
    seed.add(RuntimeTelemetryEvent(mode="cpu", active_provider_label="CPU"))
    seed.commit()
    seed.close()

    resp = client.get("/api/intelligence/runtime-telemetry")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1
    assert resp.json()["items"][0]["mode"] == "cpu"


# ── The literal exit criterion: survives a simulated restart ───────────────


@pytest.mark.smoke
def test_historical_records_survive_a_simulated_restart():
    """Writes via one engine/session, disposes it (simulating a full
    process teardown — unlike a :memory: DB, a real on-disk file keeps
    its data), then opens a completely fresh engine/session against the
    same file and confirms the rows are still there. This is the actual
    "restarting the backend does not destroy historical intelligence
    records" claim, not just "the ORM works.\""""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        engine_a = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(bind=engine_a)
        SessionA = sessionmaker(bind=engine_a)
        session_a = SessionA()
        session_a.add(FactoryStateIntervalRecord(
            worker_track_id=42, camera_id=0, state="WAITING", station_id=1,
            start_ts=0.0, end_ts=5.0, duration=5.0,
        ))
        session_a.add(ContactEventRecord(
            event_id="evt-restart", camera_id=0, worker_track_id=42, hand_id="0:42:R",
            object_id=None, event_type="CONTACT_ENDED", start_ts=1.0, end_ts=3.0,
            duration=2.0, confidence=0.9, contact_state="S", source="camera:0",
        ))
        session_a.commit()
        session_a.close()
        engine_a.dispose()  # simulates the process (and its connection pool) fully going away

        engine_b = create_engine(f"sqlite:///{path}")
        SessionB = sessionmaker(bind=engine_b)
        session_b = SessionB()
        try:
            interval = session_b.query(FactoryStateIntervalRecord).filter_by(worker_track_id=42).first()
            contact = session_b.query(ContactEventRecord).filter_by(event_id="evt-restart").first()
            assert interval is not None
            assert interval.state == "WAITING"
            assert contact is not None
            assert contact.duration == 2.0
        finally:
            session_b.close()
            engine_b.dispose()
    finally:
        os.remove(path)
