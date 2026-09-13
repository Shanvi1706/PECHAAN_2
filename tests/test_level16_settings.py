"""
LEVEL 16 tests — settings & runtime controls.

See LEVEL16_STATUS.md and PECHAAN_2_Implementation_Status_and_Level_Roadmap.md.
Covers the actual bug this level fixes (config._runtime was in-memory
only despite already having UI + runtime effect — now persisted), the
12 new getter/setter pairs across Pipeline/Sampling/Intelligence/
Compute, resource_scheduler's live-effect proof (the literal "settings
actually change runtime behavior" exit criterion), and the four new
router endpoints.

Every test isolates and restores backend.config's real _runtime store
(mirrors the fixture added to test_smoking_and_percamera_pose.py in
this same level) — these tests must never leave the real app's
instance/runtime_config.json mutated.
"""
import pytest

from backend import config as cfg
import backend.services.resource_scheduler as resource_scheduler


@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    """Isolates backend.config's real _runtime store for the duration of
    each test — both directions. Restoring only at teardown (as this
    fixture originally did) left every "defaults" assertion fragile
    against whatever the real instance/runtime_config.json happens to
    hold on this machine (e.g. a user's own live settings) — clearing
    _runtime to {} up front makes these tests deterministic regardless
    of real environment state, without ever touching the real file
    until teardown restores it exactly as found."""
    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    cfg._runtime = {}
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def _reset_scheduler_cooldowns():
    resource_scheduler.reset()
    yield
    resource_scheduler.reset()


# ── The actual bug fix: _runtime now persists ───────────────────────────────


@pytest.mark.smoke
def test_runtime_config_survives_a_simulated_restart():
    """The real gap this level closes: previously config._runtime was a
    plain in-memory dict (its own comment said 'resets on restart') even
    though get_pose_enabled()/get_threshold() etc. already had UI +
    real runtime effect. Set a value, drop the in-memory dict, reload
    from disk — the value must still be there."""
    cfg.set_pose_enabled(True)
    cfg.set_pose_enabled_for(3, False)
    cfg.set_threshold(0.72)

    cfg._runtime = {}  # simulates the process restarting
    cfg._load_runtime()

    assert cfg.get_pose_enabled() is True
    assert cfg.get_pose_enabled(3) is False
    assert cfg.get_threshold() == pytest.approx(0.72)


@pytest.mark.smoke
def test_pose_enabled_map_keys_survive_json_roundtrip_as_ints():
    """JSON object keys are always strings; pose_enabled_map's keys are
    camera ids (ints) everywhere else in config.py — _load_runtime()
    must convert them back."""
    cfg.set_pose_enabled_for(7, False)
    cfg._runtime = {}
    cfg._load_runtime()
    assert cfg.get_pose_enabled(7) is False
    assert list(cfg.get_pose_enabled_map().keys()) == [7]  # int, not "7"


# ── New getter/setter pairs — default fallback, then the set value ─────────


@pytest.mark.smoke
def test_pipeline_setting_defaults_and_roundtrip():
    assert cfg.get_hand_object_enabled() == cfg.HAND_OBJECT_ENABLED
    cfg.set_hand_object_enabled(True)
    assert cfg.get_hand_object_enabled() is True

    assert cfg.get_object_detector_enabled() == cfg.OBJECT_DETECTOR_ENABLED
    cfg.set_object_detector_enabled(True)
    assert cfg.get_object_detector_enabled() is True

    assert cfg.get_reid_enabled() == cfg.REID_ENABLED
    cfg.set_reid_enabled(True)
    assert cfg.get_reid_enabled() is True


@pytest.mark.smoke
def test_sampling_setting_defaults_and_roundtrip():
    assert cfg.get_hand_object_interval() == cfg.HAND_OBJECT_INTERVAL
    cfg.set_hand_object_interval(2.5)
    assert cfg.get_hand_object_interval() == pytest.approx(2.5)

    cfg.set_object_detector_interval(3.5)
    assert cfg.get_object_detector_interval() == pytest.approx(3.5)

    cfg.set_reid_interval(0.5)
    assert cfg.get_reid_interval() == pytest.approx(0.5)


@pytest.mark.smoke
def test_intelligence_setting_defaults_and_roundtrip():
    assert cfg.get_handoff_min_confidence() == cfg.HANDOFF_MIN_CONFIDENCE
    cfg.set_handoff_min_confidence(0.8)
    assert cfg.get_handoff_min_confidence() == pytest.approx(0.8)

    cfg.set_contact_min_event_seconds(2.0)
    assert cfg.get_contact_min_event_seconds() == pytest.approx(2.0)

    cfg.set_contact_merge_gap_seconds(3.0)
    assert cfg.get_contact_merge_gap_seconds() == pytest.approx(3.0)

    assert cfg.get_factory_state_min_segment_seconds() == cfg.FACTORY_STATE_MIN_SEGMENT_SECONDS
    cfg.set_factory_state_min_segment_seconds(4.0)
    assert cfg.get_factory_state_min_segment_seconds() == pytest.approx(4.0)

    cfg.set_factory_state_unknown_grace_seconds(6.0)
    assert cfg.get_factory_state_unknown_grace_seconds() == pytest.approx(6.0)

    cfg.set_factory_state_min_confidence(0.5)
    assert cfg.get_factory_state_min_confidence() == pytest.approx(0.5)


@pytest.mark.smoke
def test_scheduler_setting_defaults_and_roundtrip():
    assert cfg.get_scheduler_cpu_severe_threshold() == cfg.SCHEDULER_CPU_SEVERE_THRESHOLD
    cfg.set_scheduler_cpu_severe_threshold(50.0)
    assert cfg.get_scheduler_cpu_severe_threshold() == pytest.approx(50.0)

    cfg.set_scheduler_cooldown_seconds(1.0)
    assert cfg.get_scheduler_cooldown_seconds() == pytest.approx(1.0)


# ── Live runtime-effect proof: the literal exit criterion ──────────────────


@pytest.mark.smoke
def test_scheduler_threshold_change_takes_effect_immediately_no_restart():
    """The exit criterion, proven directly: 'settings actually change
    runtime behavior' — not an API round-trip, an actual behavior change
    in the same process, same objects, no restart."""
    import backend.services.gpu_memory as gpu_memory

    # Force a deterministic CPU reading so the test doesn't depend on
    # this machine's real load.
    class _FakePsutil:
        @staticmethod
        def cpu_percent(interval=None):
            return 60.0

        class virtual_memory:
            def __init__(self):
                self.percent = 10.0

        @staticmethod
        def virtual_memory():
            m = type('M', (), {'percent': 10.0})()
            return m

    import sys
    sys.modules['psutil'] = _FakePsutil

    try:
        cfg.set_scheduler_cpu_elevated_threshold(90.0)  # 60% is well under this
        assert resource_scheduler.get_pressure_level() == 'normal'

        cfg.set_scheduler_cpu_elevated_threshold(50.0)  # now 60% exceeds it
        assert resource_scheduler.get_pressure_level() == 'elevated'
    finally:
        del sys.modules['psutil']


# ── Router endpoints ─────────────────────────────────────────────────────────


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


@pytest.mark.smoke
def test_pipeline_settings_endpoint_roundtrip(client):
    r = client.get('/api/system/pipeline-settings')
    assert r.status_code == 200
    assert r.json()['requires_restart'] is False

    r2 = client.post('/api/system/pipeline-settings', json={'object_detector_enabled': True})
    assert r2.status_code == 200
    assert r2.json()['object_detector_enabled'] is True

    r3 = client.get('/api/system/pipeline-settings')
    assert r3.json()['object_detector_enabled'] is True


@pytest.mark.smoke
def test_sampling_settings_endpoint_roundtrip(client):
    r = client.post('/api/system/sampling-settings', json={'reid_interval': 4.0})
    assert r.status_code == 200
    assert r.json()['reid_interval'] == pytest.approx(4.0)


@pytest.mark.smoke
def test_intelligence_settings_endpoint_reports_restart_flags_correctly(client):
    r = client.get('/api/system/intelligence-settings')
    body = r.json()
    assert body['handoff_min_confidence']['requires_restart'] is False
    assert body['contact_min_event_seconds']['requires_restart'] is True
    assert body['factory_state_min_segment_seconds']['requires_restart'] is True

    r2 = client.post('/api/system/intelligence-settings', json={'handoff_min_confidence': 0.9})
    assert r2.json()['handoff_min_confidence']['value'] == pytest.approx(0.9)


@pytest.mark.smoke
def test_scheduler_settings_endpoint_roundtrip(client):
    r = client.post('/api/system/scheduler-settings', json={'gpu_elevated_threshold': 0.6})
    assert r.status_code == 200
    assert r.json()['gpu_elevated_threshold'] == pytest.approx(0.6)
    assert r.json()['requires_restart'] is False
