{"overset": True, "blades": 45, "vanes": 28, "layers": 12, "phase": 0.1, "frames": 1}
# ---
# Layout of one propulsor in Whisper Aero's US 12,291,977 B2, Fig. 2A
# https://patents.google.com/patent/US12291977B2/en
# The example sets the blade counts, dimensions and motion.
NOTES = "Idealized JetFoil layout. Open blade ends, annular drum and duct blocks. No production geometry or interfaces."


def ring(xs, radii, depth, hub=False):
    t = np.linspace(0, TAU, 81)[:, None, None]
    x = np.asarray(xs)[None, :, None]
    r = np.asarray(radii)[None, :, None]
    d = np.linspace(0., depth, 6)
    if hub:
        # Extend along the normals of the elliptical hub meridian.
        nx, nr = (x + .21)/.41**2, (r - .035)/.435**2
        d = d/np.hypot(nx, nr)
        x, r = x + nx*d, r + nr*d
    else:
        r = r + d
    return xyz(x, r*np.cos(t), r*np.sin(t))


def build(p, work):
    if min(p["blades"], p["vanes"]) < 1 or not p["overset"]:
        raise ValueError("Use positive row counts and overlap placement")
    a = np.linspace(0, TAU, 25)[:, None]
    h = np.linspace(0., 1., 9)[None, :]
    chord = .133 * (1 - .27*h)
    skin = xyz(-.5*chord*np.cos(a), .47+.52*h, .062*chord*np.sin(a))
    d = .009
    blade = extrude(skin, xyz(-d*np.cos(a), 0*h, d*np.sin(a)), p, work, "blade", "yConst", d)
    blocks = []
    for row, count, x, angle in [("rotor", p["blades"], -.115, 18.),
                                  ("stator", p["vanes"], .125, -26.)]:
        template = rotate(blade, np.deg2rad(angle), axis=1) + [x, 0, 0]
        for j in range(count):
            blocks.append((f"{row}_{j+1:02d}", row, rotate(template, TAU*j/count)))
    u = np.linspace(0., 1., 17)
    def annulus(name, xs, radii, depth, hub=False):
        if p["backend"] != "mach":
            return ring(xs, radii, depth, hub)
        t = np.linspace(0., TAU, 81)[:, None]
        patch = xyz(xs[None, :], radii[None, :]*np.cos(t), radii[None, :]*np.sin(t))
        # Each stationary or rotating wall uses its own local marching direction.
        return march([patch], dict(p, layers=6), work, name, depth, None if hub else "xConst")[0]
    blocks.extend([
        ("hub", "rotor", annulus("hub", -.62+.41*u, .035+.435*np.sqrt(1-(1-u)**2), .045, hub=True)),
        ("rotor_drum", "rotor", annulus("rotor_drum", -.24+.25*u, .47+0*u, .05)),
        ("stator_drum", "stator", annulus("stator_drum", -.01+.27*u, .47+0*u, .05)),
        ("duct", "fixed", annulus("duct", -.39+.78*u, .947+.042*(2*u-1)**4, .103)),
        ("background", "fixed", background(p, (-1.45,2.,23), (-1.55,1.55,27), (-1.55,1.55,27))),
    ])
    return blocks


def motion(p, group, ref, phase):
    return rotate(ref, TAU*phase) if group == "rotor" else ref
