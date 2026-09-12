# LEVEL 7 — Station / Zone / Machine Context

**Date:** 2026-09-12
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL6_STATUS.md](LEVEL6_STATUS.md)

## What this level actually did

Levels 1-6 all wrapped or extended an existing perception model. Level 7
is different in kind: it adds a new, persisted domain model — Station,
Zone, Machine, Workpiece, Material — and the logic to answer the
roadmap's own example question: "Worker 17 is at Station A, has a hand in
contact with a workpiece, and the machine is active."

Investigation before designing found:

- **No spatial/organizational concept existed anywhere.** "Premises"
  (named in the roadmap's own baseline) is a computed report
  (`backend/routers/reports.py`), not a table. No Zone/Station/Area
  table, no polygon/ROI concept, no point-in-polygon helper, no Shapely
  dependency, anywhere in this app.
- **Two persistence conventions already coexist** in this app: cameras
  use a flat JSON file (`instance/cameras.json`) because camera config is
  simple; almost everything else uses real SQLAlchemy tables because it's
  relational. Stations/zones/machines are inherently relational — DB
  tables were the consistent choice, not a coin-flip.
- **No machine/PLC/sensor integration exists at all.** `Machine.state`
  is honestly a manual field defaulting to `'unknown'` — not a fabricated
  automated signal, mirroring Level 6's honesty about the COCO class gap.
- **Level 14 explicitly owns a stations REST API** ("Add normalized API
  resources for: ... stations ..."). Building CRUD endpoints now would
  preempt that named future level.

## What was built

- **5 new tables in `backend/models.py`**: `Station`, `Zone`, `Machine`,
  `Workpiece`, `Material` — matching the existing ORM style exactly
  (`Integer` PK + `index=True`, plain `ForeignKey`, `datetime.utcnow`
  defaults). Polygons are stored as JSON-encoded `Text`
  (`polygon_json`) — a deliberate, documented deviation from "no JSON
  columns exist yet" in this schema, since nothing before needed to store
  a variable-length list of 2D points. `camera_id` is a loose `Integer`
  reference, matching `ActivityLog.camera_source`'s existing looseness
  (cameras live in a JSON file, not the DB). `Workpiece`/`Material` are
  kept deliberately minimal — richer lifecycle tracking isn't asked for
  yet.
- **5 matching migration blocks in `backend/main.py`'s `_run_migrations()`**
  — normally no-ops (`Base.metadata.create_all()`, already run at import
  time, creates brand-new tables before this function runs) but kept for
  explicit startup logging, matching the existing convention for every
  prior new table. Verified directly: all 5 tables now exist in the real
  `instance/app.db`, created purely additively — zero existing tables
  touched, zero stations rows inserted (confirmed: `0` rows).
- **`backend/services/station_geometry.py`** (new) — `point_in_polygon`
  (ray-casting), `distance_to_polygon`, `polygon_centroid`,
  `bbox_bottom_center` (the "feet point" — a more physically accurate
  stand-in for "where is this person standing" than the bbox center
  Level 4/6 use for their own, different purposes). No Shapely — this
  codebase already hand-rolls its own simple geometry elsewhere
  (`activity_classifier.py`, `object_detection_normalizer.py`).
- **`backend/services/station_registry.py`** (new) — a cached station
  loader (`get_stations()`/`refresh()`), mirroring the existing
  `_emb_cache`/`_name_cache` global-cache-with-manual-refresh pattern
  already in `camera_service.py`. First call bootstraps from an *optional*
  `config/stations.yaml` only when the `stations` table is completely
  empty — mirrors `config/video_analysis.yaml`'s existing role as this
  app's "operator hand-edits YAML to configure infrastructure"
  convention. No file shipped by default (absence = zero stations = zero
  behavior change, the same "off by default" shape every prior level
  used, just via absence instead of a boolean flag) — the expected format
  is documented in the module docstring and exercised directly by tests.
- **`backend/services/station_context.py`** (new) — `StationDwellTracker`
  (resets to 0 on leaving or switching stations, doesn't accumulate a
  cumulative visit total) and `compute_worker_station_context()`, which
  composes station/zone/machine data with Level 4's hand-contact records
  and Level 6's object detections into one answer per worker — the
  literal exit-criterion computation, verified directly against the
  roadmap's own example sentence.
- **Wired into both pipelines**, identically: `CameraSource.live_station_context`
  (live) / `VideoAnalysisPipeline.latest_station_context` (offline), computed
  every tick (no interval gating — pure geometry + in-memory lookups, no
  model call, so there's nothing expensive to throttle). No new JSON
  artifact or DB event log this level — dwell/context is live-exposed
  state only, same as Level 5's contact events before their own future DB
  integration.

## Files changed

- `backend/models.py` (+5 tables)
- `backend/main.py` (+5 migration blocks in `_run_migrations()`)
- `backend/services/station_geometry.py` (new)
- `backend/services/station_registry.py` (new)
- `backend/services/station_context.py` (new)
- `backend/services/camera_service.py` (+`_run_station_context_cycle`, `live_station_context`)
- `backend/video_analysis/pipeline.py` (+`_run_station_context_cycle`, `_latest_object_detection_records`, `latest_station_context`)
- `tests/test_level7_station_context.py` (new)
- `LEVEL7_STATUS.md` (new)

## Dependencies

None added (`pyyaml` was already a transitive dependency via
`video_analysis/config.py`'s existing YAML loading).

## Known gaps

- **No REST API or UI to create a station** beyond direct ORM access or
  the optional YAML bootstrap — deliberate, since Level 14 explicitly
  owns the stations API and Level 15 owns the UI. Not an oversight.
- **No automated machine-state source** — `Machine.state` only ever
  changes via whatever writes to the DB directly; there is no PLC/sensor
  integration anywhere in this codebase to wire up.
- **Dwell/context is in-memory only**, not yet a persisted visit-history
  event log — same deferral Level 5's contact events made before Level
  14's DB integration.
- **`Workpiece`/`Material` tables are registries, not tracked entities** —
  a `Workpiece` row doesn't automatically link to Level 6's live
  `workpiece`-class object detections; the exit-criterion's "nearby
  workpiece" signal comes from Level 6's object-detection stream
  directly, not from querying the `Workpiece` table. Reconciling the two
  (a detected object *becoming* a tracked `Workpiece` row) is future work,
  not asked for by this level's exit criterion.
- **Association uses possibly-stale hand/object snapshots** (the same
  "latest cycle's records, not a live query" approximation Levels 4-6
  already accepted for their own cross-references).

## Tests

Full suite: **98 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed. New coverage: all 4 geometry helpers;
`StationDwellTracker`'s accumulate/reset-on-leave/reset-on-switch
semantics; the exit criterion scenario verified directly against the
roadmap's own example sentence; a worker outside any station reporting
distance instead; zero-stations no-op; `station_registry`'s caching,
refresh, and YAML bootstrap (including that a pre-existing row prevents
the bootstrap from firing/duplicating); and that the 5 new tables create
cleanly against a throwaway DB.

## Exit criteria — met

- [x] "The system can answer: Worker 17 is at Station A, has a hand in
      contact with a workpiece, and the machine is active" —
      `test_exit_criterion_worker_at_station_with_workpiece_and_active_machine`
      constructs exactly this scenario and asserts the composed context
      dict answers it correctly; also verified directly (not just via
      pytest) against both pipelines' real wiring with synthetic data.

**Resume point:** LEVEL 8 — feature fusion layer (a stable temporal
feature vector — presence, occupancy, hand-object contact, distance,
machine state, cycle phase — instead of feeding raw detections directly
into business rules).
