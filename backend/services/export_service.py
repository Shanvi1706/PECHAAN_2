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
