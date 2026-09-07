"""
Universal "is this person working?" verdict — posture + movement only, no job roles.

Shared by BOTH the offline video-analysis pipeline and the live camera pipeline so
the two engines agree on what "working" means.

Rules:
  - LYING                     -> NOT WORKING, always.
  - WALKING / BENDING         -> WORKING (moving around / active-task posture).
  - SITTING / STANDING / UNKNOWN:
        any body or limb movement above a low threshold  -> WORKING
        otherwise, once still for `still_grace_seconds`   -> NOT WORKING
        (inside the grace window we keep the last verdict to avoid flapping)
"""

LYING = "LYING"
WALKING = "WALKING"
BENDING = "BENDING"
SITTING = "SITTING"
STANDING = "STANDING"

WORKING = "working"
NOT_WORKING = "not_working"

# Defaults (overridable per call from config)
WORK_BODY_SPEED_MIN = 0.04    # body-heights / second — "a little movement" counts
WORK_LIMB_MIN       = 0.06    # torso-lengths / second
STILL_GRACE_SECONDS = 15.0    # how long a still sitter/stander stays "working"

# References for the 0..1 movement score shown in the UI
_BODY_REF = 0.25
_LIMB_REF = 0.55


def movement_score(body_speed: float, limb_activity: float) -> float:
    """0..1 — how much this person is moving right now (max of body / limb)."""
    b = min(1.0, max(0.0, body_speed / _BODY_REF))
    l = min(1.0, max(0.0, limb_activity / _LIMB_REF))
    return round(max(b, l), 3)


def verdict(
    posture: str,
    move_score: float,
    seconds_since_movement: float,
    *,
    move_min: float = 0.14,
    still_grace_seconds: float = STILL_GRACE_SECONDS,
) -> tuple[str, str]:
    """Score-based verdict (0..1 movement). Used by the live pipeline."""
    p = (posture or "").upper()
    if p == LYING:
        return NOT_WORKING, "lying down"
    if p in (WALKING, BENDING):
        return WORKING, p.lower()
    if move_score >= move_min:
        return WORKING, "movement"
    if seconds_since_movement >= still_grace_seconds:
        return NOT_WORKING, f"still {int(seconds_since_movement)}s"
    return WORKING, "recent movement"


def work_verdict(
    posture: str,
    body_speed: float,
    limb_activity: float,
    seconds_since_movement: float,
    *,
    body_speed_min: float = WORK_BODY_SPEED_MIN,
    limb_min: float = WORK_LIMB_MIN,
    still_grace_seconds: float = STILL_GRACE_SECONDS,
) -> tuple[str, str]:
    """Raw-feature verdict (analyze units). Used by the offline state machine."""
    p = (posture or "").upper()
    if p == LYING:
        return NOT_WORKING, "lying down"
    if p in (WALKING, BENDING):
        return WORKING, p.lower()
    if body_speed > body_speed_min or limb_activity > limb_min:
        return WORKING, "movement"
    if seconds_since_movement >= still_grace_seconds:
        return NOT_WORKING, f"still {int(seconds_since_movement)}s"
    return WORKING, "recent movement"
