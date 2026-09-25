"""
Cached station/zone/machine loader (LEVEL 7).

Stations change rarely (admin-configured) but get read on every frame —
this mirrors the existing _emb_cache/_name_cache global-cache-with-manual-
refresh pattern already in camera_service.py, not a new idea. Callers
should use get_stations(); refresh() invalidates the cache after an edit.

Optional bootstrap: on first load, if the `stations` table is empty AND
config/stations.yaml exists, its contents are inserted once. This mirrors
config/video_analysis.yaml's existing role as this app's "operator hand-
edits a YAML file to configure infrastructure" convention. No file =
zero stations = zero behavior change — the same "off by default" shape
every prior level used, just via absence instead of a boolean flag.

Expected config/stations.yaml shape (see tests/test_level7_station_context.py
for a worked example):

    stations:
      - name: "Station A"
        camera_id: 0
        polygon: [[100,100],[400,100],[400,400],[100,400]]
        expected_activities: ["welding"]
        allowed_worker_occupancy: 2
        cycle_seconds: 120
        zones:
          - name: "Workpiece Zone 1"
            polygon: [[150,150],[250,150],[250,250],[150,250]]
            zone_type: workpiece
        machine:
          name: "Press #1"
          state: unknown
"""
import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
_STATIONS_YAML_CANDIDATES = [
    Path("config/stations.yaml"),
    _REPO_ROOT / "config" / "stations.yaml",
]

_cache: Optional[List[Dict[str, Any]]] = None
_cache_lock = threading.Lock()


def _find_stations_yaml() -> Optional[Path]:
    for c in _STATIONS_YAML_CANDIDATES:
        if c.is_file():
            return c
    return None


def _bootstrap_from_yaml(db) -> None:
    """Inserts stations.yaml's contents once, only when the stations table
    is completely empty — never overwrites or duplicates existing rows."""
    from ..models import Machine, Station, Zone

    if db.query(Station).first() is not None:
        return
    path = _find_stations_yaml()
    if path is None:
        return

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return

    for st in raw.get("stations", []):
        station = Station(
            name=st["name"],
            camera_id=st.get("camera_id"),
            polygon_json=json.dumps(st.get("polygon", [])),
            expected_activities_json=json.dumps(st.get("expected_activities", [])),
            relevant_prompts_json=json.dumps(st.get("relevant_prompts", [])),
            allowed_worker_occupancy=st.get("allowed_worker_occupancy"),
            cycle_seconds=st.get("cycle_seconds"),
            machine_state_source=st.get("machine_state_source", "manual"),
        )
        db.add(station)
        db.flush()  # assigns station.id for the FKs below

        for z in st.get("zones", []):
            db.add(
                Zone(
                    station_id=station.id,
                    name=z["name"],
                    polygon_json=json.dumps(z.get("polygon", [])),
                    zone_type=z.get("zone_type", "generic"),
                )
            )

        machine = st.get("machine")
        if machine:
            db.add(
                Machine(
                    station_id=station.id,
                    name=machine["name"],
                    state=machine.get("state", "unknown"),
                    state_source=machine.get("state_source", "manual"),
                )
            )

    db.commit()


def _load(db) -> List[Dict[str, Any]]:
    from ..models import Machine, Station, Zone

    _bootstrap_from_yaml(db)

    out = []
    for station in db.query(Station).all():
        zones = db.query(Zone).filter(Zone.station_id == station.id).all()
        machine = db.query(Machine).filter(Machine.station_id == station.id).first()
        out.append(
            {
                "id": station.id,
                "name": station.name,
                "camera_id": station.camera_id,
                "polygon": json.loads(station.polygon_json),
                "expected_activities": json.loads(station.expected_activities_json or "[]"),
                "relevant_prompts": json.loads(station.relevant_prompts_json or "[]"),
                "allowed_worker_occupancy": station.allowed_worker_occupancy,
                "cycle_seconds": station.cycle_seconds,
                "zones": [
                    {"id": z.id, "name": z.name, "polygon": json.loads(z.polygon_json), "zone_type": z.zone_type}
                    for z in zones
                ],
                "machine": (
                    {"id": machine.id, "name": machine.name, "state": machine.state, "source": machine.state_source}
                    if machine
                    else None
                ),
            }
        )
    return out


def get_stations(db_session=None) -> List[Dict[str, Any]]:
    """Cached list of stations (each with its zones + machine already
    joined in). Pass db_session to reuse a caller's session; otherwise a
    short-lived one is opened and closed here, mirroring the
    SessionLocal()/try/finally pattern already used throughout
    camera_service.py."""
    global _cache
    if _cache is not None:
        return _cache
    with _cache_lock:
        if _cache is not None:
            return _cache
        if db_session is not None:
            _cache = _load(db_session)
        else:
            from ..database import SessionLocal

            db = SessionLocal()
            try:
                _cache = _load(db)
            finally:
                db.close()
        return _cache


def refresh() -> None:
    """Drop the cache so the next get_stations() call re-queries — call
    this after creating/editing a station."""
    global _cache
    with _cache_lock:
        _cache = None
