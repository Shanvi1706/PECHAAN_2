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
def test_custom_detection_prompts_roundtrip():
    """Phase A: free-text tool naming — the runtime store itself, not
    just the endpoint that wraps it (that's covered separately below)."""
    assert cfg.get_custom_detection_prompts() == cfg.OBJECT_DETECTOR_VOCAB
    cfg.set_custom_detection_prompts(['wrench', 'pipe wrench', '  soldering iron  '])
    assert cfg.get_custom_detection_prompts() == ['wrench', 'pipe wrench', 'soldering iron']


@pytest.mark.smoke
def test_general_objects_enabled_defaults_off_and_effective_prompts_merge():
    """Phase G: get_effective_detection_prompts() is what detector.detect()
    actually gets called with — off by default (tool vocabulary only), and
    merges OBJECT_DETECTOR_GENERAL_VOCAB in, de-duplicated, once enabled.
    get_custom_detection_prompts() itself must stay untouched either way."""
    assert cfg.get_general_objects_enabled() is False
    assert cfg.get_effective_detection_prompts() == cfg.get_custom_detection_prompts()
    assert 'phone' not in cfg.get_effective_detection_prompts()
    assert 'cell phone' not in cfg.get_effective_detection_prompts()

    cfg.set_general_objects_enabled(True)
    effective = cfg.get_effective_detection_prompts()
    assert 'cell phone' in effective
    assert 'chair' in effective
    assert 'cup' in effective
    # Custom/tool prompts still present, and still untouched by the toggle.
    for tool in cfg.OBJECT_DETECTOR_VOCAB:
        assert tool in effective
    assert cfg.get_custom_detection_prompts() == cfg.OBJECT_DETECTOR_VOCAB

    # De-duplicated even if a custom prompt happens to overlap the general list.
    cfg.set_custom_detection_prompts(['wrench', 'chair'])
    effective2 = cfg.get_effective_detection_prompts()
    assert effective2.count('chair') == 1

    # Turning the toggle off removes the general-only word, but a custom
    # prompt that happens to share a name with one stays (it's a real
    # user-typed tool prompt now, not merely inherited from the general list).
    cfg.set_general_objects_enabled(False)
    assert 'chair' in cfg.get_effective_detection_prompts()
    assert 'cup' not in cfg.get_effective_detection_prompts()


@pytest.mark.smoke
def test_active_detector_backends_defaults_to_single_configured_backend():
    """Phase B: an untouched deployment must keep running exactly the one
    backend it already ran before this setting existed — no silent
    behavior change on upgrade."""
    assert cfg.get_active_detector_backends() == [cfg.get_open_vocab_detector_backend()]
    cfg.set_open_vocab_detector_backend('yoloe')
    assert cfg.get_active_detector_backends() == ['yoloe']


@pytest.mark.smoke
def test_active_detector_backends_roundtrip_validates_and_dedupes():
    cfg.set_active_detector_backends(['yolo_world', 'yoloe', 'grounding_dino'])
    assert cfg.get_active_detector_backends() == ['yolo_world', 'yoloe', 'grounding_dino']

    # Unknown backend names are dropped, not stored verbatim or raised on.
    cfg.set_active_detector_backends(['yolo_world', 'not_a_real_backend'])
    assert cfg.get_active_detector_backends() == ['yolo_world']

    # Duplicates collapse to one entry, order preserved.
    cfg.set_active_detector_backends(['yoloe', 'yolo_world', 'yoloe'])
    assert cfg.get_active_detector_backends() == ['yoloe', 'yolo_world']

    # Empty/invalid list falls back to the single-backend default, not an
    # empty active set (which would silently disable all detection).
    cfg.set_active_detector_backends([])
    assert cfg.get_active_detector_backends() == [cfg.get_open_vocab_detector_backend()]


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
def test_pipeline_settings_endpoint_custom_prompts_roundtrip_and_dedupe(client):
    """Phase A: the endpoint that lets the zone-creation UI push a
    newly-typed tool name into the global detector vocabulary at
    runtime — confirms both the round-trip through the real route AND
    the case-insensitive de-dupe (typing "Wrench" when "wrench" is
    already a preset must not create two vocabulary entries)."""
    r = client.post('/api/system/pipeline-settings', json={
        'custom_detection_prompts': ['wrench', 'Wrench', 'pipe wrench', ' screwdriver '],
    })
    assert r.status_code == 200
    assert r.json()['custom_detection_prompts'] == ['wrench', 'pipe wrench', 'screwdriver']

    r2 = client.get('/api/system/pipeline-settings')
    assert r2.json()['custom_detection_prompts'] == ['wrench', 'pipe wrench', 'screwdriver']

    # Confirms the runtime store itself changed, not just the response echo.
    assert cfg.get_custom_detection_prompts() == ['wrench', 'pipe wrench', 'screwdriver']


@pytest.mark.smoke
def test_pipeline_settings_endpoint_general_objects_toggle_roundtrip(client):
    """Phase G: the Settings 'Also Detect Common Objects' toggle, exposed
    through pipeline-settings alongside the other simple boolean toggles
    (hand_object_enabled, object_detector_enabled, ...) rather than a
    dedicated route, matching this endpoint's existing convention."""
    r = client.get('/api/system/pipeline-settings')
    assert r.status_code == 200
    assert r.json()['general_objects_enabled'] is False

    r2 = client.post('/api/system/pipeline-settings', json={'general_objects_enabled': True})
    assert r2.status_code == 200
    assert r2.json()['general_objects_enabled'] is True
    assert cfg.get_general_objects_enabled() is True

    r3 = client.get('/api/system/pipeline-settings')
    assert r3.json()['general_objects_enabled'] is True


@pytest.mark.smoke
def test_detector_backends_endpoint_roundtrip(client):
    """Phase B: the endpoint the Settings 'Detection Models' cards read
    from and toggle through. Confirms the GET shape (info + active flag
    per backend) and that a POST changes the runtime store itself, not
    just the response echo."""
    r = client.get('/api/system/detector-backends')
    assert r.status_code == 200
    body = r.json()
    assert body['requires_restart'] is False
    keys = {b['key'] for b in body['backends']}
    assert keys == {'yolo_world', 'yoloe', 'grounding_dino'}
    # Default: only the single configured backend is active.
    active_keys = {b['key'] for b in body['backends'] if b['active']}
    assert active_keys == {'yolo_world'}
    yolo_world_card = next(b for b in body['backends'] if b['key'] == 'yolo_world')
    assert yolo_world_card['license'] == 'GPL-3.0'
    assert yolo_world_card['benchmark_ms'] == 85

    r2 = client.post('/api/system/detector-backends', json={'active_backends': ['yolo_world', 'yoloe']})
    assert r2.status_code == 200
    active_keys2 = {b['key'] for b in r2.json()['backends'] if b['active']}
    assert active_keys2 == {'yolo_world', 'yoloe'}
    assert cfg.get_active_detector_backends() == ['yolo_world', 'yoloe']


@pytest.mark.smoke
def test_activating_a_detector_backend_auto_enables_master_switch(client):
    """Bug fix: a user who only ever visits 'Detection Models' (this
    endpoint) and never finds the older Pipeline-section master switch
    must not silently get zero detections. Activating any backend here
    turns that master switch on; explicitly deactivating everything does
    NOT turn it back off (it stays its own independent hard-off)."""
    cfg.set_object_detector_enabled(False)
    assert cfg.get_object_detector_enabled() is False

    r = client.post('/api/system/detector-backends', json={'active_backends': ['yoloe']})
    assert r.status_code == 200
    assert cfg.get_object_detector_enabled() is True

    # Explicitly turning the master switch back off, then clearing the
    # active-backends list, must not silently re-enable it.
    cfg.set_object_detector_enabled(False)
    r2 = client.post('/api/system/detector-backends', json={'active_backends': []})
    assert r2.status_code == 200
    assert cfg.get_object_detector_enabled() is False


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
