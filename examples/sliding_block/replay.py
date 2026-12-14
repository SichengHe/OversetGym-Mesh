"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""
SETTINGS = {
    "case": "sliding_block",
    "backend": "numpy",
    "overset": True,
    "nx": 37,
    "ny": 25,
    "layers": 15,
    "x_min": -0.75,
    "x_max": 1.9,
    "ground_z": -1.22,
    "top_z": 0.65,
    "half_span": 1.20,
    "pivot_x": 0.575,
    "start_x": 1.70,
    "start_y": 0.18,
    "arc_length": 2.25,
    "turn_deg": 30.0,
    "phase": 0.3,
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


NOTES = ("Rigid sliding background only. The box follows a circular arc at ground level. "
         "Its base slides and turns in the ground plane. Heights remain unchanged. "
         "Wings, cylinder, boundary tags and flow solution are separate.")


def build(p, work):
    """Build the unturned block in local Cartesian coordinates, in metres."""
    if p["nx"] < 2 or p["ny"] < 2 or p["x_min"] >= p["x_max"]:
        raise ValueError("Invalid horizontal grid")
    if p["half_span"] <= 0 or p["ground_z"] >= p["top_z"]:
        raise ValueError("Expected positive half span and a top above the ground")
    if p["arc_length"] < 0:
        raise ValueError("Expected a nonnegative arc length")
    axes = (np.linspace(p["x_min"], p["x_max"], p["nx"]),
            np.linspace(-p["half_span"], p["half_span"], p["ny"]),
            np.linspace(p["ground_z"], p["top_z"], p["layers"]))
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1)
    return [("background", "sliding", grid)]


def motion(p, group, ref, phase):
    """Translate the pivot on an arc and turn by minus the swept angle."""
    turn = np.deg2rad(p["turn_deg"])
    theta = phase * turn
    c, s = np.cos(theta), np.sin(theta)
    if turn == 0:
        cx, cy = p["start_x"] - phase * p["arc_length"], p["start_y"]
    else:
        radius = p["arc_length"] / turn
        cx = p["start_x"] - radius * s
        cy = p["start_y"] + radius * (1 - c)
    x, y = ref[..., 0] - p["pivot_x"], ref[..., 1]
    result = ref.copy()
    result[..., 0] = cx + c*x + s*y
    result[..., 1] = cy - s*x + c*y
    if not np.array_equal(result[..., 2], ref[..., 2]):
        raise ValueError("The moving block changed height")
    return result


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
        raise ValueError("Use numpy and at least three layers")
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
