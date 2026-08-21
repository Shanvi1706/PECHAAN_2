"""
Bulk xlsx import for civilian rosters.

Auto-detects one of four known HR spreadsheet formats by scanning each
sheet's first few rows for a distinctive set of column headers (the real
header row is rarely row 1 — these rosters have title rows, blank rows, etc.
above it), then maps each data row onto `Person` fields:

  Apprentice   — nominal roll of apprentices (Trade, Contract No, Mobile, …)
  Outsourcing  — token list of outsourced/contract staff (Token No, Location)
  IP RollReport — existing Industrial Personnel roster (T No., Trade, Group)
  NIP          — Non-Industrial Personnel roster (Service No, Designation,
                 NIPS Posted) — see `_parse_nip` for the messiest part: a
                 free-text Service No in wildly inconsistent formats and a
                 free-text Designation that needs fuzzy-matching onto our
                 fixed Designation Group / Designation pair.

Interns have no roster file and are never auto-detected — they're always
registered by hand through the normal Register form.

`personal_number` is deliberately mapped from whichever column is the real,
globally-unique identifier for that format — for Apprentices that's
**Contract No** (e.g. "CN112542561"), not "Token No" (a small sequential
row-counter reused on every roll, not a stable per-person ID) — and is
normalized (`id_utils.normalize_id`) the same way every time it's written,
whether from an import or a manual Register/Edit, so "P-5091" / "p 5091" /
"P5091" always end up stored identically.
"""
import datetime
import re

from .id_utils import normalize_id


# ── Header fingerprints (exact-normalized-token matching) ────────────────────
def _norm(value) -> str:
    """Lowercase + strip all non-alphanumerics, e.g. 'T No.' -> 'tno',
    'Candididate Name' -> 'candididatename' — tolerant of spacing/punctuation
    (and the source files' own typos) without needing per-typo special-casing."""
    return re.sub(r'[^a-z0-9]', '', str(value or '').lower())


APPRENTICE_KEYWORDS  = {'tokenno', 'contractno', 'registrationno', 'applicationcode'}
OUTSOURCING_KEYWORDS = {'tokenno', 'name', 'location', 'contract'}
OUTSOURCING_EXCLUDE  = {'trade', 'empname'}   # present in RollReport, never in the Outsourcing sheet
ROLLREPORT_KEYWORDS  = {'tno', 'empname', 'trade', 'doj', 'dor'}
NIP_KEYWORDS         = {'serviceno', 'designationtrade', 'employeename', 'nipsposted'}

MIN_HEADER_MATCH = 3     # minimum matched keywords to accept a header row
MAX_HEADER_SCAN_ROWS = 10  # real header rows in these files sit within the first ~4 rows

FORMAT_LABELS = {
    'apprentice':  'Apprentice Nominal Roll',
    'outsourcing': 'Outsourcing Token List',
    'rollreport':  'IP RollReport',
    'nip':         'NIP Roster',
}


def _header_row_values(ws, row_idx):
    return [c.value for c in ws[row_idx]]


def sniff_format(wb) -> dict | None:
    """Scan every sheet's first MAX_HEADER_SCAN_ROWS rows; return the
    (sheet, header_row, format) triple with the single highest keyword-match
    score across the whole workbook, or None if nothing scores >= MIN_HEADER_MATCH.
    Scoring per-sheet-per-row (not just per-sheet) is what lets a multi-sheet
    workbook like the Outsourcing file correctly pick its one per-person sheet
    ('2001') over the two project-level contract-summary sheets, which share
    no real header keywords with any known format."""
    best = None  # (score, sheet_name, header_row_idx, format_name)
    for ws in wb.worksheets:
        scan_rows = min(MAX_HEADER_SCAN_ROWS, ws.max_row or 0)
        for r in range(1, scan_rows + 1):
            raw = _header_row_values(ws, r)
            normset = {_norm(v) for v in raw if v not in (None, '')}
            if len(normset) < MIN_HEADER_MATCH:
                continue
            scores = {
                'apprentice':  len(APPRENTICE_KEYWORDS & normset),
                'rollreport':  len(ROLLREPORT_KEYWORDS & normset),
                'outsourcing': 0 if (OUTSOURCING_EXCLUDE & normset) else len(OUTSOURCING_KEYWORDS & normset),
                'nip':         len(NIP_KEYWORDS & normset),
            }
            for fmt, score in scores.items():
                if score >= MIN_HEADER_MATCH and (best is None or score > best[0]):
                    best = (score, ws.title, r, fmt)
    if best is None:
        return None
    return {'sheet': best[1], 'header_row': best[2], 'format': best[3]}


def _headers_found(wb, limit=5) -> list[dict]:
    """Diagnostic dump used when sniff_format() fails — shows the user what
    columns *were* found so they can see why nothing matched."""
    found = []
    for ws in wb.worksheets:
        scan_rows = min(MAX_HEADER_SCAN_ROWS, ws.max_row or 0)
        for r in range(1, scan_rows + 1):
            vals = [str(v).strip() for v in _header_row_values(ws, r) if v not in (None, '')]
            if len(vals) >= 3:
                found.append({'sheet': ws.title, 'row': r, 'headers': vals})
                break  # one candidate header row per sheet is enough for diagnostics
        if len(found) >= limit:
            break
    return found[:limit]


# ── Cell value coercion ───────────────────────────────────────────────────────
def _cell_to_str(value) -> str:
    if value is None:
        return ''
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime('%Y-%m-%d')
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def _header_map(ws, header_row_idx) -> dict:
    """{normalized_header_text: [column_index, ...]} — a list because some
    sheets have duplicate header text (Outsourcing's two 'Location' columns)."""
    m: dict[str, list[int]] = {}
    for c, value in enumerate(_header_row_values(ws, header_row_idx), start=1):
        if value in (None, ''):
            continue
        m.setdefault(_norm(value), []).append(c)
    return m


def _find_col(headers: dict, *substrings, exact: str | None = None) -> int | None:
    """First column whose normalized header == `exact`, or (if exact not given
    / not found) whose normalized header contains every one of `substrings`."""
    if exact is not None and exact in headers:
        return headers[exact][0]
    for norm, cols in headers.items():
        if substrings and all(s in norm for s in substrings):
            return cols[0]
    return None


def _find_cols(headers: dict, exact: str) -> list[int]:
    return list(headers.get(exact, []))


def _cell(ws, row, col) -> str:
    if col is None:
        return ''
    return _cell_to_str(ws.cell(row=row, column=col).value)


def _first_nonempty(ws, row, cols: list[int]) -> str:
    """Prefer the *last* column in `cols` that has a value (matches the real
    Outsourcing file, where the second 'Location' column — when present — has
    the fuller name), falling back to the first non-empty one otherwise."""
    vals = [_cell(ws, row, c) for c in cols]
    for v in reversed(vals):
        if v:
            return v
    return ''


# ── NIP designation fuzzy-matching ────────────────────────────────────────────
# Python-side mirror of frontend/src/personnelData.js's DESIGNATIONS_BY_GROUP —
# the backend can't import JS, so this must be kept in sync by hand whenever
# that list changes (both were last cross-checked against "NIP 20 Jul 2026.xlsx").
DESIGNATIONS_BY_GROUP = {
    'Administrative Staff': [
        'Office Superintendent', 'Clerk', 'LDC', 'UDC', 'Stenographer Grade-I',
        'Stenographer Grade-II', 'Foreman', 'Chargeman', 'Lab Assistant',
        'Civilian Motor Driver', 'Store Superintendent', 'Store Keeper',
        'Storeman', 'SNT', 'IHNT', 'Telephone Operator',
    ],
    'Technical Staff': [
        'Draughtsman', 'Draughtsman Grade', 'Surveyor', 'Fire Engine Driver',
        'Fireman', 'LHFire', 'MTS (Messenger)', 'Pharmacist',
    ],
    'Multi Tasking Staff (MTS)': [
        'Messenger', 'Orderly', 'Searcher', 'Safaiwala (Hospital)',
        'Safaiwala (Workshop)', 'Chowkidar', 'Gardener (MTS)',
    ],
    'NCUE Staff': ['Safaiwala', 'Mali', 'Cook', 'Barber', 'Tailor'],
    'Contract / Outsourced': ['Canteen Supervisor', 'Tea Vendor'],
}
GROUP_BY_DESIGNATION = {d: g for g, ds in DESIGNATIONS_BY_GROUP.items() for d in ds}
_ALL_DESIGNATIONS_NORM = {_norm(d): d for group_ds in DESIGNATIONS_BY_GROUP.values() for d in group_ds}

# Whole-string overrides for cases a generic strip/expand pass can't resolve
# safely (e.g. "Steno-I"/"Steno-II" both reduce to the same "stenographer" stem
# once the trailing grade suffix is stripped, so grade would be lost/ambiguous
# — these are matched as complete tokens before any stripping happens).
_DESIGNATION_FULL_SYNONYMS = {
    'stenoi': 'Stenographer Grade-I',
    'stenoii': 'Stenographer Grade-II',
    'mtsgardener': 'Gardener (MTS)',
}

# Substring expansions applied (in order) to the normalized text, so
# abbreviations resolve onto the curated list without one-off entries per
# format the abbreviation happens to appear in.
_DESIGNATION_EXPANSIONS = [
    ('safaiwali', 'safaiwala'),   # typo seen in real data
    ('supdt', 'superintendent'),
    ('optr', 'operator'),
    ('tele', 'telephone'),
    ('hosp', 'hospital'),
    ('wksp', 'workshop'),
    ('cmd', 'civilianmotordriver'),
]

_PT_SUFFIX_RE = re.compile(r'\s*\(?\s*pt[-\s]?i{1,3}\s*\)?\s*$', re.I)
_ROMAN_SUFFIX_RE = re.compile(r'[-\s]+i{1,3}$', re.I)


def match_designation(raw: str):
    """Resolve a free-text NIP Designation/Trade value onto our curated
    (Designation Group, Designation) pair. Returns (category, appointment) —
    appointment is the *canonical* designation on a match, or None on a miss
    (caller falls back to storing the raw text so nothing is silently lost)."""
    raw = (raw or '').strip()
    if not raw:
        return None, None

    full_key = _norm(raw)
    canonical = _DESIGNATION_FULL_SYNONYMS.get(full_key)

    if canonical is None:
        stripped = _PT_SUFFIX_RE.sub('', raw)
        stripped = _ROMAN_SUFFIX_RE.sub('', stripped).strip() or raw
        norm = _norm(stripped)
        for frm, to in _DESIGNATION_EXPANSIONS:
            norm = norm.replace(frm, to)

        canonical = _ALL_DESIGNATIONS_NORM.get(norm)
        if canonical is None:
            for canon_norm, canon_label in _ALL_DESIGNATIONS_NORM.items():
                if canon_norm in norm or (len(norm) >= 4 and norm in canon_norm):
                    canonical = canon_label
                    break

    if canonical is None:
        return None, None
    return GROUP_BY_DESIGNATION[canonical], canonical


# ── Per-format row parsers ─────────────────────────────────────────────────────
def _parse_apprentice(ws, header_row_idx):
    headers = _header_map(ws, header_row_idx)
    col_name         = _find_col(headers, 'candid', 'name')
    col_contract_no  = _find_col(headers, exact='contractno')
    col_trade        = _find_col(headers, exact='trade')
    col_sec          = _find_col(headers, exact='sec')
    col_gp           = _find_col(headers, exact='gp')
    col_mobile       = _find_col(headers, 'mobile') or _find_col(headers, 'phone') \
        or _find_col(headers, 'contact') or _find_col(headers, 'cell')
    col_end_date     = _find_col(headers, exact='contractenddate') or _find_col(headers, 'contract', 'end', 'date')

    rows, errors = [], []
    for r in range(header_row_idx + 1, (ws.max_row or header_row_idx) + 1):
        name = _cell(ws, r, col_name)
        if not name:
            continue  # blank trailing row
        contract_no = _cell(ws, r, col_contract_no)
        if not contract_no:
            errors.append({'row': r, 'name': name, 'reason': 'Missing Contract No (used as Personal Number) — row skipped'})
            continue
        rows.append({
            'name': name,
            'person_type': 'civilian',
            'personnel_class': 'Apprentice',
            'personal_number': normalize_id(contract_no),
            'trade': _cell(ws, r, col_trade),
            'section': _cell(ws, r, col_sec) or _cell(ws, r, col_gp),
            'phone': _cell(ws, r, col_mobile),
            'contract_end_date': _cell(ws, r, col_end_date),
        })
    return rows, errors


def _parse_outsourcing(ws, header_row_idx):
    headers = _header_map(ws, header_row_idx)
    col_name       = _find_col(headers, exact='name')
    col_token      = _find_col(headers, exact='tokenno')
    col_contract   = _find_col(headers, exact='contract')
    cols_location  = _find_cols(headers, 'location')
    col_phone      = _find_col(headers, 'mobile') or _find_col(headers, 'phone') \
        or _find_col(headers, 'contact') or _find_col(headers, 'cell')

    rows, errors = [], []
    for r in range(header_row_idx + 1, (ws.max_row or header_row_idx) + 1):
        name = _cell(ws, r, col_name)
        if not name:
            continue
        token = _cell(ws, r, col_token)
        if not token:
            errors.append({'row': r, 'name': name, 'reason': 'Missing Token No (used as Personal Number) — row skipped'})
            continue
        rows.append({
            'name': name,
            'person_type': 'civilian',
            'personnel_class': 'Outsourcing',
            'personal_number': normalize_id(token),
            'trade': _cell(ws, r, col_contract),   # Contract Type, reuses `trade`
            'section': _first_nonempty(ws, r, cols_location),  # relabeled "Location" in the UI
            'phone': _cell(ws, r, col_phone),
        })
    return rows, errors


def _parse_rollreport(ws, header_row_idx):
    headers = _header_map(ws, header_row_idx)
    col_name  = _find_col(headers, exact='empname')
    col_tno   = _find_col(headers, exact='tno')
    col_trade = _find_col(headers, exact='trade')
    col_group = _find_col(headers, exact='group')  # RollReport's "Group" = workshop section (WSG/QA/…),
                                                     # NOT our HQ/WM/PM `group_hq` — maps to `section`.
    col_phone = _find_col(headers, 'mobile') or _find_col(headers, 'phone') \
        or _find_col(headers, 'contact') or _find_col(headers, 'cell')

    rows, errors = [], []
    for r in range(header_row_idx + 1, (ws.max_row or header_row_idx) + 1):
        name = _cell(ws, r, col_name)
        if not name:
            continue
        tno = _cell(ws, r, col_tno)
        if not tno:
            errors.append({'row': r, 'name': name, 'reason': 'Missing T No. (used as Personal Number) — row skipped'})
            continue
        rows.append({
            'name': name,
            'person_type': 'civilian',
            'personnel_class': 'IP',
            'personal_number': normalize_id(tno),
            'trade': _cell(ws, r, col_trade),
            'section': _cell(ws, r, col_group),
            'phone': _cell(ws, r, col_phone),
        })
    return rows, errors


def _parse_nip(ws, header_row_idx):
    headers = _header_map(ws, header_row_idx)
    col_service_no = _find_col(headers, exact='serviceno')
    col_designation = _find_col(headers, 'designation') or _find_col(headers, 'trade')
    col_name = _find_col(headers, exact='employeename')
    col_first = _find_col(headers, exact='firstname')
    col_middle = _find_col(headers, exact='middlename')
    col_last = _find_col(headers, exact='lastname')
    col_group = _find_col(headers, exact='group')       # workshop-section code -> our `section`
    col_nips_posted = _find_col(headers, 'nipsposted')   # HQ/WM/PM/ADM-style -> our `group_hq`
    col_phone = _find_col(headers, 'mobile') or _find_col(headers, 'phone') \
        or _find_col(headers, 'contact') or _find_col(headers, 'cell')  # not present today — future-proofed

    rows, errors = [], []
    for r in range(header_row_idx + 1, (ws.max_row or header_row_idx) + 1):
        name = _cell(ws, r, col_name)
        if not name:
            first = _cell(ws, r, col_first)
            middle = _cell(ws, r, col_middle)
            last = _cell(ws, r, col_last)
            name = ' '.join(p for p in (first, middle, last) if p)
        if not name:
            continue  # blank trailing row

        raw_number = _cell(ws, r, col_service_no)
        personal_number = normalize_id(raw_number) if raw_number and raw_number.strip().upper() != 'NYA' else None

        category = appointment = None
        raw_designation = _cell(ws, r, col_designation)
        if raw_designation:
            category, appointment = match_designation(raw_designation)

        row = {
            'name': name,
            'person_type': 'civilian',
            'personnel_class': 'NIP',
            'section': _cell(ws, r, col_group),
            'group_hq': _cell(ws, r, col_nips_posted),
            'phone': _cell(ws, r, col_phone),
        }
        if personal_number:
            row['personal_number'] = personal_number
        if category:
            row['category'] = category
        if appointment:
            row['appointment'] = appointment
        elif raw_designation:
            row['appointment'] = raw_designation  # unmatched — kept visible, flagged below
            errors.append({'row': r, 'name': name, 'reason': f'Designation "{raw_designation}" needs manual Designation Group — row still imported', 'warning': True})
        rows.append(row)
    return rows, errors


_PARSERS = {
    'apprentice':  _parse_apprentice,
    'outsourcing': _parse_outsourcing,
    'rollreport':  _parse_rollreport,
    'nip':         _parse_nip,
}


# ── Parse + DB matching ────────────────────────────────────────────────────────
def _parse_file(file_bytes: bytes):
    """Returns (format_name | None, sheet_name | None, rows, errors,
    headers_found_for_diagnostics)."""
    from openpyxl import load_workbook
    from io import BytesIO
    wb = load_workbook(BytesIO(file_bytes), data_only=True)
    match = sniff_format(wb)
    if match is None:
        return None, None, [], [], _headers_found(wb)
    ws = wb[match['sheet']]
    rows, errors = _PARSERS[match['format']](ws, match['header_row'])
    return match['format'], match['sheet'], rows, errors, []


def _lookup_existing(db, personnel_class: str, personal_number: str | None):
    """NIP rows can have no Service No at all (blank, or the literal 'NYA'
    placeholder) — `personal_number` is None in that case. Must bail out
    before the query, not just pass None through: SQLAlchemy turns
    `Person.personal_number == None` into `IS NULL`, which would match the
    *first* existing person with no personal_number on file and silently
    overwrite their unrelated record."""
    if not personal_number:
        return None
    from ..models import Person
    return (
        db.query(Person)
        .filter(
            Person.person_type == 'civilian',
            Person.personnel_class == personnel_class,
            Person.personal_number == personal_number,
        )
        .first()
    )


def preview_import(file_bytes: bytes, db) -> dict:
    """Read-only — does not write to the DB. Classifies each parsed row as
    create/update against what's already there."""
    fmt, sheet, rows, errors, headers_found = _parse_file(file_bytes)
    if fmt is None:
        return {
            'format_detected': None,
            'sheet_used': None,
            'total_rows': 0,
            'will_create': 0,
            'will_update': 0,
            'errors': [],
            'sample': [],
            'headers_found': headers_found,
        }

    will_create = will_update = 0
    for row in rows:
        existing = _lookup_existing(db, row['personnel_class'], row.get('personal_number'))
        row['_action'] = 'update' if existing else 'create'
        if existing:
            will_update += 1
        else:
            will_create += 1

    return {
        'format_detected': FORMAT_LABELS[fmt],
        'sheet_used': sheet,
        'total_rows': len(rows) + len(errors),
        'will_create': will_create,
        'will_update': will_update,
        'errors': errors[:50],
        'sample': rows[:10],
        'headers_found': [],
    }


def commit_import(file_bytes: bytes, db) -> dict:
    """Writes to the DB in one transaction. Existing matches (by
    personal_number + personnel_class) are updated in place — Trade/Section/
    Phone/etc. refreshed from the file, embeddings and PEHCHAAN ID sequence
    number always left untouched. New rows are created exactly like the
    normal Register flow (same `build_pehchaan_id` call)."""
    from ..models import Person
    from .pehchaan_id import build_pehchaan_id

    fmt, sheet, rows, errors, _ = _parse_file(file_bytes)
    if fmt is None:
        return {'created': 0, 'updated': 0, 'errors': [{'reason': 'Unrecognized spreadsheet format — nothing imported'}]}

    created = updated = 0
    row_errors = list(errors)
    for row in rows:
        try:
            existing = _lookup_existing(db, row['personnel_class'], row.get('personal_number'))
            if existing:
                for k, v in row.items():
                    if k.startswith('_') or not hasattr(Person, k):
                        continue
                    if v:  # never blank out an existing value with an empty imported cell
                        setattr(existing, k, v)
                updated += 1
            else:
                data = {k: v for k, v in row.items() if hasattr(Person, k)}
                new_person = Person(**data)
                db.add(new_person)
                db.flush()  # assigns new_person.id within the same transaction
                new_person.pehchaan_id = build_pehchaan_id(new_person)
                created += 1
        except Exception as e:
            row_errors.append({'name': row.get('name'), 'reason': str(e)})

    db.commit()
    return {'created': created, 'updated': updated, 'errors': row_errors}
