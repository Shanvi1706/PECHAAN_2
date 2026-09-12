# LEVEL 5 — Temporal Hand/Object Tracking & Contact Events

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL4_STATUS.md](LEVEL4_STATUS.md)

## What this level actually did

Level 4 produced one-shot, per-call snapshots (`hand_id_local` explicitly
documented as not persistent). This level turns a sequence of those
snapshots into durable contact intervals, and fixes a real scheduling
problem Level 4's design created along the way.

Investigation before writing code found no existing debounce system fit
directly — `video_analysis/events.py`'s `EventManager` (merge-gap +
min-duration filter) is the closest conceptual match and is genuinely
timestamp-based, but its per-frame calling contract and posture-specific
fields don't apply; the other two debounce systems in this codebase both
assume a steady, frequent call cadence that sparse hand/object sampling
doesn't have. It also confirmed a real problem with Level 4's own design:
round-robin means a worker is only sampled roughly once every
`interval × worker_count` seconds — which can exceed the "2-second
interaction" the exit criteria cares about once enough workers are in
rotation. Per the user's decision, this level fixes that with sticky/
priority sampling rather than just documenting the limitation.

## What was built

- **`backend/services/contact_event_tracker.py`** (new) — `ContactEventTracker`,
  a pure per-hand state machine fed one `HandObjectRecord` at a time via
  `record()`. `hand_id` is derived (`f"{camera_id}:{worker_track_id}:{side}"`)
  rather than detected — a person has exactly one left and one right hand,
  and each 100DOH call is already scoped to one worker crop, so no
  re-identification algorithm was needed. `object_id` is interval-scoped
  only (`f"{hand_id}:obj:{counter}"`, assigned on open, retired on close) —
  there is no object-level Re-ID anywhere in this codebase, so the same
  physical object handed to another worker gets a new id. Documented as a
  real limitation, not quietly assumed away.
- **Only 2 of the roadmap's 6 event types are persisted as full interval
  records** (`CONTACT_ENDED` for closed S/O contact, `OBJECT_INTERACTION`
  for closed P/F contact) — the only two with a meaningful
  `start_ts`/`end_ts`/`duration`. The other 4 (`CONTACT_STARTED`,
  `CONTACT_CONTINUED`, `OBJECT_ACQUIRED`, `OBJECT_RELEASED`) are returned
  by `record()` as point-in-time `ContactNotification`s for a future live
  consumer — computed and available, matching the roadmap's "create these
  events" literally, without forcing an interval shape onto signals that
  were never intervals.
- **Merge-then-filter, adapted per pipeline lifecycle** — mirrors
  `EventManager`'s pattern without reusing its code. A closed interval
  merges into the immediately-preceding closed interval of the same
  `hand_id`+`event_type` when the gap is `≤ contact_merge_gap_seconds`.
  The live pipeline has no "end of job," so the min-duration filter
  (`≥ contact_min_event_seconds`) applies at exposure time
  (`live_events(now)` — a too-short contact simply never appears); the
  offline pipeline applies it once at `finalize()`, exactly where
  `EventManager.finalize()` already runs.
- **Sticky/priority scheduling** — `_pick_hand_object_worker` (added
  identically to `CameraSource` and `VideoAnalysisPipeline`) alternates
  strictly between a "hot" pick (round-robin among workers with an open
  interval, per `ContactEventTracker.has_open_interval_for_worker`) and the
  original "cold" round-robin pick, on alternating ticks, whenever any
  worker is hot; always cold when nobody is (the common case, unchanged
  from Level 4). Verified directly (not just unit-tested in isolation):
  with 3 workers and one hot, hot got picked 5 of 8 ticks while cold
  coverage kept advancing through all 3 workers on the other ticks — cold
  coverage degrades by at most 2x, never starved indefinitely by one long
  contact.
- **Live**: `CameraSource.live_contact_events` (mirrors `live_hand_object`).
  **Offline**: `contact_events.json`, written via the same
  only-when-non-empty convention as `hand_object.json`.

## Files changed

- `backend/services/contact_event_tracker.py` (new)
- `backend/config.py` (+`CONTACT_MIN_EVENT_SECONDS`, `CONTACT_MERGE_GAP_SECONDS`; updated the now-stale `HAND_OBJECT_INTERVAL` comment)
- `backend/services/camera_service.py` (+`_pick_hand_object_worker`, `_contact_tracker`, `live_contact_events`, hot/cold cursors)
- `backend/video_analysis/config.py` (+`contact_min_event_seconds`/`contact_merge_gap_seconds` on `HandObjectConfig`)
- `backend/video_analysis/pipeline.py` (+`_pick_hand_object_worker`, `_contact_tracker`, `finalize()` wired into `run()`)
- `backend/video_analysis/writer.py` (+`contact_events` param on `write_all`)
- `tests/test_level5_contact_events.py` (new)
- `LEVEL5_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- `object_id` is interval-scoped only — no cross-interval or cross-worker
  object identity. A real object-tracking/Re-ID mechanism is out of scope
  here (Level 6 is industrial object *detection*, not tracking).
- The `ContactNotification` transient signals (`CONTACT_STARTED`/
  `CONTACT_CONTINUED`/`OBJECT_ACQUIRED`/`OBJECT_RELEASED`) are computed and
  returned by `record()` but nothing consumes them yet — no live
  websocket/SSE push, no UI. Level 15's job, same deferral pattern as
  Level 4's `live_hand_object`.
- No real-camera-hardware validation. Verified by direct unit tests of
  `ContactEventTracker`'s state machine, plus manual multi-tick exercises
  of both pipelines' `_run_hand_object_cycle`/`_pick_hand_object_worker`
  with synthetic frames and a manually-opened interval (confirmed hot/cold
  alternation and `finalize()` produce correct, well-formed events) — not
  against an actual running camera or real hand/object footage.
- The hot/cold alternation is a fixed 1:1 ratio (even ticks hot, odd cold),
  not configurable. If a future workload needs a different bias, that's a
  small, well-contained change to `_pick_hand_object_worker`'s parity check
  in both files.

## Tests

Full suite: **74 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed. New coverage: open/continue/close/merge/
filter transitions; state-change-without-N (S→P) closing and reopening
correctly; `object_id` scoping across separate intervals;
`has_open_interval_for_worker`'s exact semantics; and the hot/cold
alternation policy (both the "someone's hot" and "nobody's hot" cases).

## Exit criteria — met

- [x] A 2-second interaction appears as one contact interval, not hundreds
      of individual frame records — demonstrated directly by
      `test_contact_started_and_ended_produce_one_interval` (one
      `OBJECT_INTERACTION` record from a start/continue/continue/end
      sequence) and `test_short_flicker_gap_merges` (a brief release-and-
      reacquire within the merge window collapses to one interval, not
      two) — and now backed by sticky sampling so this actually holds as
      worker count grows, not just at low occupancy.

**Resume point:** LEVEL 6 — industrial object detection (a pluggable
YOLO-family detector with configurable classes, so object contact isn't
limited to 100DOH's generic "portable"/"stationary" categories).
