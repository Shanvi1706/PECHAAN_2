# LEVEL 8 — Feature Fusion Layer

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL7_STATUS.md](LEVEL7_STATUS.md)

## What this level actually did

Levels 1-7 each added a new capability with its own `live_*`/`latest_*`
output. This level is pure consolidation: one stable, per-worker feature
vector — the roadmap's 15 named fields, each wrapped with `timestamp`/
`confidence`/`source`/`freshness` — built entirely from already-computed
values (no model calls, no I/O), so the exit criterion ("temporal
intelligence can operate from cached features without rerunning expensive
perception models") is structurally true rather than just claimed.

Checked directly against the actual current shape of every upstream
output before designing (not assumed — this codebase has changed under
me across 7 levels in one session, re-verifying beats remembering):

- `activity_results` has `track_id`, `person_id`, `posture`, `state`,
  `move_score`, `confidence` — that last one is a **fixed heuristic** tied
  to activity-classification quality (`0.85`/`0.6`/`0.3` by recognized
  activity type), not a real tracking/detection confidence. Using it as
  `worker_track_confidence` would have been misleading.
- Every Level 4-7 output already keys on the same `worker_track_id` — no
  new association logic was needed to join them.
- `live_faces` (Level 3) doesn't expose `pid`, and `activity_results`
  doesn't expose face similarity — the one real cross-referencing gap.
- `compute_worker_station_context` (Level 7) didn't expose a station's
  `cycle_seconds` in its output dict — needed for `cycle_phase`, added
  as a one-line additive fix.
- The offline pipeline has no face-recognition step at all (confirmed
  since Level 3) — `identity_confidence` is honestly `None` there.

**A design risk found and fixed while building, not before**: this
level's `FeatureCache` is the *first* genuinely global, cross-instance
store in this codebase — every prior cache (Levels 2, 3, 5, 7) lived on
one `CameraSource`/`VideoAnalysisPipeline` instance, so two cameras or two
offline jobs never shared state. A global cache keyed only on
`worker_track_id` would let two concurrent offline jobs' identically-
numbered tracks silently overwrite each other. Fixed by keying offline
entries on the job's own `analysis_id` (already available, free) instead
of `None` — verified directly with a test reproducing the exact collision
scenario.

## What was built

- **`backend/services/feature_fusion.py`** (new) — `Feature` (value +
  timestamp + confidence + source, `.freshness(now)` computed at read
  time since staleness changes every tick even when the value doesn't),
  `FeatureVector` (one worker's full set), `HandMotionTracker` (a real
  pixel-distance-per-second signal between consecutive same-`hand_id`
  positions — not a placeholder, ~20 lines, mirrors
  `StationDwellTracker`'s shape), and `compute_feature_vector()` — a pure
  function building all 15 named fields from already-computed inputs.
- **A small additive fix at the existing `face_boxes`/`face_person_ids`
  call site in `camera_service.py`**: builds `{pid: sim}` from
  `tracker.active()` (Level 3's `FaceTrack.sim` *is* exactly the identity
  confidence needed) — zero changes to `ActivityManager`/
  `ByteTrackFaceTracker` themselves.
- **`backend/services/feature_cache.py`** (new) — `put`/`get`/`get_all`/
  `prune(max_age_seconds)`, a plain lock-guarded dict keyed on
  `(camera_id, worker_track_id)`. Bounded via `prune()` (nothing calls it
  automatically yet — no background scheduler exists for that; a future
  level's job, same as how `RuntimeManager`'s cache needs an explicit
  trigger too).
- **Wired into both pipelines identically**: `CameraSource.live_feature_vectors`
  / `VideoAnalysisPipeline.latest_feature_vectors`, both calling
  `feature_cache.put()` per worker per tick. Live path reports
  `worker_track_confidence=1.0/'presence'` (documented gap: no real
  per-tick tracking confidence exists in the live body tracker today).
  Offline path reports the real YOLO `conf`/`'yolo_detection'` — this
  asymmetry is written down, not smoothed over.

## Files changed

- `backend/services/feature_fusion.py` (new)
- `backend/services/feature_cache.py` (new)
- `backend/services/station_context.py` (+`cycle_seconds` in the station-context output dict)
- `backend/services/camera_service.py` (+`_run_feature_fusion_cycle`, `identity_sim_by_pid` built at the existing face_boxes call site, `live_feature_vectors`)
- `backend/video_analysis/pipeline.py` (+`_run_feature_fusion_cycle`, `latest_feature_vectors`, `current_active_tracks` threaded to the new call site for real posture/state/move_score)
- `tests/test_level8_feature_fusion.py` (new)
- `LEVEL8_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **`worker_track_confidence` asymmetry** (documented above, by design —
  not a bug): live reports presence only; offline reports a real
  detection confidence. A real live tracking-confidence source doesn't
  exist yet.
- **`FeatureCache` is never automatically pruned** — nothing calls
  `prune()` on a schedule. Safe today (this session's testing never runs
  long enough to accumulate meaningfully stale entries), but a real
  long-running deployment would want a periodic prune call somewhere —
  natural fit for whichever future level adds a scheduler/background-task
  system.
- **`identity_confidence` is only ever populated live**, and only for
  workers whose face has been matched to their body this tick (Level 3's
  existing `match_face_to_skeleton` threshold) — a worker facing away
  from camera reports `None`, honestly, not a stale/fabricated last-known
  value.
- **`station_occupancy`/`cycle_phase` inherit Level 7's own known gaps**
  (no automated machine-state source, no real cycle-boundary detection —
  `cycle_phase` is a simple time-modulo, not phase-aware of what's
  actually happening at the station).

## Tests

Full suite: **110 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed. New coverage: `Feature`/`FeatureVector`
wrapper correctness; all 15 fields present and correctly sourced against
the Level 7 "Worker 17" scenario; each boolean/optional field's true and
false paths; the `worker_track_confidence` live-vs-offline asymmetry
exercised as two separate calls; `station_occupancy` counting other
workers; `HandMotionTracker`'s zero-then-real-velocity sequence;
`FeatureCache` put/get/get_all/prune; and the exact concurrent-offline-job
collision scenario the cache's keying was designed to avoid.

## Exit criteria — met

- [x] "Temporal intelligence can operate from cached features without
      rerunning expensive perception models" — `compute_feature_vector()`
      is a pure function over already-computed values (verified by
      inspection: no adapter/model import anywhere in `feature_fusion.py`),
      and `feature_cache.get()`/`get_all()` return already-built
      `FeatureVector`s with zero further computation.

**Resume point:** LEVEL 9 — factory activity state engine (replacing
binary moving/not-moving logic with the VALUE_ADDED/NECESSARY_NVA/
WAITING/IDLE/ABSENT/UNKNOWN taxonomy, using this level's feature vectors
as its evidence base).
