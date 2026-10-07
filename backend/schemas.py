from pydantic import BaseModel, field_validator
from typing import Optional
import datetime


# ── Persons ───────────────────────────────────────────────────────────────────

class PersonBase(BaseModel):
    # Military
    regimental_number:  Optional[str] = None
    category:           Optional[str] = None   # Officer | JCO | OR
    rank:               Optional[str] = None
    arm_service:        Optional[str] = None
    unit:               Optional[str] = None
    appointment:        Optional[str] = None
    service_number:     Optional[str] = None
    date_of_commission: Optional[str] = None
    date_of_retirement: Optional[str] = None
    # Civilian
    personal_number:    Optional[str] = None
    group_hq:           Optional[str] = None   # HQ | WM | PM
    personnel_class:    Optional[str] = None   # NIP | IP | Apprentice | Outsourcing | Intern
    trade:              Optional[str] = None   # IP trade | Apprentice trade | Outsourcing contract type
    section:            Optional[str] = None   # also used as "Location" for Outsourcing
    contract_end_date:  Optional[str] = None   # Apprentice only
    contractor_name:    Optional[str] = None   # Outsourcing only
    branch:             Optional[str] = None   # Intern only
    college:            Optional[str] = None   # Intern only
    # Shared (any person_type)
    phone:              Optional[str] = None
    role:               Optional[str] = None   # factory role: Worker, Laborer, Supervisor, Manager, ... or free text
    # VIP
    vip_number:         Optional[str] = None
    vip_category:       Optional[str] = None   # Dignitary | Senior Official | Celebrity/Media | Business Executive | Other
    vip_notes:          Optional[str] = None
    # Suspect
    suspect_number:     Optional[str] = None
    threat_level:       Optional[str] = None   # Low | Medium | High | Critical
    suspect_reason:     Optional[str] = None
    case_reference:     Optional[str] = None


class _RegimentalNumberValidatorMixin(BaseModel):
    """Only mixed into the write-path schemas (Create/Update) — NOT PersonOut, so
    reading back pre-existing records whose regimental_number doesn't (yet) end in
    a letter never breaks the API. New/edited values are enforced and normalised
    to uppercase, mirroring the Register form's live auto-uppercase behaviour."""

    @field_validator('regimental_number', check_fields=False)
    @classmethod
    def _regimental_number_format(cls, v):
        if not v:
            return v
        v = v.strip().upper()
        if not v[-1:].isalpha():
            raise ValueError("Regimental Number must end with a letter (e.g. '14827634L')")
        return v


class PersonCreate(PersonBase, _RegimentalNumberValidatorMixin):
    name:        str
    notes:       Optional[str] = None
    # Was 'military' — person_type != 'civilian' is exempt from late-fee
    # calculation entirely (_calculate_late_fee, backend/routers/reports.py),
    # and the simplified Register flow never sent person_type at all, so
    # every person registered through it was silently late-fee-exempt by
    # accident. 'civilian' is the correct default for a factory roster.
    person_type: Optional[str] = 'civilian'   # 'civilian' | 'military'


class PersonUpdate(PersonBase, _RegimentalNumberValidatorMixin):
    """All fields optional — used for edit / completing a pending_details record."""
    name:        Optional[str] = None
    notes:       Optional[str] = None
    person_type: Optional[str] = None


class TransferRequest(BaseModel):
    # Military transfer
    arm_service: Optional[str] = None
    unit:        Optional[str] = None
    appointment: Optional[str] = None
    # Civilian transfer
    group_hq:    Optional[str] = None
    section:     Optional[str] = None
    trade:       Optional[str] = None


class PersonOut(PersonBase):
    id:                  int
    name:                str
    notes:               Optional[str]               = None
    person_type:         Optional[str]               = 'military'
    pehchaan_id:         Optional[str]               = None
    is_archived:         bool                        = False
    archived_at:         Optional[datetime.datetime] = None
    created_at:          Optional[datetime.datetime] = None
    embedding_count:     int                         = 0
    last_seen:           Optional[datetime.datetime] = None
    registration_status: str                         = 'complete'
    model_config = {'from_attributes': True}


class PersonHistoryOut(BaseModel):
    id:            int
    change_type:   str
    field_changed: Optional[str] = None
    old_value:     Optional[str] = None
    new_value:     Optional[str] = None
    changed_at:    Optional[datetime.datetime] = None
    changed_by:    Optional[str] = None
    model_config = {'from_attributes': True}


# ── Embeddings ────────────────────────────────────────────────────────────────

class EmbeddingRejection(BaseModel):
    filename: str
    reason:   str

class EmbeddingBatchResponse(BaseModel):
    accepted: int
    rejected: int
    reasons:  list[EmbeddingRejection] = []


# ── Recognition ───────────────────────────────────────────────────────────────

class FaceResult(BaseModel):
    name:       Optional[str]   = None
    similarity: Optional[float] = None
    unknown:    bool            = False
    bbox:       list[int]

class RecognitionResult(BaseModel):
    faces: list[FaceResult] = []


# ── Camera / Stream ───────────────────────────────────────────────────────────

class CameraInfo(BaseModel):
    id:     int
    label:  str
    active: bool

class StreamStatus(BaseModel):
    fps:            float
    faces_detected: int
    active_sources: int
    model:          str
    threshold:      float
    cuda:           bool


# ── Detection Log ─────────────────────────────────────────────────────────────

class DetectionLogSchema(BaseModel):
    id:                 int
    person_id:          Optional[int]
    person_name:        str
    person_type:        Optional[str]       = None
    status:             str
    similarity_score:   Optional[float]
    camera_source:      str
    detected_at:        datetime.datetime
    event_type:         str
    face_snapshot_path: Optional[str]
    model_config = {'from_attributes': True}

class DetectionLogListResponse(BaseModel):
    total:     int
    page:      int
    page_size: int
    items:     list[DetectionLogSchema]

class DetectionStats(BaseModel):
    total_today:          int
    unique_persons_today: int
    unknown_today:        int
    most_active_camera:   Optional[str]


# ── Video embedding ───────────────────────────────────────────────────────────

class VideoEmbeddingResponse(BaseModel):
    frames_sampled:    int
    frames_with_face:  int
    embeddings_stored: int
    duration_secs:     float


# ── Activity (PECHAAN 2.0) ──────────────────────────────────────────────────────

class LiveActivity(BaseModel):
    person_id: int
    person_name: str
    role: str
    activity: str
    confidence: float
    camera_source: str
    state: str

class TimelineItem(BaseModel):
    activity: str
    started_at: str
    ended_at: Optional[str]
    confidence: float
    camera_source: str

class ProductivitySummary(BaseModel):
    person_id: int
    person_name: str
    role: str
    working_seconds: int
    idle_seconds: int
    working_pct: float

class RoleAssign(BaseModel):
    person_id: int
    role: str

class RoleOut(BaseModel):
    person_id: int
    person_name: str
    role: str
    assigned_at: str
