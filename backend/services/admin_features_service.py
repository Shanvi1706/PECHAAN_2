"""
Admin feature flags — which admin pages the superadmin (cyberjoar) has enabled
for the plain `admin` role.

Persisted to ``instance/admin_features.json`` so the choice survives restarts and
applies to every admin session. Mirrors the JSON-file pattern used by
``retention_service`` / ``runtime_service``.

Each flag maps a sidebar page id to a bool. A page is shown to admins only when
its flag is True. Superadmin always sees everything (gating is applied in the
frontend). Default: all pages enabled.
"""

import json

from ..config import INSTANCE_DIR, logger

FEATURES_FILE = INSTANCE_DIR / 'admin_features.json'

# Sidebar page ids that can be toggled for the `admin` role.
PAGES = ['persons', 'archived', 'report', 'premises', 'cameras', 'analyze', 'checkinout', 'vehicle-intel']

# These three aren't used in real deployments (per the user's own call) — they
# default OFF for admins, unlike every other page here (which defaults True).
# Still toggleable either way from Settings, and superadmin always sees them
# regardless of this flag (gating is applied in the frontend).
_DEFAULT_OFF = {'analyze', 'checkinout', 'vehicle-intel'}


def _defaults() -> dict:
    return {p: (p not in _DEFAULT_OFF) for p in PAGES}


def load_features() -> dict:
    """Return {page_id: bool} for all known PAGES, defaulting missing/unknown to True."""
    flags = _defaults()
    try:
        if FEATURES_FILE.exists():
            data = json.loads(FEATURES_FILE.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                for p in PAGES:
                    if p in data:
                        flags[p] = bool(data[p])
    except Exception as exc:
        logger.warning(f'admin-features: bad file, using defaults ({exc})')
    return flags


def save_features(patch: dict) -> dict:
    """Merge a partial patch (e.g. {"premises": False}) over the current flags and
    persist. Unknown keys are ignored. Returns the full flag map."""
    flags = load_features()
    if isinstance(patch, dict):
        for p in PAGES:
            if p in patch:
                flags[p] = bool(patch[p])
    try:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        FEATURES_FILE.write_text(json.dumps(flags, indent=2), encoding='utf-8')
    except Exception as exc:
        logger.error(f'admin-features: failed to save ({exc})')
    return flags
