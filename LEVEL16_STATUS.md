# LEVEL 16 — Settings & Runtime Controls

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL15_STATUS.md](LEVEL15_STATUS.md)

## What this level actually did

Goal: "make the architecture controllable from PECHAAN Settings," with
every setting requiring UI control, backend config, persistence,
runtime effect, and a restart-required indicator where relevant. Exit
criteria: "settings actually change runtime behavior; no decorative
toggles."

**A real, pre-existing bug found and fixed**: `RuntimeManager` (Level 1)
already does this correctly — JSON-persisted, real runtime effect, UI
in `Settings.jsx`. But `config.py`'s *other* live-settable values (pose
enabled/per-camera/engine, smoking enabled, the recognition threshold)
went through a materially weaker mechanism: a plain module-level dict
(`config._runtime`, its own comment said "in-memory; resets on
restart"). These already had UI and real runtime effect but **not
persistence** — exactly Level 16's own "every setting must have...
persistence" requirement, unmet by a feature that predates this
level's roadmap numbering entirely. Fixed by generalizing that dict
into a persisted one (`instance/runtime_config.json`), the same
load-on-import/save-on-write shape `RuntimeManager` already proved
works — every existing `set_*()` function now actually survives a
restart, verified directly (not assumed) with a test that drops the
in-memory dict and reloads from disk.

**Scope, given ~25 named settings across 4 categories**: building full
UI+backend+persistence+runtime-effect for every one would be the
"giant rewrite" this project's rules warn against, and several (GPU
memory budget, max concurrent inference, worker count, "precision"/FP16
mode) have **no existing enforcement mechanism to attach a setting
to** — a toggle for something nothing reads would be the literal
"decorative toggle" the exit criterion forbids. Built one real,
fully-wired setting group per category instead — proving the pattern
across all four rather than fully covering any one (same triage shape
as Level 14's own resource-list scoping):

- **Pipeline**: `hand_object_enabled`, `object_detector_enabled`,
  `reid_enabled` — converted from frozen `os.getenv` constants (bound
  once at import, previously impossible to change without a restart
  *and* with no UI/persistence at all) to live getters, mirroring
  `get_pose_enabled()`'s own shape. Read fresh every tick inside
  `_run_hand_object_cycle`/`_run_object_detector_cycle`/
  `_run_handoff_cycle` — **no restart needed**.
- **Sampling**: `hand_object_interval`, `object_detector_interval`,
  `reid_interval` — same conversion, same three cycle methods' own
  interval checks — **no restart needed**.
- **Intelligence**: `handoff_min_confidence` (read fresh per tick — no
  restart) plus `contact_min_event_seconds`/`contact_merge_gap_seconds`
  and `FactoryStateSmoother`'s `min_segment_seconds`/
  `unknown_grace_seconds`/`min_confidence` — these are baked into
  `ContactEventTracker`/`FactoryStateSmoother` at `CameraSource.__init__`
  construction time, so changing them **requires a restart**, honestly
  labeled as such rather than papered over. This directly covers the
  roadmap's own literal "minimum segment duration" and "grace periods"
  wording.
- **Compute**: `resource_scheduler.py`'s 6 pressure thresholds (Level
  13) plus the cooldown — already read fresh inside
  `get_pressure_level()`/`should_run()` every call, so this is the
  cleanest "immediate effect, no restart" proof of all four. **Verified
  directly**: a dedicated test changes a threshold and confirms
  `get_pressure_level()`'s answer changes in the same process, same
  call — the literal exit criterion, not an API round-trip standing in
  for it.
- **Explicitly deferred, disclosed**: GPU memory budget, max concurrent
  inference, worker count, and precision/FP16 mode — none has an
  enforcement point to attach a real setting to yet (no concurrency
  limiter, no budget-aware admission control, nothing calling Level
  13's own `get_providers_with_options()` in production). `work_rule.py`'s
  idle-verdict thresholds ("idle threshold") are also deferred — they
  drive the long-standing attendance/`ActivityLog` system directly, and
  exposing them carries more product risk than this level's other,
  more contained additions justify.

## What was built

- **`backend/config.py`** — `_load_runtime()`/`_save_runtime()` (mirrors
  `RuntimeManager._load()`/`_save()`'s exact shape); every existing
  `set_*()` now calls `_save_runtime()`; 12 new getter/setter pairs
  across the four categories, each a one-line wrapper over the same
  persisted `_runtime` dict.
- **`backend/services/camera_service.py`** — 5 call sites switched from
  frozen imported constants to live getter calls; the
  `ContactEventTracker`/`FactoryStateSmoother` construction lines now
  pass the getters' *current* values explicitly (the actual reason
  those particular settings are restart-required).
- **`backend/services/resource_scheduler.py`** — threshold/cooldown
  reads switched to `config.get_scheduler_*()`; the module's own
  constants were removed rather than kept as a redundant second
  source of the same default (config.py now owns it canonically).
- **`backend/routers/system.py`** — four new grouped GET/POST endpoints
  (`/pipeline-settings`, `/sampling-settings`, `/intelligence-settings`,
  `/scheduler-settings`), each mirroring `/pose-settings`'s exact
  shape, each response carrying a `requires_restart` flag.
- **`frontend/src/views/Settings.jsx`** — four new sections
  (Pipeline/Sampling/Intelligence/Compute — Resource Scheduler), same
  hand-wired-per-section convention every existing section already
  uses, plus a new small "restart required" badge component (nothing
  like it existed in this file before). **Verified live in the
  browser**: all four sections render with correct real values;
  toggling "Hand/Object Detection" flips immediately, persists through
  a full page reload, and the change is independently confirmed via
  the backend API; Live Feed (the exit criterion's own "don't break
  things" bar) renders completely unchanged.
- **Fixed a real, incidental test-pollution risk this level's own
  persistence change exposed**: `test_smoking_and_percamera_pose.py`
  (pre-dates this session's Level numbering) calls `set_pose_engine`/
  `set_pose_enabled`/`set_pose_enabled_for` directly against the real
  `config` module with no isolation — harmless before this level (the
  old mechanism was in-memory only), but would now leave the *real*
  `instance/runtime_config.json` mutated after every test run. Added
  an autouse fixture that saves/restores `_runtime` and removes the
  file if it didn't exist before, so the test suite never mutates real
  app state — verified directly (ran the file alone, confirmed no file
  is left behind).

## Files changed

- `backend/config.py` (+persistence, +12 new getter/setter pairs)
- `backend/services/camera_service.py` (5 call sites + 2 constructor lines)
- `backend/services/resource_scheduler.py` (threshold reads switched to config getters)
- `backend/routers/system.py` (+4 grouped settings endpoints)
- `frontend/src/views/Settings.jsx` (+4 new sections)
- `tests/test_smoking_and_percamera_pose.py` (+isolation fixture, fixes a side effect this level's own change exposed)
- `tests/test_level13_performance.py` (1-line fix: `resource_scheduler.SCHEDULER_COOLDOWN_SECONDS` → `config.get_scheduler_cooldown_seconds()`, since the module constant it referenced was removed)
- `tests/test_level16_settings.py` (new)
- `LEVEL16_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **GPU memory budget / max concurrent inference / worker count /
  precision (FP16) mode**: no enforcement mechanism exists to attach a
  real setting to yet. Building the enforcement itself (a concurrency
  limiter, budget-aware admission control, or wiring Level 13's
  `get_providers_with_options()` into a live model-loading path) is
  separate, larger work this level didn't take on speculatively —
  exposing a toggle first would be the exact "decorative toggle" the
  exit criterion forbids.
- **`work_rule.py`'s idle-verdict thresholds ("idle threshold")** are
  not exposed — they drive the long-standing attendance/`ActivityLog`
  system directly; deferred for product-risk reasons, not technical
  ones.
- **Five Intelligence settings require a restart** to take effect
  (`contact_min_event_seconds`, `contact_merge_gap_seconds`, and
  `FactoryStateSmoother`'s three thresholds) — they're baked into a
  tracker's constructor at `CameraSource.__init__` time. This is
  disclosed via each setting's own `requires_restart: true`, not
  silently accepted as if it were live.
- **`_run_hand_object_cycle`'s actual pipeline-level effect (e.g.
  `live_hand_object` staying empty) was not observed against a real
  camera feed** — this sandboxed environment's cameras have no real
  video source to detect hands/objects in. The mechanism was instead
  verified by direct code inspection (the call site correctly invokes
  the getter function fresh each tick, not a cached value) plus a
  dedicated automated test proving the *identical* "read fresh, no
  restart" pattern for `resource_scheduler`'s thresholds — the same
  category of constraint as Level 12's "no real footage to validate
  Re-ID against" and Level 13's "no NVIDIA hardware."

## Tests

New: `tests/test_level16_settings.py` — 11 tests: the actual bug fix
(`_runtime` surviving a simulated restart, including `pose_enabled_map`'s
int-key round-trip through JSON); default-fallback and set/get
round-trip for all 12 new getter/setter pairs; the literal "settings
actually change runtime behavior" exit criterion proven directly
(`resource_scheduler.get_pressure_level()` responds to a changed
threshold in the same process, no restart); and all four new router
endpoints (GET shape + `requires_restart` flags, POST round-trip).
Plus a one-line fix to `test_level13_performance.py` (a removed module
constant it referenced) and a new isolation fixture in
`test_smoking_and_percamera_pose.py` (a real side-effect risk this
level's own persistence change exposed in a pre-existing test).

Full suite: **201 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test's assertions changed — only isolation added where a
pre-existing test needed it because of this level's own change.

**Frontend verification (required for any UI change)**: ran the real
Vite dev server + backend together. Confirmed all four new Settings
sections render with correct values and restart badges in the right
places; toggling "Hand/Object Detection" flips immediately, survives a
full page reload (the actual persistence claim, proven in the browser,
not just via `pytest`), and is independently confirmed via a direct
API call; Live Feed renders completely unchanged.

## Exit criteria — met, for what was built

- [x] "Settings actually change runtime behavior; no decorative
      toggles" — every setting built this level either (a) is read
      fresh on the very next tick with no restart, verified directly
      for the resource-scheduler case and confirmed live in the
      browser for the pipeline-toggle case, or (b) is honestly marked
      `requires_restart: true` rather than falsely claiming immediate
      effect. Nothing exposed this level is decorative — each either
      demonstrably changes behavior or says plainly that it needs a
      restart to.

**Resume point:** LEVEL 17 — System Information / Explainability Page
(hardware, models, pipeline stages, and decision transparency for
operators/developers — CPU/GPU/RAM and beyond).
