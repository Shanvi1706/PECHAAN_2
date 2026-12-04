#!/usr/bin/env bash
# =============================================================================
#  build_mac.sh  —  Build the offline PECHAAN 2.0 macOS disk image (.dmg)
# =============================================================================
#  Run on a Mac that has:
#    - Python 3.14 (matches the dev venv; override with PYTHON=/path/to/python)
#    - Node.js 18+ (with npm)
#    - Xcode or the Command Line Tools (`xcode-select --install`) — codesign,
#      hdiutil and clang (Cython) come from there
#
#  Reads from the parent project (..) and writes only inside mac-dmg/
#  (build/, release/). backend/, frontend/, models/ are never modified.
#
#  Architecture: PyInstaller freezes for the Python that runs it — on Apple
#  Silicon this produces an arm64 .dmg. One run = one architecture.
#
#  Usage (from anywhere):
#    mac-dmg/packaging/build_mac.sh
#  Watch progress from another terminal:
#    tail -f mac-dmg/build.log        (when started with the logging command
#                                      from build-mac.md)
#
#  Output:
#    mac-dmg/release/PECHAAN-<version>-arm64.dmg
# =============================================================================
set -euo pipefail

STARTED=$(date +%s)
step() { printf '\n\033[36m==== [%s] %s ====\033[0m\n' "$(date +%H:%M:%S)" "$1"; }

# ── Paths ────────────────────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # .../mac-dmg/packaging
ROOT="$(dirname "$SCRIPT_DIR")"                              # .../mac-dmg
REPO="$(dirname "$ROOT")"                                    # project root
BUILD="$ROOT/build"
OVERRIDES="$ROOT/overrides"

# Python 3.14 by default: the dev venv runs 3.14 and every pinned wheel in
# requirements-build.txt (torch, mediapipe, onnxruntime, …) exists for it.
PYTHON="${PYTHON:-$(command -v python3.14 || command -v python3)}"

echo "Repo    : $REPO"
echo "mac-dmg : $ROOT"
echo "build   : $BUILD"
echo "arch    : $(uname -m)"
echo "python  : $PYTHON ($("$PYTHON" --version 2>&1))"
echo "node    : $(node --version)"

# ── 1. Fresh build working tree ──────────────────────────────────────────────
step "1/7  Preparing build working tree"
rm -rf "$BUILD"
mkdir -p "$BUILD/models"

rsync -a --exclude='__pycache__' --exclude='*.pyc' "$REPO/backend/" "$BUILD/backend/"
rsync -a --exclude='node_modules' --exclude='dist' --exclude='.vite' \
      "$REPO/frontend/" "$BUILD/frontend/"

# Face-recognition packs: buffalo_sc required, buffalo_l optional. Each is
# looked for in models/<pack>/, then models/<pack>.zip, then the repo-root
# <pack>/ folder (where this checkout keeps buffalo_l).
for pack in buffalo_sc buffalo_l; do
    src_pack="$REPO/models/$pack"
    src_zip="$REPO/models/$pack.zip"
    if [ ! -d "$src_pack" ] && [ -f "$src_zip" ]; then
        echo "  $pack folder missing; extracting $pack.zip ..."
        mkdir -p "$BUILD/models/$pack"
        unzip -q -o "$src_zip" -d "$BUILD/models/$pack"
        continue
    fi
    [ -d "$src_pack" ] || src_pack="$REPO/$pack"
    if [ ! -d "$src_pack" ]; then
        if [ "$pack" = "buffalo_sc" ]; then
            echo "ERROR: Missing model pack buffalo_sc (models/buffalo_sc/ or models/buffalo_sc.zip)." >&2
            exit 1
        fi
        echo "  $pack not found — skipping (optional; buffalo_sc is the bundled default)."
        continue
    fi
    rsync -a "$src_pack/" "$BUILD/models/$pack/"
done

# Default live pose engine (RTMPose + YOLOX-nano) — on by default, so required.
if [ ! -f "$REPO/models/pose/rtmpose_m.onnx" ] || [ ! -f "$REPO/models/pose/yolox_nano.onnx" ]; then
    echo "ERROR: Missing models/pose/{rtmpose_m,yolox_nano}.onnx (default live pose engine)." >&2
    exit 1
fi
rsync -a "$REPO/models/pose/" "$BUILD/models/pose/"
# Optional models (object detectors, re-ID, YOLO pose, MediaPipe .task) are
# NOT bundled — users download them in Settings → Models.

[ -f "$ROOT/resources/default.env" ] || { echo "ERROR: Missing resources/default.env" >&2; exit 1; }
cp "$ROOT/resources/default.env" "$BUILD/.env"

# ── 2. Overrides + main.py patch ─────────────────────────────────────────────
step "2/7  Applying overrides"
cp "$OVERRIDES/run_server.py" "$BUILD/run_server.py"
# backend/config.py is NOT overridden: the frozen/Electron-aware path logic
# (PEHCHAN_RESOURCE_DIR / PEHCHAN_DATA_DIR) lives in the real config.py.

# Make main.py serve the React build from config.FRONTEND_DIST (the original
# path is relative to __file__, which is wrong once frozen).
"$PYTHON" - "$BUILD/backend/main.py" <<'PY'
import re, sys
p = sys.argv[1]
src = open(p, encoding='utf-8').read()
new, n = re.subn(r'(?m)^_frontend_dist\s*=.*$',
                 'from .config import FRONTEND_DIST as _frontend_dist', src)
if n == 0:
    sys.exit("Could not find the _frontend_dist line to patch in main.py")
open(p, 'w', encoding='utf-8').write(new)
print(f"  patched _frontend_dist ({n} occurrence)")
PY

# ── 3. Python build venv + deps ──────────────────────────────────────────────
step "3/7  Creating Python build venv & installing deps (largest download: torch)"
VENV="$BUILD/venv"
"$PYTHON" -m venv "$VENV"
PY="$VENV/bin/python"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r "$SCRIPT_DIR/requirements-build.txt"
# Compile backend/services/*.py to native extensions with Cython (falls back
# to plain .py automatically if compilation fails).
"$PY" "$REPO/backend/compile_backend.py" "$BUILD" || echo "  (Cython step failed — continuing with .py sources)"

# ── 4. Build the React frontend ──────────────────────────────────────────────
step "4/7  Building frontend (Vite)"
pushd "$BUILD/frontend" >/dev/null
if [ -f package-lock.json ]; then npm ci; else npm install; fi
npm run build
popd >/dev/null
[ -f "$BUILD/frontend/dist/index.html" ] || { echo "ERROR: frontend build produced no dist/index.html" >&2; exit 1; }

# ── 5. Freeze the backend with PyInstaller ───────────────────────────────────
step "5/7  Freezing backend (PyInstaller, $(uname -m)) — the slowest step"
pushd "$ROOT" >/dev/null
"$PY" -m PyInstaller "$SCRIPT_DIR/pehchan-backend.mac.spec" \
    --noconfirm \
    --distpath "$BUILD/dist" \
    --workpath "$BUILD/pyi-work"
popd >/dev/null
BACKEND_BIN="$BUILD/dist/pehchan-backend/pehchan-backend"
[ -f "$BACKEND_BIN" ] || { echo "ERROR: PyInstaller did not produce $BACKEND_BIN" >&2; exit 1; }
chmod +x "$BACKEND_BIN"

# ── 6. Stamp build date into version.txt ─────────────────────────────────────
step "6/7  Stamping version.txt"
VER_FILE="$ROOT/dist-extras/version.txt"
TODAY="$(date +%Y-%m-%d)"
# Stamp in place for electron-builder, and always put the tracked template
# (with its placeholder) back afterwards — even if packaging fails.
cp "$VER_FILE" "$BUILD/version.template.txt"
trap 'cp "$BUILD/version.template.txt" "$VER_FILE" 2>/dev/null || true' EXIT
sed -i '' "s/<set-at-build-time>/$TODAY/" "$VER_FILE"

# ── 7. Build the disk image (electron-builder) ────────────────────────────────
step "7/7  Packaging macOS .dmg (electron-builder)"
pushd "$ROOT/desktop" >/dev/null
if [ -f package-lock.json ]; then npm ci; else npm install; fi
npm run dist
popd >/dev/null

ELAPSED=$(( $(date +%s) - STARTED ))
printf '\n\033[32m==== DONE in %dm %ds ====\033[0m\n' $((ELAPSED/60)) $((ELAPSED%60))
OUT="$ROOT/release"
echo "Disk image(s) in: $OUT"
ls -lh "$OUT"/*.dmg 2>/dev/null | sed 's/^/  /' || echo "  (no .dmg found — check electron-builder output above)"
echo
echo "NOTE: this .dmg is unsigned/unnotarized. On another Mac, first launch"
echo "requires right-click > Open (or: xattr -dr com.apple.quarantine /Applications/PECHAAN.app)."
