{"overset": False, "closed": False, "layers": 15, "distance": 0.2, "first_spacing": 0.002,
 "heave": 0.0, "pitch_deg": 0.0, "bend": 0.0, "twist_deg": 0.0,
 "root_y": 0.0, "half_span": 1.0, "axis_x": 0.0, "phase": 0.0, "frames": 1}
# ---
NOTES = "User-supplied structured surface. Check normal direction, patch edges and boundary conditions."


def surface_topology(patches):
    scale = max(np.ptp(x, axis=(0, 1)).max() for x in patches)
    _, triangles = shell_mesh("surface", patches, 1.e-10*scale)
    return dict(closed_shells=1, wall_triangles=len(triangles), open_edges=0,
                nonmanifold_edges=0, winding_errors=0)


def build(p, work):
    if p["backend"] not in ("pyhyp", "mach") or min(p["distance"], p["first_spacing"]) <= 0:
        raise ValueError("Supply positive distance and first_spacing with pyhyp")
    values = (HOME / "surface.xyz").read_text().split()
    n = int(values[0])
    dims = np.asarray(values[1:1+3*n], int).reshape(n, 3)
    if n < 1 or np.any(dims[:, 2] != 1) or np.min(dims[:, :2]) < 2:
        raise ValueError("Expected formatted multiblock Plot3D surfaces with nk=1")
    data = np.asarray(values[1+3*n:], float)
    if len(data) != 3*sum(int(ni)*int(nj) for ni, nj, _ in dims) or not np.isfinite(data).all():
        raise ValueError("Unexpected Plot3D coordinate data")
    patches = []
    start = 0
    for ni, nj, _ in dims:
        stop = start + int(ni)*int(nj)*3
        patches.append(data[start:stop].reshape((ni, nj, 3), order="F"))
        start = stop
    bad = []
    for i, patch in enumerate(patches, 1):
        scale = max(float(np.ptp(patch, axis=(0, 1)).max()), 1e-15)
        if any(np.linalg.norm(np.diff(patch, axis=k), axis=-1).min() < 1e-10 * scale for k in (0, 1)):
            bad.append(i)
    if bad:
        raise ValueError(f"Collapsed surface edges in patches {bad}. Split poles or reblock caps before marching.")
    if p["closed"]:
        surface_topology(patches)
    grids = march(patches, p, work, "surface", p["distance"])
    return [(f"zone_{i+1}", "body", grid) for i, grid in enumerate(grids)]


def elastic(p, ref, g):
    if p["half_span"] <= 0:
        raise ValueError("half_span must be positive")
    weight = ((ref[..., 1] - p["root_y"]) / p["half_span"])**2
    axis = np.array([p["axis_x"], 0., 0.])
    x = rotate(ref - axis, np.deg2rad(p["twist_deg"]) * g * weight, axis=1)
    x[..., 2] += g * p["bend"] * weight
    return x + axis


def place(p, x, g):
    axis = np.array([p["axis_x"], 0., 0.])
    return rotate(x - axis, np.deg2rad(p["pitch_deg"]) * g, axis=1) + axis + [0., 0., g*p["heave"]]


def motion(p, group, ref, phase):
    g = .5 - .5*np.cos(TAU*phase)
    return place(p, elastic(p, ref, g), g)


def mach_motion(p, blocks, phase, warp):
    g = .5 - .5*np.cos(TAU*phase)
    refs = [ref for _, _, ref in blocks]
    volumes = warp([elastic(p, ref[:, :, 0], g) for ref in refs]) if g else refs
    return {block[0]: place(p, x, g) for block, x in zip(blocks, volumes)}
