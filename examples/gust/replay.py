"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": 'gust',
    "backend": 'mach',
    "overset": True,
    "wings": 2,
    "spacing": 0.9,
    "half_span": 0.62,
    "chord": 0.28,
    "gust_length": 1.35,
    "speed": 15.0,
    "heave": 0.11,
    "pitch_deg": 8.0,
    "equations": 'euler',
    "first_spacing": 0.0,
    "growth_limit": 1.2,
    "tip_bulge": 0.2,
    "target_yplus": 0.0,
    "nu": 0.0,
    "u_tau": 0.0,
    "bend": 0.135,
    "twist_deg": 12.0,
    "layers": 9,
    "phase": 0.35,
    "frames": 1,
}
REFERENCE = {'kind': 'video', 'sha256': 'bf8f7f4d619d284178b90b1b2742c2b43f069e56c7c4f1c8566a5718014b47f9', 'observed': 'Two swept wings in tandem. The XD² Lab caption gives 0.9 m separation and a 1-cos gust.', 'assumed': 'Idealized planforms. Prescribed gust speed of 15 m/s, pitch, heave and optional tip bending and twist. No motion tracking.'}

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




NOTES = ("Finite swept wings with conforming caps and a rounded trailing edge. Prescribed motion. "
         "First spacing is a design input. Wall y+ requires a converged viscous solution.")


def wing_profile(p):
    viscous = p["equations"] == "rans"
    if not viscous and p["equations"] != "euler":
        raise ValueError("Use equations=euler or equations=rans for gust")
    h, growth, depth, layers = p["first_spacing"], p["growth_limit"], .29*p["chord"], p["layers"]
    design = yplus_design(p)
    if design and not h:
        h = design["first_spacing_m"]
    if not np.isfinite(h) or h < 0 or (viscous and h == 0):
        raise ValueError("Specify a positive first_spacing in metres for RANS")
    if p["backend"] == "numpy" and (h or viscous):
        raise ValueError("First spacing and RANS require the pyhyp or mach backend")
    if viscous:
        if not np.isfinite(growth) or not 1. < growth <= 1.3:
            raise ValueError("Use a nominal RANS growth_limit in (1, 1.3]")
        # Smallest geometric progression that reaches the requested collar depth.
        layers = max(layers, 1+int(np.ceil(np.log1p(depth*(growth-1.)/h)/np.log(growth))))
    if h*(layers-1) >= depth:
        raise ValueError("first_spacing is too large for the layer count and collar depth")
    return dict(equations=p["equations"], wall="BCWallViscous" if viscous else "BCWallInviscid",
                trailing_edge="rounded", tip="domed H patch" if p["tip_bulge"] else "flat H patch", layers=layers,
                first_spacing_m=(h or depth/(4*layers)) if p["backend"] != "numpy" else None,
                depth_m=depth, contour=96 if viscous else 48, span=48 if viscous else 32,
                thickness_cells=6 if viscous else 4)


def wing_topology(p, zones):
    """One outward closed shell per wing, including both caps and the trailing edge."""
    for i in range(p["wings"]):
        name = f"wing_{i+1}"
        try:
            body, lo, hi = (zones[name+s] for s in ("", "_tip_lo", "_tip_hi"))
        except KeyError as exc:
            raise ValueError(f"{name}: open wing, missing block {exc}") from exc
        if not np.array_equal(body[0], body[-1]):
            raise ValueError(f"{name}: open contour seam")
        check_section_rim(name+"_tip_lo", body[::-1, 0], lo)
        check_section_rim(name+"_tip_hi", body[:, -1], hi)
        shell_mesh(name, [x[:, :, 0] for x in (body, lo, hi)], 0.)
    return dict(closed_shells=p["wings"], closed_tips=2*p["wings"], conforming_end_caps=2*p["wings"],
                open_edges=0, nonmanifold_edges=0, winding_errors=0)


def build(p, work):
    if p["wings"] < 1 or min(p[k] for k in ("spacing", "half_span", "chord", "gust_length", "speed")) <= 0:
        raise ValueError("Wing count, lengths and speed must be positive")
    if not p["overset"]:
        raise ValueError("This preset requires overlap placement")
    profile = wing_profile(p)
    viscous = p["equations"] == "rans"
    a = np.linspace(0, TAU, profile["contour"]+1)[:, None]
    t = np.linspace(-1., 1., profile["span"]+1)[None, :]
    s = .35*t + .65*np.sin(.5*np.pi*t) if viscous else t
    c = p["chord"] * (1 - .42 * s**2)
    sweep = .46 * p["half_span"] * (np.sqrt(.015 + s**2) - np.sqrt(.015))
    skin = xyz(sweep - .5*c*np.cos(a), p["half_span"]*s, .074*c*np.sin(a))
    skin[-1] = skin[0]
    d = profile["depth_m"]
    if viscous:
        cfg = dict(p, layers=profile["layers"], first_spacing=profile["first_spacing_m"])
        grid = march([skin], cfg, work, "wing", d, "yConst", volSmoothIter=0, epsE=.1)[0]
    else:
        cfg = dict(p, first_spacing=profile["first_spacing_m"])
        grid = extrude(skin, xyz(-d*np.cos(a), 0*s, d*np.sin(a)), cfg, work, "wing", "yConst", d)
    # The swept tip meets the trailing edge obliquely. A shallower turn
    # reduces the worst off-normal edge on the deformed wing.
    body, lo, hi = close_section(grid, profile["thickness_cells"]//2, end_slope=.8)
    curve_wingtips(p, lo, hi)
    blocks = [(f"wing_{i+1}", f"flight_{i}", body.copy()) for i in range(p["wings"])]
    for i in range(p["wings"]):
        blocks.extend((f"wing_{i+1}_tip_{side}", f"flight_{i}", cap.copy())
                      for side, cap in (("lo", lo), ("hi", hi)))
    end = (p["wings"] - 1) * p["spacing"]
    span = 1.65 * p["half_span"]
    blocks.append(("background", "fixed", background(p, (-.75, end + 1., 37), (-span, span, 25), (-.65,.65,15))))
    return blocks


def envelope(p, i, phase):
    # A finite 1-cos disturbance. Each follower encounters it spacing / speed later.
    length = p["gust_length"]
    elapsed = phase * (length + (p["wings"]-1) * p["spacing"]) / p["speed"]
    u = (p["speed"] * elapsed - i * p["spacing"]) / length
    return float(.5 - .5*np.cos(TAU * u)) if 0 < u < 1 else 0.


def elastic(p, ref, g):
    s2 = (ref[..., 1] / p["half_span"])**2
    elastic_axis = .46*p["half_span"]*(np.sqrt(.015+s2)-np.sqrt(.015)) - .12*p["chord"]*(1-.42*s2)
    origin = xyz(elastic_axis, 0., 0.)
    x = rotate(ref - origin, np.deg2rad(p["twist_deg"])*g*s2, axis=1) + origin
    x[..., 2] += g * p["bend"] * s2
    return x


def place(p, x, i, g):
    return rotate(x, np.deg2rad(p["pitch_deg"])*g, axis=1) + [i*p["spacing"], 0., p["heave"]*g]


def motion(p, group, ref, phase):
    if group == "fixed":
        return ref
    i = int(group.split("_")[1])
    g = envelope(p, i, phase)
    return place(p, elastic(p, ref, g), i, g)


def mach_motion(p, blocks, phase, warp):
    result = {}
    for i in range(p["wings"]):
        group = [(name, x) for name, tag, x in blocks if tag == f"flight_{i}"]
        g = envelope(p, i, phase)
        refs = [x for _, x in group]
        # One deformation field for the skin and both tip blocks.
        volumes = warp([elastic(p, x[:, :, 0], g) for x in refs]) if g else refs
        for (name, _), volume in zip(group, volumes):
            result[name] = place(p, volume, i, g)
    return result


def shell_mesh(name, patches, tolerance):
    """Triangulate k-min faces. Weld seams only within one physical shell."""
    import numpy as np
    vertices, faces, n = [], [], 0
    for wall in patches:
        ni, nj, _ = wall.shape
        ids = np.arange(n, n+ni*nj).reshape(ni, nj)
        a, b, c, d = (q.ravel() for q in (ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]))
        vertices.append(wall.reshape(-1, 3))
        faces.extend((np.column_stack((a, b, c)), np.column_stack((a, c, d))))
        n += ni*nj
    vertices = np.vstack(vertices)
    if tolerance:
        from scipy.spatial import cKDTree
        pairs = cKDTree(vertices).query_pairs(tolerance, output_type="ndarray")
        parent = np.arange(n)
        np.minimum.at(parent, pairs[:, 1], pairs[:, 0])
        while np.any(parent != parent[parent]):
            parent = parent[parent]
        if np.linalg.norm(vertices-vertices[parent], axis=1).max() > tolerance:
            raise ValueError(f"{name}: ambiguous seam")
        keep, ids = np.unique(parent, return_inverse=True)
        vertices, faces = vertices[keep], ids[np.vstack(faces)]
    else:
        vertices, ids = np.unique(vertices, axis=0, return_inverse=True)
        faces = ids.ravel()[np.vstack(faces)]
    a, b, c = vertices[faces].transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    if np.any(np.linalg.norm(normals, axis=1) <= tolerance**2):
        raise ValueError(f"{name}: degenerate wall triangle")
    # Every undirected edge must occur exactly twice in opposite directions.
    u, v = faces.ravel(), faces[:, [1, 2, 0]].ravel()
    key = np.minimum(u, v)*len(vertices) + np.maximum(u, v)
    edges, counts = np.unique(key, return_counts=True)
    if np.any(counts != 2):
        raise ValueError(f"{name}: {sum(counts == 1)} open and {sum(counts > 2)} nonmanifold wall edges")
    order = np.argsort(key).reshape(-1, 2)
    if np.any(u[order[:, 0]] != v[order[:, 1]]):
        raise ValueError(f"{name}: inconsistent wall winding")
    if name == "surface":
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        graph = coo_matrix((np.ones(len(u)), (u, v)), shape=(len(vertices),)*2)
        if connected_components(graph, directed=False, return_labels=False) != 1:
            raise ValueError("Expected a single connected surface")
    if np.einsum("ij,ij->", a-vertices[0], normals) <= 0:
        raise ValueError(f"{name}: inward wall normals")
    if len(vertices)-len(edges)+len(faces) != (0 if name in ("duct", "rotor_ring") else 2):
        raise ValueError(f"{name}: unexpected shell topology")
    return vertices, faces


def yplus_design(p):
    """Set a nominal first edge. Actual y+ is a solution quantity."""
    target, nu, ut = p["target_yplus"], p["nu"], p["u_tau"]
    if not all(np.isfinite(q) and q >= 0 for q in (target, nu, ut)):
        raise ValueError("Use finite positive y+, nu (m^2/s) and u_tau (m/s)")
    if not target:
        if nu or ut:
            raise ValueError("Supply --y-plus with --nu and --u-tau")
        return None
    if p["case"] == "gust" and (p["equations"] != "rans" or p["backend"] == "numpy"):
        raise ValueError("y+ applies to viscous meshes. Use gust --equations rans with MACH or pyHyp")
    if p.get("first_spacing"):
        raise ValueError("Choose first_spacing or a y+ design target, not both")
    model = "user friction velocity"
    if not nu and not ut and p["case"] == "installed":
        if p["radius"] != .125:
            raise ValueError("The 04F XH1 estimate assumes R=0.125 m. Supply --nu and --u-tau for another radius.")
        # 04F XH1 final slate. Diameter-based turbulent flat-plate proxy, not
        # a local blade, duct, transition or rotating-wall shear prediction.
        nu = 1.46e-5
        cf = .0592*(2.4e6)**(-.2)
        ut = 137.*np.sqrt(.5*cf)
        model = "04F XH1 proxy, Utip=137 m/s, Re_D=2.4e6, flat-plate Cf=0.0592 Re_D^-0.2"
    if min(nu, ut) <= 0:
        raise ValueError("Supply both --nu and --u-tau, or use the installed XH1 example")
    distance = target*nu/ut
    if not np.isfinite(distance) or distance <= 0:
        raise ValueError("Invalid y+ length scale")
    # Leave a margin for the nonuniform march, the cap blend and deformation.
    return dict(model=model, target=target, nu_m2_s=nu, u_tau_m_s=float(ut),
                centre_limit_m=float(distance), first_spacing_m=float(2.*.80*distance))


def wall_distance_summary(p, zones, inside=None):
    """Measure a local projection, before solver wall association and blanking."""
    design = yplus_design(p)
    samples = {}
    for name, x in zones.items():
        if not has_wall(name, p["case"]):
            continue
        d = normal_distance(x)
        keep = ~inside[name][:, :, 0] if inside is not None else np.ones(d.shape, bool)
        if p["case"] == "installed":
            # Buried caps do not face the fluid. Keep all measured raw distances
            # separately in the per-block quality record for diagnostics.
            if name.endswith("_root") or (name.endswith("_tip") and
                    (name.startswith("stator_") or p["rotor_ring"])):
                continue
        if not keep.any():
            continue
        region = name
        row, _, number = name.partition("_")
        section = row in ("rotor", "stator", "wing") and number.isdigit()
        if row in ("rotor", "stator") and number.split("_")[0].isdigit():
            region = row + ("_tip" if name.endswith("_tip") else "_skin")
        samples.setdefault(region, []).append(d[keep])
        if section or name in ("wing", "cowl"):
            # Two faces adjacent to the rounded aftmost contour station.
            band = slice(len(d)//2-1, len(d)//2+1)
            if keep[band].any():
                samples.setdefault(region+"_TE", []).append(d[band][keep[band]])
    def stats(items):
        d = np.concatenate(items)
        out = dict(count=d.size, max_m=float(d.max()), p95_m=float(np.percentile(d, 95)))
        if design:
            y = d*design["u_tau_m_s"]/design["nu_m2_s"]
            out.update(estimated_max=float(y.max()), estimated_p95=float(np.percentile(y, 95)),
                       above_target=int((y>design["target"]).sum()))
        return out
    if not samples:
        raise ValueError("No candidate first wall cells outside the solids")
    regions = {k: stats(items) for k, items in samples.items()}
    pooled = stats([x for k, items in samples.items() if not k.endswith("_TE") for x in items])
    return dict(method="projected first-cell centre, geometric mask" if inside is not None else
                "projected first-cell centre, no inside mask", solver_verified=False,
                worst=max(regions, key=lambda n: regions[n]["max_m"]), overall=pooled, regions=regions)


def curve_wingtips(p, lo, hi):
    """Bow the free tips outward, keeping the full collar interface fixed."""
    import numpy as np

    bulge = p["tip_bulge"]
    # Taller crowns can fold the collar at peak IDWarp deformation.
    if not 0. <= bulge <= .30:
        raise ValueError("tip_bulge must be between 0 and 0.30 of the local section thickness")
    if bulge == 0.:
        return
    for sign, cap in ((-1., lo), (1., hi)):
        # The H patch runs chordwise in i and across the thickness in j.
        # Taper the parabolic crown at both ends of the chord, where the
        # first and last i lines already follow the airfoil contour.
        u = np.linspace(-1., 1., cap.shape[0])[:, None]
        v = np.linspace(-1., 1., cap.shape[1])[None, :]
        thickness = np.linalg.norm(cap[:, 0, 0] - cap[:, -1, 0], axis=-1)
        height = bulge * thickness[:, None] * (1. - u**6) * (1. - v**2)
        # Translate each interior k-line as a whole to retain its spacing.
        cap[1:-1, 1:-1, :, 1] += sign * height[1:-1, 1:-1, None]


def section_cap(loop, r):
    """H patch at each k, with 2*r intervals across the thickness and no poles."""
    m = len(loop)//2
    if len(loop) != 2*m+1 or r < 1 or 2*r+1 >= m or not np.array_equal(loop[0], loop[-1]):
        raise ValueError("Expected a closed contour with equal counts on the two sides")
    a, b = loop[r:m-r+1], loop[-r-1:m+r-1:-1]
    left = loop[np.arange(r, -r-1, -1) % (2*m)]
    right = loop[m-r:m+r+1]
    v = np.linspace(0., 1., 2*r+1)[:, None, None]
    patch = (1.-v)*a[:, None] + v*b[:, None]
    # For wider caps, carry the curvature at the nose and tail into the
    # interior with a cubic blend. Copy all four boundaries exactly.
    if r > 1:
        u = np.linspace(0., 1., len(a))[:, None, None, None]
        patch += (1.-u)**3*(left-patch[0]) + u**3*(right-patch[-1])
    patch[:, 0], patch[:, -1] = a, b
    patch[0], patch[-1] = left, right
    return patch


def close_section(volume, r=1, end_slope=1.):
    """Turn a y-span collar out at both ends, preserving its wall and midspan."""
    x = volume.copy()
    span = x[:, :, 0, 1]
    extent = np.ptp(span)
    if extent <= 0 or not np.allclose(x[0], x[-1], atol=1.e-10*extent, rtol=0.):
        raise ValueError("Open or degenerate section before capping")
    x[-1] = x[0]
    s = 2.*(span-span.min())/extent-1.
    step = np.linalg.norm(np.diff(x[:-1, x.shape[1]//2], axis=1), axis=-1).mean(axis=0)
    # Split the displacement into in-plane and out-of-plane parts at the rim.
    # The seventh power localises the change near each end. The side and end
    # blocks now share the same diagonal interface, from k=0 through kMax.
    w = s**7
    for axis in (0, 2):
        x[..., axis] -= .30*np.abs(w[..., None])*(x[..., axis]-x[:, :, :1, axis])
    # Near the wall use a local bisector at a square rim. Farther away
    # relax towards a common step to prevent corrugations of outer planes.
    radial = np.linalg.norm(x[..., (0, 2)]-x[:, :, :1, (0, 2)], axis=-1)
    mean = .70*np.r_[0., step.cumsum()]
    if mean[-1] <= 0:
        raise ValueError("Collapsed collar before capping")
    blend = np.exp(-4.*mean/mean[-1])
    x[..., 1] += w[..., None]*(mean + blend*(end_slope*radial-mean))
    return x, section_cap(x[::-1, 0], r), section_cap(x[:, -1], r)


def check_section_rim(name, loop, cap):
    """Compare every layer, including the duplicate node on the section seam."""
    import numpy as np
    r = (cap.shape[1]-1)//2
    rim = np.concatenate((cap[:-1, 0], cap[-1, :-1], cap[:0:-1, -1], cap[0, :0:-1]))
    rim = np.roll(rim, r, axis=0)
    if (cap.shape[1] != 2*r+1 or not np.array_equal(rim, loop[:-1])
            or not np.array_equal(loop[0], loop[-1])):
        raise ValueError(f"{name}: tip perimeter does not exactly match the skin at all layers")
    return len(rim)


def wing_families(lib, call, ct, f, write, root):
    """Define and verify the CGNS FamilyBC nodes for the finite wings."""
    from cgnsutilities.cgnsutilities import BCSTANDARD, CGNSUSERDEFINEDTYPE
    wall = {"euler": "bcwallinviscid", "rans": "bcwallviscous"}[SETTINGS["equations"]]
    expected = {f"wing_{i+1}_wall": BCSTANDARD[wall] for i in range(SETTINGS["wings"])}
    expected.update(farfield=BCSTANDARD["bcfarfield"], overset=CGNSUSERDEFINEDTYPE)
    name = ct.create_string_buffer(33)
    index, count, kind = ct.c_int(), ct.c_int(), ct.c_int()
    if write:
        for family, value in expected.items():
            call(lib.cg_family_write, f, 1, family.encode(), ct.byref(index))
            call(lib.cg_fambc_write, f, 1, index, b"FamilyBC", value, ct.byref(count))
        # ADflow reads the user-defined BC name from the family itself.
        call(lib.cg_gopath, f, root + b"/overset")
        call(lib.cg_user_data_write, b"BCOverset")
        return
    call(lib.cg_nfamilies, f, 1, ct.byref(count))
    found = {}
    for i in range(1, count.value+1):
        call(lib.cg_family_read, f, 1, i, name, ct.byref(index), ct.byref(ct.c_int()))
        if index.value == 1:
            family = name.value.decode()
            call(lib.cg_fambc_read, f, 1, i, 1, name, ct.byref(kind))
            found[family] = kind.value
    if found != expected:
        raise ValueError("Unexpected wing boundary families")
    call(lib.cg_gopath, f, root + b"/overset")
    call(lib.cg_nuser_data, ct.byref(count))
    call(lib.cg_user_data_read, 1, name)
    if count.value != 1 or name.value != b"BCOverset":
        raise ValueError("Expected ADflow BCOverset tag on the overset family")


def blade_interfaces(blocks, assign=False):
    """Match a single O-grid and its two conforming end caps, independently of other bodies."""
    from cgnsutilities.cgnsutilities import B2B
    body, lo, hi = blocks
    ni, nj, nk = map(int, body.dims)
    expected = {b.name: [] for b in blocks}
    tol = 1.e-10 * np.ptp(body.coords[:, :, 0], axis=(0, 1)).max()

    def link(src, dst, here, there, transform):
        links = expected[src.name]
        source = np.array([*here, (1, nk)], dtype=np.int32)
        target = np.array([*there, (1, nk)], dtype=np.int32)
        # CGNS stores direction reversals on the donor side.
        for axis, donor in enumerate(transform):
            if source[axis, 0] > source[axis, 1]:
                source[axis] = source[axis, ::-1]
                target[abs(donor)-1] = target[abs(donor)-1, ::-1]
        links.append(B2B(f"interface_{len(links)}", dst.name, source, target,
                         np.array(transform, dtype=np.int32)))

    # Explicit ranges avoid ambiguous automated matches where the periodic
    # seam splits a short leading-edge connector into two one-cell patches.
    for i in (1, ni):
        j = ni+1-i
        link(body, body, [(i, i), (1, nj)], [(j, j), (1, nj)], (1, 2, 3))
    for cap, j, sign in ((lo, 1, -1), (hi, nj, 1)):
        a, b, k = map(int, cap.dims)
        r, m = b//2, ni//2
        if (a, b, k, ni) != (m-2*r+1, 2*r+1, nk, 2*m+1):
            raise ValueError(f"{cap.name}: inconsistent tip interface dimensions")
        v, w = (1, b) if sign == 1 else (b, 1)
        intervals = [
            ((1, 1+r), (1, 1), (r+1, v), (-2*sign, sign, 3)),
            ((1+r, m-r+1), (1, a), (v, v), (1, 2, 3)),
            ((m-r+1, m+r+1), (a, a), (v, w), (2*sign, -sign, 3)),
            ((m+r+1, ni-r), (a, 1), (w, w), (-1, -2, 3)),
            ((ni-r, ni), (1, 1), (w, r+1), (-2*sign, sign, 3)),
        ]
        for ii, ci, cj, transform in intervals:
            here, there = [ii, (j, j)], [ci, cj]
            inverse = [0]*3
            for axis, target in enumerate(transform, 1):
                inverse[abs(target)-1] = axis if target > 0 else -axis
            link(body, cap, here, there, transform)
            link(cap, body, there, here, inverse)

    def patch(b, bounds):
        # CGNS ranges are 1-based, inclusive and sometimes reversed.
        slices = tuple(slice(min(a, z)-1, max(a, z)) for a, z in bounds)
        flips = tuple(slice(None, None, -1 if a > z else 1) for a, z in bounds)
        return b.coords[slices][flips]

    def signature(links):
        return sorted((c.donorName, tuple(c.ptRange.ravel()), tuple(c.donorRange.ravel()), tuple(c.transform))
                      for c in links)

    donors = {b.name: b for b in blocks}
    for block in blocks:
        matched = expected[block.name]
        for link in matched:
            src = patch(block, link.ptRange)
            dst = patch(donors[link.donorName], link.donorRange).transpose(*(abs(link.transform)-1), 3)
            if src.shape != dst.shape or not np.allclose(src, dst, rtol=0., atol=tol):
                raise ValueError(f"{block.name}: seam or tip interface coordinates differ")
        if assign:
            block.B2Bs = matched
        elif signature(block.B2Bs) != signature(matched):
            raise ValueError(f"{block.name}: missing or inconsistent 1-to-1 interface")


def wing_boundaries(grid, assign=False):
    """Assign or verify all finite-wing interfaces, wall, overset and farfield faces."""
    from cgnsutilities.cgnsutilities import Boco, getPointRange
    blocks = {block.name: block for block in grid.blocks}
    wings = [f"wing_{i+1}" for i in range(SETTINGS["wings"])]
    suffixes = ("", "_tip_lo", "_tip_hi")
    parents = {w+s: w for w in wings for s in suffixes}
    if blocks.keys() != parents.keys() | {"background"} or len(blocks) != len(grid.blocks):
        raise ValueError("Unexpected wing block layout")
    for wing in wings:
        blade_interfaces([blocks[wing+s] for s in suffixes], assign)
    if blocks["background"].B2Bs:
        raise ValueError("Unexpected background 1-to-1 interface")
    for name, block in blocks.items():
        faces = ("farfield",)*6 if name == "background" else (parents[name]+"_wall", "overset")
        for face, family in enumerate(faces):
            points = np.asarray(getPointRange(face, block.dims), dtype=np.int32)
            if assign:
                block.addBoco(Boco(f"face_{face}", "familyspecified", points, family))
            if not any(b.internalType == "familyspecified" and b.family == family
                       and np.array_equal(b.ptRange, points) for b in block.bocos):
                raise ValueError(f"{name}: missing {family} BC on face {face}")
        if len(block.bocos) != len(faces):
            raise ValueError(f"{name}: unexpected boundary coverage")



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
