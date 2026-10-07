"""
Phase L tests — live zone occupancy. Zone polygons drawn on the Live Feed
page were previously a static, inert overlay — the "who's inside which
zone right now" fact was already computed every camera tick
(CameraSource.live_station_context, LEVEL 7) but never surfaced past that
class. This exposes it via CameraManager.status() (GET /stream/status,
already polled by the frontend every second) as:
  - occupied_station_ids: a flat, deduplicated list of currently-occupied
    station ids, so the frontend can color a zone green with no new
    backend computation.
  - zones: a per-configured-station breakdown (id, name, occupants,
    nearby) added afterward so the Activity page's "Zone Work State" card
    can show the marked area's NAME and exactly who's inside/near it,
    instead of an unlabeled aggregate WORKING/IDLE/WAITING duration.
"""
import pytest

from backend.services import camera_service as camera_service_module
from backend.services.camera_service import CameraManager


class _FakeSource:
    """Minimal stand-in for a CameraSource — only the attributes
    CameraManager.status() actually reads."""
    def __init__(self, label, station_ids=(), fps=30.0, live_activity=None, station_context=None):
        self.fps = fps
        self.faces_detected = 0
        self.live_faces = []
        self.label = label
        self.live_activity = live_activity or []
        self.live_object_detections = []
        self.live_station_context = (
            station_context if station_context is not None
            else [{"worker_track_id": i, "station_id": sid} for i, sid in enumerate(station_ids)]
        )


@pytest.fixture(autouse=True)
def _no_real_stations(monkeypatch):
    """Every test in this file is a pure in-memory unit test — none of
    them should reach the real DB-backed station_registry cache. Tests
    that care about zone names patch this again with their own list."""
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: [])


@pytest.mark.smoke
def test_status_reports_occupied_station_ids_from_one_camera():
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource("Cam A", station_ids=[3, None, 5])
    status = mgr.status()
    assert status["occupied_station_ids"] == [3, 5]


@pytest.mark.smoke
def test_status_deduplicates_and_merges_across_cameras():
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource("Cam A", station_ids=[5, None])
    mgr._sources[1] = _FakeSource("Cam B", station_ids=[5, 7])
    status = mgr.status()
    assert status["occupied_station_ids"] == [5, 7]


@pytest.mark.smoke
def test_status_reports_empty_list_when_no_one_is_in_any_zone():
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource("Cam A", station_ids=[None, None])
    status = mgr.status()
    assert status["occupied_station_ids"] == []


@pytest.mark.smoke
def test_status_reports_empty_list_when_no_stations_configured_at_all():
    """The common/default case — no Station rows exist, so
    live_station_context is always [] (see _run_station_context_cycle's own
    'zero stations configured -> correct, cheap no-op' contract)."""
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource("Cam A", station_ids=[])
    status = mgr.status()
    assert status["occupied_station_ids"] == []


@pytest.mark.smoke
def test_status_handles_source_missing_live_station_context_attr():
    """A source object that predates this attribute (or one where the
    station-context cycle simply hasn't run yet) must not crash status() —
    getattr(..., []) is the guard; confirm it actually holds."""
    class _BareSource:
        def __init__(self):
            self.fps = 0.0
            self.faces_detected = 0
            self.live_faces = []
            self.label = "Bare Cam"

    mgr = CameraManager()
    mgr._sources[0] = _BareSource()
    status = mgr.status()
    assert status["occupied_station_ids"] == []


# ── Zone Work State rework: per-zone name + occupant/nearby breakdown ──────

_STATIONS = [
    {"id": 1, "name": "Testing Area", "camera_id": 0},
    {"id": 2, "name": "Press Bay", "camera_id": 0},
]


@pytest.mark.smoke
def test_status_zones_lists_every_configured_station_even_when_empty(monkeypatch):
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: _STATIONS)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource("Cam A", station_context=[])
    zones = {z["id"]: z for z in mgr.status()["zones"]}
    assert set(zones) == {1, 2}
    assert zones[1]["name"] == "Testing Area"
    assert zones[1]["occupants"] == []
    assert zones[1]["nearby"] == []


@pytest.mark.smoke
def test_status_zones_names_occupant_by_joining_live_activity_on_track_id(monkeypatch):
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: _STATIONS)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource(
        "Cam A",
        live_activity=[
            {"track_id": 6, "name": "Kinshuk", "person_id": 1, "identified": True,
             "verdict": "working", "posture": "STANDING"},
        ],
        station_context=[
            {"worker_track_id": 6, "station_id": 1, "dwell_seconds": 12.4,
             "nearest_station_id": None, "distance_to_nearest_station": 0.0},
        ],
    )
    zones = {z["id"]: z for z in mgr.status()["zones"]}
    assert len(zones[1]["occupants"]) == 1
    occ = zones[1]["occupants"][0]
    assert occ["person_name"] == "Kinshuk"
    assert occ["person_id"] == 1
    assert occ["identified"] is True
    assert occ["state"] == "working"
    assert occ["dwell_seconds"] == 12.4
    assert zones[2]["occupants"] == []


@pytest.mark.smoke
def test_status_zones_lists_unidentified_occupant_without_crashing(monkeypatch):
    """A tracked worker with no face match yet still shows up — just
    without a resolved person_name/person_id (the frontend already knows
    how to badge these as 'unidentified')."""
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: _STATIONS)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource(
        "Cam A",
        live_activity=[],
        station_context=[
            {"worker_track_id": 9, "station_id": 2, "dwell_seconds": 3.0,
             "nearest_station_id": None, "distance_to_nearest_station": 0.0},
        ],
    )
    zones = {z["id"]: z for z in mgr.status()["zones"]}
    occ = zones[2]["occupants"][0]
    assert occ["worker_track_id"] == 9
    assert occ["person_name"] is None
    assert occ["identified"] is False


@pytest.mark.smoke
def test_status_zones_reports_nearby_worker_within_threshold(monkeypatch):
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: _STATIONS)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource(
        "Cam A",
        live_activity=[{"track_id": 4, "name": "Person 1", "person_id": None, "identified": False,
                         "verdict": "not_working", "posture": "STANDING"}],
        station_context=[
            {"worker_track_id": 4, "station_id": None, "dwell_seconds": 0.0,
             "nearest_station_id": 1, "distance_to_nearest_station": 120.0},
        ],
    )
    status = mgr.status()
    zones = {z["id"]: z for z in status["zones"]}
    assert zones[1]["occupants"] == []
    assert len(zones[1]["nearby"]) == 1
    near = zones[1]["nearby"][0]
    assert near["person_name"] == "Person 1"
    assert near["distance"] == 120.0
    assert 1 not in status["occupied_station_ids"]


@pytest.mark.smoke
def test_status_zones_omits_worker_beyond_nearby_threshold(monkeypatch):
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: _STATIONS)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource(
        "Cam A",
        live_activity=[{"track_id": 4, "name": "Person 1", "person_id": None, "identified": False,
                         "verdict": "not_working", "posture": "STANDING"}],
        station_context=[
            {"worker_track_id": 4, "station_id": None, "dwell_seconds": 0.0,
             "nearest_station_id": 1, "distance_to_nearest_station": 5000.0},
        ],
    )
    zones = {z["id"]: z for z in mgr.status()["zones"]}
    assert zones[1]["nearby"] == []


@pytest.mark.smoke
def test_status_zones_merges_occupants_across_cameras(monkeypatch):
    stations = [{"id": 1, "name": "Shared Zone", "camera_id": None}]
    monkeypatch.setattr(camera_service_module, "get_cached_stations", lambda: stations)
    mgr = CameraManager()
    mgr._sources[0] = _FakeSource(
        "Cam A",
        live_activity=[{"track_id": 1, "name": "A", "person_id": 1, "identified": True,
                         "verdict": "working", "posture": "STANDING"}],
        station_context=[{"worker_track_id": 1, "station_id": 1, "dwell_seconds": 1.0,
                           "nearest_station_id": None, "distance_to_nearest_station": 0.0}],
    )
    mgr._sources[1] = _FakeSource(
        "Cam B",
        live_activity=[{"track_id": 1, "name": "B", "person_id": 2, "identified": True,
                         "verdict": "working", "posture": "STANDING"}],
        station_context=[{"worker_track_id": 1, "station_id": 1, "dwell_seconds": 1.0,
                           "nearest_station_id": None, "distance_to_nearest_station": 0.0}],
    )
    zones = {z["id"]: z for z in mgr.status()["zones"]}
    names = sorted(o["person_name"] for o in zones[1]["occupants"])
    assert names == ["A", "B"]
