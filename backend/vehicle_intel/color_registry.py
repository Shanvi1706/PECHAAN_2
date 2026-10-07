"""
TrackStyleRegistry — the "same car keeps the same box color (and the same
dummy plate label) for the whole video" requirement, pulled out as its own
tiny module so it's directly unit-testable without a real video or model.

One instance is created per analysis job (see pipeline.py) and discarded
once that job finishes — it is not a cross-job cache.
"""
import random
import string
from typing import Dict, Tuple

# A curated palette (BGR, for cv2.rectangle/putText) of visually distinct
# colors — not a raw hash of track_id, which tends to produce muddy/
# similar-looking colors when only 3-4 are on screen at once. Cycles via
# modulo once more tracks appear than palette entries, which is an
# acceptable, documented limit for this MVP (busy footage with >16
# simultaneous vehicles would start repeating colors).
PALETTE_BGR = [
    (60, 180, 255),   # orange
    (80, 200, 60),    # green
    (235, 120, 60),   # blue
    (60, 60, 235),    # red
    (220, 80, 220),   # magenta
    (60, 220, 220),   # yellow
    (200, 160, 60),   # steel blue
    (140, 90, 230),   # pink-red
    (60, 180, 75),    # teal-green
    (210, 210, 60),   # cyan-ish
    (90, 60, 160),    # maroon
    (60, 150, 255),   # amber
    (180, 220, 60),   # spring green
    (255, 140, 60),   # azure
    (120, 60, 200),   # violet
    (60, 230, 160),   # mint
]


def _random_dummy_plate() -> str:
    """Looks plausibly plate-shaped at a glance; not generated from, or
    intended to resemble, any real plate — purely a cosmetic placeholder
    until real plate detection + OCR is built (see the plan's roadmap)."""
    letters = "".join(random.choices(string.ascii_uppercase, k=2))
    digits1 = "".join(random.choices(string.digits, k=2))
    digits2 = "".join(random.choices(string.digits, k=4))
    return f"{letters}{digits1} {digits2}"


class TrackStyleRegistry:
    """get(track_id) -> (color_bgr, dummy_plate_text), assigned once on
    first sight of a track_id and cached for the lifetime of this
    instance (i.e. for the whole job)."""

    def __init__(self):
        self._by_track: Dict[int, Tuple[Tuple[int, int, int], str]] = {}
        self._next_color_idx = 0

    def get(self, track_id: int) -> Tuple[Tuple[int, int, int], str]:
        existing = self._by_track.get(track_id)
        if existing is not None:
            return existing
        color = PALETTE_BGR[self._next_color_idx % len(PALETTE_BGR)]
        self._next_color_idx += 1
        style = (color, _random_dummy_plate())
        self._by_track[track_id] = style
        return style

    def seen_track_ids(self):
        return list(self._by_track.keys())
