# LEVEL 9 — Factory Activity State Engine

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL8_STATUS.md](LEVEL8_STATUS.md)

## What this level actually did

Replaces nothing — the roadmap's own exit criterion asks for a *richer*
taxonomy than the existing binary working/idle verdict
(`backend/services/work_rule.py`), not a swap-in for it. That existing
verdict already feeds `ActivityLog`, attendance reports, and the Daily
Review UI; ripping it out would break real, shipped features. Level 9
adds a new, parallel decision engine that classifies each worker's
already-computed Level 8 `FeatureVector` into `VALUE_ADDED` /
`NECESSARY_NVA` / `WAITING` / `IDLE` / `ABSENT` / `UNKNOWN`, exposed
alongside the existing signal for future consumption (Level 10's
smoothing, Level 11's analytics) — no DB write, no change to the
existing pipeline's stored output.

Checked directly before designing:

- `work_rule.py` is the one shared module both pipelines already import
  for the existing verdict (confirmed no duplicate copy exists) — the
  new engine follows the same "one shared module, both pipelines import
  it" convention rather than duplicating logic per pipeline.
- `body_motion` (Level 8) is already a 0..1 scale in both pipelines, and
  `work_rule.verdict()`'s existing `move_min=0.14` default is the
  already-proven threshold for "is this worker moving" — reused as-is
  (imported, not redefined) so the two engines agree on what counts as
  movement.
- Level 10 is explicitly named "Temporal Segmentation & Smoothing"
  (hysteresis, minimum segment duration, flicker suppression) — Level 9
  is scoped to the *decision* rules only, drawing an interval boundary
  on every state change but doing no merging/debouncing of its own.
  Mirrors the Level 4 (raw snapshot) → Level 5 (temporal debounce) split.

## What was built

- **`backend/services/factory_state_engine.py`** (new, shared) —
  `classify(fv, move_min=0.14) -> {state, confidence, evidence}`, a pure,
  priority-ordered rule chain over an already-built `FeatureVector` (no
  I/O, no model calls):
  1. No/false `person_presence` → `ABSENT`.
  2. `hand_object_contact` → `VALUE_ADDED` ("holding/working an object
     ≠ idle," checked before any motion rule).
  3. `pose_state == LYING` → `IDLE`, unconditionally — checked *before*
     the machine-active rule, so a worker lying down is never
     `VALUE_ADDED` even if the station's machine happens to be active.
  4. At a station with an active machine, no contact → `VALUE_ADDED`
     ("still + machine cycle active ≠ idle").
  5–6. Moving (by posture `WALKING`/`BENDING` or `body_motion >=
     move_min`), at a station or not → `NECESSARY_NVA` ("moving around
     a station may still be necessary NVA," not value-add).
  7. `body_motion` is genuinely `None` (not a real `0.0`) → `UNKNOWN` —
     checked *before* the `WAITING`/`IDLE` rules below, so a missing
     motion signal is never mistaken for "confirmed still."
  8. At a station, machine inactive, not moving, no contact → `WAITING`
     ("waiting for a machine/material ≠ idle").
  9. Otherwise → `IDLE`.

  Confidence is derived from the firing rule's own `FeatureVector`
  inputs' `.confidence` fields (e.g. a low-confidence hand-contact
  detection produces a lower-confidence `VALUE_ADDED`, not a flat 1.0).
  Evidence is a list of the specific feature name/value/confidence
  entries that fired the rule — traceable back to Level 8's own
  metadata, not a vague string.
- **`FactoryStateTracker`** (same module) — mirrors
  `StationDwellTracker`'s tiny per-worker-key shape:
  `update(worker_track_id, state, now) -> {state, start_ts,
  duration_so_far, is_new_interval}`. Draws an interval boundary on
  every state *change* only — no merge/hysteresis, that's Level 10's
  named job.
- **Wired into both pipelines identically**, right after the Level 8
  feature-fusion cycle: `CameraSource._run_factory_state_cycle` /
  `VideoAnalysisPipeline._run_factory_state_cycle`, each reading the
  `FeatureVector` objects the fusion cycle just built (stored as
  `_live_feature_vector_objs`/`_latest_feature_vector_objs` — the
  fusion cycle already converts them to plain dicts for
  `live_feature_vectors`/`latest_feature_vectors`, so the objects
  needed a place to live for this cycle to consume without
  recomputation) and exposing `live_factory_state`/
  `latest_factory_state` as a list of per-worker `{worker_track_id,
  state, confidence, evidence, start_ts, duration_so_far,
  is_new_interval}` dicts. Both wrapped in `try/except` so a failure
  here never takes down the camera loop or aborts an analysis job —
  same pattern as every prior cycle method.

## Files changed

- `backend/services/factory_state_engine.py` (new)
- `backend/services/camera_service.py` (+`_run_factory_state_cycle`, `_live_feature_vector_objs`, `_factory_state_tracker`, `live_factory_state`)
- `backend/video_analysis/pipeline.py` (+`_run_factory_state_cycle`, `_latest_feature_vector_objs`, `_factory_state_tracker`, `latest_factory_state`)
- `tests/test_level9_factory_state.py` (new)
- `LEVEL9_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **`person_presence` is currently always `True`** in Level 8's
  `compute_feature_vector()` (hardcoded, not a real absence signal) —
  the `ABSENT` rule is correct and tested but will never actually fire
  against real pipeline output until a future level adds real
  presence/departure detection. Documented, not silently worked around.
- **No hysteresis/merging** — `FactoryStateTracker` opens a fresh
  interval on every raw state change, so a genuinely noisy tick-to-tick
  signal (e.g. `body_motion` oscillating near `move_min`) will produce
  short-lived intervals today. This is Level 10's explicitly named job,
  not a bug in this level's scope.
- **Confidence values reflect what Level 8 actually reports, not
  independent sensor honesty** — e.g. `machine_state`'s confidence is
  `1.0` whenever any state string exists (manual or automated source
  alike, per Level 7's own documented gap), so a `VALUE_ADDED` verdict
  from an active-but-manually-set machine state carries the same
  confidence as one from a real sensor. Inherited from Level 7/8, not
  newly introduced.
- **`WAITING` vs `IDLE` both require "not moving," but `body_motion`'s
  own `.confidence` is a fixed `0.7` constant in Level 8** (regardless
  of whether the value itself is real) — so confidence scaling on those
  two branches doesn't vary much in practice today. Not worked around;
  a real per-tick motion-confidence signal doesn't exist yet.

## Tests

New: `tests/test_level9_factory_state.py` — 15 tests: each of the 9
rules individually; the rule-priority-ordering case where `LYING` wins
over an active machine; `UNKNOWN` vs `IDLE` distinguishing a genuinely
missing `body_motion` from a real `0.0`; `UNKNOWN` preempting `WAITING`
when motion is missing at a station; confidence scaling with an input
feature's own confidence; `FactoryStateTracker`'s new-interval/duration
bookkeeping (first observation, unchanged state, state change) and its
independent per-worker keying; and the full Levels 7/8 "Worker 17"
scenario classified end-to-end through the whole stack built this
session.

Full suite: **125 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — met

- [x] "The engine outputs one state per worker/station interval with
      confidence and evidence" — `classify()` returns `{state,
      confidence, evidence}` per worker per tick, and
      `FactoryStateTracker` turns that into an interval (boundary drawn
      on state change, with `start_ts`/`duration_so_far`) — real
      hysteresis/smoothing of that boundary is Level 10's explicitly
      named scope, not re-claimed here.

**Resume point:** LEVEL 10 — temporal segmentation & smoothing
(hysteresis, minimum segment duration, debounce/flicker suppression on
top of this level's raw per-tick `factory_state` signal).
