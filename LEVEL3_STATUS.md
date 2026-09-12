# LEVEL 3 — Robust Person Tracking & Worker Association

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL2_STATUS.md](LEVEL2_STATUS.md)

## What this level actually did

Investigation before writing code found two independent tracking systems in
very different states relative to the roadmap's goal (identity that
survives brief recognition failure, via a proper tracker, with recognition
as an identity *source* rather than the tracker itself):

- **The offline video-analysis pipeline already used real ByteTrack.**
  `backend/video_analysis/detector.py::MultiPersonPoseDetector.track()` calls
  ultralytics' `model.track(..., tracker="bytetrack.yaml")`. It had no
  identity concept at all (anonymous, by design), and a `missing_frames`
  field that was incremented but never read for anything beyond expiry.
- **The live camera pipeline's face tracker (`_FaceTracker`/`_Track`) was
  the opposite**: identity already baked in (a 10s "green hold" already
  kept a track's last confirmed identity through repeated recognition
  failures — substantially meeting the exit criterion for short gaps
  already), but association was a bespoke nearest-centroid-with-size-gate
  (no IoU, no motion prediction), with separate Lucas-Kanade optical flow
  for gliding boxes between detections. No `camera_id`, no detection
  confidence, no velocity, no explicit lifecycle — a track's "aliveness"
  was purely implicit.

**User decision:** build a real ByteTrack integration for the live face
tracker now (not deferred), reusing ultralytics' own `BYTETracker`/`STrack`
classes directly — already a transitive dependency via `ultralytics`, zero
new dependency added.

## What was built

- **`backend/services/track_lifecycle.py`** — a tiny shared `TrackLifecycle`
  enum (NEW/ACTIVE/OCCLUDED/LOST/CLOSED), used by both the new live tracker
  and the offline `PersonTrack`, so the two pipelines describe a track's
  aliveness the same way.
- **`backend/services/byte_face_tracker.py`** — `ByteTrackFaceTracker`, a
  drop-in replacement for `_FaceTracker` with the identical public shape
  (`update(boxes, face_info, now)`, `cull(now) -> [dropped_ids]`,
  `active() -> list[FaceTrack]`), so the `_loop` integration is minimal.
  Internally:
  - `_DetectionsView` — a minimal duck-typed stand-in for the ultralytics
    `Results`/`Boxes` object `BYTETracker.update()` expects (`.conf`,
    `.xywh`, `.cls`, `len()`, boolean-mask `__getitem__`) — confirmed by
    reading `byte_tracker.py`'s `_split_detections`/`init_track` and
    `utils/stracks.py`'s `parse_bboxes`; nothing more is ever read.
  - `FaceTrack` — the roadmap's field list (`camera_id`, `track_id`, `box`,
    `confidence`, `velocity`, `last_seen`, `lifecycle`) plus the identity
    fields the old `_Track` carried (`pid`, `name`, `sim` — doubles as
    identity confidence, `person_type`, `status`, `green_until`,
    `last_eval`). `_apply_identity()` is `_Track._apply()` ported verbatim.
  - **Velocity comes for free** from `STrack.mean[4:6]` — ultralytics'
    `KalmanFilterXYAH` state is `[x,y,a,h,vx,vy,va,vh]`, no extra math needed.
  - Lifecycle is a **deliberate 5-state mapping over ByteTrack's native 3**
    (`New`/`Tracked`/`Lost`/`Removed` on `TrackState`) — OCCLUDED vs. LOST is
    a heuristic time-since-lost split (half of `track_buffer`), not
    something ByteTrack hands us natively. Documented in code, not implicit.
  - Optical-flow gliding is gone — calling `update([], [], now)` on a frame
    with no fresh detection still runs ByteTrack's own Kalman `predict()`
    on the joint tracked+lost pool, which is the direct, better-tested
    replacement (motion-predicted instead of pixel-flow-predicted).

### The two integration hazards, and how they're handled

1. `BYTETracker.update()` needs a `Results`-shaped input — solved with
   `_DetectionsView` rather than ultralytics' heavier `Boxes` class.
2. **`BaseTrack._count` is a class-level, process-wide global** (confirmed
   by reading `basetrack.py`) shared by every `STrack`/`BYTETracker`
   instance regardless of camera count. This is actually useful — track IDs
   come out globally unique across cameras for free (verified by test) —
   but has two hazards, both handled: (a) the unsynchronized `+=` is
   protected by one shared `_ID_LOCK` around every tracker's `.update()`
   call; (b) **no code path may ever call `.reset()`/`reset_id()`** after
   construction — doing so on any one camera's tracker would zero the
   counter for every other camera's already-issued IDs. This is stated as
   a hard rule in the module docstring.

### `_loop` integration (`backend/services/camera_service.py`)

`tracker = _FaceTracker()` → `tracker = ByteTrackFaceTracker(camera_id=self.source_id)`.
The `if result is not None: tracker.update(...) else: tracker.track_flow(...)`
branch became `tracker.update(new_pboxes, face_info, now_t)` /
`tracker.update([], [], now_t)` — unconditional, since Kalman prediction
handles the "nothing new this frame" case that optical flow used to.
`tracker.cull(now_t)` / `tracker.active()` call sites are unchanged. One
real fix needed: the old `_Track.id` field is `FaceTrack.track_id` in the
new class (matching ByteTrack's own naming) — the three `_loop` read sites
were updated (`tr.id` → `tr.track_id`).

Deleted as dead code once nothing referenced them: `_FaceTracker`, `_Track`,
`track_flow`, `_flow_box`, `_compute_optical_flow` (the last of these had
zero call sites even before this change — a bonus find). `gray`/`prev_gray`
in `_loop` and the now-unused `BOX_SMOOTHING` import were removed with them.

### Offline pipeline (`backend/video_analysis/track.py`)

`PersonTrack.lifecycle: TrackLifecycle = TrackLifecycle.NEW` added, wired
from state that already existed but was write-only: NEW on creation, ACTIVE
on every subsequent match, OCCLUDED while missing but within
`track_timeout_seconds`, CLOSED once that timeout is exceeded (right before
the track is popped from `active_tracks` — it stays in `all_tracks` for the
final report, as before).

## Deliberately out of scope this level

- **`ActivityManager.Track`** (pose/activity body tracker,
  `backend/services/activity_classifier.py`) — a *third*, separate tracking
  system. Already self-prunes (2.0s inactivity — verified directly, an
  earlier recon pass had incorrectly reported no expiry logic existed; it
  does) and already keeps a `pid` once matched via `match_face_to_skeleton()`
  independent of per-frame face visibility, so it already meets this
  level's exit criterion on its own. Upgrading it to ByteTrack too would
  double this level's risk surface for a system that already works. Good
  candidate for the same treatment in a future pass.
- **Appearance Re-ID** — roadmap marks it optional. Zero existing
  infrastructure (confirmed: no Re-ID/appearance/gallery model anywhere in
  `backend/`). `ultralytics/trackers/deep_oc_sort.py` exists in the
  installed package as a possible future option — noted, not adopted.
- **Correction to Level 1's deferral table**: `LEVEL1_STATUS.md` guessed
  "PersonDetector → Level 3, person tracking gives it a real consumer."
  That's not quite right — nothing built this level is a distinct full-body
  person detector; the live pipeline's "person" signal remains either the
  pose engine's existing person+keypoint output, or this level's new
  *face*-identity tracker. No `PersonDetector` adapter was built; there's
  still no distinct model for one to wrap.

## Files changed

- `backend/services/track_lifecycle.py` (new)
- `backend/services/byte_face_tracker.py` (new)
- `backend/services/camera_service.py` (swap tracker; delete `_FaceTracker`/
  `_Track`/optical-flow helpers; fix `tr.id` → `tr.track_id` at 3 read sites)
- `backend/video_analysis/track.py` (+`lifecycle` field, wired into
  `TrackManager.update()`)
- `backend/config.py` (+`FACE_TRACK_BUFFER_FRAMES`; comment on `BOX_SMOOTHING`
  no longer mentions optical flow)
- `tests/test_level3_byte_face_tracker.py` (new)
- `tests/test_level2_frame_pipeline.py` (updated: two tests now exercise
  `ByteTrackFaceTracker` instead of the removed `_FaceTracker`, same
  contract — noted in the file's own docstring)
- `tests/test_video_analysis.py` (+1 test: `PersonTrack.lifecycle` transitions)

## Dependencies

None added — `ultralytics.trackers.byte_tracker.BYTETracker` is reused
directly from the existing `ultralytics` dependency.

## Known gap

`ultralytics.trackers.byte_tracker`/`basetrack` are internal implementation
modules, not ultralytics' documented public API — they could change shape
across ultralytics version upgrades in a way `pip`'s version pin wouldn't
warn about. If an `ultralytics` upgrade ever breaks this integration, look
here first (`BYTETracker.update()`'s expected input shape, `STrack`'s
attribute names, `BaseTrack._count`'s existence) before assuming the bug is
in `byte_face_tracker.py` itself.

## Tests

Full suite: **55 passed, 1 skipped** (the pre-existing GPU-only skip from
Level 1). No existing test removed; two Level 2 tests updated in place to
target the new tracker (same contract, noted in that file's docstring). New
coverage: `_DetectionsView`'s contract; NEW→ACTIVE lifecycle transitions;
identity persistence through a recognition gap (the exit criterion,
directly); occlusion + recovery under the same `track_id`; `cull()`
reconciliation; velocity genuinely coming from Kalman state, not a
hand-rolled formula; track-id global uniqueness across camera instances;
the `REEVAL` throttle past `LABEL_HOLD`; and the offline `PersonTrack`'s new
lifecycle transitions.

## Benchmark

No model added, no new GPU/CPU-heavy inference — `BYTETracker` is a pure
CPU box-association + Kalman-filter algorithm (no torch/onnx involved),
comparable in cost to the old centroid-gating it replaces. Not separately
benchmarked; no live-camera hardware available in this environment to
measure real-world FPS impact — flagged as a manual verification step for
whoever next runs this against real cameras.

## Exit criteria — met

- [x] A worker can remain associated with the same person track across
      multiple frames even when face recognition temporarily fails — now
      backed by a real, tested tracker (`test_identity_persists_through_recognition_gap`,
      `test_occlusion_then_recovery_keeps_same_track_id`) instead of relying
      on the old ad-hoc centroid gate alone.

**Resume point:** LEVEL 4 — integrate 100DOH as a first-class perception
module (the `HandObjectDetectorAdapter` built in Level 1 is still unused by
any pipeline — this is where that changes).
