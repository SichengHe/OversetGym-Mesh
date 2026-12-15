def wing_families(lib, call, ct, f, write, root):
    """Define and verify the CGNS FamilyBC nodes for the finite wings."""
    from cgnsutilities.cgnsutilities import BCSTANDARD, CGNSUSERDEFINEDTYPE
    wall = {"euler": "bcwallinviscid", "rans": "bcwallviscous"}[SETTINGS["equations"]]
    expected = {f"wing_{i+1}_wall": BCSTANDARD[wall] for i in range(SETTINGS["wings"])}
    expected.update(farfield=BCSTANDARD["bcfarfield"], overset=CGNSUSERDEFINEDTYPE)
    name = ct.create_string_buffer(33)
    index, count, kind = ct.c_int(), ct.c_int(), ct.c_int()
    if write:
        for family, value in expected.items():
            call(lib.cg_family_write, f, 1, family.encode(), ct.byref(index))
            call(lib.cg_fambc_write, f, 1, index, b"FamilyBC", value, ct.byref(count))
        # ADflow reads the user-defined BC name from the family itself.
        call(lib.cg_gopath, f, root + b"/overset")
        call(lib.cg_user_data_write, b"BCOverset")
        return
    call(lib.cg_nfamilies, f, 1, ct.byref(count))
    found = {}
    for i in range(1, count.value+1):
        call(lib.cg_family_read, f, 1, i, name, ct.byref(index), ct.byref(ct.c_int()))
        if index.value == 1:
            family = name.value.decode()
            call(lib.cg_fambc_read, f, 1, i, 1, name, ct.byref(kind))
            found[family] = kind.value
    if found != expected:
        raise ValueError("Unexpected wing boundary families")
    call(lib.cg_gopath, f, root + b"/overset")
    call(lib.cg_nuser_data, ct.byref(count))
    call(lib.cg_user_data_read, 1, name)
    if count.value != 1 or name.value != b"BCOverset":
        raise ValueError("Expected ADflow BCOverset tag on the overset family")


def blade_interfaces(blocks, assign=False):
    """Match a single O-grid and its two conforming end caps, independently of other bodies."""
    from cgnsutilities.cgnsutilities import B2B
    body, lo, hi = blocks
    ni, nj, nk = map(int, body.dims)
    expected = {b.name: [] for b in blocks}
    tol = 1.e-10 * np.ptp(body.coords[:, :, 0], axis=(0, 1)).max()

    def link(src, dst, here, there, transform):
        links = expected[src.name]
        source = np.array([*here, (1, nk)], dtype=np.int32)
        target = np.array([*there, (1, nk)], dtype=np.int32)
        # CGNS stores direction reversals on the donor side.
        for axis, donor in enumerate(transform):
            if source[axis, 0] > source[axis, 1]:
                source[axis] = source[axis, ::-1]
                target[abs(donor)-1] = target[abs(donor)-1, ::-1]
        links.append(B2B(f"interface_{len(links)}", dst.name, source, target,
                         np.array(transform, dtype=np.int32)))

    # Explicit ranges avoid ambiguous automated matches where the periodic
    # seam splits a short leading-edge connector into two one-cell patches.
    for i in (1, ni):
        j = ni+1-i
        link(body, body, [(i, i), (1, nj)], [(j, j), (1, nj)], (1, 2, 3))
    for cap, j, sign in ((lo, 1, -1), (hi, nj, 1)):
        a, b, k = map(int, cap.dims)
        r, m = b//2, ni//2
        if (a, b, k, ni) != (m-2*r+1, 2*r+1, nk, 2*m+1):
            raise ValueError(f"{cap.name}: inconsistent tip interface dimensions")
        v, w = (1, b) if sign == 1 else (b, 1)
        intervals = [
            ((1, 1+r), (1, 1), (r+1, v), (-2*sign, sign, 3)),
            ((1+r, m-r+1), (1, a), (v, v), (1, 2, 3)),
            ((m-r+1, m+r+1), (a, a), (v, w), (2*sign, -sign, 3)),
            ((m+r+1, ni-r), (a, 1), (w, w), (-1, -2, 3)),
            ((ni-r, ni), (1, 1), (w, r+1), (-2*sign, sign, 3)),
        ]
        for ii, ci, cj, transform in intervals:
            here, there = [ii, (j, j)], [ci, cj]
            inverse = [0]*3
            for axis, target in enumerate(transform, 1):
                inverse[abs(target)-1] = axis if target > 0 else -axis
            link(body, cap, here, there, transform)
            link(cap, body, there, here, inverse)

    def patch(b, bounds):
        # CGNS ranges are 1-based, inclusive and sometimes reversed.
        slices = tuple(slice(min(a, z)-1, max(a, z)) for a, z in bounds)
        flips = tuple(slice(None, None, -1 if a > z else 1) for a, z in bounds)
        return b.coords[slices][flips]

    def signature(links):
        return sorted((c.donorName, tuple(c.ptRange.ravel()), tuple(c.donorRange.ravel()), tuple(c.transform))
                      for c in links)

    donors = {b.name: b for b in blocks}
    for block in blocks:
        matched = expected[block.name]
        for link in matched:
            src = patch(block, link.ptRange)
            dst = patch(donors[link.donorName], link.donorRange).transpose(*(abs(link.transform)-1), 3)
            if src.shape != dst.shape or not np.allclose(src, dst, rtol=0., atol=tol):
                raise ValueError(f"{block.name}: seam or tip interface coordinates differ")
        if assign:
            block.B2Bs = matched
        elif signature(block.B2Bs) != signature(matched):
            raise ValueError(f"{block.name}: missing or inconsistent 1-to-1 interface")


def wing_boundaries(grid, assign=False):
    """Assign or verify all finite-wing interfaces, wall, overset and farfield faces."""
    from cgnsutilities.cgnsutilities import Boco, getPointRange
    blocks = {block.name: block for block in grid.blocks}
    wings = [f"wing_{i+1}" for i in range(SETTINGS["wings"])]
    suffixes = ("", "_tip_lo", "_tip_hi")
    parents = {w+s: w for w in wings for s in suffixes}
    if blocks.keys() != parents.keys() | {"background"} or len(blocks) != len(grid.blocks):
        raise ValueError("Unexpected wing block layout")
    for wing in wings:
        blade_interfaces([blocks[wing+s] for s in suffixes], assign)
    if blocks["background"].B2Bs:
        raise ValueError("Unexpected background 1-to-1 interface")
    for name, block in blocks.items():
        faces = ("farfield",)*6 if name == "background" else (parents[name]+"_wall", "overset")
        for face, family in enumerate(faces):
            points = np.asarray(getPointRange(face, block.dims), dtype=np.int32)
            if assign:
                block.addBoco(Boco(f"face_{face}", "familyspecified", points, family))
            if not any(b.internalType == "familyspecified" and b.family == family
                       and np.array_equal(b.ptRange, points) for b in block.bocos):
                raise ValueError(f"{name}: missing {family} BC on face {face}")
        if len(block.bocos) != len(faces):
            raise ValueError(f"{name}: unexpected boundary coverage")
