#!/bin/bash
# Optional local arm64 build. No changes to the conda environment or Homebrew.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
export VENV="${MESH_PYHYP_ENV:-$HOME/miniconda3/envs/mach-pyhyp}"
export PATH="/opt/homebrew/bin:$VENV/bin:$PATH"
export PETSC_DIR=/opt/homebrew/opt/petsc CGNS_HOME=/opt/homebrew/opt/cgns
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/open-mpi/lib:/opt/homebrew/opt/libomp/lib
dest="$HOME/Library/Caches/MeshReplay/pyhyp-2.6.3"
test ! -e "$dest" || { echo "$dest already exists. Keeping existing build."; exit 1; }
"$VENV/bin/python" -c "import numpy, mpi4py, cgnsutilities, baseclasses"
test -e "$PETSC_DIR/lib/libpetsc.3.24.dylib" || { echo 'This patch targets Homebrew PETSc 3.24'; exit 1; }
mkdir -p "$(dirname "$dest")"
src=$(mktemp -d "$(dirname "$dest")/build.XXXXXX")
git clone --quiet https://github.com/mdolab/pyhyp.git "$src"
cd "$src"
git checkout --quiet 476c682c10a298859a7b657ca7c9b78f6ca7ee5a
git apply "$here/pyhyp-petsc324.patch"
cp config/defaults/config.LINUX_GFORTRAN.mk config/config.mk
cat >> config/config.mk <<'FLAGS'

PYTHON = $(VENV)/bin/python
PYTHON-CONFIG = $(VENV)/bin/python3-config
F2PY = $(VENV)/bin/f2py
LINKER_FLAGS = -Wl,-undefined,dynamic_lookup
FLAGS
# macOS removes DYLD_* on the way through make's system shell.
sed -i '' 's|$(PYTHON) importTest.py|DYLD_LIBRARY_PATH=/opt/homebrew/opt/open-mpi/lib:/opt/homebrew/opt/libomp/lib $(PYTHON) importTest.py|' src/python/f2py/Makefile
make
"$VENV/bin/python" -c "from pyhyp import pyHyp; import pyhyp.hyp"
mv "$src" "$dest"
echo "Built pyHyp in $dest"
