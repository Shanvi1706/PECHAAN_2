"""
Attendance settings persistence.

All tunables that should be adjustable from the Superadmin UI are stored
in ``instance/attendance_settings.json`` so they survive a backend restart.

Example file content::

    {
        "general": {
            "break_gap_min": 12,
            "transit_buffer_min": 30,
            "presence_timeout_min": 5,
            "grace_min": 15,
            "tz_offset_min": 330
        },
        "civilians": {
            "shift_start": "09:00",
            "grace_min": 15,
            "late_window_min": 15,
            "deduction_amount": 50,
            "last_entry_time": "10:00"
        },
        "military": {
            "shift_start": "09:00",
            "grace_min": 15
        }
    }
"""

import json

from ..config import INSTANCE_DIR, logger

SETTINGS_FILE = INSTANCE_DIR / 'attendance_settings.json'

_DEFAULTS = {
    'general': {
        'break_gap_min': 12,
        'transit_buffer_min': 30,
        'presence_timeout_min': 5,
        'grace_min': 15,
        'tz_offset_min': 330,
        'entry_start_time': '09:00',
        'late_cutoff_after_min': 60,
    },
    'civilians': {
        'shift_start': '09:00',
        'grace_min': 15,
        'late_window_min': 15,
        'deduction_amount': 50,
        'last_entry_time': '10:00',
    },
    'military': {
        'shift_start': '09:00',
        'grace_min': 15,
    },
    # UI-facing feature flags (read publicly by the frontend).
    'ui': {
        # When true, the Late Fee Calculator on Data Log is visible to everyone
        # (incl. logged-out public); when false, only admin/superadmin see it.
        'late_fee_calc_public': True,
    },
    # Check In / Check Out fingerprint kiosk — the only two windows in
    # which the MFS110 kiosk accepts a check-in or check-out action.
    # SuperAdmin-editable only; enforced server-side by
    # fingerprint_attendance_service.py, never trusted from the frontend.
    'fingerprint_attendance': {
        'checkin_start': '09:00',
        'checkin_end': '10:00',
        'checkout_start': '16:30',
        'checkout_end': '17:30',
    },
}


def _deep_merge(base: dict, overrides: dict) -> dict:
    """Recursively merge overrides into base, preserving base keys not in overrides."""
    result = dict(base)
    for k, v in overrides.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def load_settings() -> dict:
    """Read saved settings, returning defaults on missing/corrupt file."""
    try:
        if SETTINGS_FILE.exists():
            data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                return _deep_merge(_DEFAULTS, data)
    except Exception as exc:
        logger.warning(f'attendance settings: bad config file, using defaults ({exc})')
    return dict(_DEFAULTS)


def save_settings(settings: dict) -> dict:
    """Persist settings to instance/attendance_settings.json. Returns saved dict."""
    merged = _deep_merge(_DEFAULTS, settings)
    try:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(merged, indent=2), encoding='utf-8')
    except Exception as exc:
        logger.error(f'attendance settings: failed to save ({exc})')
    return merged


def get_setting(*keys: str, default=None):
    """Get a specific setting by key path, e.g. get_setting('civilians', 'deduction_amount')."""
    settings = load_settings()
    val = settings
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
    return val if val is not None else default
