<#
================================================================================
 build_windows.ps1  —  Build the offline Pehchan Windows installer
================================================================================
 Run on a Windows 10/11 machine that has installed:
   - Python 3.11+ (matching the dev runtime; 3.13 recommended) on PATH
   - Node.js 18+ (with npm) on PATH

 This script ONLY reads from the parent project (..) and writes inside
 windows-exe\. The original backend/, frontend/, models/ are never modified.

 Usage (from the windows-exe directory):
   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1

 Output:
   windows-exe\release\Pehchan-Setup-<version>.exe
================================================================================
#>
$ErrorActionPreference = 'Stop'

function Step($msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }

# ── Paths ────────────────────────────────────────────────────────────────────
$ScriptDir = $PSScriptRoot                       # ...\windows-exe\packaging
$Root      = Split-Path $ScriptDir -Parent       # ...\windows-exe
$Repo      = Split-Path $Root -Parent            # project root (parent of windows-exe)
$Build     = Join-Path $Root 'build'
$Overrides = Join-Path $Root 'overrides'

Write-Host "Repo       : $Repo"
Write-Host "windows-exe: $Root"
Write-Host "build dir  : $Build"

# ── 1. Fresh build working tree ──────────────────────────────────────────────
Step '1/7  Preparing build working tree'
if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }
New-Item -ItemType Directory -Path $Build | Out-Null

function Robocopy-Tree($src, $dst, $extraArgs) {
    $args = @($src, $dst, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP') + $extraArgs
    robocopy @args | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($src -> $dst), code $LASTEXITCODE" }
    $global:LASTEXITCODE = 0
}

# backend source (skip caches)
Robocopy-Tree (Join-Path $Repo 'backend')  (Join-Path $Build 'backend') @('/XD', '__pycache__')
# frontend source (skip node_modules + any prebuilt dist; we rebuild cleanly)
Robocopy-Tree (Join-Path $Repo 'frontend') (Join-Path $Build 'frontend') @('/XD', 'node_modules', 'dist', '.vite')
# models: copy the two pack folders. If a pack folder is missing but its .zip is
# present (e.g. models\buffalo_l.zip), extract it into the pack folder first.
New-Item -ItemType Directory -Path (Join-Path $Build 'models') | Out-Null
foreach ($pack in 'buffalo_sc', 'buffalo_l') {
    $srcPack = Join-Path $Repo "models\$pack"
    $srcZip  = Join-Path $Repo "models\$pack.zip"
    if (-not (Test-Path $srcPack) -and (Test-Path $srcZip)) {
        Write-Host "  $pack folder missing; extracting $pack.zip ..."
        Expand-Archive -Path $srcZip -DestinationPath $srcPack -Force
    }
    if (-not (Test-Path $srcPack) -and $pack -ne 'buffalo_sc') {
        Write-Host "  $pack not found locally - skipping (optional; buffalo_sc is the bundled default)."
        continue
    }
    if (-not (Test-Path $srcPack)) {
        throw @"
Missing model pack: $srcPack
The models\ folder is git-ignored, so it is not cloned automatically.
Copy 'models\$pack\' (the .onnx files) from the dev machine into this project's
models\ folder, OR place 'models\$pack.zip' there and re-run this script.
"@
    }
    Robocopy-Tree $srcPack (Join-Path $Build "models\$pack") @()
}

# Pose models (live body-pose overlay) — ON by default, same tier as
# buffalo_sc/buffalo_l above, so missing it fails the build loudly rather
# than shipping an .exe where that always-on feature silently doesn't work.
$srcPose = Join-Path $Repo 'models\pose'
if (-not (Test-Path $srcPose)) {
    throw "Missing models\pose (yolox_nano.onnx, rtmpose_m.onnx) — needed for live body-pose detection, which is on by default. Copy it from the dev machine and re-run."
}
Robocopy-Tree $srcPose (Join-Path $Build 'models\pose') @()

# Optional-feature models (object_detector/*, reid/*, yolov8m-pose.pt,
# yolov8n-pose.pt, yolo11n.pt) are intentionally NOT staged/bundled here —
# they're downloaded on demand at runtime from Settings > Models (see
# backend/services/model_catalog.py), straight into the app's writable
# per-user data dir, instead of being baked into the installer. This keeps
# the installer small; only the two models the app is useless without
# (buffalo_sc/buffalo_l face recognition + the default pose pair above)
# still get staged into the build.

# Stage the bundled default config as .env (the literal .env name is git-ignored)
$defaultEnv = Join-Path $Root 'resources\default.env'
if (-not (Test-Path $defaultEnv)) { throw "Missing resources\default.env" }
Copy-Item $defaultEnv (Join-Path $Build '.env') -Force

# ── 2. Overlay overrides + patch main.py ─────────────────────────────────────
Step '2/7  Applying overrides'
Copy-Item (Join-Path $Overrides 'run_server.py')      (Join-Path $Build 'run_server.py') -Force
# backend\config.py is NOT overridden here anymore — the frozen/Electron-aware
# path-resolution logic (RESOURCE_DIR/DATA_DIR, PEHCHAN_RESOURCE_DIR/
# PEHCHAN_DATA_DIR) now lives directly in the real backend/config.py (merged
# in), so the robocopy of backend\ above already produced a correct,
# fully-current build\backend\config.py. The old overrides\backend\config.py
# was a stale, long-unmaintained snapshot that silently dropped every config
# setting added since it was last touched — kept in the repo only as a
# reference/history of the path-resolution contract it originally defined,
# never copied into a build again.

# Stage the bundled default .env (tracked as resources\default.env, since the
# literal name ".env" is git-ignored) into the build root as ".env".
$defEnv = Join-Path $Root 'resources\default.env'
if (Test-Path $defEnv) {
    Copy-Item $defEnv (Join-Path $Build '.env') -Force
} else {
    # Fallback: minimal CPU-only defaults so the build never blocks on a missing file.
    Set-Content (Join-Path $Build '.env') "FACE_MODEL_PACK=buffalo_sc`r`nUSE_CUDA=0`r`nCCTV_RTSP_URLS=`r`n"
}

# One-line patch: make main.py resolve the React build from config.FRONTEND_DIST
# (the original computes it relative to __file__, which is wrong once frozen).
$mainPy = Join-Path $Build 'backend\main.py'
$content = Get-Content $mainPy -Raw
$patched = [regex]::Replace(
    $content,
    '(?m)^_frontend_dist\s*=.*$',
    'from .config import FRONTEND_DIST as _frontend_dist'
)
if ($patched -eq $content) { throw 'Could not find the _frontend_dist line to patch in main.py' }
Set-Content $mainPy $patched -NoNewline

# ── 3. Python build venv + deps ──────────────────────────────────────────────
Step '3/7  Creating Python build venv & installing deps'
$Venv = Join-Path $Build 'venv'
python -m venv $Venv
$Py = Join-Path $Venv 'Scripts\python.exe'
& $Py -m pip install --upgrade pip
# CPU-only torch/torchvision, from their own index — installed BEFORE the
# rest of requirements-build.txt (which lists ultralytics, needing torch, but
# deliberately omits torch/torchvision itself) so pip doesn't resolve the
# default CUDA-bundled build (several GB larger; unneeded since this app's
# GPU path goes through onnxruntime-gpu, not torch). Required by
# backend/services/byte_face_tracker.py (live face re-ID tracking — every
# camera needs this), backend/video_analysis/detector.py (offline pose) and
# backend/vehicle_intel/ (vehicle detection/tracking).
& $Py -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
& $Py -m pip install -r (Join-Path $ScriptDir 'requirements-build.txt')
# Compile core Python backend services with Cython (may fall back to .py
# if MSVC is not available — that's fine, PyInstaller handles both).
& $Py (Join-Path $Repo 'backend\compile_backend.py') $Build


# ── 4. Build the React frontend ──────────────────────────────────────────────
Step '4/7  Building frontend (Vite)'
Push-Location (Join-Path $Build 'frontend')
npm ci
npm run build
Pop-Location
if (-not (Test-Path (Join-Path $Build 'frontend\dist\index.html'))) {
    throw 'Frontend build did not produce dist\index.html'
}

# ── 5. Freeze the backend with PyInstaller ───────────────────────────────────
Step '5/8  Freezing backend (PyInstaller)'
Push-Location $Root
& $Py -m PyInstaller (Join-Path $ScriptDir 'pehchan-backend.spec') `
    --noconfirm `
    --distpath (Join-Path $Build 'dist') `
    --workpath (Join-Path $Build 'pyi-work')
Pop-Location
$BackendExe = Join-Path $Build 'dist\pehchan-backend\pehchan-backend.exe'
if (-not (Test-Path $BackendExe)) { throw "PyInstaller did not produce $BackendExe" }

# Replace broken VC runtime DLLs — PyInstaller bundles broken versions that
# cause error 1114 (DLL_INIT_FAILED). Use real System32 copies instead.
# NOTE: onnxruntime binaries do NOT need .text patches — they work as-shipped.
Step '5b/8  Replacing broken VC runtime DLLs'
& $Py (Join-Path $ScriptDir 'fix_frozen_exe.py')

# ── 6. Stamp build date into version.txt ─────────────────────────────────────
Step '6/8  Stamping version.txt'
$verFile = Join-Path $Root 'dist-extras\version.txt'
$today   = Get-Date -Format 'yyyy-MM-dd'
(Get-Content $verFile -Raw).Replace('<set-at-build-time>', $today) |
    Set-Content $verFile -NoNewline

# ── 7. Build the Electron installer ──────────────────────────────────────────
Step '7/8  Packaging Electron installer (electron-builder)'
Push-Location (Join-Path $Root 'desktop')
npm install --production=false
npm run dist
Pop-Location

Step 'DONE'
$out = Join-Path $Root 'release'
Write-Host "Installer(s) in: $out" -ForegroundColor Green
Get-ChildItem $out -Filter '*.exe' -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Host "  $($_.FullName)" -ForegroundColor Green }
