"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": 'cylinder',
    "backend": 'mach',
    "overset": False,
    "radius": 0.5,
    "layers": 25,
    "phase": 0.0,
    "frames": 1,
}
REFERENCE = {'kind': 'image', 'sha256': '2c53a1c19d7e9f43e6b4b8a1acf8d0381c840dd499467d0502d539481c10df07', 'observed': 'Circular profile with a 1 m diameter.', 'assumed': 'Uniform 1 m span and open ends. The background grid is optional.'}

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import tempfile

try:
    import numpy as np
except ModuleNotFoundError:
    raise SystemExit("Install NumPy first with python -m pip install numpy")

HOME = Path(__file__).resolve().parent
TAU = 2 * np.pi


def xyz(x, y, z):
    return np.stack(np.broadcast_arrays(x, y, z), axis=-1)


def box(*ranges):
    return xyz(*np.meshgrid(*(np.linspace(*axis) for axis in ranges), indexing="ij"))


def background(p, *ranges):
    if p["backend"] == "mach":
        return mach_cartesian(ranges)
    return box(*ranges)


def rotate(a, angle, axis=0):
    # Right-handed. A scalar or one angle per node, in radians.
    b = a.copy()
    j, k = (axis + 1) % 3, (axis + 2) % 3
    c, s = np.cos(angle), np.sin(angle)
    b[..., j] = c * a[..., j] - s * a[..., k]
    b[..., k] = s * a[..., j] + c * a[..., k]
    return b


def extrude(surface, delta, p, directory, label, edge, distance):
    """Map (ni,nj,3) to (ni,nj,nk,3). delta is the analytic outer offset."""
    if p["backend"] == "numpy":
        u = np.linspace(0, 1, p["layers"]) ** 1.55
        return surface[:, :, None, :] + delta[:, :, None, :] * u[:, None]
    return march([surface], p, directory, label, distance, edge)[0]


def march(patches, p, directory, label, distance, edge=None, **overrides):
    # The marching output is a reference template. The assembled frames are Plot3D.
    import pyhyp
    from cgnsutilities.cgnsutilities import readGrid
    opts = dict(patches=patches, N=p["layers"], marchDist=distance,
                s0=p.get("first_spacing", distance / (4 * p["layers"])),
                outerFaceBC="overset" if p["overset"] else "farfield",
                autoConnect=False, unattachedEdgesAreSymmetry=False, families=label)
    if ((label == "blade" and p["case"] == "jetfoil") or
            (p["case"] == "installed" and label in ("blade", "cowl", "wing"))):
        opts.update(volSmoothIter=0, epsE=0.1)
    if edge:
        opts["BC"] = {1: {"jLow": edge, "jHigh": edge}}
    opts.update(overrides)
    hyp = pyhyp.pyHyp(options=opts)
    hyp.run()
    path = directory / (label + ".cgns")
    hyp.writeCGNS(str(path))
    coords = [b.coords.copy() for b in readGrid(str(path)).blocks]
    if len(coords) != len(patches):
        raise ValueError("Unexpected number of CGNS zones")
    path.unlink()  # pyHyp output is a local, pre-motion template.
    return coords


def cgns_digest(path, inspect=None):
    # CGNS/HDF5 container metadata can change even when the coordinates are identical.
    from cgnsutilities.cgnsutilities import readGrid
    grid = readGrid(str(path))
    if cylinder_euler():
        cylinder_boundaries(grid)
    elif SETTINGS["case"] == "gust":
        wing_boundaries(grid)
    elif SETTINGS["case"] == "installed":
        installed_interfaces(grid)
    if inspect is not None:
        inspect({b.name: b.coords for b in grid.blocks})
    return coordinate_digest((b.name, b.coords) for b in grid.blocks)


def coordinate_digest(zones):
    digest = hashlib.sha256()
    for name, x in sorted(zones, key=lambda z: z[0]):
        digest.update((name + str(x.shape)).encode())
        digest.update(np.asarray(x, dtype="<f8").tobytes(order="C"))
    return digest.hexdigest()


def cgns_tags(path, members, write=False):
    """Store SI units and motion groups via the same CGNS C library as cgnsutilities."""
    import ctypes as ct
    from cgnsutilities import libcgns_utils
    lib = ct.CDLL(libcgns_utils.__file__)
    lib.cg_get_error.restype = ct.c_char_p

    def call(fn, *args):
        if fn(*args):
            raise ValueError(lib.cg_get_error().decode())

    f, idx = ct.c_int(), ct.c_int()
    base = ct.create_string_buffer(33)
    call(lib.cg_open, os.fsencode(path), 2 if write else 0, ct.byref(f))
    try:
        call(lib.cg_base_read, f, 1, base, ct.byref(ct.c_int()), ct.byref(ct.c_int()))
        root = b"/" + base.value
        call(lib.cg_gopath, f, root)
        units = (2, 2, 2, 2, 3)  # Kilogram, Meter, Second, Kelvin, Radian
        if write:
            call(lib.cg_dataclass_write, 2)  # Dimensional
            call(lib.cg_units_write, *units)
            for group in sorted(set(members.values())):
                call(lib.cg_family_write, f, 1, ("motion_"+group).encode(), ct.byref(idx))
        else:
            values = [ct.c_int() for _ in units]
            call(lib.cg_dataclass_read, ct.byref(idx))
            call(lib.cg_units_read, *(ct.byref(a) for a in values))
            if idx.value != 2 or tuple(a.value for a in values) != units:
                raise ValueError("CGNS units differ from the script")
        if cylinder_euler():
            cylinder_families(lib, call, ct, f, write)
        elif SETTINGS["case"] == "gust":
            wing_families(lib, call, ct, f, write, root)
        for name, group in members.items():
            call(lib.cg_gopath, f, root + b"/" + name.encode())
            family = ("motion_"+group).encode()
            if write:
                call(lib.cg_famname_write, family)
            else:
                found = ct.create_string_buffer(1024)
                call(lib.cg_famname_read, found)
                if found.value != family:
                    raise ValueError(f"CGNS family mismatch for {name}")
            for axis in b"XYZ":
                coord = root + b"/" + name.encode() + b"/GridCoordinates/Coordinate" + bytes([axis])
                call(lib.cg_gopath, f, coord)
                length = (ct.c_float * 5)(0., 1., 0., 0., 0.)
                if write:
                    call(lib.cg_exponents_write, 3, length)  # RealSingle
                else:
                    call(lib.cg_exponents_info, ct.byref(idx))
                    if idx.value != 3:
                        raise ValueError("Unexpected exponent storage")
                    values = (ct.c_float * 5)()
                    call(lib.cg_exponents_read, values)
                    if list(values) != list(length):
                        raise ValueError("CGNS coordinates must be lengths")
    finally:
        call(lib.cg_close, f)


def cylinder_euler():
    return SETTINGS["backend"] == "mach" and SETTINGS["case"] == "cylinder" and not SETTINGS["overset"]


def write_cgns(path, members, arrays, inspect=None):
    from cgnsutilities.cgnsutilities import Block, Grid
    grid = Grid()
    for name, x in zip(members, arrays):
        grid.addBlock(Block(name, np.asarray(x.shape[:3], dtype=np.int32), x))
    if cylinder_euler():
        cylinder_boundaries(grid, assign=True)
    elif SETTINGS["case"] == "gust":
        wing_boundaries(grid, assign=True)
    elif SETTINGS["case"] == "installed":
        installed_interfaces(grid, assign=True)
    grid.writeToCGNS(str(path))
    cgns_tags(path, members, write=True)
    cgns_tags(path, members)
    digest = cgns_digest(path, inspect)
    if digest != coordinate_digest(zip(members, arrays)):
        raise ValueError("CGNS readback differs from source mesh")
    return digest


# These functions travel with the generated script, including in a MACH image.
def mach_cartesian(ranges):
    from cgnsutilities.cgnsutilities import simpleCart
    lo, hi, nodes = zip(*ranges)
    # At mgcycle=1 simpleCart uses floor(length / dh) + 1 cells.
    dh = [(b-a)/(n-1.5) for a, b, n in ranges]
    grid, _ = simpleCart(list(lo), list(hi), dh, 0., 0, [], 1, None)
    if grid.shape[:3] != nodes:
        raise ValueError("Unexpected simpleCart dimensions")
    return grid


CYLINDER_BCS = [(0, "bcwallinviscid", "body_wall"), (1, "bcfarfield", "farfield"),
                (4, "bcsymmetryplane", "span_low"), (5, "bcsymmetryplane", "span_high")]


def cylinder_families(lib, call, ct, f, write):
    from cgnsutilities.cgnsutilities import BCSTANDARD
    count, index, bc = ct.c_int(), ct.c_int(), ct.c_int()
    found = {}
    for _, kind, name in CYLINDER_BCS:
        if write:
            call(lib.cg_family_write, f, 1, name.encode(), ct.byref(index))
            call(lib.cg_fambc_write, f, 1, index, b"FamilyBC", BCSTANDARD[kind], ct.byref(bc))
    call(lib.cg_nfamilies, f, 1, ct.byref(count))
    for i in range(1, count.value + 1):
        family, label = ct.create_string_buffer(33), ct.create_string_buffer(33)
        call(lib.cg_family_read, f, 1, i, family, ct.byref(index), ct.byref(ct.c_int()))
        if index.value == 1:
            call(lib.cg_fambc_read, f, 1, i, 1, label, ct.byref(bc))
            found[family.value.decode()] = bc.value
    if found != {name: BCSTANDARD[kind] for _, kind, name in CYLINDER_BCS}:
        raise ValueError("Unexpected Euler boundary families")


def cylinder_boundaries(grid, assign=False):
    """One closed O-grid. Only this topology is passed to the Euler example."""
    from cgnsutilities.cgnsutilities import Boco, getPointRange
    if len(grid.blocks) != 1 or grid.blocks[0].name != "cylinder":
        raise ValueError("Expected one cylinder block")
    block = grid.blocks[0]
    ranges = [np.asarray(getPointRange(f, block.dims), dtype=np.int32) for f in range(6)]
    if assign:
        grid.connect(tol=1.e-9)
        for f, _, name in CYLINDER_BCS:
            block.addBoco(Boco(name, "familyspecified", ranges[f], name))
    if len(block.bocos) != 4 or len(block.B2Bs) != 2:
        raise ValueError("Incomplete cylinder boundary coverage")
    for f, _, name in CYLINDER_BCS:
        if not any(b.internalType == "familyspecified" and b.family == name and np.array_equal(b.ptRange, ranges[f])
                   for b in block.bocos):
            raise ValueError("Missing cylinder boundary " + name)
    for f, donor in ((2, 3), (3, 2)):
        if not any(c.donorName == block.name and np.array_equal(c.ptRange, ranges[f])
                   and np.array_equal(c.donorRange, ranges[donor]) and np.array_equal(c.transform, [1,2,3])
                   for c in block.B2Bs):
            raise ValueError("Missing reciprocal cylinder seam")
    if not np.allclose(block.coords[0], block.coords[-1], rtol=0, atol=1.e-9):
        raise ValueError("Cylinder seam coordinates differ")


def prepare_mach(p, blocks, work, info):
    """Use one reference mesh for identical wings and a joint warp for imported patches."""
    info["volume_mesher"] = "pyHyp"
    if any(name == "background" for name, _, _ in blocks):
        info["background_mesher"] = "cgnsutilities.simpleCart"
    if p["case"] == "cylinder" and not p["overset"]:
        info["boundary_profile"] = "cylinder_euler"
        info["connectivity"] = "reciprocal i seam, inviscid wall, farfield, two span symmetry planes"
    if p["case"] not in ("gust", "surface") or not (p["bend"] or p["twist_deg"]):
        return None

    import idwarp
    from mpi4py import MPI
    from cgnsutilities.cgnsutilities import Block, Grid, readGrid
    info["idwarp"] = idwarp.__version__
    info["deformation"] = "IDWarp from k=0 wall displacements"
    zones = [b for b in blocks if b[1] == "flight_0"] if p["case"] == "gust" else blocks
    grid, pts, faces = Grid(), [], []
    offset = 0
    for name, _, ref in zones:
        grid.addBlock(Block(name, np.asarray(ref.shape[:3], dtype=np.int32), ref))
        ni, nj = ref.shape[:2]
        pts.append(ref[:, :, 0].reshape(-1, 3))
        ids = np.arange(ni * nj, dtype=np.int32).reshape(ni, nj) + offset
        faces.append(np.stack([ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]], -1).reshape(-1, 4))
        offset += ni * nj
    source = work / "idwarp_reference.cgns"
    target = work / "idwarp_current.cgns"
    grid.writeToCGNS(str(source))
    warper = idwarp.USMesh(options={"gridFile": str(source), "fileType": "CGNS", "symmetryPlanes": []},
                            comm=MPI.COMM_SELF)
    quads = np.vstack(faces)
    warper.setSurfaceDefinition(np.vstack(pts), quads.ravel(), np.full(len(quads), 4, dtype=np.int32))

    def warp(walls):
        warper.setSurfaceCoordinates(np.vstack([w.reshape(-1, 3) for w in walls]))
        warper.warpMesh()
        warper.writeGrid(str(target))
        warped = {b.name: b.coords.copy() for b in readGrid(str(target)).blocks}
        target.unlink()
        volumes = [warped[name] for name, _, _ in zones]
        for wall, volume in zip(walls, volumes):
            if not np.allclose(volume[:, :, 0], wall, rtol=1e-9, atol=1e-10):
                raise ValueError("IDWarp did not reproduce the prescribed surface coordinates")
        return volumes

    return warp




NOTES = ("Euler cylinder with an inviscid wall, farfield, two symmetry planes and a connected O-grid seam."
         if cylinder_euler() else "Finite span cylinder with open ends. The outer boundary changes with the topology.")


def build(p, work):
    r = p["radius"]
    if r <= 0:
        raise ValueError("radius must be positive")
    t = np.linspace(0, TAU, 81)[:, None]
    z = np.linspace(-r, r, 5)[None, :]
    wall = xyz(r * np.cos(t), r * np.sin(t), z)
    d = r * (1.35 if p["overset"] else 7.)
    collar = extrude(wall, xyz(d * np.cos(t), d * np.sin(t), 0 * z),
                     p, work, "cylinder", "zSymm", d)
    blocks = [("cylinder", "body", collar)]
    if p["overset"]:
        blocks.append(("background", "fixed", background(p, (-8*r, 8*r, 57), (-8*r, 8*r, 57), (-r, r, 5))))
    return blocks


def motion(p, group, ref, phase):
    return ref


def simulate_cylinder(grid_file, output, p):
    """Small serial Euler handoff. The mesh and its BC families were checked before this call."""
    from adflow import ADFLOW
    from baseclasses import AeroProblem
    from mpi4py import MPI
    if p["overset"] or p["case"] != "cylinder" or p["backend"] != "mach":
        raise ValueError("Expected a single body-fitted MACH cylinder")
    diameter = 2.*p["radius"]
    problem = AeroProblem(name="cylinder", mach=0.2, altitude=0., alpha=0.,
                          areaRef=diameter**2, chordRef=diameter, evalFuncs=["cl", "cd"])
    output.mkdir(parents=True)
    options = dict(gridFile=str(grid_file), outputDirectory=str(output),
                   equationType="Euler", liftIndex=2, MGCycle="sg", nCycles=500,
                   L2Convergence=1.e-8, useANKSolver=True, useNKSolver=True,
                   monitorvariables=["resrho", "cl", "cd"],
                   writeSurfaceSolution=True, writeVolumeSolution=True)
    solver = ADFLOW(options=options, comm=MPI.COMM_SELF)
    solver(problem)
    if problem.fatalFail or problem.solveFailed:
        raise RuntimeError("ADflow reported an unsuccessful solve. Inspect the residual history.")
    funcs = {}
    solver.evalFunctions(problem, funcs)
    values = {k: float(funcs["cylinder_" + k]) for k in ("cl", "cd")}
    initial, start, final = map(float, solver.getResNorms())
    if not np.isfinite([initial, start, final, *values.values()]).all():
        raise RuntimeError("Nonfinite residual or coefficient")
    if initial <= 0 or final < 0 or final/initial > options["L2Convergence"]:
        raise RuntimeError("Solver did not meet the requested relative residual. Inspect the run log.")
    summary = dict(equation="Euler", mach=0.2, alpha_deg=0., reference_area_m2=diameter**2,
                   grid_sha256=sha(grid_file), relative_residual=final/initial, **values)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print("ADflow completed", output / "summary.json")



def normal_distance(x):
    """Local wall-normal projection from quad centre to eight-corner cell centre."""
    a = x[:, :, 0]
    n = np.cross(a[1:, 1:]-a[:-1, :-1], a[:-1, 1:]-a[1:, :-1])
    length = np.linalg.norm(n, axis=-1)
    if np.any(length <= 0.):
        raise ValueError("Degenerate first wall face")
    edge = x[:, :, 1]-a
    step = (edge[1:, 1:]+edge[:-1, :-1]+edge[1:, :-1]+edge[:-1, 1:])/8.
    return np.abs(np.einsum("...i,...i->...", step, n))/length


def wall_metrics(x):
    """Compare each first off-wall edge to the local k=0 surface normal."""
    wall = x[:, :, 0]

    def tangent(axis):
        a = np.moveaxis(wall, axis, 0)
        # Closed profiles duplicate their first point at the seam.
        if len(a) > 3 and np.allclose(a[0], a[-1], rtol=1e-10, atol=1e-12):
            t = np.roll(a[:-1], -1, axis=0) - np.roll(a[:-1], 1, axis=0)
            return np.moveaxis(np.concatenate((t, t[:1])), 0, axis)
        t = np.gradient(a, axis=0, edge_order=2 if len(a) > 2 else 1)
        # Strong grading can reverse a one-sided quadratic extrapolation
        # even on a straight line. Use the adjacent edge in that case.
        for end, edge in ((0, a[1] - a[0]), (-1, a[-1] - a[-2])):
            reverse = np.einsum("...i,...i->...", t[end], edge) <= 0
            t[end, reverse] = edge[reverse]
        return np.moveaxis(t, 0, axis)

    normal = np.cross(tangent(0), tangent(1))
    # At a sharp patch corner, two extrapolated tangents can exchange order
    # even if neither flips. Orient against the incident face, independently
    # of the k edge so a genuinely inward march is still reported as such.
    for i, di in ((0, 1), (-1, -1)):
        for j, dj in ((0, 1), (-1, -1)):
            pt = wall[i, j]
            face = np.cross(di*(wall[i+di, j]-pt), dj*(wall[i, j+dj]-pt))
            if np.dot(normal[i, j], face) <= 0:
                normal[i, j] = face
    if np.any(np.linalg.norm(normal, axis=-1) == 0):
        raise ValueError("Degenerate surface normal on k=0")
    edge = x[:, :, 1] - wall
    length = np.linalg.norm(edge, axis=-1)
    cross = np.linalg.norm(np.cross(normal, edge), axis=-1)
    dot = np.einsum("...i,...i->...", normal, edge)
    d = normal_distance(x)
    return dict(first_cell_normal_min_m=float(d.min()), first_cell_normal_max_m=float(d.max()),
                first_layer_min_m=float(length.min()), first_layer_max_m=float(length.max()),
                max_wall_angle_deg=float(np.degrees(np.arctan2(cross, dot)).max()))


class CollapsedEdge(ValueError):
    pass


def quality_metrics(x, wall=False):
    """Block extrema over every hex, including its eight corners and twelve edges."""
    x = np.asarray(x, dtype=float)
    if x.ndim != 4 or x.shape[-1] != 3 or min(x.shape[:3]) < 2 or not np.isfinite(x).all():
        raise ValueError("Expected finite structured volume coordinates")
    edges, lengths, growth = [], [], []
    for i in range(3):
        v = np.diff(x, axis=i)
        d = np.linalg.norm(v, axis=-1)
        if d.min() == 0:
            raise CollapsedEdge(f"Zero length edge along {'ijk'[i]}")
        edges.append(v)
        lengths.append(d)
        line = np.moveaxis(d, i, 0)
        ratio = line[1:] / line[:-1]
        growth.append(max(float(ratio.max()), 1. / float(ratio.min())) if ratio.size else 1.)

    shape = tuple(n-1 for n in x.shape[:3])
    shortest, longest = np.full(shape, np.inf), np.zeros(shape)
    jac, det = 1., np.inf
    for offsets in np.ndindex(2, 2, 2):
        sides = [slice(1, None) if q else slice(None, -1) for q in offsets]
        vectors, scale = [], np.ones(shape)
        for i in range(3):
            idx = tuple(slice(None) if j == i else sides[j] for j in range(3))
            vectors.append(edges[i][idx])
            d = lengths[i][idx]
            scale *= d
            if offsets[i] == 0:  # Visit each edge once for the aspect ratio.
                np.minimum(shortest, d, out=shortest)
                np.maximum(longest, d, out=longest)
        a, b, c = vectors
        signed = np.einsum("...i,...i->...", a, np.cross(b, c))
        det = min(det, float(signed.min()))
        jac = min(jac, float((signed / scale).min()))
    result = dict(min_scaled_jacobian=jac, min_corner_determinant_m3=det,
                  max_edge_aspect_ratio=float((longest / shortest).max()),
                  max_adjacent_spacing_ratio=max(growth))
    if wall:
        result.update(wall_metrics(x), max_layer_growth=growth[2])
    return result


def min_quality(x):
    """Retain the scalar interface for existing replay scripts."""
    try:
        return quality_metrics(x)["min_scaled_jacobian"]
    except CollapsedEdge:
        return 0.


def has_wall(name, case=None):
    # Only the extruded body grids have a known k=0 wall convention.
    if case == "gust":
        return name.startswith("wing_")
    if case == "installed":
        return name not in {"background", "core", "passage"}
    prefix, _, number = name.rpartition("_")
    return name == "cylinder" or (prefix in {"wing", "rotor", "stator", "zone"} and number.isdigit())


def print_quality(frames):
    measures = (
        ("min_scaled_jacobian", min, "Min scaled corner Jacobian"),
        ("min_corner_determinant_m3", min, "Min corner determinant (m^3)"),
        ("max_edge_aspect_ratio", max, "Max cell edge aspect ratio"),
        ("max_adjacent_spacing_ratio", max, "Max adjacent spacing ratio"),
        ("first_layer_min_m", min, "Min first layer edge (m)"),
        ("first_layer_max_m", max, "Max first layer edge (m)"),
        ("max_wall_angle_deg", max, "Max wall normal deviation (deg)"),
        ("max_layer_growth", max, "Max adjacent layer ratio"),
    )
    for key, extreme, label in measures:
        rows = ((q[key], i, name) for i, frame in enumerate(frames)
                for name, q in frame["quality"].items() if key in q)
        row = extreme(rows, key=lambda r: r[0], default=None)
        if row:
            value, i, name = row
            print(f"{label:<33} {value:11.5g}   {name}   frame {i}   phase {frames[i]['phase']:.5g}")


def write_grid(path, blocks):
    with path.open("w", encoding="ascii", newline="\n") as f:
        print(len(blocks), file=f)
        for x in blocks:
            print(*x.shape[:3], file=f)
        for x in blocks:
            flat = x.ravel(order="F")
            for i in range(0, len(flat), 6):
                print(" ".join("%.15e" % v for v in flat[i:i+6]), file=f)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(p, work):
    if p["backend"] not in ("numpy", "pyhyp", "mach") or p["layers"] < 3:
        raise ValueError("Use mach, numpy or pyhyp and at least three layers")
    if p["frames"] < 1 or not 0 <= p["phase"] <= 1:
        raise ValueError("frames must be positive and phase must be in [0,1]")
    info = dict(reference=REFERENCE, mesh_replay="0.3", settings=p, python=platform.python_version(), numpy=np.__version__,
                script_sha256=sha(Path(__file__)), units="m", blocks=[], snapshots=[],
                connectivity="pending hole cutting and donor search" if p["overset"] else "not requested",
                notes=NOTES)
    if p["case"] == "surface":
        info["input_sha256"] = sha(HOME / "surface.xyz")
    if p["case"] == "installed" and p["check_junctions"]:
        from importlib.metadata import version
        try:
            import manifold3d
        except ImportError as exc:
            raise ImportError("Installed fan junction checks need manifold3d. Run "
                              "python -m pip install manifold3d==4.0.0 in the MACH environment.") from exc
        info["manifold3d"] = version("manifold3d")
    if p["backend"] in ("pyhyp", "mach"):
        import pyhyp
        import cgnsutilities
        info["cgnsutilities"] = cgnsutilities.__version__
        info["pyhyp"] = pyhyp.__version__
        info["extension_sha256"] = sha(Path(pyhyp.__file__).with_name("hyp.so")) if Path(pyhyp.__file__).with_name("hyp.so").exists() else None
    if p["backend"] == "mach":
        from mpi4py import MPI
        if MPI.COMM_WORLD.size > 1:
            raise ValueError("Run mesh generation in one process before launching the CFD solver")
    blocks = build(p, work)
    names = set()
    for name, group, ref in blocks:
        if name in names:
            raise ValueError("Repeated block name " + name)
        names.add(name)
        ref.setflags(write=False)
        info["blocks"].append(dict(name=name, group=group, shape=list(ref.shape[:3])))
    if p["case"] == "installed":
        component_parents(p, info["blocks"])
        finish_reuse(info, blocks, work)
    if p["case"] in ("installed", "gust"):
        info["yplus_design"] = yplus_design(p)
    if p["case"] == "gust":
        info["wing_mesh"] = wing_profile(p)
    warp = prepare_mach(p, blocks, work, info) if p["backend"] == "mach" else None
    phases = [p["phase"]] if p["frames"] == 1 else np.linspace(0, 1, p["frames"]).tolist()
    for i, phase in enumerate(phases):
        arrays, quality = [], {}
        deformed = mach_motion(p, blocks, phase, warp) if warp is not None else {}
        for name, group, ref in blocks:
            x = deformed[name] if name in deformed else motion(p, group, ref, phase)
            if x.shape != ref.shape:
                raise ValueError("Motion changed block topology")
            try:
                with np.errstate(over="raise", invalid="raise", divide="raise"):
                    ring = p["backend"] == "mach" and name in {"hub", "duct", "rotor_drum", "stator_drum"}
                    metrics = quality_metrics(x, wall=ring or has_wall(name, p["case"]))
            except (ValueError, FloatingPointError) as exc:
                raise ValueError(f"Frame {i}, {name} at phase {phase:g}, {exc}") from exc
            q = metrics["min_scaled_jacobian"]
            if not q > 0 or not metrics["min_corner_determinant_m3"] > 0:
                raise ValueError(f"Failed corner Jacobian check in {name} at frame {i}, phase {phase:g}, minimum {q}")
            quality[name] = metrics
            arrays.append(x)
        path = work / f"mesh_{i:03}.xyz"
        write_grid(path, arrays)
        worst = min(quality, key=lambda name: quality[name]["min_scaled_jacobian"])
        info["snapshots"].append(dict(phase=phase, file=path.name, sha256=sha(path), quality=quality,
            min_scaled_jacobian=quality[worst]["min_scaled_jacobian"], worst_block=worst))
        frame = info["snapshots"][-1]
        if p["case"] == "gust":
            frame["time_seconds"] = phase * (p["gust_length"] + (p["wings"]-1)*p["spacing"]) / p["speed"]
            if p["backend"] == "numpy":
                frame["wall_topology"] = wing_topology(p, {b[0]: x for b, x in zip(blocks, arrays)})
        if p["backend"] in ("pyhyp", "mach"):
            cgns = path.with_suffix(".cgns")
            frame["cgns"] = cgns.name
            inspect = None
            if p["case"] == "gust":
                def inspect(zones):
                    frame["wall_topology"] = wing_topology(p, zones)
                    if p["equations"] == "rans":
                        frame["wall_resolution"] = wall_distance_summary(p, zones)
            elif p["case"] == "surface" and p["closed"]:
                def inspect(zones):
                    frame["wall_topology"] = surface_topology([x[:, :, 0] for x in zones.values()])
            elif p["case"] == "installed":
                def inspect(zones):
                    shells = installed_shells(p, zones)
                    frame["wall_topology"] = wall_topology(p, zones, shells)
                    if p["check_junctions"]:
                        frame["junctions"] = audit_frame(p, shells, zones, cgns, frame)
                    else:
                        frame["wall_resolution"] = wall_distance_summary(p, zones)
            frame["cgns_coordinates_sha256"] = write_cgns(cgns, {b[0]: b[1] for b in blocks}, arrays, inspect)
    if warp is not None:
        (work / "idwarp_reference.cgns").unlink()
    (work / "manifest.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=HOME / "run")
    ap.add_argument("--check", action="store_true", help="Regenerate and compare to an existing run")
    if SETTINGS["case"] == "installed":
        add_reuse_options(ap)
    if cylinder_euler():
        ap.add_argument("--simulate", action="store_true", help="Check one saved cylinder and run steady Euler with ADflow")
        ap.add_argument("--flow-out", type=Path, default=HOME / "flow", help="New solver output directory")
    args = ap.parse_args()
    simulate = getattr(args, "simulate", False)
    if simulate:
        if SETTINGS["frames"] != 1:
            ap.error("Use one stationary cylinder snapshot for the Euler example")
        if args.flow_out.exists():
            ap.error("Choose a fresh --flow-out directory")
        args.check = True
    out = args.out.resolve()
    if args.check:
        path = out / "manifest.json"
        if not path.is_file():
            ap.error(f"No baseline at {path}. Run without --check first.")
        baseline = json.loads(path.read_text())
    elif out.exists():
        ap.error(f"{out} exists. Use --check or --out NEW_DIRECTORY.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
        work = Path(scratch) / "result"
        work.mkdir()
        prev = Path.cwd()
        try:
            if SETTINGS["case"] == "installed":
                prepare_reuse(args, work)
            os.chdir(work)
            info = generate(SETTINGS, work)
        except (ImportError, ValueError, FileNotFoundError) as exc:
            ap.error(str(exc))
        finally:
            os.chdir(prev)
        if args.check:
            if info != baseline:
                ap.error("Replay differs in settings, environment, source or coordinates")
            for frame in info["snapshots"]:
                if sha(out / frame["file"]) != frame["sha256"]:
                    ap.error("Stored mesh has changed: " + frame["file"])
                if "cgns" in frame:
                    grid = out / frame["cgns"]
                    cgns_tags(grid, {b["name"]: b["group"] for b in info["blocks"]})
                    if cgns_digest(grid) != frame["cgns_coordinates_sha256"]:
                        ap.error("CGNS coordinates changed: " + frame["cgns"])
                if "junctions" in frame:
                    try:
                        verify_junction_files(out, frame["junctions"])
                    except ValueError as exc:
                        ap.error(str(exc))
            print("PASS  Manifest and all mesh fingerprints match")
        else:
            work.rename(out)
            print("Saved", out)
        print(len(info["blocks"]), "blocks |", len(info["snapshots"]), "frames")
        print_quality(info["snapshots"])
        if "wall_resolution" in info["snapshots"][0]:
            worst = max((s["wall_resolution"] for s in info["snapshots"]), key=lambda r: r["overall"]["max_m"])
            print("Largest projected first-cell distance (µm):", round(1.e6*worst["overall"]["max_m"],3), worst["worst"])
            if info["yplus_design"]:
                print(info["yplus_design"]["model"])
                print("Estimated peak y+:", round(worst["overall"]["estimated_max"], 4),
                      "target:", info["yplus_design"]["target"], "exceeds target" if worst["overall"]["above_target"] else "within estimate")
            print("Actual y+ requires active wall faces and a converged viscous solution.")
        if SETTINGS["case"] == "gust":
            topo = info["snapshots"][0]["wall_topology"]
            print(topo["closed_tips"], "closed wing tips per frame | all layers matched | 0 open edges")
        if SETTINGS["case"] == "installed":
            topo = info["snapshots"][0]["wall_topology"]
            print(topo["closed_shells"], "closed shells per CGNS frame | 0 open or nonmanifold edges")
            print("Exact tip edge matches per frame:", topo["exact_tip_edges"])
            print(topo["conforming_end_caps"], "conforming end caps per frame, all layers matched")
            if SETTINGS["check_junctions"]:
                audits = [s["junctions"] for s in info["snapshots"]]
                print("Trimmed wall |", audits[0]["through_passages"], "OGV passages | minimum rotor gap (mm):",
                      round(1.e3*min(a["min_rotor_gap_m"] for a in audits), 5))
                print("Outer-layer centres without a full Cartesian stencil by frame:",
                      [a["cartesian_probe"]["no_complete_cartesian_stencil"] for a in audits])
                print("Preliminary stencil screen only. Solver orphan count unknown.")
            else:
                print("Junction checks disabled. Overlapping bodies have not been trimmed.")
        print(NOTES)
        if SETTINGS["overset"]:
            print("Overlap placement only. Hole cutting and donor connectivity still required.")
        if simulate:
            try:
                simulate_cylinder(out / info["snapshots"][0]["cgns"], args.flow_out.resolve(), SETTINGS)
            except (ImportError, ValueError, RuntimeError) as exc:
                ap.error(str(exc))


if __name__ == "__main__":
    main()
