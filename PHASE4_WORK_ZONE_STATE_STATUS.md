# PHASE 4 — Working / Idle / Waiting state classification

**Date:** 2026-09-24
**Branch:** `fix/audit-findings`
**Builds on:** [PHASE1_MULTIMODEL_DETECTION_STATUS.md](PHASE1_MULTIMODEL_DETECTION_STATUS.md),
[PHASE2_ZONE_MARKING_STATUS.md](PHASE2_ZONE_MARKING_STATUS.md),
[PHASE3_INTERACTION_FLAGGING_STATUS.md](PHASE3_INTERACTION_FLAGGING_STATUS.md)

## State definition (reviewed and approved before implementation)

Per your original spec's instruction, the proposed definition was written up
in a plan file and approved via two confirmations before any code was
written: grace period = **15 seconds**, UI placement = **new dedicated
card** (not merged into Live Feed's per-worker row).

For each tracked worker, every tick:

- **WORKING** — inside a `Station` (Phase 2) **and** either (a) currently
  interacting with a relevant tool (Phase 3), **or** (b) an interaction
  ended within the last **15 seconds**.
- **IDLE** — inside a `Station`, neither condition above holds.
- **WAITING** — not inside any `Station` at all.

This is a new, additive 3-state taxonomy — distinct from and does not
touch the existing 6-state factory taxonomy
(`VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/ABSENT/UNKNOWN`) already shown in
the "Factory Activity State" card. Two of the state names happen to be
spelled identically across both systems (`IDLE`, `WAITING`) — handled by
keeping them in fully separate tables/endpoints/smoother instances end to
end so they can never mix.

## What was built

- **`classify_work_zone_state()`** (new pure function,
  `backend/services/interaction_tracker.py`) — the three-branch decision
  above, plus `InteractionTracker.last_active_ts(worker_track_id)`, a small
  addition that remembers when a worker was last seen interacting even
  after the interval closes, so the grace period has something to check
  against. Refactored out of `camera_service.py`/`pipeline.py` (which
  originally had the same logic duplicated inline) into this one shared,
  directly-testable function so the live and offline paths can't drift.
- **`WorkZoneStateIntervalRecord`** (new model, `backend/models.py`) — a
  separate table from `FactoryStateIntervalRecord`, deliberately not
  reused, for the name-collision reason above.
- **Smoothing** — a second, independent `FactoryStateSmoother` instance
  (not sharing state with the existing 6-state smoother), reused as-is
  rather than writing a new debounce class for one more 3-value enum.
- **Live wiring** (`backend/services/camera_service.py`): a new
  `_run_work_zone_state_cycle()`, run right after `_run_interaction_cycle`
  (the same accepted one-tick staleness already used everywhere else in
  this file). Persisted through the existing
  `_persist_intelligence_records`/`_run_analytics_cycle` extension point.
- **Offline wiring** (`backend/video_analysis/pipeline.py` + `writer.py`):
  mirrored — `work_zone_states.json` written only-when-non-empty, same
  convention as `interaction_events.json`.
- **New endpoints** (`backend/routers/intelligence.py`):
  - `GET /api/intelligence/work-zone-states` — most-recent state per
    worker, mirrors `current-states`'s own subquery pattern exactly.
  - `GET /api/intelligence/work-zone-analytics` — a small, **dedicated**
    aggregation (not routed through `factory_analytics.compute_analytics_snapshot`,
    whose `_STATE_TO_METRIC` map hardcodes the 6-state names and would have
    silently blended the two systems' `IDLE`/`WAITING` seconds together).
- **UI**: a new "Zone Work State" card on the Activity Dashboard,
  immediately after "Factory Activity State", same visual pattern (time
  breakdown + per-worker badges + unidentified-track count), clearly
  labeled so the two are never confused. Polls on the same 3s interval as
  the rest of the dashboard.

## A real bug found and fixed during live verification

Verifying `work-zone-analytics` against real inserted data initially
returned all zeros. Root cause: both this new endpoint and the
**pre-existing** `/api/intelligence/analytics` endpoint computed their
default "now" as `datetime.datetime.utcnow().timestamp()` — a naive UTC
datetime re-interpreted as local time by `.timestamp()`, which on this
machine (IST, UTC+5:30) silently shifts "now" **~5.5 hours into the past**.
Since intervals are persisted with real `time.time()` epoch values, every
default 24h-window query was quietly excluding the most recent ~5.5 hours
of data — a real, previously-undetected bug in existing code, not
something Phase 4 introduced (I mirrored the existing endpoint's own
pattern exactly, per the plan, which is how it surfaced).

Fixed both occurrences in `backend/routers/intelligence.py` to
`datetime.datetime.now(datetime.timezone.utc).timestamp()`. Re-verified:
`work-zone-analytics` now returns the exact inserted totals, and the
existing `/analytics` endpoint went from returning mostly zeros to
reflecting real historical activity — confirming this bug had been
silently degrading the existing dashboard's "Today" numbers before this
session. (A third occurrence in `backend/routers/reports.py:84` is a
relative cache-freshness check, not a window boundary — the same offset on
both sides of that comparison is harmless, so it was left alone.)

## Verification

- **Unit** (`tests/test_work_zone_state.py`, 8 new tests): all three states
  from `classify_work_zone_state` in isolation, the grace-period boundary
  (inclusive, confirmed as an explicit case since an off-by-one there would
  silently flip a worker to IDLE one tick early), plus two end-to-end tests
  driving a real `InteractionTracker` + `FactoryStateSmoother` pair through
  WORKING → grace → IDLE → WAITING and confirming a non-matching tool never
  reports WORKING.
- **Integration** (`tests/test_level14_backend_integration.py`, +2 tests):
  seeds a `WorkZoneStateIntervalRecord` **and** a same-time-window
  `FactoryStateIntervalRecord` with the literal state `"IDLE"`, and asserts
  the new analytics endpoint's `idle_time` reflects only the former —
  proving the two taxonomies never cross-contaminate. Plus a
  `WorkZoneStateIntervalRecord` DB round-trip test.
- Full `pytest tests/`: **348 passed, 1 skipped** (up from 338), both
  before and after the timezone fix above.
- **Live, against the real backend**: inserted a real `Station` and three
  real `WorkZoneStateIntervalRecord` rows for two synthetic workers
  (WORKING 60s / IDLE 180s for one, WAITING 100s for the other) directly
  into `instance/app.db`, then:
  - `GET /api/intelligence/work-zone-states` — correctly returned each
    worker's most-recent interval (worker A's IDLE row, not the earlier
    WORKING one; worker B's WAITING row).
  - `GET /api/intelligence/work-zone-analytics` — after the timezone fix,
    returned exactly `working_time: 60.0, idle_time: 180.0,
    waiting_time: 100.0, total_time: 340.0`, correctly split per worker
    with no cross-contamination.
  - Activity Dashboard, real browser: the new "Zone Work State" card
    rendered correctly — `WORKING 1 min`, `IDLE 3 min`, `WAITING 1m 40s`,
    `2 UNIDENTIFIED TRACKS` (both synthetic workers had no `person_id`) —
    placed cleanly after "Factory Activity State" with no overlap.
  - All synthetic data (station + 3 interval rows) deleted afterward;
    confirmed both endpoints return empty again. The real `instance/app.db`
    is otherwise unaffected.

## Known gaps

- Same offline-pipeline-output-not-surfaced-in-UI gap already documented in
  Phase 3 for `interaction_events.json` — `work_zone_states.json` has the
  same status (computed, written, not yet rendered in "Analyse Video").
  Not introduced by this phase, not fixed here since it wasn't asked for.
- The offline pipeline never force-closes a still-open interval at
  end-of-video (no `finalize()` call on the work-zone smoother) — this
  matches the existing 6-state system's own accepted limitation in the
  same file, not a new gap.

## Exit criteria — met

- [x] State definition proposed and approved by you before implementation.
- [x] Built additively — existing 6-state system untouched, proven via a
      dedicated cross-contamination test, not just asserted.
- [x] Persisted as closed intervals, smoothed against flapping, exposed via
      two new endpoints.
- [x] New dedicated UI card, confirmed placement, verified live in the
      browser with real inserted data end to end.
- [x] A real pre-existing bug (timezone-offset analytics window) found and
      fixed during verification, documented rather than glossed over.

**Resume point:** Phase 5 — not yet started, pending your go-ahead.
