"""Prepare a smooth PyVista series with the same discretization as the verified gust."""
import json
import os
import subprocess
from pathlib import Path
root = Path(__file__).resolve().parents[1]
mesh = str(root / "mesh")
base = root/"verified/mach/gust/run"
if not (base/"manifest.json").exists() or not any(
        b["name"].endswith("_tip_lo") for b in json.loads((base/"manifest.json").read_text())["blocks"]):
    base = root/"verified/gust/run"
base = Path(os.environ.get("GUST_BASELINE", base)).resolve()
baseline = json.loads((base/"manifest.json").read_text())
if baseline["settings"]["case"] != "gust" or len(baseline["snapshots"]) != 5:
    raise ValueError("Expected a five-frame gust baseline")
backend = baseline["settings"]["backend"]
run = Path(os.environ.get("FLIGHT_RUN", base.parents[1]/"flight/run")).resolve()
if run.name != "run":
    raise ValueError("FLIGHT_RUN must refer to the run directory of the 41-frame case")
folder = run.parent
reference = baseline["reference"]
if not folder.exists():
    options = [arg for name,value in baseline["settings"].items() if name not in {"case","backend","frames"}
               for arg in ("--set", f"{name}={value!r}")]
    subprocess.run([mesh, "gust", "--backend", backend, *options, "--frames", "41", "--reference", root / "references/gust.mp4",
                    "--observed", reference["observed"], "--assume", reference["assumed"], "--out", folder], check=True)
subprocess.run([mesh, "replay", "--backend", backend, folder/"replay.py", "--check"], check=True)
meta = json.loads((run/"manifest.json").read_text())
if meta["blocks"] != baseline["blocks"]:
    raise ValueError("Wing skin or tip block layout differs from the baseline")
if not any(b["name"].endswith("_tip_lo") for b in meta["blocks"]):
    print("Archived wing series with open tips.")
frames = meta["snapshots"]
assert len(frames) == 41
assert all(a["cgns_coordinates_sha256"] == b["cgns_coordinates_sha256"] for a,b in zip(frames[::10],baseline["snapshots"]))
print("All 5 original coordinate sets reproduced on the 41-frame timeline.")
