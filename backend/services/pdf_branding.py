"""
Shared branding + date/time formatting for every PDF report in this app —
Phase I of the report-redesign track. Before this module, the same ~25-line
logo/title/gold-underline header block, the same _PDF_DARK/_PDF_LIGHT/
_PDF_MID palette, and at least five different "Generated" date/time
formats were each independently duplicated across export_service.py,
reports.py, daily_review_report.py, and cameras.py. Since Phase I already
touches every one of those call sites, this consolidates the genuinely
identical parts — the branding constants, the header layout, and the
date/time format — into one place, while leaving each report's own
table/content layout untouched (that part genuinely differs per report).

Unified convention (confirmed with the user):
- Dates: DD-MM-YYYY (4-digit year), matching the app's existing convention.
- Row-level times: zero-padded 12-hour, e.g. "06:13 PM" — no seconds.
- "Generated"/"Downloaded at" stamps specifically: same, WITH seconds,
  e.g. "06:13:45 PM" — seconds were asked for the download-time stamp,
  not every table row.
"""
import datetime
import os

from ..config import RESOURCE_DIR

# See export_service.py's original _LOGO_PATH comment: RESOURCE_DIR is the
# repo root in dev, and the read-only bundle dir once frozen — NOT a
# __file__-relative path, which breaks once this module is packaged.
LOGO_PATH = str(RESOURCE_DIR / 'frontend' / 'src' / 'assets' / 'logo.png')
PDF_DARK = '#1F2937'
PDF_LIGHT = '#F1F5F9'
PDF_MID = '#CBD5E1'
PDF_GOLD = '#D4AA50'


def dmy(value) -> str:
    """'DD-MM-YYYY' from either a 'YYYY-MM-DD' string or a date/datetime
    object — covers both shapes already used across the codebase's report
    builders. An unparseable string is returned unchanged rather than
    raising, since a couple of existing call sites pass free-form text."""
    if isinstance(value, str):
        try:
            value = datetime.datetime.strptime(value, '%Y-%m-%d')
        except ValueError:
            return value
    return value.strftime('%d-%m-%Y')


def hhmm_12h(dt: datetime.datetime, seconds: bool = False) -> str:
    """Zero-padded 12-hour time: '06:13 PM', or '06:13:45 PM' with seconds=True."""
    period = 'AM' if dt.hour < 12 else 'PM'
    hour12 = dt.hour % 12 or 12
    if seconds:
        return f'{hour12:02d}:{dt.minute:02d}:{dt.second:02d} {period}'
    return f'{hour12:02d}:{dt.minute:02d} {period}'


def dt_12h(dt: datetime.datetime, seconds: bool = False) -> str:
    """'DD-MM-YYYY HH:MM[:SS] AM/PM' — the one date+time stamp format used
    everywhere in this app's reports now."""
    return f'{dmy(dt)} {hhmm_12h(dt, seconds=seconds)}'


def generated_stamp(dt: datetime.datetime = None) -> str:
    """'Generated: 25-09-2026 06:13:45 PM' — WITH seconds, specifically for
    "when was this report generated/downloaded" lines. Row-level event
    timestamps elsewhere use dt_12h()/hhmm_12h() without seconds."""
    return f'Generated: {dt_12h(dt or datetime.datetime.now(), seconds=True)}'


def tbl_style(extra=None):
    """The KPI/summary TableStyle duplicated (byte-identical) across every
    portrait branded report — dark header row, zebra body, light grid."""
    from reportlab.lib import colors as rl_colors
    from reportlab.platypus import TableStyle

    dark, light, mid = (rl_colors.HexColor(c) for c in (PDF_DARK, PDF_LIGHT, PDF_MID))
    base = [
        ('BACKGROUND', (0, 0), (-1, 0), dark),
        ('TEXTCOLOR',  (0, 0), (-1, 0), rl_colors.white),
        ('FONTNAME',   (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME',   (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE',   (0, 0), (-1, -1), 9.5),
        ('GRID',       (0, 0), (-1, -1), 0.25, mid),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [rl_colors.white, light]),
        ('VALIGN',     (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',      (0, 0), (-1, -1), 'CENTER'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING',   (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 3),
    ]
    if extra:
        base += extra
    return TableStyle(base)


def build_branded_header(subtitle_html: str, avail_w, generated_dt: datetime.datetime = None):
    """The logo + title/subtitle + 'Generated' stamp + gold-underline
    header row, as a ready-to-append reportlab Table flowable — the exact
    ~25-line block every portrait branded PDF in this app rebuilds by hand.
    `subtitle_html` is the caller's already-composed mini-XML for the
    middle cell (its own title/name/date-range line(s), e.g.
    '<b>CyberJoar PEHCHAAN</b><br/><font size="13">Daily Work Review</font>...').
    `avail_w` is the page's usable width (page width minus margins)."""
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Table, TableStyle, Paragraph, Image

    styles = getSampleStyleSheet()
    hdr_row = []
    if os.path.isfile(LOGO_PATH):
        hdr_row.append(Image(LOGO_PATH, width=30 * mm, height=30 * mm, kind='proportional'))
    else:
        hdr_row.append(Paragraph('<b>CyberJoar AI</b>', styles['Normal']))
    hdr_row.append(Paragraph(subtitle_html, styles['Normal']))
    hdr_row.append(Paragraph(
        f'<font size="8" color="#6B7280">Generated:<br/>{dt_12h(generated_dt or datetime.datetime.now(), seconds=True)}</font>',
        styles['Normal']))

    gold = rl_colors.HexColor(PDF_GOLD)
    hdr_tbl = Table([hdr_row], colWidths=[32 * mm, avail_w - 64 * mm, 32 * mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',  (2, 0), (2, 0), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, gold),
    ]))
    return hdr_tbl
