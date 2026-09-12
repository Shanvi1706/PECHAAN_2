# LEVEL 15 — Real-Time UI Integration

**Date:** 2026-09-13
**Branch:** `feat/sam3-concept-search`
**Builds on:** [LEVEL14_STATUS.md](LEVEL14_STATUS.md)

## What this level actually did

Goal: "expose the new intelligence without breaking existing PECHAAN
workflows." Exit criteria: "existing navigation and attendance
features continue to work" — a don't-break-things bar, not a mandate
to build every roadmap bullet across Live Feed, Activity Dashboard, and
Video Analysis in one pass.

This is the **first level touching the frontend at all** (React 19 +
Vite, `frontend/src/`) — every prior level was backend-only. A
dedicated recon pass oriented on it before any design and found the
ground already more built-up than the roadmap's flat bullet list
suggests:

- **No router/state library, no shared API client** — a hash-based
  `view` switch in `App.jsx`, per-view `fetch`. Reused the existing
  `Neumorph.jsx` UI kit (`CardRaised`, `NeuBadge`) rather than adding
  new primitives.
- **Activity Dashboard already substantially implements this level's
  own ask** — just against the *old* binary working/idle system, not
  the new VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/ABSENT/UNKNOWN
  taxonomy. Its own `/api/activity/live` endpoint already reads
  "most-recent-row-per-person" from the DB via a `func.max(started_at)`
  subquery — reused that exact pattern for the new taxonomy instead of
  reaching into live `CameraManager` internals from a router.
- **Video Analysis already has** a real timeline strip, an events
  table, a working canvas-over-media overlay pattern
  (`Sam3Panel.drawSam3Overlay`), and export downloads.
- **A genuine, concrete gap, confirmed by reading the actual code**:
  Levels 4-6's per-job `hand_object.json`/`contact_events.json`/
  `object_detections.json` have been written to every analysis job's
  disk artifacts since those levels shipped — `writer.py::write_all()`
  — but `download_artifact`'s allow-list never included them. This
  data has existed since Level 4/5/6 and had **zero API exposure**
  until now.

**Scope decision**: building all nine Live-Feed overlay types with a
brand-new toggle architecture, every Activity-Dashboard metric, and
every Video-Analysis addition in one pass would be the "giant rewrite"
the project's rules warn against — and Live Feed's ask is the most
architecturally novel of the three (no existing precedent for a *live*
client-side overlay, unlike VideoAnalyze's already-working canvas
pattern). Built the two backend gaps plus one additive frontend
addition per already-existing page; deferred the full Live-Feed
overlay-toggle system explicitly.

## What was built

- **`GET /api/intelligence/current-states`** (new) — most-recent
  `FactoryStateIntervalRecord` per `worker_track_id`, the exact
  most-recent-row-per-key pattern `/api/activity/live` already
  established. Caveat, same tolerance the existing dashboard already
  has for "current" state: reflects a worker's last *closed* interval,
  so it can lag by however long their current one has been open.
- **Three new video-analysis endpoints** — `/{id}/hand-object`,
  `/{id}/contact-events`, `/{id}/object-detections` — read the
  already-written JSON files and return them directly (mirrors
  `get_analysis_timeline`'s own file-read-and-return shape). Verified
  end-to-end: seeded a real job directory, hit each endpoint via
  `TestClient`, confirmed exact round-trip; confirmed 404 for a
  genuinely missing job.
- **`ActivityDashboard.jsx`** — a new, additive "Factory Activity
  State" card (placed right after the existing KPI tiles, using only
  existing `Neumorph.jsx` primitives) showing the new taxonomy's
  last-hour time breakdown plus a per-worker badge list of current
  state. Polled on the same 3-second interval the page's existing live
  section already uses. **Verified live in the browser**: the existing
  dashboard content (KPI tiles, today's timeline, idle breakdown,
  summary table, role assignment) renders completely unchanged; the
  new section renders correctly with a real, correctly-empty state
  ("No worker states recorded yet," `0s` for every metric — matches
  reality, since this environment's live pipeline hasn't produced any
  factory-state data).
- **`VideoAnalyze.jsx`** — additive hand/object contact-event ticks
  rendered as a second, thinner strip under each person's existing
  posture/state timeline row, only when that job actually recorded any
  (a legend line appears only then too). **Verified live in the
  browser** on an existing completed job: the existing timeline,
  player, and every other section render unchanged; the new
  `/contact-events` fetch executes correctly (a graceful, handled 404
  for this particular job, which has no people/data at all).

## Files changed

- `backend/routers/intelligence.py` (+`/current-states`)
- `backend/video_analysis/router.py` (+3 endpoints, +`_read_job_json_artifact` helper)
- `frontend/src/views/ActivityDashboard.jsx` (+additive Factory Activity State section)
- `frontend/src/views/VideoAnalyze.jsx` (+additive contact-event timeline ticks)
- `tests/test_level15_ui_integration.py` (new)
- `LEVEL15_STATUS.md` (new)

## Dependencies

None added.

## Known gaps

- **The full Live-Feed overlay-toggle system is not built** — track,
  identity, pose, hand, object, contact, station, activity-state, and
  confidence overlays, each independently toggleable, as the roadmap
  asks. This needs either a much larger server-side per-overlay-type
  drawing config, or a brand-new live real-time data channel + a
  client-side canvas system (no existing precedent for the *live*
  case, unlike `VideoAnalyze.jsx`'s working canvas-over-media pattern)
  — on its own comparable in size to the rest of this level combined.
  The existing pose-only server-side toggle (`/api/system/pose-settings`)
  is untouched and keeps working exactly as before.
- **Offline-job factory-state/analytics persistence is not built** —
  Levels 9-11's signal is still never written to a video-analysis job's
  disk artifacts at all (`write_all()` never receives it), so
  `VideoAnalyze.jsx` has no equivalent of the Activity Dashboard's new
  section. Separate backend plumbing (`pipeline.py`/`writer.py`
  changes), not "expose what's already there" like this level's other
  three additions.
- **No real job in this environment has actual hand-object/contact
  data** to visually confirm the new `VideoAnalyze.jsx` markers
  rendering with real ticks (only the graceful-empty-state path was
  observable) — all 62 existing jobs in this checkout's history are
  cancelled/empty test runs from earlier levels' own verification
  passes. The code path itself was verified structurally (correct
  fetch, correct conditional rendering, matches the existing
  timeline's own visual/interaction pattern) and the underlying
  `/contact-events` endpoint was independently verified against a
  freshly-seeded fixture job in the test suite.
- **`station_utilization` in `/api/intelligence/analytics` remains
  empty** — inherited directly from Level 14's own disclosed gap
  (station visits aren't persisted yet), not something this level
  could fix without reopening that scope.

## Tests

New: `tests/test_level15_ui_integration.py` — 6 backend tests (the
frontend has no JS test suite in this repo; verified live in a browser
instead, per this level's own verification steps): `/current-states`
empty by default and correctly returning only the most-recent interval
per worker when multiple exist; the three new video-analysis endpoints
each returning a freshly-seeded fixture job's real JSON content
correctly, plus a 404 for a genuinely nonexistent job.

Full suite: **190 passed, 1 skipped** (pre-existing GPU-only skip). No
existing test modified or removed.

**Frontend verification (required for any UI change, per this
session's own rules)**: ran the real Vite dev server + backend
together, navigated the actual app in a browser. Confirmed: Live Feed
unchanged (four camera tiles, live activity panel, all rendering
exactly as before — the literal exit criterion); Activity Dashboard's
existing content fully intact with the new section rendering correctly
alongside it, polling the new endpoints successfully (confirmed via
live network-request inspection, not just visual inspection); Video
Analysis's existing results page rendering unchanged on a real
completed job, with the new `/contact-events` fetch executing and
degrading gracefully (a handled 404) for a job with no such data.

## Exit criteria — met

- [x] "Existing navigation and attendance features continue to work" —
      verified directly in a browser, not assumed: Live Feed, Activity
      Dashboard's pre-existing sections, and Video Analysis's results
      page all render and function exactly as they did before this
      level's changes.

**Resume point:** LEVEL 16 — Settings & Runtime Controls (make the
architecture controllable from PECHAAN Settings — compute
mode/backend, and further settings sections per the roadmap).
