#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [[ -x "$HOME/miniconda3/python.app/Contents/MacOS/python" && -f verified/gust/run/manifest.json ]] &&
    "$HOME/miniconda3/bin/python" -c "import pyvista, h5py" 2>/dev/null; then
    open -n "$HOME/miniconda3/python.app" --env "PYTHONEXECUTABLE=$HOME/miniconda3/bin/python" --args "$PWD/tools/render_pyvista.py" gust
elif [[ -f verified/gust/run/manifest.json ]] && python3 -c "import pyvista, h5py" 2>/dev/null; then
    exec python3 tools/render_pyvista.py gust
else
    open pyvista_views/gust.html
fi
