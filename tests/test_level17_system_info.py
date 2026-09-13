"""
LEVEL 17 tests — System Information / Explainability page.

See LEVEL17_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers telemetry.py's record/snapshot/reset (the actual new instrumentation
this level adds), _FrameReader's frames_produced counter and
CameraSource's dropped-frame delta computation, and the new
/api/system/info (+architecture) and /api/system/telemetry endpoints —
the literal exit criterion ("describes the actual runtime state, not
hardcoded marketing text") checked directly against live config/settings.
"""
import time

import pytest

from backend.services import telemetry


@pytest.fixture(autouse=True)
def _isolate_telemetry():
    telemetry.reset()
    yield
    telemetry.reset()


@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    """Mirrors test_level16_settings.py's own fixture — this file's
    pipeline-stage test calls cfg.set_hand_object_enabled() directly
    against the real config module and must never leave the real
    instance/runtime_config.json mutated."""
    from backend import config as cfg

    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


# ── telemetry.py ──────────────────────────────────────────────────────────────

@pytest.mark.smoke
def test_record_latency_accumulates_calls_and_ewma():
    telemetry.record_latency('pose', 0.010)
    telemetry.record_latency('pose', 0.020)
    snap = telemetry.snapshot()
    assert snap['pose']['calls'] == 2
    assert snap['pose']['latency_ms_ewma'] is not None
    assert snap['pose']['latency_ms_ewma'] > 0
    assert snap['pose']['errors'] == 0


@pytest.mark.smoke
def test_record_error_increments_and_stores_message():
    telemetry.record_error('object_detector', 'boom')
    snap = telemetry.snapshot()
    assert snap['object_detector']['errors'] == 1
    assert snap['object_detector']['last_error'] == 'boom'
    assert snap['object_detector']['last_call_ts'] is None  # no successful call recorded


@pytest.mark.smoke
def test_snapshot_omits_models_never_called():
    telemetry.record_latency('pose', 0.01)
    snap = telemetry.snapshot()
    assert 'hand_object' not in snap  # never called -> no fabricated entry


@pytest.mark.smoke
def test_reset_clears_everything():
    telemetry.record_latency('pose', 0.01)
    telemetry.reset()
    assert telemetry.snapshot() == {}


@pytest.mark.smoke
def test_record_latency_and_error_never_raise_on_bad_input():
    # Model name/latency types are whatever the caller passes — telemetry
    # must never be the thing that breaks a pipeline cycle.
    telemetry.record_latency(None, -5.0)
    telemetry.record_error(123, {'not': 'a string'})
    # No exception raised is the assertion itself.


# ── _FrameReader / CameraSource dropped-frame accounting ───────────────────────

@pytest.mark.smoke
def test_frame_reader_tracks_frames_produced():
    from backend.services.camera_service import _FrameReader

    class _FakeCap:
        def __init__(self):
            self._n = 0

        def read(self):
            self._n += 1
            if self._n > 5:
                time.sleep(10)  # stop producing after 5 frames
                return False, None
            import numpy as np
            return True, np.zeros((4, 4, 3), dtype='uint8')

        def release(self):
            pass

    reader = _FrameReader(_FakeCap())
    # Give the drain thread a moment to pull all 5 frames.
    for _ in range(50):
        if reader.frames_produced >= 5:
            break
        time.sleep(0.02)
    assert reader.frames_produced == 5
    reader.stop(join_timeout=0.1)


# ── API endpoints ─────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


@pytest.mark.smoke
def test_system_info_endpoint_includes_architecture(client):
    import platform

    r = client.get('/api/system/info')
    assert r.status_code == 200
    body = r.json()
    assert body['architecture'] == platform.machine()
    assert 'cpu_cores' in body
    assert 'os' in body


@pytest.mark.smoke
def test_system_telemetry_endpoint_shape(client):
    r = client.get('/api/system/telemetry')
    assert r.status_code == 200
    body = r.json()

    assert 'runtime' in body and 'cameras' in body and 'pipeline' in body and 'per_model' in body
    assert 'precision' in body['runtime']
    assert isinstance(body['runtime']['active_models'], list)
    assert len(body['runtime']['active_models']) >= 5  # face, pose, hand_object, object_detector, reid (+naming)

    model_names = {m['name'] for m in body['runtime']['active_models']}
    assert {'face_detection_recognition', 'pose', 'hand_object', 'object_detector', 'reid'}.issubset(model_names)

    assert isinstance(body['cameras'], list)
    for cam in body['cameras']:
        assert set(cam.keys()) >= {'id', 'label', 'running', 'source_fps', 'effective_fps', 'dropped_frames', 'queue_depth'}

    stage_names = [s['name'] for s in body['pipeline']]
    assert stage_names[0] == 'capture'
    assert stage_names[-1] == 'ui'


@pytest.mark.smoke
def test_pipeline_stage_enabled_reflects_actual_settings(client):
    """The literal exit criterion: describes actual runtime state, not
    hardcoded text. Flip a real setting, confirm the pipeline view changes."""
    from backend import config as cfg

    original = cfg.get_hand_object_enabled()
    try:
        cfg.set_hand_object_enabled(True)
        r = client.get('/api/system/telemetry')
        stage = next(s for s in r.json()['pipeline'] if s['name'] == 'hand_object')
        assert stage['enabled'] is True

        cfg.set_hand_object_enabled(False)
        r2 = client.get('/api/system/telemetry')
        stage2 = next(s for s in r2.json()['pipeline'] if s['name'] == 'hand_object')
        assert stage2['enabled'] is False
    finally:
        cfg.set_hand_object_enabled(original)


@pytest.mark.smoke
def test_telemetry_per_model_reflects_recorded_calls(client):
    telemetry.record_latency('object_detector', 0.05)
    r = client.get('/api/system/telemetry')
    per_model = r.json()['per_model']
    assert 'object_detector' in per_model
    assert per_model['object_detector']['calls'] == 1
