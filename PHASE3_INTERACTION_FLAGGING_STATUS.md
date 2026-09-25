# PHASE 3 — Interaction flagging (+ report integration)

**Date:** 2026-09-24
**Branch:** `fix/audit-findings`
**Builds on:** [PHASE1_MULTIMODEL_DETECTION_STATUS.md](PHASE1_MULTIMODEL_DETECTION_STATUS.md),
[PHASE2_ZONE_MARKING_STATUS.md](PHASE2_ZONE_MARKING_STATUS.md)

## What this phase did

When a worker is standing inside a machine zone (Phase 2's `Station`) and a
tool relevant to that machine (`Station.relevant_prompts`) is detected near
them (Phase 1's multi-model detector), this now records an "interaction" —
who, which machine, which tool(s), start/stop timestamps — surfaced live on
camera and in both the per-person and all-workers reports (folded in from
the originally-planned Phase 5, per your explicit request).

## Interaction definition

**Active when:** the worker's position is inside a `Station` polygon
(already computed every tick) **AND** an object detection already
associated with that same `worker_track_id` (Phase 1's
`object_detection_normalizer.associate()`) has a `class_label` in that
station's `relevant_prompts`.

**No new proximity threshold introduced.** "Tool detected near this
worker" reuses exactly what `associate()` already computes using
`OBJECT_ASSOCIATION_MAX_DISTANCE` (150px, nearest-bbox-center distance) —
confirmed via a full read of `object_detection_normalizer.py` and
`config.py` that this is the only proximity-threshold precedent in the
codebase. A second, different number here would just be an inconsistent
duplicate of a decision already shipped.

## What was built

- **`InteractionEventRecord`** (new model, `backend/models.py`) — mirrors
  `ContactEventRecord`'s shape: `event_id, camera_id, worker_track_id,
  person_id, person_name, station_id, station_name, tool_labels_json,
  start_ts, end_ts, duration, source, created_at`.
- **`backend/services/interaction_tracker.py`** (new) — `InteractionTracker`,
  keyed by `worker_track_id` (station membership is exclusive, so one open
  interval per worker suffices — no need for `StationDwellTracker`'s
  reset-on-switch complexity beyond what's handled by station membership
  itself). Mirrors `ContactEventTracker`'s `_closed`/`_undrained`
  two-list shape for both live incremental writes (`pop_undrained()`) and
  offline one-shot finalization (`finalize()`).
- **Live wiring** (`backend/services/camera_service.py`): a new
  `_run_interaction_cycle()`, run after `_run_object_detector_cycle` (this
  tick's freshest detections) using `live_station_context` from earlier in
  the same tick — the same one-tick staleness already accepted elsewhere
  in this codebase, not a new problem. Persisted via the existing
  `_persist_intelligence_records`/`_run_analytics_cycle` pattern.
- **Offline wiring** (`backend/video_analysis/pipeline.py` +
  `writer.py`): mirrored end to end — a job's `interaction_events.json` is
  written (only-when-non-empty, same convention as `contact_events.json`),
  so "Analyse Video" doesn't silently miss this the way Phase 1 caught and
  fixed for its own wiring. This pipeline runs object detection *before*
  station context each frame, so it doesn't even have the live path's
  one-tick staleness.
- **`station_context.py`** — `compute_worker_station_context()` now also
  returns `relevant_prompts` (the station's own list), a minimal additive
  field alongside the existing `machine_name`/`machine_state` fields, so
  the interaction cycle gets everything about "which station is this
  worker in" from the one call it already makes.
- **Live UI**: a burned-in badge on the person's existing activity overlay
  (`_draw_activity_badge`, camera_service.py) — "⚡ wrench" — confirmed
  with you as the placement. Also mirrored into the Live Feed's "Live
  Activity" sidebar panel (a real DOM element, styled consistently with
  the existing verdict chip) via two new additive fields on `/stream/status`'s
  `live_activity` payload (`interacting`, `interacting_tools`) — no new
  endpoint.
- **Reports** (confirmed with you which two you meant):
  - **Individual** (`GET /api/activity/person/{id}/report`) — a new "Tool
    Interactions" section alongside the existing "Hand-Contact
    Interactions" table, in all three export formats (PDF/CSV/XLSX),
    grouped by tool label into `{label, episodes, duration_seconds}` —
    the same shape the existing section already uses.
  - **General/all** (`GET /api/activity/export`) — extended the existing
    computed `Flags` column (currently Smoking/Phone/Long Idle) to also
    append `Tool: <label>` when an interaction overlaps that activity
    segment's time window — one query for the whole date range (not
    per-row), keyed by `person_id`, checked in Python to avoid an N+1.

## Verification

- **Unit** (`tests/test_interaction_tracker.py`, 10 new tests): opens on
  station+matching-tool, does **not** open with no station or a
  non-matching tool (explicit negative cases per your spec's own
  instruction), closes on tool disappearing or leaving the station,
  correctly splits into two intervals on a station switch mid-interaction,
  accumulates multiple simultaneous tools onto one open interval, drain
  semantics, `finalize()` force-close, and person-identity refresh.
- **Integration** (`tests/test_level14_backend_integration.py`, +2 tests):
  end-to-end through the real API — create a `Station` via
  `POST /api/stations` with `relevant_prompts=["wrench"]`, confirm
  `station_registry`'s cache exposes `relevant_prompts` through
  `compute_worker_station_context()`, confirm a matching tool correctly
  fires and a non-matching one for a different worker does not; plus an
  `InteractionEventRecord` DB round-trip test.
- Full `pytest tests/`: **338 passed, 1 skipped** (up from 326).
- `npm run build`: clean.
- **Live, against the real backend** (not just tests): inserted a real
  `InteractionEventRecord` precisely overlapping a real `ActivityLog`
  segment, then fetched all three individual-report formats — confirmed
  "Tool Interactions" renders correctly in the CSV, the XLSX (verified via
  `openpyxl`), and the PDF (visually confirmed, rendered as its own
  bordered table matching the existing section's style) — and the
  general/all export in all three formats, confirming `Tool: wrench`
  appears correctly in the `Flags` column. All test data cleaned up
  afterward (station, activity log row, interaction records) — the real
  `instance/app.db` is unaffected.
- **A genuine mistake caught mid-verification**: my first live-report test
  showed no new data at all. Traced to a stale backend process from
  earlier in the session still bound to port 8000 (a fresh `uvicorn`
  start failed silently with "address already in use" in its own log,
  which I only found by checking) — meaning I'd been about to accept a
  false negative. Killed the stale process, confirmed a truly fresh
  backend, and reran; everything then worked as expected. Documented here
  rather than glossed over.

## Known gaps

- The offline video-analysis pipeline's interaction JSON output isn't
  rendered anywhere in the "Analyse Video" UI yet (same pre-existing class
  of gap the earlier investigation found for the older factory-state
  system — offline data computed but not always surfaced downstream; not
  introduced by this phase, not fixed here since it wasn't asked for).
- `_flags()`'s tool-overlap check is a simple interval-overlap test
  against whatever `ActivityLog` segments already exist — if activity
  logging has a gap at the exact moment of an interaction (a segment
  boundary quirk, not something this phase controls), the flag could land
  on an adjacent row instead of a perfectly precise one. Acceptable
  evidence-grade precision, consistent with how `Smoking`/`Phone` flags
  already work on the same column.

## Exit criteria — met

- [x] Interaction defined concretely, with the proximity-threshold
      question answered by justified reuse, not a silently-picked number.
- [x] Persisted as a start/stop event with person, zone, and tool(s).
- [x] Live visible flag, placement confirmed with you before building.
- [x] Fires only when both conditions hold — proven with an explicit
      negative-case test, not just the positive case.
- [x] Individual and general reports both extended, confirmed live against
      the real backend in all three export formats.

**Resume point:** Phase 4 — working/idle/waiting state classification.
