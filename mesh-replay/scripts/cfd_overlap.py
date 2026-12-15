"""Geometric stencil screens only. No priority rules, fringe cells or solver hole cuts."""
from pathlib import Path

import numpy as np


def cell_centres(grid):
    return reduce_corners(grid, lambda a, b: .5*(a+b))


def cartesian_stencil(points, grid, inside):
    """Require all eight surrounding Cartesian centres to be outside the solid."""
    centres = cell_centres(grid)
    if min(inside.shape) < 2:
        raise ValueError("Cartesian stencil needs at least two cells per axis")
    origin = centres[0, 0, 0]
    step = (centres[-1, -1, -1]-origin)/(np.array(inside.shape)-1)
    for axis in range(3):
        if step[axis] <= 0 or not np.allclose(np.diff(centres, axis=axis), np.eye(3)[axis]*step[axis],
                                              atol=1.e-12, rtol=0.):
            raise ValueError("Expected a uniform Cartesian background")
    lo = np.floor((points-origin)/step).astype(int)
    ok = np.all((lo >= 0) & (lo+1 < inside.shape), axis=1)
    valid = np.flatnonzero(ok)
    for offset in np.ndindex(2, 2, 2):
        ok[valid] &= ~inside[tuple((lo[valid]+offset).T)]
    return ok


def reduce_corners(x, operation):
    """Reduce every adjacent 2x2x2 group of centres in index space."""
    for axis in range(3):
        a = np.moveaxis(x, axis, 0)
        x = np.moveaxis(operation(a[:-1], a[1:]), 0, axis)
    return x


def other_body_boxes(points, source, bodies, zones, inside):
    """Flag candidates in any other near-body block's all-fluid stencil bounding box."""
    from scipy.spatial import cKDTree

    tree = cKDTree(points)
    match = np.zeros(len(points), dtype=bool)
    tol = 1.e-11
    for number, name in enumerate(bodies):
        usable = ~reduce_corners(inside[name], np.logical_or)
        if not usable.any():
            continue
        x = cell_centres(zones[name])
        low = reduce_corners(x, np.minimum)[usable]
        high = reduce_corners(x, np.maximum)[usable]
        mid = .5*(low+high)
        half = .5*np.max(high-low, axis=1)+tol
        # Use batches of enclosing cubes, followed by the exact box test.
        for start in range(0, len(mid), 1500):
            batch = slice(start, start+1500)
            hits = tree.query_ball_point(mid[batch], half[batch], p=np.inf)
            counts = [len(ix) for ix in hits]
            if not sum(counts):
                continue
            i = np.repeat(np.arange(len(hits))+start, counts)
            j = np.fromiter((p for row in hits for p in row), dtype=int)
            ok = (source[j] != number) & np.all((points[j] >= low[i]-tol) & (points[j] <= high[i]+tol), axis=1)
            match[j[ok]] = True
    return match


def wing_mask(zones, settings, code):
    """Classify background centres against the deformed, closed wing surfaces."""
    import manifold3d as m

    points = cell_centres(zones["background"])
    flat = np.ascontiguousarray(points.reshape(-1, 3))
    inside = np.zeros(len(flat), dtype=bool)
    for i in range(settings["wings"]):
        name = f"wing_{i+1}"
        patches = [zones[name+s][:, :, 0] for s in ("", "_tip_lo", "_tip_hi")]
        vertices, triangles = code["shell_mesh"](name, patches, 0.)
        obj = m.Manifold(m.Mesh64(np.ascontiguousarray(vertices), np.ascontiguousarray(triangles, dtype=np.uint64)))
        if obj.status() != m.Error.NoError or obj.volume() <= 0:
            raise ValueError(f"{name}: invalid wall solid")
        inside |= np.asarray(obj.winding_number(flat), dtype=bool)
    return inside.reshape(points.shape[:3])


def screen(run, zones, frame, settings, code):
    installed = settings["case"] == "installed"
    if installed:
        audit = frame.get("junctions")
        if not audit:
            raise ValueError("Rerun installed with check_junctions=True to generate the solid masks")
        if any(Path(audit[k]).name != audit[k] for k in ("surface", "masks")):
            raise ValueError("Expected local junction filenames")
        code["verify_junction_files"](run, audit)
        with np.load(run / audit["masks"]) as f:
            inside = {n: f[n] for n in zones}
        boxes = ("passage", "core", "background")
    elif settings["case"] == "gust":
        inside = {"background": wing_mask(zones, settings, code)}
        boxes = ("background",)
    else:
        raise ValueError("--overlap supports only installed and gust")
    for name, mask in inside.items():
        if mask.dtype != bool or mask.shape != tuple(n-1 for n in zones[name].shape[:3]):
            raise ValueError(f"{name}: invalid solid mask")

    bodies = [n for n in zones if n not in boxes]
    probes = []
    for name in bodies:
        q = cell_centres(zones[name][:, :, -3:])
        probes.append(q[~inside[name][:, :, -2:]] if installed else q.reshape(-1, 3))
    points = np.concatenate(probes)
    source = np.repeat(np.arange(len(bodies)), [len(p) for p in probes])
    total = len(points)
    for name in boxes:
        missed = ~cartesian_stencil(points, zones[name], inside[name])
        points, source = points[missed], source[missed]
    result = dict(screened=total, cartesian_misses=len(points))
    if installed:
        failed = ~other_body_boxes(points, source, bodies, zones, inside)
        result["no_complete_box"] = int(failed.sum())
        source = source[failed]
    counts = np.bincount(source)
    result["misses_by_zone"] = {bodies[i]: int(counts[i]) for i in np.flatnonzero(counts)}
    return result
