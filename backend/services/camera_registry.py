"""
Cached camera calibration/overlap loader (LEVEL 12). Mirrors
station_registry.py's exact shape (module-level cache + lock + manual
refresh(), optional YAML bootstrap that only fires when the table is
empty) — the same "operator hand-edits a YAML file to configure
infrastructure" convention as config/stations.yaml, and the same
"off by default via file absence" no-op guarantee: no
config/camera_overlap.yaml and no CameraOverlap rows means zero
cameras configured for handoff and zero behavior change.

Expected config/camera_overlap.yaml shape (see
tests/test_level12_multicamera.py for a worked example):

    calibrations:
      - camera_id: 0
        homography: [[1,0,0],[0,1,0],[0,0,1]]
    overlaps:
      - camera_a_id: 0
        camera_b_id: 1
        exit_zone_polygon: [[600,0],[640,0],[640,480],[600,480]]
        entry_zone_polygon: [[0,0],[40,0],[40,480],[0,480]]
        max_handoff_seconds: 8.0
"""
import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
_OVERLAP_YAML_CANDIDATES = [
    Path("config/camera_overlap.yaml"),
    _REPO_ROOT / "config" / "camera_overlap.yaml",
]

_calibration_cache: Optional[List[Dict[str, Any]]] = None
_overlap_cache: Optional[List[Dict[str, Any]]] = None
_cache_lock = threading.Lock()


def _find_overlap_yaml() -> Optional[Path]:
    for c in _OVERLAP_YAML_CANDIDATES:
        if c.is_file():
            return c
    return None


def _bootstrap_from_yaml(db) -> None:
    """Inserts camera_overlap.yaml's contents once, only when BOTH tables
    are completely empty — never overwrites or duplicates existing rows."""
    from ..models import CameraCalibration, CameraOverlap

    if db.query(CameraCalibration).first() is not None or db.query(CameraOverlap).first() is not None:
        return
    path = _find_overlap_yaml()
    if path is None:
        return

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return

    for cal in raw.get("calibrations", []):
        db.add(
            CameraCalibration(
                camera_id=cal["camera_id"],
                homography_json=json.dumps(cal.get("homography")) if cal.get("homography") else None,
                reference_points_json=(
                    json.dumps(cal["reference_points"]) if cal.get("reference_points") else None
                ),
            )
        )

    for ov in raw.get("overlaps", []):
        db.add(
            CameraOverlap(
                camera_a_id=ov["camera_a_id"],
                camera_b_id=ov["camera_b_id"],
                exit_zone_polygon_json=json.dumps(ov.get("exit_zone_polygon", [])),
                entry_zone_polygon_json=json.dumps(ov.get("entry_zone_polygon", [])),
                max_handoff_seconds=ov.get("max_handoff_seconds", 8.0),
                notes=ov.get("notes"),
            )
        )

    db.commit()


def _load(db) -> None:
    from ..models import CameraCalibration, CameraOverlap

    global _calibration_cache, _overlap_cache

    _bootstrap_from_yaml(db)

    _calibration_cache = [
        {
            "id": c.id,
            "camera_id": c.camera_id,
            "homography": json.loads(c.homography_json) if c.homography_json else None,
        }
        for c in db.query(CameraCalibration).all()
    ]
    _overlap_cache = [
        {
            "id": o.id,
            "camera_a_id": o.camera_a_id,
            "camera_b_id": o.camera_b_id,
            "exit_zone_polygon": json.loads(o.exit_zone_polygon_json or "[]"),
            "entry_zone_polygon": json.loads(o.entry_zone_polygon_json or "[]"),
            "max_handoff_seconds": o.max_handoff_seconds,
        }
        for o in db.query(CameraOverlap).all()
    ]


def _ensure_loaded(db_session=None) -> None:
    if _calibration_cache is not None and _overlap_cache is not None:
        return
    with _cache_lock:
        if _calibration_cache is not None and _overlap_cache is not None:
            return
        if db_session is not None:
            _load(db_session)
        else:
            from ..database import SessionLocal

            db = SessionLocal()
            try:
                _load(db)
            finally:
                db.close()


def get_calibrations(db_session=None) -> List[Dict[str, Any]]:
    """Cached list of {id, camera_id, homography}."""
    _ensure_loaded(db_session)
    return _calibration_cache


def get_overlaps(db_session=None) -> List[Dict[str, Any]]:
    """Cached list of {id, camera_a_id, camera_b_id, exit_zone_polygon,
    entry_zone_polygon, max_handoff_seconds}."""
    _ensure_loaded(db_session)
    return _overlap_cache


def get_calibration_for_camera(camera_id, db_session=None) -> Optional[Dict[str, Any]]:
    return next((c for c in get_calibrations(db_session) if c["camera_id"] == camera_id), None)


def refresh() -> None:
    """Drop the cache so the next get_*() call re-queries — call this
    after creating/editing a calibration or overlap."""
    global _calibration_cache, _overlap_cache
    with _cache_lock:
        _calibration_cache = None
        _overlap_cache = None
