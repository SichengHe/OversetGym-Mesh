#!/bin/bash
# Optional serial Apple Silicon build. Installs into a user cache only.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
export VENV="${MESH_PYHYP_ENV:-$HOME/miniconda3/envs/mach-pyhyp}"
export PATH="/opt/homebrew/bin:$VENV/bin:$PATH"
export PETSC_DIR=/opt/homebrew/opt/petsc CGNS_HOME=/opt/homebrew/opt/cgns
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/open-mpi/lib:/opt/homebrew/opt/libomp/lib
cache="$HOME/Library/Caches/MeshReplay"
"$VENV/bin/python" -c "import numpy, mpi4py, cgnsutilities, baseclasses"
test -e "$PETSC_DIR/lib/libpetsc.3.24.dylib" || { echo 'These patches target Homebrew PETSc 3.24'; exit 1; }
mkdir -p "$cache"

build_mesh_component() (
    name="$1"
    dest="$cache/$name-$2"
    if [ -f "$dest/$name/$4" ]; then
        echo "Keeping existing build at $dest"
        exit 0
    fi
    test ! -e "$dest" || { echo "Incomplete build at $dest. Choose a clean cache before retrying."; exit 1; }
    src=$(mktemp -d "$cache/build.XXXXXX")
    cd "$src"
    git init -q
    git fetch --quiet --depth 1 "https://github.com/mdolab/$name.git" "$3"
    git checkout --quiet --detach FETCH_HEAD
    git apply "$here/$name-petsc324.patch"
    cp config/defaults/config.LINUX_GFORTRAN.mk config/config.mk
    cat >> config/config.mk <<'FLAGS'

PYTHON = $(VENV)/bin/python
PYTHON-CONFIG = $(VENV)/bin/python3-config
F2PY = $(VENV)/bin/f2py
LINKER_FLAGS = -Wl,-undefined,dynamic_lookup
PMAKE = make -j 1
FLAGS
    if [ "$name" = pyhyp ]; then
        # macOS strips DYLD_* on the way through make's system shell.
        sed -i '' 's|$(PYTHON) importTest.py|DYLD_LIBRARY_PATH=/opt/homebrew/opt/open-mpi/lib:/opt/homebrew/opt/libomp/lib $(PYTHON) importTest.py|' src/python/f2py/Makefile
    else
        echo 'LINKER_FLAGS = -Wl,-undefined,dynamic_lookup,-twolevel_namespace' >> config/config.mk
    fi
    make -j1
    test -s "$name/$4"
    cd "$cache"
    mv "$src" "$dest"
)

build_mesh_component pyhyp 2.6.3 476c682c10a298859a7b657ca7c9b78f6ca7ee5a hyp.so
build_mesh_component idwarp 2.6.4 d399e6d214453abc509435b58340dea7fded01c3 libidwarp.so
PYTHONPATH="$cache/pyhyp-2.6.3:$cache/idwarp-2.6.4" "$VENV/bin/python" -c 'import pyhyp.hyp, idwarp.libidwarp; print("MACH mesh extensions available")'
