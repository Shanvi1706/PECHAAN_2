"""
Vehicle Intelligence MVP — TrackStyleRegistry tests. The user's core
requirement ("3-4 cars in frame, each keeps the SAME box color throughout
the video") lives entirely in this tiny module, so it's tested in
isolation here rather than only implicitly via a full video run.
"""
import pytest

from backend.vehicle_intel.color_registry import PALETTE_BGR, TrackStyleRegistry


@pytest.mark.smoke
def test_same_track_id_always_returns_the_same_color_and_plate():
    reg = TrackStyleRegistry()
    first = reg.get(7)
    for _ in range(5):
        assert reg.get(7) == first


@pytest.mark.smoke
def test_different_track_ids_get_different_colors():
    reg = TrackStyleRegistry()
    colors = [reg.get(tid)[0] for tid in (1, 2, 3, 4)]
    assert len(set(colors)) == 4


@pytest.mark.smoke
def test_different_track_ids_get_different_plate_text():
    reg = TrackStyleRegistry()
    plates = [reg.get(tid)[1] for tid in (1, 2, 3)]
    assert len(set(plates)) == 3


@pytest.mark.smoke
def test_colors_cycle_through_the_palette_in_order():
    reg = TrackStyleRegistry()
    for i, tid in enumerate(range(100, 100 + len(PALETTE_BGR) + 2)):
        color, _ = reg.get(tid)
        assert color == PALETTE_BGR[i % len(PALETTE_BGR)]


@pytest.mark.smoke
def test_seen_track_ids_reports_every_distinct_track_seen():
    reg = TrackStyleRegistry()
    reg.get(1)
    reg.get(2)
    reg.get(1)  # repeat sighting, not a new track
    assert sorted(reg.seen_track_ids()) == [1, 2]


@pytest.mark.smoke
def test_plate_text_looks_plate_shaped():
    reg = TrackStyleRegistry()
    _, plate = reg.get(1)
    letters, digits = plate.split(" ")
    assert len(letters) == 4 and letters[:2].isalpha() and letters[2:].isdigit()
    assert len(digits) == 4 and digits.isdigit()
