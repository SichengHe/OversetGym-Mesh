# These functions travel with the generated script, including in a MACH image.
def mach_cartesian(ranges):
    from cgnsutilities.cgnsutilities import simpleCart
    lo, hi, nodes = zip(*ranges)
    # At mgcycle=1 simpleCart uses floor(length / dh) + 1 cells.
    dh = [(b-a)/(n-1.5) for a, b, n in ranges]
    grid, _ = simpleCart(list(lo), list(hi), dh, 0., 0, [], 1, None)
    if grid.shape[:3] != nodes:
        raise ValueError("Unexpected simpleCart dimensions")
    return grid


CYLINDER_BCS = [(0, "bcwallinviscid", "body_wall"), (1, "bcfarfield", "farfield"),
                (4, "bcsymmetryplane", "span_low"), (5, "bcsymmetryplane", "span_high")]


def cylinder_families(lib, call, ct, f, write):
    from cgnsutilities.cgnsutilities import BCSTANDARD
    count, index, bc = ct.c_int(), ct.c_int(), ct.c_int()
    found = {}
    for _, kind, name in CYLINDER_BCS:
        if write:
            call(lib.cg_family_write, f, 1, name.encode(), ct.byref(index))
            call(lib.cg_fambc_write, f, 1, index, b"FamilyBC", BCSTANDARD[kind], ct.byref(bc))
    call(lib.cg_nfamilies, f, 1, ct.byref(count))
    for i in range(1, count.value + 1):
        family, label = ct.create_string_buffer(33), ct.create_string_buffer(33)
        call(lib.cg_family_read, f, 1, i, family, ct.byref(index), ct.byref(ct.c_int()))
        if index.value == 1:
            call(lib.cg_fambc_read, f, 1, i, 1, label, ct.byref(bc))
            found[family.value.decode()] = bc.value
    if found != {name: BCSTANDARD[kind] for _, kind, name in CYLINDER_BCS}:
        raise ValueError("Unexpected Euler boundary families")


def cylinder_boundaries(grid, assign=False):
    """One closed O-grid. Only this topology is passed to the Euler example."""
    from cgnsutilities.cgnsutilities import Boco, getPointRange
    if len(grid.blocks) != 1 or grid.blocks[0].name != "cylinder":
        raise ValueError("Expected one cylinder block")
    block = grid.blocks[0]
    ranges = [np.asarray(getPointRange(f, block.dims), dtype=np.int32) for f in range(6)]
    if assign:
        grid.connect(tol=1.e-9)
        for f, _, name in CYLINDER_BCS:
            block.addBoco(Boco(name, "familyspecified", ranges[f], name))
    if len(block.bocos) != 4 or len(block.B2Bs) != 2:
        raise ValueError("Incomplete cylinder boundary coverage")
    for f, _, name in CYLINDER_BCS:
        if not any(b.internalType == "familyspecified" and b.family == name and np.array_equal(b.ptRange, ranges[f])
                   for b in block.bocos):
            raise ValueError("Missing cylinder boundary " + name)
    for f, donor in ((2, 3), (3, 2)):
        if not any(c.donorName == block.name and np.array_equal(c.ptRange, ranges[f])
                   and np.array_equal(c.donorRange, ranges[donor]) and np.array_equal(c.transform, [1,2,3])
                   for c in block.B2Bs):
            raise ValueError("Missing reciprocal cylinder seam")
    if not np.allclose(block.coords[0], block.coords[-1], rtol=0, atol=1.e-9):
        raise ValueError("Cylinder seam coordinates differ")


def prepare_mach(p, blocks, work, info):
    """Use one reference mesh for identical wings and a joint warp for imported patches."""
    info["volume_mesher"] = "pyHyp"
    if any(name == "background" for name, _, _ in blocks):
        info["background_mesher"] = "cgnsutilities.simpleCart"
    if p["case"] == "cylinder" and not p["overset"]:
        info["boundary_profile"] = "cylinder_euler"
        info["connectivity"] = "reciprocal i seam, inviscid wall, farfield, two span symmetry planes"
    if p["case"] not in ("gust", "surface") or not (p["bend"] or p["twist_deg"]):
        return None

    import idwarp
    from mpi4py import MPI
    from cgnsutilities.cgnsutilities import Block, Grid, readGrid
    info["idwarp"] = idwarp.__version__
    info["deformation"] = "IDWarp from k=0 wall displacements"
    zones = [b for b in blocks if b[1] == "flight_0"] if p["case"] == "gust" else blocks
    grid, pts, faces = Grid(), [], []
    offset = 0
    for name, _, ref in zones:
        grid.addBlock(Block(name, np.asarray(ref.shape[:3], dtype=np.int32), ref))
        ni, nj = ref.shape[:2]
        pts.append(ref[:, :, 0].reshape(-1, 3))
        ids = np.arange(ni * nj, dtype=np.int32).reshape(ni, nj) + offset
        faces.append(np.stack([ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]], -1).reshape(-1, 4))
        offset += ni * nj
    source = work / "idwarp_reference.cgns"
    target = work / "idwarp_current.cgns"
    grid.writeToCGNS(str(source))
    warper = idwarp.USMesh(options={"gridFile": str(source), "fileType": "CGNS", "symmetryPlanes": []},
                            comm=MPI.COMM_SELF)
    quads = np.vstack(faces)
    warper.setSurfaceDefinition(np.vstack(pts), quads.ravel(), np.full(len(quads), 4, dtype=np.int32))

    def warp(walls):
        warper.setSurfaceCoordinates(np.vstack([w.reshape(-1, 3) for w in walls]))
        warper.warpMesh()
        warper.writeGrid(str(target))
        warped = {b.name: b.coords.copy() for b in readGrid(str(target)).blocks}
        target.unlink()
        volumes = [warped[name] for name, _, _ in zones]
        for wall, volume in zip(walls, volumes):
            if not np.allclose(volume[:, :, 0], wall, rtol=1e-9, atol=1e-10):
                raise ValueError("IDWarp did not reproduce the prescribed surface coordinates")
        return volumes

    return warp
