# LEVEL 10 — Temporal Segmentation & Smoothing

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL9_STATUS.md](LEVEL9_STATUS.md)

## What this level actually did

The roadmap's own "Build" section says to "start with deterministic
smoothing/state machine" and names an ML temporal model (MS-TCN++,
ASFormer, "later an online/streaming temporal segmentation model") as a
*subsequent* step, not this level's requirement. The exit criterion —
"no high-frequency state flickering and meaningful continuous activity
intervals are produced" — is fully achievable with deterministic
smoothing alone, so that's all this level builds. The ML temporal model
is deliberately deferred, mirroring Level 1's own deferral of a
`TemporalModel` adapter for the identical reason ("no current consumer
to wrap"): there's still no consumer today, and introducing a real
model dependency without a demonstrated need would violate the
roadmap's own "justify new dependencies" / "benchmark before replacing"
rules.

**Scope decision, consistent with every prior level's approach**: Level
9's raw, per-tick `live_factory_state`/`latest_factory_state` is **not
modified or replaced** — it stays exactly as Level 9 left it (nothing
external consumes it yet; Level 14/15 own the REST API/UI). Level 10
**adds** a second, smoothed signal
(`live_factory_state_smoothed`/`latest_factory_state_smoothed`) on top
of it, wired right after Level 9's own cycle in both pipelines.

Checked directly before designing:

- The obvious candidate precedent for "debounce a noisy signal into
  intervals" is `video_analysis/events.py::EventManager` — but it's a
  **batch** pattern (`finalize()` merges/filters only once, at the end
  of an offline job, when the whole event list is already known). The
  live camera pipeline runs indefinitely and can never "finalize" — it
  needs a **causal, tick-by-tick** algorithm. Rather than build two
  different smoothing algorithms (batch for offline, streaming for
  live) and break the "one shared module, identical algorithm in both
  pipelines" convention every level since Level 4 has followed, this
  level builds one causal smoother and runs it tick-by-tick in *both*
  pipelines — the offline pipeline just happens to have a known end,
  it doesn't need one to smooth correctly.
- Level 9's `FactoryStateTracker` already draws an interval boundary
  on every raw state change — Level 10 does not touch it or duplicate
  its bookkeeping; the new `FactoryStateSmoother` consumes Level 9's
  already-published list output (`entry['worker_track_id']`,
  `entry['state']`, `entry['confidence']`) rather than reaching back
  into `FeatureVector` objects a second time — same "consume the
  upstream cycle's public output, don't re-derive" pattern
  `_run_station_context_cycle` already uses for
  `self.live_hand_object`/`self.live_object_detections`.

## Design: the smoother

`backend/services/factory_state_smoother.py::FactoryStateSmoother` — one
instance per camera (live) / per job (offline), mirroring every prior
tracker's per-instance ownership. `update(worker_track_id, raw_state,
raw_confidence, now) -> dict` maps the roadmap's named mechanisms onto
concrete rules:

- **Minimum segment duration / hysteresis** — a raw state different
  from the currently-confirmed one becomes a *candidate*; it must
  persist continuously for `min_segment_seconds` (default 3.0s) before
  it's confirmed and reported. A single flickering tick never changes
  the exposed state — the literal "no high-frequency flickering" exit
  criterion.
- **Grace period / unknown state** — a raw `UNKNOWN` reading doesn't
  immediately override a confirmed real state. The last confirmed
  state is held for up to `unknown_grace_seconds` (default 5.0s) before
  actually degrading to `UNKNOWN` — a single missed-frame signal gap
  doesn't erase a worker's known activity.
- **Confidence thresholds** — a raw reading below `min_confidence`
  (default 0.35) is treated as "no valid evidence": it neither confirms
  a pending candidate nor resets one. It's simply skipped.
- **Transition rules** — `ABSENT` bypasses hysteresis entirely and is
  reported immediately (mirrors `work_rule.py`'s own unconditional
  `LYING` rule: some states are discrete, non-noisy signals that
  shouldn't be delayed by debounce logic built for continuous ones).
  Returning *from* `ABSENT` is not special-cased — it goes through the
  normal candidate/hysteresis path like any other transition.

Every result also carries the raw `state`/`confidence` that triggered it
and a short `reason` string (`initial`/`stable`/`candidate:reset`/
`candidate:pending`/`confirmed:transition`/`grace:unknown`/
`degraded:unknown`/`ignored:low_confidence`/`immediate:absent`) — for
debugging/traceability, the same spirit as `work_rule.verdict()`'s own
reason string.

## What was built

- **`backend/services/factory_state_smoother.py`** (new) —
  `FactoryStateSmoother` as designed above. Pure, in-memory, no I/O.
- **Wired into both pipelines identically**, right after Level 9's
  `_run_factory_state_cycle`:
  `CameraSource._run_factory_state_smoothing_cycle` /
  `VideoAnalysisPipeline._run_factory_state_smoothing_cycle`, each
  reading the just-published raw list and exposing
  `live_factory_state_smoothed`/`latest_factory_state_smoothed`. Both
  wrapped in `try/except` so a failure here never takes down the
  camera loop or aborts an analysis job.

## Files changed

- `backend/services/factory_state_smoother.py` (new)
- `backend/services/camera_service.py` (+`_run_factory_state_smoothing_cycle`, `_factory_state_smoother`, `live_factory_state_smoothed`)
- `backend/video_analysis/pipeline.py` (+`_run_factory_state_smoothing_cycle`, `_factory_state_smoother`, `latest_factory_state_smoothed`)
- `tests/test_level10_temporal_smoothing.py` (new)
- `LEVEL10_STATUS.md` (new)

## Dependencies

None added — the ML temporal model (MS-TCN++/ASFormer/streaming
segmentation) named in the roadmap's "Build" section is deliberately
deferred; deterministic smoothing already meets this level's exit
criterion, so there's no justification yet for the dependency weight or
GPU/ONNX adapter work a real temporal model would require.

## Known gaps

- **`min_segment_seconds=3.0`, `unknown_grace_seconds=5.0`,
  `min_confidence=0.35` are hand-picked defaults**, not tuned against
  real footage (no labeled activity-transition dataset exists in this
  repo to tune against) — same category of judgment call as
  `work_rule.py`'s own `STILL_GRACE_SECONDS=15.0`. Overridable per
  `FactoryStateSmoother()` instantiation if a future level needs
  different values per camera/deployment.
- **The ML temporal model itself is not built** — deliberately, per the
  scope decision above. A future level (not yet numbered in the
  roadmap beyond "later") would add a real `TemporalModel` adapter
  under `backend/services/adapters/` (the slot Level 1 already
  anticipated) once there's a concrete need deterministic smoothing
  can't meet.
- **No persistence** — `live_factory_state_smoothed`/
  `latest_factory_state_smoothed` are in-memory only, same
  deferral-to-Level-14 pattern as every prior level's new signal.
- **Confidence gating uses the raw verdict's own confidence, which
  inherits Level 8/9's existing honesty gaps** (e.g. `body_motion`'s
  confidence is a fixed `0.7` regardless of whether the value itself is
  real) — not newly introduced by this level, just inherited.

## Tests

New: `tests/test_level10_temporal_smoothing.py` — 10 tests: first
observation confirmed immediately; a brief flicker shorter than
`min_segment_seconds` never surfaces as a transition; a candidate
sustained past `min_segment_seconds` confirms and correctly backdates
`start_ts` to when the candidate actually started; a low-confidence
reading is ignored without disturbing either the confirmed state or a
pending candidate's clock; `UNKNOWN` within its grace period holds the
last confirmed state; `UNKNOWN` sustained past grace degrades and
backdates; a real reading resets the unknown-grace clock; `ABSENT` is
immediate regardless of a pending candidate; returning from `ABSENT`
goes through normal hysteresis (not also immediate); and independent
per-worker state.

Full suite: **135 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — met

- [x] "No high-frequency state flickering and meaningful continuous
      activity intervals are produced" — verified directly: a single
      flickering tick between two states never confirms a transition
      (`test_brief_flicker_shorter_than_min_segment_does_not_confirm`),
      and a genuinely sustained state change is confirmed with a
      correctly backdated interval start
      (`test_candidate_sustained_past_min_segment_confirms_and_backdates_start`).

**Resume point:** LEVEL 11 — Analytics & Productivity Layer (turning
this level's smoothed intervals into value-added/NVA/waiting/idle/
absent/unknown-coverage time, station utilization, cycle duration,
bottleneck candidates — all derived from timestamped intervals, not raw
frame counts).
