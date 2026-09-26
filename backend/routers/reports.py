"""
Attendance & reporting router.

Attendance model (rewritten for accuracy):
  Detection logs are timestamps of when a known face was seen. We reconstruct
  presence from them rather than counting rigid time-windows.

  1. All stored timestamps are UTC (DetectionLog.detected_at = utcnow). They are
     converted to LOCAL wall-clock before any hour-of-day comparison. This fixes
     the previous bug where a 09:00-IST arrival (03:30 UTC) fell outside the
     09:00–17:00 shift and counted as absent.

  2. Per person per day, detections are clustered into SESSIONS: a session is a
     run of detections whose consecutive gap is ≤ BREAK_GAP minutes. A gap larger
     than that is treated as a BREAK (person left and came back). Short gaps from
     intermittent recognition or brief network drops therefore do NOT fragment a
     continuous presence — a major accuracy improvement over 5-minute windows.

  3. Working time is the union of session spans clipped to the shift window.
     Break time is the in-shift time between sessions. Late / early-departure are
     measured from the actual first-in / last-out against the shift bounds.

Endpoints:
  GET /api/reports/attendance           — summary rows for a date range
  GET /api/reports/attendance/download  — CSV download
  GET /api/reports/inside-premises      — who is currently on the premises (live)
"""

import csv
import io
import os
import math
import datetime
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..config import logger
from ..database import get_session
from ..models import Person, DetectionLog, LatePermission
from ..services.attendance_settings_service import load_settings
from ..services.camera_store import load_cameras, VALID_CAMERA_TYPES
from ..services.person_status import has_required_details
from ..services.export_service import (
    NA_MARKER, PENDING_MARKER, MIL_ONLY_FIELDS, CIV_ONLY_FIELDS, DETAIL_FIELDS,
)
from ..services.work_zone_report_data import (
    get_work_zone_summary_by_person, get_current_work_zone_state_by_person,
    build_work_zone_summary_sentence,
)
from ..services.pdf_branding import (
    dmy as _dmy, LOGO_PATH as _LOGO_PATH, PDF_DARK as _PDF_DARK, PDF_LIGHT as _PDF_LIGHT, PDF_MID as _PDF_MID,
    generated_stamp as _shared_generated_stamp,
)

router = APIRouter(prefix='/api/reports', tags=['reports'])

# ── Settings (loaded from attendance_settings.json, fallback to env) ──────────

def _get_settings():
    """Load attendance settings, falling back to env var overrides."""
    s = load_settings()
    # Allow env vars to override file-based settings for backward compat.
    env_overrides = {
        'general': {
            'break_gap_min': int(os.getenv('ATTENDANCE_BREAK_GAP_MIN', '0')),
            'transit_buffer_min': int(os.getenv('ATTENDANCE_TRANSIT_BUFFER_MIN', '0')),
            'presence_timeout_min': int(os.getenv('PRESENCE_TIMEOUT_MIN', '0')),
            'grace_min': int(os.getenv('ATTENDANCE_GRACE_MIN', '0')),
            'tz_offset_min': int(os.getenv('ATTENDANCE_TZ_OFFSET_MIN', '0')),
            'late_cutoff_after_min': int(os.getenv('ATTENDANCE_LATE_CUTOFF_MIN', '0')),
        }
    }
    for group, overrides in env_overrides.items():
        for k, v in overrides.items():
            if v > 0:
                s.setdefault(group, {})[k] = v
    return s

_SETTINGS_CACHE = None
_SETTINGS_CACHE_TS = 0.0

def _settings():
    global _SETTINGS_CACHE, _SETTINGS_CACHE_TS
    now = datetime.datetime.utcnow().timestamp()
    # Refresh cache every 30 seconds to pick up API changes
    if _SETTINGS_CACHE is None or now - _SETTINGS_CACHE_TS > 30:
        _SETTINGS_CACHE = _get_settings()
        _SETTINGS_CACHE_TS = now
    return _SETTINGS_CACHE

def _get_opt(*keys, default=None):
    val = _settings()
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
    return val if val is not None else default

def BREAK_GAP_MIN():
    return _get_opt('general', 'break_gap_min', default=12)

def TRANSIT_BUFFER_MIN():
    return _get_opt('general', 'transit_buffer_min', default=30)

def PRESENCE_TIMEOUT_MIN():
    return _get_opt('general', 'presence_timeout_min', default=5)

def GRACE_MIN():
    return _get_opt('general', 'grace_min', default=15)

def CIVILIAN_DEDUCTION_AMOUNT():
    return _get_opt('civilians', 'deduction_amount', default=50)

def CIVILIAN_LATE_WINDOW_MIN():
    return _get_opt('civilians', 'late_window_min', default=15)

def ENTRY_START_TIME():
    """Shift start time from general section, fallback to civilians.shift_start."""
    v = _get_opt('general', 'entry_start_time', default='')
    return v if v else _get_opt('civilians', 'shift_start', default='09:00')

def LATE_CUTOFF_AFTER_MIN():
    """Minutes after shift start to mark late_cutoff, fallback to civilian last_entry_time offset."""
    v = _get_opt('general', 'late_cutoff_after_min', default=0)
    if v > 0:
        return v
    # backward compat: calculate from civilians.last_entry_time vs shift_start
    try:
        shift = _time_to_mins(_get_opt('civilians', 'shift_start', default='09:00'))
        last = _time_to_mins(_get_opt('civilians', 'last_entry_time', default='10:00'))
        return max(0, last - shift)
    except:
        return 60

def CIVILIAN_LAST_ENTRY_TIME():
    return _get_opt('civilians', 'last_entry_time', default='10:00')

def CIVILIAN_SHIFT_START():
    return _get_opt('civilians', 'shift_start', default='09:00')

# ── Camera type map ───────────────────────────────────────────────────────────

def _build_camera_type_map() -> dict:
    """Return {camera_label: camera_type} from cameras.json."""
    cams = load_cameras()
    return {cam['label']: cam.get('camera_type', 'both') for cam in cams}

def _camera_type(label: str) -> str:
    return _build_camera_type_map().get(label, 'both')


def _tz_offset_minutes() -> int:
    """Minutes to add to a naive-UTC timestamp to get local wall-clock time.

    Defaults to IST (+5:30 = 330 min). Auto-detecting from the server clock was
    unreliable: if the backend process runs in UTC, every detection got shifted
    ~5.5h out of the shift window, so attendance came back empty/absent and times
    displayed wrong. Override with the ATTENDANCE_TZ_OFFSET_MIN env var.
    """
    env = os.getenv('ATTENDANCE_TZ_OFFSET_MIN')
    if env is not None:
        try:
            return int(env)
        except ValueError:
            pass
    return 330   # IST (+5:30)


_TZ_OFF = _tz_offset_minutes()


def _to_local(dt: datetime.datetime) -> datetime.datetime:
    """Convert a naive-UTC DB timestamp to naive local wall-clock time."""
    return dt + datetime.timedelta(minutes=_TZ_OFF)


def _utc_now() -> datetime.datetime:
    return datetime.datetime.utcnow()


def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()


# ── formatting helpers ────────────────────────────────────────────────────────

def _fmt(minutes: int) -> str:
    minutes = int(round(minutes))
    if minutes <= 0:
        return '0h 00m'
    h, m = divmod(minutes, 60)
    return f'{h}h {m:02d}m'


def _hhmm(dt: datetime.datetime) -> str:
    return dt.strftime('%H:%M')


# Short form shown in report Rank columns (tight columns) — mirrors
# frontend/src/personnelData.js RANK_ABBR. The full rank name is what's
# actually stored; this is a display-only lookup.
_RANK_ABBR = {
    'General Officer':   'Gen',
    'Colonel':            'Col',
    'Lieutenant Colonel': 'Lt Col',
    'Major':              'Maj',
    'Captain':            'Capt',
    'Lieutenant':         'Lt',
    'Subedar Major':      'Sub Maj',
    'Subedar':            'Sub',
    'Naib Subedar':       'Nb Sub',
    'Havildar':           'Hav',
    'Naik':               'Nk',
    'Lance Naik':         'L/NK',
    'Sepoy':              'Sep',
}


def _rank_abbr(rank: str) -> str:
    if not rank:
        return ''
    return _RANK_ABBR.get(rank, rank)


def _time_to_mins(t_str: str) -> int:
    """'09:00' → 540"""
    try:
        h, m = map(int, t_str.split(':'))
        return h * 60 + m
    except (ValueError, AttributeError):
        return 540  # default 09:00


# Late-fee ladder caps out at 4 windows (09:15 / 09:30 / 09:45 / 10:00 → ₹200
# total with the default ₹50/window) — a civilian is never fined more than this
# in a single day, no matter how much later than 10 AM they actually arrive.
MAX_LATE_WINDOWS = 4


def _calculate_late_fee(entry_mins: int, person_type: str) -> dict:
    """
    Calculate late fee for civilians.

    Rules:
      - Only civilians get late fee calculation.
      - Grace period = GRACE_MIN() after shift start.
      - Late windows = each CIVILIAN_LATE_WINDOW_MIN() after grace ends, capped
        at MAX_LATE_WINDOWS (flat fine once the cap is hit, however late).
      - Each window costs CIVILIAN_DEDUCTION_AMOUNT().
      - If entry > cutoff time (ENTRY_START_TIME + LATE_CUTOFF_AFTER_MIN),
        person is "after cutoff".
      - Military persons are always exempt from late fee.

    Returns {is_late, late_mins, late_windows, late_amount, after_cutoff}.
    """
    result = {
        'is_late': False,
        'late_mins': 0,
        'late_windows': 0,
        'late_amount': 0,
        'after_cutoff': False,
    }

    # Only civilians get late fee
    if person_type != 'civilian':
        return result

    shift_start = _time_to_mins(ENTRY_START_TIME())
    grace_end = shift_start + GRACE_MIN()
    cutoff_time = shift_start + LATE_CUTOFF_AFTER_MIN()

    if entry_mins <= grace_end:
        return result

    late_mins = entry_mins - grace_end
    window_size = CIVILIAN_LATE_WINDOW_MIN()
    deduction = CIVILIAN_DEDUCTION_AMOUNT()
    late_windows = min(math.ceil(late_mins / window_size), MAX_LATE_WINDOWS) if window_size > 0 else 0

    return {
        'is_late': True,
        'late_mins': late_mins,
        'late_windows': late_windows,
        'late_amount': late_windows * deduction,
        'after_cutoff': entry_mins > cutoff_time,
    }


def _parse_dates(date, start, end):
    today = datetime.date.today()
    if date:
        d = datetime.date.fromisoformat(date)
        return d, d
    if start and end:
        return datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    return today, today


# ── session clustering ────────────────────────────────────────────────────────

def _cluster_sessions(times: list[datetime.datetime]) -> tuple[list[tuple], list[float]]:
    """
    Cluster sorted local datetimes into (start, end) session tuples.

    A new session starts whenever the gap to the previous detection exceeds
    BREAK_GAP_MIN(). Returns (sessions, break_gaps_minutes).
    """
    if not times:
        return [], []
    sessions, breaks = [], []
    s_start = prev = times[0]
    gap_threshold = BREAK_GAP_MIN()
    for t in times[1:]:
        gap = (t - prev).total_seconds() / 60.0
        if gap > gap_threshold:
            sessions.append((s_start, prev))
            breaks.append(gap)
            s_start = t
        prev = t
    sessions.append((s_start, prev))
    return sessions, breaks


def _directional_merge(sessions: list[tuple],
                       session_cam_types: list[list[str]],
                       transit_buffer: int) -> tuple[list[tuple], list[list[str]]]:
    """
    Merge adjacent sessions where the first session ends with an exit-camera
    detection and the next session starts with an entry-camera detection,
    provided the gap between them <= transit_buffer.

    This fixes the loophole: person detected on exit camera (Camera 4) then
    detected on entry cameras (Main Gate) within transit buffer should count
    as a single exit event, NOT a new entry.

    Returns (merged_sessions, merged_cam_types).
    """
    if len(sessions) <= 1:
        return sessions, session_cam_types

    merged_sessions = [sessions[0]]
    merged_types = [session_cam_types[0]]

    for i in range(1, len(sessions)):
        prev_session = merged_sessions[-1]
        curr_session = sessions[i]
        prev_types = merged_types[-1]
        curr_types = session_cam_types[i]

        gap = (curr_session[0] - prev_session[1]).total_seconds() / 60.0

        # Check: prev session ends with exit camera, curr starts with entry camera
        prev_ends_with_exit = any(ct == 'exit' for ct in prev_types)
        curr_starts_with_entry = any(ct == 'entry' for ct in curr_types)

        should_merge = (
            prev_ends_with_exit
            and curr_starts_with_entry
            and gap <= transit_buffer
        )

        if should_merge:
            # Merge: extend the previous session end to the current session end
            merged_sessions[-1] = (prev_session[0], curr_session[1])
            merged_types[-1] = prev_types + curr_types
        else:
            merged_sessions.append(curr_session)
            merged_types.append(curr_types)

    return merged_sessions, merged_types


def _merge_unconfirmed_gaps(sessions: list[tuple],
                            session_cam_types: list[list[str]],
                            has_exit_camera: bool) -> tuple[list[tuple], list[list[str]]]:
    """
    Merge a session into the next one whenever there is no evidence the person
    ever left in between — i.e. the earlier session contains no 'exit'-type
    camera detection at all.

    Rationale: with only gate (entry) cameras plus a single inside (exit)
    camera, a long gap with no exit-camera hit means we simply never saw the
    person leave — they were most likely still on the premises the whole time
    (e.g. seen at the gate at 09:38, not seen again until 15:55). Only applies
    when at least one camera is configured as 'exit' — orgs with no directional
    cameras keep the original conservative (gap = break) behaviour.
    """
    if not has_exit_camera or len(sessions) <= 1:
        return sessions, session_cam_types

    merged_sessions = [sessions[0]]
    merged_types = [session_cam_types[0]]

    for i in range(1, len(sessions)):
        prev_types = merged_types[-1]
        if not any(ct == 'exit' for ct in prev_types):
            merged_sessions[-1] = (merged_sessions[-1][0], sessions[i][1])
            merged_types[-1] = prev_types + session_cam_types[i]
        else:
            merged_sessions.append(sessions[i])
            merged_types.append(session_cam_types[i])

    return merged_sessions, merged_types


def _overlap_mins(a_start, a_end, b_start, b_end) -> float:
    """Minutes of overlap between [a_start,a_end] and [b_start,b_end]."""
    lo = max(a_start, b_start)
    hi = min(a_end, b_end)
    return max(0.0, (hi - lo).total_seconds() / 60.0)


def _build_day_record(emp, day, times, cam_types, shift_start_dt, shift_end_dt,
                      shift_start_mins, shift_end_mins, total_shift_mins,
                      has_exit_camera=False) -> dict:
    """Compute one (employee, day) attendance record from local detection times."""
    if not times:
        return _absent_record(emp, day, total_shift_mins)

    ptype = emp.person_type or ''

    # Sort by time, keeping camera types aligned
    paired = sorted(zip(times, cam_types), key=lambda x: x[0])
    if not paired:
        return _absent_record(emp, day, total_shift_mins)

    sorted_times = [t for t, _ in paired]
    sorted_types = [ct for _, ct in paired]

    first_in = sorted_times[0]
    last_out = sorted_times[-1]

    # Standard session clustering
    sessions, break_gaps = _cluster_sessions(sorted_times)

    # Get camera types for each session
    session_types = []
    type_idx = 0
    for s_start, s_end in sessions:
        s_types = []
        while type_idx < len(sorted_times) and sorted_times[type_idx] <= s_end:
            s_types.append(sorted_types[type_idx])
            type_idx += 1
        session_types.append(s_types)

    # Directional merge: merge sessions where exit→entry within transit buffer
    transit_buf = TRANSIT_BUFFER_MIN()
    if transit_buf > 0:
        sessions, session_types = _directional_merge(sessions, session_types, transit_buf)

    # No exit-camera sighting between two sessions ⇒ no evidence the person
    # left — assume continued presence rather than an unverified break.
    sessions, session_types = _merge_unconfirmed_gaps(sessions, session_types, has_exit_camera)

    # Recalculate first_in / last_out after merge
    if sessions:
        first_in = sessions[0][0]
        last_out = sessions[-1][1]

    # Active working time = session spans clipped to the shift (excludes breaks).
    working_mins = round(sum(
        _overlap_mins(s, e, shift_start_dt, shift_end_dt) for s, e in sessions
    ))

    # Present span = first arrival → last departure, clipped to the shift.
    in_first = max(first_in, shift_start_dt)
    in_last  = min(last_out, shift_end_dt)
    present_span = round(max(0.0, (in_last - in_first).total_seconds() / 60.0))
    break_mins   = max(0, present_span - working_mins)

    ci_mins = first_in.hour * 60 + first_in.minute
    co_mins = last_out.hour * 60 + last_out.minute

    grace = GRACE_MIN()
    late_mins = max(0, ci_mins - shift_start_mins)
    is_late   = late_mins > grace
    early_mins = max(0, shift_end_mins - co_mins)
    is_early   = early_mins > grace

    # Late fee calculation (civilians only)
    late_fee = _calculate_late_fee(ci_mins, ptype)

    expected = total_shift_mins or 1
    ratio    = min(present_span, total_shift_mins) / expected
    attendance_pct = round(min(100.0, 100.0 * present_span / expected), 1)

    # Status classification: anyone with a real (≥2-detection) session that
    # day is "present" (or a late variant) regardless of how many hours that
    # session actually spans — lateness is a separate, additive flag (fine +
    # red highlight), not a demotion to Half Day / Short Attendance.
    # `attendance_pct` above still reports the hours-worked ratio as an FYI
    # metric; it no longer decides the status bucket. Short Attendance is
    # reserved for days with only a single, unconfirmed detection.
    has_real_session = len(sorted_times) >= 2
    if has_real_session:
        if is_late:
            if late_fee['after_cutoff'] and ptype == 'civilian':
                status = 'late_cutoff'
            else:
                status = 'late_arrival'
        else:
            status = 'present'
    else:
        status = 'short_attendance'

    deficit_mins = max(0, total_shift_mins - present_span)

    sess_out = []
    for s, e in sessions:
        dur = round((e - s).total_seconds() / 60.0)
        sess_out.append({
            'in':            _hhmm(s),
            'out':           _hhmm(e),
            'duration_mins': dur,
            'duration_str':  _fmt(dur),
        })

    return {
        'date':              day.isoformat(),
        'day_name':          day.strftime('%A'),
        'person_id':         emp.id,
        'person_name':       emp.name,
        'entry_time':        _hhmm(first_in),
        'exit_time':         _hhmm(last_out),
        'working_mins':      working_mins,
        'present_span_mins': present_span,
        'non_working_mins':  deficit_mins,
        'total_shift_mins':  total_shift_mins,
        'working_str':       _fmt(working_mins),
        'present_span_str':  _fmt(present_span),
        'non_working_str':   _fmt(deficit_mins),
        # Late / early
        'late_mins':         late_mins,
        'late_str':          _fmt(late_mins),
        'is_late':           is_late,
        'early_departure_mins': early_mins,
        'early_departure_str':  _fmt(early_mins),
        'is_early_departure':   is_early,
        'break_mins':        break_mins,
        'break_str':         _fmt(break_mins),
        'attendance_pct':    attendance_pct,
        # Late fee fields (civilians)
        'late_fee':          late_fee,
        # Back-compat fields used by the frontend
        'duration_minutes':  working_mins,
        'duration_str':      _fmt(working_mins),
        'expected_minutes':  total_shift_mins,
        'sessions':          sess_out,
        'session_count':     len(sess_out),
        'status':            status,
        'on_time':           not is_late,
        'is_defaulter':      status not in ('present',),
        'deficit_str':       _fmt(deficit_mins),
        'notes':             _build_notes(is_late, late_mins, is_early, early_mins,
                                          len(sess_out), break_mins, deficit_mins,
                                          late_fee),
        # Person metadata
        'rank':        emp.rank or '',
        'unit':        emp.unit or '',
        'section':     emp.section or '',
        'group_hq':    emp.group_hq or '',
        'arm_service': emp.arm_service or '',
        'category':    emp.category or '',
        'person_type': ptype,
        'appointment': emp.appointment or '',
        'trade':       emp.trade or '',
        'personnel_class': emp.personnel_class or '',
        'branch':      emp.branch or '',
        'college':     emp.college or '',
        'phone':       emp.phone or '',
        'number':      emp.regimental_number or emp.personal_number or '',
        '_needs_details': not has_required_details(emp),
    }


def _absent_record(emp, day, total_shift_mins) -> dict:
    return {
        'date':              day.isoformat(),
        'day_name':          day.strftime('%A'),
        'person_id':         emp.id,
        'person_name':       emp.name,
        'entry_time':        None,
        'exit_time':         None,
        'working_mins':      0,
        'non_working_mins':  total_shift_mins,
        'total_shift_mins':  total_shift_mins,
        'working_str':       _fmt(0),
        'non_working_str':   _fmt(total_shift_mins),
        'late_mins':         0,    'late_str': _fmt(0), 'is_late': False,
        'early_departure_mins': 0, 'early_departure_str': _fmt(0),
        'is_early_departure': False,
        'break_mins':        0,    'break_str': _fmt(0),
        'attendance_pct':    0.0,
        'late_fee':          {'is_late': False, 'late_mins': 0, 'late_windows': 0, 'late_amount': 0, 'after_cutoff': False},
        'duration_minutes':  0,    'duration_str': _fmt(0),
        'expected_minutes':  total_shift_mins,
        'sessions':          [],   'session_count': 0,
        'status':            'absent',
        'on_time':           False,
        'is_defaulter':      True,
        'deficit_str':       _fmt(total_shift_mins),
        'notes':             'No detection logs',
        # Person metadata
        'rank':        emp.rank or '',
        'unit':        emp.unit or '',
        'section':     emp.section or '',
        'group_hq':    emp.group_hq or '',
        'arm_service': emp.arm_service or '',
        'category':    emp.category or '',
        'person_type': emp.person_type or '',
        'appointment': emp.appointment or '',
        'trade':       emp.trade or '',
        'personnel_class': emp.personnel_class or '',
        'branch':      emp.branch or '',
        'college':     emp.college or '',
        'phone':       emp.phone or '',
        'number':      emp.regimental_number or emp.personal_number or '',
        '_needs_details': not has_required_details(emp),
    }


def _build_notes(is_late, late_mins, is_early, early_mins,
                 session_count, break_mins, deficit_mins,
                 late_fee: dict = None) -> str:
    parts = []
    if is_late:
        parts.append(f'Late by {_fmt(late_mins)}')
    if late_fee and late_fee.get('is_late'):
        if late_fee['after_cutoff']:
            parts.append('Came after 10 AM')
        if late_fee['late_amount'] > 0:
            parts.append(f'Fine: ₹{late_fee["late_amount"]} ({late_fee["late_windows"]}×15 min)')
    if is_early:
        parts.append(f'Left {_fmt(early_mins)} early')
    if break_mins > 0:
        parts.append(f'Breaks {_fmt(break_mins)}')
    if session_count > 1:
        parts.append(f'{session_count} sessions (out {session_count - 1}×)')
    if deficit_mins > 0 and not (is_late or is_early):
        parts.append(f'Short {_fmt(deficit_mins)}')
    return '; '.join(parts) if parts else '—'


def _apply_late_permissions(db, records, start_date, end_date) -> None:
    """
    Attach late-permission status to each record and zero the fine for APPROVED
    (person, date) pairs. Mutates `records` in place; every record gains a
    `permission` key (dict or None).
    """
    if not records:
        return
    # SQLite reuses a deleted person's id for the next person created, so a
    # LatePermission row whose person no longer exists must never be matched —
    # otherwise a stale approved waiver could be misattributed to whoever
    # later inherits that id. `delete_person` also cleans these up on delete;
    # this join is a structural backstop in case a row is ever orphaned anyway.
    perms = (
        db.query(LatePermission)
        .join(Person, LatePermission.person_id == Person.id)
        .filter(LatePermission.date >= start_date.isoformat(),
                LatePermission.date <= end_date.isoformat())
        .all()
    )
    # Prefer an approved permission, else pending, else rejected, per (person, date).
    _rank = {'approved': 3, 'pending': 2, 'rejected': 1}
    by_key: dict = {}
    for lp in perms:
        key = (lp.person_id, lp.date)
        cur = by_key.get(key)
        if cur is None or _rank.get(lp.status, 0) > _rank.get(cur.status, 0):
            by_key[key] = lp

    for r in records:
        lp = by_key.get((r['person_id'], r['date']))
        if not lp:
            r['permission'] = None
            continue
        r['permission'] = {
            'id': lp.id, 'status': lp.status,
            'reason': lp.reason, 'proof_path': lp.proof_path,
        }
        lf = r.get('late_fee') or {}
        if lp.status == 'approved' and lf.get('late_amount', 0) > 0:
            r['late_fee'] = {**lf, 'late_amount': 0, 'waived': True}
            # Rebuild notes without the now-waived fine line, then flag the waiver.
            notes = _build_notes(
                r['is_late'], r['late_mins'], r['is_early_departure'],
                r['early_departure_mins'], r['session_count'], r['break_mins'],
                r['non_working_mins'], r['late_fee'],
            )
            r['notes'] = 'Fine waived (permission)' if notes == '—' else notes + '; Fine waived (permission)'


_ZERO_ZONE_SUMMARY = {
    "working_seconds": 0.0, "idle_seconds": 0.0, "waiting_seconds": 0.0,
    "tool_labels": [], "interaction_count": 0, "flags": [],
}


def _attach_work_zone_data(records, db, start_date: datetime.date, end_date: datetime.date) -> None:
    """Phase 5: attach WORKING/IDLE/WAITING zone time + tool-interaction
    flags to each attendance record, keyed by person_id, aggregated over
    the whole [start_date, end_date] range (one query, not per-row).
    Mutates `records` in place; every record gains
    `zone_working_seconds`/`zone_idle_seconds`/`zone_waiting_seconds`/
    `zone_flags`. A person with no zone-tracked activity in the range
    gets all-zero values — expected (not camera-tracked at a station),
    not an error."""
    if not records:
        return
    person_ids = {r['person_id'] for r in records if r.get('person_id') is not None}
    if not person_ids:
        for r in records:
            r.update({
                'zone_working_seconds': 0.0, 'zone_idle_seconds': 0.0,
                'zone_waiting_seconds': 0.0, 'zone_flags': [], 'zone_tool_labels': [],
            })
        return
    range_start_local = datetime.datetime.combine(start_date, datetime.time.min)
    range_end_local = datetime.datetime.combine(end_date + datetime.timedelta(days=1), datetime.time.min)
    tz_delta = datetime.timedelta(minutes=_TZ_OFF)
    epoch_from = (range_start_local - tz_delta).replace(tzinfo=datetime.timezone.utc).timestamp()
    epoch_to = (range_end_local - tz_delta).replace(tzinfo=datetime.timezone.utc).timestamp()

    summary_by_person = get_work_zone_summary_by_person(db, person_ids, epoch_from, epoch_to)
    for r in records:
        summary = summary_by_person.get(r.get('person_id'), _ZERO_ZONE_SUMMARY)
        r['zone_working_seconds'] = summary['working_seconds']
        r['zone_idle_seconds'] = summary['idle_seconds']
        r['zone_waiting_seconds'] = summary['waiting_seconds']
        r['zone_flags'] = summary['flags']
        r['zone_tool_labels'] = summary['tool_labels']


def _mil_civ_flags(records) -> tuple:
    """Whether the reported set includes any Military / Civilian personnel —
    used to drop columns that would otherwise be blank for every row (a
    Civilian-only report has no Rank/Arm-Service/Unit, and vice versa)."""
    has_mil = any((r['person_type'] or 'military') != 'civilian' for r in records)
    has_civ = any((r['person_type'] or '') == 'civilian' for r in records)
    return has_mil, has_civ


def _attn_val(r: dict, key: str, mixed: bool):
    """Same NA / 'Not entered yet' convention as the Personnel Directory
    export: a field that doesn't apply to this row's type shows NA_MARKER; one
    that applies but was never filled in (person is still pending_details)
    shows PENDING_MARKER instead of a plain blank."""
    is_civ = (r.get('person_type') or '') == 'civilian'
    if mixed and ((key in MIL_ONLY_FIELDS and is_civ) or (key in CIV_ONLY_FIELDS and not is_civ)):
        return NA_MARKER
    v = r.get(key) or ''
    if not v and key in DETAIL_FIELDS and r.get('_needs_details'):
        return PENDING_MARKER
    return v


# Phase 5: shared (label, lambda) columns appended to both the attendance
# and premises column lists — WORKING/IDLE/WAITING zone time (from
# machine-zone presence, distinct from this file's own working/break
# attendance concept) + tool-interaction flags, attached per-record by
# `_attach_work_zone_data()`. Zone seconds are stored on the record in
# seconds; `_fmt()` here takes minutes, hence the /60.
_ZONE_COLUMNS = [
    ('Zone Working', lambda r: _fmt(r.get('zone_working_seconds', 0) / 60)),
    ('Zone Idle',     lambda r: _fmt(r.get('zone_idle_seconds', 0) / 60)),
    ('Zone Waiting',  lambda r: _fmt(r.get('zone_waiting_seconds', 0) / 60)),
    ('Zone Flags',    lambda r: ', '.join(r.get('zone_flags') or []) or '—'),
]


def _attn_rank(r: dict, mixed: bool):
    v = _attn_val(r, 'rank', mixed)
    return v if v in (NA_MARKER, PENDING_MARKER) else _rank_abbr(v)


def _attendance_columns(records) -> list:
    """Person-metadata columns for the attendance CSV, adapted to whichever
    personnel type(s) are actually present in the filtered report — mirrors
    the Register.jsx Type branching (Military: Rank/Arm-Service/Unit;
    Civilian: Group/Class/Trade)."""
    has_mil, has_civ = _mil_civ_flags(records)
    mixed = has_mil and has_civ
    cols = [
        ('Date',     lambda r: _dmy(r['date'])),
        ('Day',      lambda r: r['day_name']),
        ('Type',     lambda r: (r['person_type'] or '').title()),
    ]
    if has_mil:
        cols.append(('Rank', lambda r: _attn_rank(r, mixed)))
    cols += [
        ('Employee', lambda r: r['person_name']),
        ('No.',      lambda r: _attn_val(r, 'number', mixed)),
        ('Category', lambda r: _attn_val(r, 'category', mixed)),
    ]
    if has_mil:
        cols += [
            ('Arm/Svc', lambda r: _attn_val(r, 'arm_service', mixed)),
            ('Unit',    lambda r: _attn_val(r, 'unit', mixed)),
        ]
    cols.append(('Appointment/Designation', lambda r: _attn_val(r, 'appointment', mixed)))
    if has_civ:
        cols += [
            ('Group/HQ', lambda r: _attn_val(r, 'group_hq', mixed)),
            ('Class',    lambda r: _attn_val(r, 'personnel_class', mixed)),
            ('Trade',    lambda r: _attn_val(r, 'trade', mixed)),
        ]
    cols.append(('Section', lambda r: _attn_val(r, 'section', mixed)))
    cols += _ZONE_COLUMNS
    return cols


# ── main calculation ───────────────────────────────────────────────────────────

def _calc_attendance(
    db: Session,
    start_date: datetime.date,
    end_date:   datetime.date,
    shift_start_h:  int  = 9,
    shift_end_h:    int  = 17,
    skip_weekends:  bool = True,
    person_id: Optional[int] = None,
    person_type_f:   Optional[str] = None,
    unit_f:          Optional[str] = None,
    section_f:       Optional[str] = None,
    group_hq_f:      Optional[str] = None,
    rank_f:          Optional[str] = None,
    arm_service_f:   Optional[str] = None,
    category_f:      Optional[str] = None,
    trade_f:         Optional[str] = None,
    appointment_f:   Optional[str] = None,  # military Appointment, or civilian Designation
    personnel_class_f: Optional[str] = None,  # civilian NIP / IP
) -> dict:
    q = db.query(Person).filter(Person.is_archived == 0)
    if person_id is not None:
        q = q.filter(Person.id == person_id)
    if person_type_f:
        q = q.filter(Person.person_type == person_type_f)
    if unit_f:
        q = q.filter(Person.unit == unit_f)
    if section_f:
        q = q.filter(Person.section == section_f)
    if group_hq_f:
        q = q.filter(Person.group_hq == group_hq_f)
    if rank_f:
        q = q.filter(Person.rank == rank_f)
    if arm_service_f:
        q = q.filter(Person.arm_service == arm_service_f)
    if category_f:
        q = q.filter(Person.category == category_f)
    if trade_f:
        q = q.filter(Person.trade == trade_f)
    if appointment_f:
        q = q.filter(Person.appointment == appointment_f)
    if personnel_class_f:
        q = q.filter(Person.personnel_class == personnel_class_f)
    employees = q.order_by(Person.name).all()

    shift_start_mins = shift_start_h * 60
    shift_end_mins   = shift_end_h   * 60
    total_shift_mins = max(0, shift_end_mins - shift_start_mins)

    shift = {
        'start':          f'{shift_start_h:02d}:00',
        'end':            f'{shift_end_h % 24:02d}:00',
        'expected_hours': shift_end_h - shift_start_h,
        'break_gap_mins': BREAK_GAP_MIN,
        'grace_mins':     GRACE_MIN(),
    }

    if not employees:
        return {
            'employees': 0,
            'date_range': {'start': start_date.isoformat(), 'end': end_date.isoformat()},
            'shift': shift,
            'summary': {'total_present': 0, 'total_absent': 0, 'total_defaulters': 0,
                        'avg_working_hours': 0.0, 'avg_attendance_pct': 0.0,
                        'total_late': 0, 'total_early_departure': 0},
            'records': [],
        }

    emp_ids = [e.id for e in employees]
    # Widen the UTC query by a day on each side so local-date bucketing near
    # midnight isn't truncated by the UTC offset.
    start_dt = datetime.datetime.combine(start_date, datetime.time.min) - datetime.timedelta(days=1)
    end_dt   = datetime.datetime.combine(end_date,   datetime.time.max) + datetime.timedelta(days=1)

    logs = (
        db.query(DetectionLog.person_id, DetectionLog.detected_at, DetectionLog.camera_source)
        .filter(
            DetectionLog.person_id.in_(emp_ids),
            DetectionLog.status.in_(['known', 'uncertain']),
            DetectionLog.detected_at >= start_dt,
            DetectionLog.detected_at <= end_dt,
        )
        .all()
    )

    cam_type_map = _build_camera_type_map()
    has_exit_camera = any(ct == 'exit' for ct in cam_type_map.values())

    # (person_id, local_date) → [(local_datetime, camera_type)]
    presence: dict = defaultdict(list)
    for pid, ts, cam in logs:
        lt = _to_local(ts)
        ct = cam_type_map.get(cam, 'both')
        presence[(pid, lt.date())].append((lt, ct))

    records = []
    single_day = (start_date == end_date)
    current = start_date
    while current <= end_date:
        # Skip weekends only for multi-day ranges. A single-day query (e.g. the
        # "Today" view) must always show, even on a Saturday/Sunday — otherwise
        # the report looks empty on weekends.
        if skip_weekends and not single_day and current.weekday() >= 5:
            current += datetime.timedelta(days=1)
            continue

        day_start = datetime.datetime.combine(current, datetime.time.min)
        shift_start_dt = day_start + datetime.timedelta(hours=shift_start_h)
        shift_end_dt   = day_start + datetime.timedelta(hours=shift_end_h)

        for emp in employees:
            items = presence.get((emp.id, current), [])
            times = [t for t, _ in items]
            cam_types = [ct for _, ct in items]
            records.append(_build_day_record(
                emp, current, times, cam_types, shift_start_dt, shift_end_dt,
                shift_start_mins, shift_end_mins, total_shift_mins,
                has_exit_camera=has_exit_camera,
            ))
        current += datetime.timedelta(days=1)

    # Phase 5: WORKING/IDLE/WAITING zone time + tool-interaction flags, per
    # person, aggregated over the WHOLE report range (item 2's own wording,
    # not per-day) — same one-query-for-the-range shape as everywhere else
    # this pattern is used, then repeated onto every day-row for that
    # person, same convention as person-level facts (Rank, Category, ...)
    # _attendance_columns() already repeats across every day-row.
    _attach_work_zone_data(records, db, start_date, end_date)

    # ── Late-permission waivers ───────────────────────────────────────────────
    # An APPROVED late permission for (person, date) waives that day's fine
    # (fines are computed on the fly and never stored). We also attach the
    # permission's status to the record so the Attendance report can show
    # Pending requests with Approve/Reject controls.
    _apply_late_permissions(db, records, start_date, end_date)

    present_recs = [r for r in records if r['status'] in ('present', 'late_arrival', 'late_cutoff')]
    absent_recs  = [r for r in records if r['status'] == 'absent']
    default_recs = [r for r in records if r['is_defaulter']]
    cutoff_recs  = [r for r in records if r['status'] == 'late_cutoff']
    late_recs    = [r for r in records if r['is_late'] or r['status'] == 'late_cutoff']
    active       = [r for r in records if r['working_mins'] > 0]
    avg_h  = round(sum(r['working_mins'] for r in active) / len(active) / 60, 1) if active else 0.0
    avg_pct = round(sum(r['attendance_pct'] for r in active) / len(active), 1) if active else 0.0
    total_fine = sum(r.get('late_fee', {}).get('late_amount', 0) for r in records)

    return {
        'employees':  len(employees),
        'date_range': {'start': start_date.isoformat(), 'end': end_date.isoformat()},
        'shift':      shift,
        'summary': {
            'total_present':        len(present_recs),
            'total_absent':         len(absent_recs),
            'total_defaulters':     len(default_recs),
            'total_late_cutoff':    len(cutoff_recs),
            'avg_working_hours':    avg_h,
            'avg_attendance_pct':   avg_pct,
            'total_late':           len(late_recs),
            'total_early_departure': sum(1 for r in records if r['is_early_departure']),
            'total_fine':           total_fine,
        },
        'records': records,
    }


# ── endpoints ──────────────────────────────────────────────────────────────────

@router.get('/attendance')
async def get_attendance(
    date:          Optional[str] = Query(None),
    start:         Optional[str] = Query(None),
    end:           Optional[str] = Query(None),
    shift_start:   int           = Query(9,  ge=0, le=23),
    shift_end:     int           = Query(17, ge=1, le=24),
    skip_weekends: bool          = Query(True),
    person_id:     Optional[int] = Query(None),
    person_type:   Optional[str] = Query(None),
    unit:          Optional[str] = Query(None),
    section:       Optional[str] = Query(None),
    group_hq:      Optional[str] = Query(None),
    rank:          Optional[str] = Query(None),
    arm_service:   Optional[str] = Query(None),
    category:      Optional[str] = Query(None),
    trade:         Optional[str] = Query(None),
    appointment:   Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    s, e = _parse_dates(date, start, end)
    if (e - s).days > 31:
        raise HTTPException(400, 'Date range cannot exceed 31 days')
    if shift_end <= shift_start:
        raise HTTPException(400, 'shift_end must be after shift_start')
    return _calc_attendance(db, s, e, shift_start, shift_end, skip_weekends, person_id,
                            person_type, unit, section, group_hq, rank, arm_service, category,
                            trade, appointment, personnel_class)


@router.get('/late-fee-summary')
async def late_fee_summary(
    start: Optional[str] = Query(None),
    end:   Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Per-person late-fee totals over a custom date range (default: 1st of the
    current month → today). Powers the public Late Fee Calculator on Data Log.

    Returns each fined person with their total fine and a per-day breakdown,
    plus the grand total across everyone. Approved late-permission waivers are
    already applied inside _calc_attendance, so waived days contribute ₹0 and a
    fully-waived person drops out of the list.
    """
    today = datetime.date.today()
    try:
        s = datetime.date.fromisoformat(start) if start else today.replace(day=1)
        e = datetime.date.fromisoformat(end)   if end   else today
    except ValueError:
        raise HTTPException(400, 'Invalid start/end date (expected YYYY-MM-DD)')
    if e < s:
        raise HTTPException(400, 'end must be on or after start')
    if (e - s).days > 366:
        raise HTTPException(400, 'Date range cannot exceed 366 days')

    data = _calc_attendance(db, s, e, 9, 17, False, None)

    persons: dict = {}
    for r in data['records']:
        lf  = r.get('late_fee') or {}
        amt = lf.get('late_amount', 0) or 0
        if amt <= 0:
            continue
        pid = r['person_id']
        p = persons.get(pid)
        if p is None:
            p = persons[pid] = {
                'person_id':   pid,
                'person_name': r['person_name'],
                'person_type': r['person_type'],
                'number':      r['number'],
                'total_fine':  0,
                'late_days':   [],
                # Phase 5: same whole-range zone totals _calc_attendance
                # already attached to every day-row for this person.
                'zone_working_seconds': r.get('zone_working_seconds', 0.0),
                'zone_idle_seconds':    r.get('zone_idle_seconds', 0.0),
                'zone_waiting_seconds': r.get('zone_waiting_seconds', 0.0),
                'zone_flags':           r.get('zone_flags', []),
            }
        p['total_fine'] += amt
        p['late_days'].append({
            'date':         r['date'],
            'entry_time':   r['entry_time'],
            'late_mins':    r['late_mins'],
            'late_str':     r['late_str'],
            'late_amount':  amt,
            'after_cutoff': lf.get('after_cutoff', False),
        })

    persons_list = sorted(persons.values(), key=lambda p: -p['total_fine'])
    grand_total  = sum(p['total_fine'] for p in persons_list)

    return {
        'start': s.isoformat(),
        'end':   e.isoformat(),
        'grand_total_fine': grand_total,
        'persons': persons_list,
    }


@router.get('/inside-premises')
async def inside_premises(db: Session = Depends(get_db)):
    """
    Real-time presence: employees seen within the last PRESENCE_TIMEOUT_MIN
    minutes, with how long they've been continuously inside (current session).
    """
    now_utc   = _utc_now()
    cutoff    = now_utc - datetime.timedelta(minutes=PRESENCE_TIMEOUT_MIN())
    now_local = _to_local(now_utc)
    today     = now_local.date()

    persons = {p.id: p for p in db.query(Person).filter(Person.is_archived == 0).all()}
    if not persons:
        return {'count': 0, 'as_of': now_local.isoformat(timespec='seconds'),
                'timeout_mins': PRESENCE_TIMEOUT_MIN(), 'people': []}

    # Latest detection per person (to decide who is inside right now).
    recent = (
        db.query(DetectionLog.person_id, DetectionLog.detected_at, DetectionLog.camera_source)
        .filter(
            DetectionLog.person_id.in_(list(persons.keys())),
            DetectionLog.status.in_(['known', 'uncertain']),
            DetectionLog.detected_at >= cutoff,
        )
        .all()
    )
    last_seen: dict = {}
    for pid, ts, cam in recent:
        if pid not in last_seen or ts > last_seen[pid][0]:
            last_seen[pid] = (ts, cam)

    if not last_seen:
        return {'count': 0, 'as_of': now_local.isoformat(timespec='seconds'),
                'timeout_mins': PRESENCE_TIMEOUT_MIN(), 'people': []}

    # Today's detections for the present people, to find the current session start.
    day_start_utc = datetime.datetime.combine(today, datetime.time.min) - datetime.timedelta(minutes=_TZ_OFF) - datetime.timedelta(hours=2)
    today_logs = (
        db.query(DetectionLog.person_id, DetectionLog.detected_at, DetectionLog.camera_source)
        .filter(
            DetectionLog.person_id.in_(list(last_seen.keys())),
            DetectionLog.status.in_(['known', 'uncertain']),
            DetectionLog.detected_at >= day_start_utc,
        )
        .all()
    )
    cam_type_map = _build_camera_type_map()
    transit_buf  = TRANSIT_BUFFER_MIN()
    by_person: dict = defaultdict(list)
    for pid, ts, cam in today_logs:
        by_person[pid].append((_to_local(ts), cam_type_map.get(cam, 'both')))

    people = []
    for pid, (ts, cam) in last_seen.items():
        last_local = _to_local(ts)
        last_type  = cam_type_map.get(cam, 'both')

        # Seen leaving on the exit camera → outside, not inside.
        if last_type == 'exit':
            continue

        # An entry/both-type sighting shortly after an exit-camera sighting is
        # still the same "walking out the door" event, not a re-entry — same
        # transit-buffer rule used by the offline attendance report.
        person_events = sorted(by_person.get(pid, [(last_local, last_type)]), key=lambda x: x[0])
        last_exit_ts = max(
            (lt for lt, ct in person_events if ct == 'exit' and lt <= last_local),
            default=None,
        )
        if last_exit_ts is not None and (last_local - last_exit_ts).total_seconds() / 60.0 <= transit_buf:
            continue

        times = [lt for lt, _ in person_events]
        sessions, _ = _cluster_sessions(times)
        entered = sessions[-1][0] if sessions else last_local
        secs_ago = int((now_utc - ts).total_seconds())
        people.append({
            'person_id':    pid,
            'person_name':  persons[pid].name,
            'last_seen':    last_local.isoformat(timespec='seconds'),
            'seconds_ago':  secs_ago,
            'camera':       cam,
            'entered_at':   entered.isoformat(timespec='seconds'),
            'inside_mins':  round((now_local - entered).total_seconds() / 60.0),
            'inside_str':   _fmt(round((now_local - entered).total_seconds() / 60.0)),
        })

    # Phase 5: live WORKING/IDLE/WAITING snapshot per person — a "current
    # state" field, not a range total, since this endpoint has no date
    # range at all. Absent (None) for anyone with no zone interval history.
    zone_states = get_current_work_zone_state_by_person(db, [p['person_id'] for p in people])
    for p in people:
        p['current_zone_state'] = zone_states.get(p['person_id'])

    people.sort(key=lambda p: p['person_name'])

    return {
        'count':        len(people),
        'as_of':        now_local.isoformat(timespec='seconds'),
        'timeout_mins': PRESENCE_TIMEOUT_MIN(),
        'people':       people,
    }


def _query_premises(db, date_str, shift_start, shift_end,
                    person_type_f=None, unit_f=None, section_f=None,
                    group_hq_f=None, category_f=None, rank_f=None,
                    arm_service_f=None, trade_f=None, appointment_f=None,
                    personnel_class_f=None):
    """Shared computation for /premises and its download endpoints."""
    if shift_end <= shift_start:
        raise HTTPException(400, 'shift_end must be after shift_start')

    now_utc = _utc_now()
    day = datetime.date.fromisoformat(date_str) if date_str else _to_local(now_utc).date()
    is_today = (day == _to_local(now_utc).date())

    shift = {
        'start':     f'{shift_start:02d}:00',
        'end':       f'{shift_end % 24:02d}:00',
        'start_min': shift_start * 60,
        'end_min':   shift_end * 60,
        'break_gap_mins': BREAK_GAP_MIN,
    }

    q = db.query(Person).filter(Person.is_archived == 0)
    if person_type_f: q = q.filter(Person.person_type == person_type_f)
    if unit_f:        q = q.filter(Person.unit == unit_f)
    if section_f:     q = q.filter(Person.section == section_f)
    if group_hq_f:    q = q.filter(Person.group_hq == group_hq_f)
    if category_f:    q = q.filter(Person.category == category_f)
    if rank_f:        q = q.filter(Person.rank == rank_f)
    if arm_service_f: q = q.filter(Person.arm_service == arm_service_f)
    if trade_f:       q = q.filter(Person.trade == trade_f)
    if appointment_f: q = q.filter(Person.appointment == appointment_f)
    if personnel_class_f: q = q.filter(Person.personnel_class == personnel_class_f)
    employees = q.order_by(Person.name).all()

    if not employees:
        return {'date': day.isoformat(), 'shift': shift, 'count_inside': 0, 'employees': []}

    emp_ids = [e.id for e in employees]
    start_dt = datetime.datetime.combine(day, datetime.time.min) - datetime.timedelta(days=1)
    end_dt   = datetime.datetime.combine(day, datetime.time.max) + datetime.timedelta(days=1)
    logs = (
        db.query(DetectionLog.person_id, DetectionLog.detected_at, DetectionLog.camera_source)
        .filter(
            DetectionLog.person_id.in_(emp_ids),
            DetectionLog.status.in_(['known', 'uncertain']),
            DetectionLog.detected_at >= start_dt,
            DetectionLog.detected_at <= end_dt,
        ).all()
    )
    cam_type_map = _build_camera_type_map()
    transit_buf  = TRANSIT_BUFFER_MIN()
    by_person: dict = defaultdict(list)
    for pid, ts, cam in logs:
        lt = _to_local(ts)
        if lt.date() == day:
            by_person[pid].append((lt, cam_type_map.get(cam, 'both')))

    def _mins(dt) -> int:
        return round(dt.hour * 60 + dt.minute + dt.second / 60.0)

    out_list = []
    count_inside = 0
    for emp in employees:
        events = sorted(by_person.get(emp.id, []), key=lambda x: x[0])
        times = [lt for lt, _ in events]
        sessions_raw, _ = _cluster_sessions(times)

        sessions = []
        for s_t, e_t in sessions_raw:
            dur = round((e_t - s_t).total_seconds() / 60.0)
            sessions.append({
                'in': _hhmm(s_t), 'out': _hhmm(e_t),
                'in_min': _mins(s_t), 'out_min': _mins(e_t),
                'duration_mins': dur, 'duration_str': _fmt(dur),
            })

        breaks = []
        for i in range(len(sessions_raw) - 1):
            b_start, b_end = sessions_raw[i][1], sessions_raw[i + 1][0]
            dur = round((b_end - b_start).total_seconds() / 60.0)
            if dur <= 0:
                continue
            breaks.append({
                'start': _hhmm(b_start), 'end': _hhmm(b_end),
                'start_min': _mins(b_start), 'end_min': _mins(b_end),
                'duration_mins': dur, 'duration_str': _fmt(dur),
            })

        first_in = times[0] if times else None
        last_out = times[-1] if times else None
        last_type = events[-1][1] if events else None
        recently_seen = bool(
            is_today and last_out is not None and
            (now_utc - (last_out - datetime.timedelta(minutes=_TZ_OFF)))
            <= datetime.timedelta(minutes=PRESENCE_TIMEOUT_MIN())
        )
        if last_type == 'exit':
            # Last seen leaving through the exit camera → outside.
            inside = False
        else:
            last_exit_ts = max((lt for lt, ct in events if ct == 'exit'), default=None)
            if (last_exit_ts is not None and last_out is not None
                    and (last_out - last_exit_ts).total_seconds() / 60.0 <= transit_buf):
                # Re-appeared at the gate shortly after exiting — still the
                # same exit event completing, not a genuine re-entry.
                inside = False
            else:
                inside = recently_seen
        if inside:
            count_inside += 1

        total_inside = sum(s['duration_mins'] for s in sessions)
        total_break  = sum(b['duration_mins'] for b in breaks)
        out_list.append({
            'person_id':        emp.id,
            'person_name':      emp.name,
            'person_type':      emp.person_type or '',
            'rank':             emp.rank or '',
            'unit':             emp.unit or '',
            'section':          emp.section or '',
            'group_hq':         emp.group_hq or '',
            'arm_service':      emp.arm_service or '',
            'category':         emp.category or '',
            'appointment':      emp.appointment or '',
            'trade':            emp.trade or '',
            'personnel_class':  emp.personnel_class or '',
            'branch':           emp.branch or '',
            'college':          emp.college or '',
            'phone':            emp.phone or '',
            '_needs_details':   not has_required_details(emp),
            'sessions':         sessions,
            'breaks':           breaks,
            'first_in':         _hhmm(first_in) if first_in else None,
            'last_out':         _hhmm(last_out) if last_out else None,
            'inside':           inside,
            'inside_mins':      total_inside,
            'inside_str':       _fmt(total_inside),
            'total_break_mins': total_break,
            'total_break_str':  _fmt(total_break),
            'session_count':    len(sessions),
        })

    _attach_work_zone_data(out_list, db, day, day)

    return {'date': day.isoformat(), 'shift': shift,
            'count_inside': count_inside, 'employees': out_list}


@router.get('/premises')
async def premises(
    date:        Optional[str] = Query(None),
    shift_start: float         = Query(9,  ge=0, le=23),
    shift_end:   float         = Query(17, ge=1, le=24),
    person_type: Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    rank:        Optional[str] = Query(None),
    arm_service: Optional[str] = Query(None),
    trade:       Optional[str] = Query(None),
    appointment: Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Per-employee presence timeline for a single day. Each detection session is
    an in-office span (entry → exit); the gap between two consecutive sessions
    is a break. Powers the Premises day-bar (green = inside, red = break).
    """
    shift_start_i = int(shift_start)
    shift_end_i   = int(shift_end)
    return _query_premises(db, date, shift_start_i, shift_end_i,
                           person_type, unit, section, group_hq, category,
                           rank, arm_service, trade, appointment, personnel_class)


def _premises_columns(employees) -> list:
    """Person-metadata columns for the premises CSV/PDF, adapted to whichever
    personnel type(s) are actually present — same convention as
    `_attendance_columns` (Military: Rank/Arm-Service/Unit; Civilian:
    Group/Class/Trade; NA / 'Not entered yet' markers for the rest)."""
    has_mil, has_civ = _mil_civ_flags(employees)
    mixed = has_mil and has_civ
    cols = [('Type', lambda e: (e['person_type'] or '').title())]
    if has_mil:
        cols.append(('Rank', lambda e: _attn_rank(e, mixed)))
    cols.append(('Personnel', lambda e: e['person_name']))
    if has_mil:
        cols += [
            ('Arm/Svc', lambda e: _attn_val(e, 'arm_service', mixed)),
            ('Unit',    lambda e: _attn_val(e, 'unit', mixed)),
        ]
    cols.append(('Category', lambda e: _attn_val(e, 'category', mixed)))
    cols.append(('Appointment/Designation', lambda e: _attn_val(e, 'appointment', mixed)))
    if has_civ:
        cols += [
            ('Group/HQ', lambda e: _attn_val(e, 'group_hq', mixed)),
            ('Class',    lambda e: _attn_val(e, 'personnel_class', mixed)),
            ('Trade',    lambda e: _attn_val(e, 'trade', mixed)),
        ]
    cols.append(('Section', lambda e: _attn_val(e, 'section', mixed)))
    cols += _ZONE_COLUMNS
    return cols


@router.get('/premises/download')
async def download_premises(
    date:        Optional[str] = Query(None),
    shift_start: float         = Query(9,  ge=0, le=23),
    shift_end:   float         = Query(17, ge=1, le=24),
    person_type: Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    rank:        Optional[str] = Query(None),
    arm_service: Optional[str] = Query(None),
    trade:       Optional[str] = Query(None),
    appointment: Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    data = await run_in_threadpool(
        _query_premises, db, date, int(shift_start), int(shift_end),
        person_type, unit, section, group_hq, category,
        rank, arm_service, trade, appointment, personnel_class,
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    active_filters = ', '.join(f'{k}: {v}' for k, v in [
        ('Type', person_type), ('Unit', unit), ('Section', section),
        ('Group/HQ', group_hq), ('Category', category), ('Rank', rank),
        ('Arm/Svc', arm_service), ('Class', personnel_class), ('Trade', trade),
        ('Appointment/Designation', appointment),
    ] if v)
    if active_filters:
        w.writerow([f'Filters: {active_filters}'])
        w.writerow([])
    day = data['date']
    emp_cols = _premises_columns(data['employees'])
    w.writerow(['Date'] + [h for h, _ in emp_cols] +
               ['First In', 'Last Out', 'Inside Time', 'Break Time', 'Sessions', 'Status'])
    for e in data['employees']:
        status = 'Inside' if e['inside'] else ('Present' if e['first_in'] else 'Absent')
        w.writerow([_dmy(day)] + [fn(e) for _, fn in emp_cols] + [
            _hhmm_to_12h(e['first_in']) if e['first_in'] else '—',
            _hhmm_to_12h(e['last_out']) if e['last_out'] else '—',
            e['inside_str'], e['total_break_str'],
            e['session_count'], status,
        ])
    buf.seek(0)
    filename = f'premises_{day}.csv'
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode('utf-8-sig')),
        media_type='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


@router.get('/premises/download/pdf')
async def download_premises_pdf(
    date:        Optional[str] = Query(None),
    shift_start: float         = Query(9,  ge=0, le=23),
    shift_end:   float         = Query(17, ge=1, le=24),
    person_type: Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    rank:        Optional[str] = Query(None),
    arm_service: Optional[str] = Query(None),
    trade:       Optional[str] = Query(None),
    appointment: Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    data = await run_in_threadpool(
        _query_premises, db, date, int(shift_start), int(shift_end),
        person_type, unit, section, group_hq, category,
        rank, arm_service, trade, appointment, personnel_class,
    )
    filters = {'Type': person_type, 'Unit': unit, 'Section': section,
               'Group/HQ': group_hq, 'Category': category, 'Rank': rank,
               'Arm/Svc': arm_service, 'Class': personnel_class, 'Trade': trade,
               'Appointment/Designation': appointment}
    try:
        pdf_bytes = await run_in_threadpool(_build_premises_pdf, data, filters)
    except ImportError:
        raise HTTPException(503, 'PDF export unavailable: No module named reportlab')
    day = data['date']
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type='application/pdf',
        headers={'Content-Disposition': f'attachment; filename="premises_{day}.pdf"'},
    )


# ── Unicode font for PDF exports (fixes ₹ rendering as a black box) ───────────
# ReportLab's built-in 'Helvetica' is a Type-1 AFM font restricted to
# WinAnsi/StandardEncoding — it has no glyph for U+20B9 (₹ Rupee Sign), which
# renders as a `.notdef` box. This app is Windows-only (windows-exe/ packaging),
# so we register the system Arial (has carried the ₹ glyph since Windows 8) as
# a TrueType font. If it's unavailable (e.g. a non-Windows dev box), fall back
# to Helvetica and swap '₹' for 'Rs.' in PDF-bound text only — CSV/Excel always
# keep the real glyph since they aren't font-limited the same way.
_PDF_FONT_REGULAR = 'Helvetica'
_PDF_FONT_BOLD    = 'Helvetica-Bold'
_PDF_RUPEE        = '₹'
_pdf_font_registered = False


def _ensure_pdf_unicode_font():
    """Register a Unicode-capable TTF for ReportLab once; safe to call repeatedly."""
    global _PDF_FONT_REGULAR, _PDF_FONT_BOLD, _PDF_RUPEE, _pdf_font_registered
    if _pdf_font_registered:
        return
    _pdf_font_registered = True
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        candidates = [
            (r'C:\Windows\Fonts\arial.ttf', r'C:\Windows\Fonts\arialbd.ttf'),
            (r'C:\Windows\Fonts\Nirmala.ttc', r'C:\Windows\Fonts\Nirmala.ttc'),
        ]
        for reg_path, bold_path in candidates:
            if os.path.isfile(reg_path) and os.path.isfile(bold_path):
                pdfmetrics.registerFont(TTFont('PehchaanUnicode', reg_path))
                pdfmetrics.registerFont(TTFont('PehchaanUnicode-Bold', bold_path))
                # Associate the two cuts as one family so inline <b>…</b> tags
                # inside Paragraphs (fontName='PehchaanUnicode') resolve to the
                # bold face instead of erroring or silently staying regular.
                pdfmetrics.registerFontFamily(
                    'PehchaanUnicode',
                    normal='PehchaanUnicode', bold='PehchaanUnicode-Bold',
                    italic='PehchaanUnicode', boldItalic='PehchaanUnicode-Bold',
                )
                _PDF_FONT_REGULAR = 'PehchaanUnicode'
                _PDF_FONT_BOLD    = 'PehchaanUnicode-Bold'
                return
    except Exception as exc:
        logger.warning(f'PDF unicode font registration failed, falling back to Rs.: {exc}')
    # No usable Unicode font found — avoid the black-box glyph by not asking
    # Helvetica to render ₹ at all.
    _PDF_RUPEE = 'Rs.'


def _build_premises_pdf(data: dict, filters: dict = None) -> bytes:
    _ensure_pdf_unicode_font()
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    except ImportError as exc:
        raise exc

    out    = io.BytesIO()
    styles = getSampleStyleSheet()
    styles['Normal'].fontName = _PDF_FONT_REGULAR
    L_MARGIN = R_MARGIN = 10 * mm
    page_w  = landscape(A4)[0]
    avail_w = page_w - L_MARGIN - R_MARGIN

    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=10*mm, bottomMargin=10*mm)
    dark, light, mid = (colors.HexColor(c) for c in (_PDF_DARK, _PDF_LIGHT, _PDF_MID))
    gold = colors.HexColor('#D4AA50')

    story = []

    # ── Logo header ────────────────────────────────────────────────────────────
    hdr_row = []
    if os.path.isfile(_LOGO_PATH):
        hdr_row.append(Image(_LOGO_PATH, width=34*mm, height=34*mm, kind='proportional'))
    else:
        hdr_row.append(Paragraph('<b>CyberJoar AI</b>', styles['Normal']))
    sh_start = data['shift']['start']
    sh_end   = data['shift']['end']
    sh_12h   = f'{_hhmm_to_12h(sh_start)} – {_hhmm_to_12h(sh_end)}'
    hdr_row.append(
        Paragraph(
            f'<b>CyberJoar PEHCHAAN</b><br/>'
            f'<font size="13">Premises Report</font><br/>'
            f'<font size="9" color="#6B7280">'
            f'Date: {_dmy(data["date"])}  ·  '
            f'Shift {sh_start}–{sh_end}  ({sh_12h})<br/>'
            f'{len(data["employees"])} personnel  ·  '
            f'{data["count_inside"]} inside now'
            f'</font>',
            styles['Normal'])
    )
    hdr_row.append(
        Paragraph(
            f'<font size="8" color="#6B7280">Generated:<br/>'
            f'{_generated_stamp()}</font>',
            styles['Normal'])
    )
    hdr_tbl = Table([hdr_row], colWidths=[38*mm, avail_w - 76*mm, 38*mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN',    (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',     (2, 0), (2, 0), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, gold),
    ]))
    story.append(hdr_tbl)

    if filters:
        active = '  ·  '.join(f'{k}: {v}' for k, v in filters.items() if v)
        if active:
            story.append(Paragraph(
                f'<font size="8" color="#92400E"><b>Filters:</b> {active}</font>',
                styles['Normal']))
    story.append(Spacer(1, 4*mm))

    # ── Phase I: inside/present/absent breakdown chart — the same
    # Inside●/Present/Absent status the per-row table below already derives
    # from data['employees'], just tallied once instead of per-row. ──────────
    from ..services.pdf_charts import render_bar_chart_png
    inside_n = data['count_inside']
    present_n = sum(1 for e in data['employees'] if e['first_in'] and not e['inside'])
    absent_n = len(data['employees']) - inside_n - present_n
    chart_values = [inside_n, present_n, absent_n]
    chart_png = render_bar_chart_png(
        ['Inside', 'Present (not inside)', 'Absent'], chart_values,
        ['#22C55E', '#F59E0B', '#EF4444'],
        value_labels=[str(v) for v in chart_values], ylabel='Personnel', value_scale=1,
        figsize=(9.0, 2.2),
    )
    story.append(Image(io.BytesIO(chart_png), width=avail_w * 0.5, height=avail_w * 0.5 * (2.2 / 9.0)))
    story.append(Spacer(1, 4*mm))

    CS = ParagraphStyle('cs', fontName=_PDF_FONT_REGULAR, fontSize=8, leading=9.5,
                        wordWrap='LTR', spaceAfter=0, spaceBefore=0)
    CS_PENDING = ParagraphStyle('csp', fontName=_PDF_FONT_BOLD, fontSize=8, leading=9.5,
                                wordWrap='LTR', spaceAfter=0, spaceBefore=0, textColor=colors.HexColor('#DC2626'))
    def P(text): return Paragraph(str(text or ''), CS)
    def cell(text, wrap=True):
        # A pending-registration placeholder is always shown in red.
        if text == PENDING_MARKER:
            return Paragraph(text, CS_PENDING)
        return P(text) if wrap else str(text or '')

    # ── Data table ─────────────────────────────────────────────────────────────
    # Widths sum to 277mm; Personnel, Unit/Section, Details cols use Paragraph
    # for wrapping. Rank is Military-only — drop it for a Civilian-only report
    # and give the freed width to Personnel/Details.
    has_mil, has_civ = _mil_civ_flags(data['employees'])
    mixed = has_mil and has_civ
    if has_mil:
        col_w = [w*mm for w in [10, 18, 42, 28, 17, 17, 22, 20, 16, 19, 14, 54]]
        headers = ['Type', 'Rank', 'Personnel', 'Unit/Section',
                   'First In', 'Last Out', 'Inside Time', 'Break Time',
                   'Sess.', 'Status', 'Zone Flags', 'Details']
    else:
        col_w = [w*mm for w in [10, 52, 28, 17, 17, 22, 20, 16, 19, 14, 62]]
        headers = ['Type', 'Personnel', 'Unit/Section',
                   'First In', 'Last Out', 'Inside Time', 'Break Time',
                   'Sess.', 'Status', 'Zone Flags', 'Details']
    rows = [headers]
    for e in data['employees']:
        is_civ = (e['person_type'] or '') == 'civilian'
        needs_details = e.get('_needs_details')
        unit_sec = ' · '.join(p for p in ([e['group_hq'], e['section']] if is_civ else [e['unit'], e['section']]) if p)
        if not unit_sec and needs_details:
            unit_sec = PENDING_MARKER
        details = ' · '.join(p for p in ([e['personnel_class'], e['trade'] or e['appointment'] or e.get('branch')] if is_civ
                                          else [e['category'], e['arm_service']]) if p)
        if not details and needs_details:
            details = PENDING_MARKER
        status   = 'Inside ●' if e['inside'] else ('Present' if e['first_in'] else 'Absent')
        type_lbl = {'military': 'Mil', 'civilian': 'Civ'}.get(e['person_type'] or '', (e['person_type'] or '').title()[:3])
        row = [type_lbl]
        if has_mil:
            row.append(cell(_attn_rank(e, mixed), wrap=False))
        row += [P(e['person_name']), cell(unit_sec)]
        row += [
            _hhmm_to_12h(e['first_in']) if e['first_in'] else '—',
            _hhmm_to_12h(e['last_out']) if e['last_out'] else '—',
            e['inside_str'], e['total_break_str'],
            str(e['session_count']),
            status, cell(', '.join(e.get('zone_flags') or []) or '—'), cell(details),
        ]
        rows.append(row)

    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), dark),
        ('TEXTCOLOR',  (0, 0), (-1, 0), colors.white),
        ('FONTNAME',   (0, 0), (-1, 0), _PDF_FONT_BOLD),
        ('FONTNAME',   (0, 1), (-1, -1), _PDF_FONT_REGULAR),
        ('FONTSIZE',   (0, 0), (-1, -1), 8),
        ('GRID',       (0, 0), (-1, -1), 0.25, mid),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, light]),
        ('VALIGN',     (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING',   (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
    ]))
    story.append(tbl)
    doc.build(story)
    return out.getvalue()


def _attendance_csv_bytes(data: dict, s, e, filters: dict = None) -> bytes:
    """Builds the full attendance CSV (summary + per-day + session detail) —
    shared by the live download endpoint and the retention/purge archive
    report so both stay in the same, current format."""
    buf    = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(['CyberJoar PEHCHAAN — Attendance Report'])
    writer.writerow([f'Period: {s.strftime("%d-%m-%Y")}  to  {e.strftime("%d-%m-%Y")}'])
    writer.writerow([f'Shift: {data["shift"]["start"]} – {data["shift"]["end"]}'
                     f'  ({data["shift"]["expected_hours"]}h required,'
                     f' {BREAK_GAP_MIN()}-min break threshold)'])
    active_filters = ', '.join(f'{k}: {v}' for k, v in (filters or {}).items() if v)
    if active_filters:
        writer.writerow([f'Filters: {active_filters}'])
    writer.writerow([f'Generated: {_generated_stamp("%d-%m-%Y ")}'])
    writer.writerow([])

    sm = data['summary']
    writer.writerow(['— Summary —'])
    writer.writerow(['Total Personnel',     data['employees']])
    writer.writerow(['Present (Full Day)',  sm['total_present']])
    writer.writerow(['Defaulters',          sm['total_defaulters']])
    writer.writerow(['Absent',              sm['total_absent']])
    writer.writerow(['Late Arrivals',       sm['total_late']])
    writer.writerow(['Early Departures',    sm['total_early_departure']])
    writer.writerow(['Avg Working Hours',   f"{sm['avg_working_hours']}h"])
    writer.writerow(['Avg Attendance %',    f"{sm['avg_attendance_pct']}%"])
    writer.writerow([])

    person_cols = _attendance_columns(data['records'])
    writer.writerow([h for h, _ in person_cols] + [
        'Entry', 'Exit', 'Working', 'Break', 'Late', 'Early Leave',
        'Late Fee (₹)', 'Late Windows', 'After Cutoff',
        'Attendance %', 'Sessions', 'Status', 'Deficit', 'Notes',
    ])
    for r in data['records']:
        lf = r.get('late_fee', {})
        writer.writerow([fn(r) for _, fn in person_cols] + [
            _hhmm_to_12h(r['entry_time']) if r['entry_time'] else '—',
            _hhmm_to_12h(r['exit_time'])  if r['exit_time']  else '—',
            r['working_str'], r['break_str'],
            r['late_str'] if r['is_late'] else '—',
            r['early_departure_str'] if r['is_early_departure'] else '—',
            lf.get('late_amount', 0),
            lf.get('late_windows', 0),
            'Yes' if lf.get('after_cutoff') else 'No',
            f"{r['attendance_pct']}%",
            r['session_count'],
            STATUS_LABEL.get(r['status'], r['status']),
            r['deficit_str'], r['notes'],
        ])

    has_mil_sess, has_civ_sess = _mil_civ_flags(data['records'])
    mixed_sess = has_mil_sess and has_civ_sess
    writer.writerow([])
    writer.writerow(['— Session Detail —'])
    writer.writerow((['Date', 'Day', 'Type'] + (['Rank'] if has_mil_sess else []) +
                     ['Employee', 'Session #', 'IN', 'OUT', 'Duration']))
    for r in data['records']:
        for idx, sess in enumerate(r['sessions'], 1):
            writer.writerow(
                [_dmy(r['date']), r['day_name'], (r['person_type'] or '').title()] +
                ([_attn_rank(r, mixed_sess)] if has_mil_sess else []) +
                [r['person_name'], idx, _hhmm_to_12h(sess['in']), _hhmm_to_12h(sess['out']), sess['duration_str']]
            )

    return buf.getvalue().encode('utf-8-sig')


def _attendance_xlsx_bytes(data: dict, s, e, filters: dict = None) -> bytes:
    """Excel counterpart of `_attendance_csv_bytes` — same summary + per-day +
    session-detail content, used by the retention/purge archive report (the
    live Attendance Report page's Excel export is built client-side in JS)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = 'Attendance Summary'
    fill = PatternFill('solid', fgColor='1F2937')
    white_bold = Font(bold=True, color='FFFFFF')
    red = Font(color='DC2626')

    def _append_marking_pending(sheet, values):
        sheet.append(values)
        row_idx = sheet.max_row
        for col, v in enumerate(values, start=1):
            if v == PENDING_MARKER:
                sheet.cell(row=row_idx, column=col).font = red

    ws.append(['CyberJoar PEHCHAAN — Attendance Report'])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([f'Period: {s.strftime("%d-%m-%Y")}  to  {e.strftime("%d-%m-%Y")}'])
    ws.append([f'Shift: {data["shift"]["start"]} – {data["shift"]["end"]}'
               f'  ({data["shift"]["expected_hours"]}h required)'])
    active_filters = ', '.join(f'{k}: {v}' for k, v in (filters or {}).items() if v)
    if active_filters:
        ws.append([f'Filters: {active_filters}'])
    ws.append([f'Generated: {_generated_stamp("%d-%m-%Y ")}'])
    ws.append([])

    sm = data['summary']
    ws.append(['— Summary —'])
    ws.append(['Total Personnel',    data['employees']])
    ws.append(['Present (Full Day)', sm['total_present']])
    ws.append(['Defaulters',         sm['total_defaulters']])
    ws.append(['Absent',             sm['total_absent']])
    ws.append(['Late Arrivals',      sm['total_late']])
    ws.append(['Early Departures',   sm['total_early_departure']])
    ws.append(['Avg Working Hours',  f"{sm['avg_working_hours']}h"])
    ws.append(['Avg Attendance %',   f"{sm['avg_attendance_pct']}%"])
    ws.append([])

    person_cols = _attendance_columns(data['records'])
    headers = [h for h, _ in person_cols] + [
        'Entry', 'Exit', 'Working', 'Break', 'Late', 'Early Leave',
        'Late Fee (₹)', 'Late Windows', 'After Cutoff',
        'Attendance %', 'Sessions', 'Status', 'Deficit', 'Notes',
    ]
    hdr_row = ws.max_row + 1
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=hdr_row, column=c)
        cell.font = white_bold
        cell.fill = fill

    for r in data['records']:
        lf = r.get('late_fee', {})
        _append_marking_pending(ws, [fn(r) for _, fn in person_cols] + [
            _hhmm_to_12h(r['entry_time']) if r['entry_time'] else '—',
            _hhmm_to_12h(r['exit_time'])  if r['exit_time']  else '—',
            r['working_str'], r['break_str'],
            r['late_str'] if r['is_late'] else '—',
            r['early_departure_str'] if r['is_early_departure'] else '—',
            lf.get('late_amount', 0),
            lf.get('late_windows', 0),
            'Yes' if lf.get('after_cutoff') else 'No',
            f"{r['attendance_pct']}%",
            r['session_count'],
            STATUS_LABEL.get(r['status'], r['status']),
            r['deficit_str'], r['notes'],
        ])

    has_mil_sess, has_civ_sess = _mil_civ_flags(data['records'])
    mixed_sess = has_mil_sess and has_civ_sess
    ws2 = wb.create_sheet('Session Detail')
    sess_headers = (['Date', 'Day', 'Type'] + (['Rank'] if has_mil_sess else []) +
                    ['Employee', 'Session #', 'IN', 'OUT', 'Duration'])
    ws2.append(sess_headers)
    for c in range(1, len(sess_headers) + 1):
        hcell = ws2.cell(row=1, column=c)
        hcell.font = white_bold
        hcell.fill = fill
    for r in data['records']:
        for idx, sess in enumerate(r['sessions'], 1):
            row = [_dmy(r['date']), r['day_name'], (r['person_type'] or '').title()]
            if has_mil_sess:
                row.append(_attn_rank(r, mixed_sess))
            row += [r['person_name'], idx, _hhmm_to_12h(sess['in']), _hhmm_to_12h(sess['out']), sess['duration_str']]
            _append_marking_pending(ws2, row)

    for sheet in (ws, ws2):
        for col_cells in sheet.columns:
            width = max((len(str(c.value)) for c in col_cells if c.value is not None), default=10)
            sheet.column_dimensions[col_cells[0].column_letter].width = min(max(width + 2, 10), 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@router.get('/attendance/download')
async def download_attendance(
    date:          Optional[str] = Query(None),
    start:         Optional[str] = Query(None),
    end:           Optional[str] = Query(None),
    shift_start:   int           = Query(9,  ge=0, le=23),
    shift_end:     int           = Query(17, ge=1, le=24),
    skip_weekends: bool          = Query(True),
    person_id:     Optional[int] = Query(None),
    person_type:   Optional[str] = Query(None),
    unit:          Optional[str] = Query(None),
    section:       Optional[str] = Query(None),
    group_hq:      Optional[str] = Query(None),
    rank:          Optional[str] = Query(None),
    arm_service:   Optional[str] = Query(None),
    category:      Optional[str] = Query(None),
    trade:         Optional[str] = Query(None),
    appointment:   Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    s, e = _parse_dates(date, start, end)
    data = await run_in_threadpool(
        _calc_attendance, db, s, e, shift_start, shift_end, skip_weekends, person_id,
        person_type, unit, section, group_hq, rank, arm_service, category,
        trade, appointment, personnel_class,
    )
    filters = {
        'Type': person_type, 'Unit': unit, 'Section': section,
        'Group/HQ': group_hq, 'Rank': rank, 'Arm/Svc': arm_service, 'Category': category,
        'Class': personnel_class, 'Trade': trade, 'Appointment/Designation': appointment,
    }
    csv_bytes = await run_in_threadpool(_attendance_csv_bytes, data, s, e, filters)

    filename = f'attendance_{s}_{e}.csv'
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


# ── PDF helpers ────────────────────────────────────────────────────────────────

STATUS_LABEL = {
    'present': 'Present', 'late_arrival': 'Late Arrival',
    'late_cutoff': 'Late (After 10 AM)',
    'half_day': 'Half Day', 'short_attendance': 'Short Attendance', 'absent': 'Absent',
}

def _hhmm_to_12h(hhmm: str) -> str:
    """'14:00' → '02:00 PM'; also handles 'HH:MM:SS' → '02:00:07 PM'. Takes
    a string (this report's row-level times are already strings, not
    datetimes) — zero-padded, matching the app's unified time format."""
    if not hhmm or hhmm in ('—', '-'):
        return hhmm
    try:
        parts = hhmm.split(':')
        h, m = int(parts[0]), int(parts[1])
        period = 'AM' if h < 12 else 'PM'
        clock = f'{h % 12 or 12:02d}:{m:02d}'
        if len(parts) > 2:
            clock += f':{parts[2]}'
        return f'{clock} {period}'
    except Exception:
        return hhmm


def _generated_stamp(date_fmt: str = None) -> str:
    """'25-09-2026 06:13:45 PM' — WITHOUT the 'Generated:' label (every call
    site here adds its own), unified with the rest of the app's date/time
    format (pdf_branding.generated_stamp — zero-padded, with seconds).
    `date_fmt` is accepted only for backward compatibility with existing
    call sites (some used to request a different date style); it no
    longer changes the output, since every 'Generated' stamp in this app
    now uses the same format regardless of context."""
    return _shared_generated_stamp()[len('Generated: '):]


def _build_attendance_pdf(data: dict, s, e, filters: dict = None) -> bytes:
    _ensure_pdf_unicode_font()
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    except ImportError as exc:
        raise exc

    styles  = getSampleStyleSheet()
    styles['Normal'].fontName = _PDF_FONT_REGULAR
    out     = io.BytesIO()
    L_MARGIN = R_MARGIN = 10 * mm
    page_w  = landscape(A4)[0]
    avail_w = page_w - L_MARGIN - R_MARGIN   # ≈ 277 mm

    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=10*mm, bottomMargin=10*mm)
    dark, light, mid = (colors.HexColor(c) for c in (_PDF_DARK, _PDF_LIGHT, _PDF_MID))
    gold = colors.HexColor('#D4AA50')

    # Cell paragraph style — enables word-wrap inside table cells
    CS = ParagraphStyle('cs', fontName=_PDF_FONT_REGULAR, fontSize=8, leading=9.5, wordWrap='LTR',
                        spaceAfter=0, spaceBefore=0)
    CS_PENDING = ParagraphStyle('csp', fontName=_PDF_FONT_BOLD, fontSize=8, leading=9.5, wordWrap='LTR',
                                spaceAfter=0, spaceBefore=0, textColor=colors.HexColor('#DC2626'))
    # Shorthand: wrap only cells that may overflow
    def P(text): return Paragraph(str(text or ''), CS)
    def cell(text, wrap=False):
        # A pending-registration placeholder is always shown in red, whether
        # or not its column normally wraps in a Paragraph.
        if text == PENDING_MARKER:
            return Paragraph(text, CS_PENDING)
        return P(text) if wrap else str(text or '')

    story = []

    # ── Logo header ───────────────────────────────────────────────────────────
    hdr_row = []
    if os.path.isfile(_LOGO_PATH):
        hdr_row.append(Image(_LOGO_PATH, width=34*mm, height=34*mm, kind='proportional'))
    else:
        hdr_row.append(Paragraph('<b>CyberJoar AI</b>', styles['Normal']))

    sm = data['summary']
    sh_start  = data['shift']['start']
    sh_end    = data['shift']['end']
    sh_12h    = f'{_hhmm_to_12h(sh_start)} – {_hhmm_to_12h(sh_end)}'
    hdr_row.append(
        Paragraph(
            f'<b>CyberJoar PEHCHAAN</b><br/>'
            f'<font size="13">Attendance Report</font><br/>'
            f'<font size="9" color="#6B7280">'
            f'Period: {_dmy(str(s))} → {_dmy(str(e))}<br/>'
            f'Shift {sh_start}–{sh_end}  ({sh_12h})  ·  {data["shift"]["expected_hours"]}h<br/>'
            f'Present: {sm["total_present"]}  ·  Absent: {sm["total_absent"]}  ·  '
            f'Defaulters: {sm["total_defaulters"]}  ·  Avg: {sm["avg_working_hours"]}h'
            f'</font>',
            styles['Normal'])
    )
    hdr_row.append(
        Paragraph(
            f'<font size="8" color="#6B7280">Generated:<br/>'
            f'{_generated_stamp()}</font>',
            styles['Normal'])
    )
    hdr_tbl = Table([hdr_row], colWidths=[38*mm, avail_w - 76*mm, 38*mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN',    (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',     (2, 0), (2, 0), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, gold),
    ]))
    story.append(hdr_tbl)

    if filters:
        active = '  ·  '.join(f'{k}: {v}' for k, v in filters.items() if v)
        if active:
            story.append(Paragraph(
                f'<font size="8" color="#92400E"><b>Filters:</b> {active}</font>',
                styles['Normal']))
    story.append(Spacer(1, 4*mm))

    # ── Phase I: attendance breakdown chart — reads the same summary
    # counts already shown in the header line above, no new aggregation. ──
    from ..services.pdf_charts import render_bar_chart_png
    chart_values = [sm['total_present'], sm['total_absent'], sm['total_defaulters']]
    chart_png = render_bar_chart_png(
        ['Present', 'Absent', 'Defaulters'], chart_values,
        ['#22C55E', '#EF4444', '#F59E0B'],
        value_labels=[str(v) for v in chart_values], ylabel='Employees', value_scale=1,
        figsize=(9.0, 2.2),
    )
    story.append(Image(io.BytesIO(chart_png), width=avail_w * 0.5, height=avail_w * 0.5 * (2.2 / 9.0)))
    story.append(Spacer(1, 4*mm))

    # ── Data table ────────────────────────────────────────────────────────────
    # All widths in mm, must sum to 277mm (avail_w for landscape A4 + 10mm margins).
    # Long-text columns (Employee, Unit/Section, Status, Notes) use Paragraph so
    # text wraps inside the cell. Rank is Military-only — a Civilian-only report
    # drops the (otherwise always-blank) column and gives its width to Employee.
    has_mil, has_civ = _mil_civ_flags(data['records'])
    mixed = has_mil and has_civ
    if has_mil:
        col_w = [w*mm for w in [16, 10, 9, 15, 30, 23, 15, 15, 14, 13, 10, 8, 14, 23, 15, 47]]
        headers = ['Date', 'Day', 'Type', 'Rank', 'Employee',
                   'Unit/Section', 'Entry', 'Exit',
                   'Working', 'Break', 'Att%', 'Sess.', f'Fine ({_PDF_RUPEE})', 'Status', 'Zone Flags', 'Notes']
    else:
        col_w = [w*mm for w in [16, 10, 9, 45, 23, 15, 15, 14, 13, 10, 8, 14, 23, 15, 47]]
        headers = ['Date', 'Day', 'Type', 'Employee',
                   'Unit/Section', 'Entry', 'Exit',
                   'Working', 'Break', 'Att%', 'Sess.', f'Fine ({_PDF_RUPEE})', 'Status', 'Zone Flags', 'Notes']

    # Day names abbreviated to 3 letters (Mon/Tue/Wed…) to fit the narrow column
    DAY_ABBR = {'Monday':'Mon','Tuesday':'Tue','Wednesday':'Wed','Thursday':'Thu',
                'Friday':'Fri','Saturday':'Sat','Sunday':'Sun'}

    rows = [list(headers)]
    RED_BG = colors.HexColor('#FEE2E2')  # light red background
    RED_FG = colors.HexColor('#DC2626')  # red text
    late_cutoff_rows = []  # track indices of late_cutoff rows for red coloring
    for idx, r in enumerate(data['records']):
        # Civilians show Group/Class/Trade-or-Designation instead of Unit/Appointment.
        # (Interns have neither Trade nor Appointment, so fall back to Branch.)
        if (r['person_type'] or '') == 'civilian':
            parts = [r['group_hq'], r['personnel_class'],
                     r['trade'] or r['appointment'] or r.get('branch'), r['section']]
        else:
            parts = [r['unit'], r['appointment'], r['section']]
        unit_sec = ' · '.join(p for p in parts if p)
        if not unit_sec and r.get('_needs_details'):
            unit_sec = PENDING_MARKER
        type_lbl = {'military': 'Mil', 'civilian': 'Civ'}.get(r['person_type'] or '', (r['person_type'] or '').title()[:3])
        is_cutoff = r['status'] == 'late_cutoff'
        if is_cutoff:
            late_cutoff_rows.append(idx + 1)  # +1 for header row offset
        status_text = STATUS_LABEL.get(r['status'], r['status'])
        if is_cutoff:
            status_text = f'<font color="red"><b>{status_text}</b></font>'
        fine_amount = r.get('late_fee', {}).get('late_amount', 0)
        fine_text   = f'{_PDF_RUPEE}{fine_amount}' if fine_amount else '—'
        notes_text  = (r['notes'] or '').replace('₹', _PDF_RUPEE)
        row = [
            _dmy(r['date']),
            DAY_ABBR.get(r['day_name'], r['day_name'][:3]),
            type_lbl,
        ]
        if has_mil:
            row.append(cell(_attn_rank(r, mixed)))
        row += [
            P(r['person_name']),
            cell(unit_sec, wrap=True),
            P(_hhmm_to_12h(r['entry_time'])) if r['entry_time'] else '—',
            P(_hhmm_to_12h(r['exit_time']))  if r['exit_time']  else '—',
            r['working_str'],
            r['break_str'],
            f"{r['attendance_pct']}%",
            str(r['session_count']),
            fine_text,
            P(status_text),
            cell(', '.join(r.get('zone_flags') or []) or '—', wrap=True),
            P(notes_text),
        ]
        rows.append(row)

    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    style_cmds = [
        ('BACKGROUND',   (0, 0), (-1, 0), dark),
        ('TEXTCOLOR',    (0, 0), (-1, 0), colors.white),
        ('FONTNAME',     (0, 0), (-1, 0), _PDF_FONT_BOLD),
        ('FONTNAME',     (0, 1), (-1, -1), _PDF_FONT_REGULAR),
        ('FONTSIZE',     (0, 0), (-1, -1), 8),
        ('GRID',         (0, 0), (-1, -1), 0.25, mid),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING',   (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
    ]
    # Alternating row backgrounds, with late_cutoff rows in red
    for i in range(1, len(rows)):
        if i in late_cutoff_rows:
            style_cmds.append(('BACKGROUND', (0, i), (-1, i), RED_BG))
            style_cmds.append(('TEXTCOLOR', (0, i), (-1, i), RED_FG))
        else:
            bg = light if (i % 2 == 0) else colors.white
            style_cmds.append(('BACKGROUND', (0, i), (-1, i), bg))
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)
    doc.build(story)
    return out.getvalue()


def _build_person_detail_pdf(rec: dict, person_name: str, shift: dict,
                              local_logs: list, day: datetime.date) -> bytes:
    _ensure_pdf_unicode_font()
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    except ImportError as exc:
        raise exc

    styles = getSampleStyleSheet()
    styles['Normal'].fontName = _PDF_FONT_REGULAR
    out = io.BytesIO()
    L_MARGIN = R_MARGIN = 15 * mm
    avail_w = A4[0] - L_MARGIN - R_MARGIN          # ≈ 165 mm for portrait A4

    doc = SimpleDocTemplate(out, pagesize=A4,
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=15*mm, bottomMargin=15*mm)
    dark, light, mid = (colors.HexColor(c) for c in (_PDF_DARK, _PDF_LIGHT, _PDF_MID))
    gold = colors.HexColor('#D4AA50')

    def _tbl_style(extra=None):
        base = [
            ('BACKGROUND', (0, 0), (-1, 0), dark),
            ('TEXTCOLOR',  (0, 0), (-1, 0), colors.white),
            ('FONTNAME',   (0, 0), (-1, 0), _PDF_FONT_BOLD),
            ('FONTNAME',   (0, 1), (-1, -1), _PDF_FONT_REGULAR),
            ('FONTSIZE',   (0, 0), (-1, -1), 9.5),
            ('GRID',       (0, 0), (-1, -1), 0.25, mid),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, light]),
            ('VALIGN',     (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING',  (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING',   (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
        ]
        if extra:
            base += extra
        return TableStyle(base)

    story = []

    # ── Logo header ───────────────────────────────────────────────────────────
    hdr_row = []
    if os.path.isfile(_LOGO_PATH):
        hdr_row.append(Image(_LOGO_PATH, width=30*mm, height=30*mm, kind='proportional'))
    else:
        hdr_row.append(Paragraph('<b>CyberJoar AI</b>', styles['Normal']))
    hdr_row.append(
        Paragraph(
            f'<b>CyberJoar PEHCHAAN</b><br/>'
            f'<font size="13">Personnel Attendance Detail</font><br/>'
            f'<font size="10.5">{person_name}</font><br/>'
            f'<font size="9" color="#6B7280">'
            f'{_dmy(day)}  ·  '
            f'Shift {shift["start"]}–{shift["end"]}  '
            f'({_hhmm_to_12h(shift["start"])} – {_hhmm_to_12h(shift["end"])})  ·  '
            f'Status: {STATUS_LABEL.get(rec["status"], rec["status"])}'
            f'</font>',
            styles['Normal'])
    )
    hdr_row.append(
        Paragraph(
            f'<font size="8" color="#6B7280">Generated:<br/>'
            f'{_generated_stamp()}</font>',
            styles['Normal'])
    )
    hdr_tbl = Table([hdr_row], colWidths=[32*mm, avail_w - 64*mm, 32*mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN',    (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',     (2, 0), (2, 0), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, gold),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 4*mm))

    # ── Phase 5: natural-language summary line ──────────────────────────────
    summary_text = build_work_zone_summary_sentence(
        working_seconds=rec.get('working_mins', 0) * 60,
        tracked_seconds=shift.get('expected_hours', 0) * 3600,
        tool_labels=rec.get('zone_tool_labels') or [],
        idle_seconds=rec.get('zone_idle_seconds', 0.0),
        flags=rec.get('zone_flags') or [],
        shift_seconds=shift.get('expected_hours', 0) * 3600,
    )
    story.append(Paragraph(f'<font size="9.5">{summary_text}</font>', styles['Normal']))
    story.append(Spacer(1, 4*mm))

    # ── KPI summary table (9 columns across full width) ───────────────────────
    fine_amount = rec.get('late_fee', {}).get('late_amount', 0)
    kpi_w = avail_w / 9
    kpi_data = [
        ['Entry', 'Exit', 'Working', 'Breaks', 'Attendance', 'Late', 'Early Dep.', 'Sessions', f'Fine ({_PDF_RUPEE})'],
        [
            _hhmm_to_12h(rec['entry_time']) if rec['entry_time'] else '—',
            _hhmm_to_12h(rec['exit_time'])  if rec['exit_time']  else '—',
            rec['working_str'],
            rec['break_str'],
            f'{rec["attendance_pct"]}%',
            rec['late_str'] if rec['is_late'] else '—',
            rec['early_departure_str'] if rec['is_early_departure'] else '—',
            str(rec['session_count']),
            f'{_PDF_RUPEE}{fine_amount}' if fine_amount else '—',
        ]
    ]
    kpi_tbl = Table(kpi_data, colWidths=[kpi_w] * 9)
    kpi_tbl.setStyle(_tbl_style([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 4*mm))

    if rec.get('notes') and rec['notes'] not in ('—', ''):
        note_text = rec['notes'].replace('₹', _PDF_RUPEE)
        story.append(Paragraph(f'<b>Note:</b> {note_text}', styles['Normal']))
        story.append(Spacer(1, 4*mm))

    # ── Phase 5: Zone Work State (machine-zone presence + tool interaction,
    # additive alongside the attendance KPI row above) ─────────────────────
    if any(rec.get(k) for k in ('zone_working_seconds', 'zone_idle_seconds', 'zone_waiting_seconds')):
        story.append(Paragraph('<b>Zone Work State</b>', styles['Normal']))
        story.append(Spacer(1, 2*mm))
        z_w = avail_w / 3
        z_data = [
            ['Working', 'Idle', 'Waiting'],
            [
                _fmt(rec.get('zone_working_seconds', 0) / 60),
                _fmt(rec.get('zone_idle_seconds', 0) / 60),
                _fmt(rec.get('zone_waiting_seconds', 0) / 60),
            ]
        ]
        z_tbl = Table(z_data, colWidths=[z_w] * 3)
        z_tbl.setStyle(_tbl_style([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))
        story.append(z_tbl)
        if rec.get('zone_flags'):
            story.append(Spacer(1, 2*mm))
            story.append(Paragraph(f'<font color="#B45309"><b>Flags:</b> {", ".join(rec["zone_flags"])}</font>', styles['Normal']))
        story.append(Spacer(1, 4*mm))

    if rec.get('sessions'):
        story.append(Paragraph('<b>Sessions</b>', styles['Normal']))
        story.append(Spacer(1, 2*mm))
        s_cols = [w*mm for w in [15, 55, 55, 55]]  # #, IN, OUT, Duration → 180mm
        sess_data = [['#', 'IN', 'OUT', 'Duration']]
        for i, s in enumerate(rec['sessions'], 1):
            sess_data.append([str(i), _hhmm_to_12h(s['in']), _hhmm_to_12h(s['out']), s['duration_str']])
        sess_tbl = Table(sess_data, colWidths=s_cols, repeatRows=1)
        sess_tbl.setStyle(_tbl_style([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))
        story.append(sess_tbl)
        story.append(Spacer(1, 4*mm))

    if local_logs:
        story.append(Paragraph(f'<b>Detection Logs</b> ({len(local_logs)})', styles['Normal']))
        story.append(Spacer(1, 2*mm))
        l_cols = [w*mm for w in [38, 60, 42, 40]]  # Time, Camera, Status, Confidence → 180mm
        log_data = [['Time', 'Camera', 'Status', 'Confidence']]
        for lg, lt in local_logs:
            log_data.append([
                _hhmm_to_12h(lt.strftime('%H:%M:%S')),
                lg.camera_source or '—',
                lg.status,
                f'{round(lg.similarity_score * 100)}%' if lg.similarity_score is not None else '—',
            ])
        log_tbl = Table(log_data, colWidths=l_cols, repeatRows=1)
        log_tbl.setStyle(_tbl_style())
        story.append(log_tbl)

    story.append(Spacer(1, 8*mm))
    story.append(Paragraph(
        f'<font size="8.5" color="#6B7280">Generated: {_generated_stamp()}  ·  CyberJoar PEHCHAAN</font>',
        styles['Normal']))

    doc.build(story)
    return out.getvalue()


# ── PDF endpoints ──────────────────────────────────────────────────────────────

@router.get('/attendance/download/pdf')
async def download_attendance_pdf(
    date:          Optional[str] = Query(None),
    start:         Optional[str] = Query(None),
    end:           Optional[str] = Query(None),
    shift_start:   int           = Query(9,  ge=0, le=23),
    shift_end:     int           = Query(17, ge=1, le=24),
    skip_weekends: bool          = Query(True),
    person_id:     Optional[int] = Query(None),
    person_type:   Optional[str] = Query(None),
    unit:          Optional[str] = Query(None),
    section:       Optional[str] = Query(None),
    group_hq:      Optional[str] = Query(None),
    rank:          Optional[str] = Query(None),
    arm_service:   Optional[str] = Query(None),
    category:      Optional[str] = Query(None),
    trade:         Optional[str] = Query(None),
    appointment:   Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    s, e = _parse_dates(date, start, end)
    data = await run_in_threadpool(
        _calc_attendance, db, s, e, shift_start, shift_end, skip_weekends, person_id,
        person_type, unit, section, group_hq, rank, arm_service, category,
        trade, appointment, personnel_class,
    )
    filters = {'Type': person_type, 'Unit': unit, 'Section': section,
               'Group/HQ': group_hq, 'Rank': rank, 'Arm/Svc': arm_service, 'Category': category,
               'Class': personnel_class, 'Trade': trade, 'Appointment/Designation': appointment}
    try:
        pdf_bytes = await run_in_threadpool(_build_attendance_pdf, data, s, e, filters)
    except ImportError:
        raise HTTPException(503, 'PDF export unavailable: No module named reportlab')
    filename = f'attendance_{s}_{e}.pdf'
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type='application/pdf',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


@router.get('/attendance/person-detail/pdf')
async def person_detail_pdf(
    person_id:   int = Query(...),
    date:        str = Query(...),
    shift_start: int = Query(9,  ge=0, le=23),
    shift_end:   int = Query(17, ge=1, le=24),
    db: Session = Depends(get_db),
):
    try:
        d = datetime.date.fromisoformat(date)
    except ValueError:
        raise HTTPException(400, 'Invalid date format')

    data = await run_in_threadpool(_calc_attendance, db, d, d, shift_start, shift_end, False, person_id)
    if not data['records']:
        raise HTTPException(404, 'No attendance record found')
    rec = data['records'][0]

    person = await run_in_threadpool(lambda: db.query(Person).filter(Person.id == person_id).first())
    if not person:
        raise HTTPException(404, 'Person not found')

    start_dt = datetime.datetime.combine(d, datetime.time.min) - datetime.timedelta(days=1)
    end_dt   = datetime.datetime.combine(d, datetime.time.max) + datetime.timedelta(days=1)

    def _fetch_logs():
        return (
            db.query(DetectionLog)
            .filter(
                DetectionLog.person_id == person_id,
                DetectionLog.detected_at >= start_dt,
                DetectionLog.detected_at <= end_dt,
            )
            .order_by(DetectionLog.detected_at)
            .all()
        )
    logs = await run_in_threadpool(_fetch_logs)
    local_logs = [(l, _to_local(l.detected_at)) for l in logs
                  if _to_local(l.detected_at).date() == d]

    try:
        pdf_bytes = await run_in_threadpool(_build_person_detail_pdf, rec, person.name, data['shift'], local_logs, d)
    except ImportError:
        raise HTTPException(503, 'PDF export unavailable: No module named reportlab')

    safe_name = person.name.replace(' ', '_')
    filename = f'{safe_name}_{date}_detail.pdf'
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type='application/pdf',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


# ── Monthly attendance report ──────────────────────────────────────────────────

def _calc_monthly_attendance(
    db, year, month, person_type, unit, section, group_hq, category,
):
    """Shared logic for monthly attendance. Returns the monthly data dict."""
    today = datetime.date.today()
    y = year or today.year
    m = month or today.month
    start_date = datetime.date(y, m, 1)
    if m == 12:
        end_date = datetime.date(y + 1, 1, 1) - datetime.timedelta(days=1)
    else:
        end_date = datetime.date(y, m + 1, 1) - datetime.timedelta(days=1)

    data = _calc_attendance(
        db, start_date, end_date, 9, 17, True, None,
        person_type, unit, section, group_hq, None, None, category,
    )

    # Aggregate per person
    person_records = defaultdict(lambda: {
        'present_days': 0, 'absent_days': 0, 'late_days': 0,
        'late_cutoff_days': 0, 'total_fine': 0, 'days': [],
    })
    for r in data['records']:
        pid = r['person_id']
        pr = person_records[pid]
        pr['person_name'] = r['person_name']
        pr['person_type'] = r['person_type']
        pr['rank'] = r['rank']
        pr['unit'] = r['unit']
        pr['section'] = r['section']
        pr['group_hq'] = r['group_hq']
        pr['arm_service'] = r['arm_service']
        pr['category'] = r['category']
        pr['number'] = r['number']
        # Phase 5: same whole-month zone totals _calc_attendance already
        # attached to every day-row for this person (repeated, not per-day).
        pr['zone_working_seconds'] = r.get('zone_working_seconds', 0.0)
        pr['zone_idle_seconds'] = r.get('zone_idle_seconds', 0.0)
        pr['zone_waiting_seconds'] = r.get('zone_waiting_seconds', 0.0)
        pr['zone_flags'] = r.get('zone_flags', [])

        status_abbr = {
            'present': 'P', 'late_arrival': 'L', 'late_cutoff': 'C',
            'half_day': 'H', 'short_attendance': 'S', 'absent': 'A',
        }
        day_code = status_abbr.get(r['status'], '?')
        pr['days'].append({'date': r['date'], 'code': day_code, 'status': r['status']})

        if r['status'] == 'late_cutoff':
            pr['late_cutoff_days'] += 1
            pr['present_days'] += 1
        elif r['status'] in ('present', 'late_arrival'):
            pr['present_days'] += 1
        elif r['status'] == 'absent':
            pr['absent_days'] += 1
        if r['status'] in ('late_arrival', 'late_cutoff'):
            pr['late_days'] += 1

        lf = r.get('late_fee', {})
        pr['total_fine'] += lf.get('late_amount', 0)

    calendar_days = []
    d = start_date
    while d <= end_date:
        calendar_days.append(d.isoformat())
        d += datetime.timedelta(days=1)

    return {
        'year': y,
        'month': m,
        'month_name': datetime.date(y, m, 1).strftime('%B'),
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
        'calendar_days': calendar_days,
        'person_records': dict(person_records),
    }


@router.get('/attendance/monthly')
async def get_attendance_monthly(
    year:        int           = Query(None, ge=2020, le=2100),
    month:       int           = Query(None, ge=1, le=12),
    person_type: Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Monthly attendance summary — per-person present/absent/late counts."""
    monthly = _calc_monthly_attendance(db, year, month, person_type, unit,
                                       section, group_hq, category)
    pr = monthly['person_records']

    sorted_persons = sorted(pr.values(), key=lambda p: p['person_name'])
    summary = {
        'total_personnel': len(pr),
        'total_present_days': sum(p['present_days'] for p in pr.values()),
        'total_absent_days': sum(p['absent_days'] for p in pr.values()),
        'total_late_days': sum(p['late_days'] for p in pr.values()),
        'total_cutoff_days': sum(p['late_cutoff_days'] for p in pr.values()),
        'total_fine_collected': sum(p['total_fine'] for p in pr.values()),
    }

    return {
        'year': monthly['year'],
        'month': monthly['month'],
        'month_name': monthly['month_name'],
        'start_date': monthly['start_date'],
        'end_date': monthly['end_date'],
        'calendar_days': monthly['calendar_days'],
        'summary': summary,
        'persons': sorted_persons,
    }


@router.get('/attendance/monthly/download')
async def download_attendance_monthly(
    year:        int           = Query(None, ge=2020, le=2100),
    month:       int           = Query(None, ge=1, le=12),
    person_type: Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Download monthly attendance as CSV."""
    monthly = await run_in_threadpool(
        _calc_monthly_attendance, db, year, month, person_type, unit,
        section, group_hq, category,
    )
    pr = monthly['person_records']
    sorted_persons = sorted(pr.values(), key=lambda p: p['person_name'])
    calendar_days = monthly['calendar_days']

    # Calculate summary
    total_present = sum(p['present_days'] for p in sorted_persons)
    total_absent = sum(p['absent_days'] for p in sorted_persons)
    total_late = sum(p['late_days'] for p in sorted_persons)
    total_cutoff = sum(p['late_cutoff_days'] for p in sorted_persons)
    total_fine = sum(p['total_fine'] for p in sorted_persons)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([f'CyberJoar PEHCHAAN — Monthly Attendance: {monthly["month_name"]} {monthly["year"]}'])
    writer.writerow([f'Period: {_dmy(monthly["start_date"])}  to  {_dmy(monthly["end_date"])}'])
    writer.writerow([])

    writer.writerow(['— Summary —'])
    writer.writerow(['Total Personnel',  len(sorted_persons)])
    writer.writerow(['Present Days',     total_present])
    writer.writerow(['Absent Days',      total_absent])
    writer.writerow(['Late Days',        total_late])
    writer.writerow(['Late After Cutoff', total_cutoff])
    writer.writerow(['Total Fine (₹)',   total_fine])
    writer.writerow([])

    day_headers = [d[-2:] for d in calendar_days]
    writer.writerow([
        'Name', 'Type', 'Rank', 'Unit/Section',
        'Present', 'Absent', 'Late', 'Fine (₹)',
        'Zone Working', 'Zone Idle', 'Zone Waiting', 'Zone Flags',
    ] + day_headers)

    for p in sorted_persons:
        unit_sec = p.get('unit') or p.get('section') or p.get('group_hq') or ''
        day_codes = [d_info['code'] for d_info in p['days']]
        writer.writerow([
            p['person_name'],
            (p.get('person_type') or '').title(),
            _rank_abbr(p.get('rank')),
            unit_sec,
            p['present_days'], p['absent_days'], p['late_days'],
            p['total_fine'],
            _fmt(p.get('zone_working_seconds', 0) / 60),
            _fmt(p.get('zone_idle_seconds', 0) / 60),
            _fmt(p.get('zone_waiting_seconds', 0) / 60),
            ', '.join(p.get('zone_flags') or []) or '—',
        ] + day_codes)

    buf.seek(0)
    filename = f'attendance_monthly_{monthly["year"]}_{monthly["month"]:02d}.csv'
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode('utf-8-sig')),
        media_type='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
