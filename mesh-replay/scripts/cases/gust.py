{"overset": True, "wings": 2, "spacing": 0.9, "half_span": 0.62, "chord": 0.28,
 "gust_length": 1.35, "speed": 15.0, "heave": 0.11, "pitch_deg": 8.0,
 "bend": 0.135, "twist_deg": 12.0, "layers": 9, "phase": 0.35, "frames": 1}
# ---
NOTES = "Open wing tips. Prescribed kinematics in a translating frame. No flow or structural solve."


def build(p, work):
    if p["wings"] < 1 or min(p[k] for k in ("spacing", "half_span", "chord", "gust_length", "speed")) <= 0:
        raise ValueError("Wing count, lengths and speed must be positive")
    if not p["overset"]:
        raise ValueError("This preset requires overlap placement")
    a = np.linspace(0, TAU, 49)[:, None]
    s = np.linspace(-1., 1., 33)[None, :]
    c = p["chord"] * (1 - .42 * s**2)
    sweep = .46 * p["half_span"] * (np.sqrt(.015 + s**2) - np.sqrt(.015))
    skin = xyz(sweep - .5*c*np.cos(a), p["half_span"]*s, .074*c*np.sin(a))
    d = p["chord"] * .29
    grid = extrude(skin, xyz(-d*np.cos(a), 0*s, d*np.sin(a)), p, work, "wing", "yConst", d)
    blocks = [(f"wing_{i+1}", f"flight_{i}", grid.copy()) for i in range(p["wings"])]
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
    for i, (name, _, ref) in enumerate(blocks[:p["wings"]]):
        g = envelope(p, i, phase)
        # Prescribe bending and twist only on the wall. Apply rigid motion last.
        volume = warp([elastic(p, ref[:, :, 0], g)])[0] if g else ref
        result[name] = place(p, volume, i, g)
    return result
