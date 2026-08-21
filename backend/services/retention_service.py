"""
Data retention / deletion.

Archives eligible DetectionLog rows (and their face snapshot images) to a ZIP
file, then deletes the rows and snapshot files from disk. Face embeddings of
registered persons are NEVER touched — recognition keeps working after a purge.

Settings live in instance/retention.json; the last run result in
instance/retention_status.json. Both are auto-created.
"""

import csv
import io
import json
import zipfile
import datetime
from pathlib import Path

from ..config import INSTANCE_DIR, STORAGE_DIR, logger
from ..models import DetectionLog

# ── Paths & defaults ──────────────────────────────────────────────────────────

SETTINGS_FILE = INSTANCE_DIR / 'retention.json'
STATUS_FILE   = INSTANCE_DIR / 'retention_status.json'

# Cycle length band: 40 days … 6 months. The chips are presets; any integer in
# [MIN_DAYS, MAX_DAYS] is accepted and out-of-range values are clamped.
MIN_DAYS      = 40
MAX_DAYS      = 180
ALLOWED_DAYS  = (40, 60, 90, 120, 180)   # UI presets
DEFAULT_DAYS  = 90
PURGE_HOUR    = 2   # daily scheduled purge runs at 02:00 local time


def _clamp_days(value) -> int:
    """Clamp a requested cycle length into the allowed 40–180 day band."""
    try:
        days = int(value)
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return max(MIN_DAYS, min(MAX_DAYS, days))


def _default_export_path() -> Path:
    """Downloads/PEHCHAAN under the current user's home — works on any OS."""
    return Path.home() / 'Downloads' / 'PEHCHAAN'


def _ensure_dir(path: Path) -> Path:
    """Create the directory (and parents) if missing — recreates if deleted."""
    path.mkdir(parents=True, exist_ok=True)
    return path


# ── Settings ──────────────────────────────────────────────────────────────────

def _compute_next_purge(days: int) -> str:
    """The date, `days` from today, on which the next full purge should run."""
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def _parse_date(value) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(value))
    except Exception:
        return None


def _write_settings(settings: dict) -> None:
    _ensure_dir(INSTANCE_DIR)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding='utf-8')


def load_settings() -> dict:
    """
    Read retention settings, falling back to defaults on a missing/corrupt file.

    `retention_days` is the purge *cycle* length; `next_purge` is the date the
    next full archive+wipe runs. A missing/invalid `next_purge` is initialised to
    today + cycle and persisted so the schedule is stable across restarts.
    """
    defaults = {
        'retention_days': DEFAULT_DAYS,
        'export_path': str(_default_export_path()),
        'next_purge': _compute_next_purge(DEFAULT_DAYS),
    }
    try:
        if SETTINGS_FILE.exists():
            data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
            days = _clamp_days(data.get('retention_days', DEFAULT_DAYS))
            path = str(data.get('export_path') or defaults['export_path']).strip()
            path = path or defaults['export_path']
            next_purge = data.get('next_purge')
            settings = {'retention_days': days, 'export_path': path}
            if _parse_date(next_purge) is None:
                next_purge = _compute_next_purge(days)
                _write_settings({**settings, 'next_purge': next_purge})
            settings['next_purge'] = next_purge
            return settings
        # First run — persist defaults so the purge date is fixed from now on.
        _write_settings(defaults)
    except Exception as exc:
        logger.warning(f'retention: bad settings file, using defaults ({exc})')
    return defaults


def save_settings(data: dict) -> dict:
    """Validate and persist retention settings; returns the stored settings.

    Changing the cycle length (`retention_days`) resets `next_purge` to
    today + new cycle so the schedule reflects the new period immediately.
    """
    days = _clamp_days(data.get('retention_days', DEFAULT_DAYS))
    path = str(data.get('export_path') or '').strip()
    if not path:
        path = str(_default_export_path())

    current = load_settings()
    if days != current['retention_days'] or _parse_date(current.get('next_purge')) is None:
        next_purge = _compute_next_purge(days)
    else:
        next_purge = current['next_purge']

    settings = {'retention_days': days, 'export_path': path, 'next_purge': next_purge}
    _write_settings(settings)
    return settings


def _set_next_purge(next_purge_iso: str) -> None:
    """Persist a new next-purge date, preserving the other settings."""
    s = load_settings()
    _write_settings({
        'retention_days': s['retention_days'],
        'export_path': s['export_path'],
        'next_purge': next_purge_iso,
    })


# ── Status ────────────────────────────────────────────────────────────────────

def load_status() -> dict:
    try:
        if STATUS_FILE.exists():
            return json.loads(STATUS_FILE.read_text(encoding='utf-8'))
    except Exception as exc:
        logger.warning(f'retention: bad status file ({exc})')
    return {'last_run': None, 'archive_file': None, 'rows_deleted': 0, 'size_bytes': 0}


def _save_status(status: dict) -> None:
    _ensure_dir(INSTANCE_DIR)
    STATUS_FILE.write_text(json.dumps(status, indent=2), encoding='utf-8')


# ── Archive + purge ───────────────────────────────────────────────────────────

_CSV_COLUMNS = [
    'id', 'person_id', 'person_name', 'person_type', 'status',
    'similarity_score', 'camera_source', 'detected_at', 'event_type',
    'face_snapshot_path',
]


def _rows_to_csv(rows) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_CSV_COLUMNS)
    for r in rows:
        writer.writerow([
            r.id, r.person_id, r.person_name, r.person_type, r.status,
            r.similarity_score, r.camera_source,
            r.detected_at.isoformat() if r.detected_at else '',
            r.event_type, r.face_snapshot_path,
        ])
    return buf.getvalue().encode('utf-8')


def archive_and_purge(db, export_path: str, retention_days: int) -> dict:
    """
    Archive all DetectionLog rows older than `retention_days` to a ZIP, then
    delete those rows and their snapshot image files. Embeddings are untouched.

    Returns a status dict (also persisted to retention_status.json).
    """
    # Always make sure the export folder exists (recreated if deleted), even when
    # there is nothing to archive — so the destination is never missing.
    _ensure_dir(Path(export_path))

    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=retention_days)
    rows = (db.query(DetectionLog)
              .filter(DetectionLog.detected_at < cutoff)
              .order_by(DetectionLog.detected_at.asc())
              .all())

    if not rows:
        status = {
            'last_run': datetime.datetime.utcnow().isoformat(),
            'archive_file': None, 'rows_deleted': 0, 'size_bytes': 0,
        }
        _save_status(status)
        return status

    first = rows[0].detected_at or datetime.datetime.utcnow()
    last  = rows[-1].detected_at or datetime.datetime.utcnow()
    stamp = datetime.date.today().isoformat()
    fname = (f"PECHAAN_{first.strftime('%d_%m_%y')}"
             f"_to_{last.strftime('%d_%m_%y')}.zip")

    out_dir     = _ensure_dir(Path(export_path))
    # Loose reports + the ZIP live together under a dated purge subfolder so a
    # purge is a self-contained record on disk.
    purge_dir   = _ensure_dir(out_dir / f'{stamp}_purge')
    zip_path    = purge_dir / fname

    # Auto-generate the report set BEFORE anything is deleted; written both as
    # loose files in purge_dir and embedded in the ZIP.
    report_files = _generate_reports(db, purge_dir, first, last)

    # Collect snapshot files that actually exist on disk.
    snapshot_files = []
    for r in rows:
        if r.face_snapshot_path:
            p = STORAGE_DIR / r.face_snapshot_path
            if p.exists() and p.is_file():
                snapshot_files.append((r.face_snapshot_path, p))

    # 1) Write the archive first — never delete before it is safely closed.
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('detection_logs.csv', _rows_to_csv(rows))
        for arcname, data in report_files:
            try:
                zf.writestr(f'reports/{arcname}', data)
            except Exception as exc:
                logger.warning(f'retention: could not add report {arcname} ({exc})')
        for rel, p in snapshot_files:
            try:
                zf.write(p, arcname=f'snapshots/{rel}')
            except Exception as exc:
                logger.warning(f'retention: could not add snapshot {p} ({exc})')

    size_bytes = zip_path.stat().st_size if zip_path.exists() else 0

    # 2) Delete snapshot files from disk.
    for _, p in snapshot_files:
        try:
            p.unlink()
        except Exception as exc:
            logger.warning(f'retention: could not delete snapshot {p} ({exc})')

    # 3) Delete the rows.
    rows_deleted = (db.query(DetectionLog)
                      .filter(DetectionLog.detected_at < cutoff)
                      .delete(synchronize_session=False))
    db.commit()

    status = {
        'last_run': datetime.datetime.utcnow().isoformat(),
        'archive_file': str(zip_path),
        'archive_dir': str(purge_dir),
        'reports': [name for name, _ in report_files],
        'rows_deleted': int(rows_deleted),
        'size_bytes': int(size_bytes),
    }
    _save_status(status)
    logger.info(f'retention: archived+purged {rows_deleted} rows → {zip_path}')
    return status


# ── Auto-generated reports (run before each purge) ────────────────────────────

def _person_to_export_dict(db, p) -> dict:
    """Flatten a Person ORM row into the dict shape export_service expects."""
    from ..models import FaceEmbedding
    from sqlalchemy import func
    from .person_status import registration_status
    emb = (db.query(func.count(FaceEmbedding.id))
             .filter(FaceEmbedding.person_id == p.id).scalar() or 0)
    last = (db.query(func.max(DetectionLog.detected_at))
              .filter(DetectionLog.person_id == p.id).scalar())
    keys = ('pehchaan_id', 'name', 'person_type', 'regimental_number',
            'personal_number', 'category', 'rank', 'arm_service', 'unit',
            'appointment', 'group_hq', 'personnel_class', 'trade', 'section',
            'is_archived')
    d = {k: getattr(p, k, None) for k in keys}
    d['embedding_count'] = int(emb)
    d['last_seen'] = last
    d['registration_status'] = registration_status(p, int(emb))
    return d


def _generate_reports(db, out_dir: Path, first, last) -> list:
    """Generate personnel + attendance reports in CSV/Excel/PDF. Writes loose
    files into out_dir and returns a list of (filename, bytes) for the ZIP.
    Each format is best-effort — a missing reportlab never aborts the purge."""
    from . import export_service as ex
    from ..models import Person

    produced: list = []

    def _emit(name: str, builder):
        try:
            data = builder()
        except Exception as exc:
            logger.warning(f'retention: report {name} skipped ({exc})')
            return
        try:
            (out_dir / name).write_bytes(data)
        except Exception as exc:
            logger.warning(f'retention: could not write {name} to disk ({exc})')
        produced.append((name, data))

    # Personnel directory (all persons, archived included for the record).
    persons = db.query(Person).order_by(Person.name).all()
    prows = [_person_to_export_dict(db, p) for p in persons]
    _emit('personnel_directory.csv',  lambda: ex.persons_to_csv(prows))
    _emit('personnel_directory.xlsx', lambda: ex.persons_to_xlsx(prows))
    _emit('personnel_directory.pdf',  lambda: ex.persons_to_pdf(prows))

    # Attendance over the archived window — reuses the same builders as the
    # live Attendance Report page's CSV/PDF download, so the purge archive
    # gets the identical logo, summary, and per-type column layout instead of
    # the old bare-bones 7-column dump.
    try:
        from ..routers.reports import (
            _calc_attendance, _attendance_csv_bytes, _attendance_xlsx_bytes, _build_attendance_pdf,
        )
        att = _calc_attendance(db, first.date(), last.date(), 9, 17, False, None)
        filters = {'Period': f'{first.date()} to {last.date()}'}
        _emit('attendance_report.csv',  lambda: _attendance_csv_bytes(att, first.date(), last.date(), filters))
        _emit('attendance_report.xlsx', lambda: _attendance_xlsx_bytes(att, first.date(), last.date(), filters))
        _emit('attendance_report.pdf',  lambda: _build_attendance_pdf(att, first.date(), last.date(), filters))
    except Exception as exc:
        logger.warning(f'retention: attendance report skipped ({exc})')

    return produced


# ── Info (for the Settings UI) ────────────────────────────────────────────────

def get_retention_info(db) -> dict:
    """Settings + next purge date + total log count + days-until-purge warning level.

    Under the cycle model every purge wipes *all* detection logs, so the count
    surfaced here is the total number of rows (everything due on `next_purge`).
    """
    settings = load_settings()
    # Recreate the export folder if it was deleted — best-effort, never fatal.
    try:
        _ensure_dir(Path(settings['export_path']))
    except Exception as exc:
        logger.warning(f'retention: could not ensure export path ({exc})')

    total = db.query(DetectionLog).count()

    next_purge_date = _parse_date(settings.get('next_purge'))
    days_until = None
    if next_purge_date is not None:
        days_until = (next_purge_date - datetime.date.today()).days

    warning_level = 'none'
    if days_until is not None:
        if days_until <= 1:
            warning_level = 'day'
        elif days_until <= 7:
            warning_level = 'week'

    return {
        **settings,
        'eligible_rows': int(total),
        'days_until_purge': days_until,
        'warning_level': warning_level,
    }


# ── On-demand test purge ──────────────────────────────────────────────────────

def test_purge(db) -> dict:
    """
    Run a full archive+wipe of *all* detection logs right now, then verify the
    round-trip by re-reading the produced ZIP. Returns a report the UI shows so
    the user can confirm logs were saved to a ZIP and deleted (Windows + Linux).
    """
    settings = load_settings()
    rows_before = db.query(DetectionLog).count()
    status = archive_and_purge(db, settings['export_path'], retention_days=0)
    rows_after = db.query(DetectionLog).count()

    zip_path = status.get('archive_file')
    report = {
        'rows_before': int(rows_before),
        'rows_after': int(rows_after),
        'rows_deleted': int(status.get('rows_deleted', 0)),
        'zip_path': zip_path,
        'zip_exists': False,
        'csv_present': False,
        'snapshot_count': 0,
        'size_bytes': int(status.get('size_bytes', 0)),
        'ok': False,
    }

    if zip_path and Path(zip_path).exists():
        report['zip_exists'] = True
        try:
            with zipfile.ZipFile(zip_path) as zf:
                names = zf.namelist()
            report['csv_present'] = 'detection_logs.csv' in names
            report['snapshot_count'] = sum(1 for n in names if n.startswith('snapshots/'))
        except Exception as exc:
            logger.warning(f'retention: could not verify test ZIP ({exc})')

    # OK if everything was removed and (nothing to archive, or a valid ZIP exists).
    report['ok'] = (
        rows_after == 0
        and (rows_before == 0 or (report['zip_exists'] and report['csv_present']))
    )
    return report


# ── Scheduled job ─────────────────────────────────────────────────────────────

def scheduled_purge_job(db_factory) -> None:
    """
    Called daily as a cheap heartbeat. Acts only when today has reached the
    stored `next_purge` date — then archives + wipes *all* logs and advances the
    date by one cycle. Effectively runs once per retention period. Never raises.
    """
    db = None
    try:
        db = db_factory()
        settings = load_settings()
        next_purge = _parse_date(settings.get('next_purge'))
        if next_purge is not None and datetime.date.today() >= next_purge:
            archive_and_purge(db, settings['export_path'], retention_days=0)
            new_next = datetime.date.today() + datetime.timedelta(days=settings['retention_days'])
            _set_next_purge(new_next.isoformat())
            logger.info(f'retention: cycle purge done; next purge {new_next.isoformat()}')
    except Exception as exc:
        logger.error(f'retention: scheduled purge failed ({exc})')
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
