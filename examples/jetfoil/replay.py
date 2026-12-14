"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": 'jetfoil',
    "backend": 'numpy',
    "overset": True,
    "blades": 45,
    "vanes": 28,
    "layers": 12,
    "phase": 0.1,
    "frames": 1,
}
REFERENCE = {'kind': 'text', 'sha256': '8d9aaa62328e3833f11d87855edbab4c1d9acf6fdb52862ef6309ccc13df0e97', 'observed': '45 rotating blades and 28 stationary vanes. Hub rotates with the rotor.', 'assumed': 'Idealized blade, duct and drum geometry. One prescribed turn with no measured rotation rate.'}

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


def march(patches, p, directory, label, distance, edge=None):
    # The marching output is a reference template. The assembled frames are Plot3D.
    import pyhyp
    from cgnsutilities.cgnsutilities import readGrid
    opts = dict(patches=patches, N=p["layers"], marchDist=distance,
                s0=p.get("first_spacing", distance / (4 * p["layers"])),
                outerFaceBC="overset" if p["overset"] else "farfield",
                autoConnect=False, unattachedEdgesAreSymmetry=False, families=label)
    if label == "blade" and p["case"] == "jetfoil":
        opts.update(volSmoothIter=0, epsE=0.1)
    if edge:
        opts["BC"] = {1: {"jLow": edge, "jHigh": edge}}
    hyp = pyhyp.pyHyp(options=opts)
    hyp.run()
    path = directory / (label + ".cgns")
    hyp.writeCGNS(str(path))
    coords = [b.coords.copy() for b in readGrid(str(path)).blocks]
    if len(coords) != len(patches):
        raise ValueError("Unexpected number of CGNS zones")
    path.unlink()  # pyHyp output is a local, pre-motion template.
    return coords


def cgns_digest(path):
    # CGNS/HDF5 container metadata can change even when the coordinates are identical.
    from cgnsutilities.cgnsutilities import readGrid
    return coordinate_digest((b.name, b.coords) for b in readGrid(str(path)).blocks)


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


def write_cgns(path, members, arrays):
    from cgnsutilities.cgnsutilities import Block, Grid
    grid = Grid()
    for name, x in zip(members, arrays):
        grid.addBlock(Block(name, np.asarray(x.shape[:3], dtype=np.int32), x))
    grid.writeToCGNS(str(path))
    cgns_tags(path, members, write=True)
    cgns_tags(path, members)
    digest = cgns_digest(path)
    if digest != coordinate_digest(zip(members, arrays)):
        raise ValueError("CGNS readback differs from source mesh")
    return digest



NOTES = "Idealized JetFoil layout. Open blade ends, annular drum and duct blocks. No production geometry or interfaces."


def ring(xs, radii, depth, hub=False):
    t = np.linspace(0, TAU, 81)[:, None, None]
    x = np.asarray(xs)[None, :, None]
    r = np.asarray(radii)[None, :, None]
    d = np.linspace(0., depth, 6)
    if hub:
        # Extend along the normals of the elliptical hub meridian.
        nx, nr = (x + .21)/.41**2, (r - .035)/.435**2
        d = d/np.hypot(nx, nr)
        x, r = x + nx*d, r + nr*d
    else:
        r = r + d
    return xyz(x, r*np.cos(t), r*np.sin(t))


def build(p, work):
    if min(p["blades"], p["vanes"]) < 1 or not p["overset"]:
        raise ValueError("Use positive row counts and overlap placement")
    a = np.linspace(0, TAU, 25)[:, None]
    h = np.linspace(0., 1., 9)[None, :]
    chord = .133 * (1 - .27*h)
    skin = xyz(-.5*chord*np.cos(a), .47+.52*h, .062*chord*np.sin(a))
    d = .009
    blade = extrude(skin, xyz(-d*np.cos(a), 0*h, d*np.sin(a)), p, work, "blade", "yConst", d)
    blocks = []
    for row, count, x, angle in [("rotor", p["blades"], -.115, 18.),
                                  ("stator", p["vanes"], .125, -26.)]:
        template = rotate(blade, np.deg2rad(angle), axis=1) + [x, 0, 0]
        for j in range(count):
            blocks.append((f"{row}_{j+1:02d}", row, rotate(template, TAU*j/count)))
    u = np.linspace(0., 1., 17)
    blocks.extend([
        ("hub", "rotor", ring(-.62+.41*u, .035+.435*np.sqrt(1-(1-u)**2), .045, hub=True)),
        ("rotor_drum", "rotor", ring(-.24+.25*u, .47+0*u, .05)),
        ("stator_drum", "stator", ring(-.01+.27*u, .47+0*u, .05)),
        ("duct", "fixed", ring(-.39+.78*u, .947+.042*(2*u-1)**4, .103)),
        ("background", "fixed", box((-1.45,2.,23), (-1.55,1.55,27), (-1.55,1.55,27))),
    ])
    return blocks


def motion(p, group, ref, phase):
    return rotate(ref, TAU*phase) if group == "rotor" else ref



def min_quality(x):
    """Minimum signed scaled Jacobian at all eight corners of each hex."""
    if x.ndim != 4 or x.shape[-1] != 3 or min(x.shape[:3]) < 2 or not np.isfinite(x).all():
        raise ValueError("Expected finite structured volume coordinates")
    edges = []
    for i in range(3):
        v = np.diff(x, axis=i)
        norms = np.linalg.norm(v, axis=-1, keepdims=True)
        if np.min(norms) == 0:
            return 0.
        edges.append(v / norms)
    lo = 1.
    for offsets in np.ndindex(2, 2, 2):
        sides = [slice(1, None) if q else slice(None, -1) for q in offsets]
        a, b, c = [v[tuple(slice(None) if j == i else sides[j] for j in range(3))]
                   for i, v in enumerate(edges)]
        lo = min(lo, float(np.einsum("...i,...i->...", a, np.cross(b, c)).min()))
    return lo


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
    if p["backend"] not in ("numpy", "pyhyp") or p["layers"] < 3:
        raise ValueError("Use numpy or pyhyp and at least three layers")
    if p["frames"] < 1 or not 0 <= p["phase"] <= 1:
        raise ValueError("frames must be positive and phase must be in [0,1]")
    info = dict(reference=REFERENCE, mesh_replay="0.2", settings=p, python=platform.python_version(), numpy=np.__version__,
                script_sha256=sha(Path(__file__)), units="m", blocks=[], snapshots=[],
                connectivity="pending hole cutting and donor search" if p["overset"] else "not requested",
                notes=NOTES)
    if p["case"] == "surface":
        info["input_sha256"] = sha(HOME / "surface.xyz")
    if p["backend"] == "pyhyp":
        import pyhyp
        import cgnsutilities
        info["cgnsutilities"] = cgnsutilities.__version__
        info["pyhyp"] = pyhyp.__version__
        info["extension_sha256"] = sha(Path(pyhyp.__file__).with_name("hyp.so")) if Path(pyhyp.__file__).with_name("hyp.so").exists() else None
    blocks = build(p, work)
    names = set()
    for name, group, ref in blocks:
        if name in names:
            raise ValueError("Repeated block name " + name)
        names.add(name)
        ref.setflags(write=False)
        info["blocks"].append(dict(name=name, group=group, shape=list(ref.shape[:3])))
    phases = [p["phase"]] if p["frames"] == 1 else np.linspace(0, 1, p["frames"]).tolist()
    for i, phase in enumerate(phases):
        arrays, minima = [], []
        for name, group, ref in blocks:
            x = motion(p, group, ref, phase)
            if x.shape != ref.shape:
                raise ValueError("Motion changed block topology")
            q = min_quality(x)
            if not q > 0:
                raise ValueError(f"Failed corner Jacobian check in {name} at phase {phase:g}, minimum {q}")
            minima.append(q)
            arrays.append(x)
        path = work / f"mesh_{i:03}.xyz"
        write_grid(path, arrays)
        info["snapshots"].append(dict(phase=phase, file=path.name, sha256=sha(path),
            min_scaled_jacobian=min(minima), worst_block=blocks[int(np.argmin(minima))][0]))
        frame = info["snapshots"][-1]
        if p["case"] == "gust":
            frame["time_seconds"] = phase * (p["gust_length"] + (p["wings"]-1)*p["spacing"]) / p["speed"]
        if p["backend"] == "pyhyp":
            cgns = path.with_suffix(".cgns")
            frame["cgns"] = cgns.name
            frame["cgns_coordinates_sha256"] = write_cgns(cgns, {b[0]: b[1] for b in blocks}, arrays)
    (work / "manifest.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=HOME / "run")
    ap.add_argument("--check", action="store_true", help="Regenerate and compare to an existing run")
    args = ap.parse_args()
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
            print("PASS  Manifest and all mesh fingerprints match")
        else:
            work.rename(out)
            print("Saved", out)
        print(len(info["blocks"]), "blocks |", len(info["snapshots"]), "frames | min corner Jacobian",
              "%.4f" % min(a["min_scaled_jacobian"] for a in info["snapshots"]))
        print(NOTES)
        if SETTINGS["overset"]:
            print("Overlap placement only. Hole cutting and donor connectivity still required.")


if __name__ == "__main__":
    main()
