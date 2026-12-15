{"overset": True, "wings": 2, "spacing": 0.9, "half_span": 0.62, "chord": 0.28,
 "gust_length": 1.35, "speed": 15.0, "heave": 0.11, "pitch_deg": 8.0,
 "equations": "euler", "first_spacing": 0.0, "growth_limit": 1.2,
 "tip_bulge": 0.20, "target_yplus": 0., "nu": 0., "u_tau": 0.,
 "bend": 0.135, "twist_deg": 12.0, "layers": 9, "phase": 0.35, "frames": 1}
# ---
NOTES = ("Finite swept wings with conforming caps and a rounded trailing edge. Prescribed motion. "
         "First spacing is a design input. Wall y+ requires a converged viscous solution.")


def wing_profile(p):
    viscous = p["equations"] == "rans"
    if not viscous and p["equations"] != "euler":
        raise ValueError("Use equations=euler or equations=rans for gust")
    h, growth, depth, layers = p["first_spacing"], p["growth_limit"], .29*p["chord"], p["layers"]
    design = yplus_design(p)
    if design and not h:
        h = design["first_spacing_m"]
    if not np.isfinite(h) or h < 0 or (viscous and h == 0):
        raise ValueError("Specify a positive first_spacing in metres for RANS")
    if p["backend"] == "numpy" and (h or viscous):
        raise ValueError("First spacing and RANS require the pyhyp or mach backend")
    if viscous:
        if not np.isfinite(growth) or not 1. < growth <= 1.3:
            raise ValueError("Use a nominal RANS growth_limit in (1, 1.3]")
        # Smallest geometric progression that reaches the requested collar depth.
        layers = max(layers, 1+int(np.ceil(np.log1p(depth*(growth-1.)/h)/np.log(growth))))
    if h*(layers-1) >= depth:
        raise ValueError("first_spacing is too large for the layer count and collar depth")
    return dict(equations=p["equations"], wall="BCWallViscous" if viscous else "BCWallInviscid",
                trailing_edge="rounded", tip="domed H patch" if p["tip_bulge"] else "flat H patch", layers=layers,
                first_spacing_m=(h or depth/(4*layers)) if p["backend"] != "numpy" else None,
                depth_m=depth, contour=96 if viscous else 48, span=48 if viscous else 32,
                thickness_cells=6 if viscous else 4)


def wing_topology(p, zones):
    """One outward closed shell per wing, including both caps and the trailing edge."""
    for i in range(p["wings"]):
        name = f"wing_{i+1}"
        try:
            body, lo, hi = (zones[name+s] for s in ("", "_tip_lo", "_tip_hi"))
        except KeyError as exc:
            raise ValueError(f"{name}: open wing, missing block {exc}") from exc
        if not np.array_equal(body[0], body[-1]):
            raise ValueError(f"{name}: open contour seam")
        check_section_rim(name+"_tip_lo", body[::-1, 0], lo)
        check_section_rim(name+"_tip_hi", body[:, -1], hi)
        shell_mesh(name, [x[:, :, 0] for x in (body, lo, hi)], 0.)
    return dict(closed_shells=p["wings"], closed_tips=2*p["wings"], conforming_end_caps=2*p["wings"],
                open_edges=0, nonmanifold_edges=0, winding_errors=0)


def build(p, work):
    if p["wings"] < 1 or min(p[k] for k in ("spacing", "half_span", "chord", "gust_length", "speed")) <= 0:
        raise ValueError("Wing count, lengths and speed must be positive")
    if not p["overset"]:
        raise ValueError("This preset requires overlap placement")
    profile = wing_profile(p)
    viscous = p["equations"] == "rans"
    a = np.linspace(0, TAU, profile["contour"]+1)[:, None]
    t = np.linspace(-1., 1., profile["span"]+1)[None, :]
    s = .35*t + .65*np.sin(.5*np.pi*t) if viscous else t
    c = p["chord"] * (1 - .42 * s**2)
    sweep = .46 * p["half_span"] * (np.sqrt(.015 + s**2) - np.sqrt(.015))
    skin = xyz(sweep - .5*c*np.cos(a), p["half_span"]*s, .074*c*np.sin(a))
    skin[-1] = skin[0]
    d = profile["depth_m"]
    if viscous:
        cfg = dict(p, layers=profile["layers"], first_spacing=profile["first_spacing_m"])
        grid = march([skin], cfg, work, "wing", d, "yConst", volSmoothIter=0, epsE=.1)[0]
    else:
        cfg = dict(p, first_spacing=profile["first_spacing_m"])
        grid = extrude(skin, xyz(-d*np.cos(a), 0*s, d*np.sin(a)), cfg, work, "wing", "yConst", d)
    # The swept tip meets the trailing edge obliquely. A shallower turn
    # reduces the worst off-normal edge on the deformed wing.
    body, lo, hi = close_section(grid, profile["thickness_cells"]//2, end_slope=.8)
    curve_wingtips(p, lo, hi)
    blocks = [(f"wing_{i+1}", f"flight_{i}", body.copy()) for i in range(p["wings"])]
    for i in range(p["wings"]):
        blocks.extend((f"wing_{i+1}_tip_{side}", f"flight_{i}", cap.copy())
                      for side, cap in (("lo", lo), ("hi", hi)))
    end = (p["wings"] - 1) * p["spacing"]
    span = 1.65 * p["half_span"]
    blocks.append(("background", "fixed", background(p, (-.75, end + 1., 37), (-span, span, 25), (-.65,.65,15))))
    return blocks


def envelope(p, i, phase):
    # A finite 1-cos disturbance. Each follower encounters it spacing / speed later.
    length = p["gust_length"]
    elapsed = phase * (length + (p["wings"]-1) * p["spacing"]) / p["speed"]
    u = (p["speed"] * elapsed - i * p["spacing"]) / length
    return float(.5 - .5*np.cos(TAU * u)) if 0 < u < 1 else 0.


def elastic(p, ref, g):
    s2 = (ref[..., 1] / p["half_span"])**2
    elastic_axis = .46*p["half_span"]*(np.sqrt(.015+s2)-np.sqrt(.015)) - .12*p["chord"]*(1-.42*s2)
    origin = xyz(elastic_axis, 0., 0.)
    x = rotate(ref - origin, np.deg2rad(p["twist_deg"])*g*s2, axis=1) + origin
    x[..., 2] += g * p["bend"] * s2
    return x


def place(p, x, i, g):
    return rotate(x, np.deg2rad(p["pitch_deg"])*g, axis=1) + [i*p["spacing"], 0., p["heave"]*g]


def motion(p, group, ref, phase):
    if group == "fixed":
        return ref
    i = int(group.split("_")[1])
    g = envelope(p, i, phase)
    return place(p, elastic(p, ref, g), i, g)


def mach_motion(p, blocks, phase, warp):
    result = {}
    for i in range(p["wings"]):
        group = [(name, x) for name, tag, x in blocks if tag == f"flight_{i}"]
        g = envelope(p, i, phase)
        refs = [x for _, x in group]
        # One deformation field for the skin and both tip blocks.
        volumes = warp([elastic(p, x[:, :, 0], g) for x in refs]) if g else refs
        for (name, _), volume in zip(group, volumes):
            result[name] = place(p, volume, i, g)
    return result
