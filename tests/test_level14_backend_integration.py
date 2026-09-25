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
from backend.models import ContactEventRecord, FactoryStateIntervalRecord, RuntimeTelemetryEvent, InteractionEventRecord, WorkZoneStateIntervalRecord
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
def test_interaction_event_record_round_trip(db_session):
    import json as _json
    db_session.add(InteractionEventRecord(
        event_id="int-1", camera_id=0, worker_track_id=17, station_id=1,
        station_name="CNC Machine #3", tool_labels_json=_json.dumps(["wrench"]),
        start_ts=0.0, end_ts=8.0, duration=8.0, source="camera:0",
    ))
    db_session.commit()

    row = db_session.query(InteractionEventRecord).filter_by(event_id="int-1").first()
    assert row is not None
    assert row.station_name == "CNC Machine #3"
    assert _json.loads(row.tool_labels_json) == ["wrench"]
    assert row.duration == 8.0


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
def test_stations_router_relevant_prompts_roundtrip(client_with_test_db):
    """Phase 2 (machine-zone marking): relevant_prompts is optional on
    create, defaults to an empty list (not omitted/null) in the response,
    and PATCH replaces it wholesale — same convention expected_activities
    already follows."""
    client, _ = client_with_test_db

    create_resp = client.post("/api/stations", json={
        "name": "CNC Machine #3", "camera_id": 0,
        "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
        "relevant_prompts": ["wrench", "screwdriver"],
    })
    assert create_resp.status_code == 201
    body = create_resp.json()
    assert body["relevant_prompts"] == ["wrench", "screwdriver"]
    station_id = body["id"]

    no_prompts_resp = client.post("/api/stations", json={
        "name": "Station B", "camera_id": 0,
        "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]],
    })
    assert no_prompts_resp.json()["relevant_prompts"] == []

    patch_resp = client.patch(f"/api/stations/{station_id}", json={"relevant_prompts": ["hammer"]})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["relevant_prompts"] == ["hammer"]


@pytest.mark.smoke
def test_station_created_via_api_is_detected_by_point_in_polygon(client_with_test_db):
    """Phase 2 end-to-end: a station created through the real REST API (the
    exact path the new zone-drawing UI will use) is picked up by
    station_registry's cache (already invalidated by create_station's own
    refresh() call) and correctly answers compute_worker_station_context()
    for a worker standing inside vs. outside its polygon — confirming the
    full API -> DB -> cache -> live-detection path works, not just each
    piece in isolation."""
    import backend.services.station_registry as station_registry
    from backend.services.station_context import StationDwellTracker, compute_worker_station_context

    client, TestSessionLocal = client_with_test_db

    try:
        create_resp = client.post("/api/stations", json={
            "name": "CNC Machine #3", "camera_id": 0,
            "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
            "relevant_prompts": ["wrench"],
        })
        assert create_resp.status_code == 201
        station_id = create_resp.json()["id"]

        # create_station() already called station_registry.refresh() — no
        # manual cache invalidation needed here, confirming that wiring works.
        test_session = TestSessionLocal()
        try:
            stations = station_registry.get_stations(db_session=test_session)
        finally:
            test_session.close()
        assert len(stations) == 1
        assert stations[0]["relevant_prompts"] == ["wrench"]

        dwell_tracker = StationDwellTracker()
        inside_ctx = compute_worker_station_context(
            worker_track_id=1, worker_point=(50, 50), stations=stations,
            dwell_tracker=dwell_tracker, hand_object_records=[], object_detection_records=[],
            now=0.0, camera_id=0,
        )
        assert inside_ctx["station_id"] == station_id
        assert inside_ctx["station"] == "CNC Machine #3"

        outside_ctx = compute_worker_station_context(
            worker_track_id=2, worker_point=(500, 500), stations=stations,
            dwell_tracker=dwell_tracker, hand_object_records=[], object_detection_records=[],
            now=0.0, camera_id=0,
        )
        assert outside_ctx["station_id"] is None
    finally:
        # This test's cached station list references a session bound to a
        # throwaway in-memory engine that's about to be torn down — never
        # leave that in the module-global cache for a later, unrelated
        # test to read.
        station_registry.refresh()


@pytest.mark.smoke
def test_interaction_fires_only_when_zone_and_relevant_tool_both_present(client_with_test_db):
    """Phase 3 end-to-end: a station created through the real REST API
    with relevant_prompts=["wrench"] (the exact path the zone-drawing UI
    uses), combined with a synthetic object-detection record already
    associated to a worker inside that station's polygon (mirroring what
    object_detection_normalizer.associate() would have produced), fires an
    interaction — and does NOT fire for a non-matching tool, per the
    original spec's own instruction to prove the negative case too."""
    import backend.services.station_registry as station_registry
    from backend.services.station_context import StationDwellTracker, compute_worker_station_context
    from backend.services.interaction_tracker import InteractionTracker

    client, TestSessionLocal = client_with_test_db

    try:
        create_resp = client.post("/api/stations", json={
            "name": "CNC Machine #3", "camera_id": 0,
            "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
            "relevant_prompts": ["wrench"],
        })
        assert create_resp.status_code == 201

        test_session = TestSessionLocal()
        try:
            stations = station_registry.get_stations(db_session=test_session)
        finally:
            test_session.close()

        dwell_tracker = StationDwellTracker()
        ctx = compute_worker_station_context(
            worker_track_id=1, worker_point=(50, 50), stations=stations,
            dwell_tracker=dwell_tracker, hand_object_records=[], object_detection_records=[],
            now=0.0, camera_id=0,
        )
        assert ctx["station_id"] is not None
        assert ctx["relevant_prompts"] == ["wrench"]
        station = {"id": ctx["station_id"], "name": ctx["station"]}

        # Positive case: a "wrench" detection already associated with this
        # worker (the object-detection cycle's own job, not re-tested here)
        # intersected with the station's relevant_prompts.
        tracker = InteractionTracker(source="test")
        detected_labels = {"wrench"}
        matched = detected_labels & set(ctx["relevant_prompts"])
        tracker.update(1, station, matched, now=0.0, camera_id=0)
        assert tracker.is_interacting(1) is True

        # Negative case: a DIFFERENT worker, same zone, but the only
        # detection nearby is a "hammer" — not in this station's
        # relevant_prompts — must not fire.
        detected_labels_2 = {"hammer"}
        matched_2 = detected_labels_2 & set(ctx["relevant_prompts"])
        tracker.update(2, station, matched_2, now=0.0, camera_id=0)
        assert tracker.is_interacting(2) is False
    finally:
        station_registry.refresh()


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
def test_intelligence_work_zone_state_endpoints(client_with_test_db):
    """Phase 4: WorkZoneStateIntervalRecord round-trips through its own
    dedicated endpoints, and — the specific thing worth testing here,
    since the two systems share the literal strings "IDLE"/"WAITING" —
    a seeded FactoryStateIntervalRecord (6-state) row does NOT bleed into
    work-zone-analytics' totals, proving the two taxonomies stay
    genuinely separate rather than silently blending."""
    client, TestSessionLocal = client_with_test_db
    seed = TestSessionLocal()
    seed.add(WorkZoneStateIntervalRecord(
        worker_track_id=17, camera_id=0, person_id=3, person_name="Kinshuk",
        state="WORKING", station_id=1, start_ts=5.0, end_ts=15.0, duration=10.0,
    ))
    seed.add(WorkZoneStateIntervalRecord(
        worker_track_id=17, camera_id=0, person_id=3, person_name="Kinshuk",
        state="IDLE", station_id=1, start_ts=15.0, end_ts=20.0, duration=5.0,
    ))
    # A 6-state-system row with the SAME literal "IDLE" string, in the
    # SAME time window — must not be counted in work-zone-analytics.
    seed.add(FactoryStateIntervalRecord(
        worker_track_id=99, camera_id=0, state="IDLE", station_id=2,
        start_ts=5.0, end_ts=25.0, duration=20.0,
    ))
    seed.commit()
    seed.close()

    states_resp = client.get("/api/intelligence/work-zone-states")
    assert states_resp.status_code == 200
    items = states_resp.json()
    assert len(items) == 1  # most-recent-per-worker collapses the two rows for worker 17
    assert items[0]["state"] == "IDLE"
    assert items[0]["worker_track_id"] == 17

    analytics_resp = client.get("/api/intelligence/work-zone-analytics", params={"start_ts_from": 0.0, "start_ts_to": 100.0})
    assert analytics_resp.status_code == 200
    body = analytics_resp.json()
    assert body["work_zone_time_breakdown"]["working_time"] == 10.0
    # 5.0 from our own IDLE row, NOT 25.0 (which would mean the 6-state
    # system's 20s IDLE row leaked in).
    assert body["work_zone_time_breakdown"]["idle_time"] == 5.0
    assert body["work_zone_time_breakdown"]["waiting_time"] == 0.0
    assert body["worker_work_zone_distribution"]["17"]["person_name"] == "Kinshuk"


@pytest.mark.smoke
def test_work_zone_state_interval_record_round_trip(db_session):
    db_session.add(WorkZoneStateIntervalRecord(
        worker_track_id=17, camera_id=0, state="WORKING", station_id=1,
        start_ts=0.0, end_ts=10.0, duration=10.0,
    ))
    db_session.commit()

    row = db_session.query(WorkZoneStateIntervalRecord).filter_by(worker_track_id=17).first()
    assert row is not None
    assert row.state == "WORKING"
    assert row.station_id == 1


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
