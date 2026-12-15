"""Optional. Rebuild the compact inputs from the original MACH runs."""
import argparse
import csv
import json
from pathlib import Path
import sys
import numpy as np
from cgnsutilities.cgnsutilities import readGrid
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay/scripts"))
from cfd_overlap import cell_centres
from shell import shell_mesh
from mesh import recipe


def extract(run):
    records = json.loads((run/'manifest.json').read_text())['snapshots']
    code = dict(__name__='verification', __file__=__file__)
    exec(recipe('gust', 'mach'),code)
    with (ROOT/'examples/cfd-preflight.csv').open() as f:
        prior = [row for row in csv.DictReader(f) if row['example']=='gust/41-frames']
    assert len(records) == len(prior) == 41
    all_p, all_v, all_f = [], [], []
    for i, record in enumerate(records):
        grid = readGrid(str(run / record['cgns']))
        zones = {b.name:b.coords for b in grid.blocks}
        digest = code['coordinate_digest'](zones.items())
        assert digest == record['cgns_coordinates_sha256']
        if digest != prior[i]['cgns_coordinates_sha256']:
            raise ValueError(f"Frame {i} differs from the paper's reference run")
        current = zones.pop('background')
        if i == 0:
            background = current
            centres = cell_centres(background)
            dims = np.array(centres.shape[:3])
            h = (centres[-1,-1,-1]-centres[0,0,0])/(dims-1)
            edge = background[0,0,0]
            for k in range(3):
                assert np.allclose(np.diff(centres,axis=k),np.eye(3)[k]*h[k],atol=1.e-12,rtol=0.)
        else:
            assert np.array_equal(current,background)
        all_p.append(np.concatenate([cell_centres(zones[n][:,:,-3:]).reshape(-1,3) for n in sorted(zones)]))
        walls = [shell_mesh(n,[zones[n+s][:,:,0] for s in ('','_tip_lo','_tip_hi')],0.)
                 for n in ('wing_1','wing_2')]
        all_v.append([v for v,f in walls])
        all_f.append([f for v,f in walls])
        if i == 0:
            first = zones['wing_1'].copy()
    np.savez_compressed(HERE/'wings.npz', h=h, edge=edge, dims=dims,
        vertices=all_v, faces=np.array(all_f,dtype=np.int32), probes=all_p,
        times_ms=[round(1000*s['time_seconds'],6) for s in records],
        baseline=[int(r['cartesian_misses']) for r in prior], first=first)


def illustrations(cylinder,fan):
    c = readGrid(str(cylinder/'mesh_000.cgns')).blocks[0].coords
    zones = {b.name:b.coords for b in readGrid(str(fan/'mesh_000.cgns')).blocks}
    data = {name:v[:,:,0,:] for name,v in zones.items() if name.startswith("rotor_")
            and name.split("_")[-1].isdigit() and len(name.split("_"))==2}
    assert len(data)==45
    np.savez_compressed(HERE/'panels.npz', cylinder=c[:,2,:,:2],
                        ring=zones['rotor_ring'][:,12,0,1:],**data)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run',type=Path)
    ap.add_argument('--cylinder',type=Path,default=ROOT/'verified/mach/cylinder/run')
    ap.add_argument('--fan',type=Path,default=ROOT/'examples/installed/streamlined/run')
    args=ap.parse_args()
    extract(args.run)
    illustrations(args.cylinder,args.fan)
