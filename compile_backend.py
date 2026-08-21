import os
import sys
import shutil
import subprocess
from setuptools import setup
from Cython.Build import cythonize

def compile_services(build_dir):
    # Resolve the absolute path of the backend/services inside the build tree
    build_dir = os.path.abspath(build_dir)
    services_dir = os.path.join(build_dir, "backend", "services")
    if not os.path.exists(services_dir):
        print(f"Directory not found: {services_dir}")
        sys.exit(1)
        
    py_files = [
        os.path.join(services_dir, f)
        for f in os.listdir(services_dir)
        if f.endswith(".py") and f != "__init__.py"
    ]
    
    if not py_files:
        print("No service files found to compile.")
        return

    print(f"Compiling {len(py_files)} Python services to native binaries...")
    
    success = False
    try:
        # Run from build_dir root (NOT backend/) so that --inplace writes .pyd
        # next to each source .py inside backend/services/ (the build root
        # matches the package path, so distutils doesn't prepend an extra
        # "backend/" to the output path.
        orig_cwd = os.getcwd()
        os.chdir(build_dir)
        rel_py_files = [
            os.path.join("backend", "services", os.path.basename(f))
            for f in py_files
        ]
        setup(
            ext_modules=cythonize(rel_py_files, language_level="3", annotate=False),
            script_args=["build_ext", "--inplace"]
        )
        os.chdir(orig_cwd)
        success = True
    except Exception as e:
        print(f"  Cython compilation failed: {e}")
        print("  Skipping Cython — will fall back to plain .py files for PyInstaller.")
    
    if not success:
        return
        
    # Clean up build artifacts and original .py files
    temp_build = os.path.join(build_dir, "build")
    if os.path.exists(temp_build):
        shutil.rmtree(temp_build)
        
    for f in py_files:
        c_file = f.replace(".py", ".c")
        if os.path.exists(c_file):
            os.remove(c_file)
        if os.path.exists(f):
            os.remove(f)
            print(f"  Compiled and removed source: {os.path.basename(f)}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python compile_backend.py <build_directory>")
        sys.exit(1)
    compile_services(sys.argv[1])
