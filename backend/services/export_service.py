"""
Personnel export builder.

Turns a list of ``Person`` rows into CSV / Excel / PDF bytes, with optional
grouping by any field (used for sectioned reports). Reused by both the
``/persons/export`` endpoint and the retention auto-report generator.
"""

import csv
import io
import os
import datetime

from ..config import RESOURCE_DIR

def _dt_12h(dt: datetime.datetime) -> str:
    """'03-07-2026  6:13 PM' — dd-mm-yyyy date with 12-hour AM/PM time."""
    period = 'AM' if dt.hour < 12 else 'PM'
    return dt.strftime('%d-%m-%Y ') + f'{dt.hour % 12 or 12}:{dt.minute:02d} {period}'


def _generated_line() -> str:
    return f'Generated: {_dt_12h(datetime.datetime.now())}'


# Short form shown in report Rank columns — mirrors
# frontend/src/personnelData.js RANK_ABBR / backend/routers/reports.py.
_RANK_ABBR = {
    'General Officer':   'Gen',
    'Colonel':            'Col',
    'Lieutenant Colonel': 'Lt Col',
    'Major':              'Maj',
    'Captain':            'Capt',
    'Lieutenant':         'Lt',
    'Subedar Major':      'Sub Maj',
    'Subedar':            'Sub',
    'Naib Subedar':       'Nb Sub',
    'Havildar':           'Hav',
    'Naik':               'Nk',
    'Lance Naik':         'L/NK',
    'Sepoy':              'Sep',
}


def _rank_abbr(rank) -> str:
    if not rank:
        return ''
    return _RANK_ABBR.get(rank, rank)


# RESOURCE_DIR is the repo root in dev, and the read-only bundle dir (_MEIPASS /
# PEHCHAN_RESOURCE_DIR) once frozen — NOT the __file__-relative path, which
# breaks once this module is Cython-compiled and packaged (its __file__ then
# points into the frozen bundle's backend/services/, not the real repo tree).
_LOGO_PATH = str(RESOURCE_DIR / 'frontend' / 'src' / 'assets' / 'logo.png')
_PDF_DARK  = '#1F2937'
_PDF_LIGHT = '#F1F5F9'
_PDF_MID   = '#CBD5E1'

# Column key → human header. Order defines the report layout.
PERSON_COLUMNS = [
    ('pehchaan_id',       'PEHCHAAN ID'),
    ('name',              'Name'),
    ('person_type',       'Type'),
    ('number',            'Unique No.'),
    ('category',          'Category'),
    ('rank',              'Rank'),
    ('arm_service',       'Arm / Service'),
    ('unit',              'Unit'),
    ('appointment',       'Appointment'),
    ('group_hq',          'Group'),
    ('personnel_class',   'Class'),
    ('trade',             'Trade'),
    ('section',           'Section'),
    ('branch',            'Branch'),
    ('college',           'College'),
    ('contract_end_date', 'Contract End'),
    ('contractor_name',   'Contractor'),
    ('phone',             'Phone'),
    ('vip_category',      'VIP Category'),
    ('vip_notes',         'VIP Notes'),
    ('threat_level',      'Threat Level'),
    ('suspect_reason',    'Reason'),
    ('case_reference',    'Case / FIR Ref.'),
    ('embedding_count',   'Photos'),
    ('registration_status', 'Status'),
    ('is_archived',       'Archived'),
    ('last_seen',         'Last Seen'),
]

GROUPABLE_FIELDS = (
    'person_type', 'category', 'rank', 'arm_service', 'unit', 'appointment',
    'group_hq', 'personnel_class', 'trade', 'section', 'branch', 'registration_status',
    'vip_category', 'threat_level',
)

# Fields that only ever apply to one Register track (see Register.jsx Step1) —
# used to drop empty columns from single-type reports and to mark them 'NA' in
# mixed reports instead of leaving them ambiguously blank. `phone` is shared
# across every type, so it's intentionally not in any of these sets.
MIL_ONLY_FIELDS = {'rank', 'arm_service', 'unit'}
CIV_ONLY_FIELDS = {
    'group_hq', 'personnel_class', 'trade',
    'branch', 'college', 'contract_end_date', 'contractor_name',
}
VIP_ONLY_FIELDS = {'vip_category', 'vip_notes'}
SUSPECT_ONLY_FIELDS = {'threat_level', 'suspect_reason', 'case_reference'}
NA_MARKER = '--- NA ---'

# Which type "owns" each track-specific field, keyed by person_type.
_TYPE_ONLY_FIELDS = {
    'military': MIL_ONLY_FIELDS,
    'civilian': CIV_ONLY_FIELDS,
    'vip':      VIP_ONLY_FIELDS,
    'suspect':  SUSPECT_ONLY_FIELDS,
}
# Which column the shared 'number' key resolves to, by person_type.
_TYPE_NUMBER_FIELD = {
    'civilian': 'personal_number', 'vip': 'vip_number', 'suspect': 'suspect_number',
}  # military (default) -> 'regimental_number'

# Detail fields that come from Register Step 1 — a `pending_details` person
# (created but never had these filled in) shows this instead of a blank cell,
# so an empty cell always means "not applicable to this type", not "missing".
DETAIL_FIELDS = {
    'number', 'category', 'rank', 'arm_service', 'unit', 'appointment',
    'group_hq', 'personnel_class', 'trade', 'section', 'branch', 'college',
    'vip_category', 'vip_notes', 'threat_level', 'suspect_reason', 'case_reference',
}
PENDING_MARKER = 'Not entered yet'


def _person_type_of(row: dict) -> str:
    return (row.get('person_type') or 'military').strip().lower()


def _field_owner(key: str):
    """Which person_type a track-specific field belongs to, or None if shared."""
    return next((t for t, fields in _TYPE_ONLY_FIELDS.items() if key in fields), None)


def _person_columns(rows: list) -> tuple:
    """Which PERSON_COLUMNS apply to this specific set of rows, plus whether
    the set is mixed (more than one of Military/Civilian/VIP/Suspect present)."""
    present_types = {_person_type_of(r) for r in rows}
    cols = [(k, label) for k, label in PERSON_COLUMNS
            if _field_owner(k) is None or _field_owner(k) in present_types]
    return cols, len(present_types) > 1


def _val(row: dict, key: str, mixed: bool = False):
    ptype = _person_type_of(row)
    if mixed:
        owner = _field_owner(key)
        if owner is not None and owner != ptype:
            return NA_MARKER
    if key == 'number':
        v = row.get(_TYPE_NUMBER_FIELD.get(ptype, 'regimental_number')) or ''
    else:
        v = row.get(key)
        if v is None:
            v = ''
        elif key == 'rank':
            v = _rank_abbr(v)
        elif key == 'is_archived':
            return 'Yes' if v else 'No'
        elif key == 'last_seen' and isinstance(v, datetime.datetime):
            return _dt_12h(v)
    if not v and key in DETAIL_FIELDS and row.get('registration_status') == 'pending_details':
        return PENDING_MARKER
    return v


def _group_rows(rows, group_by):
    if not group_by:
        return [('All Personnel', rows)]
    buckets = {}
    for r in rows:
        key = _val(r, group_by) or '—'
        buckets.setdefault(str(key), []).append(r)
    return sorted(buckets.items(), key=lambda kv: kv[0].lower())


def _filters_line(filters: dict | None) -> str:
    if not filters:
        return ''
    parts = [f'{k}: {v}' for k, v in filters.items() if v]
    return 'Filters: ' + '  |  '.join(parts) if parts else ''


def generic_to_csv(headers, rows, title=None, filters: dict | None = None) -> bytes:
    """rows = list of lists matching headers."""
    buf = io.StringIO()
    w = csv.writer(buf)
    if title:
        w.writerow([title])
        w.writerow([_generated_line()])
        fline = _filters_line(filters)
        if fline:
            w.writerow([fline])
        w.writerow([])
    w.writerow(headers)
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode('utf-8')


def generic_to_xlsx(headers, rows, title='Report', filters: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append([title])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([_generated_line()])
    fline = _filters_line(filters)
    if fline:
        ws.append([fline])
    ws.append([])
    hdr_row = ws.max_row + 1
    ws.append(list(headers))
    fill = PatternFill('solid', fgColor='1F2937')
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=hdr_row, column=c)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = fill
    for r in rows:
        ws.append(list(r))
    for col_cells in ws.columns:
        width = max((len(str(c.value)) for c in col_cells if c.value is not None), default=10)
        ws.column_dimensions[col_cells[0].column_letter].width = min(max(width + 2, 10), 40)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def generic_to_pdf(headers, rows, title='Report') -> bytes:
    """Requires reportlab. Raises ImportError if unavailable."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    styles = getSampleStyleSheet()
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=10 * mm, bottomMargin=10 * mm)
    story = [Paragraph(title, styles['Title']),
             Paragraph(_generated_line(), styles['Normal']),
             Spacer(1, 5 * mm)]
    data = [list(headers)] + [[str(c) for c in r] for r in rows]
    tbl = Table(data, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1F2937')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#CBD5E1')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F1F5F9')]),
    ]))
    story.append(tbl)
    doc.build(story)
    return out.getvalue()


def detections_to_pdf(headers, rows, title='Detection Log', filters: dict | None = None) -> bytes:
    """Full-width landscape PDF for the Detection Log, with CyberJoar logo header."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    from reportlab.lib.styles import ParagraphStyle

    PAGE_W, PAGE_H = landscape(A4)
    L_MARGIN = R_MARGIN = 10 * mm
    T_MARGIN = B_MARGIN = 10 * mm
    avail_w = PAGE_W - L_MARGIN - R_MARGIN  # ≈ 277 mm

    # col widths (mm): sum = 277
    #  #    ID    Person  Type  Role/Dept  Status  Conf  Camera  Date/Time  Event
    COL_W = [8, 38, 30, 18, 45, 18, 18, 34, 40, 28]
    col_widths = [c * mm for c in COL_W]

    CS = ParagraphStyle('dl', fontName='Helvetica', fontSize=7, leading=9, wordWrap='LTR')
    CS_HDR = ParagraphStyle('dlh', fontName='Helvetica-Bold', fontSize=7, leading=9, wordWrap='LTR',
                            textColor=colors.white)

    def P(text, hdr=False): return Paragraph(str(text or ''), CS_HDR if hdr else CS)

    # ── logo header ──────────────────────────────────────────────────────────
    logo_cell = ''
    if os.path.isfile(_LOGO_PATH):
        logo_cell = Image(_LOGO_PATH, width=32 * mm, height=32 * mm, kind='proportional')

    filter_parts = []
    if filters:
        for k, v in filters.items():
            if v:
                filter_parts.append(f'{k}: {v}')
    filter_line = ('  ·  ' + '  |  '.join(filter_parts)) if filter_parts else ''

    from reportlab.lib.styles import ParagraphStyle as _PS
    title_style = _PS('th', fontName='Helvetica-Bold', fontSize=11, leading=13)
    sub_style   = _PS('ts', fontName='Helvetica',      fontSize=8,  leading=10,
                      textColor=colors.HexColor('#6B7280'))

    title_block = [
        Paragraph('CyberJoar PEHCHAAN', title_style),
        Paragraph(f'Detection Log{filter_line}', sub_style),
    ]
    gen_style = _PS('gs', fontName='Helvetica', fontSize=7, leading=9, alignment=2,
                    textColor=colors.HexColor('#6B7280'))
    gen_block = Paragraph(
        f'Generated<br/>{_dt_12h(datetime.datetime.now())}', gen_style)

    logo_tbl = Table([[logo_cell, title_block, gen_block]],
                     colWidths=[36 * mm, avail_w - 36 * mm - 42 * mm, 42 * mm])
    logo_tbl.setStyle(TableStyle([
        ('VALIGN',      (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',(0, 0), (-1, -1), 0),
        ('BOTTOMPADDING',(0,0), (-1,-1),  2),
    ]))

    # ── data table ───────────────────────────────────────────────────────────
    WRAP_COLS = {1, 2, 4, 7, 9}  # PEHCHAAN ID, Person, Role/Dept, Camera, Event

    hdr_row = [P(h, hdr=True) for h in headers]
    data_rows = []
    for r in rows:
        row_cells = []
        for i, cell in enumerate(r):
            row_cells.append(P(cell) if i in WRAP_COLS else str(cell or ''))
        data_rows.append(row_cells)

    tbl_data = [hdr_row] + data_rows
    tbl = Table(tbl_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND',   (0, 0), (-1, 0), colors.HexColor(_PDF_DARK)),
        ('FONTNAME',     (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',     (0, 0), (-1, -1), 7),
        ('FONTNAME',     (0, 1), (-1, -1), 'Helvetica'),
        ('GRID',         (0, 0), (-1, -1), 0.25, colors.HexColor(_PDF_MID)),
        ('ROWBACKGROUNDS',(0,1), (-1, -1), [colors.white, colors.HexColor(_PDF_LIGHT)]),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING',   (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 2),
    ]))

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=T_MARGIN,  bottomMargin=B_MARGIN)
    doc.build([logo_tbl, Spacer(1, 4 * mm), tbl])
    return out.getvalue()


def activity_log_to_pdf(headers, rows, title='Activity Log', filters: dict | None = None) -> bytes:
    """Full-width landscape PDF for the Activity export — same branded
    layout as detections_to_pdf (CyberJoar logo header, dark header row,
    zebra striping) so every downloadable report in the app looks like
    one product instead of the Activity page producing a plain table
    while Detection Log gets the branded one."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    from reportlab.lib.styles import ParagraphStyle

    PAGE_W, PAGE_H = landscape(A4)
    L_MARGIN = R_MARGIN = 10 * mm
    T_MARGIN = B_MARGIN = 10 * mm
    avail_w = PAGE_W - L_MARGIN - R_MARGIN  # ≈ 277 mm

    # col widths (mm): # Person Role Activity Posture ZoneState Flags Conf Camera Started Ended Duration → sum 277
    # (Zone State/Flags — Phase 5 — inserted before Confidence; widths shifted
    # from the original 11-column layout, still summing to 277mm.)
    COL_W = [8, 46, 16, 20, 16, 13, 20, 18, 30, 36, 36, 18]
    col_widths = [c * mm for c in COL_W]
    WRAP_COLS = {1, 6, 8}  # Person, Flags, Camera

    CS = ParagraphStyle('al', fontName='Helvetica', fontSize=8, leading=10, wordWrap='LTR')
    CS_HDR = ParagraphStyle('alh', fontName='Helvetica-Bold', fontSize=8, leading=10, wordWrap='LTR',
                            textColor=colors.white)

    def P(text, hdr=False): return Paragraph(str(text or ''), CS_HDR if hdr else CS)

    logo_cell = ''
    if os.path.isfile(_LOGO_PATH):
        logo_cell = Image(_LOGO_PATH, width=32 * mm, height=32 * mm, kind='proportional')

    filter_parts = []
    if filters:
        for k, v in filters.items():
            if v:
                filter_parts.append(f'{k}: {v}')
    filter_line = ('  ·  ' + '  |  '.join(filter_parts)) if filter_parts else ''

    title_style = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=13, leading=15)
    sub_style   = ParagraphStyle('ts', fontName='Helvetica',      fontSize=9.5,  leading=11.5,
                                 textColor=colors.HexColor('#6B7280'))
    gen_style   = ParagraphStyle('gs', fontName='Helvetica', fontSize=8.5, leading=10.5, alignment=2,
                                 textColor=colors.HexColor('#6B7280'))

    title_block = [
        Paragraph('CyberJoar PEHCHAAN', title_style),
        Paragraph(f'{title}{filter_line}', sub_style),
    ]
    gen_block = Paragraph(f'Generated<br/>{_dt_12h(datetime.datetime.now())}', gen_style)

    logo_tbl = Table([[logo_cell, title_block, gen_block]],
                     colWidths=[36 * mm, avail_w - 36 * mm - 42 * mm, 42 * mm])
    logo_tbl.setStyle(TableStyle([
        ('VALIGN',      (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',(0, 0), (-1, -1), 0),
        ('BOTTOMPADDING',(0,0), (-1,-1),  2),
    ]))

    hdr_row = [P(h, hdr=True) for h in headers]
    data_rows = []
    for r in rows:
        row_cells = []
        for i, cell in enumerate(r):
            row_cells.append(P(cell) if i in WRAP_COLS else str(cell if cell is not None else ''))
        data_rows.append(row_cells)

    tbl = Table([hdr_row] + data_rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND',   (0, 0), (-1, 0), colors.HexColor(_PDF_DARK)),
        ('FONTNAME',     (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',     (0, 0), (-1, -1), 8),
        ('FONTNAME',     (0, 1), (-1, -1), 'Helvetica'),
        ('GRID',         (0, 0), (-1, -1), 0.25, colors.HexColor(_PDF_MID)),
        ('ROWBACKGROUNDS',(0,1), (-1, -1), [colors.white, colors.HexColor(_PDF_LIGHT)]),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING',   (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 2),
    ]))

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=T_MARGIN,  bottomMargin=B_MARGIN)
    doc.build([logo_tbl, Spacer(1, 4 * mm), tbl])
    return out.getvalue()


def _fmt_hms(seconds) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f'{h}h {m:02d}m'
    if m:
        return f'{m}m {s:02d}s'
    return f'{s}s'


def person_activity_report_pdf(person: dict, date_range: dict, totals: dict, interactions: list, tool_interactions: list = (),
                                work_zone_totals: dict = None, summary_text: str = None) -> bytes:
    """Portrait branded PDF for one worker's activity over a date range —
    working/not-working/posture breakdown plus object & machine
    interaction time (from the hand/object contact pipeline), so a
    reviewer gets the full "what did this person do" picture in one
    document instead of only a raw CSV of state transitions."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

    styles = getSampleStyleSheet()
    out = io.BytesIO()
    L_MARGIN = R_MARGIN = 15 * mm
    avail_w = A4[0] - L_MARGIN - R_MARGIN

    doc = SimpleDocTemplate(out, pagesize=A4,
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=15 * mm, bottomMargin=15 * mm)
    dark, light, mid = (colors.HexColor(c) for c in (_PDF_DARK, _PDF_LIGHT, _PDF_MID))
    gold = colors.HexColor('#D4AA50')

    def _tbl_style(extra=None):
        base = [
            ('BACKGROUND', (0, 0), (-1, 0), dark),
            ('TEXTCOLOR',  (0, 0), (-1, 0), colors.white),
            ('FONTNAME',   (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME',   (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE',   (0, 0), (-1, -1), 9.5),
            ('GRID',       (0, 0), (-1, -1), 0.25, mid),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, light]),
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

    story = []

    # ── Logo header ───────────────────────────────────────────────────────────
    hdr_row = []
    if os.path.isfile(_LOGO_PATH):
        hdr_row.append(Image(_LOGO_PATH, width=30 * mm, height=30 * mm, kind='proportional'))
    else:
        hdr_row.append(Paragraph('<b>CyberJoar AI</b>', styles['Normal']))
    date_label = date_range['start'] if date_range['start'] == date_range['end'] \
        else f'{date_range["start"]}  →  {date_range["end"]}'
    hdr_row.append(
        Paragraph(
            f'<b>CyberJoar PEHCHAAN</b><br/>'
            f'<font size="13">Worker Activity Report</font><br/>'
            f'<font size="10.5">{person.get("name", "")}'
            f'{"  ·  " + person["pehchaan_id"] if person.get("pehchaan_id") else ""}</font><br/>'
            f'<font size="9" color="#6B7280">{date_label}'
            f'{"  ·  Role: " + person["role"].title() if person.get("role") else ""}</font>',
            styles['Normal'])
    )
    hdr_row.append(
        Paragraph(f'<font size="8" color="#6B7280">Generated:<br/>{_generated_line()[11:]}</font>', styles['Normal'])
    )
    hdr_tbl = Table([hdr_row], colWidths=[32 * mm, avail_w - 64 * mm, 32 * mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',  (2, 0), (2, 0), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, gold),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 4 * mm))

    # ── Phase 5: natural-language summary line ──────────────────────────────
    if summary_text:
        story.append(Paragraph(f'<font size="9.5">{summary_text}</font>', styles['Normal']))
        story.append(Spacer(1, 4 * mm))

    # ── KPI summary row ─────────────────────────────────────────────────────
    kpi_w = avail_w / 6
    kpi_data = [
        ['Working', 'Not Working', 'Working %', 'Smoking (est.)', 'Phone (est.)', 'Long-Idle Spells'],
        [
            _fmt_hms(totals.get('working_seconds')),
            _fmt_hms(totals.get('not_working_seconds')),
            f'{totals.get("working_pct", 0)}%',
            _fmt_hms(totals.get('smoking_seconds')) if totals.get('smoking_seconds') else '—',
            _fmt_hms(totals.get('phone_seconds')) if totals.get('phone_seconds') else '—',
            str(totals.get('long_idle_count', 0)),
        ]
    ]
    kpi_tbl = Table(kpi_data, colWidths=[kpi_w] * 6)
    kpi_tbl.setStyle(_tbl_style())
    story.append(kpi_tbl)
    story.append(Spacer(1, 5 * mm))

    # ── Posture / idle breakdown ────────────────────────────────────────────
    story.append(Paragraph('<b>Not-Working Breakdown</b>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    p_w = avail_w / 4
    posture_data = [
        ['Standing Idle', 'Sitting Idle', 'Lying', 'Manually Reviewed'],
        [
            _fmt_hms(totals.get('standing_idle_seconds')),
            _fmt_hms(totals.get('sitting_idle_seconds')),
            _fmt_hms(totals.get('lying_seconds')),
            _fmt_hms(totals.get('manual_override_seconds')),
        ]
    ]
    posture_tbl = Table(posture_data, colWidths=[p_w] * 4)
    posture_tbl.setStyle(_tbl_style())
    story.append(posture_tbl)
    story.append(Spacer(1, 5 * mm))

    # ── Phase 5: Zone Work State (WORKING/IDLE/WAITING, from machine-zone
    # presence + tool interaction — additive alongside the ActivityLog-
    # based Working/Not-Working KPI row above, not a replacement) ──────────
    if work_zone_totals:
        story.append(Paragraph('<b>Zone Work State</b>', styles['Normal']))
        story.append(Spacer(1, 1.5 * mm))
        story.append(Paragraph(
            '<font size="8.5" color="#6B7280">From machine-zone presence + detected-tool interaction — a '
            'separate signal from the Working/Not-Working row above.</font>', styles['Normal']))
        story.append(Spacer(1, 2 * mm))
        z_w = avail_w / 3
        z_data = [
            ['Working', 'Idle', 'Waiting'],
            [
                _fmt_hms(work_zone_totals.get('working_seconds')),
                _fmt_hms(work_zone_totals.get('idle_seconds')),
                _fmt_hms(work_zone_totals.get('waiting_seconds')),
            ]
        ]
        z_tbl = Table(z_data, colWidths=[z_w] * 3)
        z_tbl.setStyle(_tbl_style())
        story.append(z_tbl)
        if work_zone_totals.get('flags'):
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph(
                f'<font size="8.5" color="#B45309"><b>Flags:</b> {", ".join(work_zone_totals["flags"])}</font>',
                styles['Normal']))
        story.append(Spacer(1, 5 * mm))

    # ── Hand-contact interactions (people / objects) ────────────────────────
    story.append(Paragraph(f'<b>Hand-Contact Interactions</b> ({len(interactions)})', styles['Normal']))
    story.append(Spacer(1, 1.5 * mm))
    story.append(Paragraph(
        '<font size="8.5" color="#6B7280">From the hand-contact tracker — what the hand was doing, not the '
        'specific object class (a separate object-recognition pipeline runs live but does not yet persist '
        'a class label into this history).</font>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    if interactions:
        i_cols = [w * mm for w in [95, 30, 40]]  # Contact type, Episodes, Total Duration → 165mm
        i_data = [['Contact Type', 'Episodes', 'Total Duration']]
        for it in interactions:
            i_data.append([it['label'], str(it['episodes']), _fmt_hms(it['duration_seconds'])])
        i_tbl = Table(i_data, colWidths=i_cols, repeatRows=1)
        i_tbl.setStyle(_tbl_style([('ALIGN', (0, 1), (0, -1), 'LEFT')]))
        story.append(i_tbl)
    else:
        story.append(Paragraph(
            '<font color="#6B7280">No hand-contact interactions recorded for this range '
            '(requires the hand/object detector to be enabled on the camera).</font>',
            styles['Normal']))

    # ── Tool interactions (Phase 3 — machine-zone + relevant-tool flagging) ──
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(f'<b>Tool Interactions</b> ({len(tool_interactions)})', styles['Normal']))
    story.append(Spacer(1, 1.5 * mm))
    story.append(Paragraph(
        '<font size="8.5" color="#6B7280">A specific detected tool class, near this worker, while they were '
        'standing inside a marked machine zone that lists that tool as relevant.</font>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    if tool_interactions:
        t_cols = [w * mm for w in [95, 30, 40]]
        t_data = [['Tool', 'Episodes', 'Total Duration']]
        for it in tool_interactions:
            t_data.append([it['label'], str(it['episodes']), _fmt_hms(it['duration_seconds'])])
        t_tbl = Table(t_data, colWidths=t_cols, repeatRows=1)
        t_tbl.setStyle(_tbl_style([('ALIGN', (0, 1), (0, -1), 'LEFT')]))
        story.append(t_tbl)
    else:
        story.append(Paragraph(
            '<font color="#6B7280">No tool interactions recorded for this range '
            '(requires a marked machine zone with relevant tools configured).</font>',
            styles['Normal']))

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(
        f'<font size="8.5" color="#6B7280">{_generated_line()}  ·  CyberJoar PEHCHAAN</font>',
        styles['Normal']))

    doc.build(story)
    return out.getvalue()


def person_activity_report_csv(person: dict, date_range: dict, totals: dict, interactions: list, tool_interactions: list = (),
                                work_zone_totals: dict = None, summary_text: str = None) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['CyberJoar PEHCHAAN — Worker Activity Report'])
    w.writerow(['Worker', person.get('name', ''), 'PEHCHAAN ID', person.get('pehchaan_id', '')])
    w.writerow(['Role', person.get('role', ''), 'Date range', f'{date_range["start"]} to {date_range["end"]}'])
    w.writerow([_generated_line()])
    if summary_text:
        w.writerow([])
        w.writerow(['Summary', summary_text])
    w.writerow([])
    w.writerow(['Working', _fmt_hms(totals.get('working_seconds')),
                'Not Working', _fmt_hms(totals.get('not_working_seconds')),
                'Working %', f'{totals.get("working_pct", 0)}%'])
    w.writerow(['Standing Idle', _fmt_hms(totals.get('standing_idle_seconds')),
                'Sitting Idle', _fmt_hms(totals.get('sitting_idle_seconds')),
                'Lying', _fmt_hms(totals.get('lying_seconds'))])
    w.writerow(['Smoking (est.)', _fmt_hms(totals.get('smoking_seconds')),
                'Phone (est.)', _fmt_hms(totals.get('phone_seconds')),
                'Long-Idle Spells', totals.get('long_idle_count', 0)])
    w.writerow(['Manually Reviewed', _fmt_hms(totals.get('manual_override_seconds'))])
    if work_zone_totals:
        w.writerow([])
        w.writerow(['Zone Work State', '— from machine-zone presence + detected-tool interaction'])
        w.writerow(['Working', _fmt_hms(work_zone_totals.get('working_seconds')),
                    'Idle', _fmt_hms(work_zone_totals.get('idle_seconds')),
                    'Waiting', _fmt_hms(work_zone_totals.get('waiting_seconds'))])
        w.writerow(['Flags', ', '.join(work_zone_totals.get('flags') or []) or '—'])
    w.writerow([])
    w.writerow([f'Hand-Contact Interactions ({len(interactions)})',
                '— what the hand was doing, not a specific object class; see docs'])
    w.writerow(['Contact Type', 'Episodes', 'Total Duration (s)', 'Total Duration'])
    for it in interactions:
        w.writerow([it['label'], it['episodes'], round(it['duration_seconds'], 1), _fmt_hms(it['duration_seconds'])])
    w.writerow([])
    w.writerow([f'Tool Interactions ({len(tool_interactions)})',
                '— detected tool near this worker inside a marked machine zone listing it as relevant'])
    w.writerow(['Tool', 'Episodes', 'Total Duration (s)', 'Total Duration'])
    for it in tool_interactions:
        w.writerow([it['label'], it['episodes'], round(it['duration_seconds'], 1), _fmt_hms(it['duration_seconds'])])
    return buf.getvalue().encode('utf-8')


def person_activity_report_xlsx(person: dict, date_range: dict, totals: dict, interactions: list, tool_interactions: list = (),
                                 work_zone_totals: dict = None, summary_text: str = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = 'Activity Report'
    bold = Font(bold=True)
    fill = PatternFill('solid', fgColor='1F2937')
    white_bold = Font(bold=True, color='FFFFFF')

    ws.append(['CyberJoar PEHCHAAN — Worker Activity Report'])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([f'Worker: {person.get("name", "")}   PEHCHAAN ID: {person.get("pehchaan_id", "")}'])
    ws.append([f'Role: {person.get("role", "")}   Date range: {date_range["start"]} to {date_range["end"]}'])
    ws.append([_generated_line()])
    if summary_text:
        ws.append([])
        ws.append([f'Summary: {summary_text}'])
        ws.cell(row=ws.max_row, column=1).font = Font(italic=True)
    ws.append([])

    kpi_hdr_row = ws.max_row + 1
    ws.append(['Working', 'Not Working', 'Working %', 'Standing Idle', 'Sitting Idle', 'Lying',
                'Smoking (est.)', 'Phone (est.)', 'Long-Idle Spells', 'Manually Reviewed'])
    for c in range(1, 11):
        cell = ws.cell(row=kpi_hdr_row, column=c)
        cell.font = white_bold
        cell.fill = fill
    ws.append([
        _fmt_hms(totals.get('working_seconds')), _fmt_hms(totals.get('not_working_seconds')),
        f'{totals.get("working_pct", 0)}%',
        _fmt_hms(totals.get('standing_idle_seconds')), _fmt_hms(totals.get('sitting_idle_seconds')),
        _fmt_hms(totals.get('lying_seconds')),
        _fmt_hms(totals.get('smoking_seconds')), _fmt_hms(totals.get('phone_seconds')),
        totals.get('long_idle_count', 0), _fmt_hms(totals.get('manual_override_seconds')),
    ])
    ws.append([])

    if work_zone_totals:
        ws.append(['Zone Work State'])
        ws.cell(row=ws.max_row, column=1).font = bold
        zone_hdr_row = ws.max_row + 1
        ws.append(['Working', 'Idle', 'Waiting'])
        for c in range(1, 4):
            cell = ws.cell(row=zone_hdr_row, column=c)
            cell.font = white_bold
            cell.fill = fill
        ws.append([
            _fmt_hms(work_zone_totals.get('working_seconds')),
            _fmt_hms(work_zone_totals.get('idle_seconds')),
            _fmt_hms(work_zone_totals.get('waiting_seconds')),
        ])
        ws.append([f'Flags: {", ".join(work_zone_totals.get("flags") or []) or "—"}'])
        ws.append([])

    ws.append([f'Hand-Contact Interactions ({len(interactions)})'])
    ws.cell(row=ws.max_row, column=1).font = bold
    int_hdr_row = ws.max_row + 1
    ws.append(['Contact Type', 'Episodes', 'Total Duration'])
    for c in range(1, 4):
        cell = ws.cell(row=int_hdr_row, column=c)
        cell.font = white_bold
        cell.fill = fill
    for it in interactions:
        ws.append([it['label'], it['episodes'], _fmt_hms(it['duration_seconds'])])
    ws.append([])

    ws.append([f'Tool Interactions ({len(tool_interactions)})'])
    ws.cell(row=ws.max_row, column=1).font = bold
    tool_hdr_row = ws.max_row + 1
    ws.append(['Tool', 'Episodes', 'Total Duration'])
    for c in range(1, 4):
        cell = ws.cell(row=tool_hdr_row, column=c)
        cell.font = white_bold
        cell.fill = fill
    for it in tool_interactions:
        ws.append([it['label'], it['episodes'], _fmt_hms(it['duration_seconds'])])

    for col_cells in ws.columns:
        width = max((len(str(c.value)) for c in col_cells if c.value is not None), default=10)
        ws.column_dimensions[col_cells[0].column_letter].width = min(max(width + 2, 10), 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def persons_to_csv(rows, group_by=None, filters: dict | None = None) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    fline = _filters_line(filters)
    if fline:
        w.writerow([fline])
        w.writerow([])
    # Columns are computed per group (not once for the whole export) so a
    # grouped report — e.g. by Type — gives each section its own relevant
    # fields instead of a one-size-fits-all column set.
    for group_name, group_rows in _group_rows(rows, group_by):
        cols, mixed = _person_columns(group_rows)
        if group_by:
            w.writerow([])
            w.writerow([f'— {group_by}: {group_name} ({len(group_rows)}) —'])
        w.writerow([h for _, h in cols])
        for r in group_rows:
            w.writerow([_val(r, k, mixed) for k, _ in cols])
    return buf.getvalue().encode('utf-8')


def persons_to_xlsx(rows, group_by=None, title='Personnel Directory', filters: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = 'Personnel'
    bold = Font(bold=True)
    fill = PatternFill('solid', fgColor='1F2937')
    white_bold = Font(bold=True, color='FFFFFF')
    red = Font(color='DC2626')

    ws.append([title])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([f'{_generated_line()}  ·  {len(rows)} record(s)'])
    fline = _filters_line(filters)
    if fline:
        ws.append([fline])
    ws.append([])

    # Columns are computed per group (not once for the whole export) so a
    # grouped report — e.g. by Type — gives each section its own relevant
    # fields instead of a one-size-fits-all column set.
    for group_name, group_rows in _group_rows(rows, group_by):
        cols, mixed = _person_columns(group_rows)
        headers = [h for _, h in cols]
        if group_by:
            ws.append([f'{group_by}: {group_name} ({len(group_rows)})'])
            ws.cell(row=ws.max_row, column=1).font = bold
        hdr_row = ws.max_row + 1
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=hdr_row, column=c)
            cell.font = white_bold
            cell.fill = fill
        for r in group_rows:
            is_suspect = _person_type_of(r) == 'suspect'
            values = [_val(r, k, mixed) for k, _ in cols]
            ws.append(values)
            row_idx = ws.max_row
            for c, ((k, _h), v) in enumerate(zip(cols, values), start=1):
                if v == PENDING_MARKER or (is_suspect and k in ('person_type', 'name')):
                    ws.cell(row=row_idx, column=c).font = red
        ws.append([])

    for col_cells in ws.columns:
        width = max((len(str(c.value)) for c in col_cells if c.value is not None), default=10)
        ws.column_dimensions[col_cells[0].column_letter].width = min(max(width + 2, 10), 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def persons_to_pdf(rows, group_by=None, title='Personnel Directory', filters: dict | None = None) -> bytes:
    """Requires reportlab. Raises ImportError if unavailable."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    from reportlab.lib.styles import ParagraphStyle

    PAGE_W, _ = landscape(A4)
    L_MARGIN = R_MARGIN = 10 * mm
    avail_w = PAGE_W - L_MARGIN - R_MARGIN  # ≈ 277 mm

    # Column layout adapts to whichever personnel type(s) are actually present
    # in a group. A single-type group (the common case — reports are usually
    # filtered by type) gets its own full, curated column set; a mixed group
    # (2+ of Military/Civilian/VIP/Suspect together) falls back to a compact
    # common core plus one merged "Details" column, rather than trying to fit
    # every track's fields into one fixed-width table. Each preset's widths
    # sum to 277mm (avail_w) — kept as explicit, verified lists rather than a
    # formula, since it's easy to get column math subtly wrong otherwise.
    def _cols_and_widths(present_types):
        if present_types == {'military'}:
            cols = [('pehchaan_id', 'PEHCHAAN ID'), ('name', 'Name'), ('number', 'No.'),
                     ('rank', 'Rank'), ('arm_service', 'Arm'), ('unit', 'Unit'),
                     ('trade', 'Appointment'), ('registration_status', 'Status')]
            widths = [60, 40, 25, 20, 20, 35, 40, 37]
        elif present_types == {'civilian'}:
            cols = [('pehchaan_id', 'PEHCHAAN ID'), ('name', 'Name'), ('number', 'No.'),
                     ('group_hq', 'Grp'), ('trade', 'Trade/Desig.'), ('registration_status', 'Status')]
            widths = [65, 50, 30, 35, 60, 37]
        elif present_types == {'vip'}:
            cols = [('pehchaan_id', 'PEHCHAAN ID'), ('name', 'Name'), ('number', 'No.'),
                     ('vip_category', 'Category'), ('vip_notes', 'Notes'), ('registration_status', 'Status')]
            widths = [65, 45, 28, 35, 67, 37]
        elif present_types == {'suspect'}:
            cols = [('pehchaan_id', 'PEHCHAAN ID'), ('name', 'Name'), ('number', 'No.'),
                     ('threat_level', 'Threat'), ('suspect_reason', 'Reason'),
                     ('case_reference', 'Case/FIR'), ('registration_status', 'Status')]
            widths = [55, 40, 25, 20, 55, 45, 37]
        else:
            cols = [('pehchaan_id', 'PEHCHAAN ID'), ('name', 'Name'), ('person_type', 'Type'),
                     ('number', 'No.'), ('details', 'Details'), ('registration_status', 'Status')]
            widths = [60, 45, 20, 28, 87, 37]
        return cols, [w * mm for w in widths]

    CS = ParagraphStyle('pp', fontName='Helvetica', fontSize=7, leading=9, wordWrap='LTR')
    CS_HDR = ParagraphStyle('pph', fontName='Helvetica-Bold', fontSize=7, leading=9,
                            wordWrap='LTR', textColor=colors.white)
    CS_PENDING = ParagraphStyle('ppp', fontName='Helvetica-Bold', fontSize=7, leading=9,
                                wordWrap='LTR', textColor=colors.HexColor('#DC2626'))

    def P(text, hdr=False): return Paragraph(str(text or ''), CS_HDR if hdr else CS)
    def cell(text, wrap):
        # A pending-registration placeholder is always shown in red, whether
        # or not its column normally wraps in a Paragraph.
        if text == PENDING_MARKER:
            return Paragraph(text, CS_PENDING)
        return P(text) if wrap else str(text)

    # ── logo header ──────────────────────────────────────────────────────────
    logo_cell = ''
    if os.path.isfile(_LOGO_PATH):
        logo_cell = Image(_LOGO_PATH, width=32 * mm, height=32 * mm, kind='proportional')

    from reportlab.lib.styles import ParagraphStyle as _PS
    title_style = _PS('th', fontName='Helvetica-Bold', fontSize=11, leading=13)
    sub_style   = _PS('ts', fontName='Helvetica',      fontSize=8,  leading=10,
                      textColor=colors.HexColor('#6B7280'))
    gen_style   = _PS('gs', fontName='Helvetica',      fontSize=7,  leading=9,  alignment=2,
                      textColor=colors.HexColor('#6B7280'))

    fline = _filters_line(filters)
    title_block = [
        Paragraph('CyberJoar PEHCHAAN', title_style),
        Paragraph(f'{title}  ·  {len(rows)} record(s)', sub_style),
    ]
    if fline:
        title_block.append(Paragraph(fline, sub_style))
    gen_block = Paragraph(
        f'Generated<br/>{_dt_12h(datetime.datetime.now())}', gen_style)

    logo_tbl = Table([[logo_cell, title_block, gen_block]],
                     colWidths=[36 * mm, avail_w - 36 * mm - 42 * mm, 42 * mm])
    logo_tbl.setStyle(TableStyle([
        ('VALIGN',       (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 2),
    ]))

    WRAP_COLS = {0, 1}  # PEHCHAAN ID, Name always wrap; Unit/Trade added below when present

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4),
                            leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=10 * mm, bottomMargin=10 * mm)
    story = [logo_tbl, Spacer(1, 4 * mm)]

    # Columns are computed per group (not once for the whole export) so a
    # grouped report — e.g. by Type — gives each section its own relevant
    # fields instead of a one-size-fits-all column set.
    for group_name, group_rows in _group_rows(rows, group_by):
        if group_by:
            grp_style = _PS('grp', fontName='Helvetica-Bold', fontSize=8, leading=10,
                            textColor=colors.HexColor('#374151'))
            story.append(Paragraph(f'{group_by}: {group_name}  ({len(group_rows)})', grp_style))
            story.append(Spacer(1, 2 * mm))

        present_types = {_person_type_of(r) for r in group_rows}
        mixed = len(present_types) > 1
        cols, col_widths = _cols_and_widths(present_types)
        wrap_cols = WRAP_COLS | {i for i, (k, _) in enumerate(cols)
                                  if k in ('unit', 'trade', 'vip_notes', 'suspect_reason', 'details')}

        def _cell_val(r, k):
            # Industrial Personnel show Trade; Non-Industrial show Designation;
            # Interns have neither, so fall back to Branch; Military show
            # Appointment — merged into one column, so it's never structurally
            # NA (one of these always applies). Fetched without `mixed` so the
            # Civilian-only NA-marking on 'trade' alone doesn't short-circuit a
            # Military row's real Appointment value.
            if k == 'trade':
                return _val(r, 'trade') or _val(r, 'appointment') or _val(r, 'branch')
            if k == 'details':
                # Mixed-type report: one merged column summarising whichever
                # track-specific fields apply to this row's own person_type.
                ptype = _person_type_of(r)
                if ptype == 'civilian':
                    return _val(r, 'trade') or _val(r, 'appointment') or _val(r, 'branch')
                if ptype == 'vip':
                    return _val(r, 'vip_category')
                if ptype == 'suspect':
                    parts = [p for p in (_val(r, 'threat_level'), _val(r, 'suspect_reason')) if p]
                    return ' — '.join(parts)
                return _val(r, 'appointment')
            return _val(r, k, mixed)

        hdr_row = [P(h, hdr=True) for _, h in cols]
        data_rows = []
        for r in group_rows:
            is_suspect = _person_type_of(r) == 'suspect'
            row_cells = []
            for i, (k, _) in enumerate(cols):
                v = _cell_val(r, k)
                if is_suspect and k in ('person_type', 'name') and v != PENDING_MARKER:
                    row_cells.append(Paragraph(str(v), CS_PENDING))
                else:
                    row_cells.append(cell(v, i in wrap_cols))
            data_rows.append(row_cells)

        tbl = Table([hdr_row] + data_rows, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(TableStyle([
            ('BACKGROUND',    (0, 0), (-1, 0), colors.HexColor(_PDF_DARK)),
            ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE',      (0, 0), (-1, -1), 7),
            ('FONTNAME',      (0, 1), (-1, -1), 'Helvetica'),
            ('GRID',          (0, 0), (-1, -1), 0.25, colors.HexColor(_PDF_MID)),
            ('ROWBACKGROUNDS',(0, 1), (-1, -1), [colors.white, colors.HexColor(_PDF_LIGHT)]),
            ('VALIGN',        (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING',   (0, 0), (-1, -1), 2),
            ('RIGHTPADDING',  (0, 0), (-1, -1), 2),
            ('TOPPADDING',    (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 5 * mm))

    doc.build(story)
    return out.getvalue()
