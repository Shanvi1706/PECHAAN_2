# PHASE 2 — Machine zone marking (polygon-based)

**Date:** 2026-09-24
**Branch:** `fix/audit-findings`
**Builds on:** [PHASE1_MULTIMODEL_DETECTION_STATUS.md](PHASE1_MULTIMODEL_DETECTION_STATUS.md),
[LEVEL7_STATUS.md](LEVEL7_STATUS.md) (station/zone/machine context)

## What this phase did

Let an operator draw a polygon around a machine directly on the Live Feed
camera view, name it, tag which detected tool classes are relevant to it,
and persist it — with the system already able to detect when a worker is
standing inside it.

## Correction to the earlier roadmap (found before writing any code)

The roadmap said zone containment was "already fully wired into the live
per-camera tick." A full read of `station_context.py` showed that's true
only for **`Station`** — `compute_worker_station_context()` only ever
checks a *station's* own polygon (`_find_station_for_point`); a station's
nested `Zone` rows are loaded from the DB but never read anywhere in that
file. No zone-level containment check exists in this codebase.

Separately: `Zone` requires a parent `Station` to already exist and has
zero CRUD endpoints (only nested `GET .../zones`), while `Station` already
has full CRUD, carries `camera_id`+`name`+`polygon_json`, and its
point-in-polygon check is already live. **Decision (confirmed with the
user): the "machine zone" the operator draws is a `Station`, not a
`Zone`.** This reused a working CRUD+geometry stack instead of building a
second, parallel one that didn't match the described one-shot
draw→name→save flow. `Zone` is untouched, left for a possible future
finer-grained use.

## Backend changes

- **`Station.relevant_prompts_json`** (new column, `backend/models.py`) —
  same JSON-array-in-Text convention as the existing
  `expected_activities_json`. Migration added to `backend/main.py`'s
  hand-written `_run_migrations()` (this project has no Alembic — raw
  `ALTER TABLE` for existing DBs, plus the column added to the raw
  `CREATE TABLE stations` fallback for a from-scratch DB).
- **`backend/routers/stations.py`** — `relevant_prompts: Optional[List[str]]`
  threaded through `StationCreate`/`StationUpdate`/`StationRead`, same
  `json.dumps`/`json.loads` boundary pattern as `expected_activities`.
  Defaults to `[]`, not omitted, when not provided.
- **`backend/services/station_registry.py`** — `relevant_prompts` added to
  the cached station dict `_load()` builds (for Phase 3 to read) and to
  the YAML bootstrap path.
- **`GET /api/system/pipeline-settings`** — now also returns
  `custom_detection_prompts` (Phase 1's shared vocabulary) so the
  frontend's "relevant tools" picker doesn't need a dedicated new endpoint.
- **No new geometry/point-in-polygon code** — `_find_station_for_point`
  (already live, already tested in `test_level7_station_context.py`) is
  exactly the check the spec asked for. Phase 2's backend work was
  entirely about getting a real polygon into the `stations` table via a
  proper API, not building new detection logic.

## Frontend changes — `frontend/src/views/LiveFeed.jsx`

Extended the existing file (matching the UI-consistency feedback — reused
`CardRaised` and the page's own `.lf-ctl` toolbar-button class, no new
components elsewhere, fluid flex-based layout matching the rest of the
file, no new breakpoints).

- **Coordinate mapping**: the live feed is a plain `<img>` on an MJPEG
  stream (no `<video>`, no pre-existing overlay canvas on it). An SVG
  overlay absolutely positioned over the `<img>`, with
  `viewBox="0 0 {naturalWidth} {naturalHeight}"` read off the image's own
  `onLoad` event, gets automatic screen↔native pixel mapping via the
  standard `svg.createSVGPoint()` + `getScreenCTM().inverse()` technique —
  no manual scale-factor math, no new backend field needed for camera
  resolution.
- **"⬛ Draw Zone" toggle** in the existing header control row
  (superadmin-only, single-camera view only). While active: click adds a
  polygon point (circle + connecting line), a small toolbar shows the
  point count with Undo/Finish (Finish disabled under 3 points).
- **Naming form**, shown once the polygon is closed: name input +
  checkbox-style chips for each of the currently configured
  `custom_detection_prompts`, Save/Cancel. Save posts to
  `POST /api/stations` with the camera's id, the polygon, and the
  selected `relevant_prompts`.
- **Existing zones** for the selected camera are fetched
  (`GET /api/stations`, filtered client-side by `camera_id`) and rendered
  as translucent polygons whenever not actively drawing, with a small
  labeled list (name + delete, `DELETE /api/stations/{id}`) in the corner.
- Also fixed a second stale "no industrial tools" claim in this same file
  (the Object Detection button's tooltip) that Phase 1 missed — found
  while working in this exact area.

## Verification

- Full `pytest tests/`: **326 passed, 1 skipped** (up from 324 — 3 new
  tests: `relevant_prompts` round-tripping through create/patch/get, and
  an end-to-end integration test that creates a station through the real
  FastAPI router, confirms `station_registry`'s cache picks it up via its
  own `refresh()` call with zero manual intervention, then confirms
  `compute_worker_station_context()` correctly reports a synthetic
  worker's foot point as inside vs. outside that real polygon).
- Migration verified against the real `instance/app.db`, not just a fresh
  test DB (confirmed the column was added via `PRAGMA table_info`), and a
  live backend restart + real `POST`/`GET`/`DELETE /api/stations` round
  trip via `curl`.
- `npm run build` clean.
- **Full live browser verification, twice**: once against a synthetic
  frame (to independently isolate and confirm the SVG coordinate-mapping
  technique, since the sandboxed test browser initially had no real
  camera access — see below), and once against the **actual live MacBook
  camera feed** once it started producing real frames mid-session: drew a
  4-point polygon around a real whiteboard, named it "Whiteboard Station",
  tagged a relevant tool, saved it, confirmed it persisted to the real DB
  with correctly-scaled native-resolution coordinates, confirmed it
  re-rendered as an overlay after a full page reload, and confirmed via
  `GET /api/intelligence/current-states` that the live pipeline actively
  reports a `station_id` field per tracked worker against this exact
  station (a worker wasn't standing inside this particular polygon at
  that moment, but the field being live and queryable, combined with the
  deterministic pytest integration test above, confirms the detection
  path works end-to-end). Cleaned up all test stations afterward.

### A real environment issue found and diagnosed during testing

The first full round-trip attempt hung indefinitely on "Saving…" with the
`POST /api/stations` request never even reaching the backend. Traced to:
this sandboxed browser had repeatedly opened long-lived MJPEG `<img>`
connections (from switching between both cameras, each of which stays
open forever once started since the backend holds a multipart stream
open waiting for frames) — these saturated the browser's per-origin
HTTP/1.1 connection limit and starved the new POST request from ever
being dispatched. Confirmed via: a direct `fetch()` to the same endpoint
from a fresh tab with no open streams completed in 7ms. Not a bug in this
phase's code — flagging it because a real user rapidly switching cameras
in one browser tab could hit the same thing; not fixed here since it's a
browser-connection-limit interaction with the existing MJPEG streaming
design (LEVEL 3-era), not something Phase 2 introduced or is positioned
to fix.

## Known gaps

- Editing an existing zone's polygon shape isn't implemented (only
  read/delete) — not required by the spec, reasonable fast-follow.
- The zone-drawing toolbar doesn't hide itself if the camera stops mid-draw
  (minor polish, not found to cause any actual error — just a stale
  toolbar visible over a "Camera Stopped" state).
- `relevant_prompts` isn't consumed anywhere yet — that's explicitly
  Phase 3's job (interaction flagging).

## Exit criteria — met

- [x] Operator can draw a polygon zone around a machine on the camera feed.
- [x] Zone is named and persisted (as a `Station` row via the real API).
- [x] Zone tags which detected tool classes are relevant to it.
- [x] System detects when a worker is standing inside it — confirmed via
      a deterministic integration test and live inspection of the running
      pipeline's per-worker `station_id` field.

**Resume point:** Phase 3 — interaction flagging (zone presence + a
relevant-tool detection near the person → a persisted interaction event).
