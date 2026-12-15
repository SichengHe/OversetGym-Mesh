"""Reproduce the Cartesian-stencil experiment from the accompanying geometric data."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from scipy.optimize import linprog
from scipy.spatial import cKDTree
import manifold3d as m

HERE = Path(__file__).resolve().parent
E = np.eye(3)
OFFSETS = np.array(list(np.ndindex(2, 2, 2)))
FACTORS = range(1, 9)


def box_distance(points, triangles):
    """Min L-infinity distance from exterior probes to the triangulated boundary.

    A nearest vertex gives an upper bound U. Retain every triangle/probe
    pair whose bounding box intersects the probe cube of radius U. For each
    pair, apply the 13 triangle-box separating axes in scaled coordinates.
    """
    tree = cKDTree(points)
    ub = tree.query(triangles.reshape(-1, 3), p=np.inf)[0].min() + 1.e-10
    lo, hi = triangles.min(axis=1), triangles.max(axis=1)
    hits = tree.query_ball_point(.5*(lo+hi), .5*(hi-lo).max(axis=1)+ub, p=np.inf)
    a = np.repeat(np.arange(len(hits)), [len(x) for x in hits])
    b = np.fromiter((j for row in hits for j in row), dtype=int)
    keep = ((points[b] >= lo[a]-ub) & (points[b] <= hi[a]+ub)).all(axis=1)
    a, b = a[keep], b[keep]
    assert len(a)
    edges = np.roll(triangles, -1, axis=1) - triangles
    normal = np.cross(edges[:, 0], edges[:, 1])
    directions = np.cross(edges[:, :, None, :], E[None, None, :, :])
    axes = np.concatenate((np.broadcast_to(E, (len(triangles), 3, 3)),
                           normal[:, None, :], directions.reshape(-1, 9, 3)), axis=1)
    scale = np.abs(axes).sum(axis=2, keepdims=True)
    axes /= np.where(scale > 0, scale, 1)
    projection = axes @ triangles.transpose(0, 2, 1)
    left, right = projection.min(axis=2), projection.max(axis=2)
    middle = np.einsum("ijk,ik->ij", axes[a], points[b])
    gap = np.maximum(left[a]-middle, middle-right[a]).max(axis=1)
    k = gap.argmin()
    return float(gap[k]), int(b[k]), int(a[k])


def witness(point, tri):
    """Independently solve the point-to-triangle problem by linear programming."""
    mat = np.vstack((tri.T, -tri.T))
    res = linprog([0, 0, 0, 1], A_ub=np.c_[mat, -np.ones(6)], b_ub=np.r_[point, -point],
                  A_eq=[[1, 1, 1, 0]], b_eq=[1], bounds=(0, None), method="highs")
    if not res.success:
        raise ValueError(res.message)
    return res.fun, res.x[:3] @ tri


def classify(x, solids):
    x = np.ascontiguousarray(x)
    flags = np.zeros(len(x), dtype=bool)
    for body in solids:
        flags |= np.asarray(body.winding_number(x), dtype=bool)
    return flags


def get_pose(data, frame):
    probes = data['probes'][frame]
    assert probes.shape == (6784,3)
    solids, triangles = [], []
    for v, f in zip(data['vertices'][frame],data['faces'][frame]):
        obj = m.Manifold(m.Mesh64(np.ascontiguousarray(v), np.ascontiguousarray(f, dtype=np.uint64)))
        assert obj.status() == m.Error.NoError and obj.volume() > 0.
        solids.append(obj)
        triangles.append(v[f])
    assert not classify(probes, solids).any()
    return probes, np.concatenate(triangles), solids, data['edge'], data['h'], data['dims']


def flagged(probes, solids, origin, h, shape):
    """Test adjacent centre stencils, classifying only the distinct sites actually queried."""
    idx = np.floor((probes-origin)/h).astype(np.int64)
    assert (idx >= 0).all() and (idx+1 < shape).all()
    stride = np.array([shape[1]*shape[2],shape[2],1])
    ids = (idx @ stride)[:,None] + (OFFSETS @ stride)[None,:]
    keys, inverse = np.unique(ids.ravel(), return_inverse=True)
    sites = origin + np.array(np.unravel_index(keys,shape)).T*h
    inside = classify(sites, solids)
    return inside[inverse].reshape(len(probes), 8).any(axis=1)


def construct(probes, u, close, surface, edge, h, dims, solids, r):
    """Place a bracketing centre just inside one closest wall triangle."""
    point = probes[u]
    normal = np.cross(surface[1]-surface[0],surface[2]-surface[0])
    normal /= np.linalg.norm(normal)
    site = close + .001*(surface.mean(axis=0)-close) - 1.e-7*normal
    assert classify(site[None,:],solids)[0] and np.max(abs(site-point)/(h/r)) < 1
    phase = np.mod((site-edge)/(h/r)-.5,1.)
    failures = flagged(probes,solids,edge+(.5+phase)*(h/r),h/r,dims*r)
    assert failures[u]
    return phase, site, int(failures.sum()), u


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,default=HERE)
    args = ap.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    with np.load(HERE/'wings.npz',allow_pickle=False) as archive:
        data = {k:archive[k] for k in archive.files}
    assert len(data['times_ms']) == 41
    examples = {}
    minimum = np.inf
    with (args.out/'screen.csv').open('w',newline='') as stream:
        writer = csv.writer(stream,lineterminator='\n')
        writer.writerow(['frame','time_ms','clearance','refinement']+
                        ['shift_' + ''.join(map(str,x)) for x in OFFSETS])
        for frame,time_ms in enumerate(data['times_ms']):
            p, tri, solids, edge, h, dims = get_pose(data,frame)
            gap, u, v = box_distance(p/h,tri/h)
            check, close = witness(p[u]/h,tri[v]/h)
            assert abs(gap-check) < 1.e-8
            minimum = min(minimum,gap)
            if gap*7 < 1.:
                examples[frame] = construct(p, u, close*h, tri[v], edge, h, dims, solids, 7)
            # The two minima agree to roundoff. Use the later pose for the example.
            if frame == 28:
                saved = (frame,u,v,p[u],close*h,tri[v],edge,h,dims,solids, gap)
                printed = flagged(p,solids,edge+(.5+np.array([.854,.408,.214]))*h/7,h/7,dims*7)
                assert printed.sum()==1 and printed[4734]
            assert np.all((p-edge)/h > 1.5) and np.all((p-edge)/h < dims-1.5)
            for r in FACTORS:
                counts = [int(flagged(p,solids,edge+(.5+.5*x)*(h/r),h/r,dims*r).sum()) for x in OFFSETS]
                if r==1:
                    assert counts[0]==int(data['baseline'][frame])
                if r*gap>1.:
                    assert max(counts)==0
                writer.writerow([frame,time_ms,format(gap,'.12g'),r,*counts])
            stream.flush()
            print(frame, gap, 1/gap, flush=True)
    frame, u, v, point, close, surface, edge, h, dims, solids, gap = saved
    assert abs(gap-minimum)<1.e-10
    assert len(examples) == 25
    with (args.out/'constructed.csv').open('w', newline='') as stream:
        writer = csv.writer(stream,lineterminator='\n')
        writer.writerow(['frame','time_ms','delta_x','delta_y','delta_z','flagged_probes','probe'])
        for i, (shift, site, count, probe) in examples.items():
            writer.writerow([i, data['times_ms'][i], *shift, count, probe])
    r = int(np.floor(1/minimum))
    assert r == 7
    phase, site, _, _ = examples[frame]
    result = dict(frame=frame, probe=u, triangle=v, min_clearance=minimum,
                  reciprocal=1/minimum, probe_m=point.tolist(), closest_m=close.tolist(),
                  inside_m=site.tolist(), spacing_m=h.tolist(), refinement=r, shift=phase.tolist())
    (args.out/'witness.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)


if __name__=='__main__':
    main()
