"""Validate the installed fan's Plot3D snapshots and export selected k planes."""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import sys

import numpy as np


CASE = Path(__file__).resolve().parents[2] / "examples" / "installed-preview"
sys.path.insert(0, str(CASE.parents[1] / "mesh-replay" / "scripts"))
from installed_quality import BOXES, check_fairing_seams, component_parents, installed_sections
from section_caps import check_section_rim
sys.path.pop(0)


def read_grid(path, digest, blocks):
    """Return views on one contiguous frame, indexed by (i, j, k, xyz)."""
    with path.open("rb") as stream:
        check = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            check.update(chunk)
        if check.hexdigest() != digest:
            raise ValueError(f"Plot3D checksum mismatch in {path.name}")
        stream.seek(0)
        if int(stream.readline()) != len(blocks):
            raise ValueError(f"Wrong block count in {path.name}")
        for block in blocks:
            if list(map(int, stream.readline().split())) != block["shape"]:
                raise ValueError(f"Invalid dimensions for {block['name']} in {path.name}")
        values = np.fromfile(stream, dtype=np.float64, sep=" ")
    if not np.isfinite(values).all() or len(values) != sum(3*math.prod(b["shape"]) for b in blocks):
        raise ValueError(f"Invalid Plot3D coordinates in {path.name}")
    grids, offset = {}, 0
    for block in blocks:
        shape = block["shape"]
        stop = offset + 3*math.prod(shape)
        grids[block["name"]] = values[offset:stop].reshape(*shape, 3, order="F")
        offset = stop
    return grids


def verify_motion(blocks, ref, frame, phase):
    """Compare every node with a right-handed rotation about the shaft (+x)."""
    c, s = math.cos(math.tau * phase), math.sin(math.tau * phase)
    for block in blocks:
        name = block["name"]
        initial, current = ref[name], frame[name]
        if block["group"] == "rotor":
            x, y, z = np.moveaxis(initial, -1, 0)
            expected = np.stack((x, c*y - s*z, s*y + c*z), axis=-1)
            matches = np.allclose(current, expected, rtol=1.e-12, atol=1.e-14)
        else:
            matches = np.array_equal(current, initial)
        if not matches:
            raise ValueError(f"Unexpected motion of {name} at phase {phase}")


def tip_slice(ref, name):
    """Project the mid-chord grid lines of blade 01 onto the thickness/span plane."""
    blade, cap = ref[name], ref[name+"_tip"]
    i = (len(blade)-1)//4
    left, right = blade[i, -2:], blade[-1-i, -2:]
    end = cap[len(cap)//2]
    if not np.array_equal(left[-1], end[0]) or not np.array_equal(right[-1], end[-1]):
        raise ValueError(f"Broken mid-chord slice of {name}")
    origin = .5*(left[-1, 0]+right[-1, 0])
    width = right[-1, 0]-left[-1, 0]
    axes = np.array([width/np.linalg.norm(width), [0., 1., 0.]])
    return (1000.*(np.concatenate([left[:1], end, right[:1]])-origin) @ axes.T).tolist()


def first_cell_distances(frames):
    """Zone maxima before trimming. Rigid rotation preserves normal distances."""
    quality = frames[0]["quality"]
    names = ["rotor_01", "stator_01"]
    if "rotor_ring" in quality:
        names.append("rotor_ring")
    # The OGV cap lies inside the casing. Only show a rotor cap when the
    # topology check establishes positive blade-tip clearance in every frame.
    if all(s["wall_topology"].get("min_tip_gap_bound_m", 0.) > 0 for s in frames):
        names.append("rotor_01_tip")
    distances = {}
    for name in names:
        d = quality[name].get("first_cell_normal_max_m")
        if d is None or not math.isfinite(d) or d <= 0:
            raise ValueError(f"Missing or invalid first-cell normal distance for {name}")
        distances[name] = d
    return distances


def export(case):
    run = case / "run"
    data = json.loads((run / "manifest.json").read_text())
    cfg, blocks, frames = data["settings"], data["blocks"], data["snapshots"]
    rounded = cfg.get("streamlined", False)
    projected = cfg["rotor_pitch_ratio"] > 0
    def folder(rotor, fairing):
        return CASE / ("projected" if rotor else "") / ("streamlined" if fairing else "")
    if case != folder(projected, rounded):
        raise ValueError("Installed fan settings disagree with the viewer folder")
    def href(path):
        return Path(os.path.relpath(path, case)).as_posix()
    def link(other):
        return href(other/"interactive.html") if (other/"run"/"manifest.json").is_file() else None
    radius = cfg["radius"]
    if (cfg["case"] != "installed" or data["units"] != "m" or not math.isfinite(radius)
            or radius <= 0 or cfg["frames"] != 5 or len(frames) != 5):
        raise ValueError("Expected five installed fan snapshots in metres and a positive radius")
    if hashlib.sha256((case / "replay.py").read_bytes()).hexdigest() != data["script_sha256"]:
        raise ValueError("Replay script differs from the installed fan baseline")
    parents = component_parents(cfg, blocks)
    expected_edges = {"rotor": 0, "stator": 0}
    for block in blocks:
        if block["name"].endswith("_tip"):
            ni, nj, _ = block["shape"]
            expected_edges[block["group"]] += 2*(ni+nj-2)
    minima = dict.fromkeys(parents, math.inf)
    for i, snap in enumerate(frames):
        if snap["phase"] != i/4 or snap["file"] != f"mesh_{i:03d}.xyz":
            raise ValueError(f"Expected nominal quarter-turn sample {i}")
        topo, audit = snap["wall_topology"], snap["junctions"]
        initial = frames[0]["wall_topology"]
        if (not audit["min_adjacent_rotor_blade_distance_m"] > 0.
                or not np.allclose(topo["rotor_stagger_range_deg"], initial["rotor_stagger_range_deg"])
                or not np.allclose(topo["projected_chord_range_deg"], initial["projected_chord_range_deg"])
                or (cfg["rotor_pitch_ratio"] and not np.allclose(
                    topo["projected_chord_range_deg"], 360.*cfg["rotor_pitch_ratio"]/cfg["blades"]))):
            raise ValueError(f"Inconsistent rotor geometry in sample {i}")
        if (any(topo[k] for k in ("open_edges", "nonmanifold_edges", "winding_errors"))
                or topo["exact_tip_edges"] != expected_edges
                or topo.get("conforming_end_caps") != 2*(cfg["blades"]+cfg["vanes"]+2)
                or topo["closed_shells"] != cfg["blades"]+cfg["vanes"]+8+int(cfg["rotor_ring"])
                or audit["rotor_passages"] != (cfg["blades"] if cfg["rotor_ring"] else 0)
                or audit["through_passages"] != cfg["vanes"] or not audit["min_rotor_gap_m"] > 0.):
            raise ValueError(f"Invalid wall topology or rotor clearance in sample {i}")
        for key in ("surface", "masks"):
            if hashlib.sha256((run / audit[key]).read_bytes()).hexdigest() != audit[key+"_sha256"]:
                raise ValueError(f"Stale junction {key} in sample {i}")
        quality = snap["quality"]
        if quality.keys() != parents.keys():
            raise ValueError(f"Missing or unexpected quality entries at sample {i}")
        for name, metrics in quality.items():
            jac = metrics["min_scaled_jacobian"]
            if not math.isfinite(jac) or jac <= 0:
                raise ValueError(f"Invalid minimum Jacobian for {name} at sample {i}")
            minima[name] = min(minima[name], jac)
        if min(q["min_scaled_jacobian"] for q in quality.values()) != snap["min_scaled_jacobian"]:
            raise ValueError(f"Inconsistent quality summary at sample {i}")
        frame = read_grid(run / snap["file"], snap["sha256"], blocks)
        if rounded and (topo.get("exact_fairing_seams") != 26 or check_fairing_seams(cfg, frame) != 26):
            raise ValueError(f"Unverified centrebody seams in sample {i}")
        for name, lo, hi in installed_sections(cfg):
            check_section_rim(lo, frame[name][::-1, 0], frame[lo])
            check_section_rim(hi, frame[name][:, -1], frame[hi])
        if i == 0:
            ref = frame
        else:
            verify_motion(blocks, ref, frame, snap["phase"])
        del frame

    # Each level is a contiguous [i, j, xyz] array. Offsets are in floats.
    packed, entries, cells = bytearray(), [], 0
    for block in blocks:
        ni, nj, nk = block["shape"]
        name = block["name"]
        levels = [0, nk//2, nk-1] if name in BOXES else [0, nk-1]
        entries.append(dict(block, parent=parents[name], levels=levels, offset=len(packed)//4,
                            minJac=minima[name]))
        for k in levels:
            layer = np.asarray(ref[name][:, :, k] / radius, dtype="<f4", order="C")
            packed.extend(layer.tobytes())
        cells += (ni-1)*(nj-1)*(nk-1)
    sizing = None
    target = case / "yplus" / "run" / "manifest.json"
    if target.is_file():
        other = json.loads(target.read_text())
        design = other["yplus_design"]
        if (other["settings"] == dict(cfg, target_yplus=1., frames=1)
                and design and "XH1" in design["model"]
                and hashlib.sha256((target.parents[1]/"replay.py").read_bytes()).hexdigest() == other["script_sha256"]):
            sizing = dict(nu=design["nu_m2_s"], uTau=design["u_tau_m_s"],
                          peak=other["snapshots"][0]["wall_resolution"]["overall"]["estimated_max"],
                          distances=first_cell_distances(other["snapshots"]))
        else:
            raise ValueError(f"Stale or mismatched XH1 sizing grid in {target}")
    # Axial view. Compare each radial station's projected width with the
    # azimuthal pitch. This is a check on the illustrative planform only.
    blade = ref["rotor_01"][:, :, 0]
    polar = np.unwrap(np.arctan2(blade[..., 2], blade[..., 1]), axis=0)
    widths = np.degrees(np.ptp(polar, axis=0))
    tail = ref["tail"][:, :, 0]
    inlet_d = 2*np.linalg.norm(tail[0, 0, 1:])
    tail_length = ref["tail_end_0"][:, :, 0, 0].max()-tail[..., 0].min()
    if not np.isclose(tail_length, cfg["tail_length"]*radius, rtol=1.e-10, atol=1.e-13):
        raise ValueError("Centrebody length differs from the requested length")
    tail_ratio = float(tail_length/inlet_d)
    return dict(blocks=entries, positions=base64.b64encode(packed).decode("ascii"),
                radius=radius, cells=cells, minJac=min(minima.values()), frames=len(frames),
                minRotorGapMM=1000*min(s["junctions"]["min_rotor_gap_m"] for s in frames),
                minAdjacentMM=1000*min(s["junctions"]["min_adjacent_rotor_blade_distance_m"] for s in frames),
                chordMarginDeg=frames[0]["wall_topology"]["min_projected_overlap_deg"],
                blades=cfg["blades"], vanes=cfg["vanes"], farRadii=cfg["far_radii"],
                tipSlices={key: tip_slice(ref, key+"_01") for key in ("rotor", "stator")},
                firstCellNormalM=first_cell_distances(frames),
                sizing=sizing, banded=cfg["rotor_ring"], tailLength=cfg["tail_length"],
                tailRatio=tail_ratio, bladeWidthDeg=widths.tolist(),
                rotorPitchRatio=cfg["rotor_pitch_ratio"], compareHref=link(folder(not projected, rounded)),
                streamlined=rounded, shapeHref=link(folder(projected, not rounded)),
                cadHref=href(CASE.parents[1]/"media/jetfoil-cad-to-mesh.mp4"),
                fanHref=href(CASE/"installed.mp4"), collarHref=href(CASE.parents[1]/"media/airfoil-collar.mp4"),
                rotorStaggerRange=frames[0]["wall_topology"]["rotor_stagger_range_deg"],
                staggerDeg={"rotor": cfg["rotor_stagger_deg"], "stator": cfg["ogv_stagger_deg"]},
                scriptSha256=data["script_sha256"])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--projected", action="store_true")
    parser.add_argument("--streamlined", action="store_true")
    args = parser.parse_args()
    case = CASE/("projected" if args.projected else "")/("streamlined" if args.streamlined else "")
    args.output.write_text(json.dumps(export(case), separators=(",", ":"), allow_nan=False))
