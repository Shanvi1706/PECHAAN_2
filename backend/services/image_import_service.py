"""
Photo bulk-import pipeline — accepts folder-picker uploads and/or ZIP files
(single or multiple, single- or multi-person per zip), stages them under a
per-job directory, groups the staged tree into one group per person, extracts
every plausible identifier from container/subfolder names (never leaf image
filenames — those carry no ID info, only noise), and matches each group
against stored persons using the same `normalize_id`/`digits_only` rules the
xlsx importer uses when *writing* those fields, so formatting differences
between a roster cell and a folder/zip name never cause a false miss.

Runs as a background job (see main.py's `/persons/import/images/jobs`
endpoints): staging, extraction, matching and embedding all happen off the
request thread, with progress written to a JSON file after each group so a
page refresh mid-import doesn't lose state.

Real-world messiness this is designed against (confirmed by directly
inspecting the user's actual zip data):
  - Filenames mix phone + token number in any order, with junk words
    ('Mo.', 'Token No', 'tokan number' [sic]) and separators (spaces, parens,
    braces, commas, dashes) — extraction tries every candidate, not just one.
  - The only reliable ID can be in an *inner* subfolder name, not the outer
    zip name (e.g. `token nu,(36).zip` -> internal folder
    `employee nu. (9917145461) token,(36)/`).
  - Some zips are flat (images with no subfolder); some contain several
    named subfolders, each a different person.
  - macOS zips carry `__MACOSX/` junk and `._*` resource-fork files.
  - Near-duplicate zips for the same person (e.g. two uploads of the same
    folder) must resolve to the same person and just add more embeddings,
    not error.
"""
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from .id_utils import normalize_id, digits_only

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.heic', '.heif'}

_PHONE_RE = re.compile(r'\b\d{10}\b')
_ALNUM_TOKEN_RE = re.compile(r'[A-Za-z]{1,4}-?\d{1,6}')
_SHORT_NUMERIC_RE = re.compile(r'\d{2,6}')


# ── Staging ────────────────────────────────────────────────────────────────
def _is_junk_name(name: str) -> bool:
    return name.startswith('._') or name == '.DS_Store'


def _sanitize_part(name: str) -> str:
    """Windows silently mangles path components with trailing spaces/dots
    (real zips in this dataset have folder names like '9917534157 (2066) '),
    which desyncs pathlib's view of the filesystem from what actually got
    created — strip them so every path segment we construct is one Windows
    will resolve consistently."""
    return name.strip().rstrip('.') or '_'


def stage_zip(raw_dir: Path, zip_filename: str, zip_bytes: bytes):
    """Extract one uploaded zip into raw_dir/<zip-name-without-extension>/,
    filtering macOS junk. Each zip becomes its own top-level item under
    raw_dir, so multiple zips in one job never mix their contents."""
    container_name = _sanitize_part(Path(zip_filename).stem)
    dest = raw_dir / container_name
    n = 1
    while dest.exists():
        n += 1
        dest = raw_dir / f'{container_name} ({n})'
    dest.mkdir(parents=True, exist_ok=True)

    tmp_zip = raw_dir / f'__upload_{container_name}_{int(time.time() * 1000)}.zip'
    tmp_zip.write_bytes(zip_bytes)
    try:
        with zipfile.ZipFile(tmp_zip) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                raw_parts = [p for p in info.filename.replace('\\', '/').split('/') if p]
                if not raw_parts or '__MACOSX' in raw_parts or _is_junk_name(raw_parts[-1]):
                    continue
                parts = [_sanitize_part(p) for p in raw_parts[:-1]] + [raw_parts[-1]]
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, 'wb') as out:
                    shutil.copyfileobj(src, out)
    finally:
        tmp_zip.unlink(missing_ok=True)


def stage_picker_file(raw_dir: Path, rel_path: str, content: bytes):
    """Stage one file from a `webkitdirectory` folder-picker upload.
    `rel_path` is the browser's `webkitRelativePath`, e.g.
    'PhotosRoot/9876543210/photo.jpg' — the first segment becomes the single
    top-level item under raw_dir, so a folder-of-folders lands exactly like a
    single extracted zip would."""
    raw_parts = [p for p in rel_path.replace('\\', '/').split('/') if p]
    if not raw_parts or '__MACOSX' in raw_parts or _is_junk_name(raw_parts[-1]):
        return
    parts = [_sanitize_part(p) for p in raw_parts[:-1]] + [raw_parts[-1]]
    target = raw_dir.joinpath(*parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


# ── Candidate extraction ─────────────────────────────────────────────────────
def extract_candidates(text: str) -> list[str]:
    """Ordered, deduped, normalized ID candidates found in a container name
    (zip filename or folder name) — phone numbers first (highest
    confidence), then alnum tokens (P-5223, A89, CN102573585-style), then any
    remaining short bare numeric run. Never called on leaf image filenames —
    their embedded digits (dates, camera-generated ids) are noise, not IDs."""
    if not text:
        return []
    candidates: list[str] = []
    seen: set[str] = set()

    def add(v: str):
        n = normalize_id(v)
        if n and n not in seen:
            seen.add(n)
            candidates.append(n)

    for m in _PHONE_RE.finditer(text):
        add(m.group())
    remaining = _PHONE_RE.sub(' ', text)

    for m in _ALNUM_TOKEN_RE.finditer(remaining):
        add(m.group())
    remaining2 = _ALNUM_TOKEN_RE.sub(' ', remaining)

    for m in _SHORT_NUMERIC_RE.finditer(remaining2):
        add(m.group())

    return candidates


# ── Grouping (C.3) ────────────────────────────────────────────────────────────
def _child_dirs(d: Path) -> list[Path]:
    return sorted(
        (p for p in d.iterdir() if p.is_dir() and p.name != '__MACOSX' and not _is_junk_name(p.name)),
        key=lambda p: p.name.lower(),
    )


def _child_images(d: Path) -> list[Path]:
    return sorted(
        (p for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS and not _is_junk_name(p.name)),
        key=lambda p: p.name.lower(),
    )


def _group_dir(name_chain: list[str], d: Path) -> list[dict]:
    """One recursive step of the grouping rule:
      - no subfolders            -> one group, corpus = full name chain
      - exactly one subfolder    -> recurse with the chain extended (corpus
                                     accumulates container name + subfolder name)
      - multiple subfolders      -> one group per subfolder, corpus reset to
                                     just that subfolder's own name (the
                                     parent name isn't specific to any one)
    Applied recursively, so arbitrarily nested single-subfolder chains (e.g.
    zip -> one folder -> one folder -> photos) still accumulate correctly."""
    subdirs = _child_dirs(d)
    images = _child_images(d)
    groups: list[dict] = []

    if not subdirs:
        if images:
            groups.append({'display_name': '/'.join(name_chain), 'candidates': extract_candidates(' '.join(name_chain)), 'images': images})
        return groups

    if len(subdirs) == 1:
        groups.extend(_group_dir(name_chain + [subdirs[0].name], subdirs[0]))
    else:
        for sub in subdirs:
            groups.extend(_group_dir([sub.name], sub))

    if images:
        # Stray images alongside subfolder(s) — their own group, own corpus.
        groups.append({'display_name': '/'.join(name_chain), 'candidates': extract_candidates(' '.join(name_chain)), 'images': images})

    return groups


def build_groups(raw_dir: Path) -> list[dict]:
    """Top-level entry point: one group per top-level staged item (each zip,
    or the single picked root folder), each recursively split per the rule
    above so multi-person zips resolve into one group per person. A
    top-level item that yields zero groups (e.g. a zip containing only a PDF
    token slip, no photos — a real case in this dataset) still gets a
    zero-photo placeholder group, so it's reported rather than silently
    vanishing from the results."""
    groups: list[dict] = []
    if not raw_dir.exists():
        return groups
    for top in sorted(raw_dir.iterdir(), key=lambda p: p.name.lower()):
        if not top.is_dir() or top.name == '__MACOSX' or _is_junk_name(top.name):
            continue
        top_groups = _group_dir([top.name], top)
        if not top_groups:
            top_groups = [{'display_name': top.name, 'candidates': extract_candidates(top.name), 'images': []}]
        groups.extend(top_groups)
    return groups


# ── Matching (C.4) ────────────────────────────────────────────────────────────
def build_person_index(db) -> dict:
    """Load every person's identifiers once per job (not once per group) —
    cheap for a directory this size and avoids N queries per group."""
    from ..models import Person

    by_number: dict[str, object] = {}
    by_phone_digits: dict[str, object] = {}
    by_number_digits: dict[str, object] = {}

    for p in db.query(Person).all():
        if p.personal_number:
            by_number.setdefault(normalize_id(p.personal_number), p)
            d = digits_only(p.personal_number)
            if d:
                # Strip leading zeros before keying — prefixed formats like
                # Outsourcing's '0S2069' reduce (after stripping the letter)
                # to '02069', but a filename candidate '2069' has no way to
                # know that leading zero belongs to the prefix, not the
                # number. '0123' and '123' are the same real-world number
                # anyway, so collapsing them is safe.
                by_number_digits.setdefault(d.lstrip('0') or '0', p)
        if p.phone:
            d = digits_only(p.phone)
            if d:
                by_phone_digits.setdefault(d, p)

    return {'by_number': by_number, 'by_phone_digits': by_phone_digits, 'by_number_digits': by_number_digits}


def match_group(candidates: list[str], index: dict):
    """Try every candidate (already normalize_id()'d by extract_candidates).
    Tier 1: exact match against personal_number, then phone (digits-only).
    Tier 2 (numeric candidates, >=3 digits): digit-only-core match against
    personal_number — lets a bare '2069' match a stored '0S2069' without
    knowing the prefix convention, while equality (not substring) keeps it
    safe from false positives.
    Returns (person | None, status) where status is 'matched' (all resolving
    candidates agree on one person), 'ambiguous' (different candidates
    resolved to different people — never guess), or 'unmatched'."""
    resolved: dict[int, object] = {}

    for cand in candidates:
        person = index['by_number'].get(cand)
        digits = digits_only(cand)
        if person is None and digits:
            person = index['by_phone_digits'].get(digits)
        if person is None and len(digits) >= 3:
            person = index['by_number_digits'].get(digits.lstrip('0') or '0')
        if person is not None:
            resolved.setdefault(person.id, person)

    if not resolved:
        return None, 'unmatched'
    if len(resolved) > 1:
        return None, 'ambiguous'
    return next(iter(resolved.values())), 'matched'


# ── Job orchestration ─────────────────────────────────────────────────────────
def job_dir(jobs_root: Path, job_id: str) -> Path:
    return jobs_root / job_id


def write_progress(jd: Path, data: dict):
    tmp = jd / 'progress.json.tmp'
    tmp.write_text(json.dumps(data), encoding='utf-8')
    tmp.replace(jd / 'progress.json')


def read_progress(jd: Path) -> dict | None:
    f = jd / 'progress.json'
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None


def run_job(jd: Path, db_session_factory, skip_if_has_photos: bool = True):
    """Runs synchronously on a background thread (see main.py). Walks the
    staged tree, matches each group, extracts embeddings for matches via
    `embedding_service.process_embedding_bytes`, and writes progress after
    every group so `GET .../jobs/{id}` always has something current to
    report."""
    from .embedding_service import process_embedding_bytes

    raw_dir = jd / 'raw'
    db = db_session_factory()
    try:
        groups = build_groups(raw_dir)
        index = build_person_index(db)

        results: list[dict] = []
        write_progress(jd, {'status': 'running', 'processed': 0, 'total': len(groups), 'results': []})

        any_accepted = False
        for i, group in enumerate(groups):
            entry = {
                'group': group['display_name'],
                'candidates_tried': group['candidates'],
                'photo_count': len(group['images']),
            }

            if not group['images']:
                entry.update(status='no_photos_found', reason='No recognizable photo files found (only non-image files, e.g. a PDF token slip)')
                results.append(entry)
                write_progress(jd, {'status': 'running', 'processed': i + 1, 'total': len(groups), 'results': results})
                continue

            person, status = match_group(group['candidates'], index)

            if status == 'matched':
                from ..models import FaceEmbedding
                already_has_photos = db.query(FaceEmbedding).filter(FaceEmbedding.person_id == person.id).count() > 0
                if skip_if_has_photos and already_has_photos:
                    entry.update(status='skipped', person_name=person.name, person_id=person.id,
                                 reason='Already has photos')
                else:
                    file_items = [(p.name, p.read_bytes()) for p in group['images']]
                    emb_result = process_embedding_bytes(db, person.id, file_items)
                    if emb_result['accepted'] > 0:
                        any_accepted = True
                    entry.update(status='matched', person_name=person.name, person_id=person.id,
                                 accepted=emb_result['accepted'], rejected=emb_result['rejected'],
                                 reasons=emb_result['reasons'])
            elif status == 'ambiguous':
                entry.update(status='ambiguous', reason='Multiple different people matched different candidates in this group — skipped rather than guessing')
            else:
                entry.update(status='unmatched', reason='No person found with a matching Personal Number or Phone')

            results.append(entry)
            write_progress(jd, {'status': 'running', 'processed': i + 1, 'total': len(groups), 'results': results})

        if any_accepted:
            try:
                from .camera_service import get_camera_manager
                get_camera_manager().refresh()
            except Exception:
                pass

        write_progress(jd, {'status': 'done', 'processed': len(groups), 'total': len(groups), 'results': results})
    except Exception as e:
        write_progress(jd, {'status': 'error', 'error': str(e), 'processed': 0, 'total': 0, 'results': []})
    finally:
        db.close()
        shutil.rmtree(raw_dir, ignore_errors=True)
