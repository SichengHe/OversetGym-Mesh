"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": 'installed',
    "backend": 'mach',
    "overset": True,
    "radius": 0.125,
    "blades": 45,
    "vanes": 28,
    "layers": 12,
    "rotor_stagger_deg": -23.0,
    "ogv_stagger_deg": 29.0,
    "rotor_pitch_ratio": 1.08,
    "rotor_ring": True,
    "tail_length": 1.74,
    "tail_exit_radius": 0.16,
    "streamlined": True,
    "target_yplus": 0.0,
    "nu": 0.0,
    "u_tau": 0.0,
    "growth_limit": 1.2,
    "tip_gap": 0.028,
    "far_radii": 8.0,
    "phase": 0.0,
    "frames": 5,
    "check_junctions": True,
}
REFERENCE = {'kind': 'video', 'sha256': 'a53e823a65e7cb56647989cf8fef87355db99ab5727e58fbca47d0b659a2610d', 'observed': '04F video. 45 blades, 28 vanes, rotating spinner and rotor drum, fixed guide vanes. XH1 final frame gives 10478 rpm and a tip speed of 137 m/s.', 'assumed': 'Illustrative banded fan with the 04F blade counts and assumed R=125 mm. Both ends of the centrebody are prescribed smooth fairings. Fig. 12C informs the tail length only. No outlet, cooling bore or flow solution. Projected chord angle of 1.08 blade pitches is a comparison input, not a patent dimension.', 'patent': 'https://patents.google.com/patent/US12291977B2/en'}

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


def _march_uncached(patches, p, directory, label, distance, edge=None, **overrides):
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




NOTES = ("Illustrative fan in a wing segment. Radius in metres, gap and far extent in radii. "
         "Spinner, rotor drum, blades and optional tension ring turn. The OGVs connect to the casing. "
         "Symmetric sections. Illustrative stagger from +x, positive towards rotation. "
         "A positive rotor_pitch_ratio prescribes a projected chord angle as a fraction of blade pitch. "
         "Rotor gap measures clearance to the outer housing at sampled phases. "
         "The optional streamlined ends are prescribed fairings with no cooling bore. "
         "Wall closure alone does not validate flow-solver connectivity.")


def disk_surfaces(loop):
    """Quarter annuli around a square core, with the exact input rim and no pole."""
    n = (len(loop)-1)//4
    if n < 2 or len(loop) != 4*n+1 or not np.allclose(loop[0], loop[-1]):
        raise ValueError("Disk rim must have four equal arcs")
    mid = np.mean(loop[:-1], axis=0)
    corners = mid + .54*(loop[::n]-mid)
    u = np.linspace(0., 1., n+1)[:, None]
    v = np.linspace(0., 1., max(4, n//2)+1)[:, None]
    base = corners[0] + u*(corners[1]-corners[0])
    patches = [base[:, None] + u*(corners[3]-corners[0])]
    for seg in range(4):
        rim = loop[seg*n:(seg+1)*n+1]
        edge = corners[seg]*(1-u)+corners[seg+1]*u
        patches.append(rim[:, None]*(1-v)+edge[:, None]*v)
    return patches


def fairing_patches(name, length):
    """Revolve a smooth meridian, stopping at a finite ring before the axis.

    In local normalized axial and radial coordinates s and h, the contour
    satisfies s² + h² + a s² h² = 1. The end patches use the inverse s(h),
    so the wall continues smoothly all the way across the shaft.
    """
    nose = name == "hub"
    x0, dx, r0, a = (-.308, -.482, .464, 0.) if nose else (.32, length, .47, 3.)
    def other(t):
        return np.sqrt((1.-t*t)/(1.+a*t*t))

    # Cluster towards the join. No row of circumferential nodes collapses.
    u = np.linspace(0., 1., 25 if nose else 49)[None, :]
    theta = np.arcsin(other(.32 if nose else .08)) * (u+.25*u*(1.-u))
    s = np.sin(theta[:, ::-1] if nose else theta)
    phi = np.linspace(0., TAU, 81)[:, None]
    r = r0*other(s)
    body = xyz(x0+dx*s, r*np.cos(phi), r*np.sin(phi))
    body[-1] = body[0]
    loop = body[::-1, 0] if nose else body[:, -1]
    caps = disk_surfaces(loop)
    for patch in caps:
        patch[..., 0] = x0 + dx*other(np.linalg.norm(patch[..., 1:], axis=-1)/r0)
    # Preserve the input rim down to the last bit, including sector corners.
    for i, patch in enumerate(caps[1:]):
        n = len(patch)-1
        patch[:, 0] = loop[i*n:(i+1)*n+1]
    return [body, *caps]


def build(p, work):
    if p["backend"] != "mach" or not p["overset"]:
        raise ValueError("Use --backend mach for the installed fan")
    if (min(p["blades"], p["vanes"]) < 1 or not p["radius"] > 0
            or not .01 < p["tip_gap"] < .05 or not p["far_radii"] > 5):
        raise ValueError("Use positive counts and radius, 0.01 < tip_gap < 0.05 and far_radii > 5")
    if not all(-90. < p[key] < 90. for key in ("rotor_stagger_deg", "ogv_stagger_deg")):
        raise ValueError("Stagger must lie strictly between -90 and 90 degrees from the axis")
    ratio = p["rotor_pitch_ratio"]
    if not 0. <= ratio < p["blades"]/2 or (ratio and p["rotor_stagger_deg"] == 0.):
        raise ValueError("Projected pitch ratio needs an angle in [0, 180) degrees and nonzero stagger for handedness")
    if not .25 <= p["tail_length"] < 3.6 or not .02 < p["tail_exit_radius"] < .47:
        raise ValueError("Check tail length and outlet radius in rotor radii")
    if p["streamlined"] and p["tail_exit_radius"] != .16:
        raise ValueError("A streamlined tail closes on the axis. Omit the tail_exit_radius override.")
    blocks = []
    design = yplus_design(p)

    def settings(depth, layers, reduction):
        if not design:
            return dict(p, layers=layers)
        # All local marches run in rotor radii, including the disk patches.
        h = reduction*min(design["first_spacing_m"]/p["radius"], depth/(4*layers))
        ratio = p["growth_limit"]
        if not 1. < ratio <= 1.3:
            raise ValueError("Use a nominal growth_limit in (1, 1.3]")
        levels = max(layers, 1+int(np.ceil(np.log1p(depth*(ratio-1.)/h)/np.log(ratio))))
        return dict(p, layers=levels, first_spacing=h)
    # Construct the surfaces in rotor radii. Apply one common scale on export.
    def grow(patches, name, depth, layers, edge=None):
        # pyHyp can redistribute the requested spacing. Correct only the
        # affected patch family, before instancing and post-motion checks.
        reduction = 1.
        for _ in range(4):
            cfg = settings(depth, layers, reduction)
            grids = march(patches, cfg, work, name, depth, edge)
            if not design:
                return grids
            peak = max(normal_distance(x).max() for x in grids)*p["radius"]
            if peak <= design["centre_limit_m"]:
                return grids
            reduction *= float(.9*design["centre_limit_m"]/peak)
        raise ValueError(f"{name}: measured first-cell spacing still above the design limit after refinement")

    def wall(name, patch, depth, edge=None, layers=7, group="fixed"):
        grid = grow([patch], name, depth, layers, edge)[0]
        blocks.append((name, group, grid))

    a = np.linspace(0., TAU, 25)[:, None]
    span = np.linspace(0., 1., 9)[None, :]
    chord = .145*(1-.24*span)
    # Both roots penetrate the drums. A banded rotor carries its clearance
    # on the outside of the rotating ring, with the blade ends buried.
    # US12291977B2 Fig. 11D shows the fixed vanes meeting the stator housing.
    for row, count, station, stagger, tip in [
            ("rotor", p["blades"], -.155, p["rotor_stagger_deg"], 1.),
            ("stator", p["vanes"], .155, p["ogv_stagger_deg"], 1.+p["tip_gap"]+.012)]:
        radius = .459+(tip-.459)*span
        local_chord = chord
        tilt = 0.
        if row == "rotor" and ratio:
            # Keep the baseline axial chord. In the shaft view the two
            # chord ends subtend exactly 2*atan(|t|/(2*r)) at each station.
            # The patent describes overlap but specifies no design ratio.
            axial = chord*np.cos(np.deg2rad(stagger))
            tangent = np.sign(stagger)*2.*radius*np.tan(np.pi*ratio/count)
            local_chord = np.hypot(axial, tangent)
            tilt = np.arctan2(tangent, axial)
            stagger = 0.  # the complete twist is applied before marching
        skin = xyz(-.5*local_chord*np.cos(a), radius, .066*local_chord*np.sin(a))
        if row == "rotor" and ratio:
            skin = rotate(skin, -tilt, axis=1)
        blade = grow([skin], "blade", .009, p["layers"], "yConst")[0]
        ends = zip(("", "_root", "_tip"), close_section(blade))
        # At azimuth zero, spin is +z. Right-handed rotation about +y sends +x towards -z.
        templates = [(suffix, rotate(grid, -np.deg2rad(stagger), axis=1) + [station, 0., 0.])
                     for suffix, grid in ends]
        for j in range(count):
            for suffix, template in templates:
                blocks.append((f"{row}_{j+1:02d}{suffix}", row, rotate(template, TAU*j/count)))

    phi = np.linspace(0., TAU, 81)[:, None]
    c, s = np.cos(phi), np.sin(phi)
    u = np.linspace(0., 1., 17)[None, :]
    def annulus(name, x, r, group="fixed", edge=None, front=None, back=None):
        wall(name, xyz(x, r*c, r*s), .042, edge, 7, group)
        body = blocks[-1][2]
        for label, loop in [(front, body[::-1, 0, 0]), (back, body[:, -1, 0])]:
            if label:
                cap = name+"_"+label
                distance = min(.008, .22*np.linalg.norm(loop[0, 1:]))
                volumes = grow(disk_surfaces(loop), cap, distance, 5)
                blocks.extend((f"{cap}_{idx}", group, v) for idx, v in enumerate(volumes))
    def fairing(name, group, label):
        # Let pyHyp march the five cap patches and the skin together.
        surfaces = fairing_patches(name, p["tail_length"])
        skin, *caps = grow(surfaces, name, .042, 9)
        blocks.append((name, group, skin))
        blocks.extend((f"{name}_{label}_{i}", group, cap) for i, cap in enumerate(caps))
        if name == "hub":
            base = grow(disk_surfaces(skin[:, -1, 0]), "hub_base", .008, 5)
            blocks.extend((f"hub_base_{i}", group, cap) for i, cap in enumerate(base))

    # Separate closed moving and fixed bodies. Recess the ends of the fixed
    # bodies under the drum so its azimuthal node spacing cannot expose a crack.
    if p["streamlined"]:
        fairing("hub", "rotor", "nose")
    else:
        annulus("hub", -.308-.482*np.cos(np.pi*u/2), .045+.419*np.sin(np.pi*u/2),
                group="rotor", front="nose", back="base")
    annulus("rotor_drum", -.32+.32*u, .47, "rotor", "xConst", "front", "back")
    annulus("stator_drum", -.012+.332*u, .47-.006*(1-u)**8, "stator", "xConst", "front")
    if p["streamlined"]:
        fairing("tail", "fixed", "end")
    else:
        # Fig. 12C exterior. Hermite taper ending in a short cylindrical exit.
        v = np.linspace(0., 1., 33)[None, :]
        q = np.minimum(v/.84, 1.)
        tail_r = .47-(.47-p["tail_exit_radius"])*q**2*(3.-2.*q)
        annulus("tail", .32+p["tail_length"]*v, tail_r, back="end")

    if p["rotor_ring"]:
        # A smooth external envelope for the tension ring in Figs. 9A–B.
        # The internal slots, bearings and exact clearance are unresolved.
        t = np.linspace(0., TAU, 49)[None, :]
        ring_r = 1.+.012*np.sin(t)
        wall("rotor_ring", xyz(-.155-.089*np.cos(t), ring_r*c, ring_r*s),
             .005, layers=8, group="rotor")

    # A toroidal surface closes the lips around a circular throat. The casing
    # broadens to a rounded rectangle at the inlet and outlet and meets the plates.
    t = np.linspace(0., TAU, 65)[None, :]
    q = (np.cos(t)**4 + np.sin(t)**4)**.25
    x, z = -.85*np.cos(t)/q, np.sin(t)/q
    lip = (x/.85)**4
    outer = .5*(1+z)
    radius = 1.30*outer + (1+p["tip_gap"]+.095*lip)*(1-outer)
    # Preserve overlap at all four duct / plate / lifting-surface corners.
    # A rounder outside contour leaves a tunnel at each triple junction.
    rect = (c**24+s**24)**(-1/24)
    r = radius*(1+(rect-1)*(outer+lip*(1-outer)))
    wall("duct", xyz(x, r*c, r*s), .037, layers=8)

    # Upper cowl and lower lifting surface have different chords and cambers.
    t = np.linspace(0., TAU, 81)[:, None]
    # Smooth clustering near the nose and tail improves the cap corners.
    t = t - .175*np.sin(2*t)/np.sqrt(1+16*np.sin(2*t)**2)
    f = .5*(1-np.cos(t))
    y = np.linspace(-1.29, 1.29, 33)[None, :]
    thick = np.sin(t)*(1+.43*np.cos(t))
    wall("cowl", xyz(-1.39+3.34*f, y, 1.32-.36*f**2+.10*np.sin(np.pi*f)+.158*thick),
         .065, "yConst", 9)
    wall("wing", xyz(-1.26+4.30*f, y, -1.32+.58*f**2-.14*np.sin(np.pi*f)+.17*thick),
         .075, "yConst", 9)
    for idx in range(len(blocks)-2, len(blocks)):
        name, group, volume = blocks[idx]
        body, lo, hi = close_section(volume)
        blocks[idx] = (name, group, body)
        blocks.extend([(name+"_port", group, hi), (name+"_starboard", group, lo)])

    # A plate has two broad wall patches and a perimeter connecting the same nodes.
    a, b = np.linspace(-1., 1., 49)[:, None], np.linspace(-1., 1., 29)[None, :]
    px = .65+2.95*a*np.sqrt(1-.065*b*b)
    pz = (1.83-.22*a-.65*np.maximum(0., a)**2)*b*np.sqrt(1-.34*a*a)-.36*((a+1)/2)**2
    patch = xyz(px, 0., pz)
    loop = np.concatenate([patch[:-1, 0], patch[-1, :-1], patch[:0:-1, -1],
                           patch[0, :0:-1], patch[:1, 0]])
    for side, sign in [("port", 1), ("starboard", -1)]:
        for face, k, orient in [("inner", 1.27, sign), ("outer", 1.35, -sign)]:
            wall(side+"_"+face, patch[::orient]+[0., sign*k, 0.], .062)
        rim = loop[:, None, :] + xyz(0., sign*1.31+np.linspace(.04, -.04, 5), 0.)
        wall(side+"_rim", rim, .044, "yConst")

    far = p["far_radii"]
    for label, extent in [
        ("passage", ((-1.25, 1.25, 33), (-1.37, 1.37, 39), (-1.37, 1.37, 39))),
        ("core", ((-2.8, 4.1, 43), (-2., 2., 29), (-2.3, 2.3, 33))),
        ("background", ((-far, far, 31), (-far, far, 27), (-far, far, 27)))]:
        blocks.append((label, "fixed", background(p, *extent)))
    return [(name, group, x*p["radius"]) for name, group, x in blocks]


def motion(p, group, ref, phase):
    return rotate(ref, TAU*phase) if group == "rotor" else ref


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


# Cache only reference volumes from pyHyp. Rebuild the assembly and all audits.
_reuse = None


def add_reuse_options(ap):
    ap.add_argument("--reuse", type=Path, metavar="RUN", help="Read matching pyHyp templates from a previous run")
    ap.add_argument("--remesh", action="append", default=[], metavar="LABEL",
                    help="Force a pyHyp family to regenerate with --reuse (repeatable, e.g. tail)")


def _march_environment():
    import inspect
    import cgnsutilities
    import pyhyp

    def package(module):
        root = Path(module.__file__).parent
        files = {f.name: sha(f) for f in root.iterdir() if f.suffix in (".py", ".so", ".dylib", ".pyd")}
        return dict(version=module.__version__, files=files)

    return dict(revision=1, marcher=hashlib.sha256(inspect.getsource(_march_uncached).encode()).hexdigest(),
                python=platform.python_version(), numpy=np.__version__, system=platform.system(),
                machine=platform.machine(), pyhyp=package(pyhyp), cgnsutilities=package(cgnsutilities),
                petsc_options=hashlib.sha256(os.environ.get("PETSC_OPTIONS", "").encode()).hexdigest())


def _verified_template(root, key, record):
    import re
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid pyHyp template fingerprint")
    path = root / "march_cache" / (key + ".npz")
    if not path.is_file() or sha(path) != record["sha256"]:
        raise ValueError(f"Missing or changed pyHyp template for {record['label']}")
    return path


def prepare_reuse(args, work):
    global _reuse
    _reuse = None
    if args.check and args.reuse:
        raise ValueError("--check regenerates independently. Use --reuse only for a new run.")
    if args.remesh and not args.reuse:
        raise ValueError("--remesh requires --reuse RUN")
    source = args.out if args.check else args.reuse
    previous = {}
    if source:
        source = source.resolve()
        if work.resolve().is_relative_to(source):
            raise ValueError("Choose a separate output directory outside the previous run")
        previous = json.loads((source / "manifest.json").read_text())
        if (previous.get("settings", {}).get("case") != "installed"
                or not previous.get("march_cache") or not previous.get("reference_sha256")):
            raise ValueError("Expected an installed run with a pyHyp cache and reference block fingerprints")
        if args.check:
            # Validate the stored files but never feed them into a verification run.
            for key, record in previous["march_cache"].items():
                _verified_template(source, key, record)
            previous = {}
    cache = work / "march_cache"
    cache.mkdir()
    _reuse = dict(cache=cache, source=source, previous=previous, force=set(args.remesh),
                  environment=_march_environment(), records={}, reused=[], remeshed=[])


def march(patches, p, directory, label, distance, edge=None, **overrides):
    state = _reuse
    if state is None:  # Standalone calls to build() outside the replay CLI.
        return _march_uncached(patches, p, directory, label, distance, edge, **overrides)
    # Only settings read by _march_uncached affect this operation. In particular,
    # copies, stagger, physical scaling and motion are applied after pyHyp.
    request = dict(environment=state["environment"], label=label, distance=distance, edge=edge,
                   settings={k: p.get(k) for k in ("case", "backend", "layers", "overset", "first_spacing")},
                   overrides=overrides, patches=[(a.shape, a.dtype.str, hashlib.sha256(a.tobytes()).hexdigest())
                                                 for a in patches])
    key = hashlib.sha256(json.dumps(request, sort_keys=True, allow_nan=False).encode()).hexdigest()
    path = state["cache"] / (key + ".npz")
    record = state["previous"].get("march_cache", {}).get(key)
    if record and label not in state["force"]:
        import shutil
        source = _verified_template(state["source"], key, record)
        shutil.copyfile(source, path)
        with np.load(path, allow_pickle=False) as saved:
            if saved["request"].item() != key or len(saved.files) != len(patches)+1:
                raise ValueError(f"Mismatched pyHyp template for {label}")
            grids = [saved[f"arr_{i}"] for i in range(len(patches))]
        state["reused"].append(label)
    else:
        grids = _march_uncached(patches, p, directory, label, distance, edge, **overrides)
        np.savez_compressed(path, *grids, request=key)
        state["remeshed"].append(label)
    layers = overrides.get("N", p["layers"])
    if len(grids) != len(patches) or any(
            x.shape != a.shape[:2]+(layers, 3) or x.dtype != np.float64 or not np.isfinite(x).all()
            for a, x in zip(patches, grids)):
        raise ValueError(f"Invalid pyHyp template dimensions or coordinates for {label}")
    state["records"][key] = dict(label=label, sha256=sha(path))
    return grids


def finish_reuse(info, blocks, work):
    global _reuse
    state, _reuse = _reuse, None
    if state is None:
        return
    unknown = state["force"].difference(state["remeshed"])
    if unknown:
        raise ValueError("Unknown --remesh label(s): " + ", ".join(sorted(unknown)))
    info["march_cache"] = state["records"]
    current = {name: coordinate_digest([(name, x)]) for name, _, x in blocks}
    info["reference_sha256"] = current
    if not state["previous"]:
        return
    # History belongs outside the reproducible manifest. New runs stand alone.
    old = state["previous"]["reference_sha256"]
    shared = old.keys() & current.keys()
    changed = sorted(n for n in shared if old[n] != current[n])
    report = dict(reused=state["reused"], remeshed=state["remeshed"],
                  unchanged_blocks=sorted(shared.difference(changed)), changed_blocks=changed,
                  added_blocks=sorted(current.keys()-old.keys()), removed_blocks=sorted(old.keys()-current.keys()))
    (work / "reuse.json").write_text(json.dumps(report, indent=2) + "\n")
    print(len(report["reused"]), "pyHyp calls reused |", len(report["remeshed"]), "remeshed |",
          len(report["unchanged_blocks"]), "reference blocks bitwise unchanged. See reuse.json.")


BOXES = {"core", "passage", "background"}


def component_parents(cfg, blocks):
    """Check the block layout and link each end patch to its physical component."""
    names = BOXES | {"hub", "tail", "duct", "wing", "cowl"}
    names.update(f"{side}_{face}" for side in ("port", "starboard") for face in ("rim", "inner", "outer"))
    groups = dict.fromkeys(names, "fixed")
    groups["hub"] = "rotor"
    if cfg["rotor_ring"]:
        groups["rotor_ring"] = "rotor"
    caps = {f"{body}_{side}": body for body in ("wing", "cowl") for side in ("port", "starboard")}
    for row, count in [("rotor", cfg["blades"]), ("stator", cfg["vanes"])]:
        groups[f"{row}_drum"] = row
        for i in range(count):
            blade = f"{row}_{i+1:02d}"
            groups[blade] = row
            caps.update({f"{blade}_{end}": blade for end in ("root", "tip")})
    for body, ends in [("hub", ("nose", "base")), ("rotor_drum", ("front", "back")),
                       ("stator_drum", ("front",)), ("tail", ("end",))]:
        caps.update({f"{body}_{end}_{i}": body for end in ends for i in range(5)})
    groups.update({name: groups[body] for name, body in caps.items()})
    if len(blocks) != len(groups) or {b["name"]: b["group"] for b in blocks} != groups:
        raise ValueError("Installed component names or motion groups differ from the expected layout")
    return {name: caps.get(name, name) for name in groups}


def installed_shells(p, zones):
    """Separate moving and fixed bodies, even if their coordinates coincide."""
    pieces = {}
    for name, grid in zones.items():
        if name in BOXES:
            continue
        part, *rest = name.split("_")
        if part in {"rotor", "stator"}:
            part += "_" + rest[0]
        if part == "tail":  # Fixed tail and stator share a single rim.
            part = "stator_drum"
        pieces.setdefault(part, []).append(grid[:, :, 0])
    expected = {"hub", "rotor_drum", "stator_drum", "duct", "wing", "cowl", "port", "starboard"}
    if p["rotor_ring"]:
        expected.add("rotor_ring")
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        expected.update(f"{row}_{i+1:02d}" for i in range(count))
    if pieces.keys() != expected:
        raise ValueError(f"Missing or unexpected shells: {sorted(expected ^ pieces.keys())}")
    return {name: shell_mesh(name, patches, 1.e-9*p["radius"]) for name, patches in pieces.items()}


def installed_sections(p):
    for name in ("wing", "cowl"):
        yield name, name+"_starboard", name+"_port"
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        for i in range(count):
            name = f"{row}_{i+1:02d}"
            yield name, name+"_root", name+"_tip"


def _fairing_pairs(zones):
    """Each physical seam once, in 1-based CGNS ranges with k unchanged."""
    import numpy as np

    def face(i, j):
        return np.array([i, j, (1, nk)], dtype=np.int32)

    for body, cap, front in (("hub", "hub_nose", True), ("tail", "tail_end", False)):
        ni, nj, nk, _ = zones[body].shape
        n = (ni-1)//4
        core = cap+"_0"
        arcs = [f"{cap}_{i+1}" for i in range(4)]
        depth = zones[arcs[0]].shape[1]
        if (n < 2 or ni != 4*n+1 or min(nj, nk, depth) < 2
                or zones[core].shape != (n+1, n+1, nk, 3)
                or any(zones[a].shape != (n+1, depth, nk, 3) for a in arcs)):
            raise ValueError(f"{cap}: inconsistent disk or fairing dimensions")
        lo, hi = (1, 1), (n+1, n+1)
        along, reverse = (1, n+1), (n+1, 1)
        identity = (1, 2, 3)
        # The body has a duplicate i seam. The nose starts at body iMax
        # and runs backwards at jMin, the tail runs forwards at jMax.
        yield body, body, face(lo, (1, nj)), face((ni, ni), (1, nj)), identity
        ends = ((along, lo, identity), (hi, along, (2, -1, 3)),
                (reverse, hi, (-1, -2, 3)), (lo, reverse, (-2, 1, 3)))
        for s, arc in enumerate(arcs):
            start = ni-(s+1)*n if front else 1+s*n
            rim = face((start, start+n), lo if front else (nj, nj))
            yield body, arc, rim, face(reverse if front else along, lo), (-1, -2, 3) if front else identity
            yield arc, arcs[(s+1)%4], face(hi, (1, depth)), face(lo, (1, depth)), identity
            i, j, transform = ends[s]
            yield arc, core, face(along, (depth, depth)), face(i, j), transform


def _checked_fairing_pairs(zones):
    """Require exact agreement through the last extrusion layer on both fairings."""
    import numpy as np

    def patch(name, bounds):
        slices = tuple(slice(min(a, b)-1, max(a, b)) for a, b in bounds)
        flips = tuple(slice(None, None, -1 if a > b else 1) for a, b in bounds)
        return zones[name][slices][flips]

    for src, dst, here, there, transform in _fairing_pairs(zones):
        axes = [abs(t)-1 for t in transform]
        if not np.array_equal(patch(src, here), patch(dst, there).transpose(*axes, 3)):
            raise ValueError(f"{src} / {dst}: fairing seam differs across extrusion layers")
        yield src, dst, here, there, transform


def check_fairing_seams(p, zones):
    return sum(1 for _ in _checked_fairing_pairs(zones)) if p.get("streamlined") else 0


def _fairing_interfaces(blocks, assign):
    """Write or verify both directions of each fairing connection."""
    import numpy as np
    from cgnsutilities.cgnsutilities import B2B
    zones = {name: b.coords for name, b in blocks.items()}
    expected = {}

    def link(src, dst, here, there, transform):
        links = expected.setdefault(src, [])
        links.append(B2B(f"interface_{len(links)}", dst, here, there, np.array(transform, dtype=np.int32)))

    for src, dst, here, there, transform in _checked_fairing_pairs(zones):
        link(src, dst, here, there, transform)
        # Keep the source range increasing in both directions. On the
        # reciprocal link a reversed index now belongs to the other donor.
        inverse = [0]*3
        donor = here.copy()
        for axis, t in enumerate(transform):
            j = abs(t)-1
            inverse[j] = axis+1 if t > 0 else -(axis+1)
            if there[j, 0] > there[j, 1]:
                donor[axis] = here[axis, ::-1]
        link(dst, src, np.sort(there, axis=1), donor, inverse)

    def signature(links):
        return sorted((c.donorName, tuple(c.ptRange.ravel()), tuple(c.donorRange.ravel()), tuple(c.transform))
                      for c in links)

    for name, links in expected.items():
        if assign:
            blocks[name].B2Bs = links
        elif signature(blocks[name].B2Bs) != signature(links):
            raise ValueError(f"{name}: missing or inconsistent fairing 1-to-1 interface")


def installed_interfaces(grid, assign=False):
    blocks = {b.name: b for b in grid.blocks}
    for group in installed_sections(SETTINGS):
        blade_interfaces([blocks[name] for name in group], assign)
    if SETTINGS.get("streamlined"):
        _fairing_interfaces(blocks, assign)


def wall_topology(p, zones, shells=None):
    """Check the actual CGNS surfaces, including the swept blade clearances."""
    import numpy as np
    if shells is None:
        shells = installed_shells(p, zones)
    fairing_seams = check_fairing_seams(p, zones)
    def radial(x):
        return np.linalg.norm(x[..., 1:], axis=-1)

    # A polygonal ring's chord lies inside the nodal radius. Use the inscribed
    # radius as a conservative lower bound, including between rotor samples.
    def inner_bound(name):
        wall = zones[name][:, :, 0]
        return radial(wall).min() * np.cos(np.pi/(len(wall)-1))

    clearance = embed = float("inf")
    if p["rotor_ring"]:
        clearance = inner_bound("duct") - radial(shells["rotor_ring"][0]).max()
    tip_edges = {"rotor": 0, "stator": 0}
    rotor_stagger, chord_angles = [], []
    interfaces = 0
    for name, lo, hi in installed_sections(p):
        x = zones[name]
        check_section_rim(lo, x[::-1, 0], zones[lo])
        n = check_section_rim(hi, x[:, -1], zones[hi])
        interfaces += 2
        if name.startswith(("rotor_", "stator_")):
            tip_edges[name.split("_")[0]] += n
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        drum = row+"_drum"
        azimuths = []
        low, high = zones[drum][:, :, 0, 0].min(), zones[drum][:, :, 0, 0].max()
        for i in range(count):
            blade = f"{row}_{i+1:02d}"
            root = zones[blade+"_root"][:, :, 0]
            if not low < root[..., 0].min() < root[..., 0].max() < high:
                raise ValueError(f"{blade}: root outside drum")
            embed = min(embed, inner_bound(drum) - radial(root).max())
            if row == "rotor":
                clearance = min(clearance, inner_bound("duct") - radial(shells[blade][0]).max())
            # Measure the chord in the local axial/tangential plane at every span station.
            section = zones[blade][:, :, 0]
            le, te = section[0], section[len(section)//2]
            mid = (le+te)*.5
            azimuths.append(np.arctan2(mid[:, 2], mid[:, 1]))
            tangent = np.cross([1., 0., 0.], mid)/radial(mid)[:, None]
            angle = np.degrees(np.arctan2(np.sum((te-le)*tangent, axis=1), (te-le)[:, 0]))
            key = "rotor_stagger_deg" if row == "rotor" else "ogv_stagger_deg"
            if row == "rotor":
                # Signed subtended angle is independent of the current azimuth
                # and remains continuous across the -pi / +pi branch cut.
                turn = np.degrees(np.arctan2(le[:, 1]*te[:, 2]-le[:, 2]*te[:, 1],
                                             np.sum(le[:, 1:]*te[:, 1:], axis=1)))
                chord_angles.extend(abs(turn))
                rotor_stagger.extend(angle)
                if p["rotor_pitch_ratio"]:
                    target = np.sign(p[key])*360.*p["rotor_pitch_ratio"]/count
                    span = (radial(mid)/p["radius"]-.459)/.541
                    axial = .145*(1.-.24*span)*np.cos(np.deg2rad(p[key]))
                    if (not np.allclose(turn, target, rtol=0., atol=1.e-8)
                            or not np.allclose((te-le)[:, 0]/p["radius"], axial, rtol=0., atol=1.e-10)):
                        raise ValueError(f"{blade}: projected pitch or axial chord differs from the design")
                    continue
            if not np.allclose(angle, p[key], rtol=0., atol=1.e-8):
                raise ValueError(f"{blade}: unexpected stagger from the axial direction")
        # A rigidly misclocked blade retains its stagger and subtended angle.
        # Verify actual centre spacing, including the last-to-first pair.
        residual = np.roll(azimuths, -1, axis=0) - np.asarray(azimuths) - 2*np.pi/count
        if not np.allclose(np.arctan2(np.sin(residual), np.cos(residual)), 0., atol=1.e-10):
            raise ValueError(f"{row}: nonuniform azimuthal pitch at a span station")
    if min(clearance, embed) <= 0:
        raise ValueError("Blade intersects casing or root is not embedded")
    return dict(closed_shells=len(shells), wall_triangles=sum(len(f) for _, f in shells.values()),
                rotor_stagger_range_deg=[float(min(rotor_stagger)),float(max(rotor_stagger))],
                rotor_pitch_deg=360./p["blades"],
                projected_chord_range_deg=[float(min(chord_angles)),float(max(chord_angles))],
                min_projected_overlap_deg=float(min(chord_angles)-360./p["blades"]),
                exact_tip_edges=tip_edges, conforming_end_caps=interfaces,
                open_edges=0, nonmanifold_edges=0, winding_errors=0,
                seam_tolerance_m=p["radius"]*1.e-9, min_rotor_gap_bound_m=float(clearance),
                clearance_surface="rotor_ring" if p["rotor_ring"] else "blade_tips",
                min_tip_gap_bound_m=0. if p["rotor_ring"] else float(clearance),
                min_root_embed_bound_m=float(embed),
                **({"exact_fairing_seams": fairing_seams} if fairing_seams else {}))


def trimmed_walls(p, shells, zones, checks=None):
    """Boolean union within each assembly. Keep the casing passage open."""
    import manifold3d as m

    def solid(name, vertices, faces):
        obj = m.Manifold(m.Mesh64(np.ascontiguousarray(vertices, dtype=np.float64),
                                  np.ascontiguousarray(faces, dtype=np.uint64)))
        if obj.status() != m.Error.NoError or obj.volume() <= 0:
            raise ValueError(f"Invalid wall solid {name}: {obj.status()}")
        return obj

    def union(group):
        return m.Manifold.batch_boolean(group, m.OpType.Add)

    parts = {name: solid(name, *mesh) for name, mesh in shells.items()}
    tips = np.concatenate([x[:, :, 0].reshape(-1, 3) for n, x in zones.items()
                           if n.startswith("stator_") and n.endswith("_tip")])
    if not np.all(np.asarray(parts["duct"].winding_number(tips)) == 1):
        raise ValueError("Partial or missing OGV tip contact with the duct")
    passages = p["blades"] if p["rotor_ring"] else 0
    if p["rotor_ring"]:
        rotor_tips = np.concatenate([x[:, :, 0].reshape(-1, 3) for n, x in zones.items()
                                     if n.startswith("rotor_") and n.endswith("_tip")])
        if not np.all(np.asarray(parts["rotor_ring"].winding_number(rotor_tips)) == 1):
            raise ValueError("Partial or missing rotor tip contact with the rotating ring")
    outer = {"duct", "port", "starboard", "wing", "cowl"}
    for plate in ("port", "starboard"):
        for foil in ("wing", "cowl"):
            joint = parts[plate] ^ parts["duct"] ^ parts[foil]  # intersection
            if joint.status() != m.Error.NoError or joint.volume() <= 0:
                raise ValueError(f"Open triple junction at duct / {plate} / {foil}")
    blades = [s for n, s in parts.items() if n.startswith(("rotor_", "stator_"))
              and n.split("_")[1].isdigit()]
    if len(union(blades).decompose()) != len(blades):
        raise ValueError("Intersecting blades or vanes")
    if checks is not None and p["blades"] > 1:
        # These are full untrimmed blades, so buried portions are included.
        rows = [parts[f"rotor_{i+1:02d}"] for i in range(p["blades"])]
        separation = min(a.min_gap(b, 3.*p["radius"]) for a,b in zip(rows, rows[1:]+rows[:1]))
        if separation <= 0:
            raise ValueError("Adjacent rotor blades intersect or touch")
        checks["min_adjacent_rotor_blade_distance_m"] = float(separation)
    housing = union([s for n, s in parts.items() if n in outer])
    centre = union([s for n, s in parts.items() if n not in outer])
    for name, obj, genus in (("housing", housing, 1), ("centre", centre, passages)):
        if (obj.status() != m.Error.NoError or len(obj.decompose()) != 1
                or obj.genus() != genus or obj.volume() <= 0):
            raise ValueError(f"{name}: disconnected part, unintended tunnel or sealed flow passage")
    # All stator tips must end inside the duct. A single detached vane
    # changes the number of through passages, even if every shell is closed.
    rotor = union([s for n, s in parts.items() if n.startswith("rotor_") or n == "hub"])
    gap = rotor.min_gap(housing, p["radius"])
    if gap <= 0:
        raise ValueError("Rotating assembly in contact with casing")
    skin = centre + housing
    if (skin.status() != m.Error.NoError or len(skin.decompose()) != 1
            or skin.genus() != p["vanes"]+passages):
        raise ValueError("Unexpected passage count after joining OGVs to the duct")
    return skin, gap


def cell_centres(grid):
    """Average of the eight corners, in the original CGNS i,j,k order."""
    centres = grid
    for axis in range(3):
        a = np.moveaxis(centres, axis, 0)
        centres = np.moveaxis(.5*(a[:-1]+a[1:]), 0, axis)
    return centres


def cartesian_probe(zones, inside):
    """Screen two outer wall layers for complete Cartesian cell-centre stencils.

    This intentionally ignores other body donors and overset priorities. Even a
    complete stencil can cross a thin wall or include a later fringe cell.
    """
    points = []
    for name, grid in zones.items():
        if name not in BOXES:
            centres = cell_centres(grid[:, :, -3:])
            points.append(centres[~inside[name][:, :, -2:]])
    points = np.concatenate(points)
    total = len(points)
    candidates = {}
    for name in ("passage", "core", "background"):
        grid = cell_centres(zones[name])
        start = grid[0, 0, 0]
        step = (grid[-1, -1, -1]-start)/(np.array(grid.shape[:3])-1)
        lo = np.floor((points-start)/step).astype(int)
        ok = np.all((lo >= 0) & (lo+1 < grid.shape[:3]), axis=1)
        selected = np.flatnonzero(ok)
        for offset in np.ndindex(2, 2, 2):
            ok[selected] &= ~inside[name][tuple((lo[selected]+offset).T)]
        candidates[name] = int(ok.sum())
        points = points[~ok]
    return dict(outer_two_layer_centres=total, first_complete_stencil=candidates,
                no_complete_cartesian_stencil=len(points))


def audit_frame(p, shells, zones, path, frame):
    """Trim buried faces and classify centres. Never change the CGNS blocks."""
    checks = {}
    skin, gap = trimmed_walls(p, shells, zones, checks)
    mesh = skin.to_mesh64()
    surface = path.with_name("wall_" + path.stem.removeprefix("mesh_") + ".npz")
    np.savez_compressed(surface, vertices=mesh.vert_properties[:, :3], triangles=mesh.tri_verts)
    inside = {}
    for name, x in zones.items():
        centres = cell_centres(x)
        w = skin.winding_number(np.ascontiguousarray(centres.reshape(-1, 3)))
        inside[name] = np.asarray(w, dtype=bool).reshape(centres.shape[:3])
    masks = path.with_name("inside_" + path.stem.removeprefix("mesh_") + ".npz")
    np.savez_compressed(masks, **inside)
    frame["wall_resolution"] = wall_distance_summary(p, zones, inside)
    return dict(surface=surface.name, masks=masks.name, min_rotor_gap_m=gap,
                surface_sha256=sha(surface), masks_sha256=sha(masks),
                trimmed_triangles=skin.num_tri(), total_genus=skin.genus(),
                through_passages=p["vanes"], rotor_passages=skin.genus()-p["vanes"],
                inside_centres=sum(int(a.sum()) for a in inside.values()),
                cartesian_probe=cartesian_probe(zones, inside), **checks)


def verify_junction_files(out, audit):
    for key in ("surface", "masks"):
        path = out / audit[key]
        if not path.is_file() or sha(path) != audit[key+"_sha256"]:
            raise ValueError("Missing or changed junction file: " + path.name)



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
