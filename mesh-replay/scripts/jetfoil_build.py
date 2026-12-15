"""Plan or run Dewang Sahay's 2026-12-15 JetFoil 04F LT_nac build.

Supply the extracted release root. By default this reads source files and prints
the plan without executing any of them. Use --run in a configured MACH environment
to execute a fresh copy. Run --gate separately in the lab's patched ADflow
environment on a cluster. No solver or meshing sources are vendored here.
"""

import argparse
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

CASE = Path("cases/04F_jetfoil_patent_crossflow")
FAN = Path("shared/ducted_fan")
GRID = CASE / "mesh/grids/LT_nac"
CGNS = "OVERALL_04F_LT_nac.cgns"
# Match the solid end plates and the split Cartesian core of farfield.py.
_INNER = ["core0_1", "core1_1", "core2_1", "hub_nearbody"]
CUTS = {
    "cowl": _INNER + ["plateL_nearbody", "plateR_nearbody"],
    "wing": _INNER + ["plateL_nearbody", "plateR_nearbody"],
    "ribL": _INNER + ["plateL_nearbody"], "ribR": _INNER + ["plateR_nearbody"],
    "plateL": ["core0_0", "core1_0", "core2_0"], "plateR": ["core0_2", "core1_2", "core2_2"],
}
# Copy only inputs of these stages. In particular, no logs, bytecode, other
# shell scripts, or pre-existing output folders can shadow the clean build.
INPUTS = (
    Path(".adflow-root"), Path("shared/common/adflow_paths.py"), CASE / "case.json",
    *(CASE / "mesh/sphere" / n for n in (
        "refine_drums.py", "build_frsN.py", "farfield.py", "levels.py", "acoustic_geometry.py",
        "rotate_rotor.py", "check_positions.sh")),
    *(FAN / n for n in ("params.py", "geometry.py")),
    *(FAN / "mesh" / n for n in (
        "drums.py", "surfaces.py", "blade_omesh.py", "extrude.py", "frames.py", "overset_check.py")),
    *(FAN / "jetfoil" / n for n in (
        "jetfoil3d.py", "jetfoil_wing.csv", "jetfoil_hub.csv", "jetfoil_cowl.csv",
        "mesh/cell_mesh.py", "mesh/end_plates.py", "mesh/build_cell_grid.sh")),
)
SOURCE_SHA256 = "c32035e6e583e0665609a11b246787f64691228fa9b60a0a9ff222e0ab59e89a"


def source_files(release):
    """Hash the relative paths and exact bytes of all inputs before execution."""
    root = Path(release).resolve() / "scripts"
    data = {}
    digest = hashlib.sha256()
    for path in sorted(INPUTS):
        src = root / path
        if not src.is_file() or src.resolve() != src or src.stat().st_size > 1_000_000:
            raise ValueError(f"Missing or unexpected 04F source file: {src}")
        data[path] = src.read_bytes()
        digest.update(path.as_posix().encode() + b"\0" + hashlib.sha256(data[path]).digest())
    if digest.hexdigest() != SOURCE_SHA256:
        raise ValueError(f"04F inputs differ from the 2026-12-15 release ({digest.hexdigest()})")
    return data


def commands(gate, ranks):
    """Yield working directory, command arguments and settings relative to scripts/."""
    py = sys.executable
    if gate:
        # Upstream defaults target LT_sph at 0.25 degrees. The LT_nac release
        # used 17 fine and 23 revolution samples with level-based priorities.
        yield CASE, ["bash", "mesh/sphere/check_positions.sh"], dict(
            GRID_DIR="mesh/grids/LT_nac", GRID_FILE=CGNS, REPORT="mesh_report.json",
            A0="0", FINE="0.5", COARSE="15", SET="all", NEARWALL="0.002", RANKS=str(ranks),
            PRIORITY_OFF="0", IBLANK="0", KEEP="0", PY=py)
        return
    yield FAN, ["bash", "-o", "pipefail", "jetfoil/mesh/build_cell_grid.sh"], dict(
        WHISPER_PRESET="jetfoil_patent", PARTS="all", LEVEL="T", GRIDTAG="_frs",
        JETFOIL_VARIANT="cruise", BLADE_HMAX="0.3", PY=py)
    yield CASE, [py, "mesh/sphere/refine_drums.py", "--src", "mesh/grids/LT_frs",
                 "--out", "mesh/grids/LT_frsD", "--nth", "720"], {}
    yield CASE, [py, "mesh/sphere/build_frsN.py", "--src", "mesh/grids/LT_frsD",
                 "--out", "mesh/grids/LT_frsN", "--march", "0.036", "--layers", "38"], {}
    yield CASE, [py, "mesh/sphere/farfield.py", "--walls", "--level", "T", "--parts", "all",
                 "--rows", "R1,S", "--nearbody", "mesh/grids/LT_frsN", "--out", "mesh/grids/LT_nac",
                 "--no-pictures", "--specs-out", "mesh/grids/LT_nac"], {}


def environment(work):
    # Preserve library, MPI and scheduler settings of the user's MACH environment.
    # The release takes geometry, output, overset and even launcher overrides from env.
    keys = set("OUTDIR PART PARTS LEVEL GRIDTAG BODIES GRID GRID_DIR GRID_FILE EXPLICIT CLOSED CLOSED_EXCLUDE "
               "DEBUG REPORT OUT PRIORITY MPIRUN NAMES_ONLY NREFINE PY BASH_ENV ENV SHELLOPTS CDPATH ADFLOW_CASE".split())
    prefixes = ("JF_", "JETFOIL_", "PYHYP_", "HUB_", "BLADE_", "DRUM_", "OV_", "WHISPER_", "BASH_FUNC_")
    result = {k: v for k, v in os.environ.items() if k not in keys and not k.startswith(prefixes)}
    result.update(ADFLOW_ROOT=str(work / "scripts"), MPLCONFIGDIR=str(work / "mpl"),
                  PYTHONDONTWRITEBYTECODE="1", LC_ALL="C")
    return result


def grid_files(grid):
    """Check the LT_nac handoff files and report. The separate grid audit reads actual cells."""
    grid = Path(grid).resolve()
    files = (CGNS, "mesh_report.json", "explicit.json", *(f"explicit_{n}.xyz" for n in CUTS))
    for name in files:
        path = grid / name
        if not path.is_file() or not path.stat().st_size or path.resolve() != path:
            raise ValueError(f"Missing or unexpected grid input: {path}")
    report = json.loads((grid / "mesh_report.json").read_text())
    if not isinstance(report, dict) or not isinstance(report.get("blocks"), list):
        raise ValueError("Invalid LT_nac mesh report")
    summary = (report.get("K"), len(report.get("blocks", [])), report.get("total_cells"), report.get("total_nodes"))
    if summary != (3, 257, 19633626, 21069727):
        raise ValueError(f"Unexpected LT_nac report (levels, blocks, cells, nodes): {summary}")
    spec = json.loads((grid / "explicit.json").read_text())
    if spec != {n: {"surfFile": f"explicit_{n}.xyz", "zones": zones} for n, zones in CUTS.items()}:
        raise ValueError("Expected six local LT_nac explicit cut surfaces with target zones")
    return files


def check_gate(grid):
    # check_positions.sh tolerates a non-zero MPI exit. Require the final
    # orphan count, frame assignment and successful volume output in each log.
    for group, steps in (("fine", range(17)), ("rev", range(1, 24))):
        for step in steps:
            path = grid / "positions" / f"{group}_n{step:02d}" / "overset.log"
            if step:
                angle = 360 - step * (0.5 if group == "fine" else 15)
                record = (path.parent / "rotate.log").read_text(errors="replace")
                rotation = re.search(r"rotated 46 rotor-1 blocks by ([0-9.]+) deg \(29 stator blocks", record)
                if not rotation or float(rotation[1]) != angle:
                    raise ValueError(f"Unconfirmed 04F rotor angle at {path.parent}")
            log = path.read_text(errors="replace")
            orphans = re.findall(r"Total number of orphans:\s*(\d+)", log)
            if (not orphans or int(orphans[-1]) or "'R1': 46, 'R2': 0, 'S': 211" not in log
                    or "setWallRotationRate skipped" in log or "Volume solution file(s) written" not in log):
                raise ValueError(f"Unconfirmed 04F gate at {path}")


def run(release, out, *, gate=False, grid_dir=None, ranks=16, execute=False):
    out = Path(out)
    if out.is_symlink():
        raise ValueError("Use a new directory for --out")
    release, out = Path(release).resolve(), out.resolve()
    if ranks < 1 or (grid_dir and not gate):
        raise ValueError("Use positive --ranks and only pass --grid-dir with --gate")
    if out.exists() or release in out.parents:
        raise ValueError("Choose a new --out directory outside the release")
    # Upstream's bash scripts split paths on whitespace and embed them in
    # Python strings, shell expansions and printf format strings.
    if not all(re.fullmatch(r"[/a-zA-Z0-9_.+-]+", x) for x in (str(out), sys.executable)):
        raise ValueError("Use simple paths without spaces or shell characters for --out and Python")
    data = source_files(release)
    src = Path(grid_dir or release / "mesh/LT_nac").resolve()
    if gate:
        if src in out.parents:
            raise ValueError("Choose a new --out directory outside the grid input")
        files = grid_files(src)
        print(f"Input grid: {src / CGNS}")
        print("40 positions, nearWallDist 2 mm. Requires the lab's patched ADflow (block and wall rotation).")
    else:
        print("04F LT_nac build. The release reports a 12 GB container for this mesh.")
    root = out / "scripts"
    steps = list(commands(gate, ranks))
    for i, (cwd, argv, options) in enumerate(steps, 1):
        print(f"{i}. In {cwd}/\n   {shlex.join([f'{k}={v}' for k, v in options.items()] + argv)}")
    print(f"Grid directory: {root / GRID}")
    if not execute:
        print("Plan only. Use --run to execute the pinned release scripts in a new directory.")
        return
    tools = ["bash", "mpirun", "seq"] if gate else ["bash", "cgns_utils"]
    modules = ["numpy", "cgnsutilities", "mpi4py"] + (["adflow"] if gate else ["pyhyp", "matplotlib", "scipy"])
    missing = [n for n in tools if not shutil.which(n)] + [n for n in modules if find_spec(n) is None]
    if missing:
        raise ValueError("Missing dependencies: " + ", ".join(missing))
    out.mkdir(parents=True, exist_ok=False)
    for path, contents in data.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(contents)
    if gate:
        (root / GRID).mkdir(parents=True)
        for name in files:
            shutil.copyfile(src / name, root / GRID / name)
    env = environment(out)
    for i, (cwd, argv, options) in enumerate(steps, 1):
        print(f"Running stage {i} of {len(steps)}", flush=True)
        subprocess.run(argv, cwd=root / cwd, env={**env, **options}, check=True)
    grid_files(root / GRID)
    if gate:
        check_gate(root / GRID)
        print("All 40 rotor positions passed the overset check.")
    else:
        print("Build complete. Inspect the CGNS and run the rotor gate separately.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("release", type=Path, help="extracted release root containing scripts/")
    ap.add_argument("--out", required=True, type=Path, help="new work directory")
    ap.add_argument("--gate", action="store_true", help="check 40 rotor angles instead of rebuilding")
    ap.add_argument("--grid-dir", type=Path, help="override the supplied mesh/LT_nac for --gate")
    ap.add_argument("--ranks", type=int, default=16, help="MPI ranks for the gate")
    ap.add_argument("--run", action="store_true", help="execute the plan (default is read-only)")
    args = ap.parse_args(argv)
    try:
        run(args.release, args.out, gate=args.gate, grid_dir=args.grid_dir, ranks=args.ranks, execute=args.run)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
