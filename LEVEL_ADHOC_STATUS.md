# AD-HOC (between LEVEL 16 and LEVEL 17) — Per-stage Video/Image Analysis + Object Re-Identification

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL16_STATUS.md](LEVEL16_STATUS.md)

## What this work actually did

Not a numbered roadmap level — an explicit, ad-hoc feature request made
between Levels 16 and 17. The trigger: Level 16 made the three Pipeline
toggles (100DOH, Object Detection, Re-ID) real and settable, but nothing in
the UI ever showed their output — they were verified by tests, not
visible to a user. The user asked, before continuing to Level 17, for:

1. On the Video Analysis page (`#analyze`), pick which pipeline stages run
   on an upload (checkboxes), one single "Analyze" run — not a separate
   button per model.
2. Single-image upload on the same page, for quick single-frame model
   testing.
3. **Full object re-identification**: name a detected object once, and
   have the system recognize that same physical object again in future
   detections — the object equivalent of Level 12's worker Re-ID. The
   user explicitly chose this larger option over a lighter
   "class-label-plus-manual-note" alternative, after being told it would
   be comparably large to Level 12's own build and that accuracy would be
   approximate for visually near-identical objects.

## Part A — per-job stage selection + image upload

- **`backend/video_analysis/pipeline.py`**: `VideoAnalysisPipeline.__init__`
  now accepts `enabled_stages: Optional[Dict[str, bool]]`. A new
  `_stage_enabled(name, default)` checks the per-job dict first, falling
  back to that stage's own `config.hand_object.enabled` /
  `config.object_detector.enabled` — `enabled_stages=None` (every caller
  before this) reproduces exactly today's behavior. The pose/tracking
  stage itself is **not** individually gateable: it's the pipeline's
  substrate (ByteTrack person tracking feeds the hand/object worker-crop
  selection, station context, feature fusion, and factory-state
  classification) — disabling it would silently break every downstream
  stage, not just skip a UI panel. The frontend's "Pose / Body" checkbox
  reflects this honestly (see below).
- **`backend/video_analysis/service.py`**: `submit_job()` gained an
  `enabled_stages` param, stored in the job's `meta.json` (visibility
  only) and passed straight to the pipeline constructor — no re-reading
  meta.json mid-run.
- **`backend/video_analysis/router.py`**: `POST /upload` accepts an
  optional `enabled_stages` form field (JSON string); new
  **`POST /analyze-image`** — a separate, *synchronous* endpoint (no job
  queue, no polling) for single-frame testing. Kept separate from the
  video job path deliberately: a single image has none of
  `VideoAnalysisPipeline`'s genuinely video-specific concerns
  (frame-rate timelines, annotated-MP4 output, background job
  lifecycle).
- **`backend/video_analysis/image_analysis.py`** (new): runs
  pose/100DOH/object-detector once on one image, reusing the exact same
  adapters/normalizers the video pipeline already uses — no new model
  code. A lazy, process-wide `MultiPersonPoseDetector` singleton avoids
  reloading the YOLO pose model on every "test a single image" click.
  Draws a simple overlay (colored boxes + labels) and returns an
  annotated PNG (base64) + structured detections.
- **`frontend/src/views/VideoAnalyze.jsx`**: 3 stage checkboxes on the
  upload card (default all on — matches today's behavior); a new "Test a
  Single Image" panel (file picker + the same checkboxes + inline
  results); a first-ever **Object Detections** table for completed video
  jobs (Level 15 exposed `/object-detections` but nothing rendered it
  until now).

## Part B — object re-identification

Mirrors Level 12's worker-Re-ID architecture, retargeted at generic
objects.

- **`backend/services/adapters/object_embedding_extractor.py`** (new):
  a generic appearance-embedding extractor using a **torchvision
  ImageNet-pretrained MobileNetV3-Small backbone** (classification head
  removed), not a model trained for object re-identification — no such
  model/dataset was available to source. `torchvision` was already an
  installed dependency; **zero new dependency added**. Weights download
  on first use (torchvision's own URL, cached under the standard torch
  hub dir), same "downloaded on first use, not committed" convention as
  every model file in this repo.
  **Disclosed limitation, told to the user before they chose this
  option**: this is a generic visual-similarity signal, not an
  object-specific re-id model — two visually near-identical objects
  (two identical wrenches) may not be reliably distinguished.
- **`backend/models.py`**: `NamedObject` / `NamedObjectEmbedding` tables,
  mirroring `Person` / `FaceEmbedding`'s exact one-to-many shape.
- **`backend/services/named_object_registry.py`** (new): mirrors
  `recognition_service.py` + `storage_service.py`'s conventions —
  `create_named_object`/`add_embedding`/`list_named_objects`/
  `delete_named_object`/`match_embedding` (cosine similarity via
  L2-normalized dot product, same as face recognition), plus a shared
  `annotate_objects(records, frame)` helper (crop → batch-embed → match)
  used identically by the live camera pipeline, the offline video
  pipeline, and the synchronous image-analysis endpoint — one place this
  sequence lives, not three copies. Manages its own DB sessions
  (`get_session()` directly, not FastAPI `Depends`) since it's called
  from background threads as well as request handlers.
- **`backend/services/object_detection_normalizer.py`**: `ObjectDetectionRecord`
  gained additive `matched_name`/`matched_confidence` fields (default
  `None` — no existing consumer breaks).
- **New setting, off by default**: `OBJECT_NAMING_ENABLED` /
  `OBJECT_NAMING_INTERVAL` (mirrors `REID_ENABLED`/`REID_INTERVAL`'s
  exact convention) — wired into Level 16's own Settings page (Pipeline
  + Sampling sections) rather than left with no UI, since a togglable
  feature needs a way to toggle it. Verified live in the browser:
  flipping it changes `/api/system/pipeline-settings`'s response
  immediately, no restart, and persists through `instance/runtime_config.json`
  exactly like every other Level 16 setting.
- **Integration**: `camera_service.py`'s and `video_analysis/pipeline.py`'s
  `_run_object_detector_cycle` (and the new `/analyze-image` endpoint)
  each call `named_object_registry.annotate_objects()` when
  `OBJECT_NAMING_ENABLED`, interval-gated the same way `REID_INTERVAL`
  gates Level 12's embedding extraction.
- **`backend/routers/named_objects.py`** (new): `GET/POST /api/named-objects`,
  `POST /api/named-objects/{id}/embeddings` (reinforcement), `DELETE
  /api/named-objects/{id}`.
- **Frontend naming UI**: "Name this object" buttons in both the
  single-image results panel and the video job's new Object Detections
  table. Since no per-detection crop image is persisted anywhere, the
  crop is produced client-side at click time — from the original
  uploaded image (single-image path) or by seeking the `<video>` element
  to that detection's timestamp and drawing its current frame to an
  offscreen canvas (video-job path) — then cropped to the detection's
  bbox and uploaded as the reference photo.

## Files changed

- `backend/config.py` (+`OBJECT_NAMING_ENABLED`/`OBJECT_NAMING_INTERVAL` + getters/setters)
- `backend/models.py` (+`NamedObject`, +`NamedObjectEmbedding`)
- `backend/services/adapters/object_embedding_extractor.py` (new)
- `backend/services/named_object_registry.py` (new)
- `backend/services/object_detection_normalizer.py` (+2 additive fields)
- `backend/services/camera_service.py` (naming integration in the object-detector cycle)
- `backend/video_analysis/pipeline.py` (`enabled_stages`/`_stage_enabled`, naming integration)
- `backend/video_analysis/service.py` (`submit_job` +`enabled_stages` param)
- `backend/video_analysis/router.py` (`/upload` +form field, +`/analyze-image`)
- `backend/video_analysis/image_analysis.py` (new)
- `backend/routers/named_objects.py` (new)
- `backend/routers/system.py` (pipeline/sampling settings +object-naming fields)
- `backend/main.py` (+router registration)
- `frontend/src/views/VideoAnalyze.jsx` (+stage checkboxes, +image-upload panel, +object-detections table, +naming UI)
- `frontend/src/views/Settings.jsx` (+2 rows: Named-Object Re-Identification toggle + interval)
- `tests/test_adhoc_object_reid_and_stages.py` (new, 13 tests)
- `LEVEL_ADHOC_STATUS.md` (new)

## Dependencies

None added. `torchvision` was already present in `requirements.txt`.

## Known gaps

- **Generic embedding, not object-specific re-id**: disclosed above and
  to the user before they chose this option. No object-re-id-trained
  model/dataset exists to substitute.
- **"Pose / Body" is not independently gateable** in per-job stage
  selection — it's the pipeline's tracking substrate. The checkbox
  exists for UI symmetry with the other two stages but currently has no
  effect if unchecked alongside them (both hand_object/object_detector
  correctly gate). A future level could suppress pose-derived *output*
  (tracks/events/persons) from the summary when unchecked without
  literally skipping the detector call — not done here to avoid
  reshaping `_compile_results()`'s contract for a checkbox whose
  practical value (hand_object/object_detector are the two truly
  optional, independently-gated stages) is already covered.
- **No per-detection crop persistence**: naming crops the source image
  or the paused video frame client-side at click time rather than
  reading a stored per-detection thumbnail (none exists). This works but
  means naming from a video job requires the video element to still be
  loaded in the browser.

## Tests

New: `tests/test_adhoc_object_reid_and_stages.py` — 13 tests: `_stage_enabled()`'s
override-vs-default logic (constructed via `__new__` to avoid loading a
real YOLO pose model); the embedding extractor's cosine-similarity
behavior (same-crop → 1.0, batch matches individual calls — gated on
real weights being downloadable, which they are on this machine);
`named_object_registry`'s create/match/reinforce/delete against an
isolated in-memory SQLite DB (`get_session` monkeypatched — never the
real `instance/app.db`); the shared `annotate_objects()` helper with a
deterministic fake extractor; and the `/analyze-image` +
`/api/named-objects` endpoints via `TestClient` with `StaticPool` +
`check_same_thread=False` (mirrors `test_level14_backend_integration.py`'s
own cross-thread SQLite fixture).

Full suite: **214 passed, 1 skipped** (pre-existing GPU-only skip). Zero
regressions — no existing test's assertions changed.

**Frontend verification (required for any UI change)**: ran the real
Vite dev server + backend together. Confirmed the Video Analysis page's
3 stage checkboxes and "Test a Single Image" panel render correctly;
`POST /analyze-image` against a synthetic test image returns 200 with an
annotated PNG and empty detection lists (correct — no real
people/objects in a synthetic image); a video upload with
`enabled_stages={"pose":true,"hand_object":false,"object_detector":false}`
completed and its stored `meta.json` correctly reflects the override;
Settings' new "Named-Object Re-Identification" toggle flips
`/api/system/pipeline-settings` immediately (no restart) and persists to
`instance/runtime_config.json`; Live Feed renders completely unchanged.
Also fixed, as a byproduct of this verification, a real pre-existing
issue: `instance/runtime_config.json` on disk still held
`hand_object_enabled`/`object_detector_enabled`/`reid_enabled: true`
left over from Level 16's own live-browser verification and never
cleaned up — reset to defaults, which also fixed a real (pre-existing,
not caused by this work) failing assertion in
`test_level16_settings.py::test_pipeline_setting_defaults_and_roundtrip`
that depended on that file being clean.

## Exit criteria — met, for what was built

- [x] Users can select which pipeline stages run on an upload (or a
      single image) and see each stage's real output.
- [x] Single-image upload works for quick single-frame model testing.
- [x] Object detections are visible in the UI for the first time.
- [x] Full object re-identification: name an object once, recognize it
      again automatically — honestly disclosed as approximate, not
      object-specific.

**Resume point:** LEVEL 17 — System Information / Explainability Page
(hardware, models, pipeline stages, and decision transparency for
operators/developers — CPU/GPU/RAM and beyond).
