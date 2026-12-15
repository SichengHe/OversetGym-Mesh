"""Pack the 16 saved 04F surface frames for the Cp time slider.

Usage: python3 tools/jetfoil_04f_passage.py /path/to/one_blade_passage_surfaces
The web viewer already has step 489 in its two static field files. Each entry
here holds the difference from the previous quantized Cp in signed 16-bit
units (1/50), with -32768 for a blank. The differences wrap modulo 65536.
"""
from pathlib import Path
import argparse
import gzip
import hashlib
import struct
import subprocess
import tempfile

import h5py
import numpy as np
import jetfoil_04f_surface as wall

CELLS = wall.COUNT + wall.JOIN_COUNT
BLANK = -32768
FIRST, LAST = 9, 24
SERIES_SHA = "82603147a3dcca488a4eab287edc4f17b91ac9cca58fd494d742f9068c5a2def"


def frame(path, step, reference):
    with h5py.File(path, "r") as f:
        zones = wall.patches(f["BaseSurfaceSol"], step)
    groups = wall.split_joins(zones)
    base = wall.match_walls(wall.viewer_parts(wall.VIEWER, step), zones.values())
    rows = [base]
    # Every extra sheet is already in world coordinates at frame 489.
    # The rotor roots, shrouds and inner drum rotate with the rotor row.
    angle = np.deg2rad(-0.5 * (step - FIRST))
    c, s = np.cos(angle), np.sin(angle)
    rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    for _, name, copies in groups:
        for k, (xyz, values) in enumerate(copies):
            if step == FIRST:
                reference[name, k] = xyz
            expected = reference[name, k]
            if name.startswith("Rotor "):
                expected = expected @ rot.T
            if xyz.shape != expected.shape or not np.all(np.linalg.norm(xyz - expected, axis=2) < wall.TOL):
                raise ValueError(f"Misaligned {name} {k} at step {step}")
            rows.append(values.reshape(-1, len(wall.FIELDS)))
    data = np.concatenate(rows)
    if len(data) != CELLS:
        raise ValueError("Unexpected number of cells")
    # Reuse the snapshot's unit, range and freestream checks.
    blob = wall.pack(data)
    cp = np.frombuffer(blob, "<i2", CELLS, 8 + 4 * CELLS).copy()
    active = np.isin(data[:,5], [-1, 1])
    if np.any(cp[active] == BLANK):
        raise ValueError("Active Cp conflicts with mask")
    cp[~active] = BLANK
    return cp


def encode(series):
    if series.shape != (LAST - FIRST + 1, CELLS) or series.dtype != np.dtype("<i2"):
        raise ValueError("Unexpected Cp series dimensions or precision")
    delta = np.diff(series, axis=0)
    # Byte shuffle lets gzip compress long runs of small temporal changes.
    planes = delta.view("u1").reshape(LAST-FIRST, CELLS, 2).transpose(0,2,1)
    header = struct.pack("<4sIII", b"OCP1", CELLS, 489, len(series))
    return gzip.compress(header + planes.tobytes(), compresslevel=6, mtime=0)


def export(directory, dest):
    if dest.suffix != ".bin":
        raise ValueError("Use a separate .bin output file")
    frames, reference = [], {}
    for step in range(FIRST, LAST+1):
        source = directory / f"ta_LT_nac_rec09_000_surf_Timestep{step:04}.cgns"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "wall.h5"
            subprocess.run(["adf2hdf", source.resolve(), path], check=True)
            values = frame(path, step, reference)
        print(f"Record {480+step}: {(values != BLANK).sum():,} active cells", flush=True)
        frames.append(values)
    series = np.stack(frames)
    if hashlib.sha256(series.tobytes()).hexdigest() != SERIES_SHA:
        raise ValueError("The Cp data or overset masks differ from the recorded 04F run")
    blob = encode(series)
    dest.write_bytes(blob)
    print(f"{dest} · {len(blob):,} bytes · SHA-256 {hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, default=Path("cp-0489-0504.bin"))
    opt = parser.parse_args()
    export(opt.directory, opt.out)
