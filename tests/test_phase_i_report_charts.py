"""
Phase I tests — the three PDF builders that gained a matplotlib chart
(Person Activity Report, Attendance, Premises), calling each directly with
minimal synthetic data rather than through a live DB/router — confirms
they still produce valid PDF bytes after the branding/chart rework, and
that adding the embedded chart image doesn't break generation even for a
degenerate (all-zero / empty-records) input.
"""
import datetime

import pytest


@pytest.mark.smoke
def test_person_activity_report_pdf_with_real_looking_data():
    from backend.services.export_service import person_activity_report_pdf

    person = {'name': 'Test Worker', 'pehchaan_id': 'PID-001', 'role': 'carpenter'}
    date_range = {'start': '2026-09-01', 'end': '2026-09-24'}
    totals = {
        'working_seconds': 3600 * 10, 'not_working_seconds': 3600 * 2, 'working_pct': 83.3,
        'smoking_seconds': 300, 'phone_seconds': 0, 'long_idle_count': 2,
        'standing_idle_seconds': 30, 'sitting_idle_seconds': 20, 'lying_seconds': 0,
        'manual_override_seconds': 0,
    }
    pdf_bytes = person_activity_report_pdf(person, date_range, totals, [], [])
    assert pdf_bytes.startswith(b'%PDF')
    assert len(pdf_bytes) > 2000


@pytest.mark.smoke
def test_person_activity_report_pdf_handles_all_zero_totals():
    from backend.services.export_service import person_activity_report_pdf

    person = {'name': 'Idle Worker'}
    date_range = {'start': '2026-09-24', 'end': '2026-09-24'}
    totals = {k: 0 for k in (
        'working_seconds', 'not_working_seconds', 'smoking_seconds', 'phone_seconds',
        'standing_idle_seconds', 'sitting_idle_seconds', 'lying_seconds', 'manual_override_seconds',
    )}
    totals['working_pct'] = 0.0
    totals['long_idle_count'] = 0
    pdf_bytes = person_activity_report_pdf(person, date_range, totals, [], [])
    assert pdf_bytes.startswith(b'%PDF')


@pytest.mark.smoke
def test_build_attendance_pdf_with_real_looking_data():
    from backend.routers.reports import _build_attendance_pdf

    data = {
        'summary': {'total_present': 14, 'total_absent': 37, 'total_defaulters': 53, 'avg_working_hours': 0.2},
        'shift': {'start': '09:00', 'end': '17:00', 'expected_hours': 8},
        'records': [
            {
                'person_type': 'military', 'date': '2026-09-01', 'day_name': 'Tuesday',
                'person_name': 'Test Worker', 'rank': None, 'unit': None, 'appointment': None,
                'section': None, 'group_hq': None, 'personnel_class': None, 'trade': None, 'branch': None,
                'entry_time': None, 'exit_time': None, 'working_str': '0h 00m', 'break_str': '0h 00m',
                'attendance_pct': 0.0, 'session_count': 0, 'late_fee': {},
                'status': 'absent', 'zone_flags': [], 'notes': 'No detection logs',
                'registration_status': None, '_needs_details': False,
            },
        ],
    }
    pdf_bytes = _build_attendance_pdf(data, datetime.date(2026, 9, 1), datetime.date(2026, 9, 24))
    assert pdf_bytes.startswith(b'%PDF')
    assert len(pdf_bytes) > 2000


@pytest.mark.smoke
def test_build_attendance_pdf_handles_zero_records():
    from backend.routers.reports import _build_attendance_pdf

    data = {
        'summary': {'total_present': 0, 'total_absent': 0, 'total_defaulters': 0, 'avg_working_hours': 0},
        'shift': {'start': '09:00', 'end': '17:00', 'expected_hours': 8},
        'records': [],
    }
    pdf_bytes = _build_attendance_pdf(data, datetime.date(2026, 9, 1), datetime.date(2026, 9, 1))
    assert pdf_bytes.startswith(b'%PDF')


@pytest.mark.smoke
def test_build_premises_pdf_with_real_looking_data():
    from backend.routers.reports import _build_premises_pdf

    data = {
        'date': '2026-09-24',
        'shift': {'start': '09:00', 'end': '17:00'},
        'count_inside': 1,
        'employees': [
            {
                'person_type': 'military', 'person_name': 'Test Worker', 'rank': None,
                'group_hq': None, 'section': None, 'unit': None, 'personnel_class': None,
                'trade': None, 'appointment': None, 'branch': None, 'category': None,
                'arm_service': None, 'first_in': '09:05', 'last_out': None, 'inside': True,
                'inside_str': '2h 10m', 'total_break_str': '0h 00m', 'session_count': 1,
                'zone_flags': [], '_needs_details': False,
            },
        ],
    }
    pdf_bytes = _build_premises_pdf(data)
    assert pdf_bytes.startswith(b'%PDF')
    assert len(pdf_bytes) > 2000


@pytest.mark.smoke
def test_build_premises_pdf_handles_zero_employees():
    from backend.routers.reports import _build_premises_pdf

    data = {'date': '2026-09-24', 'shift': {'start': '09:00', 'end': '17:00'}, 'count_inside': 0, 'employees': []}
    pdf_bytes = _build_premises_pdf(data)
    assert pdf_bytes.startswith(b'%PDF')
