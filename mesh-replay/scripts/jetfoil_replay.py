"""Use the 04F release beside this checkout or specify --release /path/to/archive.zip."""
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    candidates = [here.parent.parent/'mesh-replay/scripts', here/'scripts',
                  Path.home()/'.codex/skills/mesh-replay/scripts']
    if os.environ.get('MESH_REPLAY_SCRIPTS'):
        candidates.insert(0, Path(os.environ['MESH_REPLAY_SCRIPTS']))
    for path in candidates:
        if (path/'jetfoil_04f.py').is_file():
            sys.path.insert(0,str(path))
            break
    else:
        raise SystemExit('Set MESH_REPLAY_SCRIPTS to the checkout’s mesh-replay/scripts folder.')
    from jetfoil_04f import main
    main(default_out=here)
