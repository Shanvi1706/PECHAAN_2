"""
LEVEL 7 tests — station / zone / machine context.

See LEVEL7_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers the geometry helpers, StationDwellTracker's reset-on-leave/switch
semantics, compute_worker_station_context (the literal exit-criterion
computation), station_registry's caching + YAML bootstrap, and that the
5 new tables get created cleanly.
"""
import json
import tempfile
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

import backend.services.station_registry as station_registry
from backend.database import Base
from backend.models import Machine, Material, Station, Workpiece, Zone
from backend.services.station_context import StationDwellTracker, compute_worker_station_context
from backend.services.station_geometry import (
    bbox_bottom_center,
    distance_to_polygon,
    point_in_polygon,
    polygon_centroid,
)

_SQUARE = [(0, 0), (100, 0), (100, 100), (0, 100)]


@pytest.fixture
def db_session():
    """A throwaway in-memory SQLite session — never touches instance/app.db."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def _reset_station_cache():
    """Every test starts with a clean station_registry cache."""
    station_registry.refresh()
    yield
    station_registry.refresh()


# ── Geometry ─────────────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_point_in_polygon_inside_and_outside():
    assert point_in_polygon((50, 50), _SQUARE) is True
    assert point_in_polygon((150, 50), _SQUARE) is False


@pytest.mark.smoke
def test_distance_to_polygon():
    assert distance_to_polygon((50, 50), _SQUARE) == 0.0
    assert distance_to_polygon((150, 50), _SQUARE) == pytest.approx(50.0)


@pytest.mark.smoke
def test_polygon_centroid():
    assert polygon_centroid(_SQUARE) == (50.0, 50.0)


@pytest.mark.smoke
def test_bbox_bottom_center():
    assert bbox_bottom_center((10, 20, 30, 80)) == (20.0, 80)


# ── StationDwellTracker ──────────────────────────────────────────────────────


@pytest.mark.smoke
def test_dwell_accumulates_at_same_station():
    tracker = StationDwellTracker()
    tracker.update(worker_track_id=1, station_id=5, now=0.0)
    dwell = tracker.update(worker_track_id=1, station_id=5, now=10.0)
    assert dwell == pytest.approx(10.0)


@pytest.mark.smoke
def test_dwell_resets_on_leaving_station():
    tracker = StationDwellTracker()
    tracker.update(worker_track_id=1, station_id=5, now=0.0)
    tracker.update(worker_track_id=1, station_id=5, now=10.0)
    dwell = tracker.update(worker_track_id=1, station_id=None, now=11.0)
    assert dwell == 0.0


@pytest.mark.smoke
def test_dwell_resets_on_switching_station():
    tracker = StationDwellTracker()
    tracker.update(worker_track_id=1, station_id=5, now=0.0)
    tracker.update(worker_track_id=1, station_id=5, now=10.0)
    dwell = tracker.update(worker_track_id=1, station_id=6, now=11.0)
    assert dwell == pytest.approx(0.0)
    dwell = tracker.update(worker_track_id=1, station_id=6, now=15.0)
    assert dwell == pytest.approx(4.0)


# ── compute_worker_station_context ──────────────────────────────────────────


def _station_a():
    return {
        "id": 1,
        "name": "Station A",
        "camera_id": 0,
        "polygon": _SQUARE,
        "machine": {"id": 1, "name": "Press #1", "state": "active", "source": "manual"},
    }


@pytest.mark.smoke
def test_exit_criterion_worker_at_station_with_workpiece_and_active_machine():
    """The literal exit criterion: 'Worker 17 is at Station A, has a hand
    in contact with a workpiece, and the machine is active.'"""
    stations = [_station_a()]
    hand_object_records = [{"worker_track_id": 17, "contact_state": "P"}]
    object_detection_records = [{"worker_track_id": 17, "class_label": "workpiece"}]

    ctx = compute_worker_station_context(
        worker_track_id=17,
        worker_point=(50, 50),
        stations=stations,
        dwell_tracker=StationDwellTracker(),
        hand_object_records=hand_object_records,
        object_detection_records=object_detection_records,
        now=0.0,
        camera_id=0,
    )

    assert ctx["station"] == "Station A"
    assert ctx["hand_contact_with_workpiece"] is True
    assert ctx["machine_state"] == "active"
    assert ctx["nearby_workpiece"] == "workpiece"


@pytest.mark.smoke
def test_worker_outside_any_station_reports_distance():
    stations = [_station_a()]
    ctx = compute_worker_station_context(
        worker_track_id=17,
        worker_point=(150, 50),
        stations=stations,
        dwell_tracker=StationDwellTracker(),
        hand_object_records=[],
        object_detection_records=[],
        now=0.0,
        camera_id=0,
    )
    assert ctx["station"] is None
    assert ctx["distance_to_nearest_station"] == pytest.approx(50.0)


@pytest.mark.smoke
def test_no_hand_contact_or_workpiece_reports_false_and_none():
    stations = [_station_a()]
    ctx = compute_worker_station_context(
        worker_track_id=17,
        worker_point=(50, 50),
        stations=stations,
        dwell_tracker=StationDwellTracker(),
        hand_object_records=[{"worker_track_id": 17, "contact_state": "N"}],
        object_detection_records=[],
        now=0.0,
        camera_id=0,
    )
    assert ctx["hand_contact_with_workpiece"] is False
    assert ctx["nearby_workpiece"] is None


@pytest.mark.smoke
def test_zero_stations_is_a_clean_noop():
    ctx = compute_worker_station_context(
        worker_track_id=17,
        worker_point=(50, 50),
        stations=[],
        dwell_tracker=StationDwellTracker(),
        hand_object_records=[],
        object_detection_records=[],
        now=0.0,
        camera_id=0,
    )
    assert ctx["station"] is None
    assert ctx["distance_to_nearest_station"] is None
    assert ctx["machine_state"] is None


# ── station_registry ─────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_get_stations_empty_db_no_yaml_returns_empty(db_session, monkeypatch):
    monkeypatch.setattr(station_registry, "_find_stations_yaml", lambda: None)
    assert station_registry.get_stations(db_session=db_session) == []


@pytest.mark.smoke
def test_get_stations_reflects_existing_rows(db_session, monkeypatch):
    monkeypatch.setattr(station_registry, "_find_stations_yaml", lambda: None)
    station = Station(name="Station A", camera_id=0, polygon_json=json.dumps(_SQUARE))
    db_session.add(station)
    db_session.commit()

    stations = station_registry.get_stations(db_session=db_session)
    assert len(stations) == 1
    assert stations[0]["name"] == "Station A"
    assert stations[0]["polygon"] == [list(p) for p in _SQUARE]


@pytest.mark.smoke
def test_refresh_invalidates_cache(db_session, monkeypatch):
    monkeypatch.setattr(station_registry, "_find_stations_yaml", lambda: None)
    assert station_registry.get_stations(db_session=db_session) == []

    db_session.add(Station(name="Station A", camera_id=0, polygon_json=json.dumps(_SQUARE)))
    db_session.commit()

    # Without refresh(), the cached (empty) result is returned unchanged.
    assert station_registry.get_stations(db_session=db_session) == []
    station_registry.refresh()
    assert len(station_registry.get_stations(db_session=db_session)) == 1


@pytest.mark.smoke
def test_yaml_bootstrap_only_fires_when_table_is_empty(db_session, tmp_path, monkeypatch):
    yaml_path = tmp_path / "stations.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "stations": [
                    {
                        "name": "Station A",
                        "camera_id": 0,
                        "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
                        "zones": [{"name": "Zone 1", "polygon": [[10, 10], [20, 10], [20, 20], [10, 20]], "zone_type": "workpiece"}],
                        "machine": {"name": "Press #1", "state": "active"},
                    }
                ]
            }
        )
    )
    monkeypatch.setattr(station_registry, "_find_stations_yaml", lambda: yaml_path)

    stations = station_registry.get_stations(db_session=db_session)
    assert len(stations) == 1
    assert stations[0]["name"] == "Station A"
    assert stations[0]["zones"][0]["zone_type"] == "workpiece"
    assert stations[0]["machine"]["state"] == "active"

    # A pre-existing row means the bootstrap must NOT fire again / duplicate.
    station_registry.refresh()
    stations_again = station_registry.get_stations(db_session=db_session)
    assert len(stations_again) == 1


# ── Migration smoke ──────────────────────────────────────────────────────────


@pytest.mark.smoke
def test_new_tables_created_against_throwaway_db():
    engine = create_engine(f"sqlite:///{tempfile.mktemp(suffix='.db')}")
    Base.metadata.create_all(bind=engine)
    tables = inspect(engine).get_table_names()
    for t in ("stations", "zones", "machines", "workpieces", "materials"):
        assert t in tables
