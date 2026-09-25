"""
Phase 5 integration tests — real API round-trip proving the new
working/idle/waiting + interaction-summary data actually reaches every
report endpoint it was added to (activity.py's export()/person_report(),
reports.py's attendance/premises/inside-premises family), not just that
the aggregation function itself is correct (that's test_work_zone_report_data.py's
job). Mirrors test_level14_backend_integration.py's client_with_test_db
fixture pattern, extended to override activity.py's and reports.py's own
local get_db() as well.
"""
import csv
import datetime
import io
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.models import (
    Person, ActivityLog, InteractionEventRecord, WorkZoneStateIntervalRecord, DetectionLog,
)


@pytest.fixture
def client_with_test_db():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.routers import activity, reports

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

    app.dependency_overrides[activity.get_db] = _override_get_db
    app.dependency_overrides[reports.get_db] = _override_get_db
    try:
        yield TestClient(app), TestSessionLocal
    finally:
        app.dependency_overrides.pop(activity.get_db, None)
        app.dependency_overrides.pop(reports.get_db, None)


def _seed_person_with_zone_data(SessionLocal, now: float):
    db = SessionLocal()
    person = Person(name="Zone Test Worker", person_type="civilian")
    db.add(person)
    db.commit()
    db.refresh(person)

    db.add(ActivityLog(
        person_id=person.id, person_name=person.name, role="laborer",
        activity="working", state="working", confidence=0.9, camera_source="cam0",
        started_at=datetime.datetime.utcfromtimestamp(now - 3600),
        ended_at=datetime.datetime.utcfromtimestamp(now - 1800),
    ))
    db.add(WorkZoneStateIntervalRecord(
        worker_track_id=1, camera_id=0, person_id=person.id, person_name=person.name,
        state="WORKING", station_id=1,
        start_ts=now - 3600, end_ts=now - 3000, duration=600,
    ))
    db.add(WorkZoneStateIntervalRecord(
        worker_track_id=1, camera_id=0, person_id=person.id, person_name=person.name,
        state="IDLE", station_id=1,
        start_ts=now - 3000, end_ts=now - 2400, duration=600,
    ))
    db.add(InteractionEventRecord(
        event_id="phase5-evt-1", camera_id=0, worker_track_id=1, person_id=person.id,
        person_name=person.name, station_id=1, station_name="Station 1",
        tool_labels_json=json.dumps(["wrench"]),
        start_ts=now - 3600, end_ts=now - 3300, duration=300, source="test",
    ))
    db.add(DetectionLog(
        person_id=person.id, person_name=person.name, person_type="civilian",
        status="known", camera_source="cam0",
        detected_at=datetime.datetime.utcnow() - datetime.timedelta(minutes=1),
        event_type="detection",
    ))
    db.commit()
    pid = person.id
    db.close()
    return pid


@pytest.mark.smoke
def test_activity_export_includes_zone_state_column(client_with_test_db):
    client, SessionLocal = client_with_test_db
    now = datetime.datetime.utcnow().timestamp()
    _seed_person_with_zone_data(SessionLocal, now)

    today = datetime.date.today()
    resp = client.get("/api/activity/export", params={
        "fmt": "csv", "start": (today - datetime.timedelta(days=1)).isoformat(),
        "end": (today + datetime.timedelta(days=1)).isoformat(),
    })
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    header = next(r for r in rows if "Person" in r)
    assert "Zone State" in header
    assert "Flags" in header


@pytest.mark.smoke
def test_activity_person_report_includes_zone_work_state_section(client_with_test_db):
    client, SessionLocal = client_with_test_db
    now = datetime.datetime.utcnow().timestamp()
    pid = _seed_person_with_zone_data(SessionLocal, now)

    today = datetime.date.today()
    resp = client.get(f"/api/activity/person/{pid}/report", params={
        "fmt": "csv", "start": (today - datetime.timedelta(days=1)).isoformat(),
        "end": (today + datetime.timedelta(days=1)).isoformat(),
    })
    assert resp.status_code == 200
    text = resp.text
    assert "Zone Work State" in text
    assert "Summary" in text
    assert "wrench" in text  # tool label surfaced in the summary sentence


@pytest.mark.smoke
def test_reports_attendance_download_includes_zone_columns(client_with_test_db):
    client, SessionLocal = client_with_test_db
    now = datetime.datetime.utcnow().timestamp()
    _seed_person_with_zone_data(SessionLocal, now)

    today = datetime.date.today().isoformat()
    resp = client.get("/api/reports/attendance/download", params={
        "start": today, "end": today, "skip_weekends": False,
    })
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    header = next(r for r in rows if "Zone Working" in r)
    assert "Zone Idle" in header
    assert "Zone Waiting" in header
    assert "Zone Flags" in header


@pytest.mark.smoke
def test_reports_premises_download_includes_zone_columns(client_with_test_db):
    client, SessionLocal = client_with_test_db
    now = datetime.datetime.utcnow().timestamp()
    _seed_person_with_zone_data(SessionLocal, now)

    today = datetime.date.today().isoformat()
    resp = client.get("/api/reports/premises/download", params={"date": today})
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    header = next(r for r in rows if "Zone Working" in r)
    assert "Zone Idle" in header
    assert "Zone Waiting" in header
    assert "Zone Flags" in header


@pytest.mark.smoke
def test_reports_inside_premises_includes_current_zone_state(client_with_test_db):
    client, SessionLocal = client_with_test_db
    now = datetime.datetime.utcnow().timestamp()
    _seed_person_with_zone_data(SessionLocal, now)

    resp = client.get("/api/reports/inside-premises")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] >= 1
    person_row = next(p for p in body["people"] if p["person_name"] == "Zone Test Worker")
    assert person_row["current_zone_state"] == "IDLE"  # the later of the two seeded intervals


@pytest.mark.smoke
def test_person_with_no_zone_activity_gets_zero_defaults_not_errors(client_with_test_db):
    """The common case — most people have never stood in a machine zone —
    must render as zeros/absent flags, not a missing key or a crash."""
    client, SessionLocal = client_with_test_db
    db = SessionLocal()
    person = Person(name="No Zone Data Worker", person_type="civilian")
    db.add(person)
    db.commit()
    pid = person.id
    db.close()

    today = datetime.date.today().isoformat()
    resp = client.get("/api/reports/attendance/download", params={
        "start": today, "end": today, "skip_weekends": False, "person_id": pid,
    })
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    header = next(r for r in rows if "Zone Working" in r)
    idx = header.index("Zone Working")
    data_row = rows[rows.index(header) + 1]
    assert data_row[idx] == "0h 00m"
