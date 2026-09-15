"""
Ad-hoc fixes — two user-reported issues:

1. A real SQLAlchemy connection-pool leak: five routers (backup.py,
   fingerprint_attendance.py, activity.py, intelligence.py, stations.py)
   passed `database.get_session` — a plain, non-generator function —
   directly to FastAPI's `Depends()`. FastAPI has no way to close a
   dependency that isn't a generator, so every request through one of
   these routes leaked a pooled connection. Under real concurrent
   traffic (the Activity/Intelligence dashboards polling every few
   seconds) this exhausted the pool (10 + 20 overflow) within minutes,
   surfacing as `sqlalchemy.exc.TimeoutError` 500s across the app,
   including on unrelated routers whose own connections were also
   starved. Every other router in this codebase already avoids this by
   wrapping `get_session()` in a local `get_db()` generator (see
   cameras.py/reports.py/retention.py/late_permissions.py) — the fix
   applies that same pattern to the five leaking routers.

2. The Activity Dashboard and Daily Review pages appeared to have a
   huge blank area at the bottom of the page, scrolling well past their
   real content. Root cause: App.jsx's `AdminDashboard` catch-all render
   condition fired for every admin-gated `view`, including 'activity'
   and 'dailyreview' — both of which already have their own dedicated
   top-level component and are NOT one of AdminDashboard's own `section`
   cases (persons/archived/report/premises/cameras/analyze/system/
   sysinfo). AdminDashboard's own outer layout shell still rendered (an
   empty full-viewport-height block) stacked below the real page's
   content, inflating the scrollable container far past what the actual
   content needed.
"""
import inspect

import pytest

from backend.routers import backup, fingerprint_attendance, activity, intelligence, stations


# ── 1. Connection-pool leak ──────────────────────────────────────────────────

LEAK_FIXED_ROUTERS = [backup, fingerprint_attendance, activity, intelligence, stations]


@pytest.mark.smoke
@pytest.mark.parametrize("router_module", LEAK_FIXED_ROUTERS, ids=lambda m: m.__name__)
def test_router_never_passes_bare_get_session_to_depends(router_module):
    """A regression here (someone adding a new `Depends(get_session)`
    call, or reverting the local get_db wrapper) would silently
    reintroduce a per-request connection leak."""
    src = inspect.getsource(router_module)
    assert "Depends(get_session)" not in src, (
        f"{router_module.__name__} passes get_session directly to Depends() — "
        f"this leaks a pooled DB connection on every request (see get_db docstring)."
    )


@pytest.mark.smoke
@pytest.mark.parametrize("router_module", LEAK_FIXED_ROUTERS, ids=lambda m: m.__name__)
def test_router_get_db_is_a_closing_generator(router_module):
    """Confirms each router's own local get_db() is a real generator
    dependency (yield + close in finally), not a plain function — a
    plain function reintroduces exactly the same leak this fixes."""
    assert hasattr(router_module, "get_db"), f"{router_module.__name__} has no get_db()"
    assert inspect.isgeneratorfunction(router_module.get_db)

    gen = router_module.get_db()
    db = next(gen)
    assert db is not None
    with pytest.raises(StopIteration):
        next(gen)  # drives the generator through its `finally: db.close()`


# ── 2. AdminDashboard stacking under standalone admin views ─────────────────

@pytest.mark.smoke
def test_app_jsx_excludes_standalone_views_from_admin_dashboard():
    """AdminDashboard.jsx only handles persons/archived/report/premises/
    cameras/analyze/system/sysinfo as a `section` — 'activity' and
    'dailyreview' each have their own dedicated top-level component and
    must never also render AdminDashboard's empty shell alongside them."""
    app_jsx = (
        __import__("pathlib").Path(__file__).resolve().parent.parent
        / "frontend" / "src" / "App.jsx"
    ).read_text(encoding="utf-8")

    assert "STANDALONE_ADMIN_VIEWS" in app_jsx
    assert "'activity'" in app_jsx.split("STANDALONE_ADMIN_VIEWS", 1)[1].split("\n", 1)[0]

    admin_dashboard_line = next(
        line for line in app_jsx.splitlines() if "<AdminDashboard" in line
    )
    assert "STANDALONE_ADMIN_VIEWS.has(view)" in admin_dashboard_line, (
        "AdminDashboard's render condition no longer excludes standalone "
        "admin views — this reintroduces the empty-shell-stacked-below-"
        "real-content bug (huge blank scroll area on Activity/Daily Review)."
    )
