def trimmed_walls(p, shells, zones, checks=None):
    """Boolean union within each assembly. Keep the casing passage open."""
    import manifold3d as m

    def solid(name, vertices, faces):
        obj = m.Manifold(m.Mesh64(np.ascontiguousarray(vertices, dtype=np.float64),
                                  np.ascontiguousarray(faces, dtype=np.uint64)))
        if obj.status() != m.Error.NoError or obj.volume() <= 0:
            raise ValueError(f"Invalid wall solid {name}: {obj.status()}")
        return obj

    def union(group):
        return m.Manifold.batch_boolean(group, m.OpType.Add)

    parts = {name: solid(name, *mesh) for name, mesh in shells.items()}
    tips = np.concatenate([x[:, :, 0].reshape(-1, 3) for n, x in zones.items()
                           if n.startswith("stator_") and n.endswith("_tip")])
    if not np.all(np.asarray(parts["duct"].winding_number(tips)) == 1):
        raise ValueError("Partial or missing OGV tip contact with the duct")
    passages = p["blades"] if p["rotor_ring"] else 0
    if p["rotor_ring"]:
        rotor_tips = np.concatenate([x[:, :, 0].reshape(-1, 3) for n, x in zones.items()
                                     if n.startswith("rotor_") and n.endswith("_tip")])
        if not np.all(np.asarray(parts["rotor_ring"].winding_number(rotor_tips)) == 1):
            raise ValueError("Partial or missing rotor tip contact with the rotating ring")
    outer = {"duct", "port", "starboard", "wing", "cowl"}
    for plate in ("port", "starboard"):
        for foil in ("wing", "cowl"):
            joint = parts[plate] ^ parts["duct"] ^ parts[foil]  # intersection
            if joint.status() != m.Error.NoError or joint.volume() <= 0:
                raise ValueError(f"Open triple junction at duct / {plate} / {foil}")
    blades = [s for n, s in parts.items() if n.startswith(("rotor_", "stator_"))
              and n.split("_")[1].isdigit()]
    if len(union(blades).decompose()) != len(blades):
        raise ValueError("Intersecting blades or vanes")
    if checks is not None and p["blades"] > 1:
        # These are full untrimmed blades, so buried portions are included.
        rows = [parts[f"rotor_{i+1:02d}"] for i in range(p["blades"])]
        separation = min(a.min_gap(b, 3.*p["radius"]) for a,b in zip(rows, rows[1:]+rows[:1]))
        if separation <= 0:
            raise ValueError("Adjacent rotor blades intersect or touch")
        checks["min_adjacent_rotor_blade_distance_m"] = float(separation)
    housing = union([s for n, s in parts.items() if n in outer])
    centre = union([s for n, s in parts.items() if n not in outer])
    for name, obj, genus in (("housing", housing, 1), ("centre", centre, passages)):
        if (obj.status() != m.Error.NoError or len(obj.decompose()) != 1
                or obj.genus() != genus or obj.volume() <= 0):
            raise ValueError(f"{name}: disconnected part, unintended tunnel or sealed flow passage")
    # All stator tips must end inside the duct. A single detached vane
    # changes the number of through passages, even if every shell is closed.
    rotor = union([s for n, s in parts.items() if n.startswith("rotor_") or n == "hub"])
    gap = rotor.min_gap(housing, p["radius"])
    if gap <= 0:
        raise ValueError("Rotating assembly in contact with casing")
    skin = centre + housing
    if (skin.status() != m.Error.NoError or len(skin.decompose()) != 1
            or skin.genus() != p["vanes"]+passages):
        raise ValueError("Unexpected passage count after joining OGVs to the duct")
    return skin, gap


def cell_centres(grid):
    """Average of the eight corners, in the original CGNS i,j,k order."""
    centres = grid
    for axis in range(3):
        a = np.moveaxis(centres, axis, 0)
        centres = np.moveaxis(.5*(a[:-1]+a[1:]), 0, axis)
    return centres


def cartesian_probe(zones, inside):
    """Screen two outer wall layers for complete Cartesian cell-centre stencils.

    This intentionally ignores other body donors and overset priorities. Even a
    complete stencil can cross a thin wall or include a later fringe cell.
    """
    points = []
    for name, grid in zones.items():
        if name not in BOXES:
            centres = cell_centres(grid[:, :, -3:])
            points.append(centres[~inside[name][:, :, -2:]])
    points = np.concatenate(points)
    total = len(points)
    candidates = {}
    for name in ("passage", "core", "background"):
        grid = cell_centres(zones[name])
        start = grid[0, 0, 0]
        step = (grid[-1, -1, -1]-start)/(np.array(grid.shape[:3])-1)
        lo = np.floor((points-start)/step).astype(int)
        ok = np.all((lo >= 0) & (lo+1 < grid.shape[:3]), axis=1)
        selected = np.flatnonzero(ok)
        for offset in np.ndindex(2, 2, 2):
            ok[selected] &= ~inside[name][tuple((lo[selected]+offset).T)]
        candidates[name] = int(ok.sum())
        points = points[~ok]
    return dict(outer_two_layer_centres=total, first_complete_stencil=candidates,
                no_complete_cartesian_stencil=len(points))


def audit_frame(p, shells, zones, path, frame):
    """Trim buried faces and classify centres. Never change the CGNS blocks."""
    checks = {}
    skin, gap = trimmed_walls(p, shells, zones, checks)
    mesh = skin.to_mesh64()
    surface = path.with_name("wall_" + path.stem.removeprefix("mesh_") + ".npz")
    np.savez_compressed(surface, vertices=mesh.vert_properties[:, :3], triangles=mesh.tri_verts)
    inside = {}
    for name, x in zones.items():
        centres = cell_centres(x)
        w = skin.winding_number(np.ascontiguousarray(centres.reshape(-1, 3)))
        inside[name] = np.asarray(w, dtype=bool).reshape(centres.shape[:3])
    masks = path.with_name("inside_" + path.stem.removeprefix("mesh_") + ".npz")
    np.savez_compressed(masks, **inside)
    frame["wall_resolution"] = wall_distance_summary(p, zones, inside)
    return dict(surface=surface.name, masks=masks.name, min_rotor_gap_m=gap,
                surface_sha256=sha(surface), masks_sha256=sha(masks),
                trimmed_triangles=skin.num_tri(), total_genus=skin.genus(),
                through_passages=p["vanes"], rotor_passages=skin.genus()-p["vanes"],
                inside_centres=sum(int(a.sum()) for a in inside.values()),
                cartesian_probe=cartesian_probe(zones, inside), **checks)


def verify_junction_files(out, audit):
    for key in ("surface", "masks"):
        path = out / audit[key]
        if not path.is_file() or sha(path) != audit[key+"_sha256"]:
            raise ValueError("Missing or changed junction file: " + path.name)
