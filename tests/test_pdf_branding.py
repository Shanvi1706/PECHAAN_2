"""
Phase I tests — backend/services/pdf_branding.py (shared branding + date/
time formatting) and backend/services/pdf_charts.py (generalized chart
renderer), consolidated from what used to be duplicated across
export_service.py, reports.py, daily_review_report.py, and cameras.py.
"""
import datetime
import io

import pytest
from PIL import Image as PILImage

from backend.services.pdf_branding import dmy, hhmm_12h, dt_12h, generated_stamp, PDF_DARK, PDF_GOLD
from backend.services.pdf_charts import render_bar_chart_png


def test_dmy_from_iso_date_string():
    assert dmy('2026-09-25') == '25-09-2026'


def test_dmy_from_datetime_object():
    assert dmy(datetime.datetime(2026, 9, 25, 14, 30)) == '25-09-2026'


def test_dmy_passes_through_unparseable_string():
    assert dmy('not-a-date') == 'not-a-date'


def test_hhmm_12h_zero_pads_hour_no_seconds_by_default():
    assert hhmm_12h(datetime.datetime(2026, 9, 25, 18, 13, 45)) == '06:13 PM'


def test_hhmm_12h_with_seconds():
    assert hhmm_12h(datetime.datetime(2026, 9, 25, 18, 13, 45), seconds=True) == '06:13:45 PM'


def test_hhmm_12h_midnight_and_noon_edge_cases():
    assert hhmm_12h(datetime.datetime(2026, 9, 25, 0, 5)) == '12:05 AM'
    assert hhmm_12h(datetime.datetime(2026, 9, 25, 12, 5)) == '12:05 PM'


def test_dt_12h_combines_date_and_time():
    assert dt_12h(datetime.datetime(2026, 9, 25, 18, 13, 45)) == '25-09-2026 06:13 PM'
    assert dt_12h(datetime.datetime(2026, 9, 25, 18, 13, 45), seconds=True) == '25-09-2026 06:13:45 PM'


def test_generated_stamp_includes_seconds_and_label():
    stamp = generated_stamp(datetime.datetime(2026, 9, 25, 15, 30, 45))
    assert stamp == 'Generated: 25-09-2026 03:30:45 PM'


def test_generated_stamp_defaults_to_now():
    stamp = generated_stamp()
    assert stamp.startswith('Generated: ')
    assert len(stamp) > len('Generated: ')


def test_pdf_color_constants_are_hex_strings():
    for c in (PDF_DARK, PDF_GOLD):
        assert c.startswith('#') and len(c) == 7


def test_render_bar_chart_png_valid_with_real_values():
    png = render_bar_chart_png(
        ['Working', 'Not Working', 'Smoking'], [3600, 1200, 300], ['#22C55E', '#F59E0B', '#EF4444'],
    )
    img = PILImage.open(io.BytesIO(png))
    assert img.format == 'PNG'
    assert img.width > 0 and img.height > 0


def test_render_bar_chart_png_does_not_crash_on_all_zero_values():
    png = render_bar_chart_png(['A', 'B'], [0, 0], ['#000000', '#111111'])
    img = PILImage.open(io.BytesIO(png))
    assert img.format == 'PNG'
