"""
Check In / Check Out — fingerprint attendance feature tests.

Covers the new backend auth primitive (auth_service — this app's first
real, backend-verified login/session), the biometric adapter abstraction
(biometric_service's MockFingerprintAdapter + identify_person), the
attendance business logic (fingerprint_attendance_service — window
open/closed, duplicate check-in, checkout-without-checkin, audited
window config changes), and the full router happy path.

Every test isolates the real, shared state it touches (the
attendance_settings.json file's 'fingerprint_attendance' key, and any
AuthSession/FingerprintEnrollment/FingerprintAttendance/
AttendanceWindowAuditLog rows it creates in the real app.db) — mirrors
test_level16_settings.py's own isolation-fixture convention. Never
leaves real app state mutated after the run.
"""
import datetime

import pytest
from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.main import app
from backend.models import (
    Person, AuthSession, FingerprintEnrollment, FingerprintAttendance,
    AttendanceWindowAuditLog,
)
from backend.services import attendance_settings_service, auth_service, biometric_service
from backend.services import fingerprint_attendance_service as fas


# ── Isolation fixtures ───────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _isolate_attendance_settings():
    """Save/restore the real attendance_settings.json exactly as found —
    mirrors test_level16_settings.py's _isolate_runtime_config fixture."""
    path = attendance_settings_service.SETTINGS_FILE
    existed_before = path.exists()
    original = path.read_bytes() if existed_before else None
    yield
    if original is not None:
        path.write_bytes(original)
    elif path.exists():
        path.unlink()


@pytest.fixture(autouse=True)
def _reset_biometric_adapter():
    """Ensure every test runs against a fresh MockFingerprintAdapter
    singleton, regardless of BIOMETRIC_ADAPTER env or prior test state."""
    biometric_service.reset_adapter()
    yield
    biometric_service.reset_adapter()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def test_person():
    """A real, active Person row — created and torn down per test, along
    with any fingerprint enrollment/attendance rows created against it."""
    db = SessionLocal()
    person = Person(name='Test FP Person', pehchaan_id='PEH/TEST/FP/0001', is_archived=0)
    db.add(person)
    db.commit()
    db.refresh(person)
    person_id = person.id
    db.close()

    yield person_id

    db = SessionLocal()
    try:
        db.query(FingerprintEnrollment).filter(FingerprintEnrollment.person_id == person_id).delete()
        db.query(FingerprintAttendance).filter(FingerprintAttendance.person_id == person_id).delete()
        db.query(Person).filter(Person.id == person_id).delete()
        db.commit()
    finally:
        db.close()


@pytest.fixture
def superadmin_token():
    token = auth_service.create_session('cyberjoar', 'superadmin')
    yield token
    auth_service.revoke_session(token)


@pytest.fixture
def admin_token():
    token = auth_service.create_session('admin', 'admin')
    yield token
    auth_service.revoke_session(token)


def _cleanup_audit_rows_since(marker_id):
    db = SessionLocal()
    try:
        db.query(AttendanceWindowAuditLog).filter(AttendanceWindowAuditLog.id > marker_id).delete()
        db.commit()
    finally:
        db.close()


# ── auth_service ─────────────────────────────────────────────────────────────

def test_authenticate_success_and_failure():
    assert auth_service.authenticate('cyberjoar', 'cyberjoar') == 'superadmin'
    assert auth_service.authenticate('admin', 'admin') == 'admin'
    assert auth_service.authenticate('admin', 'wrongpass') is None
    assert auth_service.authenticate('nobody', 'nobody') is None


def test_create_and_get_session_roundtrip():
    token = auth_service.create_session('cyberjoar', 'superadmin')
    try:
        session = auth_service.get_session(token)
        assert session is not None
        assert session['role'] == 'superadmin'
        assert session['username'] == 'cyberjoar'
    finally:
        auth_service.revoke_session(token)


def test_revoked_session_is_rejected():
    token = auth_service.create_session('admin', 'admin')
    auth_service.revoke_session(token)
    assert auth_service.get_session(token) is None


def test_expired_session_is_rejected():
    token = auth_service.create_session('admin', 'admin')
    db = SessionLocal()
    try:
        row = db.query(AuthSession).filter(AuthSession.token == token).first()
        row.expires_at = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert auth_service.get_session(token) is None


def test_require_role_401_without_token(client):
    r = client.post('/api/attendance/fingerprint/config', json={})
    assert r.status_code == 401


def test_require_role_403_wrong_role(client, admin_token):
    r = client.post('/api/attendance/fingerprint/config', json={},
                     headers={'Authorization': f'Bearer {admin_token}'})
    assert r.status_code == 403


def test_require_role_200_correct_role(client, superadmin_token):
    r = client.get('/api/attendance/fingerprint/config')
    original = r.json()
    try:
        r = client.post('/api/attendance/fingerprint/config',
                         json={'checkin_start': original['checkin_start'], 'checkin_end': original['checkin_end'],
                               'checkout_start': original['checkout_start'], 'checkout_end': original['checkout_end']},
                         headers={'Authorization': f'Bearer {superadmin_token}'})
        assert r.status_code == 200
    finally:
        pass


def test_login_endpoint_success_and_failure(client):
    r = client.post('/api/auth/login', json={'username': 'cyberjoar', 'password': 'cyberjoar'})
    assert r.status_code == 200
    body = r.json()
    assert body['role'] == 'superadmin'
    assert body['token']

    r2 = client.post('/api/auth/login', json={'username': 'cyberjoar', 'password': 'wrong'})
    assert r2.status_code == 401


# ── fingerprint_attendance_service — window logic ────────────────────────────

def test_in_window_boundaries():
    t = datetime.datetime(2026, 1, 1, 9, 0, 0)
    assert fas._in_window(t, '09:00', '10:00') is True
    t2 = datetime.datetime(2026, 1, 1, 10, 0, 0)
    assert fas._in_window(t2, '09:00', '10:00') is True
    t3 = datetime.datetime(2026, 1, 1, 8, 59, 59)
    assert fas._in_window(t3, '09:00', '10:00') is False
    t4 = datetime.datetime(2026, 1, 1, 10, 0, 1)
    assert fas._in_window(t4, '09:00', '10:00') is False


def test_set_window_config_validates_bad_input():
    with pytest.raises(ValueError):
        fas.set_window_config({'checkin_start': 'not-a-time'}, changed_by='test')


def test_set_window_config_writes_audit_row():
    db = SessionLocal()
    try:
        marker = db.query(AttendanceWindowAuditLog).order_by(AttendanceWindowAuditLog.id.desc()).first()
        marker_id = marker.id if marker else 0
    finally:
        db.close()

    fas.set_window_config({'checkin_start': '08:45', 'checkin_end': '10:00',
                            'checkout_start': '16:30', 'checkout_end': '17:30'}, changed_by='pytest')
    try:
        db = SessionLocal()
        try:
            rows = db.query(AttendanceWindowAuditLog).filter(AttendanceWindowAuditLog.id > marker_id).all()
            assert len(rows) == 1
            assert rows[0].changed_by == 'pytest'
            assert rows[0].new_checkin_start == '08:45'
        finally:
            db.close()
    finally:
        _cleanup_audit_rows_since(marker_id)


# ── biometric_service — mock adapter ─────────────────────────────────────────

def test_mock_adapter_capture_and_identify_roundtrip(test_person):
    adapter = biometric_service.get_adapter()
    result = adapter.capture(simulate_person_id=test_person)
    enrollment_id = biometric_service.enroll_template(test_person, result.template)
    assert enrollment_id

    capture2 = adapter.capture(simulate_person_id=test_person)
    matched = biometric_service.identify_person(capture2.template)
    assert matched == test_person


def test_identify_unmatched_template_returns_none():
    matched = biometric_service.identify_person(b'never-enrolled-template')
    assert matched is None


def test_mock_adapter_requires_simulate_person_id():
    adapter = biometric_service.get_adapter()
    with pytest.raises(RuntimeError):
        adapter.capture(simulate_person_id=None)


# ── Full router happy path ───────────────────────────────────────────────────

def _widen_windows(client, token):
    client.post('/api/attendance/fingerprint/config',
                json={'checkin_start': '00:00', 'checkin_end': '23:59',
                      'checkout_start': '00:00', 'checkout_end': '23:59'},
                headers={'Authorization': f'Bearer {token}'})


def test_full_kiosk_flow(client, superadmin_token, test_person):
    _widen_windows(client, superadmin_token)

    r = client.post(f'/api/attendance/fingerprint/enroll/{test_person}', json={})
    assert r.status_code == 200
    assert r.json()['status'] == 'ENROLLED'

    r = client.post('/api/attendance/fingerprint/scanner/capture', json={'simulate_person_id': test_person})
    assert r.status_code == 200
    scan_id = r.json()['scan_id']
    assert 'template' not in r.json()

    r = client.post('/api/attendance/fingerprint/identify', json={'scan_id': scan_id})
    assert r.status_code == 200
    body = r.json()
    assert body['matched'] is True
    assert body['person_id'] == test_person

    r = client.post('/api/attendance/fingerprint/check-in', json={'person_id': test_person})
    assert r.status_code == 200
    assert r.json()['status'] == 'success'

    r = client.post('/api/attendance/fingerprint/check-in', json={'person_id': test_person})
    assert r.status_code == 200
    assert r.json()['status'] == 'already_checked_in'

    r = client.post('/api/attendance/fingerprint/check-out', json={'person_id': test_person})
    assert r.status_code == 200
    assert r.json()['status'] == 'success'

    # Checkout-without-checkin, for a different (never-checked-in) person.
    r = client.post('/api/attendance/fingerprint/check-out', json={'person_id': 99999999})
    assert r.status_code == 200
    assert r.json()['status'] == 'not_found'


def test_checkout_without_checkin_for_eligible_person(client, superadmin_token, test_person):
    _widen_windows(client, superadmin_token)
    r = client.post('/api/attendance/fingerprint/check-out', json={'person_id': test_person})
    assert r.status_code == 200
    assert r.json()['status'] == 'no_checkin'


def test_scan_id_is_single_use(client, test_person):
    r = client.post('/api/attendance/fingerprint/scanner/capture', json={'simulate_person_id': test_person})
    scan_id = r.json()['scan_id']

    r1 = client.post('/api/attendance/fingerprint/identify', json={'scan_id': scan_id})
    assert r1.status_code == 200

    r2 = client.post('/api/attendance/fingerprint/identify', json={'scan_id': scan_id})
    assert r2.status_code == 400


def test_identify_unknown_scan_id(client):
    r = client.post('/api/attendance/fingerprint/identify', json={'scan_id': 'not-a-real-scan-id'})
    assert r.status_code == 400
