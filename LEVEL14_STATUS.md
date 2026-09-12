# LEVEL 14 — Backend/API/Database Integration

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL13_STATUS.md](LEVEL13_STATUS.md)

## What this level actually did

Goal: "make intelligence a native PECHAAN backend feature" — normalized
API resources for workers/tracks/detections/contacts/objects/stations/
activity intervals/state transitions/analytics/model-runtime-telemetry,
preferring event/interval storage over one row per frame. Exit
criteria: "restarting the backend does not destroy active configuration
or historical intelligence records."

This is the level every prior level since Level 4 has explicitly
deferred persistence and REST API work to. A full router/model
inventory (via a dedicated recon pass) found the ground was more
uneven than the roadmap's flat resource list suggests:

- **Already satisfied, verified not assumed**: "active configuration"
  already survives a restart — `Station`/`Zone`/`Machine`/`Workpiece`/
  `Material` (Level 7), `CameraCalibration`/`CameraOverlap` (Level 12),
  and `RuntimeManager`'s mode (`instance/runtime_settings.json`,
  Level 1) are all already DB/file-persisted. "workers" is already
  substantially covered — `Person`+`WorkerRole` exist and are exposed
  via ~17 inline routes in `main.py` plus `activity.py`'s `/roles`
  endpoints. "detections" is already covered by `DetectionLog`
  (already event-debounced, not per-frame) and `cameras.py`'s
  `/detections*` endpoints.
- **The real gap**: every interval/event Levels 5, 9-11 compute lived
  only in bounded, in-memory structures — `ContactEventTracker._closed`,
  `_factory_state_interval_history` deques — with no DB table at all.
  A restart destroyed every one of them, directly violating the exit
  criterion. Stations had DB rows but no REST API (Level 7's own
  explicit deferral, finally paid off here).

## Scope: what was built, and what was deliberately not

Building all ten of the roadmap's named resources as full CRUD APIs in
one pass would be the "giant rewrite" this project's own rules warn
against. Built:

- **Stations REST API** — `backend/routers/stations.py`, Level 7's own
  deferred item.
- **Contacts** — Level 5's closed `ContactEvent`s, now durably
  persisted.
- **Activity intervals / state transitions** — Level 9-11's closed
  factory-state intervals, now durably persisted. Treated as *one*
  resource, not two: a state transition is the boundary between two
  intervals, so a second table storing the same fact from the other
  angle would be redundant.
- **Model/runtime telemetry** (history, not just current state —
  `/api/system/runtime` already covers current state live) — an
  audit-log table for every `RuntimeManager.set_mode()` call.
- **Analytics** — a computed endpoint over the newly-persisted
  contacts/intervals. Zero changes to `factory_analytics.py` itself:
  its functions were already pure over "a list of dicts" (Level 11's
  own design), so feeding them DB-queried dicts instead of only the
  in-memory deque needed no new logic there.

**Deliberately deferred, disclosed here, not silently dropped:**

- **Tracks** — `FaceTrack` (Level 3) has no `first_seen` timestamp
  today, and its close-event hook (`cull()`) lives deep inside
  `CameraSource._loop()`. Wiring real track-interval persistence
  safely is a bigger, separate lift than this pass's other four items
  combined, and risks a rushed edit to a delicate, already-hardened
  integration (Level 3's own hard rule about `BaseTrack._count` being
  a process-wide global). Follow-up work, not this level's.
- **Objects** — Level 6 has no object-level Re-ID (documented
  repeatedly since Level 5), so there's no way to shape a real
  interval/event for "this object was present from T1 to T2" yet.
  Persisting raw per-frame detections would directly violate "prefer
  event/interval storage... not one row per frame." Needs Re-ID work
  first, same conclusion Level 11 reached for the tool/workpiece split.
- **Station visits** — `StationDwellTracker.pop_closed_visits()`
  (Level 11) still only feeds the in-memory `_station_visit_history`
  deque, not a DB table. `station_utilization` in the new `/analytics`
  endpoint is therefore correctly empty, not fabricated.

No new database — SQLite stays (the roadmap's own "do not introduce
another database only for architectural fashion"); nothing in this
session suggests SQLite is a bottleneck. No new auth — confirmed
(again, via the recon pass) that zero authentication exists on any
router in this app; new endpoints follow the same convention as every
existing one rather than introducing a one-off exception to a
pre-existing, already-tracked gap.

## What was built

- **`backend/models.py`** — `ContactEventRecord` (mirrors `ContactEvent`'s
  dataclass fields exactly), `FactoryStateIntervalRecord` (mirrors the
  `closed_interval` dict shape), `RuntimeTelemetryEvent` (mirrors
  `PersonHistory`'s append-only audit-log pattern). Indexed on
  `camera_id`/`worker_track_id`/`start_ts`/`event_type`/`station_id`/
  `state`/`changed_at` — the roadmap's own named index list.
- **`ContactEventTracker.pop_undrained()`** (additive) — drains
  genuinely-new closed events since the last call, for a durable DB
  write. `update()`/`record()`/`live_events()`/`finalize()` are
  completely unchanged; verified with a dedicated non-regression test.
  One disclosed, minor gap: a same-window flicker-merge that extends an
  *already-drained* event's duration doesn't re-queue it (documented in
  the method's own docstring — a narrow timing coincidence, not
  engineered around).
- **`CameraSource._run_analytics_cycle`** (additive) — now also drains
  `pop_undrained()` and the just-appended interval history into a
  short-lived DB session via a new `_persist_intelligence_records`
  helper, only opened when there's actually something new to write.
  Wrapped in its own `try/except`, separate from the analytics-snapshot
  computation, so a DB failure never blocks the in-memory signal.
- **`RuntimeManager.set_mode()`** (additive) — logs one
  `RuntimeTelemetryEvent` row after every mode change, wrapped so a
  logging failure never blocks the mode change itself.
- **`backend/routers/stations.py`** (new) — list/get/create/patch/
  delete for stations (+nested zones/machines lists), calling
  `station_registry.refresh()` after every write.
- **`backend/routers/intelligence.py`** (new) — read-only (mirrors
  `DetectionLog`/`ActivityLog`'s own GET-only precedent):
  `/contacts`, `/activity-intervals` (both filterable + paginated via
  `cameras.py`'s existing `{total, page, page_size, items}` envelope),
  `/analytics` (computed, default last-24h window), `/runtime-telemetry`.

## Files changed

- `backend/models.py` (+`ContactEventRecord`, `FactoryStateIntervalRecord`, `RuntimeTelemetryEvent`)
- `backend/services/contact_event_tracker.py` (+additive `pop_undrained()`)
- `backend/services/camera_service.py` (`_run_analytics_cycle` +DB writes, +`_persist_intelligence_records`)
- `backend/services/runtime_service.py` (`set_mode()` +DB write, +`_log_telemetry`)
- `backend/routers/stations.py` (new)
- `backend/routers/intelligence.py` (new)
- `backend/main.py` (+2 router registrations)
- `tests/test_level14_backend_integration.py` (new)
- `LEVEL14_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **Tracks and objects are not persisted** — see the deferral reasoning
  above. Both are real, named roadmap resources; both need more
  infrastructure (a `first_seen` field + a safer `cull()` hook for
  tracks; object-level Re-ID for objects) before a genuine
  interval-shaped table makes sense.
- **Station visits are not persisted** — `/analytics`' `station_utilization`
  is correctly empty as a result, not a bug.
- **A narrow flicker-merge edge case** in `pop_undrained()` (documented
  in its own docstring) can leave an already-drained contact event's
  DB row with a slightly shorter duration than its final in-memory
  value, if a drain happens to land exactly between two merge-window
  flickers.
- **No new auth** — every new endpoint follows the app's existing,
  already-tracked "no backend auth" convention. Not a new regression,
  but also not fixed; still an open item in `[[security_audit_findings]]`.
- **No DB migration tooling used** — new tables appear via
  `Base.metadata.create_all()` at import time (verified directly
  against the real `instance/app.db`), the same ad-hoc convention every
  prior level's new tables have used. A real migration framework (the
  `alembic` dependency already sits unused in `requirements.txt`) is
  still not actually wired up — pre-existing, not newly introduced.

## Tests

New: `tests/test_level14_backend_integration.py` — 9 tests:
`pop_undrained()`'s drain-exactly-once behavior and its non-interference
with existing `ContactEventTracker` behavior; the three new tables
round-tripping through an in-memory SQLite session; the full
`stations.py` CRUD path (create→list→get→patch→delete) via FastAPI's
`TestClient` with `get_session` overridden to a throwaway in-memory DB
(StaticPool + `check_same_thread=False`, since `TestClient` dispatches
across threads — never the real `instance/app.db`); `intelligence.py`'s
contacts/activity-intervals/analytics/runtime-telemetry endpoints
against seeded rows; and — the literal exit criterion — a dedicated
test that writes rows via one engine/session, disposes it (a real
on-disk SQLite file, not `:memory:`, so this actually simulates a
process teardown), then opens a completely fresh engine/session against
the same file and confirms the rows are still there.

Full suite: **184 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

## Exit criteria — met, for what was built

- [x] "Restarting the backend does not destroy active configuration or
      historical intelligence records" — verified directly, not
      assumed, for every resource this level actually persists
      (`test_historical_records_survive_a_simulated_restart`). Tracks/
      objects/station-visits are honestly out of scope this level (see
      Known gaps) — the claim is scoped to what was built, not
      overstated to cover the full roadmap resource list.

**Resume point:** LEVEL 15 — Real-Time UI Integration (expose the new
intelligence — track/identity/pose/hand/object/contact/station/
activity-state overlays, an activity dashboard, video-analysis timeline
— without breaking existing PECHAAN navigation/attendance workflows).
