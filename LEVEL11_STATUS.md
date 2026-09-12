# LEVEL 11 — Analytics & Productivity Layer

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL10_STATUS.md](LEVEL10_STATUS.md)

## What this level actually did

The roadmap's goal: "turn intervals into operational metrics." Exit
criteria: "all metrics are derived from timestamped intervals and can
be reproduced from stored events"; "do not calculate productivity from
raw frame counts."

**Reading "stored events" against the rest of the roadmap**: Level 14
explicitly owns adding real DB-backed "activity intervals," "state
transitions," and "analytics" resources, with its own exit criterion
about surviving a backend restart — if Level 11 already persisted
everything, Level 14 would have nothing left to add. "Reproduced from
stored events" is read here as a *structural* property, the same way
Level 8's "operate from cached features" exit criterion was satisfied
by writing pure functions over already-materialized data rather than
building new persistence. Every metric in this level is a deterministic
function of already-captured interval/event lists; "do not calculate
from raw frame counts" is the actual operative constraint, satisfied by
construction — every metric sums a `duration` field, never counts
ticks. Real DB persistence of these lists stays deferred to Level 14.

**The real gap this level had to fill first**: no tracker before this
level kept a *history* of closed intervals except `ContactEventTracker`
(Level 5), whose `_closed` dict already retains every finished contact
interval. `FactoryStateSmoother` (Level 10) and `StationDwellTracker`
(Level 7) only ever exposed the *current* open interval — the moment a
worker's state or station changed, the old interval's data was simply
gone. Computing "value-added time" or "station utilization" as a total
needed a history of closed intervals, so this level adds that capture,
additively, to both — non-breaking (existing method signatures/return
values unchanged; re-ran Levels 7 and 10's own tests to confirm).

## What was built

- **`FactoryStateSmoother.update()`** (Level 10, additive) — a new
  `closed_interval` key in the result dict: `None` on every tick except
  the one where a transition is actually confirmed, when it holds
  `{worker_track_id, state, start_ts, end_ts, duration}` for the
  interval that just ended. Correctly backdated for every transition
  path (hysteresis confirm, ABSENT immediate, UNKNOWN degrade) —
  verified directly against each path.
- **`StationDwellTracker`** (Level 7, additive) — a new
  `pop_closed_visits()` method: internally retains each station visit
  that closes (the same instant dwell resets to 0, unchanged behavior)
  and drains/returns them. `update()`'s existing signature and float
  return value are completely unchanged.
- **`backend/services/factory_analytics.py`** (new, shared) — pure
  functions over already-captured lists:
  - `compute_activity_time_breakdown` / `compute_worker_activity_distribution`
    — value-added/necessary-NVA/waiting/idle/absent/unknown time,
    totalled and per-worker, from factory-state closed intervals.
  - `compute_station_utilization` — per-station total occupied time,
    from `StationDwellTracker`'s closed visits (a real physical-
    presence metric, deliberately independent of activity state).
  - `compute_cycle_duration` — per-station count/avg/median duration of
    `VALUE_ADDED` intervals attributed to that station (an *empirical*
    cycle-time estimate, distinct from Level 7's *configured*
    `Station.cycle_seconds`).
  - `compute_bottleneck_candidates` — stations ranked by total
    `WAITING` time, descending; a simple heuristic surfacing (the
    roadmap says "candidates," not a predictive model — consistent with
    every prior level's "build the minimum, defer heavier methods").
  - `compute_interaction_counts` / `compute_object_interaction_duration`
    — counts and total/avg duration of `ContactEventTracker`'s closed
    contact events.
  - `compute_analytics_snapshot` — composes all of the above; the exit
    criterion made concrete (pure, deterministic, reproducible given
    the same three input lists).
- **Wired into both pipelines identically**, right after
  `_run_factory_state_smoothing_cycle`: a new `_run_analytics_cycle`
  that (1) tags each just-closed factory-state interval with the
  worker's *current* station_id (a snapshot at closure time — an
  honest approximation, documented below) and appends it to a bounded
  `deque(maxlen=500)`; (2) drains `StationDwellTracker`'s newly-closed
  visits into a second bounded deque; (3) calls
  `compute_analytics_snapshot(...)` with those two histories plus
  `ContactEventTracker.live_events(now)` (already the correct,
  non-mutating read Level 5 designed for exactly this), exposing
  `live_analytics`/`latest_analytics`.

## Files changed

- `backend/services/factory_analytics.py` (new)
- `backend/services/factory_state_smoother.py` (+additive `closed_interval` field on `update()`'s result)
- `backend/services/station_context.py` (+additive `pop_closed_visits()` on `StationDwellTracker`)
- `backend/services/camera_service.py` (+`_run_analytics_cycle`, bounded interval/visit histories, `live_analytics`)
- `backend/video_analysis/pipeline.py` (+`_run_analytics_cycle`, bounded interval/visit histories, `latest_analytics`)
- `tests/test_level11_analytics.py` (new)
- `LEVEL11_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **Tool-vs-workpiece interaction duration is not split** — the
  roadmap's finer-grained metric needs a real join between a
  `ContactEvent` (Level 5) and a YOLO `class_label` (Level 6), which
  doesn't exist: the two run on independent, independently-gated
  cycles with no object-level Re-ID (Level 5's own documented design).
  `compute_object_interaction_duration` reports the achievable
  aggregate (all `OBJECT_INTERACTION` events together); the split is
  deferred to Level 14's persisted object-detection history rather than
  approximated with a shaky heuristic join.
- **Factory-state interval → station attribution is a closure-time
  snapshot, not a true whole-interval computation** — a worker who
  changes station mid-interval has that whole interval attributed to
  wherever they were *when it closed*. Documented, not hidden; affects
  `compute_cycle_duration` and `compute_bottleneck_candidates`.
- **All histories are in-memory and bounded (`maxlen=500`)** — a
  long-running camera or a very long analysis job will silently drop
  its oldest closed intervals once the bound is hit. Correct per the
  project's "every queue must be bounded" rule for *this* level; real,
  durable event storage is explicitly Level 14's job.
- **`ContactEventTracker._closed` (Level 5) itself has no bound** —
  pre-existing, not introduced or worsened by this level; noted here
  because this level is the first to actually read that history at
  scale. Not touched, per "never giant-rewrite across levels."

## Tests

New: `tests/test_level11_analytics.py` — 14 tests: `closed_interval` is
`None` on first observation and while stable, and correctly populated
(with the right backdated `start_ts`/`end_ts`) on a hysteresis-confirmed
transition, an `ABSENT` immediate transition, and an `UNKNOWN` grace
degrade; `pop_closed_visits()` stays empty until a station change and
then drains exactly once; `update()`'s signature/return value are
unchanged; every `factory_analytics` function individually, with
hand-built interval/visit/event lists; and a full
`compute_analytics_snapshot` composition test.

Full suite: **149 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — met

- [x] "All metrics are derived from timestamped intervals and can be
      reproduced from stored events" — every `factory_analytics`
      function is pure and deterministic over the interval/event lists
      it's given (verified directly: identical inputs produce identical
      output in every test); real persistence of those lists is
      Level 14's explicitly-named scope, not re-claimed here.
- [x] "Do not calculate productivity from raw frame counts" — satisfied
      by construction: every metric sums a `duration` field from an
      already-closed interval, never counts ticks/frames (verified by
      inspection: no frame or tick counter appears anywhere in
      `factory_analytics.py`).

**Resume point:** LEVEL 12 — Multi-Camera Spatial Intelligence (worker
continuity across cameras via calibration/homography/zones/handoff
rules/appearance Re-ID, not relying exclusively on faces).
