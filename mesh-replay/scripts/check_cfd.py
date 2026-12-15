"""Read-only CFD preflight for MeshReplay MACH runs. No flow solve or hole cutting."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from mesh import CASES, recipe


def coverage(blocks):
    """Count quads covered zero or multiple times by BC or 1-to-1 PointRanges."""
    gaps, overlaps = {}, {}
    boundaries = Counter()
    links = 0
    for block in blocks:
        dims = np.asarray(block.dims)
        if dims.shape != (3,) or np.any(dims < 2):
            raise ValueError(f"{block.name}: expected a structured 3D volume")
        used = {(a, s): np.zeros(np.delete(dims-1, a), dtype=np.int32)
                for a in range(3) for s in (0, 1)}
        links += len(block.B2Bs)
        boundaries.update(b.family or b.internalType for b in block.bocos)
        for record in [*block.B2Bs, *block.bocos]:
            # A partial range indexes vertices, inclusive and possibly reversed.
            r = np.asarray(record.ptRange)
            if r.shape != (3, 2) or r.dtype.kind not in "iu" or np.any(r < 1) or np.any(r > dims[:, None]):
                raise ValueError(f"{block.name}: invalid PointRange {r}")
            fixed = np.flatnonzero(r[:, 0] == r[:, 1])
            if len(fixed) != 1 or r[fixed[0], 0] not in (1, dims[fixed[0]]):
                raise ValueError(f"{block.name}: PointRange is not on an outer face {r}")
            axis = fixed[0]
            face = used[axis, int(r[axis, 0] == dims[axis])]
            patch = np.delete(np.sort(r, axis=1), axis, axis=0)
            face[tuple(slice(a-1, b-1) for a, b in patch)] += 1
        for (axis, side), counts in used.items():
            key = f"{block.name}/{'ijk'[axis]}{'Max' if side else 'Min'}"
            for issues, mask in ((gaps, counts == 0), (overlaps, counts > 1)):
                if mask.any():
                    issues[key] = int(mask.sum())
    return dict(bc_count=sum(boundaries.values()), boundary_labels=dict(boundaries),
                directed_1to1=links, uncovered_faces=len(gaps), multiply_assigned_faces=len(overlaps),
                uncovered_quads=gaps, multiply_assigned_quads=overlaps)


def check_frame(path, frame, manifest, code, overlap=False):
    from cgnsutilities.cgnsutilities import readGrid

    settings = manifest["settings"]
    case = settings["case"]
    members = {b["name"]: b["group"] for b in manifest["blocks"]}
    if not path.is_file():
        raise ValueError(f"Missing CGNS file {path}")
    code["cgns_tags"](path, members)
    grid = readGrid(str(path))
    zones = {b.name: b.coords for b in grid.blocks}
    if len(zones) != len(grid.blocks) or zones.keys() != members.keys():
        raise ValueError("Unexpected or duplicate zone names")
    if code["coordinate_digest"](zones.items()) != frame["cgns_coordinates_sha256"]:
        raise ValueError("CGNS coordinate digest differs from the manifest")
    result = dict(file=str(path), phase=frame["phase"], case=case, zones=len(zones),
                  cells=sum(int(np.prod(np.subtract(x.shape[:3], 1))) for x in zones.values()),
                  **coverage(grid.blocks))
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        quality = {n: code["quality_metrics"](x) for n, x in zones.items()}
    result["min_scaled_jacobian"] = min(q["min_scaled_jacobian"] for q in quality.values())
    problems = []
    if any(q["min_scaled_jacobian"] <= 0 or q["min_corner_determinant_m3"] <= 0 for q in quality.values()):
        problems.append("nonpositive corner Jacobian")
    if not result["bc_count"]:
        problems.append("no boundary conditions")
    if result["uncovered_faces"]:
        problems.append("incomplete face coverage")
    if result["multiply_assigned_faces"]:
        problems.append("duplicate face coverage")

    # Reuse the same seam, family and closure checks used in the generator.
    if case == "installed":
        code["component_parents"](settings, manifest["blocks"])
        code["installed_interfaces"](grid)
        result["topology"] = code["wall_topology"](settings, zones)
    elif case == "gust":
        code["wing_boundaries"](grid)
        result["topology"] = code["wing_topology"](settings, zones)
    elif code["cylinder_euler"]():
        code["cylinder_boundaries"](grid)
    elif case == "surface" and settings["closed"]:
        result["topology"] = code["surface_topology"]([x[:, :, 0] for x in zones.values()])

    if overlap:
        from cfd_overlap import screen
        result["screen"] = screen(path.parent, zones, frame, settings, code)
    result["blockers"] = problems
    result["overset_assembly_pending"] = settings["overset"]
    return result


def check_run(path, overlap=False):
    """Check one snapshot or every saved snapshot named by one run manifest."""
    run = path if path.is_dir() else path.parent
    # LT_nac is an external ADF grid with native viscous wall families.
    # Its report replaces the internal MeshReplay motion tags here.
    from jetfoil_04f import CGNS, audit, check
    if (run / CGNS).is_file() and (path.is_dir() or path.name == CGNS):
        if (run/'manifest.json').exists():
            result = check(run)
        else:
            result = audit(run.resolve(),original=(run/'overset_gate').is_dir())
        result["file"] = str(run/CGNS)
        yield result
        return
    manifest = json.loads((run / "manifest.json").read_text())
    settings = manifest["settings"]
    if settings["case"] not in CASES or settings["backend"] != "mach":
        raise ValueError("Expected a MeshReplay MACH run")
    frames = manifest["snapshots"]
    names = [f["cgns"] for f in frames]
    if not frames or len(frames) != settings["frames"] or len(set(names)) != len(names):
        raise ValueError("Missing or duplicate snapshots in manifest")
    if not path.is_dir() and path.name not in names:
        raise ValueError(f"Snapshot {path} is not listed in the run manifest")
    # Execute only the repository's own templates. Never import a supplied replay.py.
    code = {"__name__": "cfd_preflight", "__file__": __file__}
    exec(recipe(settings["case"], "mach"), code)
    code["SETTINGS"] = settings
    for frame in frames:
        name = frame["cgns"]
        if Path(name).name != name or not name.endswith(".cgns"):
            raise ValueError("Expected a local CGNS snapshot filename")
        if path.is_dir() or path.name == name:
            yield check_frame(run / name, frame, manifest, code, overlap)


def summary(r):
    status = "BLOCKED" if r["blockers"] else "CHECKED"
    line = (f"{status} {r['file']}  zones={r['zones']}  cells={r['cells']}  "
            f"Jmin={r['min_scaled_jacobian']:.6g}  BC={r['bc_count']}  1to1={r['directed_1to1']}  "
            f"uncovered_faces={r['uncovered_faces']}  duplicate_faces={r['multiply_assigned_faces']}")
    if "screen" in r:
        s = r["screen"]
        line += f"  Cartesian_misses={s['cartesian_misses']}/{s['screened']}"
        if "no_complete_box" in s:
            line += f"  no_box={s['no_complete_box']}/{s['screened']}"
    if "recorded_gates" in r:
        data = r["recorded_gates"]
        line += f"  supplied_gates={data['positions']} max_final_orphans={data['max_final_orphans']}"
    notes = list(r["blockers"])
    if r["overset_assembly_pending"]:
        notes.append("no local donor search" if "recorded_gates" in r else "solver donor search pending")
    return line + ("  " + ", ".join(notes) if notes else "")


def main():
    parser = argparse.ArgumentParser(prog="mesh check-cfd", description=__doc__,
                                     epilog="0 static checks passed, 1 blocked, 2 invalid input or failed verification.")
    parser.add_argument("paths", nargs="+", type=Path, help="run directory or one .cgns next to its manifest.json")
    parser.add_argument("--overlap", action="store_true", help="geometric screen for previews and wings. LT_nac always verifies its supplied gate logs")
    parser.add_argument("--json", action="store_true", help="emit full per-frame details as a JSON array")
    args = parser.parse_args()
    results = []
    try:
        for path in args.paths:
            for row in check_run(path, args.overlap):
                if not args.json:
                    print(summary(row), flush=True)
                results.append(row)
    except (ImportError, OSError, KeyError, TypeError, ValueError, FloatingPointError) as exc:
        parser.error(f"{path}: {exc}")
    if args.json:
        print(json.dumps(results, indent=2, allow_nan=False))
    return int(any(row["blockers"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
