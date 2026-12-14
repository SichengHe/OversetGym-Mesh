"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": "ground_cylinder",
    "x": -1.32, "y": -1.10, "ground_z": -1.22,
    "height": 0.62, "outer_radius": 0.55, "cap_height": 0.17,
    "quarter_cells": 20, "sector_cells": 12,
    "lid_index": 32, "cap_cells": 12,
    "wall_spacing": 0.004, "vertical_spacing": 0.005,
    "backend": 'numpy',
    "overset": True,
    "radius": 0.265,
    "layers": 25,
    "phase": 0.0,
    "frames": 1,
}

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


def graded(length, n, first):
    """Coordinates of an n-cell geometric progression with exact endpoints."""
    if n < 2 or first <= 0 or length < n*first:
        raise ValueError("Choose at least two cells and a first spacing <= mean spacing")
    powers = np.arange(n)
    lo, hi = 1., 2.
    while first * np.sum(hi**powers) < length:
        hi *= 2
    for _ in range(60):
        ratio = (lo + hi) / 2
        if first * np.sum(ratio**powers) < length:
            lo = ratio
        else:
            hi = ratio
    points = np.r_[0., np.cumsum(first * ratio**powers)]
    points[-1] = length
    return points


NOTES = ("Stationary ground-mounted cylinder component. Fluid fills the annulus and the "
         "five blocks above the lid. The outer and upper faces are open. "
         "No boundary tags, hole cutting, interpolation data or flow validation.")


def build(p, work):
    """Build one annular volume and five cap volumes, all in solver coordinates."""
    cx, cy, z0 = p["x"], p["y"], p["ground_z"]
    r, h = p["radius"], p["height"]
    n, m = p["quarter_cells"], p["lid_index"]
    if r <= 0 or p["outer_radius"] <= r or min(h, p["cap_height"]) <= 0:
        raise ValueError("Expected 0 < radius < outer_radius and positive heights")
    if m % 2 or n < 2 or p["sector_cells"] < 2:
        raise ValueError("Use even lid_index and at least two cells per sector direction")

    # Both ends of the side have the same vertical spacing as the cap's first layer.
    side = graded(h/2, m//2, p["vertical_spacing"])
    cap = graded(p["cap_height"], p["cap_cells"], p["vertical_spacing"])
    z = z0 + np.r_[side, h-side[-2::-1], h+cap[1:]]
    rwall = r + graded(p["outer_radius"]-r, p["layers"]-1, p["wall_spacing"])
    theta = np.linspace(-np.pi/4, 7*np.pi/4, 4*n+1)
    # Duplicate the periodic seam exactly to avoid spurious small gaps after export.
    circle = np.column_stack((np.cos(theta), np.sin(theta)))
    circle[-1] = circle[0]
    ann = np.empty((4*n+1, z.size, rwall.size, 3))
    ann[..., :2] = (cx, cy) + circle[:, None, None, :]*rwall[:, None]
    ann[..., 2] = z[None, :, None]
    blocks = [("collar", "fixed", ann)]  # circumferential, vertical, radial

    # The square centre avoids a collapsed polar axis. Four sectors connect the
    # square perimeter to the cylinder rim, using the annulus coordinates directly.
    a = .44*r
    s = np.linspace(-a, a, n+1)
    core = np.stack(np.meshgrid(cx+s, cy+s, z[m:], indexing="ij"), axis=-1)
    square = [core[-1], core[::-1,-1], core[0,::-1], core[:,0]]
    # Decrease spacing towards the rim to approach the side's first radial step.
    w = .90**np.arange(p["sector_cells"])
    t = np.r_[0.,np.cumsum(w)]
    t = (t/t[-1])[:, None, None, None]
    for q, name in enumerate(("east", "north", "west", "south")):
        inner = square[q]
        outer = ann[q*n:(q+1)*n+1, m:, 0]
        sector = inner + t*(outer-inner)
        sector[-1] = outer
        blocks.append(("cap_"+name, "fixed", sector))
    blocks.append(("cap_core", "fixed", core))

    # Match every node on the 13 shared faces, including the periodic seam.
    def coincident(x, y):
        if x.shape != y.shape or not np.array_equal(x, y):
            raise ValueError("Nonconforming cylinder interface")
    coincident(ann[0], ann[-1])
    for q in range(4):
        sector = blocks[1+q][2]
        coincident(sector[0], square[q])
        coincident(sector[-1], ann[q*n:(q+1)*n+1, m:, 0])
        coincident(sector[:, -1], blocks[1+(q+1)%4][2][:, 0])
    return blocks


def motion(p, group, ref, phase):
    return ref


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
    if p["backend"] != "numpy" or p["layers"] < 3:
        raise ValueError("Use numpy or pyhyp and at least three layers")
    if p["frames"] < 1 or not 0 <= p["phase"] <= 1:
        raise ValueError("frames must be positive and phase must be in [0,1]")
    info = dict(mesh_replay="0.2", settings=p, python=platform.python_version(), numpy=np.__version__,
                script_sha256=sha(Path(__file__)), units="m", blocks=[], snapshots=[],
                connectivity="pending hole cutting and donor search" if p["overset"] else "not requested",
                notes=NOTES)
    blocks = build(p, work)
    names = set()
    for name, group, ref in blocks:
        if name in names:
            raise ValueError("Repeated block name " + name)
        names.add(name)
        ref.setflags(write=False)
        info["blocks"].append(dict(name=name, group=group, shape=list(ref.shape[:3])))
    info["cells"] = sum(int(np.prod(np.array(b["shape"])-1)) for b in info["blocks"])
    info["matched_interfaces"] = 13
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
