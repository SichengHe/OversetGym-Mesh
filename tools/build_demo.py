"""Rebuild the single-file viewer from the same Python recipes users download."""
import json
import sys
import tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay" / "scripts"))
from mesh import recipe, reference_note
from sources import REFERENCES
from landing import render, with_jetfoil


def pack(x):
    return np.rint(x * 1e5).astype(int).tolist()


def rings(x, stride=1):
    return [pack(x[::stride, :, k]) for k in (0, -1)]


def prepare(case, mode, work):
    name = "cylinder" if case == "overlap" else case
    changes = ["overset=True"] if case == "overlap" else []
    script = recipe(name, mode, changes, reference_note(*REFERENCES[name]))
    if mode == "mach":
        folder = ROOT / "examples" / case
        folder.mkdir(exist_ok=True, parents=True)
        (folder / "replay.py").write_text(script)
    scope = {"__file__": str(ROOT / "replay.py"), "__name__": "preview"}
    exec(compile(script, "replay.py", "exec"), scope)
    p = scope["SETTINGS"]
    blocks = scope["build"](p, work)
    result = dict(script=script, settings=p, count=len(blocks),
                  cells=sum(int(np.prod(np.array(x.shape[:3])-1)) for _, _, x in blocks))
    if name == "gust":
        ref = blocks[0][2]
        warp = scope["prepare_mach"](p, blocks, work, {}) if mode == "mach" else None
        for key in ["elastic", "rigid"]:
            frames = []
            params = dict(p) if key == "elastic" else dict(p, bend=0., twist_deg=0.)
            for g in np.linspace(0, 1, 13):
                phase = np.arccos(1 - 2*g) / (2*np.pi) * p["gust_length"] / (p["gust_length"] + p["spacing"])
                if warp and key == "elastic":
                    volume = warp([scope["elastic"](params, ref[:, :, 0], g)])[0] if g else ref
                    x = scope["place"](params, volume, 0, g)
                else:
                    x = scope["motion"](params, "flight_0", ref, phase)
                frames.append(rings(x[:, ::2], 2))
            result[key] = frames
    elif name == "cylinder":
        result["section"] = pack(blocks[0][2][:, 2, :, :])
        result["background"] = pack(blocks[-1][2][:, :, 2, :]) if p["overset"] else None
    else:
        grids = {k: x for k, _, x in blocks}
        for key in ["rotor_01", "stator_01", "hub", "rotor_drum", "stator_drum", "duct"]:
            result[key] = rings(grids[key], 2)
    return result


with tempfile.TemporaryDirectory() as td:
    data = {mode: {case: prepare(case, mode, Path(td)) for case in ["gust", "jetfoil", "cylinder", "overlap"]}
            for mode in ["numpy", "mach"]}
    src = (ROOT / "tools" / "viewer.html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    (ROOT / "index.html").write_text(with_jetfoil(src).replace("__MESH_DATA__", payload))
    if (ROOT/'verified'/'mach').is_dir():
        render(data, src)
