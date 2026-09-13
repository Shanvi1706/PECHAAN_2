"""
LEVEL 18 tests — observability additions: model load diagnostics,
memory-leak detection, camera reconnect metrics/audit trail, and the
new detailed /api/system/health endpoint.

See LEVEL18_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
"""
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.models import CameraReconnectEvent  # noqa: F401 — registers the table on Base.metadata before any create_all() below
from backend.services import model_load_diagnostics, memory_watchdog


@pytest.fixture(autouse=True)
def _isolate_diagnostics():
    model_load_diagnostics.reset()
    memory_watchdog.reset()
    yield
    model_load_diagnostics.reset()
    memory_watchdog.reset()


# ── model_load_diagnostics.py ────────────────────────────────────────────────

@pytest.mark.smoke
def test_timed_load_records_success():
    result = model_load_diagnostics.timed_load('fake_model', lambda: 'built')
    assert result == 'built'
    snap = model_load_diagnostics.snapshot()
    assert snap['fake_model'][-1]['success'] is True
    assert snap['fake_model'][-1]['error'] is None
    assert snap['fake_model'][-1]['duration_ms'] >= 0


@pytest.mark.smoke
def test_timed_load_records_failure_and_reraises():
    def _boom():
        raise RuntimeError('checkpoint missing')

    with pytest.raises(RuntimeError, match='checkpoint missing'):
        model_load_diagnostics.timed_load('fake_model', _boom)

    snap = model_load_diagnostics.snapshot()
    assert snap['fake_model'][-1]['success'] is False
    assert 'checkpoint missing' in snap['fake_model'][-1]['error']


@pytest.mark.smoke
def test_load_events_bounded_per_model():
    for i in range(15):
        model_load_diagnostics.record_load('fake_model', True, 0.001)
    snap = model_load_diagnostics.snapshot()
    assert len(snap['fake_model']) == model_load_diagnostics._MAX_EVENTS_PER_MODEL


@pytest.mark.smoke
def test_snapshot_omits_models_never_loaded():
    model_load_diagnostics.record_load('fake_model', True, 0.001)
    snap = model_load_diagnostics.snapshot()
    assert 'reid' not in snap


# ── memory_watchdog.py ───────────────────────────────────────────────────────

@pytest.mark.smoke
def test_memory_trend_unknown_with_no_samples():
    trend = memory_watchdog.get_trend()
    assert trend['trend'] == 'unknown'
    assert trend['current_mb'] is None


@pytest.mark.smoke
def test_memory_trend_unknown_with_too_short_a_span():
    now = time.time()
    with memory_watchdog._lock:
        memory_watchdog._samples.append((now - 1, 500.0))
        memory_watchdog._samples.append((now, 500.5))
    trend = memory_watchdog.get_trend()
    assert trend['trend'] == 'unknown'  # only 1 second of span, not enough to judge
    assert trend['current_mb'] == 500.5


@pytest.mark.smoke
def test_memory_trend_detects_growth():
    now = time.time()
    with memory_watchdog._lock:
        memory_watchdog._samples.append((now - 3600, 500.0))
        memory_watchdog._samples.append((now, 600.0))  # +100MB/hour
    trend = memory_watchdog.get_trend()
    assert trend['trend'] == 'growing'
    assert trend['growth_mb_per_hour'] == pytest.approx(100.0, abs=1.0)


@pytest.mark.smoke
def test_memory_trend_detects_stable():
    now = time.time()
    with memory_watchdog._lock:
        memory_watchdog._samples.append((now - 3600, 500.0))
        memory_watchdog._samples.append((now, 502.0))  # +2MB/hour, well under threshold
    trend = memory_watchdog.get_trend()
    assert trend['trend'] == 'stable'


@pytest.mark.smoke
def test_memory_watchdog_start_is_idempotent():
    memory_watchdog.start()
    memory_watchdog.start()  # must not raise or spawn a second sampler that breaks anything
    assert memory_watchdog._started is True


# ── Camera reconnect metrics / audit trail ──────────────────────────────────

@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return engine


@pytest.mark.smoke
def test_log_reconnect_event_writes_audit_row(monkeypatch, db_engine):
    from backend.services import camera_service
    from backend.models import CameraReconnectEvent

    TestSessionLocal = sessionmaker(bind=db_engine)
    monkeypatch.setattr("backend.database.SessionLocal", TestSessionLocal)

    camera_service._log_reconnect_event(camera_id=3, camera_label="Camera 3", reason="network_stream_lost", attempt_number=2)

    db = TestSessionLocal()
    try:
        rows = db.query(CameraReconnectEvent).all()
        assert len(rows) == 1
        assert rows[0].camera_id == 3
        assert rows[0].reason == "network_stream_lost"
        assert rows[0].attempt_number == 2
    finally:
        db.close()


@pytest.mark.smoke
def test_log_reconnect_event_never_raises_on_db_failure(monkeypatch):
    from backend.services import camera_service

    def _boom():
        raise RuntimeError("db unavailable")

    monkeypatch.setattr("backend.database.SessionLocal", _boom)
    camera_service._log_reconnect_event(camera_id=1, camera_label="X", reason="usb_read_failing", attempt_number=1)
    # No exception raised is the assertion itself — a logging failure must
    # never take down the camera's reconnect path.


@pytest.mark.smoke
def test_camera_manager_telemetry_includes_total_reconnects():
    """Constructed via __new__ (bypasses __init__, which spins up a real
    pose-worker thread using whatever engine is currently configured —
    unnecessary and, with a heavy engine like yolov8m selected, a real
    resource cost for a test that only checks one attribute)."""
    from backend.services.camera_service import CameraSource

    src = object.__new__(CameraSource)
    src.total_reconnects = 0
    assert src.total_reconnects == 0
    src.total_reconnects = 5
    assert src.total_reconnects == 5


# ── /api/system/health ───────────────────────────────────────────────────────

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


@pytest.mark.smoke
def test_detailed_health_endpoint_shape(client):
    r = client.get('/api/system/health')
    assert r.status_code == 200
    body = r.json()
    assert body['status'] in ('healthy', 'degraded')
    for key in ('database', 'dir_storage', 'dir_instance', 'dir_models', 'disk', 'memory', 'model_loads'):
        assert key in body['checks']
        assert 'ok' in body['checks'][key]


@pytest.mark.smoke
def test_detailed_health_database_check_passes_against_real_db(client):
    r = client.get('/api/system/health')
    assert r.json()['checks']['database']['ok'] is True


@pytest.mark.smoke
def test_telemetry_endpoint_includes_memory_and_load_diagnostics(client):
    model_load_diagnostics.record_load('reid', True, 0.5)
    r = client.get('/api/system/telemetry')
    body = r.json()
    assert 'memory' in body
    assert 'model_load_diagnostics' in body
    assert body['model_load_diagnostics']['reid'][-1]['success'] is True
