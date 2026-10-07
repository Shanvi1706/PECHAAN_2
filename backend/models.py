from sqlalchemy import Column, Integer, String, LargeBinary, ForeignKey, DateTime, Float, Text
from sqlalchemy.orm import relationship
from .database import Base
import datetime


class Person(Base):
    __tablename__ = 'persons'
    id          = Column(Integer, primary_key=True, index=True)
    name        = Column(String, nullable=False, index=True)
    notes       = Column(String, nullable=True)
    # 'military' | 'civilian' | 'vip' | 'suspect'
    person_type = Column(String, nullable=True, default='military')
    created_at  = Column(DateTime, default=datetime.datetime.utcnow)

    # ── PEHCHAAN v2 — identity & lifecycle ────────────────────────────────────
    pehchaan_id       = Column(String, nullable=True, unique=True, index=True)
    regimental_number = Column(String, nullable=True, index=True)   # military primary ID
    personal_number   = Column(String, nullable=True, index=True)   # civilian primary ID
    is_archived       = Column(Integer, nullable=False, default=0)
    archived_at       = Column(DateTime, nullable=True)

    # ── Military fields ───────────────────────────────────────────────────────
    category           = Column(String, nullable=True)   # Officer | JCO | OR
    rank               = Column(String, nullable=True)
    arm_service        = Column(String, nullable=True)    # EME, INF, … (department)
    unit               = Column(String, nullable=True)
    appointment        = Column(String, nullable=True)
    service_number     = Column(String, nullable=True)
    date_of_commission = Column(String, nullable=True)
    date_of_retirement = Column(String, nullable=True)

    # ── Civilian fields ───────────────────────────────────────────────────────
    group_hq        = Column(String, nullable=True)   # HQ | WM | PM
    personnel_class = Column(String, nullable=True)   # NIP | IP | Apprentice | Outsourcing | Intern
    trade           = Column(String, nullable=True)   # IP trade | Apprentice trade | Outsourcing contract type
    section         = Column(String, nullable=True)   # also used as "Location" for Outsourcing
    contract_end_date = Column(String, nullable=True)   # Apprentice only
    contractor_name   = Column(String, nullable=True)   # Outsourcing only
    branch             = Column(String, nullable=True)  # Intern only — kept separate from `trade`,
                                                          # see backend/main.py _PROPER_FIELDS comment
    college            = Column(String, nullable=True)  # Intern only

    # ── Shared optional field ─────────────────────────────────────────────────
    phone = Column(String, nullable=True)   # optional, any person_type
    # Factory role (Worker/Laborer/Supervisor/Manager/.../Other free text) —
    # the simplified replacement for the military category/rank/trade/
    # designation block below. Collected at Register time going forward; the
    # military/civilian/vip/suspect columns are kept in the schema (existing
    # records' data is never deleted) but are no longer shown or collected by
    # the UI.
    role = Column(String, nullable=True)

    # ── VIP fields ─────────────────────────────────────────────────────────────
    vip_number   = Column(String, nullable=True, index=True)   # VIP primary ID
    vip_category = Column(String, nullable=True)   # Dignitary | Senior Official | Celebrity/Media | Business Executive | Other
    vip_notes    = Column(String, nullable=True)

    # ── Suspect fields ─────────────────────────────────────────────────────────
    suspect_number = Column(String, nullable=True, index=True)   # Suspect primary ID
    threat_level   = Column(String, nullable=True)   # Low | Medium | High | Critical
    suspect_reason = Column(String, nullable=True)
    case_reference = Column(String, nullable=True)

    embeddings     = relationship('FaceEmbedding', back_populates='person', cascade='all, delete-orphan')
    detection_logs = relationship('DetectionLog',  back_populates='person',
                                  foreign_keys='[DetectionLog.person_id]')
    history        = relationship('PersonHistory', back_populates='person',
                                  cascade='all, delete-orphan')


class PersonHistory(Base):
    """Append-only change log: transfers, promotions, edits, archive/unarchive,
    and PEHCHAAN-ID regeneration. Used for the audit trail (PRD §10.1/§10.3)."""
    __tablename__ = 'person_history'
    id            = Column(Integer, primary_key=True, index=True)
    person_id     = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    change_type   = Column(String, nullable=False)   # transfer|promotion|edit|archive|unarchive|id_change
    field_changed = Column(String, nullable=True)
    old_value     = Column(String, nullable=True)
    new_value     = Column(String, nullable=True)
    changed_at    = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    changed_by    = Column(String, nullable=True)

    person = relationship('Person', back_populates='history')


class LatePermission(Base):
    """
    A request to waive a person's late-entry fine for a specific day, because
    they had prior permission / a permit to arrive late.

    Workflow (roles are frontend-enforced):
      1. PUBLIC submits a request  → status 'pending'  (person + date + reason + optional proof)
      2. ADMIN reviews it in the Attendance report → 'approved' or 'rejected'
      3. On 'approved', that (person_id, date)'s late fee is treated as ₹0 by the
         attendance/report engine (fines are computed on the fly, never stored).
    """
    __tablename__ = 'late_permissions'
    id           = Column(Integer, primary_key=True, index=True)
    person_id    = Column(Integer, ForeignKey('persons.id'), nullable=True, index=True)
    person_name  = Column(String,  nullable=False, default='UNKNOWN')  # denormalized snapshot
    date         = Column(String,  nullable=False, index=True)          # local date, ISO 'YYYY-MM-DD'
    reason       = Column(String,  nullable=True)
    proof_path   = Column(String,  nullable=True)   # relative path under STORAGE_DIR, served via /storage
    status       = Column(String,  nullable=False, default='pending')  # pending|approved|rejected
    submitted_by = Column(String,  nullable=True)   # optional free-text name from the public submitter
    created_at   = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    verified_by  = Column(String,  nullable=True)
    verified_at  = Column(DateTime, nullable=True)


class FaceEmbedding(Base):
    __tablename__ = 'face_embeddings'
    id         = Column(Integer, primary_key=True, index=True)
    person_id  = Column(Integer, ForeignKey('persons.id'), nullable=False)
    embedding  = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    person = relationship('Person', back_populates='embeddings')


class NamedObject(Base):
    """A user-named physical object (ad-hoc, post-LEVEL 16 — the object
    equivalent of Person/FaceEmbedding). One row per named object; its
    appearance is one-to-many via NamedObjectEmbedding, mirroring how a
    Person can have multiple FaceEmbedding rows."""
    __tablename__ = 'named_objects'
    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String, nullable=False, index=True)
    notes      = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    embeddings = relationship('NamedObjectEmbedding', back_populates='named_object', cascade='all, delete-orphan')


class NamedObjectEmbedding(Base):
    """One appearance embedding for a NamedObject — mirrors FaceEmbedding's
    shape exactly (LargeBinary, float32 bytes). source_image_path is kept
    for audit only (which crop/upload produced this embedding), not read
    back for matching."""
    __tablename__ = 'named_object_embeddings'
    id                = Column(Integer, primary_key=True, index=True)
    named_object_id   = Column(Integer, ForeignKey('named_objects.id'), nullable=False)
    embedding         = Column(LargeBinary, nullable=False)
    source_image_path = Column(String, nullable=True)
    created_at        = Column(DateTime, default=datetime.datetime.utcnow)

    named_object = relationship('NamedObject', back_populates='embeddings')


class DetectionLog(Base):
    """
    One row per debounced recognition event (30-second debounce per person+camera).

    event_type:
      'entry'     — first detection after a 5-minute gap
      'detection' — subsequent detection within the same 5-minute window
    """
    __tablename__ = 'detection_logs'
    id                 = Column(Integer, primary_key=True, index=True)
    person_id          = Column(Integer, ForeignKey('persons.id'), nullable=True, index=True)
    person_name        = Column(String,  nullable=False, default='UNKNOWN')
    person_type        = Column(String,  nullable=True)
    status             = Column(String,  nullable=False)
    similarity_score   = Column(Float,   nullable=True)
    camera_source      = Column(String,  nullable=False)
    detected_at        = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    event_type         = Column(String,  nullable=False, default='detection')
    face_snapshot_path = Column(String,  nullable=True)

    person = relationship('Person', back_populates='detection_logs',
                          foreign_keys=[person_id])


class WorkerRole(Base):
    """Worker role assignment for activity recognition (PECHAAN 2.0)."""
    __tablename__ = 'worker_roles'
    id          = Column(Integer, primary_key=True, index=True)
    person_id   = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    role        = Column(String, nullable=False)  # carpenter | welder | security | laborer
    assigned_at = Column(DateTime, default=datetime.datetime.utcnow)


class ActivitySnapshot(Base):
    """A periodic person-crop for the Daily-Review filmstrip (PECHAAN 2.0)."""
    __tablename__ = 'activity_snapshots'
    id            = Column(Integer, primary_key=True, index=True)
    person_id     = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    day           = Column(String, nullable=False, index=True)   # 'YYYY-MM-DD'
    taken_at      = Column(DateTime, nullable=False, index=True)
    verdict       = Column(String, nullable=True)                # working | not_working | smoking
    posture       = Column(String, nullable=True)
    camera_source = Column(String, nullable=True)
    path          = Column(String, nullable=False)               # relative to STORAGE_DIR


class ActivityOverride(Base):
    """Manual Daily-Review correction: a human marks a span working / not_working."""
    __tablename__ = 'activity_overrides'
    id          = Column(Integer, primary_key=True, index=True)
    person_id   = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    day         = Column(String, nullable=False, index=True)   # 'YYYY-MM-DD' (local)
    start_ts    = Column(DateTime, nullable=False)
    end_ts      = Column(DateTime, nullable=False)
    verdict     = Column(String, nullable=False)               # working | not_working
    note        = Column(String, nullable=True)
    reviewed_by = Column(String, nullable=True)
    created_at  = Column(DateTime, default=datetime.datetime.utcnow)


class ActivityLog(Base):
    """Activity state transitions (working/idle) per person (PECHAAN 2.0)."""
    __tablename__ = 'activity_logs'
    id              = Column(Integer, primary_key=True, index=True)
    person_id       = Column(Integer, ForeignKey('persons.id'), nullable=True, index=True)
    person_name     = Column(String, nullable=False)
    role            = Column(String, nullable=False)
    activity        = Column(String, nullable=False)  # working | idle | unknown
    state           = Column(String, nullable=False)  # smoothed FSM state
    confidence      = Column(Float, nullable=True)
    camera_source   = Column(String, nullable=False)
    posture         = Column(String, nullable=True)  # standing | sitting | unclear
    long_idle       = Column(Integer, nullable=False, default=0)  # 1 when idle > LONG_IDLE_THRESHOLD_SECONDS
    started_at      = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    ended_at        = Column(DateTime, nullable=True)


class Station(Base):
    """A physical work area with a polygon ROI in one camera's frame (LEVEL 7).

    camera_id is a loose reference (not a hard FK) — cameras are configured
    in instance/cameras.json, not the DB, same looseness ActivityLog/
    DetectionLog.camera_source already has for camera identity.
    polygon_json is a deliberate JSON-in-Text column: nothing before needed
    to store a variable-length list of 2D points."""
    __tablename__ = 'stations'
    id                       = Column(Integer, primary_key=True, index=True)
    name                     = Column(String, nullable=False)
    camera_id                = Column(Integer, nullable=True, index=True)
    polygon_json             = Column(Text, nullable=False)          # [[x,y], ...] in frame coords
    expected_activities_json = Column(Text, nullable=True)           # ["welding", ...]
    # Phase 2 (multi-model tool detection): subset of CUSTOM_DETECTION_PROMPTS
    # (config.py) relevant to this machine — which detected tool classes
    # count as "in use" here. Consumed by Phase 3's interaction flagging,
    # not read anywhere yet in this phase. Same JSON-in-Text convention as
    # expected_activities_json above.
    relevant_prompts_json    = Column(Text, nullable=True)           # ["wrench", ...]
    allowed_worker_occupancy = Column(Integer, nullable=True)
    cycle_seconds            = Column(Float, nullable=True)          # optional cycle definition
    machine_state_source     = Column(String, nullable=True, default='manual')
    created_at               = Column(DateTime, default=datetime.datetime.utcnow)


class Zone(Base):
    """A sub-area within a station (e.g. a workpiece zone) (LEVEL 7)."""
    __tablename__ = 'zones'
    id           = Column(Integer, primary_key=True, index=True)
    station_id   = Column(Integer, ForeignKey('stations.id'), nullable=False, index=True)
    name         = Column(String, nullable=False)
    polygon_json = Column(Text, nullable=False)
    zone_type    = Column(String, nullable=False, default='generic')  # workpiece | material | generic
    created_at   = Column(DateTime, default=datetime.datetime.utcnow)


class Machine(Base):
    """A machine associated with a station (LEVEL 7). No PLC/sensor
    integration exists anywhere in this codebase — state is manual until a
    real source exists; 'unknown' is a valid, honest default, not a gap to
    hide."""
    __tablename__ = 'machines'
    id               = Column(Integer, primary_key=True, index=True)
    station_id       = Column(Integer, ForeignKey('stations.id'), nullable=True, index=True)
    name             = Column(String, nullable=False)
    state            = Column(String, nullable=False, default='unknown')  # unknown | active | idle | off
    state_source     = Column(String, nullable=False, default='manual')
    state_updated_at = Column(DateTime, nullable=True)


class Workpiece(Base):
    """A registered workpiece at a station/zone (LEVEL 7). Deliberately
    minimal — richer lifecycle tracking isn't asked for yet."""
    __tablename__ = 'workpieces'
    id         = Column(Integer, primary_key=True, index=True)
    station_id = Column(Integer, ForeignKey('stations.id'), nullable=True, index=True)
    zone_id    = Column(Integer, ForeignKey('zones.id'), nullable=True, index=True)
    label      = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Material(Base):
    """A registered material at a station/zone (LEVEL 7). Deliberately
    minimal, same reasoning as Workpiece."""
    __tablename__ = 'materials'
    id         = Column(Integer, primary_key=True, index=True)
    station_id = Column(Integer, ForeignKey('stations.id'), nullable=True, index=True)
    zone_id    = Column(Integer, ForeignKey('zones.id'), nullable=True, index=True)
    label      = Column(String, nullable=False)
    quantity   = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class CameraCalibration(Base):
    """This camera's image-pixel -> floor-plane homography (LEVEL 12).

    camera_id is a loose reference, same non-FK reasoning as
    Station.camera_id — cameras live in instance/cameras.json, not the
    DB. reference_points_json keeps the raw image/floor correspondences
    that produced homography_json, purely for audit/recompute; nothing
    reads it at runtime."""
    __tablename__ = 'camera_calibrations'
    id                     = Column(Integer, primary_key=True, index=True)
    camera_id              = Column(Integer, nullable=False, index=True)
    homography_json        = Column(Text, nullable=True)   # 3x3 matrix, [[...], [...], [...]]
    reference_points_json  = Column(Text, nullable=True)   # {"image": [[x,y],...], "floor": [[x,y],...]}
    created_at             = Column(DateTime, default=datetime.datetime.utcnow)


class CameraOverlap(Base):
    """A declared overlapping field-of-view between two cameras (LEVEL
    12) — where "camera zones" and "overlap definitions" collapse into
    one concept, since a zone's relevance to handoff is inherently
    pairwise: the region in camera A's frame where a worker is about to
    leave toward B, and the region in camera B's frame where they'd
    arrive from A. camera_a_id/camera_b_id are loose references, same
    reasoning as Station.camera_id."""
    __tablename__ = 'camera_overlaps'
    id                       = Column(Integer, primary_key=True, index=True)
    camera_a_id              = Column(Integer, nullable=False, index=True)
    camera_b_id              = Column(Integer, nullable=False, index=True)
    exit_zone_polygon_json   = Column(Text, nullable=True)   # in camera_a's frame coords
    entry_zone_polygon_json  = Column(Text, nullable=True)   # in camera_b's frame coords
    max_handoff_seconds      = Column(Float, nullable=False, default=8.0)
    notes                    = Column(String, nullable=True)
    created_at               = Column(DateTime, default=datetime.datetime.utcnow)


class ContactEventRecord(Base):
    """Durable copy of a closed ContactEvent (LEVEL 5's in-memory
    dataclass, persisted here for LEVEL 14). Mirrors ContactEvent's own
    field list exactly. Written additively by
    ContactEventTracker.pop_undrained() draining into
    CameraSource._run_analytics_cycle — the in-memory tracker keeps
    working exactly as before; this is a second, durable copy."""
    __tablename__ = 'contact_event_records'
    id               = Column(Integer, primary_key=True, index=True)
    event_id         = Column(String, nullable=False, unique=True)
    camera_id        = Column(Integer, nullable=True, index=True)
    worker_track_id  = Column(Integer, nullable=False, index=True)
    # Loose ref (no FK, matches Station.camera_id's own convention) —
    # resolved from the same activity_results the live pipeline already
    # computes person identity in (see camera_service.py's activity
    # cycle); nullable because a track isn't always face-matched.
    person_id        = Column(Integer, nullable=True, index=True)
    person_name      = Column(String, nullable=True)
    hand_id          = Column(String, nullable=False)
    object_id        = Column(String, nullable=True)
    event_type       = Column(String, nullable=False, index=True)  # CONTACT_ENDED | OBJECT_INTERACTION
    start_ts         = Column(Float, nullable=False, index=True)
    end_ts           = Column(Float, nullable=False)
    duration         = Column(Float, nullable=False)
    confidence       = Column(Float, nullable=False)
    contact_state    = Column(String, nullable=False)
    source           = Column(String, nullable=False)
    created_at       = Column(DateTime, default=datetime.datetime.utcnow)


class InteractionEventRecord(Base):
    """Durable copy of a closed InteractionEvent (Phase 3 — machine-zone
    tool interaction flagging). Mirrors InteractionEvent's own field list
    exactly. Written additively by InteractionTracker.pop_undrained()
    draining into CameraSource._run_analytics_cycle, the same LEVEL 14
    pattern ContactEventRecord already established."""
    __tablename__ = 'interaction_event_records'
    id               = Column(Integer, primary_key=True, index=True)
    event_id         = Column(String, nullable=False, unique=True)
    camera_id        = Column(Integer, nullable=True, index=True)
    worker_track_id  = Column(Integer, nullable=False, index=True)
    person_id        = Column(Integer, nullable=True, index=True)
    person_name      = Column(String, nullable=True)
    # Loose ref (no FK, matches Station.camera_id's own convention) —
    # the station may since have been edited/deleted; station_name is a
    # snapshot taken at interval-open time so history stays readable
    # regardless.
    station_id       = Column(Integer, nullable=True, index=True)
    station_name     = Column(String, nullable=True)
    tool_labels_json = Column(Text, nullable=False)  # ["wrench", ...]
    start_ts         = Column(Float, nullable=False, index=True)
    end_ts           = Column(Float, nullable=False)
    duration         = Column(Float, nullable=False)
    source           = Column(String, nullable=False)
    created_at       = Column(DateTime, default=datetime.datetime.utcnow)


class FactoryStateIntervalRecord(Base):
    """Durable copy of a closed factory-state interval (LEVELs 9-11's
    FactoryStateSmoother.closed_interval, persisted here for LEVEL 14).
    station_id is a snapshot taken at interval-close time (Level 11's
    own documented approximation), not a true whole-interval dominant-
    station computation. Written additively — the in-memory bounded
    deque (_factory_state_interval_history) keeps working exactly as
    before; this is a second, durable copy."""
    __tablename__ = 'factory_state_interval_records'
    id               = Column(Integer, primary_key=True, index=True)
    worker_track_id  = Column(Integer, nullable=False, index=True)
    camera_id        = Column(Integer, nullable=True, index=True)
    # Loose ref, nullable — see ContactEventRecord.person_id's own comment.
    person_id        = Column(Integer, nullable=True, index=True)
    person_name      = Column(String, nullable=True)
    state            = Column(String, nullable=False, index=True)
    station_id       = Column(Integer, nullable=True, index=True)
    start_ts         = Column(Float, nullable=False, index=True)
    end_ts           = Column(Float, nullable=False)
    duration         = Column(Float, nullable=False)
    created_at       = Column(DateTime, default=datetime.datetime.utcnow)


class WorkZoneStateIntervalRecord(Base):
    """Durable copy of a closed WORKING/IDLE/WAITING interval (Phase 4).
    Mirrors FactoryStateIntervalRecord's exact shape but a SEPARATE table
    — that record's `state` column is the older, richer 6-state taxonomy
    (VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/ABSENT/UNKNOWN); mixing this
    phase's simpler 3-state values into the same column/table would make
    every future query on it ambiguous about which system produced a row,
    the same reasoning Phase 3 used to give InteractionEventRecord its
    own table rather than overload ContactEventRecord. Written
    additively, same LEVEL 14 pattern as every other *IntervalRecord."""
    __tablename__ = 'work_zone_state_interval_records'
    id               = Column(Integer, primary_key=True, index=True)
    worker_track_id  = Column(Integer, nullable=False, index=True)
    camera_id        = Column(Integer, nullable=True, index=True)
    person_id        = Column(Integer, nullable=True, index=True)
    person_name      = Column(String, nullable=True)
    state            = Column(String, nullable=False, index=True)  # WORKING | IDLE | WAITING
    station_id       = Column(Integer, nullable=True, index=True)
    start_ts         = Column(Float, nullable=False, index=True)
    end_ts           = Column(Float, nullable=False)
    duration         = Column(Float, nullable=False)
    created_at       = Column(DateTime, default=datetime.datetime.utcnow)


class RuntimeTelemetryEvent(Base):
    """Append-only audit log of RuntimeManager.set_mode() calls (LEVEL
    14) — mirrors PersonHistory's own already-established append-only-
    audit-log pattern. Answers "model/runtime telemetry" as history,
    not just current state (which /api/system/runtime already covers
    live)."""
    __tablename__ = 'runtime_telemetry_events'
    id                      = Column(Integer, primary_key=True, index=True)
    mode                    = Column(String, nullable=False)
    active_provider_label   = Column(String, nullable=True)
    changed_at              = Column(DateTime, default=datetime.datetime.utcnow, index=True)


class CameraReconnectEvent(Base):
    """Append-only audit log of camera stream reconnects (LEVEL 18) —
    mirrors RuntimeTelemetryEvent's own already-established append-only-
    audit-log pattern. Answers the roadmap's "camera reconnect metrics"
    + "event audit trail" items as durable history, not just the live
    in-memory counter CameraSource.total_reconnects already tracks."""
    __tablename__ = 'camera_reconnect_events'
    id             = Column(Integer, primary_key=True, index=True)
    camera_id      = Column(Integer, nullable=False, index=True)
    camera_label   = Column(String, nullable=True)
    reason         = Column(String, nullable=True)   # 'network_stream_lost' | 'usb_read_failing'
    attempt_number = Column(Integer, nullable=False)
    occurred_at    = Column(DateTime, default=datetime.datetime.utcnow, index=True)


class AuthSession(Base):
    """A real, backend-verified login session (Check In/Check Out
    feature) — PECHAAN 2's first backend auth primitive. Previously
    'role' was a plain localStorage string never sent to or checked by
    the backend at all; every 'superadmin-facing' endpoint accepted
    changes from anyone. Scoped deliberately narrow: only the new
    attendance-window config endpoint actually requires a valid session
    here — every other existing page's login/role UX is unchanged."""
    __tablename__ = 'auth_sessions'
    id          = Column(Integer, primary_key=True, index=True)
    token       = Column(String, nullable=False, unique=True, index=True)
    username    = Column(String, nullable=False)
    role        = Column(String, nullable=False)   # 'admin' | 'superadmin'
    created_at  = Column(DateTime, default=datetime.datetime.utcnow)
    expires_at  = Column(DateTime, nullable=False)
    revoked_at  = Column(DateTime, nullable=True)


class FingerprintEnrollment(Base):
    """One enrolled fingerprint template for a Person — mirrors
    FaceEmbedding's exact one-to-many shape. The template blob is opaque
    to this app (produced/consumed only by the biometric adapter/vendor
    SDK) and is never returned by any API response, mirroring this
    codebase's own existing 'never expose raw biometric data' convention
    already applied to face embeddings."""
    __tablename__ = 'fingerprint_enrollments'
    id         = Column(Integer, primary_key=True, index=True)
    person_id  = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    template   = Column(LargeBinary, nullable=False)
    device_id  = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    person = relationship('Person')


class FingerprintAttendance(Base):
    """One check-in/check-out record per person per day, captured via
    the MFS110 fingerprint kiosk. Deliberately separate from
    DetectionLog/reports.py's camera-based attendance engine (which
    derives presence by clustering raw per-camera sightings — a
    fundamentally different shape from one deliberate check-in/check-out
    action); a future task could union both sources into one report."""
    __tablename__ = 'fingerprint_attendance'
    id              = Column(Integer, primary_key=True, index=True)
    person_id       = Column(Integer, ForeignKey('persons.id'), nullable=False, index=True)
    person_name     = Column(String, nullable=False, default='UNKNOWN')   # denormalized snapshot
    date            = Column(String, nullable=False, index=True)          # local date, 'YYYY-MM-DD'
    check_in_time   = Column(DateTime, nullable=True)
    check_out_time  = Column(DateTime, nullable=True)
    auth_method     = Column(String, nullable=False, default='fingerprint_mfs110')
    device_id       = Column(String, nullable=True)
    created_at      = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    person = relationship('Person')


class AttendanceWindowAuditLog(Base):
    """Append-only audit log of check-in/check-out window changes —
    mirrors RuntimeTelemetryEvent's own already-established
    append-only-audit-log pattern. changed_by is the real authenticated
    username from AuthSession, not free text."""
    __tablename__ = 'attendance_window_audit_log'
    id                      = Column(Integer, primary_key=True, index=True)
    changed_by              = Column(String, nullable=False)
    previous_checkin_start  = Column(String, nullable=True)
    previous_checkin_end    = Column(String, nullable=True)
    previous_checkout_start = Column(String, nullable=True)
    previous_checkout_end   = Column(String, nullable=True)
    new_checkin_start       = Column(String, nullable=False)
    new_checkin_end         = Column(String, nullable=False)
    new_checkout_start      = Column(String, nullable=False)
    new_checkout_end        = Column(String, nullable=False)
    changed_at              = Column(DateTime, default=datetime.datetime.utcnow, index=True)
