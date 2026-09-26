"""
Phase F tests — backend/services/daily_review_report.py: the redesigned
Daily Work Review PDF's chart rendering, summary sentence builder, and
full PDF assembly.
"""
import datetime
import io

import pytest
from PIL import Image as PILImage

from backend.services.daily_review_report import (
    render_state_bar_chart_png,
    render_gantt_timeline_png,
    build_daily_review_summary,
    build_daily_review_pdf,
    _NO_VERDICT_LANGUAGE,
)

ZERO_TOTALS = {
    "working_seconds": 0, "not_working_seconds": 0, "smoking_seconds": 0,
    "phone_seconds": 0, "missing_seconds": 0, "manual_override_seconds": 0,
    "working_pct": 0.0,
}


def _totals(**overrides):
    t = dict(ZERO_TOTALS)
    t.update(overrides)
    return t


def _seg(start_h, start_m, end_h, end_m, verdict, source="auto", note="", day=1):
    base = datetime.datetime(2026, 9, day)
    return {
        "start": base.replace(hour=start_h, minute=start_m),
        "end": base.replace(hour=end_h, minute=end_m),
        "verdict": verdict, "source": source, "note": note,
    }


def test_bar_chart_renders_valid_png_with_real_totals():
    totals = _totals(working_seconds=3600, not_working_seconds=1200, smoking_seconds=300,
                     phone_seconds=180, missing_seconds=60, working_pct=75.0)
    png = render_state_bar_chart_png(totals)
    assert png
    img = PILImage.open(io.BytesIO(png))
    assert img.format == "PNG"
    assert img.width > 0 and img.height > 0


def test_bar_chart_does_not_crash_on_all_zero_day():
    png = render_state_bar_chart_png(ZERO_TOTALS)
    img = PILImage.open(io.BytesIO(png))
    assert img.format == "PNG"


def test_gantt_timeline_renders_valid_png():
    day_start = datetime.datetime(2026, 9, 1, 0, 0)
    day_end = datetime.datetime(2026, 9, 2, 0, 0)
    segments = [
        _seg(9, 0, 12, 0, "working"),
        _seg(12, 0, 12, 30, "not_working"),
        _seg(12, 30, 12, 45, "smoking"),
        _seg(12, 45, 17, 0, "working"),
        _seg(17, 0, 17, 5, "phone"),
        _seg(0, 0, 9, 0, "missing"),
    ]
    png = render_gantt_timeline_png(segments, day_start, day_end)
    img = PILImage.open(io.BytesIO(png))
    assert img.format == "PNG"


def test_gantt_timeline_does_not_crash_with_no_segments():
    day_start = datetime.datetime(2026, 9, 1, 0, 0)
    day_end = datetime.datetime(2026, 9, 2, 0, 0)
    png = render_gantt_timeline_png([], day_start, day_end)
    img = PILImage.open(io.BytesIO(png))
    assert img.format == "PNG"


def test_gantt_timeline_does_not_crash_with_degenerate_day_bounds():
    same = datetime.datetime(2026, 9, 1, 0, 0)
    png = render_gantt_timeline_png([], same, same)
    img = PILImage.open(io.BytesIO(png))
    assert img.format == "PNG"


@pytest.mark.parametrize("pct,expected_fragment", [
    (95.0, "Consistently met working-time expectations"),
    (65.0, "Working time was moderate"),
    (20.0, "below expected levels"),
])
def test_summary_status_line_matches_working_pct_band(pct, expected_fragment):
    totals = _totals(working_seconds=int(3600 * pct / 100), not_working_seconds=int(3600 * (100 - pct) / 100),
                     working_pct=pct)
    summary = build_daily_review_summary(totals, [])
    assert expected_fragment in summary


def test_summary_reports_no_flags_when_no_smoking_or_phone():
    totals = _totals(working_seconds=3600, not_working_seconds=1200, working_pct=75.0)
    summary = build_daily_review_summary(totals, [_seg(9, 0, 10, 0, "working")])
    assert "No flags." in summary


def test_summary_counts_contiguous_episodes_not_raw_segments():
    totals = _totals(working_seconds=3000, not_working_seconds=600, smoking_seconds=600, working_pct=83.3)
    segments = [
        _seg(9, 0, 9, 10, "smoking"),
        _seg(9, 10, 9, 20, "smoking"),  # same episode as above (contiguous)
        _seg(9, 20, 12, 0, "working"),
        _seg(12, 0, 12, 10, "smoking"),  # second, separate episode
    ]
    summary = build_daily_review_summary(totals, segments)
    assert "2 smoking episodes" in summary


def test_summary_mentions_missing_time_when_significant():
    totals = _totals(working_seconds=3600, not_working_seconds=0, missing_seconds=600, working_pct=100.0)
    summary = build_daily_review_summary(totals, [])
    assert "Missing from camera view" in summary


def test_summary_omits_missing_line_for_trivial_gaps():
    totals = _totals(working_seconds=3600, not_working_seconds=0, missing_seconds=30, working_pct=100.0)
    summary = build_daily_review_summary(totals, [])
    assert "Missing from camera view" not in summary


def test_summary_flags_notable_drop_in_second_half():
    # First half (09:00-12:00) all working, second half (12:00-15:00) all not-working.
    segments = [_seg(9, 0, 12, 0, "working"), _seg(12, 0, 15, 0, "not_working")]
    totals = _totals(working_seconds=3 * 3600, not_working_seconds=3 * 3600, working_pct=50.0)
    summary = build_daily_review_summary(totals, segments)
    assert "dropped noticeably" in summary


def test_summary_silent_on_flat_working_pattern():
    # Working% is identical in both halves -> no notable-pattern sentence forced.
    segments = [
        _seg(9, 0, 10, 30, "working"), _seg(10, 30, 12, 0, "not_working"),
        _seg(12, 0, 13, 30, "working"), _seg(13, 30, 15, 0, "not_working"),
    ]
    totals = _totals(working_seconds=3 * 3600, not_working_seconds=3 * 3600, working_pct=50.0)
    summary = build_daily_review_summary(totals, segments)
    assert "noticeably" not in summary


@pytest.mark.parametrize("pct", [95.0, 65.0, 20.0])
def test_summary_never_contains_employment_action_language(pct):
    totals = _totals(working_seconds=int(3600 * pct / 100), not_working_seconds=int(3600 * (100 - pct) / 100),
                     smoking_seconds=300, phone_seconds=120, working_pct=pct)
    segments = [_seg(9, 0, 9, 5, "smoking"), _seg(9, 5, 9, 8, "phone")]
    summary = build_daily_review_summary(totals, segments).lower()
    for banned in _NO_VERDICT_LANGUAGE:
        assert banned not in summary


def test_build_daily_review_pdf_produces_nontrivial_pdf_bytes():
    day_start = datetime.datetime(2026, 9, 1, 0, 0)
    day_end = datetime.datetime(2026, 9, 2, 0, 0)
    segments = [
        _seg(9, 0, 12, 0, "working"),
        _seg(12, 0, 12, 30, "not_working", note="lunch"),
        _seg(12, 30, 17, 0, "working"),
        _seg(0, 0, 9, 0, "missing"),
    ]
    totals = _totals(working_seconds=9 * 3600, not_working_seconds=1800, missing_seconds=9 * 3600,
                     working_pct=94.7)
    person_info = {"id": 1, "name": "Test Worker", "pehchaan_id": "PID-001"}
    pdf_bytes = build_daily_review_pdf(person_info, "2026-09-01", totals, segments, day_start, day_end)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2000
