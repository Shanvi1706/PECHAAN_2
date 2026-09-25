"""
Stations API Router (LEVEL 14) — Level 7's own explicitly-deferred item
("no REST API/UI built — Level 14 explicitly owns the stations API").

Endpoints:
- GET    /api/stations           — list stations (zones + machine joined)
- GET    /api/stations/{id}      — one station
- POST   /api/stations           — create a station
- PATCH  /api/stations/{id}      — update a station's own fields
- DELETE /api/stations/{id}      — delete a station (cascades zones/machines/workpieces/materials)
- GET    /api/stations/{id}/zones     — a station's zones
- GET    /api/stations/{id}/machines  — a station's machines

Every write calls station_registry.refresh() afterward — the same
cache-invalidation convention camera_registry.py already established
for its own writes.
"""
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_session
from ..models import Machine, Material, Station, Workpiece, Zone
from ..services import station_registry

router = APIRouter(prefix="/api/stations", tags=["stations"])


def get_db():
    """`get_session()` is a plain (non-generator) function — passing it to
    `Depends()` directly never closes the session, leaking a pooled
    connection per request until the pool (10 + 20 overflow) is exhausted.
    This wrapper is the same fix every other router in this codebase
    already applies (see cameras.py/reports.py/retention.py/
    late_permissions.py's own local get_db())."""
    db = get_session()
    try:
        yield db
    finally:
        db.close()


# ── Schemas ──────────────────────────────────────────────────────────────────

class ZoneRead(BaseModel):
    id: int
    name: str
    polygon: List[List[float]]
    zone_type: str

    class Config:
        from_attributes = True


class MachineRead(BaseModel):
    id: int
    name: str
    state: str
    state_source: str

    class Config:
        from_attributes = True


class StationCreate(BaseModel):
    name: str
    camera_id: Optional[int] = None
    polygon: List[List[float]]
    expected_activities: Optional[List[str]] = None
    # Phase 2: subset of CUSTOM_DETECTION_PROMPTS relevant to this machine —
    # consumed by Phase 3's interaction flagging, not read anywhere yet.
    relevant_prompts: Optional[List[str]] = None
    allowed_worker_occupancy: Optional[int] = None
    cycle_seconds: Optional[float] = None
    machine_state_source: str = "manual"


class StationUpdate(BaseModel):
    name: Optional[str] = None
    camera_id: Optional[int] = None
    polygon: Optional[List[List[float]]] = None
    expected_activities: Optional[List[str]] = None
    relevant_prompts: Optional[List[str]] = None
    allowed_worker_occupancy: Optional[int] = None
    cycle_seconds: Optional[float] = None


class StationRead(BaseModel):
    id: int
    name: str
    camera_id: Optional[int]
    polygon: List[List[float]]
    expected_activities: List[str]
    relevant_prompts: List[str]
    allowed_worker_occupancy: Optional[int]
    cycle_seconds: Optional[float]
    zones: List[ZoneRead] = []
    machine: Optional[MachineRead] = None


def _to_station_read(station: Station, db: Session) -> StationRead:
    zones = db.query(Zone).filter(Zone.station_id == station.id).all()
    machine = db.query(Machine).filter(Machine.station_id == station.id).first()
    return StationRead(
        id=station.id,
        name=station.name,
        camera_id=station.camera_id,
        polygon=json.loads(station.polygon_json),
        expected_activities=json.loads(station.expected_activities_json or "[]"),
        relevant_prompts=json.loads(station.relevant_prompts_json or "[]"),
        allowed_worker_occupancy=station.allowed_worker_occupancy,
        cycle_seconds=station.cycle_seconds,
        zones=[ZoneRead(id=z.id, name=z.name, polygon=json.loads(z.polygon_json), zone_type=z.zone_type) for z in zones],
        machine=(
            MachineRead(id=machine.id, name=machine.name, state=machine.state, state_source=machine.state_source)
            if machine
            else None
        ),
    )


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get("", response_model=List[StationRead])
def list_stations(db: Session = Depends(get_db)):
    stations = db.query(Station).order_by(Station.id).all()
    return [_to_station_read(s, db) for s in stations]


@router.get("/{station_id}", response_model=StationRead)
def get_station(station_id: int, db: Session = Depends(get_db)):
    station = db.query(Station).filter(Station.id == station_id).first()
    if station is None:
        raise HTTPException(status_code=404, detail="Station not found")
    return _to_station_read(station, db)


@router.get("/{station_id}/zones", response_model=List[ZoneRead])
def list_station_zones(station_id: int, db: Session = Depends(get_db)):
    zones = db.query(Zone).filter(Zone.station_id == station_id).all()
    return [ZoneRead(id=z.id, name=z.name, polygon=json.loads(z.polygon_json), zone_type=z.zone_type) for z in zones]


@router.get("/{station_id}/machines", response_model=List[MachineRead])
def list_station_machines(station_id: int, db: Session = Depends(get_db)):
    machines = db.query(Machine).filter(Machine.station_id == station_id).all()
    return [MachineRead(id=m.id, name=m.name, state=m.state, state_source=m.state_source) for m in machines]


@router.post("", response_model=StationRead, status_code=201)
def create_station(payload: StationCreate, db: Session = Depends(get_db)):
    station = Station(
        name=payload.name,
        camera_id=payload.camera_id,
        polygon_json=json.dumps(payload.polygon),
        expected_activities_json=json.dumps(payload.expected_activities or []),
        relevant_prompts_json=json.dumps(payload.relevant_prompts or []),
        allowed_worker_occupancy=payload.allowed_worker_occupancy,
        cycle_seconds=payload.cycle_seconds,
        machine_state_source=payload.machine_state_source,
    )
    db.add(station)
    db.commit()
    station_registry.refresh()
    return _to_station_read(station, db)


@router.patch("/{station_id}", response_model=StationRead)
def update_station(station_id: int, payload: StationUpdate, db: Session = Depends(get_db)):
    station = db.query(Station).filter(Station.id == station_id).first()
    if station is None:
        raise HTTPException(status_code=404, detail="Station not found")

    if payload.name is not None:
        station.name = payload.name
    if payload.camera_id is not None:
        station.camera_id = payload.camera_id
    if payload.polygon is not None:
        station.polygon_json = json.dumps(payload.polygon)
    if payload.expected_activities is not None:
        station.expected_activities_json = json.dumps(payload.expected_activities)
    if payload.relevant_prompts is not None:
        station.relevant_prompts_json = json.dumps(payload.relevant_prompts)
    if payload.allowed_worker_occupancy is not None:
        station.allowed_worker_occupancy = payload.allowed_worker_occupancy
    if payload.cycle_seconds is not None:
        station.cycle_seconds = payload.cycle_seconds

    db.commit()
    station_registry.refresh()
    return _to_station_read(station, db)


@router.delete("/{station_id}", status_code=204)
def delete_station(station_id: int, db: Session = Depends(get_db)):
    station = db.query(Station).filter(Station.id == station_id).first()
    if station is None:
        raise HTTPException(status_code=404, detail="Station not found")
    db.query(Zone).filter(Zone.station_id == station_id).delete()
    db.query(Machine).filter(Machine.station_id == station_id).delete()
    db.query(Workpiece).filter(Workpiece.station_id == station_id).delete()
    db.query(Material).filter(Material.station_id == station_id).delete()
    db.delete(station)
    db.commit()
    station_registry.refresh()
    return None
