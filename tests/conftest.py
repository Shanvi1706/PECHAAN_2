import sys

import pytest


@pytest.fixture(autouse=True)
def _mediapipe_toggles_default_off(monkeypatch):
    """The MediaPipe Hand/Holistic stages fall back to the global Settings
    toggles, persisted in instance/runtime_config.json. Give each test its
    own in-memory toggle state starting at the shipped default (off), so a
    developer's live settings can't change other tests' expected outputs.

    Deliberately does NOT touch config._runtime: other fixtures snapshot
    that dict and _save_runtime() it on teardown, which would persist a
    test value over the developer's real settings."""
    from backend import config as cfg

    state = {'hand': False, 'holistic': False}
    fns = {
        'get_mp_hand_enabled': lambda: state['hand'],
        'set_mp_hand_enabled': lambda v: state.__setitem__('hand', bool(v)),
        'get_mp_holistic_enabled': lambda: state['holistic'],
        'set_mp_holistic_enabled': lambda v: state.__setitem__('holistic', bool(v)),
    }
    # backend.config itself (function-local `from ..config import ...`
    # resolves here at call time) plus modules that imported the names.
    for mod_name in ('backend.config', 'backend.routers.system', 'backend.services.camera_service'):
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        for name, fn in fns.items():
            if hasattr(mod, name):
                monkeypatch.setattr(mod, name, fn)
