"""Export the 04F XV1 wall solution, record step 489 (rec09, timestep 0009).

Requires NumPy, h5py and, for the original ADF file, CGNS adf2hdf.
From the repository root, with the release viewer installed, run

    python3 tools/jetfoil_04f_surface.py ta_LT_nac_rec09_000_surf_Timestep0009.cgns \
        --viewer examples/installed/interactive.html --out wall-0489.bin

The viewer reads gzip-compressed OGF1. The little-endian count is followed by
three arrays in viewer quad order, excluding slices and layers. Pressure minus
freestream in Pa is int32, Cp times 50 is int16, and skin-friction coefficient
magnitude times 30000 is uint16. INT32_MIN masks a cell in all three arrays.
"""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import numpy as np

VIEWER = Path(__file__).resolve().parents[1] / "examples/installed/interactive.html"
ADF_SHA = "91ecb408c2c82e018b96379ee38efdc72ddee528393215bc7ed4e5739b950a4b"
SURFACE_SHA = "41adf56f45eaeaf3a981fee59dd0ef8adc814d17db81cacfae4733de3a9a428d"
GEOMETRY_SHA = "4442a8777390e7bc8583ef46e0085e65f6e71045eaa730951dacb76ac5a7f67d"
PARTS_SHA = "bedc57d38009c89621632fad0aa00e8f09a34fe17670c1b00d63b17120475bf9"
FIELDS = ("Pressure", "CoefPressure", "SkinFrictionX", "SkinFrictionY", "SkinFrictionZ", "Iblank")
COUNT, ACTIVE = 354372, 332388
MISSING = -(2**31)
P_INF, MACH = 101325., 0.03637020431468052
TOL = 1e-7  # metres, after float32 coordinate storage


def viewer_parts(path):
    page = path.read_text(encoding="utf-8")
    match = re.search(r'<script id="payload" type="application/json">([^<]+)</script>', page)
    if not match:
        raise ValueError("Expected the 04F interactive viewer payload")
    data = json.loads(match[1])
    raw = gzip.decompress(base64.b64decode(data["data"], validate=True))
    parts = json.dumps(data["parts"], separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != GEOMETRY_SHA or hashlib.sha256(parts).hexdigest() != PARTS_SHA:
        raise ValueError("Unexpected 04F viewer coordinates or part order")
    # Right-hand rotation about +y. Segment 09 begins at 240 degrees.
    angle = np.deg2rad(240.0 - 9 * 0.5)
    c, s = np.cos(angle), np.sin(angle)
    rotation = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    offset, walls = 0, []
    for kind, _, ni, nj in data["parts"]:
        xyz = np.frombuffer(raw, "<f4", 3 * ni * nj, offset).reshape(ni, nj, 3)
        offset += xyz.nbytes
        if kind.endswith("Slice") or kind == "layers":
            continue
        walls.append(xyz @ rotation.T if kind in ("rotor", "rDrum") else xyz)
    return walls


def trim(values, rind, shape):
    # CGNS stores (i-low, i-high, j-low, j-high). HDF5 reverses the axes.
    a, b, c, d = map(int, rind)
    if min(a, b, c, d) < 0:
        raise ValueError("Negative CGNS rind")
    cells = values[c:values.shape[0] - d, a:values.shape[1] - b].T
    if cells.shape != shape:
        raise ValueError("Cell count disagrees with CGNS patch geometry")
    return cells


def patches(base):
    ref = base["ReferenceState"]
    if (ref["Pressure/ data"][0] != P_INF or not np.isclose(ref["Mach/ data"][0], MACH)
            or base["DataClass/ data"][:].tobytes() != b"NormalizedByDimensional"
            or base["UnsteadyInfo/ data"][:].tobytes() != b"Unsteady time step 9, physical time 7.70644E-03 seconds"):
        raise ValueError("Wrong timestep or freestream reference")
    # HDF5 metadata can vary by converter. Hash the ordered numeric arrays,
    # including all rind values and coordinates, rather than HDF5 file layout.
    digest = hashlib.sha256()
    for name in sorted(n for n, z in base.items() if z.attrs.get("label") == b"Zone_t"):
        zone = base[name]
        digest.update(name.encode("ascii") + b"\0")

        def read(key, dtype="<f4"):
            a = zone[key + "/ data"][:].astype(dtype, copy=False)
            digest.update(np.asarray(a.shape, dtype="<u4").tobytes())
            digest.update(a.tobytes())
            return a

        if zone["Flow solution/GridLocation/ data"][:].tobytes() != b"CellCenter":
            raise ValueError(f"Expected cell-centred data on {name}")
        xyz = np.stack([read("GridCoordinates/Coordinate" + k).T for k in "XYZ"], axis=-1)
        rind = read("Flow solution/Rind", "<i4")
        shape = (xyz.shape[0] - 1, xyz.shape[1] - 1)
        values = np.stack([trim(read("Flow solution/" + k), rind, shape) for k in FIELDS], axis=-1)
        yield xyz, values
    if digest.hexdigest() != SURFACE_SHA:
        raise ValueError("Unexpected 04F wall solution SHA-256")


def match_walls(walls, surfaces):
    """Fit entire structured patches so coincident drum cells retain their own data."""
    nodes = np.concatenate([wall.reshape(-1, 3) for wall in walls])
    offsets = np.cumsum([0] + [part.size // 3 for part in walls])
    order = nodes[:, 0].argsort()
    x = nodes[order, 0].astype(float)
    masks = [np.zeros((len(a) - 1, a.shape[1] - 1), dtype=bool) for a in walls]
    arrays = [np.empty((*mask.shape, len(FIELDS)), dtype=np.float32) for mask in masks]
    for xyz, values in surfaces:
        # The viewer stores the same i,j directions as the native PointRange.
        # Anchor at the first node, then verify every quad corner in the patch.
        lo, hi = np.searchsorted(x, float(xyz[0, 0, 0]) + np.array([-TOL, TOL]))
        starts = order[lo:hi]
        matches = []
        for index in starts[np.all(abs(nodes[starts] - xyz[0, 0]) <= TOL, axis=1)]:
            k = np.searchsorted(offsets, index, side="right") - 1
            i, j = divmod(index - offsets[k], walls[k].shape[1])
            region = walls[k][i:i + len(xyz), j:j + xyz.shape[1]]
            if region.shape == xyz.shape and np.all(np.linalg.norm(region - xyz, axis=2) <= TOL):
                matches.append((k, i, j))
        if not matches:
            continue  # The viewer shows a subset of the original wall patches.
        if len(matches) != 1:
            raise ValueError("Ambiguous structured wall patch")
        k, i, j = matches[0]
        cells = np.s_[i:i + len(values), j:j + values.shape[1]]
        if masks[k][cells].any():
            raise ValueError("Two source cells map to the same viewer quad")
        masks[k][cells] = True
        arrays[k][cells] = values
    if not all(mask.all() for mask in masks):
        raise ValueError("Unmatched viewer quads")
    return np.concatenate([a.reshape(-1, len(FIELDS)) for a in arrays])


def pack(values):
    keep = np.isin(values[:, 5], [-1, 1])
    active = values[keep, :5].astype(float)
    if not np.isfinite(active).all():
        raise ValueError("Nonfinite active wall solution")
    p, cp = active[:, :2].T
    if not np.allclose(p - 1, 0.7 * MACH**2 * cp, rtol=0, atol=1e-7):
        raise ValueError("Pressure and CoefPressure disagree with the freestream")

    def column(raw, dtype, fill=0):
        rounded = np.rint(raw)
        limits = np.iinfo(dtype)
        if np.any(rounded > limits.max) or np.any(rounded < limits.min + (fill == MISSING)):
            raise ValueError(f"Field exceeds {dtype} range")
        result = np.full(len(values), fill, dtype=dtype)
        result[keep] = rounded
        return result.tobytes()

    return (struct.pack("<4sI", b"OGF1", len(values)) +
            column((p - 1) * P_INF, "<i4", MISSING) +
            column(cp * 50, "<i2") +
            column(np.linalg.norm(active[:, 2:], axis=1) * 30000, "<u2"))


def export(source, viewer, out):
    import h5py
    if out.resolve() in (source.resolve(), viewer.resolve()):
        raise ValueError("Use a separate output file")
    sha = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
    print("Source SHA-256", sha.hexdigest())
    walls = viewer_parts(viewer)
    with tempfile.TemporaryDirectory() as tmp:
        path = source
        if not h5py.is_hdf5(source):
            if sha.hexdigest() != ADF_SHA:
                raise ValueError("Expected the original 04F rec09 timestep 0009 CGNS file")
            path = Path(tmp) / "surface.cgns"
            subprocess.run(["adf2hdf", source.resolve(), path], check=True)
        with h5py.File(path, "r") as f:
            values = match_walls(walls, patches(f["BaseSurfaceSol"]))
    if len(values) != COUNT or np.isin(values[:, 5], [-1, 1]).sum() != ACTIVE:
        raise ValueError("Unexpected 04F wall cell count or blanking mask")
    blob = gzip.compress(pack(values), compresslevel=9, mtime=0)
    out.write_bytes(blob)
    print(f"{out} · {len(blob):,} bytes · {ACTIVE:,}/{COUNT:,} active wall cells")
    print("Output SHA-256", hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("--viewer", type=Path, default=VIEWER)
    parser.add_argument("--out", type=Path, default=Path("wall-0489.bin"))
    options = parser.parse_args()
    export(options.source, options.viewer, options.out)
