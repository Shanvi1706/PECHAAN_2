# LEVEL 12 — Multi-Camera Spatial Intelligence

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL11_STATUS.md](LEVEL11_STATUS.md)

## What this level actually did

Goal: "enable worker continuity across cameras without relying
exclusively on faces." Exit criteria: "a worker moving between
overlapping cameras can maintain a consistent global worker
association when evidence is sufficient." Recon confirmed this is
fully greenfield — zero prior code for homography/calibration/handoff/
overlap/Re-ID anywhere in the repo, even the project's own
`FACTORY_INTELLIGENCE_AUDIT.md:647` states the gap explicitly.

**Live-only**: the exit criterion is inherently about *simultaneous*
multi-camera continuity. The offline pipeline analyzes one video file
in isolation with no "other camera" to hand off to, so this is the
first level that legitimately doesn't wire into
`video_analysis/pipeline.py` — only `CameraSource`/`CameraManager`.

**Re-ID model — asked, not assumed**: the user was asked explicitly
whether to (a) ship a crude deterministic appearance placeholder,
(b) skip appearance evidence entirely this level, or (c) add a real
Re-ID model now. Chose (c). Investigation found the PyPI package named
`torchreid` is a *third-party* repackaging (`torchreid-pip`) of Kaiyang
Zhou's `deep-person-reid` research repo, not an official release — it
declares no `install_requires` and drags in a full training framework
(8+ dataset loaders, `gdown`) to reach one inference class. Rather than
depend on that, this level **vendors** just the OSNet architecture
(`osnet.py`, 672 lines → trimmed to the one variant used, MIT license,
attributed) from the canonical GitHub repo, and downloads a real
MSMT17-trained OSNet x0.25 checkpoint from the original author's own
Hugging Face mirror (`huggingface.co/kaiyangzhou/osnet`, plain HTTPS,
MIT-licensed) — no new pip dependency, mirrors Level 4's own precedent
of vendoring 100DOH's code rather than depending on an unofficial
package.

**Verified, not assumed, that the vendored architecture matches the
checkpoint**: loaded the real 9.34 MB checkpoint into the vendored
model — 565/567 tensors matched by name and shape (the 2 mismatches are
`classifier.weight`/`classifier.bias`, expected: the checkpoint's
training head was sized for MSMT17's 4101 identities, and this
adapter never uses the classifier — inference reads the 512-d
`fc`-layer embedding). A same-image forward pass produced cosine
similarity 1.0; benchmarked at **~7.8 ms/crop on this M5 Pro (MPS)**
with the model warmed up.

## What was built

- **`backend/models.py`** — `CameraCalibration` (per-camera homography
  + the raw correspondences that produced it) and `CameraOverlap`
  (declares an overlapping camera pair plus each camera's own
  handoff-zone polygon — "camera zones" and "overlap definitions"
  collapse into this one concept, since a zone's relevance to handoff
  is inherently pairwise). Both use a loose, non-FK `camera_id`
  reference, same reasoning as `Station.camera_id` (Level 7) — cameras
  live in `instance/cameras.json`, not the DB.
- **`backend/services/camera_registry.py`** (new, mirrors
  `station_registry.py`) — cached `get_calibrations()`/`get_overlaps()`
  with an optional `config/camera_overlap.yaml` bootstrap that only
  fires when both tables are empty.
- **`backend/services/camera_geometry.py`** (new, mirrors
  `station_geometry.py`) — `compute_homography()`/`apply_homography()`
  via `cv2` (already a hard dependency; no new one added). Zone
  membership reuses `station_geometry.point_in_polygon` directly.
  Verified: a 4-point calibration round-trips every corner exactly and
  maps a midpoint correctly.
- **`backend/services/adapters/osnet_arch.py`** (new, vendored) — the
  OSNet x0.25 architecture only, `gdown`-dependent code stripped.
- **`backend/services/adapters/reid_extractor.py`** (new, mirrors
  `ObjectDetectorAdapter`'s shape) — `ReIDExtractorAdapter`
  (lazy singleton), `is_available()` (with a best-effort one-time
  download attempt via stdlib `urllib`, never a new dependency),
  `extract(crop) -> 512-d L2-normalized embedding`. Uses
  `RuntimeManager.get_torch_device()` properly from the start — unlike
  `HandObjectDetectorAdapter`/`ObjectDetectorAdapter`'s documented
  "auto-pick, not wired to RuntimeManager" gap, this adapter controls
  its own load path so there's no reason to inherit that gap.
- **`backend/services/worker_identity_link.py`** (new, the handoff
  engine) — module-level, process-wide state (mirrors
  `feature_cache.py`'s own "genuinely global" precedent, the only
  prior module needing this shape). One entry point, `observe()`,
  handles both directions symmetrically: a worker's tick inside a
  configured zone is simultaneously a candidate to resolve against the
  *other* camera's pending observations, and a fresh observation the
  other camera can resolve against later. Confidence combines
  time-gap recency + appearance cosine similarity (when both sides
  have an embedding) with a strong boost on a `person_id` (face) match
  — the "when evidence is sufficient" exit criterion, gated by
  `HANDOFF_MIN_CONFIDENCE` (default 0.55; pure timing with no
  appearance/face evidence caps at 0.3, deliberately insufficient
  alone). Purely additive — no existing `worker_track_id`/`person_id`
  field is rewritten anywhere; a cross-camera identity stays a
  resolvable link, not a retrofitted global id.
- **Wired into `CameraSource` only**, right after
  `_run_station_context_cycle`: `_run_handoff_cycle` checks each
  worker's point against configured overlap zones
  (`_matching_handoff_overlaps`), extracts an embedding when
  `REID_ENABLED` (interval-gated per worker via `REID_INTERVAL`,
  mirrors `HAND_OBJECT_INTERVAL`'s shape), and calls `observe()`,
  exposing confirmed links as `live_worker_handoffs`.
- **`backend/config.py`** — `REID_ENABLED` (default false),
  `REID_MODEL_PATH`, `REID_INTERVAL`, `HANDOFF_MIN_CONFIDENCE`, same
  env-gated shape as every prior optional capability.

## Files changed

- `backend/models.py` (+`CameraCalibration`, `CameraOverlap`)
- `backend/services/camera_registry.py` (new)
- `backend/services/camera_geometry.py` (new)
- `backend/services/adapters/osnet_arch.py` (new, vendored)
- `backend/services/adapters/reid_extractor.py` (new)
- `backend/services/worker_identity_link.py` (new)
- `backend/config.py` (+`REID_*`/`HANDOFF_*` config block)
- `backend/services/camera_service.py` (+`_run_handoff_cycle`, `_matching_handoff_overlaps`, wiring)
- `tests/test_level12_multicamera.py` (new)
- `LEVEL12_STATUS.md` (new)

## Dependencies

None added to `requirements.txt`. One new *asset* (not committed, same
as every other model file): `models/reid/osnet_x0_25_msmt17.pth`
(9.34 MB, downloaded from `huggingface.co/kaiyangzhou/osnet`, MIT
license, sha256 `cf55163d...4aa6e18` — verified against the source's
own `x-linked-etag`).

## Known gaps

- **No real multi-camera deployment to validate discriminability
  against** — the same-image cosine-similarity-1.0 check confirms the
  model loads and runs correctly, but real-world Re-ID discriminative
  power (same person in two different cameras vs. two different
  people) can't be validated without actual footage from overlapping
  cameras, which doesn't exist in this environment. Documented, not
  hidden.
- **Zone geometry is per-camera frame coordinates, not floor-plane** —
  `CameraCalibration`/`camera_geometry.py`'s homography gives the
  "common coordinate system" build item as a general capability (a
  future level or the UI could use it for floor-plan visualization or
  distance-based reasoning), but the handoff engine's own zone checks
  deliberately use simple frame-coordinate polygons (mirrors Level 7's
  own `Station.polygon_json` convention) — calibration isn't on the
  hot-path's critical dependency chain, so a deployment can configure
  overlap zones without ever calibrating a homography.
- **A single `CameraOverlap` row is symmetric by construction** (a
  worker can hand off in either direction through the same zone pair)
  — there is no separate "one-way" overlap concept; not asked for by
  the roadmap, and real overlapping cameras are bidirectional in
  practice.
- **`worker_identity_link`'s pending-observation lists are in-memory,
  bounded (`maxlen=50` per camera, `maxlen=200` confirmed links) and
  process-lifetime only** — no persistence, consistent with every
  prior level's deferral to Level 14.
- **`CameraOverlap`/`CameraCalibration` have no REST API or UI yet** —
  Level 14/15's explicitly-named job; today they're populated only via
  direct DB access or the optional `config/camera_overlap.yaml`
  bootstrap.

## Tests

New: `tests/test_level12_multicamera.py` — 14 tests: homography
round-trip and its `>=4 points` validation; `camera_registry`'s
empty-by-default state, DB round-trip, and YAML-bootstrap-only-when-
empty (mirrors `test_level7_station_context.py`'s own fixture shapes);
`worker_identity_link.observe()`'s full rule set (no pending
observation, high-appearance-similarity link, past-window rejection,
low-similarity-and-no-identity rejection, person_id-match-alone
acceptance, uninvolved-camera rejection) plus `get_recent_links()`;
and one real-inference test (behind `requires_reid_checkpoint`, mirrors
the existing `requires_handobdet`/`requires_object_detector` pattern)
confirming the actual downloaded checkpoint produces a valid,
L2-normalized, deterministic embedding.

Full suite: **163 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — met

- [x] "A worker moving between overlapping cameras can maintain a
      consistent global worker association when evidence is
      sufficient" — `worker_identity_link.observe()` returns a
      confirmed link only when combined confidence clears
      `HANDOFF_MIN_CONFIDENCE`; verified directly that pure spatial/
      temporal coincidence alone (no appearance, no face match) caps at
      0.3 and never crosses that threshold, while a real appearance
      match or a face (`person_id`) match does — "sufficient evidence"
      is a real, tested gate, not a rubber stamp.

**Resume point:** LEVEL 13 — Performance & Hardware Optimization
(exploit both target machines — Mac MPS/Core ML and RTX 5080 TensorRT/
CUDA — without two different applications; a resource-aware scheduler
tiering CORE/IMPORTANT/OPTIONAL/BACKGROUND work).
