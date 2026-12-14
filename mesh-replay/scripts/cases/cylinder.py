{"overset": False, "radius": 0.5, "layers": 25, "phase": 0.0, "frames": 1}
# ---
NOTES = ("Euler cylinder with an inviscid wall, farfield, two symmetry planes and a connected O-grid seam."
         if cylinder_euler() else "Finite span cylinder with open ends. The outer boundary changes with the topology.")


def build(p, work):
    r = p["radius"]
    if r <= 0:
        raise ValueError("radius must be positive")
    t = np.linspace(0, TAU, 81)[:, None]
    z = np.linspace(-r, r, 5)[None, :]
    wall = xyz(r * np.cos(t), r * np.sin(t), z)
    d = r * (1.35 if p["overset"] else 7.)
    collar = extrude(wall, xyz(d * np.cos(t), d * np.sin(t), 0 * z),
                     p, work, "cylinder", "zSymm", d)
    blocks = [("cylinder", "body", collar)]
    if p["overset"]:
        blocks.append(("background", "fixed", background(p, (-8*r, 8*r, 57), (-8*r, 8*r, 57), (-r, r, 5))))
    return blocks


def motion(p, group, ref, phase):
    return ref
