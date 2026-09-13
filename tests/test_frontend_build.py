"""
LEVEL 18 — "frontend build tests." Catches JS/JSX syntax breakage (an
unclosed tag, a bad import) that no Python test can see, by actually
running the same `npm run build` (vite build) command used throughout
this session's own live-verification workflow, as a real automated
regression check instead of a manually-repeated manual step.

Skipped when frontend/node_modules is missing (a fresh checkout before
`npm install` has run) — mirrors the existing requires_object_detector/
requires_reid_checkpoint pattern of skipping when a real prerequisite
isn't present, rather than failing on an environment gap this test
can't fix.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = REPO_ROOT / "frontend"

requires_npm = pytest.mark.skipif(
    shutil.which("npm") is None or not (FRONTEND_DIR / "node_modules").is_dir(),
    reason="npm not on PATH or frontend/node_modules not installed",
)


@requires_npm
@pytest.mark.smoke
def test_frontend_production_build_succeeds():
    result = subprocess.run(
        ["npm", "run", "build"],
        cwd=str(FRONTEND_DIR),
        capture_output=True, text=True, timeout=180,
    )
    assert result.returncode == 0, (
        f"`npm run build` failed (exit {result.returncode}).\n"
        f"--- stdout ---\n{result.stdout[-4000:]}\n"
        f"--- stderr ---\n{result.stderr[-4000:]}"
    )
    assert (FRONTEND_DIR / "dist" / "index.html").is_file()
