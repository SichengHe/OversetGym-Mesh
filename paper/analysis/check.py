"""Audit the reported counts and check the constructed stencils with NumPy alone."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
OFFSETS = np.array(list(np.ndindex(2, 2, 2)))


def solid_angle(centres, tri):
    """Sum the oriented solid angles of a closed surface around each query."""
    winding = []
    for centre in centres:
        a, b, c = (tri - centre).transpose(1, 0, 2)
        A, B, C = np.linalg.norm(tri - centre, axis=-1).T
        num = np.sum(a * np.cross(b, c), axis=-1)
        den = (A * B * C + A * np.sum(b*c, axis=-1) +
               B * np.sum(c*a, axis=-1) + C * np.sum(a*b, axis=-1))
        winding.append(np.arctan2(num, den).sum() / (2*np.pi))
    w = np.array(winding)
    assert np.allclose(w, np.rint(w), rtol=0, atol=1.e-6)
    return np.abs(w) > .5


def verify(rows, root):
    with np.load(HERE/'wings.npz', allow_pickle=False) as data:
        p, v, f = data['probes'], data['vertices'], data['faces']
        h, edge = data['h']/7, data['edge']
        assert np.array_equal(rows[::8,4], data['baseline'])
        assert np.array_equal(rows[::8,1], data['times_ms'])
    with (root/'constructed.csv').open() as stream:
        shifts = list(csv.DictReader(stream))
    frames = np.flatnonzero(rows[::8,2]*7 < 1)
    assert [int(x['frame']) for x in shifts] == frames.tolist() and len(shifts) == 25
    for x in shifts:
        i, u = int(x['frame']), int(x['probe'])
        assert int(x['flagged_probes']) == 1
        shift = np.array([float(x['delta_'+axis]) for axis in 'xyz'])
        assert np.all((0 <= shift) & (shift < 1))
        for delta in ([shift, [.854, .408, .214]] if i == 28 else [shift]):
            origin = edge + (.5+np.asarray(delta))*h
            lower = np.floor((p[i,u]-origin)/h)
            sites = origin+(lower+OFFSETS)*h
            tri = np.concatenate([vv[ff] for vv,ff in zip(v[i],f[i])])
            assert solid_angle(sites, tri).any(), (i,u,delta)
            assert not solid_angle(p[i,u][None],tri).any()
    print("Confirmed 25 constructed failures and the rounded example by solid-angle summation.")


def audits():
    with (HERE/'cfd-preflight.csv').open() as stream:
        records = list(csv.DictReader(stream))
    fans = [x for x in records if x['example'].startswith('installed')]
    wings = [x for x in records if x['example']=='gust/41-frames']
    assert len(fans)==24 and len(wings)==41
    assert all(float(x['min_scaled_jacobian'])>0 for x in wings+fans)
    assert all(x['uncovered_faces']==x['multiply_assigned_faces']=='0' for x in wings)
    assert all(x['closed_shells']=='82' and x['bc_count']=='0' for x in fans)
    assert sum(int(x['cartesian_misses'])>0 for x in wings)==33
    assert [int(x['uncovered_faces']) for x in fans if x['phase']=='0'
            and x['example'] in ('installed','installed/streamlined')]==[720,674]
    cyl, = json.loads((HERE/'cylinder.json').read_text())
    assert (cyl['bc_count'], cyl['directed_1to1'], cyl['cells']) == (4,2,7680)
    assert cyl['uncovered_faces']==cyl['multiply_assigned_faces']==0
    files = json.loads((HERE/'fan-reuse.json').read_text())
    for field, total, equal in [('march_cache',22,20), ('reference_sha256',270,264)]:
        a,b = files['baseline'][field],files['edited'][field]
        assert len(a)==len(b)==total
        assert sum(b[key]==a.get(key) for key in b)==equal
    print("Consistent cylinder, installed-fan and wing audit records and reference hashes.")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results',type=Path,nargs='?',default=HERE)
    root=parser.parse_args().results
    rows=np.loadtxt(root/'screen.csv',delimiter=',',skiprows=1)
    assert rows.shape==(328,12)
    assert np.array_equal(rows[:,3],np.tile(np.arange(1,9),41))
    ref=np.loadtxt(HERE/'screen.csv',delimiter=',',skiprows=1)
    assert np.array_equal(rows[:,3:],ref[:,3:])
    assert np.allclose(rows[:,:3],ref[:,:3],rtol=0,atol=1.e-9)
    counts=rows[:,4:].reshape(41,8,8)
    pairs=np.count_nonzero(counts,axis=(0,2))
    worst=counts.max(axis=(0,2)).astype(int)
    assert list(pairs)==[292,312,320,307,72,16,0,0]
    assert list(worst)==[6436,2384,308,44,8,2,0,0]
    assert not counts[:,5,0].any()
    assert abs(1/rows[:,2].min()-7.2375051162)<1.e-8
    print("Flagged pose-offset pairs",pairs)
    print("Maximum number of flagged probes",worst)
    print("Reciprocal minimum clearance",1/rows[:,2].min())
    verify(rows,root)
    audits()
