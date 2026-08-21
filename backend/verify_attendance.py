"""
Attendance-logic verification with synthetic data.

Run from the project root:
    venv\\Scripts\\python.exe -m backend.verify_attendance

Seeds an isolated temp SQLite DB with detection logs (stored UTC, like the real
app) for a known IST shift and asserts the rewritten calculations: timezone
conversion, session clustering, breaks, late/early, attendance %, and the live
inside-premises endpoint.
"""
import os
import sys
import asyncio
import datetime
import tempfile

# Pin a known timezone offset BEFORE importing the router (it caches the offset
# at import time). 330 = IST (UTC+5:30).
os.environ['ATTENDANCE_TZ_OFFSET_MIN'] = '330'
os.environ['ATTENDANCE_BREAK_GAP_MIN'] = '12'
os.environ['ATTENDANCE_GRACE_MIN']     = '15'
os.environ['PRESENCE_TIMEOUT_MIN']     = '5'

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.models import Person, DetectionLog
from backend.routers import reports

IST = 330


def to_utc(local_dt: datetime.datetime) -> datetime.datetime:
    """Convert IST wall-clock to the naive-UTC value the app would store."""
    return local_dt - datetime.timedelta(minutes=IST)


def local_times(day, start_hm, end_hm, step_min):
    """Generate IST detection datetimes every step_min between two HH:MM."""
    sh, sm = start_hm; eh, em = end_hm
    t   = datetime.datetime.combine(day, datetime.time(sh, sm))
    end = datetime.datetime.combine(day, datetime.time(eh, em))
    out = []
    while t <= end:
        out.append(t)
        t += datetime.timedelta(minutes=step_min)
    return out


def main() -> int:
    fd, path = tempfile.mkstemp(suffix='.db'); os.close(fd)
    engine = create_engine(f'sqlite:///{path}')
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    # Pin a deterministic camera layout (independent of this machine's real
    # instance/cameras.json) so the directional-merge / gap-presence tests
    # below are reproducible: 'Gate' = entry, 'ExitCam' = exit, 'Webcam' = both.
    reports.load_cameras = lambda: [
        {'id': 0, 'source': 0, 'label': 'Gate',    'enabled': True, 'camera_type': 'entry'},
        {'id': 1, 'source': 1, 'label': 'ExitCam', 'enabled': True, 'camera_type': 'exit'},
        {'id': 2, 'source': 2, 'label': 'Webcam',  'enabled': True, 'camera_type': 'both'},
    ]

    day = datetime.date(2026, 6, 10)  # Wednesday

    people = {n: Person(name=n, person_type='employee') for n in
              ['Alice', 'Bob', 'Carol', 'Dave', 'Kush']}
    db.add_all(people.values()); db.commit()
    for p in people.values():
        db.refresh(p)

    def log(person, local_dt, cam='Webcam'):
        db.add(DetectionLog(person_id=person.id, person_name=person.name,
                            person_type='employee', status='known',
                            similarity_score=0.8, camera_source=cam,
                            detected_at=to_utc(local_dt), event_type='detection'))

    # Alice: 09:05–12:00, seen leaving via the exit camera at 12:00 (genuine
    # lunch break — exit evidence means the gap must NOT be merged), back
    # 13:00–17:20 (stays late). + a duplicate.
    for t in local_times(day, (9, 5), (12, 0), 3): log(people['Alice'], t)
    log(people['Alice'], datetime.datetime.combine(day, datetime.time(12, 0)), cam='ExitCam')
    for t in local_times(day, (13, 0), (17, 20), 3): log(people['Alice'], t)
    log(people['Alice'], datetime.datetime.combine(day, datetime.time(9, 5)))  # duplicate

    # Bob: arrives 10:30 (late), leaves 15:00 (early), continuous.
    for t in local_times(day, (10, 30), (15, 0), 3): log(people['Bob'], t)

    # Carol: absent (no logs).

    # Dave: a single blip at 09:10.
    log(people['Dave'], datetime.datetime.combine(day, datetime.time(9, 10)))

    # Kush: seen once at the gate at 09:38, then not again until 15:55 — no
    # exit-camera sighting in between, so the whole gap should be credited as
    # continued presence rather than an unverified break (the "kush" scenario).
    log(people['Kush'], datetime.datetime.combine(day, datetime.time(9, 38)),  cam='Gate')
    log(people['Kush'], datetime.datetime.combine(day, datetime.time(15, 55)), cam='Gate')

    # For inside-premises: Alice seen ~2 min ago (entered ~40 min ago).
    now_local = reports._to_local(datetime.datetime.utcnow())
    for mins_ago in (40, 30, 20, 10, 2):
        log(people['Alice'], now_local - datetime.timedelta(minutes=mins_ago))
    db.commit()

    data = reports._calc_attendance(db, day, day, 9, 17, skip_weekends=True)
    recs = {r['person_name']: r for r in data['records']}

    print('=' * 78)
    print(' ATTENDANCE VERIFICATION  (shift 09:00–17:00 IST, break gap 12m, grace 15m)')
    print('=' * 78)
    hdr = f"{'Name':7} {'Status':16} {'In':6} {'Out':6} {'Work':7} {'Break':7} {'Late':6} {'Early':6} {'Att%':6} {'Sess'}"
    print(hdr); print('-' * len(hdr))
    for n in ['Alice', 'Bob', 'Carol', 'Dave', 'Kush']:
        r = recs[n]
        print(f"{n:7} {r['status']:16} {str(r['entry_time'] or '—'):6} "
              f"{str(r['exit_time'] or '—'):6} {r['working_str']:7} {r['break_str']:7} "
              f"{(r['late_str'] if r['is_late'] else '—'):6} "
              f"{(r['early_departure_str'] if r['is_early_departure'] else '—'):6} "
              f"{str(r['attendance_pct']):6} {r['session_count']}")

    # ── Assertions ──────────────────────────────────────────────────────────
    checks = []
    A = recs['Alice']
    checks.append(('Alice present (tz fix works)', A['status'] == 'present'))
    checks.append(('Alice entry 09:05',            A['entry_time'] == '09:05'))
    checks.append(('Alice 2 sessions (exit-cam confirmed lunch)', A['session_count'] == 2))
    checks.append(('Alice break ~60m',             55 <= A['break_mins'] <= 65))
    checks.append(('Alice not late',               not A['is_late']))
    checks.append(('Alice attendance >=98%',       A['attendance_pct'] >= 98))

    B = recs['Bob']
    checks.append(('Bob late by ~90m',             85 <= B['late_mins'] <= 95 and B['is_late']))
    checks.append(('Bob early departure ~120m',    115 <= B['early_departure_mins'] <= 125 and B['is_early_departure']))
    checks.append(('Bob present (late, not demoted)', B['status'] == 'late_arrival'))
    checks.append(('Bob fine capped <=200 (n/a, employee)', B['late_fee']['late_amount'] == 0))

    checks.append(('Carol absent',                 recs['Carol']['status'] == 'absent'))
    checks.append(('Dave short_attendance (1 blip, no confirmed session)', recs['Dave']['status'] == 'short_attendance'))

    K = recs['Kush']
    checks.append(('Kush 1 merged session (no exit-cam evidence)', K['session_count'] == 1))
    checks.append(('Kush present (not demoted despite 6h+ gap)', K['status'] in ('present', 'late_arrival')))
    checks.append(('Kush working credited most of the gap', K['working_mins'] >= 300))

    inside = asyncio.run(reports.inside_premises(db=db))
    names_inside = [p['person_name'] for p in inside['people']]
    alice_in = next((p for p in inside['people'] if p['person_name'] == 'Alice'), None)
    checks.append(('Inside-premises lists Alice',  'Alice' in names_inside))
    checks.append(('Alice inside ~40 min',         alice_in and 35 <= alice_in['inside_mins'] <= 45))
    checks.append(('Bob NOT inside (stale)',       'Bob' not in names_inside))

    print('\n' + '=' * 78)
    print(' Inside premises now:', [f"{p['person_name']} ({p['inside_str']})" for p in inside['people']])
    print('-' * 78)
    ok = True
    for label, passed in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {label}")
        ok = ok and passed

    sm = data['summary']
    print('-' * 78)
    print(f"  Summary: present={sm['total_present']} absent={sm['total_absent']} "
          f"late={sm['total_late']} early={sm['total_early_departure']} "
          f"avg_hours={sm['avg_working_hours']} avg_att%={sm['avg_attendance_pct']}")
    print('=' * 78)
    print(' RESULT:', 'ALL PASS' if ok else 'FAILURES PRESENT')

    db.close()
    try: os.unlink(path)
    except OSError: pass
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
