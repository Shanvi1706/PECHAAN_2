"""
Super Export / Super Import — Complete PECHAAN backup and restore.

Export creates a structured ZIP archive containing all restorable application data.
Import merges the backup into the current system without deleting existing records.
"""
import io
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import func

from ..config import STORAGE_DIR, logger
from ..models import (
    Person, FaceEmbedding, DetectionLog, PersonHistory, LatePermission,
    WorkerRole, ActivityLog
)
from ..database import SessionLocal


BACKUP_VERSION = "2.0.0"
PRODUCT_NAME = "PECHAAN"

# Caps on an INCOMING (uploaded) backup ZIP — checked in validate_backup_zip,
# the single choke point every import/preview path already goes through
# first. Without these, a large or maliciously crafted ZIP (huge file, or a
# zip-bomb-style flood of entries) could exhaust server memory before any
# real validation even runs. Not applied to create_super_export — that ZIP
# is server-generated from the live DB, not attacker-controlled input.
MAX_BACKUP_ZIP_BYTES = 500 * 1024 * 1024   # 500 MB
MAX_BACKUP_ZIP_ENTRIES = 100_000


class BackupManifest:
    """Manifest describing the backup contents and version."""

    def __init__(self, db: Session):
        self.product = PRODUCT_NAME
        self.version = "2.0"
        self.backup_version = BACKUP_VERSION
        self.created_at = datetime.utcnow().isoformat() + "Z"
        self.database_schema_version = "2.0"
        self.included_sections = [
            "workers", "embeddings", "attendance", "activity", "cameras",
            "settings", "person_history", "late_permissions", "worker_roles",
            "worker_images", "recognition_data"
        ]
        self.counts = self._count_records(db)

    def _count_records(self, db: Session) -> dict:
        return {
            "workers": db.query(func.count(Person.id)).scalar() or 0,
            "embeddings": db.query(func.count(FaceEmbedding.id)).scalar() or 0,
            "attendance_logs": db.query(func.count(DetectionLog.id)).scalar() or 0,
            "activity_logs": db.query(func.count(ActivityLog.id)).scalar() or 0,
            "person_history": db.query(func.count(PersonHistory.id)).scalar() or 0,
            "late_permissions": db.query(func.count(LatePermission.id)).scalar() or 0,
            "worker_roles": db.query(func.count(WorkerRole.id)).scalar() or 0,
        }

    def to_dict(self) -> dict:
        return {
            "product": self.product,
            "version": self.version,
            "backup_version": self.backup_version,
            "created_at": self.created_at,
            "database_schema_version": self.database_schema_version,
            "included_sections": self.included_sections,
            "counts": self.counts,
        }


def _serialize_person(p: Person) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "notes": p.notes,
        "person_type": p.person_type,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "pehchaan_id": p.pehchaan_id,
        "regimental_number": p.regimental_number,
        "personal_number": p.personal_number,
        "is_archived": p.is_archived,
        "archived_at": p.archived_at.isoformat() if p.archived_at else None,
        "category": p.category,
        "rank": p.rank,
        "arm_service": p.arm_service,
        "unit": p.unit,
        "appointment": p.appointment,
        "service_number": p.service_number,
        "date_of_commission": p.date_of_commission,
        "date_of_retirement": p.date_of_retirement,
        "group_hq": p.group_hq,
        "personnel_class": p.personnel_class,
        "trade": p.trade,
        "section": p.section,
        "contract_end_date": p.contract_end_date,
        "contractor_name": p.contractor_name,
        "branch": p.branch,
        "college": p.college,
        "phone": p.phone,
        "vip_number": p.vip_number,
        "vip_category": p.vip_category,
        "vip_notes": p.vip_notes,
        "suspect_number": p.suspect_number,
        "threat_level": p.threat_level,
        "suspect_reason": p.suspect_reason,
        "case_reference": p.case_reference,
    }


def _serialize_embedding(e: FaceEmbedding) -> dict:
    return {
        "id": e.id,
        "person_id": e.person_id,
        "embedding": e.embedding.hex() if e.embedding else None,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _serialize_detection_log(d: DetectionLog) -> dict:
    return {
        "id": d.id,
        "person_id": d.person_id,
        "person_name": d.person_name,
        "person_type": d.person_type,
        "status": d.status,
        "similarity_score": d.similarity_score,
        "camera_source": d.camera_source,
        "detected_at": d.detected_at.isoformat() if d.detected_at else None,
        "event_type": d.event_type,
        "face_snapshot_path": d.face_snapshot_path,
    }


def _serialize_person_history(h: PersonHistory) -> dict:
    return {
        "id": h.id,
        "person_id": h.person_id,
        "change_type": h.change_type,
        "field_changed": h.field_changed,
        "old_value": h.old_value,
        "new_value": h.new_value,
        "changed_at": h.changed_at.isoformat() if h.changed_at else None,
        "changed_by": h.changed_by,
    }


def _serialize_late_permission(lp: LatePermission) -> dict:
    return {
        "id": lp.id,
        "person_id": lp.person_id,
        "person_name": lp.person_name,
        "date": lp.date,
        "reason": lp.reason,
        "proof_path": lp.proof_path,
        "status": lp.status,
        "submitted_by": lp.submitted_by,
        "created_at": lp.created_at.isoformat() if lp.created_at else None,
        "verified_by": lp.verified_by,
        "verified_at": lp.verified_at.isoformat() if lp.verified_at else None,
    }


def _serialize_worker_role(wr: WorkerRole) -> dict:
    return {
        "id": wr.id,
        "person_id": wr.person_id,
        "role": wr.role,
        "assigned_at": wr.assigned_at.isoformat() if wr.assigned_at else None,
    }


def _serialize_activity_log(al: ActivityLog) -> dict:
    return {
        "id": al.id,
        "person_id": al.person_id,
        "person_name": al.person_name,
        "role": al.role,
        "activity": al.activity,
        "state": al.state,
        "posture": al.posture,
        "long_idle": al.long_idle,
        "confidence": al.confidence,
        "camera_source": al.camera_source,
        "started_at": al.started_at.isoformat() if al.started_at else None,
        "ended_at": al.ended_at.isoformat() if al.ended_at else None,
    }


def _load_camera_config() -> dict:
    """Load camera configuration from instance/cameras.json"""
    cam_path = STORAGE_DIR.parent / "instance" / "cameras.json"
    if cam_path.exists():
        try:
            return json.loads(cam_path.read_text())
        except Exception:
            pass
    return []


def _load_attendance_settings() -> dict:
    """Load attendance settings from instance/attendance_settings.json"""
    settings_path = STORAGE_DIR.parent / "instance" / "attendance_settings.json"
    if settings_path.exists():
        try:
            return json.loads(settings_path.read_text())
        except Exception:
            pass
    return {}


def _load_admin_features() -> dict:
    """Load admin features from instance/admin_features.json"""
    features_path = STORAGE_DIR.parent / "instance" / "admin_features.json"
    if features_path.exists():
        try:
            return json.loads(features_path.read_text())
        except Exception:
            pass
    return {}


def _load_runtime_settings() -> dict:
    """Load runtime settings from instance/runtime_settings.json"""
    runtime_path = STORAGE_DIR.parent / "instance" / "runtime_settings.json"
    if runtime_path.exists():
        try:
            return json.loads(runtime_path.read_text())
        except Exception:
            pass
    return {}


def _load_retention_settings() -> dict:
    """Load retention settings from instance/retention.json (the file
    retention_service.py actually reads/writes)."""
    retention_path = STORAGE_DIR.parent / "instance" / "retention.json"
    if retention_path.exists():
        try:
            return json.loads(retention_path.read_text())
        except Exception:
            pass
    return {}


def create_super_export(db: Session) -> bytes:
    """
    Create a complete PECHAAN backup as a ZIP archive in memory.

    Returns the ZIP file bytes.
    """
    manifest = BackupManifest(db)

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        # Write manifest
        zf.writestr("manifest.json", json.dumps(manifest.to_dict(), indent=2))

        # Write metadata
        metadata = {
            "product": PRODUCT_NAME,
            "version": "2.0",
            "backup_version": BACKUP_VERSION,
            "created_at": manifest.created_at,
            "notes": "PECHAAN 2.0 Super Export — complete system backup"
        }
        zf.writestr("metadata.json", json.dumps(metadata, indent=2))

        # Database exports
        zf.writestr("database/workers.json", json.dumps(
            [_serialize_person(p) for p in db.query(Person).all()], indent=2))
        zf.writestr("database/embeddings.json", json.dumps(
            [_serialize_embedding(e) for e in db.query(FaceEmbedding).all()], indent=2))
        zf.writestr("database/attendance.json", json.dumps(
            [_serialize_detection_log(d) for d in db.query(DetectionLog).all()], indent=2))
        zf.writestr("database/activity.json", json.dumps(
            [_serialize_activity_log(a) for a in db.query(ActivityLog).all()], indent=2))
        zf.writestr("database/person_history.json", json.dumps(
            [_serialize_person_history(h) for h in db.query(PersonHistory).all()], indent=2))
        zf.writestr("database/late_permissions.json", json.dumps(
            [_serialize_late_permission(lp) for lp in db.query(LatePermission).all()], indent=2))
        zf.writestr("database/worker_roles.json", json.dumps(
            [_serialize_worker_role(wr) for wr in db.query(WorkerRole).all()], indent=2))

        # Configuration exports
        zf.writestr("configuration/cameras.json", json.dumps(_load_camera_config(), indent=2))
        zf.writestr("configuration/attendance_settings.json", json.dumps(_load_attendance_settings(), indent=2))
        zf.writestr("configuration/admin_features.json", json.dumps(_load_admin_features(), indent=2))
        zf.writestr("configuration/runtime_settings.json", json.dumps(_load_runtime_settings(), indent=2))
        zf.writestr("configuration/retention_settings.json", json.dumps(_load_retention_settings(), indent=2))

        # Worker images (face snapshots used for recognition)
        snapshots_dir = STORAGE_DIR / "snapshots"
        if snapshots_dir.exists():
            for img_path in snapshots_dir.rglob("*.jpg"):
                try:
                    rel_path = img_path.relative_to(STORAGE_DIR)
                    zf.write(img_path, f"workers/images/{rel_path}")
                except Exception as e:
                    logger.debug(f"Failed to add image {img_path}: {e}")

        # Recognition data (face embeddings are already in database/embeddings.json)
        # but we also export the raw model info for reference
        recognition_info = {
            "note": "Face embeddings are stored in database/embeddings.json as hex-encoded 512-dim vectors",
            "model_pack": "buffalo_sc (default)",
            "embedding_dim": 512,
        }
        zf.writestr("workers/recognition/info.json", json.dumps(recognition_info, indent=2))

        # Reports directory (empty placeholder for future use)
        zf.writestr("reports/.gitkeep", "")

        # README
        readme_content = f"""PECHAAN 2.0 Super Export Backup
================================

Created: {manifest.created_at}
Product: {PRODUCT_NAME} {manifest.version}
Backup Version: {manifest.backup_version}

This archive contains a complete backup of the PECHAAN 2.0 system including:
- Worker records (personnel directory)
- Face embeddings for recognition
- Attendance/detection logs
- Activity logs (working/idle classification)
- Camera configurations
- System settings (attendance, runtime, admin features, retention)
- Person history (audit trail)
- Late permission requests
- Worker role assignments
- Face snapshot images

To restore: Use the Super Import feature in PECHAAN 2.0 Settings.

IMPORTANT: This backup does NOT contain:
- API keys or secrets (.env files)
- Database passwords
- JWT secrets
- Private credentials or tokens

These must be configured separately on the target system.
"""
        zf.writestr("README.txt", readme_content)

    zip_buffer.seek(0)
    return zip_buffer.read()


def validate_backup_zip(zip_bytes: bytes) -> dict:
    """
    Validate a backup ZIP file and return its manifest.

    Raises ValueError if the backup is invalid or incompatible, too large,
    or contains too many entries — checked before any JSON parsing, DB
    writes, or file writes are attempted (this function runs first on
    every import/preview path).
    """
    if len(zip_bytes) > MAX_BACKUP_ZIP_BYTES:
        raise ValueError(
            f"Backup file too large ({len(zip_bytes) / (1024 * 1024):.1f} MB) — "
            f"maximum accepted size is {MAX_BACKUP_ZIP_BYTES // (1024 * 1024)} MB"
        )

    with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
        namelist = zf.namelist()
        if len(namelist) > MAX_BACKUP_ZIP_ENTRIES:
            raise ValueError(
                f"Backup contains too many entries ({len(namelist)}) — "
                f"maximum accepted is {MAX_BACKUP_ZIP_ENTRIES}"
            )

        # Check required files
        required = ["manifest.json", "metadata.json"]
        for req in required:
            if req not in zf.namelist():
                raise ValueError(f"Invalid backup: missing {req}")

        # Read and validate manifest
        manifest_data = json.loads(zf.read("manifest.json"))
        metadata = json.loads(zf.read("metadata.json"))

        # Verify product
        if manifest_data.get("product") != PRODUCT_NAME:
            raise ValueError(f"Not a PECHAAN backup: product={manifest_data.get('product')}")

        # Check backup version compatibility
        backup_ver = manifest_data.get("backup_version", "unknown")
        if backup_ver != BACKUP_VERSION:
            logger.warning(f"Backup version mismatch: expected {BACKUP_VERSION}, got {backup_ver}")

        # Verify required database files exist
        db_files = [
            "database/workers.json", "database/embeddings.json",
            "database/attendance.json", "database/activity.json",
            "database/person_history.json", "database/late_permissions.json",
            "database/worker_roles.json"
        ]
        for db_file in db_files:
            if db_file not in zf.namelist():
                logger.warning(f"Backup missing {db_file}")

        return {
            "manifest": manifest_data,
            "metadata": metadata,
            "files": zf.namelist(),
        }


class ImportResult:
    """Result of a Super Import operation."""

    def __init__(self):
        self.workers_added = 0
        self.workers_updated = 0
        self.workers_skipped = 0
        self.embeddings_added = 0
        self.attendance_imported = 0
        self.activity_imported = 0
        self.history_imported = 0
        self.late_permissions_imported = 0
        self.worker_roles_imported = 0
        self.images_imported = 0
        self.config_imported = {}
        self.errors = []
        self.warnings = []

    def to_dict(self) -> dict:
        return {
            "workers_added": self.workers_added,
            "workers_updated": self.workers_updated,
            "workers_skipped": self.workers_skipped,
            "embeddings_added": self.embeddings_added,
            "attendance_imported": self.attendance_imported,
            "activity_imported": self.activity_imported,
            "history_imported": self.history_imported,
            "late_permissions_imported": self.late_permissions_imported,
            "worker_roles_imported": self.worker_roles_imported,
            "images_imported": self.images_imported,
            "config_imported": self.config_imported,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _find_existing_worker(db: Session, backup_worker: dict) -> Optional[Person]:
    """
    Find an existing worker that matches the backup worker.

    Matching priority:
    1. pehchaan_id (if present and unique)
    2. regimental_number (for military)
    3. personal_number (for civilian)
    4. vip_number (for VIP)
    4. suspect_number (for suspect)
    5. phone (if unique)
    """
    # Try pehchaan_id first (most reliable)
    if backup_worker.get("pehchaan_id"):
        existing = db.query(Person).filter(Person.pehchaan_id == backup_worker["pehchaan_id"]).first()
        if existing:
            return existing

    # Try type-specific unique numbers
    ptype = backup_worker.get("person_type", "military")
    if ptype == "military" and backup_worker.get("regimental_number"):
        existing = db.query(Person).filter(
            Person.regimental_number == backup_worker["regimental_number"]
        ).first()
        if existing:
            return existing
    elif ptype == "civilian" and backup_worker.get("personal_number"):
        existing = db.query(Person).filter(
            Person.personal_number == backup_worker["personal_number"]
        ).first()
        if existing:
            return existing
    elif ptype == "vip" and backup_worker.get("vip_number"):
        existing = db.query(Person).filter(
            Person.vip_number == backup_worker["vip_number"]
        ).first()
        if existing:
            return existing
    elif ptype == "suspect" and backup_worker.get("suspect_number"):
        existing = db.query(Person).filter(
            Person.suspect_number == backup_worker["suspect_number"]
        ).first()
        if existing:
            return existing

    # Try phone as fallback
    if backup_worker.get("phone"):
        existing = db.query(Person).filter(Person.phone == backup_worker["phone"]).first()
        if existing:
            return existing

    return None


def _merge_worker(db: Session, existing: Person, backup_worker: dict, result: ImportResult) -> Person:
    """Merge backup worker data into existing worker, preserving existing data."""
    updated = False

    # Fields that can be merged if missing in existing
    mergeable_fields = [
        "notes", "category", "rank", "arm_service", "unit", "appointment",
        "service_number", "date_of_commission", "date_of_retirement",
        "group_hq", "personnel_class", "trade", "section",
        "contract_end_date", "contractor_name", "branch", "college",
        "phone", "vip_category", "vip_notes", "threat_level",
        "suspect_reason", "case_reference"
    ]

    for field in mergeable_fields:
        backup_val = backup_worker.get(field)
        existing_val = getattr(existing, field, None)
        if backup_val and not existing_val:
            setattr(existing, field, backup_val)
            updated = True

    # Update archived status if backup has it archived and existing doesn't
    if backup_worker.get("is_archived") and not existing.is_archived:
        existing.is_archived = 1
        existing.archived_at = datetime.fromisoformat(backup_worker["archived_at"].replace('Z', '+00:00')) if backup_worker.get("archived_at") else datetime.utcnow()
        updated = True

    # Update pehchaan_id if missing
    if backup_worker.get("pehchaan_id") and not existing.pehchaan_id:
        existing.pehchaan_id = backup_worker["pehchaan_id"]
        updated = True

    if updated:
        result.workers_updated += 1
    else:
        result.workers_skipped += 1

    return existing


def _create_worker_from_backup(db: Session, backup_worker: dict, result: ImportResult) -> Person:
    """Create a new worker from backup data."""
    data = dict(backup_worker)
    data.pop("id", None)

    # Convert datetime strings back to datetime objects
    for dt_field in ("created_at", "archived_at"):
        if data.get(dt_field):
            try:
                data[dt_field] = datetime.fromisoformat(str(data[dt_field]).replace('Z', '+00:00'))
            except Exception:
                data[dt_field] = None

    worker = Person(**{k: v for k, v in data.items() if hasattr(Person, k)})
    db.add(worker)
    db.flush()  # Get the ID
    result.workers_added += 1
    return worker


def import_workers(db: Session, workers_data: list, result: ImportResult) -> dict:
    """
    Import workers from backup, merging with existing records.

    Returns a mapping: backup_worker_id -> new_or_existing_worker_id
    """
    id_mapping = {}

    for bw in workers_data:
        backup_id = bw.get("id")
        existing = _find_existing_worker(db, bw)

        if existing:
            _merge_worker(db, existing, bw, result)
            id_mapping[backup_id] = existing.id
        else:
            new_worker = _create_worker_from_backup(db, bw, result)
            id_mapping[backup_id] = new_worker.id

    return id_mapping


def import_embeddings(db: Session, embeddings_data: list, worker_id_map: dict, result: ImportResult):
    """Import face embeddings, mapping person_ids to new IDs. Existing
    (person, embedding) pairs are skipped so re-importing a backup never
    duplicates vectors."""
    for be in embeddings_data:
        old_pid = be.get("person_id")
        new_pid = worker_id_map.get(old_pid)
        if not new_pid:
            result.warnings.append(f"Skipping embedding for unknown worker {old_pid}")
            continue

        emb_bytes = bytes.fromhex(be["embedding"]) if be.get("embedding") else None
        if emb_bytes is None:
            continue

        # Check if embedding already exists for this person
        existing = db.query(FaceEmbedding).filter(
            FaceEmbedding.person_id == new_pid,
            FaceEmbedding.embedding == emb_bytes
        ).first()

        if existing:
            continue

        emb = FaceEmbedding(person_id=new_pid, embedding=emb_bytes)
        if be.get("created_at"):
            try:
                emb.created_at = datetime.fromisoformat(be["created_at"].replace('Z', '+00:00'))
            except Exception:
                pass
        db.add(emb)
        result.embeddings_added += 1


def _parse_dt(value):
    """Parse an ISO datetime string from the backup; None on failure."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except Exception:
        return None


def import_attendance(db: Session, attendance_data: list, worker_id_map: dict, result: ImportResult):
    """Import attendance/detection logs. A log is skipped when an identical
    row (person + timestamp + camera + event type) already exists, so
    re-importing the same backup is idempotent."""
    for ad in attendance_data:
        old_pid = ad.get("person_id")
        new_pid = worker_id_map.get(old_pid) if old_pid else None

        detected_at = _parse_dt(ad.get("detected_at")) or datetime.utcnow()
        dupe = db.query(DetectionLog).filter(
            DetectionLog.person_id == new_pid,
            DetectionLog.detected_at == detected_at,
            DetectionLog.camera_source == (ad.get("camera_source") or ""),
            DetectionLog.event_type == (ad.get("event_type") or "detection"),
        ).first()
        if dupe:
            continue

        log = DetectionLog(
            person_id=new_pid,
            person_name=ad.get("person_name", "UNKNOWN"),
            person_type=ad.get("person_type"),
            status=ad.get("status", "unknown"),
            similarity_score=ad.get("similarity_score"),
            camera_source=ad.get("camera_source", ""),
            event_type=ad.get("event_type", "detection"),
            face_snapshot_path=ad.get("face_snapshot_path"),
        )
        log.detected_at = detected_at
        db.add(log)
        result.attendance_imported += 1


def import_activity(db: Session, activity_data: list, worker_id_map: dict, result: ImportResult):
    """Import activity logs (idempotent — identical transitions are skipped)."""
    for ad in activity_data:
        old_pid = ad.get("person_id")
        new_pid = worker_id_map.get(old_pid) if old_pid else None

        started_at = _parse_dt(ad.get("started_at"))
        ended_at = _parse_dt(ad.get("ended_at"))
        if started_at is not None:
            dupe = db.query(ActivityLog).filter(
                ActivityLog.person_id == new_pid,
                ActivityLog.started_at == started_at,
                ActivityLog.activity == (ad.get("activity") or "unknown"),
                ActivityLog.camera_source == (ad.get("camera_source") or ""),
            ).first()
            if dupe:
                continue

        log = ActivityLog(
            person_id=new_pid,
            person_name=ad.get("person_name", ""),
            role=ad.get("role", "laborer"),
            activity=ad.get("activity", "unknown"),
            state=ad.get("state", "unknown"),
            posture=ad.get("posture", "unclear"),
            long_idle=1 if ad.get("long_idle") else 0,
            confidence=ad.get("confidence"),
            camera_source=ad.get("camera_source", ""),
        )
        log.started_at = started_at or datetime.utcnow()
        log.ended_at = ended_at
        db.add(log)
        result.activity_imported += 1


def import_person_history(db: Session, history_data: list, worker_id_map: dict, result: ImportResult):
    """Import person history/audit trail (idempotent)."""
    for ph in history_data:
        old_pid = ph.get("person_id")
        new_pid = worker_id_map.get(old_pid)
        if not new_pid:
            result.warnings.append(f"Skipping history for unknown worker {old_pid}")
            continue

        changed_at = _parse_dt(ph.get("changed_at"))
        if changed_at is not None:
            dupe = db.query(PersonHistory).filter(
                PersonHistory.person_id == new_pid,
                PersonHistory.changed_at == changed_at,
                PersonHistory.field_changed == ph.get("field_changed"),
                PersonHistory.new_value == ph.get("new_value"),
            ).first()
            if dupe:
                continue

        hist = PersonHistory(
            person_id=new_pid,
            change_type=ph.get("change_type", "edit"),
            field_changed=ph.get("field_changed"),
            old_value=ph.get("old_value"),
            new_value=ph.get("new_value"),
            changed_by=ph.get("changed_by"),
        )
        hist.changed_at = changed_at or datetime.utcnow()
        db.add(hist)
        result.history_imported += 1


def import_late_permissions(db: Session, lp_data: list, worker_id_map: dict, result: ImportResult):
    """Import late permission requests (idempotent per person+date+status)."""
    for lp in lp_data:
        old_pid = lp.get("person_id")
        new_pid = worker_id_map.get(old_pid) if old_pid else None

        created_at = _parse_dt(lp.get("created_at"))
        if new_pid is not None:
            q = db.query(LatePermission).filter(
                LatePermission.person_id == new_pid,
                LatePermission.date == (lp.get("date") or ""),
                LatePermission.status == (lp.get("status") or "pending"),
            )
            if created_at is not None:
                q = q.filter(LatePermission.created_at == created_at)
            if q.first():
                continue

        perm = LatePermission(
            person_id=new_pid,
            person_name=lp.get("person_name", "UNKNOWN"),
            date=lp.get("date", ""),
            reason=lp.get("reason"),
            proof_path=lp.get("proof_path"),
            status=lp.get("status", "pending"),
            submitted_by=lp.get("submitted_by"),
            verified_by=lp.get("verified_by"),
        )
        verified_at = _parse_dt(lp.get("verified_at"))
        perm.created_at = created_at or datetime.utcnow()
        perm.verified_at = verified_at
        db.add(perm)
        result.late_permissions_imported += 1


def import_worker_roles(db: Session, wr_data: list, worker_id_map: dict, result: ImportResult):
    """Import worker role assignments."""
    for wr in wr_data:
        old_pid = wr.get("person_id")
        new_pid = worker_id_map.get(old_pid)
        if not new_pid:
            result.warnings.append(f"Skipping role for unknown worker {old_pid}")
            continue

        # Check if role already exists for this person
        existing = db.query(WorkerRole).filter(WorkerRole.person_id == new_pid).first()
        if existing:
            existing.role = wr.get("role", "laborer")
            existing.assigned_at = datetime.utcnow()
        else:
            role = WorkerRole(
                person_id=new_pid,
                role=wr.get("role", "laborer"),
            )
            if wr.get("assigned_at"):
                try:
                    role.assigned_at = datetime.fromisoformat(wr["assigned_at"].replace('Z', '+00:00'))
                except Exception:
                    pass
            db.add(role)
        result.worker_roles_imported += 1


def import_images(zip_file: zipfile.ZipFile, result: ImportResult):
    """Import worker face images from backup. Existing files are preserved —
    a snapshot already on disk is never overwritten.

    Every destination path is resolved and verified to stay inside
    STORAGE_DIR before anything is written (ZipSlip protection). A crafted
    entry name like "workers/images/../../instance/app.db" — or an
    absolute-path entry name, which Python's own Path `/` operator would
    otherwise silently substitute in place of STORAGE_DIR entirely — could
    write arbitrary files on disk otherwise. A failing entry aborts the
    WHOLE import (raises, outside the per-entry try/except below) rather
    than being skipped with a warning — a backup containing even one such
    entry is treated as fully untrustworthy, not partially importable."""
    imported = 0
    storage_root = STORAGE_DIR.resolve()
    for name in zip_file.namelist():
        if name.startswith("workers/images/"):
            rel_path = name[len("workers/images/"):]
            if not rel_path:
                continue
            dest_path = (STORAGE_DIR / rel_path).resolve()
            if not dest_path.is_relative_to(storage_root):
                raise ValueError(
                    f"Unsafe path in backup ZIP entry {name!r} — resolves outside "
                    f"the storage directory; refusing to import this backup"
                )
            try:
                if dest_path.exists():
                    continue  # keep the current file
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zip_file.open(name) as src, open(dest_path, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
                imported += 1
            except Exception as e:
                result.warnings.append(f"Failed to import image {name}: {e}")
    result.images_imported = imported


def import_configurations(zip_file: zipfile.ZipFile, result: ImportResult):
    """Import configuration files from backup."""
    config_files = {
        "configuration/cameras.json": STORAGE_DIR.parent / "instance" / "cameras.json",
        "configuration/attendance_settings.json": STORAGE_DIR.parent / "instance" / "attendance_settings.json",
        "configuration/admin_features.json": STORAGE_DIR.parent / "instance" / "admin_features.json",
        "configuration/runtime_settings.json": STORAGE_DIR.parent / "instance" / "runtime_settings.json",
        "configuration/retention.json": STORAGE_DIR.parent / "instance" / "retention.json",
    }

    for zip_name, dest_path in config_files.items():
        if zip_name in zip_file.namelist():
            try:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                content = zip_file.read(zip_name)
                # Only write if destination doesn't exist or is empty
                if not dest_path.exists() or dest_path.stat().st_size == 0:
                    dest_path.write_bytes(content)
                    result.config_imported[zip_name] = "created"
                else:
                    result.config_imported[zip_name] = "preserved (existing)"
            except Exception as e:
                result.warnings.append(f"Failed to import config {zip_name}: {e}")


def super_import(zip_bytes: bytes, db: Session) -> ImportResult:
    """
    Import a PECHAAN Super Export backup.

    Merges data with existing records — NEVER deletes existing data.
    Returns an ImportResult with statistics. On any failure the DB session is
    rolled back so a failed import never leaves partial data behind.
    """
    result = ImportResult()

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            # Validate first
            validation = validate_backup_zip(zip_bytes)
            logger.info(f"Importing backup: {validation['manifest'].get('created_at')}")

            # Load all JSON data
            workers_data = json.loads(zf.read("database/workers.json")) if "database/workers.json" in zf.namelist() else []
            embeddings_data = json.loads(zf.read("database/embeddings.json")) if "database/embeddings.json" in zf.namelist() else []
            attendance_data = json.loads(zf.read("database/attendance.json")) if "database/attendance.json" in zf.namelist() else []
            activity_data = json.loads(zf.read("database/activity.json")) if "database/activity.json" in zf.namelist() else []
            history_data = json.loads(zf.read("database/person_history.json")) if "database/person_history.json" in zf.namelist() else []
            lp_data = json.loads(zf.read("database/late_permissions.json")) if "database/late_permissions.json" in zf.namelist() else []
            wr_data = json.loads(zf.read("database/worker_roles.json")) if "database/worker_roles.json" in zf.namelist() else []

            # Import in dependency order: workers first, then related data.
            worker_id_map = import_workers(db, workers_data, result)
            db.flush()

            import_embeddings(db, embeddings_data, worker_id_map, result)
            import_attendance(db, attendance_data, worker_id_map, result)
            import_activity(db, activity_data, worker_id_map, result)
            import_person_history(db, history_data, worker_id_map, result)
            import_late_permissions(db, lp_data, worker_id_map, result)
            import_worker_roles(db, wr_data, worker_id_map, result)

            db.commit()

        # Import images and configurations (filesystem side — happens only
        # after the DB commit succeeded, so records and files stay consistent
        # in the common case).
        with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            import_images(zf, result)
            import_configurations(zf, result)

        logger.info(f"Super Import complete: {result.to_dict()}")
        return result
    except Exception:
        db.rollback()
        raise


def get_import_preview(zip_bytes: bytes, db: Session) -> dict:
    """
    Preview what a Super Import would do without actually importing.

    Returns counts of new vs existing records.
    """
    validation = validate_backup_zip(zip_bytes)

    with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
        workers_data = json.loads(zf.read("database/workers.json")) if "database/workers.json" in zf.namelist() else []
        embeddings_count = len(json.loads(zf.read("database/embeddings.json"))) if "database/embeddings.json" in zf.namelist() else 0
        attendance_count = len(json.loads(zf.read("database/attendance.json"))) if "database/attendance.json" in zf.namelist() else 0
        activity_count = len(json.loads(zf.read("database/activity.json"))) if "database/activity.json" in zf.namelist() else 0

    # Check which workers are new vs existing
    new_workers = 0
    existing_workers = 0
    conflicts = 0

    for bw in workers_data:
        existing = _find_existing_worker(db, bw)
        if existing:
            existing_workers += 1
            # Check for potential conflicts (different data)
            if (bw.get("name") != existing.name or
                bw.get("pehchaan_id") and bw.get("pehchaan_id") != existing.pehchaan_id):
                conflicts += 1
        else:
            new_workers += 1

    return {
        "backup_info": validation["manifest"],
        "workers": {
            "new": new_workers,
            "existing": existing_workers,
            "conflicts": conflicts,
            "total_in_backup": len(workers_data),
        },
        "embeddings": embeddings_count,
        "attendance_logs": attendance_count,
        "activity_logs": activity_count,
        "has_images": any(n.startswith("workers/images/") for n in validation["files"]),
        "has_configs": any(n.startswith("configuration/") for n in validation["files"]),
    }