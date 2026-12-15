"""Rebuild the offline viewers from the same Python recipes users download."""
import argparse
import sys
import tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay" / "scripts"))
from jetfoil_04f import specification
from mesh import recipe, reference_note
from mesh_spec import resolved
from sources import REFERENCES
from landing import render, standalone


def pack(x):
    return np.rint(x * 1e5).astype(int).tolist()


def rings(x, stride=1):
    return [pack(x[::stride, :, k]) for k in (0, -1)]


def prepare(case, mode, work):
    name = "cylinder" if case == "overlap" else case
    changes = ["overset=True"] if case == "overlap" else []
    script = recipe(name, mode, changes, reference_note(*REFERENCES[name]))
    if mode == "mach":
        folder = ROOT / "examples" / ("jetfoil-preview" if case=="jetfoil" else case)
        folder.mkdir(exist_ok=True, parents=True)
        (folder / "replay.py").write_text(script)
    scope = {"__file__": str(ROOT / "replay.py"), "__name__": "preview"}
    exec(compile(script, "replay.py", "exec"), scope)
    p = scope["SETTINGS"]
    blocks = scope["build"](p, work)
    result = dict(script=script, recipe=resolved(p, reference=scope["REFERENCE"]), count=len(blocks),
                  cells=sum(int(np.prod(np.array(x.shape[:3])-1)) for _, _, x in blocks))
    if name == "gust":
        grids = {name: x for name, _, x in blocks}
        refs = [grids[name] for name in ("wing_1", "wing_1_tip_lo", "wing_1_tip_hi")]
        warp = scope["prepare_mach"](p, blocks, work, {}) if mode == "mach" else None
        for key in ["elastic", "rigid"]:
            frames = []
            params = dict(p) if key == "elastic" else dict(p, bend=0., twist_deg=0.)
            for g in np.linspace(0, 1, 13):
                phase = np.arccos(1 - 2*g) / (2*np.pi) * p["gust_length"] / (p["gust_length"] + p["spacing"])
                if warp and key == "elastic":
                    volumes = warp([scope["elastic"](params, x[:, :, 0], g) for x in refs]) if g else refs
                    body, lo, hi = [scope["place"](params, x, 0, g) for x in volumes]
                else:
                    body, lo, hi = [scope["motion"](params, "flight_0", x, phase) for x in refs]
                # Keep every profile point at both ends so the real cap edges
                # meet the skin. Only the k-min walls close the finite wing.
                frames.append([*rings(body[:, ::2]), pack(lo[:, :, 0]), pack(hi[:, :, 0])])
            result[key] = frames
    elif name == "cylinder":
        result["section"] = pack(blocks[0][2][:, 2, :, :])
        result["background"] = pack(blocks[-1][2][:, :, 2, :]) if p["overset"] else None
    else:
        grids = {k: x for k, _, x in blocks}
        for key in ["rotor_01", "stator_01", "hub", "rotor_drum", "stator_drum", "duct"]:
            result[key] = rings(grids[key], 2)
    return result


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--standalone", action="store_true", help="Also bundle a portable demo under verified/")
args = parser.parse_args()
with tempfile.TemporaryDirectory() as td:
    data = {mode: {case: prepare(case, mode, Path(td)) for case in ["gust", "jetfoil", "cylinder", "overlap"]}
            for mode in ["numpy", "mach"]}
    data["release04"] = specification()
    src = (ROOT / "tools" / "viewer.html").read_text()
    render(data, src)
    if args.standalone:
        standalone()
