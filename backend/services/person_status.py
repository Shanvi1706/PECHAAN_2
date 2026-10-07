"""
Registration completion status for a Person — single source of truth so every
report (interactive exports, retention/purge archives) agrees on what counts
as 'complete' vs 'pending_details' vs 'pending_face'.
"""

from ..models import Person


def person_number(p: Person):
    """The unique number for this person, by type."""
    ptype = (p.person_type or '').lower()
    if ptype == 'civilian':
        return (p.personal_number or '').strip() or None
    if ptype == 'vip':
        return (p.vip_number or '').strip() or None
    if ptype == 'suspect':
        return (p.suspect_number or '').strip() or None
    return (p.regimental_number or '').strip() or None


def has_required_details(p: Person) -> bool:
    """A person registered through the current (factory Role) Register form
    only ever supplies Name + an optional Role — there is no further "missing
    details" state to gate on, so such records are complete as soon as they
    have a face photo (see registration_status below).

    Older records registered under the retired military/VIP/suspect taxonomy
    (identified by still having one of those legacy fields set) keep the
    original per-type validation so their existing status doesn't change."""
    ptype = (p.person_type or '').lower()
    is_legacy = bool(
        p.personnel_class or p.category or p.rank or p.arm_service or p.unit
        or p.vip_category or p.threat_level or p.suspect_reason
    )
    if not is_legacy:
        return True

    # Interns have no unique-number field at all — their PEHCHAAN ID is
    # derived from Group/Branch instead, so don't gate their completeness on
    # a number that's never collected.
    is_intern = ptype == 'civilian' and (p.personnel_class or '') == 'Intern'
    if not is_intern and person_number(p) is None:
        return False
    if ptype == 'civilian':
        if not p.personnel_class:
            return False
        # Group (HQ/WM/PM) only exists as a concept for NIP/IP source data —
        # Apprentice/Outsourcing/Intern rosters never carry it, so it's an
        # optional field for them and must not gate completeness (or trigger
        # the red "Not entered yet" report marker just for being blank).
        if p.personnel_class in ('IP', 'NIP') and not p.group_hq:
            return False
        if p.personnel_class in ('IP', 'Apprentice', 'Outsourcing'):
            return bool(p.trade)
        if p.personnel_class == 'NIP':
            return bool(p.category and p.appointment)
        if p.personnel_class == 'Intern':
            return bool(p.branch and p.college)
        return False
    if ptype == 'vip':
        return bool(p.vip_category)
    if ptype == 'suspect':
        return bool(p.threat_level and p.suspect_reason)
    return bool(p.category and p.rank and p.arm_service and p.unit and p.appointment)


def registration_status(p: Person, emb_count: int) -> str:
    """Derive completion state: no photo yet, missing Register details for
    this person_type, or fully complete."""
    if emb_count == 0:
        return 'pending_face'
    if not has_required_details(p):
        return 'pending_details'
    return 'complete'
