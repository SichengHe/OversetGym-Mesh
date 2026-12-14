"""Prepare a smooth PyVista series with the same discretization as the verified gust."""
import json
import subprocess
from pathlib import Path
root = Path(__file__).resolve().parents[1]
folder = root / "verified" / "flight"
mesh = str(root / "mesh")
baseline = json.loads((root/"verified/gust/run/manifest.json").read_text())
reference = baseline["reference"]
if not folder.exists():
    subprocess.run([mesh, "gust", "--backend", "pyhyp", "--frames", "41", "--reference", root / "references/gust.mp4",
                    "--observed", reference["observed"], "--assume", reference["assumed"], "--out", folder], check=True)
subprocess.run([mesh, "replay", "--backend", "pyhyp", folder/"replay.py", "--check"], check=True)
frames = json.loads((folder/"run/manifest.json").read_text())["snapshots"]
assert len(frames) == 41
assert all(a["cgns_coordinates_sha256"] == b["cgns_coordinates_sha256"] for a,b in zip(frames[::10],baseline["snapshots"]))
print("All 5 original coordinate sets reproduced on the 41-frame timeline.")
