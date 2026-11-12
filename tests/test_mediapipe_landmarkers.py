"""
MediaPipe Hand / Holistic Landmarker integration tests.

Covers: model catalog entries, Settings toggles (config + API), adapter
availability checks, real inference on a blank frame (skipped when the
.task files or mediapipe aren't present), drawing helpers, and the offline
pipeline's stage gating (per-job override > YAML > global Settings toggle).
"""
from pathlib import Path

import numpy as np
import pytest

from backend import config as cfg
from backend.services.adapters import mediapipe_landmarkers as mpl


@pytest.fixture(autouse=True)
def _isolate_runtime_config():
    original = dict(cfg._runtime)
    existed_before = cfg._RUNTIME_CONFIG_PATH.exists()
    cfg._runtime = {}
    yield
    cfg._runtime = original
    if existed_before:
        cfg._save_runtime()
    else:
        cfg._RUNTIME_CONFIG_PATH.unlink(missing_ok=True)


def test_catalog_lists_both_mediapipe_models():
    from backend.services import model_catalog
    by_id = {m['id']: m for m in model_catalog.list_models()}
    for mid, fname in (('mp-hand-landmarker', 'hand_landmarker.task'),
                       ('mp-holistic-landmarker', 'holistic_landmarker.task')):
        assert by_id[mid]['category'] == 'mediapipe'
        entry = model_catalog._BY_ID[mid]
        assert entry['source'] == 'url' and entry['url'].startswith('https://storage.googleapis.com/mediapipe-models/')
        assert Path(entry['dest']).name == fname
        assert Path(entry['dest']).is_absolute()


def test_toggles_default_off_and_roundtrip():
    assert cfg.get_mp_hand_enabled() is False
    assert cfg.get_mp_holistic_enabled() is False
    cfg.set_mp_hand_enabled(True)
    cfg.set_mp_holistic_enabled(True)
    assert cfg.get_mp_hand_enabled() is True
    assert cfg.get_mp_holistic_enabled() is True


def test_pipeline_settings_endpoint_exposes_mediapipe_toggles():
    from fastapi.testclient import TestClient
    from backend.main import app
    client = TestClient(app)
    r = client.get('/api/system/pipeline-settings').json()
    assert r['mp_hand_enabled'] is False and r['mp_holistic_enabled'] is False
    assert 'mp_hand_available' in r and 'mp_holistic_available' in r
    r2 = client.post('/api/system/pipeline-settings', json={'mp_hand_enabled': True}).json()
    assert r2['mp_hand_enabled'] is True and r2['mp_holistic_enabled'] is False
    assert cfg.get_mp_hand_enabled() is True


def test_availability_false_when_model_file_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, 'MP_HAND_LANDMARKER_PATH', str(tmp_path / 'nope.task'))
    monkeypatch.setattr(cfg, 'MP_HOLISTIC_LANDMARKER_PATH', str(tmp_path / 'nope2.task'))
    assert mpl.hand_available() is False
    assert mpl.holistic_available() is False


def test_draw_helpers_draw_without_crashing():
    frame = np.zeros((200, 200, 3), np.uint8)
    pts = [[50 + i * 3, 50 + i * 4, 0.0] for i in range(21)]
    mpl.draw_hands(frame, [{'handedness': 'Left', 'score': 0.9, 'landmarks': pts, 'bbox': [0, 0, 1, 1]}])
    assert frame.any()
    frame2 = np.zeros((200, 200, 3), np.uint8)
    mpl.draw_holistic(frame2, {'present': True, 'pose': [], 'face': [], 'left_hand': pts, 'right_hand': []})
    assert frame2.any()
    mpl.draw_holistic(frame2, None)  # no-op


@pytest.mark.slow
@pytest.mark.skipif(not mpl.hand_available(), reason='hand_landmarker.task or mediapipe missing')
def test_hand_landmarker_inference_on_blank_frame():
    adapter = mpl.HandLandmarkerAdapter.get()
    assert adapter.device in ('gpu', 'cpu')
    assert adapter.detect(np.zeros((240, 320, 3), np.uint8)) == []


@pytest.mark.slow
@pytest.mark.skipif(not mpl.holistic_available(), reason='holistic_landmarker.task or mediapipe missing')
def test_holistic_landmarker_inference_on_blank_frame():
    adapter = mpl.HolisticLandmarkerAdapter.get()
    res = adapter.detect(np.zeros((240, 320, 3), np.uint8))
    assert res['present'] is False and res['left_hand'] == []
    assert mpl.summarize_holistic(res) == {'present': False, 'pose': False, 'face': False,
                                           'left_hand': False, 'right_hand': False, 'bbox': None}


def _bare_pipeline(enabled_stages, mp_hand_enabled=None):
    """A VideoAnalysisPipeline without running __init__ (avoids loading the
    pose model) — just enough state for the MediaPipe stage gating."""
    from backend.video_analysis.pipeline import VideoAnalysisPipeline
    from backend.video_analysis.config import VideoAnalysisConfig
    p = VideoAnalysisPipeline.__new__(VideoAnalysisPipeline)
    p.config = VideoAnalysisConfig()
    p.config.mp_hand.enabled = mp_hand_enabled
    p.enabled_stages = enabled_stages
    return p


def test_offline_stage_follows_global_toggle_by_default():
    p = _bare_pipeline({})
    assert p._mp_stage_on('mp_hand', p.config.mp_hand.enabled) is False
    cfg.set_mp_hand_enabled(True)
    assert p._mp_stage_on('mp_hand', p.config.mp_hand.enabled) is True


def test_offline_stage_per_job_override_wins():
    cfg.set_mp_hand_enabled(True)
    p = _bare_pipeline({'mp_hand': False})
    assert p._mp_stage_on('mp_hand', p.config.mp_hand.enabled) is False
    p2 = _bare_pipeline({}, mp_hand_enabled=False)  # YAML explicitly off
    assert p2._mp_stage_on('mp_hand', p2.config.mp_hand.enabled) is False
