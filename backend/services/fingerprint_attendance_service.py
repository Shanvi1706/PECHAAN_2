"""
fingerprint_attendance_service.py — the Check In/Check Out business
logic: window configuration (SuperAdmin-editable, audited) and the
actual check-in/check-out actions, with every rule enforced here,
server-side — never left for the frontend to decide (per the feature's
own explicit requirement).

Time-window comparisons reuse the exact UTC→local convention already
established in backend/routers/reports.py (a naive-UTC DB timestamp +
ATTENDANCE_TZ_OFFSET_MIN, default IST/+330) — duplicated here rather
than imported, since reports.py doesn't export these as a shared
utility and this keeps the two modules independently readable, the same
"self-contained, default literal duplicated" convention already used by
video_analysis/config.py's HandObjectConfig.
"""
import datetime
import os
from typing import Optional

from ..config import logger
from ..database import SessionLocal
from ..models import Person, FingerprintAttendance, AttendanceWindowAuditLog, FingerprintEnrollment
from . import attendance_settings_service


def _tz_offset_minutes() -> int:
    env = os.getenv('ATTENDANCE_TZ_OFFSET_MIN')
    if env is not None:
        try:
            return int(env)
        except ValueError:
            pass
    return 330   # IST (+5:30) — same default reports.py uses


_TZ_OFF = _tz_offset_minutes()


def _utc_now() -> datetime.datetime:
    return datetime.datetime.utcnow()


def _to_local(dt: datetime.datetime) -> datetime.datetime:
    return dt + datetime.timedelta(minutes=_TZ_OFF)


def _parse_hhmm(value: str) -> datetime.time:
    hh, mm = value.split(':')
    return datetime.time(hour=int(hh), minute=int(mm))


def _in_window(now_local: datetime.datetime, start_str: str, end_str: str) -> bool:
    now_t = now_local.time()
    start_t = _parse_hhmm(start_str)
    end_t = _parse_hhmm(end_str)
    return start_t <= now_t <= end_t


# ── Window configuration (SuperAdmin-editable, audited) ─────────────────────

def get_window_config() -> dict:
    cfg = attendance_settings_service.get_setting('fingerprint_attendance', default={})
    now_local = _to_local(_utc_now())
    return {
        'checkin_start': cfg.get('checkin_start'),
        'checkin_end': cfg.get('checkin_end'),
        'checkout_start': cfg.get('checkout_start'),
        'checkout_end': cfg.get('checkout_end'),
        'checkin_open': _in_window(now_local, cfg.get('checkin_start'), cfg.get('checkin_end')),
        'checkout_open': _in_window(now_local, cfg.get('checkout_start'), cfg.get('checkout_end')),
        'server_time': now_local.isoformat(),
    }


def set_window_config(new_config: dict, changed_by: str) -> dict:
    """Validates HH:MM formatting, persists via attendance_settings_service,
    and writes an audit row. Mirrors RuntimeManager._log_telemetry()'s
    "never let a logging failure block the actual change" pattern."""
    previous = attendance_settings_service.get_setting('fingerprint_attendance', default={})

    validated = {}
    for key in ('checkin_start', 'checkin_end', 'checkout_start', 'checkout_end'):
        if key in new_config and new_config[key] is not None:
            _parse_hhmm(str(new_config[key]))   # raises ValueError if malformed
            validated[key] = str(new_config[key])

    attendance_settings_service.save_settings({'fingerprint_attendance': validated})

    try:
        db = SessionLocal()
        try:
            db.add(AttendanceWindowAuditLog(
                changed_by=changed_by,
                previous_checkin_start=previous.get('checkin_start'),
                previous_checkin_end=previous.get('checkin_end'),
                previous_checkout_start=previous.get('checkout_start'),
                previous_checkout_end=previous.get('checkout_end'),
                new_checkin_start=validated.get('checkin_start', previous.get('checkin_start')),
                new_checkin_end=validated.get('checkin_end', previous.get('checkin_end')),
                new_checkout_start=validated.get('checkout_start', previous.get('checkout_start')),
                new_checkout_end=validated.get('checkout_end', previous.get('checkout_end')),
            ))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f'fingerprint_attendance: failed to write audit log: {e!r}')

    return get_window_config()


# ── Person info (for the "identity verified" screen) ────────────────────────

def _department(person: Person) -> str:
    return person.arm_service or person.group_hq or person.section or '—'


def person_info(person: Person) -> dict:
    return {
        'person_id': person.id,
        'name': person.name,
        'employee_id': person.pehchaan_id,
        'department': _department(person),
        'designation': person.appointment,
    }


def get_eligible_person(person_id: int) -> Optional[Person]:
    """Active (not archived) — the "eligible to check in" test. Whether
    they're actually *enrolled* is checked separately by
    biometric_service.identify_person(), since an eligible-but-unenrolled
    person simply never matches any capture."""
    db = SessionLocal()
    try:
        person = db.query(Person).filter(Person.id == person_id, Person.is_archived == 0).first()
        if person is None:
            return None
        db.expunge(person)
        return person
    finally:
        db.close()


# ── Check-in / check-out ─────────────────────────────────────────────────────

def check_in(person_id: int, device_id: Optional[str] = None) -> dict:
    person = get_eligible_person(person_id)
    if person is None:
        return {'status': 'not_found'}

    window = get_window_config()
    if not window['checkin_open']:
        return {
            'status': 'window_closed',
            'checkin_start': window['checkin_start'],
            'checkin_end': window['checkin_end'],
        }

    now_utc = _utc_now()
    today = _to_local(now_utc).date().isoformat()

    db = SessionLocal()
    try:
        existing = db.query(FingerprintAttendance).filter(
            FingerprintAttendance.person_id == person_id,
            FingerprintAttendance.date == today,
        ).first()
        if existing is not None and existing.check_in_time is not None:
            return {
                'status': 'already_checked_in',
                'name': person.name,
                'check_in_time': _to_local(existing.check_in_time).isoformat(),
            }

        if existing is None:
            existing = FingerprintAttendance(person_id=person_id, person_name=person.name, date=today)
            db.add(existing)
        existing.check_in_time = now_utc
        existing.device_id = device_id
        db.commit()

        return {
            'status': 'success',
            **person_info(person),
            'check_in_time': _to_local(now_utc).isoformat(),
        }
    finally:
        db.close()


def check_out(person_id: int, device_id: Optional[str] = None) -> dict:
    person = get_eligible_person(person_id)
    if person is None:
        return {'status': 'not_found'}

    window = get_window_config()
    if not window['checkout_open']:
        return {
            'status': 'window_closed',
            'checkout_start': window['checkout_start'],
            'checkout_end': window['checkout_end'],
        }

    now_utc = _utc_now()
    today = _to_local(now_utc).date().isoformat()

    db = SessionLocal()
    try:
        existing = db.query(FingerprintAttendance).filter(
            FingerprintAttendance.person_id == person_id,
            FingerprintAttendance.date == today,
        ).first()
        if existing is None or existing.check_in_time is None:
            return {'status': 'no_checkin'}
        if existing.check_out_time is not None:
            return {
                'status': 'already_checked_out',
                'name': person.name,
                'check_out_time': _to_local(existing.check_out_time).isoformat(),
            }

        existing.check_out_time = now_utc
        existing.device_id = device_id
        db.commit()

        return {
            'status': 'success',
            **person_info(person),
            'check_out_time': _to_local(now_utc).isoformat(),
        }
    finally:
        db.close()


def auto_mark(person_id: int, device_id: Optional[str] = None) -> dict:
    """The kiosk's only action: a finger was placed and identified as
    `person_id` — this decides check-in vs. check-out itself from
    today's existing attendance row and the current window state, so
    the frontend never has to ask "which button did they press". Mirrors
    the user's own spec: a person is marked in/out only when their scan
    falls inside the matching, server-computed window; anything else is
    a clear rejection, never a silent no-op."""
    person = get_eligible_person(person_id)
    if person is None:
        return {'status': 'not_found'}

    today = _to_local(_utc_now()).date().isoformat()
    db = SessionLocal()
    try:
        existing = db.query(FingerprintAttendance).filter(
            FingerprintAttendance.person_id == person_id,
            FingerprintAttendance.date == today,
        ).first()
        checked_in_at = existing.check_in_time if existing else None
        checked_out_at = existing.check_out_time if existing else None
    finally:
        db.close()

    if checked_out_at is not None:
        return {
            'status': 'already_checked_out',
            'name': person.name,
            'check_out_time': _to_local(checked_out_at).isoformat(),
        }

    window = get_window_config()

    if checked_in_at is not None:
        if window['checkout_open']:
            result = check_out(person_id, device_id=device_id)
            result['action'] = 'check-out'
            return result
        return {
            'status': 'already_checked_in',
            'name': person.name,
            'check_in_time': _to_local(checked_in_at).isoformat(),
        }

    if window['checkin_open']:
        result = check_in(person_id, device_id=device_id)
        result['action'] = 'check-in'
        return result

    if window['checkout_open']:
        # Checkout window is open, but this person never checked in today —
        # matches the user's own spec: never mark a check-out without a
        # matching check-in, regardless of which window is currently open.
        return {
            'status': 'no_checkin',
            'checkout_start': window['checkout_start'],
            'checkout_end': window['checkout_end'],
        }

    return {
        'status': 'window_closed',
        'checkin_start': window['checkin_start'],
        'checkin_end': window['checkin_end'],
        'checkout_start': window['checkout_start'],
        'checkout_end': window['checkout_end'],
    }


def get_roster(date: Optional[str] = None) -> list:
    """Every active person's attendance status for a given day (defaults
    to today, local time) — "who is checked in and who is not", per the
    kiosk's own dashboard requirement. Includes persons with no
    fingerprint enrollment too (flagged via `enrolled`), since "not
    checked in" should show the whole roster, not just who could
    possibly scan in."""
    if date is None:
        date = _to_local(_utc_now()).date().isoformat()

    db = SessionLocal()
    try:
        persons = db.query(Person).filter(Person.is_archived == 0).order_by(Person.name).all()
        enrolled_ids = {row[0] for row in db.query(FingerprintEnrollment.person_id).distinct().all()}
        attendance_by_person = {
            row.person_id: row
            for row in db.query(FingerprintAttendance).filter(FingerprintAttendance.date == date).all()
        }

        roster = []
        for p in persons:
            att = attendance_by_person.get(p.id)
            if att is not None and att.check_out_time is not None:
                status = 'checked_out'
            elif att is not None and att.check_in_time is not None:
                status = 'checked_in'
            else:
                status = 'not_checked_in'
            roster.append({
                'person_id': p.id,
                'name': p.name,
                'employee_id': p.pehchaan_id,
                'department': _department(p),
                'enrolled': p.id in enrolled_ids,
                'status': status,
                'check_in_time': _to_local(att.check_in_time).isoformat() if att and att.check_in_time else None,
                'check_out_time': _to_local(att.check_out_time).isoformat() if att and att.check_out_time else None,
            })
        return roster
    finally:
        db.close()


def list_history(person_id: Optional[int] = None, date: Optional[str] = None, limit: int = 200) -> list:
    db = SessionLocal()
    try:
        q = db.query(FingerprintAttendance)
        if person_id is not None:
            q = q.filter(FingerprintAttendance.person_id == person_id)
        if date is not None:
            q = q.filter(FingerprintAttendance.date == date)
        rows = q.order_by(FingerprintAttendance.date.desc(), FingerprintAttendance.id.desc()).limit(limit).all()
        return [
            {
                'id': r.id,
                'person_id': r.person_id,
                'person_name': r.person_name,
                'date': r.date,
                'check_in_time': _to_local(r.check_in_time).isoformat() if r.check_in_time else None,
                'check_out_time': _to_local(r.check_out_time).isoformat() if r.check_out_time else None,
                'auth_method': r.auth_method,
            }
            for r in rows
        ]
    finally:
        db.close()
