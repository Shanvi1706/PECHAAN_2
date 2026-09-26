"""
Phase L tests — live zone occupancy. Zone polygons drawn on the Live Feed
page were previously a static, inert overlay — the "who's inside which
zone right now" fact was already computed every camera tick
(CameraSource.live_station_context, LEVEL 7) but never surfaced past that
class. This exposes it via CameraManager.status() (GET /stream/status,
already polled by the frontend every second) as a flat, deduplicated list
of currently-occupied station ids, so the frontend can color a zone green
without any new backend computation.
"""
import pytest

from backend.services.camera_service import CameraManager


class _FakeSource:
    """Minimal stand-in for a CameraSource — only the attributes
    CameraManager.status() actually reads."""
    def __init__(self, label, station_ids=(), fps=30.0):
        self.fps = fps
        self.faces_detected = 0
        self.live_faces = []
        self.label = label
        self.live_activity = []
        self.live_object_detections = []
        self.live_station_context = [
            {"worker_track_id": i, "station_id": sid} for i, sid in enumerate(station_ids)
        ]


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
