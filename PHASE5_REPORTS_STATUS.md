# PHASE 5 — Reports: working/idle/waiting + interaction data

**Date:** 2026-09-24
**Branch:** `fix/audit-findings`
**Builds on:** [PHASE1](PHASE1_MULTIMODEL_DETECTION_STATUS.md),
[PHASE2](PHASE2_ZONE_MARKING_STATUS.md),
[PHASE3](PHASE3_INTERACTION_FLAGGING_STATUS.md),
[PHASE4](PHASE4_WORK_ZONE_STATE_STATUS.md).
This was the final phase per your original spec — see the closing
5-phase summary below.

## What this phase did

Surfaced Phase 4's WORKING/IDLE/WAITING zone classification and Phase 3's
tool-interaction data across every report type in the app, per person,
aggregated for the report period, in every format each report already
supports — item 1's own required first step (a per-report-type proposal
before implementing) was done via two Explore agents' full reads of both
report files, then confirmed with you via three questions before any
code was written.

## Scope confirmed with you

1. **Both files** — `reports.py`'s attendance/premises system AND
   `activity.py`'s export()/person_report() (Phase 3's own reports).
2. **Everything in reports.py** — including the premises family and
   `/late-fee-summary`, not scoped down to just attendance.
3. **Extended Idle threshold = 5 minutes**, matching the Activity
   Dashboard's own existing "Long Idle >5m" bucket.

## What was built

- **`backend/services/work_zone_report_data.py`** (new) — the one shared
  aggregator both routers import: `get_work_zone_summary_by_person()`
  (per-person WORKING/IDLE/WAITING totals + tool labels + interaction
  count + derived flags, one query per table, not per-row),
  `get_current_work_zone_state_by_person()` (live most-recent-state
  snapshot), `build_work_zone_summary_sentence()` (the natural-language
  line). Two flags: **Extended Idle** (zone-idle ≥ 5 min) and **No
  Interaction** (had zone presence but zero recorded tool interactions
  the whole period) — a person can have both, either, or neither.
- **`backend/routers/reports.py`** — a single `_attach_work_zone_data()`
  helper called once inside `_calc_attendance()` and `_query_premises()`
  (their existing per-person `records`/`employees` lists already carry
  `person_id`), so all 9 of their downstream callers picked up the new
  fields for free: `/attendance`, `/attendance/download` (+columns),
  `/attendance/download/pdf` (+"Zone Flags" column), `/attendance/monthly`
  (+download), `/late-fee-summary`, `/premises` (+download, +pdf).
  `/attendance/person-detail/pdf` additionally gets the natural-language
  summary line and a "Zone Work State" KPI block. `/inside-premises` (a
  live snapshot, not a range) gets a `current_zone_state` field instead
  via the separate live-lookup function.
- **`backend/routers/activity.py`**:
  - `export()` — a per-row **Zone State** column (whichever
    WORKING/IDLE/WAITING interval overlaps that log segment's own time
    window, same interval-overlap technique Phase 3 already used for
    tool flags) plus **Extended Idle**/**No Interaction** appended to the
    existing `Flags` column from one whole-range summary query.
  - `person_report()` — a new "Zone Work State" section (KPI row +
    flags) and the natural-language summary line, in all three formats.
- **`backend/services/export_service.py`** — `person_activity_report_pdf/csv/xlsx`
  gained `work_zone_totals=None, summary_text=None` (same
  backward-compatible-default pattern Phase 3 used for `tool_interactions`).

## A real bug found and fixed during verification

`activity_log_to_pdf()`'s column-width table (`export()`'s PDF) had a
hardcoded 11-column width array — adding the new "Zone State" column made
it 12 columns, and reportlab silently mismatched widths, producing
overlapping text in the rendered PDF the first time I generated it live.
Fixed the width array (still summing to the same 277mm) and widened
`WRAP_COLS` to also wrap the Flags column, since Phase 5's longer
combined flag strings ("Tool: wrench, Extended Idle") make overflow more
likely than the short "Smoking"/"Long Idle" flags this table originally
carried. Re-verified visually — clean, properly bordered columns.

## Verification

- **Unit** (`tests/test_work_zone_report_data.py`, 10 new tests): totals
  and tool-label aggregation, missing-person defaults to empty (not an
  error), the 5-minute Extended-Idle boundary (inclusive), the
  No-Interaction flag requiring actual zone presence (not just being
  tracked), a person having both/neither flag, live current-state lookup,
  and the summary sentence both with and without a fixed shift length.
- **Integration** (`tests/test_phase5_report_integration.py`, 6 new
  tests, real FastAPI `TestClient` + in-memory DB): seeded a real
  `Person` + `WorkZoneStateIntervalRecord` + `InteractionEventRecord`
  rows, hit `/api/activity/export`, `/api/activity/person/{id}/report`,
  `/api/reports/attendance/download`, `/api/reports/premises/download`,
  `/api/reports/inside-premises` for real — confirmed the new
  columns/fields appear with correct values, and confirmed a person with
  **no** zone activity (the common case) renders zero defaults, not a
  missing key or a crash.
- Full `pytest tests/`: **364 passed, 1 skipped** (up from 348).
- **Live, against the real backend and every touched format**: inserted
  a real `Station`, `Person`, `ActivityLog`, two `WorkZoneStateIntervalRecord`
  rows (WORKING 10m, IDLE 10m), an `InteractionEventRecord` (wrench), and
  a `DetectionLog` ping into `instance/app.db`, then fetched and visually
  inspected every touched endpoint in every format it supports:
  `/api/activity/export` (CSV + PDF), `/api/activity/person/{id}/report`
  (CSV + PDF), `/api/reports/attendance/download` (CSV + PDF),
  `/api/reports/attendance/monthly` (+download), `/api/reports/premises/download`
  (CSV + PDF), `/api/reports/inside-premises`, `/api/reports/late-fee-summary`,
  `/api/reports/attendance/person-detail/pdf`. Every one showed the
  correct WORKING/IDLE/WAITING totals, the "Extended Idle" flag, the tool
  label, and the natural-language summary sentence — including the PDF
  bug above, caught and fixed before being called done. All synthetic
  data deleted afterward; confirmed every endpoint returns to empty.

## Known gaps

- The natural-language summary's "worked X of Y" figure stays anchored
  to the existing `ActivityLog`-based total (not the new zone data) for
  `person_report()`, since that's the number attendance/payroll already
  relies on elsewhere — the zone idle time and tool list are reported as
  supplementary detail. `/attendance/person-detail/pdf`'s version uses
  the actual shift length as the denominator instead, since that's
  already a query param there. This is a deliberate design choice, not
  an oversight — flag it if you'd rather the zone data drive the headline
  number.
- `/late-fee-summary` only lists people with a nonzero fine (its own
  pre-existing filter) — someone with zone activity but no late fee
  won't show their zone data there, only in the attendance/premises
  reports. Not a Phase 5 regression, just that endpoint's existing scope.

## Exit criteria — met

- [x] Every report type in `reports.py` inventoried and a per-type
      proposal shown to you before implementing (item 1).
- [x] Full/all-person report gets working/idle/waiting time + flags per
      person, aggregated for the period (item 2) — in both files.
- [x] Individual report gets a natural-language summary + detailed
      breakdown (item 3).
- [x] Consistent presentation across CSV/PDF/XLSX/JSON everywhere the
      data was added (item 4).
- [x] A real bug found live, fixed, and disclosed rather than glossed
      over.
