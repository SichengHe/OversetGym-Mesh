"""Audit the four pyHyp presets in verified/ and print JSON.

The scaled Jacobian is the manifest minimum over all cells and snapshots.
Angle and growth use only the marched collars. Neither checks connectivity.
"""
import hashlib
import json
import math
from pathlib import Path
import re

import numpy as np

VERIFIED = Path(__file__).resolve().parents[1] / "verified"
COLLAR = re.compile(r"cylinder|wing_[12]|(?:rotor|stator)_[0-9]{2}")


def read_frame(path, sha256, blocks):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError(f"Plot3D fingerprint mismatch in {path}")
    n = len(blocks)
    header = raw.split(b"\n", n + 1)
    if int(header[0]) != n or len(header) != n + 2:
        raise ValueError(f"Unexpected block count in {path}")
    values = np.fromstring(header[-1], sep=" ")
    if not np.all(np.isfinite(values)):
        raise ValueError(f"Nonfinite coordinates in {path}")
    start = 0
    for b, dims in zip(blocks, header[1:-1]):
        shape = list(map(int, dims.split()))
        if shape != b["shape"]:
            raise ValueError(f"Shape mismatch in {path}, block {b['name']}")
        stop = start + 3 * math.prod(shape)
        if COLLAR.fullmatch(b["name"]):
            yield values[start:stop].reshape((*shape, 3), order="F")
        start = stop
    if start != values.size:
        raise ValueError(f"Wrong number of coordinates in {path}")


def collar_metrics(x):
    # i wraps around the profile with a duplicated seam. Use periodic central
    # differences in i and second-order one-sided j derivatives at open ends.
    if not np.allclose(x[0], x[-1], rtol=1e-10, atol=1e-12):
        raise ValueError("Expected closed i profile")
    wall = x[:-1, :, 0]
    di = np.roll(wall, -1, axis=0) - np.roll(wall, 1, axis=0)
    dj = np.gradient(wall, axis=1, edge_order=2)
    normal = np.cross(di, dj)
    dk = np.diff(x[:-1], axis=2)
    length = np.linalg.norm(dk, axis=-1)
    if np.any(length <= 0) or np.any(np.linalg.norm(normal, axis=-1) <= 0):
        raise ValueError("Degenerate normal or collapsed k edge")
    # atan2 is well conditioned for the near-zero deviations of the cylinder.
    edge = dk[:, :, 0]
    cross = np.linalg.norm(np.cross(normal, edge), axis=-1)
    dot = np.einsum("...i,...i->...", normal, edge)
    angle = np.degrees(np.arctan2(cross, dot)).max()
    ratio = length[..., 1:] / length[..., :-1]
    return float(angle), float(np.maximum(ratio, 1. / ratio).max())


def audit(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    blocks, frames = manifest["blocks"], manifest["snapshots"]
    settings = manifest["settings"]
    if settings["backend"] == "mach" or (settings["backend"] == "pyhyp" and "quality" in frames[0]):
        if settings["case"] == "gust":
            wings = settings["wings"]
            walls = {f"wing_{i+1}{suffix}" for i in range(wings) for suffix in ("", "_tip_lo", "_tip_hi")}
            if {b["name"] for b in blocks} != walls | {"background"}:
                raise ValueError("Rebuild the gust reference with both tip grids on each wing")
            for frame in frames:
                topo = frame.get("wall_topology", {})
                if (topo.get("closed_shells") != wings or topo.get("closed_tips") != 2*wings
                        or any(topo.get(k) != 0 for k in ("open_edges", "nonmanifold_edges", "winding_errors"))):
                    raise ValueError(f"Unverified gust wing closure in {frame['file']}")
                if any("max_wall_angle_deg" not in frame["quality"].get(name, {}) for name in walls):
                    raise ValueError(f"Missing wing or tip metrics in {frame['file']}")
        metrics = [q for f in frames for q in f["quality"].values() if "max_wall_angle_deg" in q]
        return dict(jacobian=min(f["min_scaled_jacobian"] for f in frames),
                    wall_angle_deg=max(q["max_wall_angle_deg"] for q in metrics),
                    growth=max(q["max_layer_growth"] for q in metrics),
                    frames=len(frames), cells=sum(math.prod(n-1 for n in b["shape"]) for b in blocks),
                    blocks=len(blocks))
    # The original pyHyp-only baselines predate per-block wall metrics and tip grids.
    if settings["backend"] != "pyhyp":
        raise ValueError(f"Expected pyHyp reference data in {folder}")
    metrics = [collar_metrics(x) for frame in frames
               for x in read_frame(folder / frame["file"], frame["sha256"], blocks)]
    return dict(jacobian=min(f["min_scaled_jacobian"] for f in frames),
                wall_angle_deg=max(m[0] for m in metrics),
                growth=max(m[1] for m in metrics),
                frames=len(frames),
                cells=sum(math.prod(n-1 for n in b["shape"]) for b in blocks),
                blocks=len(blocks))


if __name__ == "__main__":
    result = {case: audit(VERIFIED / case / "run")
              for case in ("cylinder", "overlap", "gust", "jetfoil")}
    print(json.dumps(result, indent=2, allow_nan=False))
