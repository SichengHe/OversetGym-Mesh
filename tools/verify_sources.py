"""Run and verify the four reference configurations with traceable sources."""
import argparse
from pathlib import Path
import shutil
import subprocess
from sources import REFERENCES

p = argparse.ArgumentParser()
p.add_argument("folder", type=Path)
p.add_argument("--backend", choices=("mach", "pyhyp"), default="pyhyp")
args = p.parse_args()
out = args.folder.resolve()
mesh = str(Path(__file__).resolve().parents[1] / "mesh")
for title in ["cylinder", "overlap", "gust", "jetfoil"]:
    case = "cylinder" if title == "overlap" else title
    source, known, assumed = REFERENCES[case]
    flags = (["--overset", "on" if title == "overlap" else "off"] if case == "cylinder"
             else ["--frames", "5"])
    dest = out / title
    subprocess.run([mesh,case,*(["--preview"] if case=="jetfoil" else []),"--backend",args.backend,"--reference",source,"--observed",known,
                    "--assume",assumed,"--out",dest,*flags],check=True)
    subprocess.run([mesh,"replay","--backend",args.backend,dest/"replay.py","--check"],check=True)
    if shutil.which("cgnscheck"):
        for grid in sorted((dest/"run").glob("*.cgns")):
            log = subprocess.check_output(["cgnscheck",grid],text=True,stderr=subprocess.STDOUT)
            if any(word in log.upper() for word in ("WARNING", "ERROR")):
                raise RuntimeError(log)
            print("CGNS clean",grid)
