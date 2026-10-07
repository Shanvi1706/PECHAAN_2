"""
Fix frozen PyInstaller EXE (error 1114) by replacing broken VC runtime DLLs
that PyInstaller bundles with correct versions from System32.

The onnxruntime binaries do NOT need .text section patches — they work
correctly as-shipped from site-packages. Only the VC runtime DLLs are broken.
"""
import os
import shutil

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
DIST = os.path.join(ROOT, "build", "dist", "pehchan-backend")
INTERNAL = os.path.join(DIST, "_internal")
SYSTEM32 = os.environ.get("SystemRoot", "C:\\Windows") + "\\System32"

VC_DLLS = ["msvcp140.dll", "MSVCP140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"]


def fix_vc_runtime():
    """Replace broken VC runtime DLLs in _internal with correct System32 copies."""
    print("=== Replacing broken VC runtime DLLs from System32 ===")
    ok = True
    for dll in VC_DLLS:
        src = os.path.join(SYSTEM32, dll)
        dst = os.path.join(INTERNAL, dll)
        if not os.path.exists(src):
            print(f"  WARNING: {src} not found, skipping")
            ok = False
            continue
        src_size = os.path.getsize(src)
        dst_size = os.path.getsize(dst) if os.path.exists(dst) else 0
        shutil.copy2(src, dst)
        print(f"  {dll}: {dst_size} -> {src_size} bytes")
    return ok


if __name__ == "__main__":
    if fix_vc_runtime():
        print("\nVC runtime DLLs replaced. Frozen EXE should no longer crash on startup.")
    else:
        print("\nSome DLLs could not be replaced - check warnings above.")
