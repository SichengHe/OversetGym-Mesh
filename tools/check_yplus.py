"""Check one ADflow HDF5 surface solution. Request 'yplus' and 'blank' in surfaceVariables.

ADflow writes zeros on nonviscous boundaries. Family-named zones carry no BC type,
so only MeshReplay wing walls and ADflow's unnamed viscous walls are selected by
default. Use --family for other known viscous families. Statistics count faces
equally. They describe one saved solution and do not establish convergence.
"""
import argparse
import json
import re

import numpy as np


def wall_values(zone):
    """Read physical cell centres only. CGNS (i,j) arrays appear as (j,i) in h5py."""
    def field(name):
        path = "Flow solution/" + name + "/ data"
        if path not in zone:
            raise ValueError(f"{zone.name}: missing {name}. Include 'yplus' and 'blank' in surfaceVariables.")
        return zone[path]

    size = zone[" data"][()]
    if size.shape != (3, 2) or size.dtype.kind not in "iu" or np.any(size[1] <= 0):
        raise ValueError(f"{zone.name}: expected a structured 2D surface zone")
    ni, nj = map(int, size[1])
    if field("GridLocation")[()].tobytes().rstrip(b"\x00 ") != b"CellCenter":
        raise ValueError(f"{zone.name}: expected CellCenter solution")
    rind = field("Rind")[()]
    if rind.shape != (4,) or rind.dtype.kind not in "iu" or np.any(rind < 0):
        raise ValueError(f"{zone.name}: invalid Rind")
    il, ih, jl, jh = map(int, rind)

    def core(name):
        data = field(name)
        if data.shape != (jl+nj+jh, il+ni+ih) or data.dtype.kind not in "fiu":
            raise ValueError(f"{zone.name}: invalid {name} shape or type for zone and Rind")
        return data[jl:jl+nj, il:il+ni]

    yplus = core("YPlus")
    blank = core("Iblank")
    if not np.all(np.isfinite(blank) & (blank <= 1) & (blank == np.floor(blank))):
        raise ValueError(f"{zone.name}: invalid Iblank")
    active = yplus[blank == 1]
    if not np.all(np.isfinite(active) & (active >= 0)):
        raise ValueError(f"{zone.name}: invalid YPlus on active wall faces")
    return active, yplus.size - active.size


def check_yplus(path, target=1., families=()):
    import h5py

    if not np.isfinite(target) or target <= 0:
        raise ValueError("Target must be finite and positive")
    if not h5py.is_hdf5(path):
        raise ValueError(f"{path}: expected HDF5 CGNS. Convert ADF with cgnsconvert -h INPUT OUTPUT.")

    def stats(values, blanked):
        return dict(active=values.size, blanked=blanked, peak=float(values.max()) if values.size else None,
                    p95=float(np.percentile(values, 95)) if values.size else None,
                    above_target=int(np.count_nonzero(values > target)))

    # The ADflow writer appends a 1-based zone number directly to the family.
    patterns = [re.escape(f) for f in families] or [r"wing_[1-9]\d*_wall", r"NSWall(?:Adiabatic|Isothermal)BCZone"]
    zones, skipped, samples = {}, [], []
    missing = set(families)
    with h5py.File(path, "r") as file:
        bases = [g for g in file.values() if g.attrs.get("label") == b"CGNSBase_t"]
        if len(bases) != 1 or not np.array_equal(bases[0][" data"][()], [2, 3]):
            raise ValueError("Expected one 2D ADflow surface base")
        for name, zone in bases[0].items():
            if zone.attrs.get("label") != b"Zone_t":
                continue
            matches = [i for i, p in enumerate(patterns) if re.fullmatch(p + r"[1-9]\d*", name)]
            if not matches:
                skipped.append(name)
                continue
            if families:
                missing.difference_update(families[i] for i in matches)
            active, blanked = wall_values(zone)
            zones[name] = stats(active, blanked)
            samples.append(active)
    if missing:
        raise ValueError("Missing viscous wall families: " + ", ".join(sorted(missing)))
    if not samples:
        raise ValueError("No recognized viscous walls. Use --family NAME for a known viscous family.")
    if not any(x.size for x in samples):
        raise ValueError("No active viscous wall faces")
    total = stats(np.concatenate(samples), sum(s["blanked"] for s in zones.values()))
    return dict(target=target, zones=zones, total=total, skipped_zones=skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Exit 0 within target, 1 above target, 2 invalid input.")
    parser.add_argument("path", help="ADflow *_surf.cgns (HDF5)")
    parser.add_argument("--target", type=float, default=1., help="maximum desired y+ (default 1)")
    parser.add_argument("--family", action="append", default=[], help="select only this viscous family, repeatable")
    args = parser.parse_args()
    try:
        report = check_yplus(args.path, args.target, args.family)
    except (ImportError, OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))
    return int(report["total"]["above_target"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
