"""
Tests for services/model_catalog.py — Settings → Models on-demand downloads.

Mirrors test_level16_settings.py's isolation style: the module-level
_state dict is cleared/restored around every test (same shape as that
file's _isolate_runtime_config fixture for backend.config._runtime), and
every test that touches disk redirects one real catalog entry's `dest` to
a pytest tmp_path instead of the real models/ directory. No test performs
a real network download — the two network-calling functions
(_download_ultralytics/_download_url) are monkeypatched out.
"""
import pytest

from backend.services import model_catalog


@pytest.fixture(autouse=True)
def _isolate_state():
    original = dict(model_catalog._state)
    model_catalog._state = {}
    yield
    model_catalog._state = original


@pytest.fixture
def tmp_model(tmp_path, monkeypatch):
    """Redirect one real catalog entry's dest to a temp file. _BY_ID and
    _CATALOG share the same dict objects (_BY_ID = {m['id']: m for m in
    _CATALOG}), so patching via _BY_ID is also visible to list_models(),
    which iterates _CATALOG."""
    model_id = 'vehicle-yolo11n'
    dest = tmp_path / 'yolo11n.pt'
    monkeypatch.setitem(model_catalog._BY_ID[model_id], 'dest', dest)
    return model_id, dest


# ── list_models() ────────────────────────────────────────────────────────────

def test_list_models_shape():
    out = model_catalog.list_models()
    ids = {m['id'] for m in out}
    assert ids == {
        'pose-yolov8n', 'pose-yolov8m', 'object-yolov8n',
        'object-yolov8s-world', 'object-yoloe-11s-seg',
        'vehicle-yolo11n', 'reid-osnet',
        'mp-hand-landmarker', 'mp-holistic-landmarker',
    }
    for m in out:
        for key in ('id', 'category', 'label', 'description', 'approx_size_mb',
                     'size_mb', 'present', 'progress_known', 'status', 'progress', 'error'):
            assert key in m
        assert m['status'] in ('idle', 'downloading', 'done', 'error')


def test_list_models_present_reflects_disk(tmp_model):
    model_id, dest = tmp_model
    before = next(m for m in model_catalog.list_models() if m['id'] == model_id)
    assert before['present'] is False
    assert before['size_mb'] is None

    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 2 * 1024 * 1024  # list_models() rounds size_mb to 1 decimal — use a size that's meaningful at that precision
    dest.write_bytes(b'x' * size)

    after = next(m for m in model_catalog.list_models() if m['id'] == model_id)
    assert after['present'] is True
    assert after['size_mb'] == pytest.approx(size / (1024 * 1024), abs=0.05)


# ── start_download() ─────────────────────────────────────────────────────────

def test_start_download_unknown_id_raises():
    with pytest.raises(KeyError):
        model_catalog.start_download('not-a-real-model')


def test_start_download_rejects_concurrent_call(tmp_model):
    model_id, _ = tmp_model
    model_catalog._set_state(model_id, status='downloading', progress=42, error=None)
    result = model_catalog.start_download(model_id)
    # No new download was started — the already-in-progress state comes back unchanged.
    assert result['status'] == 'downloading'
    assert result['progress'] == 42


# ── _run_download() — the synchronous worker, called directly to avoid
#    exercising real background threads / real network calls in a test ────────

def test_run_download_url_success(tmp_model, monkeypatch):
    model_id, dest = tmp_model
    monkeypatch.setitem(model_catalog._BY_ID[model_id], 'source', 'url')
    monkeypatch.setitem(model_catalog._BY_ID[model_id], 'url', 'https://example.invalid/fake.pt')

    def fake_download_url(url, d, mid):
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes(b'fake-weights')
    monkeypatch.setattr(model_catalog, '_download_url', fake_download_url)

    model_catalog._run_download(model_id)

    state = model_catalog._get_state(model_id)
    assert state['status'] == 'done'
    assert state['progress'] == 100
    assert state['error'] is None
    assert dest.is_file()


def test_run_download_failure_sets_error_state(tmp_model, monkeypatch):
    model_id, dest = tmp_model

    def fake_download_ultralytics(filename, d, mid):
        raise RuntimeError('network unreachable')
    monkeypatch.setattr(model_catalog, '_download_ultralytics', fake_download_ultralytics)

    model_catalog._run_download(model_id)

    state = model_catalog._get_state(model_id)
    assert state['status'] == 'error'
    assert 'network unreachable' in state['error']
    assert not dest.exists()


# ── delete_model() ───────────────────────────────────────────────────────────

def test_delete_model_removes_file(tmp_model):
    model_id, dest = tmp_model
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b'weights')
    assert dest.is_file()

    model_catalog.delete_model(model_id)

    assert not dest.exists()
    assert model_catalog._get_state(model_id)['status'] == 'idle'


def test_delete_model_unknown_id_raises():
    with pytest.raises(KeyError):
        model_catalog.delete_model('not-a-real-model')


def test_delete_model_rejects_while_downloading(tmp_model):
    model_id, dest = tmp_model
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b'weights')
    model_catalog._set_state(model_id, status='downloading', progress=10, error=None)

    with pytest.raises(RuntimeError):
        model_catalog.delete_model(model_id)
    assert dest.is_file()   # untouched


# ── Router endpoints ─────────────────────────────────────────────────────────

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


@pytest.mark.smoke
def test_models_list_endpoint(client):
    r = client.get('/api/system/models')
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list) and len(body) == 9


def test_download_endpoint_unknown_id_404s(client):
    r = client.post('/api/system/models/not-a-real-model/download')
    assert r.status_code == 404


def test_delete_endpoint_unknown_id_404s(client):
    r = client.delete('/api/system/models/not-a-real-model')
    assert r.status_code == 404
