"""
PEHCHAAN ID generation.

Each registered person gets a unique, human-readable role-path identifier that
is searchable by any segment:

  Employee:  PEH/PROD/UNIT-1/MGR/0042    (dept / unit-slug / grade-code / id)
  Worker:    PEH/HQ/NIP/EE-MECH/0007     (group / class-code / trade-slug / id)
  Visitor:   PEH/VIS/VENDOR/0011         (VIS / visitor-category-slug / id)
  Restricted: PEH/RST/HIGH/0013          (RST / alert-level-slug / id)

The trailing segment is the zero-padded ``Person.id`` so the whole ID is always
unique even if two people share the same role path. The ID is regenerated when a
path segment changes (transfer / edit) — the sequence segment never changes
because it is bound to the immutable primary key.
"""

import re

_CATEGORY_CODE = {
    # Legacy grades (older records keep their stored values)
    'officer': 'OFFR',
    'jco':     'JCO',
    'or':      'OR',
    # Worker-oriented grades (current presets)
    'manager':    'MGR',
    'supervisor': 'SUP',
    'operator':   'OPR',
}
_CLASS_CODE = {
    'nip':         'NIP',
    'ip':          'IP',
    'apprentice':  'APPR',
    'outsourcing': 'OUT',
    'intern':      'INT',
}

PREFIX = 'PEH'


def slug(value, max_len: int = 16) -> str:
    """Uppercase, replace non-alphanumerics with '-', collapse/trim, cap length."""
    if not value:
        return 'NA'
    s = re.sub(r'[^A-Za-z0-9]+', '-', str(value).strip().upper())
    s = re.sub(r'-+', '-', s).strip('-')
    if len(s) > max_len:
        s = s[:max_len].rstrip('-')
    return s or 'NA'


def _category_code(category) -> str:
    return _CATEGORY_CODE.get(str(category or '').strip().lower(), 'GEN')


def _class_code(personnel_class) -> str:
    return _CLASS_CODE.get(str(personnel_class or '').strip().lower(), 'GEN')


def build_pehchaan_id(person) -> str:
    """Build the PEHCHAAN ID for a persisted ``Person`` (needs ``person.id``).

    Honours an explicit override stored on the person if one is ever set via a
    future ``pehchaan_id_override`` attribute; otherwise derives it from the
    role path according to the personnel type.
    """
    override = getattr(person, 'pehchaan_id_override', None)
    if override:
        return str(override)

    seq = f'{int(person.id):04d}'
    ptype = str(getattr(person, 'person_type', '') or '').strip().lower()

    # Factory role (Register's current, simplified field) takes priority over
    # every legacy branch below — new registrations only ever set this, never
    # group_hq/personnel_class/trade/category/arm_service/etc, so without this
    # check every new person's ID would fall through to one of those branches
    # with every slugged segment empty (e.g. "PEH/NA/GEN/NA/0042").
    role = getattr(person, 'role', None)
    if role:
        return '/'.join([PREFIX, slug(role), seq])

    if ptype == 'vip':
        return '/'.join([PREFIX, 'VIS', slug(person.vip_category), seq])

    if ptype == 'suspect':
        return '/'.join([PREFIX, 'RST', slug(person.threat_level), seq])

    if ptype == 'civilian':
        # Industrial Personnel are slugged by Trade; Non-Industrial Personnel
        # have no Trade, so fall back to Designation (stored in `appointment`).
        # Interns have neither — they're slugged by Branch (its own column,
        # not reused from `trade` — see backend/main.py _PROPER_FIELDS).
        if str(person.personnel_class or '').strip().lower() == 'intern':
            defining_attr = person.branch
        else:
            defining_attr = person.trade or person.appointment
        return '/'.join([
            PREFIX,
            slug(person.group_hq),
            _class_code(person.personnel_class),
            slug(defining_attr),
            seq,
        ])

    # Default to the military layout for military / legacy records.
    return '/'.join([
        PREFIX,
        slug(person.arm_service),
        slug(person.unit),
        _category_code(person.category),
        seq,
    ])
