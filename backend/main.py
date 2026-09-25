import warnings
# insightface calls scikit-image's deprecated SimilarityTransform.estimate(); silence it
# until the insightface library ships a fix (the call is in insightface/utils/face_align.py)
warnings.filterwarnings('ignore', message='`estimate` is deprecated', category=FutureWarning)
warnings.filterwarnings('ignore', message='`SimilarityTransform`', category=FutureWarning)

import asyncio
import base64
import cv2
import datetime
import io
import numpy as np
import os
import re
import shutil
import tempfile
import uuid
import uvicorn
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
from fastapi import FastAPI, Depends, File, UploadFile, HTTPException, Body, Query, Form, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session
from pathlib import Path

from .config import STORAGE_DIR, CPU_COUNT, logger
from .database import engine, get_session, Base
from .models import Person, FaceEmbedding, DetectionLog, PersonHistory, LatePermission
from .schemas import (
    PersonCreate, PersonOut, PersonUpdate, TransferRequest, PersonHistoryOut,
    EmbeddingBatchResponse, EmbeddingRejection,
    VideoEmbeddingResponse,
    RecognitionResult, FaceResult,
)
from .services.pehchaan_id import build_pehchaan_id
from .services.model_download import ensure_models
from .services.detection_service import FaceDetector
from .services.recognition_service import get_recognizer
from .services.storage_service import ensure_storage_dirs, store_embedding, load_embeddings
from .services.person_status import registration_status as _registration_status
from .routers.cameras   import router as cameras_router
from .routers.system    import router as system_router
from .routers.reports   import router as reports_router
from .routers.retention import router as retention_router
from .routers.activity  import router as activity_router
from .routers.backup    import router as backup_router
from .routers.logs      import router as logs_router
from .routers.late_permissions import router as late_permissions_router
from .routers.stations import router as stations_router
from .routers.intelligence import router as intelligence_router
from .routers.named_objects import router as named_objects_router
from .routers.auth import router as auth_router
from .routers.fingerprint_attendance import router as fingerprint_attendance_router
from .video_analysis.router import router as video_analysis_router

# ── DB tables ─────────────────────────────────────────────────────────────────
Base.metadata.create_all(bind=engine)

app = FastAPI(title='PECHAAN 2.0 — Worker & Factory Intelligence', version='2.0.0')

app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)

app.include_router(cameras_router)
app.include_router(system_router)
app.include_router(reports_router)
app.include_router(retention_router)
app.include_router(late_permissions_router)
app.include_router(activity_router)
app.include_router(backup_router)
app.include_router(logs_router)
app.include_router(stations_router)
app.include_router(intelligence_router)
app.include_router(named_objects_router)
app.include_router(auth_router)
app.include_router(fingerprint_attendance_router)
app.include_router(video_analysis_router)

# Static: face snapshots
if STORAGE_DIR.is_dir():
    app.mount('/storage', StaticFiles(directory=STORAGE_DIR), name='storage')


# ── Startup ───────────────────────────────────────────────────────────────────

def _run_migrations():
    """Add new columns to existing tables (SQLite does not auto-migrate)."""
    from sqlalchemy import inspect, text
    inspector = inspect(engine)
    if 'persons' in inspector.get_table_names():
        cols = {c['name'] for c in inspector.get_columns('persons')}
        if 'notes' not in cols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE persons ADD COLUMN notes TEXT'))
                conn.commit()
            logger.info('Migration: added persons.notes')
        if 'person_type' not in cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE persons ADD COLUMN person_type TEXT DEFAULT 'military'"))
                conn.commit()
            logger.info('Migration: added persons.person_type')

        # ── PEHCHAAN v2 person columns ──────────────────────────────────────────
        _PERSON_V2_COLUMNS = {
            'pehchaan_id':        'TEXT',
            'regimental_number':  'TEXT',
            'personal_number':    'TEXT',
            'is_archived':        'INTEGER DEFAULT 0',
            'archived_at':        'DATETIME',
            'category':           'TEXT',
            'rank':               'TEXT',
            'arm_service':        'TEXT',
            'unit':               'TEXT',
            'appointment':        'TEXT',
            'service_number':     'TEXT',
            'date_of_commission': 'TEXT',
            'date_of_retirement': 'TEXT',
            'group_hq':           'TEXT',
            'personnel_class':    'TEXT',
            'trade':              'TEXT',
            'section':            'TEXT',
            'vip_number':         'TEXT',
            'vip_category':       'TEXT',
            'vip_notes':          'TEXT',
            'suspect_number':     'TEXT',
            'threat_level':       'TEXT',
            'suspect_reason':     'TEXT',
            'case_reference':     'TEXT',
            'phone':              'TEXT',
            'branch':             'TEXT',
            'college':            'TEXT',
            'contract_end_date':  'TEXT',
            'contractor_name':    'TEXT',
        }
        for col, ddl in _PERSON_V2_COLUMNS.items():
            if col not in cols:
                with engine.connect() as conn:
                    conn.execute(text(f'ALTER TABLE persons ADD COLUMN {col} {ddl}'))
                    conn.commit()
                logger.info(f'Migration: added persons.{col}')
    if 'detection_logs' in inspector.get_table_names():
        dcols = {c['name'] for c in inspector.get_columns('detection_logs')}
        if 'person_type' not in dcols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE detection_logs ADD COLUMN person_type TEXT'))
                conn.commit()
            logger.info('Migration: added detection_logs.person_type')

    # ── PECHAAN 2.0: worker_roles & activity_logs ────────────────────────────────
    if 'worker_roles' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE worker_roles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(person_id) REFERENCES persons(id)
                )
            '''))
            conn.execute(text('CREATE UNIQUE INDEX ix_worker_roles_person ON worker_roles(person_id)'))
            conn.commit()
        logger.info('Migration: created worker_roles table')

    if 'activity_logs' in inspector.get_table_names():
        acols = {c['name'] for c in inspector.get_columns('activity_logs')}
        if 'posture' not in acols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE activity_logs ADD COLUMN posture TEXT'))
                conn.commit()
            logger.info('Migration: added activity_logs.posture')
        if 'long_idle' not in acols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE activity_logs ADD COLUMN long_idle INTEGER NOT NULL DEFAULT 0'))
                conn.commit()
            logger.info('Migration: added activity_logs.long_idle')
    else:
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id INTEGER,
                    person_name TEXT,
                    role TEXT,
                    activity TEXT,
                    state TEXT,
                    confidence REAL,
                    camera_source TEXT,
                    posture TEXT,
                    long_idle INTEGER NOT NULL DEFAULT 0,
                    started_at TIMESTAMP,
                    ended_at TIMESTAMP,
                    FOREIGN KEY(person_id) REFERENCES persons(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_activity_person_time ON activity_logs(person_id, started_at)'))
            conn.execute(text('CREATE INDEX ix_activity_time ON activity_logs(started_at)'))
            conn.commit()
        logger.info('Migration: created activity_logs table')

    # ── PECHAAN 2.0: Daily-Review activity snapshots ─────────────────────────────
    if 'activity_snapshots' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE activity_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    taken_at TIMESTAMP NOT NULL,
                    verdict TEXT,
                    posture TEXT,
                    camera_source TEXT,
                    path TEXT NOT NULL,
                    FOREIGN KEY(person_id) REFERENCES persons(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_actsnap_person_time ON activity_snapshots(person_id, taken_at)'))
            conn.commit()
        logger.info('Migration: created activity_snapshots table')

    # ── PECHAAN 2.0: manual Daily-Review working/not-working overrides ────────────
    if 'activity_overrides' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE activity_overrides (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    start_ts TIMESTAMP NOT NULL,
                    end_ts TIMESTAMP NOT NULL,
                    verdict TEXT NOT NULL,
                    note TEXT,
                    reviewed_by TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(person_id) REFERENCES persons(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_override_person_day ON activity_overrides(person_id, day)'))
            conn.commit()
        logger.info('Migration: created activity_overrides table')

    # ── Activity Dashboard real-identity fix: person_id/person_name on the
    # Level 9-15 worker_track_id-only tables, so the Factory Activity State
    # UI can show a real name instead of an anonymous "Worker N" track id.
    if 'contact_event_records' in inspector.get_table_names():
        ccols = {c['name'] for c in inspector.get_columns('contact_event_records')}
        if 'person_id' not in ccols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE contact_event_records ADD COLUMN person_id INTEGER'))
                conn.commit()
            logger.info('Migration: added contact_event_records.person_id')
        if 'person_name' not in ccols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE contact_event_records ADD COLUMN person_name TEXT'))
                conn.commit()
            logger.info('Migration: added contact_event_records.person_name')

    if 'factory_state_interval_records' in inspector.get_table_names():
        fcols = {c['name'] for c in inspector.get_columns('factory_state_interval_records')}
        if 'person_id' not in fcols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE factory_state_interval_records ADD COLUMN person_id INTEGER'))
                conn.commit()
            logger.info('Migration: added factory_state_interval_records.person_id')
        if 'person_name' not in fcols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE factory_state_interval_records ADD COLUMN person_name TEXT'))
                conn.commit()
            logger.info('Migration: added factory_state_interval_records.person_name')

    # ── LEVEL 7: Station / Zone / Machine / Workpiece / Material ─────────────────
    # Base.metadata.create_all() (already run at import time) creates these
    # brand-new tables before this function ever runs, so these blocks are
    # normally no-ops — kept for explicit startup logging, matching the
    # existing (also largely redundant) convention above.
    if 'stations' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE stations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    camera_id INTEGER,
                    polygon_json TEXT NOT NULL,
                    expected_activities_json TEXT,
                    relevant_prompts_json TEXT,
                    allowed_worker_occupancy INTEGER,
                    cycle_seconds REAL,
                    machine_state_source TEXT DEFAULT 'manual',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            '''))
            conn.execute(text('CREATE INDEX ix_stations_camera ON stations(camera_id)'))
            conn.commit()
        logger.info('Migration: created stations table')
    else:
        # Phase 2 (multi-model tool detection): relevant_prompts_json added
        # to an already-existing stations table — same ALTER TABLE pattern
        # used for persons/detection_logs/activity_logs/etc. above.
        scols = {c['name'] for c in inspector.get_columns('stations')}
        if 'relevant_prompts_json' not in scols:
            with engine.connect() as conn:
                conn.execute(text('ALTER TABLE stations ADD COLUMN relevant_prompts_json TEXT'))
                conn.commit()
            logger.info('Migration: added stations.relevant_prompts_json')

    if 'zones' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE zones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    station_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    polygon_json TEXT NOT NULL,
                    zone_type TEXT NOT NULL DEFAULT 'generic',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(station_id) REFERENCES stations(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_zones_station ON zones(station_id)'))
            conn.commit()
        logger.info('Migration: created zones table')

    if 'machines' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE machines (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    station_id INTEGER,
                    name TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'unknown',
                    state_source TEXT NOT NULL DEFAULT 'manual',
                    state_updated_at TIMESTAMP,
                    FOREIGN KEY(station_id) REFERENCES stations(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_machines_station ON machines(station_id)'))
            conn.commit()
        logger.info('Migration: created machines table')

    if 'workpieces' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE workpieces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    station_id INTEGER,
                    zone_id INTEGER,
                    label TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(station_id) REFERENCES stations(id),
                    FOREIGN KEY(zone_id) REFERENCES zones(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_workpieces_station ON workpieces(station_id)'))
            conn.execute(text('CREATE INDEX ix_workpieces_zone ON workpieces(zone_id)'))
            conn.commit()
        logger.info('Migration: created workpieces table')

    if 'materials' not in inspector.get_table_names():
        with engine.connect() as conn:
            conn.execute(text('''
                CREATE TABLE materials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    station_id INTEGER,
                    zone_id INTEGER,
                    label TEXT NOT NULL,
                    quantity REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(station_id) REFERENCES stations(id),
                    FOREIGN KEY(zone_id) REFERENCES zones(id)
                )
            '''))
            conn.execute(text('CREATE INDEX ix_materials_station ON materials(station_id)'))
            conn.execute(text('CREATE INDEX ix_materials_zone ON materials(zone_id)'))
            conn.commit()
        logger.info('Migration: created materials table')

    _backfill_pehchaan_ids()


def _backfill_pehchaan_ids():
    """Generate a PEHCHAAN ID for any existing person that lacks one."""
    from .services.pehchaan_id import build_pehchaan_id
    db = get_session()
    try:
        missing = db.query(Person).filter(
            (Person.pehchaan_id.is_(None)) | (Person.pehchaan_id == '')
        ).all()
        if not missing:
            return
        for p in missing:
            p.pehchaan_id = build_pehchaan_id(p)
        db.commit()
        logger.info(f'Migration: backfilled {len(missing)} PEHCHAAN ID(s)')
    except Exception as exc:
        db.rollback()
        logger.error(f'Migration: pehchaan_id backfill failed ({exc})')
    finally:
        db.close()


# Run schema migrations immediately on module load
try:
    _run_migrations()
except Exception as _mig_err:
    logger.warning(f"Initial migration check encountered: {_mig_err}")


def _seconds_until_2am() -> float:
    """Seconds from now until the next 02:00 local time."""
    from .services.retention_service import PURGE_HOUR
    now = datetime.datetime.now()
    nxt = now.replace(hour=PURGE_HOUR, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += datetime.timedelta(days=1)
    return (nxt - now).total_seconds()


async def _daily_retention_loop():
    """Daily 02:00 heartbeat: the job itself only purges once its scheduled
    next-purge date arrives, so this effectively runs once per retention cycle."""
    from .services.retention_service import scheduled_purge_job
    while True:
        await asyncio.sleep(_seconds_until_2am())
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, scheduled_purge_job, get_session)
        try:
            from .services.camera_service import prune_activity_snapshots
            await loop.run_in_executor(None, prune_activity_snapshots)
        except Exception as exc:
            logger.warning(f'activity-snapshot prune failed: {exc}')


@app.on_event('startup')
async def startup_event():
    ensure_storage_dirs()
    ensure_models()
    _run_migrations()
    try:
        _cleanup_stale_tmp_imports()
    except Exception as exc:
        logger.error(f'tmp_imports cleanup failed: {exc}')
    asyncio.create_task(_daily_retention_loop())
    # LEVEL 18: memory-leak detection — a single daemon thread samples this
    # process's RSS every 60s; idempotent, so safe even if something else
    # (a test) already started it.
    try:
        from .services import memory_watchdog
        memory_watchdog.start()
    except Exception as exc:
        logger.error(f'memory watchdog start failed: {exc}')
    # Auto-start saved cameras on boot (instead of lazily on first stream
    # request) so the persisted camera config comes up immediately. Run off the
    # event loop since camera init opens captures / loads embeddings.
    try:
        from .services.camera_service import get_camera_manager
        await asyncio.get_event_loop().run_in_executor(None, get_camera_manager)
    except Exception as exc:
        logger.error(f'camera auto-start failed: {exc}')
    logger.info('Pehchan backend ready')


@app.on_event('shutdown')
async def shutdown_event():
    """Release all cameras on Ctrl-C / uvicorn shutdown so the LED turns off."""
    try:
        from .services.camera_service import get_camera_manager
        get_camera_manager().stop_all()
    except Exception:
        pass


# ── Dependency ────────────────────────────────────────────────────────────────

def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()


# ── Health ────────────────────────────────────────────────────────────────────

@app.get('/health')
async def health():
    return {'status': 'ok', 'version': '1.2.6'}


# ── Config ────────────────────────────────────────────────────────────────────

@app.get('/config')
async def get_config_endpoint():
    from .config import RECOGNITION_MODEL, get_threshold
    return {'threshold': get_threshold(), 'model': RECOGNITION_MODEL}


@app.post('/config')
async def update_config(body: dict = Body({})):
    if 'threshold' in body:
        from .config import set_threshold
        set_threshold(body['threshold'])
    from .config import RECOGNITION_MODEL, get_threshold
    return {'threshold': get_threshold(), 'model': RECOGNITION_MODEL}


# ── Persons ───────────────────────────────────────────────────────────────────

# Fields that, when changed, alter the PEHCHAAN ID role-path → trigger regen.
_ID_PATH_FIELDS = (
    'person_type', 'arm_service', 'unit', 'category',          # military
    'group_hq', 'personnel_class', 'trade', 'branch',          # civilian
)


def _emb_count(db, person_id: int) -> int:
    return (db.query(func.count(FaceEmbedding.id))
              .filter(FaceEmbedding.person_id == person_id).scalar() or 0)


def _last_seen(db, person_id: int):
    return (db.query(func.max(DetectionLog.detected_at))
              .filter(DetectionLog.person_id == person_id).scalar())


# NOTE: 'trade' is deliberately NOT in this set. It's reused for IP Trade,
# Apprentice Trade, and Outsourcing Contract Type — several of which are
# acronyms (TCM, CMO, VMAA/FV) that word-capitalize() would corrupt (e.g.
# 'CMO' -> 'Cmo'). Values come from a curated dropdown or an explicit
# "Other…" the user typed, so they should be stored exactly as given.
_PROPER_FIELDS = {'name', 'appointment', 'section'}


def _proper(text: Optional[str]) -> Optional[str]:
    """Excel-style PROPER: capitalize first letter of every word, rest lowercase."""
    if not text:
        return text
    return ' '.join(w.capitalize() for w in str(text).split())


def _to_person_out(db, p: Person) -> PersonOut:
    emb_count = _emb_count(db, p.id)
    out = PersonOut.model_validate(p)
    out.embedding_count     = emb_count
    out.last_seen           = _last_seen(db, p.id)
    out.is_archived         = bool(p.is_archived)
    out.registration_status = _registration_status(p, emb_count)
    return out


def _log_history(db, person_id, change_type, field=None, old=None, new=None, by=None):
    db.add(PersonHistory(
        person_id=person_id, change_type=change_type, field_changed=field,
        old_value=None if old is None else str(old),
        new_value=None if new is None else str(new),
        changed_by=by,
    ))


def _refresh_cameras():
    try:
        from .services.camera_service import get_camera_manager
        get_camera_manager().refresh()
    except Exception:
        pass


@app.get('/persons', response_model=list[PersonOut])
async def list_persons(
    archived:        bool          = Query(False),
    q:               Optional[str] = Query(None),
    person_type:     Optional[str] = Query(None),
    category:        Optional[str] = Query(None),
    arm_service:     Optional[str] = Query(None),
    unit:            Optional[str] = Query(None),
    rank:            Optional[str] = Query(None),
    group_hq:        Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    trade:           Optional[str] = Query(None),
    section:         Optional[str] = Query(None),
    appointment:     Optional[str] = Query(None),  # military Appointment, or civilian Designation
    db: Session = Depends(get_db),
):
    query = db.query(Person).filter(Person.is_archived == (1 if archived else 0))

    if person_type:     query = query.filter(Person.person_type == person_type)
    if category:        query = query.filter(Person.category == category)
    if arm_service:     query = query.filter(Person.arm_service == arm_service)
    if unit:            query = query.filter(Person.unit == unit)
    if rank:            query = query.filter(Person.rank == rank)
    if group_hq:        query = query.filter(Person.group_hq == group_hq)
    if personnel_class: query = query.filter(Person.personnel_class == personnel_class)
    if trade:           query = query.filter(Person.trade == trade)
    if section:         query = query.filter(Person.section == section)
    if appointment:     query = query.filter(Person.appointment == appointment)
    if q:
        like = f'%{q.strip()}%'
        query = query.filter(
            (Person.name.ilike(like)) |
            (Person.pehchaan_id.ilike(like)) |
            (Person.regimental_number.ilike(like)) |
            (Person.personal_number.ilike(like))
        )

    persons = query.order_by(Person.name).all()
    return [_to_person_out(db, p) for p in persons]


def _find_by_number(db, person_type: str, regt: Optional[str], personal: Optional[str]):
    """Find an existing person by their type-appropriate unique number."""
    if (person_type or '').lower() == 'civilian':
        if personal and personal.strip():
            return db.query(Person).filter(Person.personal_number == personal.strip()).first()
    else:
        if regt and regt.strip():
            return db.query(Person).filter(Person.regimental_number == regt.strip()).first()
    return None


def _find_by_any_identifier(db, identifier: str):
    """Used by the bulk photo-folder import — a folder name could be any
    person's `personal_number` (Contract No / Token No / T No. / Service No —
    whichever convention that batch of photos used) or their `phone`, so try
    both, across every civilian sub-category, rather than assuming one field.

    Tier 1: exact `normalize_id()` match against personal_number, then a
    digits-only match against phone. Tier 2 (fallback, numeric candidates
    only): compare against the digit-only *core* of every stored
    personal_number — this is what lets a bare '2069' found in a filename
    match a stored Outsourcing number like '0S2069' without knowing that
    prefix convention up front, while equality (not substring) keeps it safe
    from false positives."""
    from .services.id_utils import normalize_id, digits_only

    ident = (identifier or '').strip()
    if not ident:
        return None

    norm = normalize_id(ident)
    person = db.query(Person).filter(Person.personal_number == norm).first()
    if person:
        return person

    digits = digits_only(ident)
    if digits:
        # Compare digits-only so '+91 8271796421' / '8271796421' both match.
        for p in db.query(Person).filter(Person.phone.isnot(None)).all():
            if digits_only(p.phone) == digits:
                return p

    if digits and len(digits) >= 3:
        # Leading zeros stripped on both sides — prefixed formats like
        # Outsourcing's '0S2069' reduce to '02069' after dropping the letter,
        # but a bare '2069' found in a filename has no way to know that
        # zero belongs to the prefix, not the number (see id_utils.py).
        wanted = digits.lstrip('0') or '0'
        for p in db.query(Person).filter(Person.personal_number.isnot(None)).all():
            if (digits_only(p.personal_number).lstrip('0') or '0') == wanted:
                return p

    return None


@app.post('/persons', response_model=PersonOut)
async def create_person(person: PersonCreate, db: Session = Depends(get_db)):
    from .services.id_utils import normalize_id

    # Same name alone is NOT a duplicate — real rosters have multiple people
    # sharing a common name (e.g. several "Arjun Kumar" with different Token/
    # Service Numbers). Only block on name when there's no other identifier
    # at all to tell them apart; if one is given, the number/phone checks
    # below are the real duplicate guard.
    has_identifier = any((getattr(person, f, None) or '').strip() for f in
                          ('regimental_number', 'personal_number', 'vip_number', 'suspect_number', 'phone'))
    if not has_identifier and db.query(Person).filter(Person.name == person.name.strip()).first():
        raise HTTPException(status_code=400,
            detail='Person with this name already exists — add a Personal/Regimental Number or Phone to register another person with the same name.')

    # Normalize so "P-5091" / "p 5091" / "P5091" always land as the same
    # stored value, regardless of how the user typed it.
    if person.personal_number and person.personal_number.strip():
        person.personal_number = normalize_id(person.personal_number)

    # Duplicate unique-number check (PRD §6.3).
    if person.regimental_number and person.regimental_number.strip():
        if db.query(Person).filter(Person.regimental_number == person.regimental_number.strip()).first():
            raise HTTPException(status_code=400, detail='This Regimental Number is already registered.')
    if person.personal_number and person.personal_number.strip():
        if db.query(Person).filter(Person.personal_number == person.personal_number.strip()).first():
            raise HTTPException(status_code=400, detail='This Personal Number is already registered.')

    data = person.model_dump()
    for f in _PROPER_FIELDS:
        if data.get(f):
            data[f] = _proper(str(data[f]).strip())
    new_person = Person(**{k: v for k, v in data.items() if hasattr(Person, k)})
    db.add(new_person)
    db.commit()
    db.refresh(new_person)

    new_person.pehchaan_id = build_pehchaan_id(new_person)
    db.commit()
    db.refresh(new_person)

    _refresh_cameras()
    return _to_person_out(db, new_person)


# ── Bulk xlsx roster import ────────────────────────────────────────────────────
# Two-step preview/commit so the browser only has to upload the file once: the
# preview stages it under STORAGE_DIR/tmp_imports/{import_id}.xlsx and the
# commit call re-reads that staged copy. Recognizes 3 known HR roster formats
# (Apprentice / Outsourcing / IP RollReport) — see xlsx_import_service.py.

_TMP_IMPORT_MAX_AGE_SECS = 3600  # orphaned previews the user never confirmed


def _tmp_import_dir() -> Path:
    return STORAGE_DIR / 'tmp_imports'


def _cleanup_stale_tmp_imports():
    import time
    d = _tmp_import_dir()
    if not d.exists():
        return
    now = time.time()
    for f in d.glob('*.xlsx'):
        try:
            if now - f.stat().st_mtime > _TMP_IMPORT_MAX_AGE_SECS:
                f.unlink()
        except OSError:
            pass


@app.post('/persons/import/xlsx/preview')
async def preview_xlsx_import(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Stages the uploaded roster and returns a dry-run summary — does not
    write anything to the database."""
    from .services.xlsx_import_service import preview_import

    _cleanup_stale_tmp_imports()
    content = await file.read()
    import_id = uuid.uuid4().hex
    dest = _tmp_import_dir() / f'{import_id}.xlsx'
    dest.write_bytes(content)

    result = preview_import(content, db)
    result['import_id'] = import_id
    return result


@app.post('/persons/import/xlsx/{import_id}/commit')
async def commit_xlsx_import(import_id: str, db: Session = Depends(get_db)):
    """Re-reads the staged file from the matching preview call and actually
    creates/updates Person records. Existing matches (by personal_number +
    personnel_class) are updated in place; new rows are created exactly like
    the normal Register flow. Never touches embeddings."""
    from .services.xlsx_import_service import commit_import

    # Reject path traversal / anything that isn't the hex token we generated.
    if not re.fullmatch(r'[0-9a-f]{32}', import_id):
        raise HTTPException(status_code=400, detail='Invalid import id')
    src = _tmp_import_dir() / f'{import_id}.xlsx'
    if not src.exists():
        raise HTTPException(status_code=404, detail='This import has expired or was already completed — please re-upload the file.')

    content = src.read_bytes()
    result = commit_import(content, db)
    try:
        src.unlink()
    except OSError:
        pass
    _refresh_cameras()
    return result


@app.patch('/persons/{person_id}', response_model=PersonOut)
async def update_person(person_id: int, payload: PersonUpdate, db: Session = Depends(get_db)):
    """Edit fields / complete a pending_details record. Logs each change and
    regenerates the PEHCHAAN ID when a role-path field changes."""
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')

    from .services.id_utils import normalize_id

    changes = payload.model_dump(exclude_unset=True)
    if changes.get('personal_number'):
        changes['personal_number'] = normalize_id(changes['personal_number'])

    # Same name alone is NOT a duplicate (see create_person) — only block a
    # rename onto an existing name when this person has no other identifier
    # (post-edit) to distinguish them from that namesake.
    def _merged(f):
        return (changes[f] if f in changes else getattr(person, f)) or ''
    has_identifier = any(str(_merged(f)).strip() for f in
                          ('regimental_number', 'personal_number', 'vip_number', 'suspect_number', 'phone'))

    path_changed = False
    for field, new_val in changes.items():
        if not hasattr(Person, field):
            continue
        old_val = getattr(person, field)
        if (old_val or None) == (new_val or None):
            continue
        # Uniqueness guards on number/name.
        if field == 'name' and new_val and not has_identifier and db.query(Person).filter(
                Person.name == str(new_val).strip(), Person.id != person_id).first():
            raise HTTPException(status_code=400,
                detail='Another person already has this name — add a Personal/Regimental Number or Phone to distinguish them.')
        if field == 'regimental_number' and new_val and db.query(Person).filter(
                Person.regimental_number == str(new_val).strip(), Person.id != person_id).first():
            raise HTTPException(status_code=400, detail='This Regimental Number is already registered.')
        if field == 'personal_number' and new_val and db.query(Person).filter(
                Person.personal_number == str(new_val).strip(), Person.id != person_id).first():
            raise HTTPException(status_code=400, detail='This Personal Number is already registered.')

        ctype = 'promotion' if field == 'rank' else 'edit'
        _log_history(db, person_id, ctype, field, old_val, new_val)
        if isinstance(new_val, str):
            v = str(new_val).strip()
            setattr(person, field, _proper(v) if field in _PROPER_FIELDS else v)
        else:
            setattr(person, field, new_val)
        if field in _ID_PATH_FIELDS:
            path_changed = True

    if path_changed:
        old_id = person.pehchaan_id
        person.pehchaan_id = build_pehchaan_id(person)
        if old_id != person.pehchaan_id:
            _log_history(db, person_id, 'id_change', 'pehchaan_id', old_id, person.pehchaan_id)

    db.commit()
    db.refresh(person)
    _refresh_cameras()
    return _to_person_out(db, person)


@app.post('/persons/{person_id}/transfer', response_model=PersonOut)
async def transfer_person(person_id: int, payload: TransferRequest, db: Session = Depends(get_db)):
    """Posted-in/out transfer (PRD §10.1). Updates unit/section/department, logs
    old→new, and regenerates the PEHCHAAN ID. Embeddings untouched."""
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')
    if person.person_type in ('vip', 'suspect'):
        raise HTTPException(status_code=400, detail='VIP/Suspect records have no unit/posting to transfer')

    changes = payload.model_dump(exclude_unset=True)
    path_changed = False
    for field, new_val in changes.items():
        if new_val is None or not hasattr(Person, field):
            continue
        old_val = getattr(person, field)
        if (old_val or None) == (new_val or None):
            continue
        _log_history(db, person_id, 'transfer', field, old_val, new_val)
        setattr(person, field, str(new_val).strip() if isinstance(new_val, str) else new_val)
        if field in _ID_PATH_FIELDS:
            path_changed = True

    if path_changed:
        old_id = person.pehchaan_id
        person.pehchaan_id = build_pehchaan_id(person)
        if old_id != person.pehchaan_id:
            _log_history(db, person_id, 'id_change', 'pehchaan_id', old_id, person.pehchaan_id)

    db.commit()
    db.refresh(person)
    _refresh_cameras()
    return _to_person_out(db, person)


@app.post('/persons/{person_id}/archive', response_model=PersonOut)
async def archive_person(person_id: int, db: Session = Depends(get_db)):
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')
    if not person.is_archived:
        person.is_archived = 1
        person.archived_at = datetime.datetime.utcnow()
        _log_history(db, person_id, 'archive', 'is_archived', '0', '1')
        db.commit()
        db.refresh(person)
        _refresh_cameras()   # archived persons render with an orange box
    return _to_person_out(db, person)


@app.post('/persons/{person_id}/unarchive', response_model=PersonOut)
async def unarchive_person(person_id: int, db: Session = Depends(get_db)):
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')
    if person.is_archived:
        person.is_archived = 0
        person.archived_at = None
        _log_history(db, person_id, 'unarchive', 'is_archived', '1', '0')
        db.commit()
        db.refresh(person)
        _refresh_cameras()
    return _to_person_out(db, person)


@app.get('/persons/{person_id}/history', response_model=list[PersonHistoryOut])
async def person_history(person_id: int, db: Session = Depends(get_db)):
    if not db.query(Person).filter(Person.id == person_id).first():
        raise HTTPException(status_code=404, detail='Person not found')
    return (db.query(PersonHistory)
              .filter(PersonHistory.person_id == person_id)
              .order_by(PersonHistory.changed_at.desc()).all())


@app.get('/persons/export')
async def export_persons(
    format:          str           = Query('csv'),   # csv | xlsx | pdf
    group_by:        Optional[str] = Query(None),
    archived:        bool          = Query(False),
    q:               Optional[str] = Query(None),
    person_type:     Optional[str] = Query(None),
    category:        Optional[str] = Query(None),
    arm_service:     Optional[str] = Query(None),
    unit:            Optional[str] = Query(None),
    rank:            Optional[str] = Query(None),
    group_hq:        Optional[str] = Query(None),
    personnel_class: Optional[str] = Query(None),
    trade:           Optional[str] = Query(None),
    section:         Optional[str] = Query(None),
    appointment:     Optional[str] = Query(None),  # military Appointment, or civilian Designation
    db: Session = Depends(get_db),
):
    from .services import export_service as ex

    query = db.query(Person).filter(Person.is_archived == (1 if archived else 0))
    if person_type:     query = query.filter(Person.person_type == person_type)
    if category:        query = query.filter(Person.category == category)
    if arm_service:     query = query.filter(Person.arm_service == arm_service)
    if unit:            query = query.filter(Person.unit == unit)
    if rank:            query = query.filter(Person.rank == rank)
    if group_hq:        query = query.filter(Person.group_hq == group_hq)
    if personnel_class: query = query.filter(Person.personnel_class == personnel_class)
    if trade:           query = query.filter(Person.trade == trade)
    if section:         query = query.filter(Person.section == section)
    if appointment:     query = query.filter(Person.appointment == appointment)
    if q:
        like = f'%{q.strip()}%'
        query = query.filter(
            (Person.name.ilike(like)) | (Person.pehchaan_id.ilike(like)) |
            (Person.regimental_number.ilike(like)) | (Person.personal_number.ilike(like))
        )

    persons = query.order_by(Person.name).all()
    rows = [_to_person_out(db, p).model_dump() for p in persons]

    gb = group_by if group_by in ex.GROUPABLE_FIELDS else None
    stamp = datetime.datetime.now().strftime('%d%m%y')
    base  = f'PEHCHAAN_personnel_{stamp}'
    fmt   = (format or 'csv').lower()

    filters = {
        'Type': person_type, 'Category/Designation Group': category, 'Rank': rank,
        'Arm/Service': arm_service, 'Unit': unit, 'Group': group_hq, 'Class': personnel_class,
        'Trade': trade, 'Section': section, 'Appointment/Designation': appointment,
        'Search': q,
    }

    try:
        if fmt == 'xlsx':
            data = ex.persons_to_xlsx(rows, group_by=gb, filters=filters)
            media = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ext = 'xlsx'
        elif fmt == 'pdf':
            data = ex.persons_to_pdf(rows, group_by=gb, filters=filters)
            media = 'application/pdf'
            ext = 'pdf'
        else:
            data = ex.persons_to_csv(rows, group_by=gb, filters=filters)
            media = 'text/csv'
            ext = 'csv'
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f'{fmt.upper()} export unavailable: {exc}')

    return StreamingResponse(
        io.BytesIO(data), media_type=media,
        headers={'Content-Disposition': f'attachment; filename="{base}.{ext}"'},
    )


@app.delete('/persons/{person_id}')
async def delete_person(person_id: int, db: Session = Depends(get_db)):
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')

    db.query(DetectionLog).filter(
        DetectionLog.person_id == person_id
    ).delete(synchronize_session=False)
    # SQLite reuses a deleted row's primary key for the next inserted person, so
    # any leftover LatePermission row would otherwise silently misattribute a
    # stale fine waiver to whoever inherits this id next.
    db.query(LatePermission).filter(
        LatePermission.person_id == person_id
    ).delete(synchronize_session=False)
    db.delete(person)
    db.commit()

    _refresh_cameras()
    return {'detail': f"Person '{person.name}' deleted"}


# ── Face embeddings (batch) ───────────────────────────────────────────────────

async def _process_embedding_files(db: Session, person_id: int, files: list[UploadFile]) -> EmbeddingBatchResponse:
    """
    Shared by the single-person embeddings endpoint and the bulk photo-folder
    import endpoint. Rejected when: invalid image, no face detected, face
    bbox < 64 px. Reads each UploadFile into bytes then delegates to
    `embedding_service.process_embedding_bytes` — the actual detect->align->
    embed->store core, also used directly (without UploadFile) by the
    background image-import job.
    """
    from .services.embedding_service import process_embedding_bytes

    file_items = [((f.filename or 'image'), await f.read()) for f in files]
    try:
        result = process_embedding_bytes(db, person_id, file_items)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    if result['accepted'] > 0:
        try:
            from .services.camera_service import get_camera_manager
            get_camera_manager().refresh()
        except Exception:
            pass

    return EmbeddingBatchResponse(
        accepted=result['accepted'],
        rejected=result['rejected'],
        reasons=[EmbeddingRejection(**r) for r in result['reasons']],
    )


@app.post('/persons/{person_id}/embeddings', response_model=EmbeddingBatchResponse)
async def add_embeddings(
    person_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """
    Upload one or more face photos. Returns per-image accept/reject results.
    Rejected when: invalid image, no face detected, face bbox < 64 px.
    """
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')
    return await _process_embedding_files(db, person_id, files)


@app.post('/persons/import/images/by-identifier')
async def import_images_by_identifier(
    identifier: str = Query(...),
    skip_if_has_photos: bool = Query(True),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """
    Bulk photo-folder import — one call per person-folder. `identifier` is
    whatever the folder was named (Personal Number in any convention, or a
    phone number — see `_find_by_any_identifier`). Deliberately never creates
    a new person: a bare folder name has no Name/Trade/Group, so an unmatched
    folder is reported back to the caller instead of silently fabricating a
    blank record. Every folder is its own independent request, so one
    unmatched or failed folder never affects any other person.
    """
    person = _find_by_any_identifier(db, identifier)
    if not person:
        return {'identifier': identifier, 'status': 'unmatched'}

    if skip_if_has_photos and _emb_count(db, person.id) > 0:
        return {
            'identifier': identifier, 'status': 'skipped', 'person_id': person.id,
            'person_name': person.name, 'reason': 'already has photos',
        }

    result = await _process_embedding_files(db, person.id, files)
    return {
        'identifier': identifier, 'status': 'matched', 'person_id': person.id,
        'person_name': person.name, 'accepted': result.accepted,
        'rejected': result.rejected, 'reasons': [r.model_dump() for r in result.reasons],
    }


# ── Photo bulk-import jobs (ZIPs and/or a picked folder, multi-person aware) ──
# Runs off the request thread (staging happens inline — it's just copying
# bytes to disk — but matching + face embedding, which is slow, runs as a
# FastAPI background task) so a batch of 35 zips / hundreds of photos doesn't
# block on one HTTP call. Progress is polled from a JSON file the worker
# writes after every group. See services/image_import_service.py.

def _image_import_jobs_dir() -> Path:
    d = STORAGE_DIR / 'image_import_jobs'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cleanup_stale_image_import_jobs():
    """Finished job dirs are small (just progress.json — raw photos are
    deleted by the worker as soon as it finishes) but still worth sweeping
    so an unattended machine doesn't accumulate one folder per import run."""
    import time
    d = _image_import_jobs_dir()
    now = time.time()
    for jd in d.iterdir():
        try:
            if jd.is_dir() and now - jd.stat().st_mtime > _TMP_IMPORT_MAX_AGE_SECS * 24:
                shutil.rmtree(jd, ignore_errors=True)
        except OSError:
            pass


@app.post('/persons/import/images/jobs')
async def create_image_import_job(
    background_tasks: BackgroundTasks,
    skip_if_has_photos: bool = Query(True),
    zips: list[UploadFile] = File(default=[]),
    files: list[UploadFile] = File(default=[]),
    paths: list[str] = Form(default=[]),
):
    """
    Accepts either `zips` (one or more .zip uploads, each possibly holding
    multiple people's photos in named subfolders) and/or a folder-picker
    upload as parallel `files` + `paths` arrays (`paths[i]` is
    `files[i].webkitRelativePath`). Stages everything under a fresh job
    directory and hands off to a background worker; returns immediately with
    a `job_id` to poll.
    """
    from .services.image_import_service import job_dir, stage_zip, stage_picker_file, run_job, write_progress
    from .database import get_session

    _cleanup_stale_image_import_jobs()
    if not zips and not files:
        raise HTTPException(status_code=400, detail='No files uploaded')
    if len(files) != len(paths):
        raise HTTPException(status_code=400, detail='files/paths length mismatch')

    job_id = uuid.uuid4().hex
    jd = job_dir(_image_import_jobs_dir(), job_id)
    raw_dir = jd / 'raw'
    raw_dir.mkdir(parents=True, exist_ok=True)

    for z in zips:
        content = await z.read()
        stage_zip(raw_dir, z.filename or 'upload.zip', content)

    for f, rel in zip(files, paths):
        content = await f.read()
        stage_picker_file(raw_dir, rel, content)

    write_progress(jd, {'status': 'queued', 'processed': 0, 'total': 0, 'results': []})
    background_tasks.add_task(run_job, jd, get_session, skip_if_has_photos)
    return {'job_id': job_id}


@app.get('/persons/import/images/jobs/{job_id}')
async def get_image_import_job(job_id: str):
    """Poll a job's progress. `status`: 'queued' | 'running' | 'done' | 'error'."""
    from .services.image_import_service import job_dir, read_progress

    if not re.fullmatch(r'[0-9a-f]{32}', job_id):
        raise HTTPException(status_code=400, detail='Invalid job id')
    jd = job_dir(_image_import_jobs_dir(), job_id)
    progress = read_progress(jd)
    if progress is None:
        raise HTTPException(status_code=404, detail='Job not found or expired')
    return progress


# ── Quick-register unknown person from live camera ────────────────────────────

@app.post('/cameras/{camera_id}/quick-register', response_model=PersonOut)
async def quick_register_from_camera(
    camera_id: int,
    body: dict = Body({}),
    db: Session = Depends(get_db),
):
    """
    Register the ONE unknown face the user clicked — using that face's own
    pixels. The flow is plain: an unknown is on screen, the user clicks
    + Register, picks a type and confirms. No photo upload, no choosing between
    people in the frame: we register exactly the clicked individual.

    The face crop is resolved, in order, from:
      • detection_id → that detection's saved face snapshot (the exact cut-out)
      • box          → a crop of the live frame at that face's box
      • fallback     → the most recent unknown-face snapshot on disk
    The person then becomes "known" and the existing live auto-enrolment keeps
    improving their face data from different angles automatically over time.
    """
    from .services.camera_service import get_camera_manager
    import asyncio as _asyncio
    import datetime as _dt
    from concurrent.futures import ThreadPoolExecutor as _TPE

    person_type = (body.get('person_type') or 'military').strip().lower()
    notes_val   = (body.get('notes') or '').strip() or None
    detection_id = body.get('detection_id')
    box          = body.get('box')
    # Unique number used to link this face to an already-registered (details-only)
    # record. If it matches, we attach the face to that person; otherwise a new
    # minimal record is created and details are filled in later.
    _NUMBER_FIELD = {
        'civilian': 'personal_number', 'vip': 'vip_number', 'suspect': 'suspect_number',
    }.get(person_type, 'regimental_number')
    number_in     = (body.get(_NUMBER_FIELD) or body.get('number') or '').strip()

    manager = get_camera_manager()

    # ── Resolve the clicked face crop (JPEG bytes) ──────────────────────────────
    crop_bytes = None
    if detection_id is not None:
        det = db.query(DetectionLog).filter(DetectionLog.id == detection_id).first()
        if det and det.face_snapshot_path:
            snap = STORAGE_DIR / det.face_snapshot_path
            if snap.is_file():
                crop_bytes = snap.read_bytes()
    if crop_bytes is None and box:
        try:
            crop_bytes = manager.crop_face(camera_id, box)
        except Exception:
            crop_bytes = None
    if crop_bytes is None:
        # Fallback: most recent unknown snapshot, then live buffer.
        try:
            unknown_dir = STORAGE_DIR / 'snapshots' / 'unknown'
            if unknown_dir.is_dir():
                files = sorted(unknown_dir.glob('*.jpg'),
                               key=lambda p: p.stat().st_mtime, reverse=True)
                if files:
                    crop_bytes = files[0].read_bytes()
        except Exception:
            crop_bytes = None
    if crop_bytes is None:
        buffered = manager.get_unknown_crops(camera_id, max_count=1)
        crop_bytes = buffered[0] if buffered else None
    if crop_bytes is None:
        raise HTTPException(
            status_code=400,
            detail='No face to register yet — wait for the person to appear on the live feed, then try again.',
        )

    try:
        detector   = FaceDetector()
        recognizer = get_recognizer()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    # ── Resolve the target person: link by number, or create a minimal record ───
    created_new = False
    linked      = False
    new_person  = None
    if number_in:
        col = getattr(Person, _NUMBER_FIELD)
        new_person = db.query(Person).filter(col == number_in).first()
        if new_person is not None:
            linked = True   # complete a pending_face record by attaching the face

    if new_person is None:
        # Name is optional — auto-generate one if blank so registration is one click.
        name = (body.get('name') or '').strip()
        if not name:
            name = _dt.datetime.now().strftime('Person %Y%m%d-%H%M%S')
        # Same name alone isn't a duplicate (see create_person) — a number was
        # already checked above (no collision, or we wouldn't be here), so it
        # already distinguishes this person from any namesake.
        if not number_in and db.query(Person).filter(Person.name == name).first():
            raise HTTPException(status_code=400, detail='A person with this name already exists')

        new_person = Person(name=name, notes=notes_val, person_type=person_type)
        if number_in:
            setattr(new_person, _NUMBER_FIELD, number_in)
        db.add(new_person)
        db.commit()
        db.refresh(new_person)
        new_person.pehchaan_id = build_pehchaan_id(new_person)
        db.commit()
        db.refresh(new_person)
        created_new = True

    # Quick Register only ever sends a short optional detail or two (the fuller
    # VIP/Suspect field set lives in the full Register form and the Edit modal)
    # — apply whichever of these the caller actually sent.
    _DETAIL_FIELDS = ('vip_category', 'vip_notes', 'threat_level', 'suspect_reason', 'case_reference')
    if any(f in body for f in _DETAIL_FIELDS):
        for f in _DETAIL_FIELDS:
            if f in body:
                setattr(new_person, f, (body.get(f) or '').strip() or None)
        db.commit()
        db.refresh(new_person)

    from .config import get_threshold
    # "Same person" bar for collecting extra shots — a bit above the recognition
    # threshold so we only keep crops that clearly belong to the clicked face.
    SAME_PERSON = max(get_threshold(), 0.45)
    accepted = 0

    def _embed(jpeg_bytes):
        """Embed one crop. Align via landmarks when a face is detected; else embed
        the crop directly so a small / partial face still yields a vector."""
        try:
            img = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            face_img = img
            try:
                boxes, scores, kpss = detector.detect(img)
                if boxes:
                    areas = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
                    bi = int(np.argmax(areas))
                    kp = kpss[bi] if kpss and bi < len(kpss) and kpss[bi] is not None else None
                    if kp is not None:
                        from insightface.utils import face_align
                        face_img = face_align.norm_crop(img, landmark=kp)
                    else:
                        x1, y1, x2, y2 = boxes[bi]
                        c = img[max(0, int(y1)):int(y2), max(0, int(x1)):int(x2)]
                        if c.size > 0:
                            face_img = c
            except Exception:
                face_img = img
            if face_img.size == 0:
                return None
            return np.asarray(recognizer.get_embedding(face_img), dtype=np.float32)
        except Exception as exc:
            logger.debug(f'quick-register embed failed: {exc}')
            return None

    def _process():
        """Build a gallery for the clicked person and register them so they are
        recognised within seconds. Embeddings come primarily from the LIVE
        recognition pipeline (the same vectors recognition compares against), so
        the next frame of that person matches immediately. Other people in the
        frame are excluded by targeting the clicked box / anchor face."""
        nonlocal accepted
        saved = []   # list of np.ndarray embeddings to store

        def _add(e):
            if e is None or accepted_full():
                return
            e = np.asarray(e, dtype=np.float32)
            # Skip near-duplicates so the gallery spans different angles.
            if any(float(np.dot(e, s)) > 0.97 for s in saved):
                return
            saved.append(e)

        def accepted_full():
            return len(saved) >= 12

        # 1) Anchor — prefer the clicked face's LIVE pipeline embedding (box),
        #    else embed the clicked snapshot/crop.
        anchor = None
        if box:
            anchor = manager.latest_unknown_anchor(camera_id, box)
        if anchor is None:
            anchor = _embed(crop_bytes)
        if anchor is None:
            return
        anchor = np.asarray(anchor, dtype=np.float32)
        _add(anchor)

        # 2) More live shots of the SAME person from the recognition stream.
        for e in manager.gather_unknown_embeddings(camera_id, box=box, anchor=anchor,
                                                    thr=SAME_PERSON, max_n=12):
            _add(e)

        # 3) Extra angles from saved unknown snapshots on disk that match.
        try:
            unknown_dir = STORAGE_DIR / 'snapshots' / 'unknown'
            if unknown_dir.is_dir() and not accepted_full():
                files = sorted(unknown_dir.glob('*.jpg'),
                               key=lambda p: p.stat().st_mtime, reverse=True)[:40]
                for f in files:
                    if accepted_full():
                        break
                    e = _embed(f.read_bytes())
                    if e is not None and float(np.dot(e, anchor)) >= SAME_PERSON:
                        _add(e)
        except Exception:
            pass

        for e in saved:
            try:
                store_embedding(db, new_person.id, e)
                accepted += 1
            except Exception:
                continue

    loop = _asyncio.get_event_loop()
    with _TPE(max_workers=1) as pool:
        await loop.run_in_executor(pool, _process)

    if accepted == 0:
        # Only remove a record we created in this call — never delete an existing
        # (linked) person just because this capture failed.
        if created_new:
            db.delete(new_person)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail='Could not read that face — please try again.',
        )

    if linked:
        _log_history(db, new_person.id, 'edit', 'face',
                     'no face', f'{accepted} embedding(s) added via live feed')
        db.commit()

    try:
        manager.refresh()
    except Exception:
        pass

    return _to_person_out(db, new_person)


# ── Face embeddings from video ────────────────────────────────────────────────

@app.post('/persons/{person_id}/embeddings/video', response_model=VideoEmbeddingResponse)
async def add_embeddings_from_video(
    person_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Upload a short face-scan video (20-30 s, 360° rotation recommended).
    Samples 2 frames per second, detects the face in each, and stores only
    embeddings that differ enough from already-accepted ones so the final set
    covers a wide range of head angles automatically.
    """
    person = db.query(Person).filter(Person.id == person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail='Person not found')

    suffix = Path(file.filename or 'video.mp4').suffix.lower() or '.mp4'
    if suffix not in {'.mp4', '.avi', '.mov', '.mkv', '.webm', '.m4v'}:
        raise HTTPException(status_code=400, detail='Unsupported video format')

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail='Empty file')

    try:
        detector   = FaceDetector()
        recognizer = get_recognizer()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    frames_sampled = frames_with_face = embeddings_stored = 0
    duration_secs  = 0.0

    try:
        os.write(tmp_fd, content)
        os.close(tmp_fd)

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise HTTPException(status_code=400, detail='Could not read video file')

        fps           = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames  = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration_secs = total_frames / fps if fps > 0 else 0.0
        sample_every  = max(1, int(fps / 2))   # 2 samples per second

        raw_frames: list = []
        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % sample_every == 0:
                raw_frames.append(frame.copy())
                if len(raw_frames) >= 120:   # hard cap: 60 s of footage max
                    break
            frame_idx += 1
        cap.release()

        frames_sampled = len(raw_frames)

        def _extract(frame):
            try:
                boxes, scores, kpss = detector.detect(frame)
            except Exception:
                return None
            if not boxes or scores[0] < 0.6:
                return None
            x1, y1, x2, y2 = boxes[0]
            if max(x2 - x1, y2 - y1) < 64:
                return None
            kp = kpss[0] if kpss and kpss[0] is not None else None
            try:
                if kp is not None:
                    from insightface.utils import face_align
                    face_img = face_align.norm_crop(frame, landmark=kp)
                else:
                    face_img = frame[max(0, y1):y2, max(0, x1):x2]
            except Exception:
                face_img = frame[max(0, y1):y2, max(0, x1):x2]
            if face_img.size == 0:
                return None
            try:
                return recognizer.get_embedding(face_img)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=CPU_COUNT) as pool:
            candidates = list(pool.map(_extract, raw_frames))

        # Diversity filter: skip embeddings too similar to already-accepted ones.
        # Both vectors are L2-normalised, so np.dot == cosine similarity.
        _DIVERSITY_THRESHOLD = 0.85
        _MAX_EMBEDDINGS      = 40
        accepted_embs: list  = []

        for emb in candidates:
            if emb is None:
                continue
            frames_with_face += 1
            if embeddings_stored >= _MAX_EMBEDDINGS:
                continue
            if any(float(np.dot(emb, prev)) > _DIVERSITY_THRESHOLD for prev in accepted_embs):
                continue
            store_embedding(db, person_id, emb)
            accepted_embs.append(emb)
            embeddings_stored += 1

    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    if embeddings_stored > 0:
        try:
            from .services.camera_service import get_camera_manager
            get_camera_manager().refresh()
        except Exception:
            pass

    return VideoEmbeddingResponse(
        frames_sampled=frames_sampled,
        frames_with_face=frames_with_face,
        embeddings_stored=embeddings_stored,
        duration_secs=round(duration_secs, 1),
    )


# ── Recognize (uploaded image) ────────────────────────────────────────────────

@app.post('/recognize', response_model=RecognitionResult)
async def recognize_image(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read()
    img = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail='Invalid image file')

    try:
        detector = FaceDetector()
    except FileNotFoundError:
        return RecognitionResult(faces=[])

    boxes, scores, kpss = detector.detect(img)
    if not boxes:
        return RecognitionResult(faces=[])

    stored      = load_embeddings(db)
    persons_map = {p.id: p.name for p in db.query(Person).all()}

    try:
        recognizer = get_recognizer()
    except FileNotFoundError:
        return RecognitionResult(faces=[FaceResult(unknown=True, bbox=b) for b in boxes])

    from .services.recognition_service import match_embedding
    from .config import SIMILARITY_THRESHOLD

    results = []
    for i, (box, score) in enumerate(zip(boxes, scores)):
        x1, y1, x2, y2 = box
        kp = kpss[i] if i < len(kpss) else None

        try:
            if kp is not None:
                from insightface.utils import face_align
                face_img = face_align.norm_crop(img, landmark=kp)
            else:
                face_img = img[max(0, y1):y2, max(0, x1):x2]
        except Exception:
            face_img = img[max(0, y1):y2, max(0, x1):x2]

        if face_img.size == 0:
            continue

        emb = recognizer.get_embedding(face_img)
        pid, name, sim, status = match_embedding(emb, stored, persons_map, SIMILARITY_THRESHOLD)

        if status in ('known', 'uncertain') and name:
            results.append(FaceResult(name=name, similarity=round(sim, 4),
                                      unknown=False, bbox=[x1, y1, x2, y2]))
        else:
            results.append(FaceResult(unknown=True, bbox=[x1, y1, x2, y2]))

    return RecognitionResult(faces=results)


# ── Video analysis ────────────────────────────────────────────────────────────

@app.post('/analyze-video')
async def analyze_video(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    Upload a video file. Samples one frame per second, detects and recognises
    faces, and returns a per-frame detection list plus a per-person summary.
    """
    from .config import SIMILARITY_THRESHOLD
    from .services.recognition_service import match_embedding
    from collections import defaultdict

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail='Empty file')

    suffix = Path(file.filename or 'video.mp4').suffix.lower() or '.mp4'
    if suffix not in {'.mp4', '.avi', '.mov', '.mkv', '.webm', '.m4v'}:
        raise HTTPException(status_code=400, detail='Unsupported video format')

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        os.write(tmp_fd, content)
        os.close(tmp_fd)

        try:
            detector   = FaceDetector()
            recognizer = get_recognizer()
        except FileNotFoundError as e:
            raise HTTPException(status_code=503, detail=str(e))

        stored      = load_embeddings(db)
        persons_map = {p.id: p.name for p in db.query(Person).all()}

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise HTTPException(status_code=400, detail='Could not read video file')

        fps          = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration     = total_frames / fps if fps > 0 else 0.0
        sample_every = max(1, int(fps))

        # Collect sampled frames sequentially (VideoCapture is not thread-safe)
        frames_to_process = []
        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % sample_every == 0:
                timestamp = frame_idx / fps
                if timestamp > 600:
                    break
                frames_to_process.append((frame.copy(), timestamp))
            frame_idx += 1
        cap.release()

        # Process sampled frames in parallel across all CPU cores
        def _process_frame(args):
            frame, timestamp = args
            frame_dets = []
            try:
                boxes, scores, kpss = detector.detect(frame)
            except Exception:
                return frame_dets
            for i, (box, score) in enumerate(zip(boxes, scores)):
                x1, y1, x2, y2 = box
                kp = kpss[i] if i < len(kpss) else None
                try:
                    if kp is not None:
                        from insightface.utils import face_align
                        face_img = face_align.norm_crop(frame, landmark=kp)
                    else:
                        face_img = frame[max(0, y1):y2, max(0, x1):x2]
                except Exception:
                    face_img = frame[max(0, y1):y2, max(0, x1):x2]
                if face_img.size == 0:
                    continue
                try:
                    emb = recognizer.get_embedding(face_img)
                    pid, name, sim, status = match_embedding(
                        emb, stored, persons_map, SIMILARITY_THRESHOLD
                    )
                except Exception:
                    continue
                thumb_b64 = None
                try:
                    thumb = cv2.resize(face_img, (64, 64))
                    _, buf = cv2.imencode('.jpg', thumb, [cv2.IMWRITE_JPEG_QUALITY, 72])
                    thumb_b64 = 'data:image/jpeg;base64,' + base64.b64encode(buf.tobytes()).decode()
                except Exception:
                    pass
                frame_dets.append({
                    'timestamp':   round(float(timestamp), 2),
                    'person_name': name if name else 'Unknown',
                    'similarity':  round(float(sim), 4) if sim is not None else None,
                    'status':      status,
                    'thumbnail':   thumb_b64,
                })
            return frame_dets

        with ThreadPoolExecutor(max_workers=CPU_COUNT) as pool:
            all_frame_dets = pool.map(_process_frame, frames_to_process)

        detections = [d for frame_dets in all_frame_dets for d in frame_dets]
        processed  = len(frames_to_process)

    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    summary_map = defaultdict(lambda: {
        'person_name': '', 'status': 'unknown',
        'appearances': 0, 'first_seen': None, 'last_seen': None, 'sims': [],
    })
    for det in detections:
        s = summary_map[det['person_name']]
        s['person_name'] = det['person_name']
        s['status']      = det['status']
        s['appearances'] += 1
        if det['similarity'] is not None:
            s['sims'].append(det['similarity'])
        if s['first_seen'] is None:
            s['first_seen'] = det['timestamp']
        s['last_seen'] = det['timestamp']

    summary = []
    for s in summary_map.values():
        avg = round(float(sum(s['sims']) / len(s['sims'])), 4) if s['sims'] else None
        summary.append({
            'person_name':    s['person_name'],
            'status':         s['status'],
            'appearances':    s['appearances'],
            'first_seen':     s['first_seen'],
            'last_seen':      s['last_seen'],
            'avg_similarity': avg,
        })
    summary.sort(key=lambda x: -x['appearances'])

    return {
        'duration':         round(float(duration), 2),
        'total_frames':     total_frames,
        'processed_frames': processed,
        'fps':              round(float(fps), 1),
        'detections':       detections,
        'summary':          summary,
    }


# ── Frontend SPA catch-all (must be LAST so API routes match first) ────────────

_frontend_dist = Path(__file__).parent.parent / 'frontend' / 'dist'

if _frontend_dist.is_dir():
    # Serve static assets (JS/CSS/images) directly
    app.mount('/assets', StaticFiles(directory=_frontend_dist / 'assets'), name='assets')

    @app.get('/{full_path:path}', include_in_schema=False)
    async def serve_spa(full_path: str):
        file = _frontend_dist / full_path
        if file.exists() and file.is_file():
            return FileResponse(file)
        return FileResponse(_frontend_dist / 'index.html')


if __name__ == '__main__':
    uvicorn.run('backend.main:app', host='0.0.0.0', port=8000, reload=True)
