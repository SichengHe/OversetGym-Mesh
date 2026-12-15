{"overset": True, "radius": 0.125, "blades": 45, "vanes": 28, "layers": 12,
 "rotor_stagger_deg": -23.0, "ogv_stagger_deg": 29.0, "rotor_pitch_ratio": 0.,
 "rotor_ring": True, "tail_length": 1.74, "tail_exit_radius": .16, "streamlined": False,
 "target_yplus": 0., "nu": 0., "u_tau": 0., "growth_limit": 1.2,
 "tip_gap": 0.028, "far_radii": 8.0, "phase": 0.0, "frames": 1, "check_junctions": True}
# ---
NOTES = ("Illustrative fan in a wing segment. Radius in metres, gap and far extent in radii. "
         "Spinner, rotor drum, blades and optional tension ring turn. The OGVs connect to the casing. "
         "Symmetric sections. Illustrative stagger from +x, positive towards rotation. "
         "A positive rotor_pitch_ratio prescribes a projected chord angle as a fraction of blade pitch. "
         "Rotor gap measures clearance to the outer housing at sampled phases. "
         "The optional streamlined ends are prescribed fairings with no cooling bore. "
         "Wall closure alone does not validate flow-solver connectivity.")


def disk_surfaces(loop):
    """Quarter annuli around a square core, with the exact input rim and no pole."""
    n = (len(loop)-1)//4
    if n < 2 or len(loop) != 4*n+1 or not np.allclose(loop[0], loop[-1]):
        raise ValueError("Disk rim must have four equal arcs")
    mid = np.mean(loop[:-1], axis=0)
    corners = mid + .54*(loop[::n]-mid)
    u = np.linspace(0., 1., n+1)[:, None]
    v = np.linspace(0., 1., max(4, n//2)+1)[:, None]
    base = corners[0] + u*(corners[1]-corners[0])
    patches = [base[:, None] + u*(corners[3]-corners[0])]
    for seg in range(4):
        rim = loop[seg*n:(seg+1)*n+1]
        edge = corners[seg]*(1-u)+corners[seg+1]*u
        patches.append(rim[:, None]*(1-v)+edge[:, None]*v)
    return patches


def fairing_patches(name, length):
    """Revolve a smooth meridian, stopping at a finite ring before the axis.

    In local normalized axial and radial coordinates s and h, the contour
    satisfies s² + h² + a s² h² = 1. The end patches use the inverse s(h),
    so the wall continues smoothly all the way across the shaft.
    """
    nose = name == "hub"
    x0, dx, r0, a = (-.308, -.482, .464, 0.) if nose else (.32, length, .47, 3.)
    def other(t):
        return np.sqrt((1.-t*t)/(1.+a*t*t))

    # Cluster towards the join. No row of circumferential nodes collapses.
    u = np.linspace(0., 1., 25 if nose else 49)[None, :]
    theta = np.arcsin(other(.32 if nose else .08)) * (u+.25*u*(1.-u))
    s = np.sin(theta[:, ::-1] if nose else theta)
    phi = np.linspace(0., TAU, 81)[:, None]
    r = r0*other(s)
    body = xyz(x0+dx*s, r*np.cos(phi), r*np.sin(phi))
    body[-1] = body[0]
    loop = body[::-1, 0] if nose else body[:, -1]
    caps = disk_surfaces(loop)
    for patch in caps:
        patch[..., 0] = x0 + dx*other(np.linalg.norm(patch[..., 1:], axis=-1)/r0)
    # Preserve the input rim down to the last bit, including sector corners.
    for i, patch in enumerate(caps[1:]):
        n = len(patch)-1
        patch[:, 0] = loop[i*n:(i+1)*n+1]
    return [body, *caps]


def build(p, work):
    if p["backend"] != "mach" or not p["overset"]:
        raise ValueError("Use --backend mach for the installed fan")
    if (min(p["blades"], p["vanes"]) < 1 or not p["radius"] > 0
            or not .01 < p["tip_gap"] < .05 or not p["far_radii"] > 5):
        raise ValueError("Use positive counts and radius, 0.01 < tip_gap < 0.05 and far_radii > 5")
    if not all(-90. < p[key] < 90. for key in ("rotor_stagger_deg", "ogv_stagger_deg")):
        raise ValueError("Stagger must lie strictly between -90 and 90 degrees from the axis")
    ratio = p["rotor_pitch_ratio"]
    if not 0. <= ratio < p["blades"]/2 or (ratio and p["rotor_stagger_deg"] == 0.):
        raise ValueError("Projected pitch ratio needs an angle in [0, 180) degrees and nonzero stagger for handedness")
    if not .25 <= p["tail_length"] < 3.6 or not .02 < p["tail_exit_radius"] < .47:
        raise ValueError("Check tail length and outlet radius in rotor radii")
    if p["streamlined"] and p["tail_exit_radius"] != .16:
        raise ValueError("A streamlined tail closes on the axis. Omit the tail_exit_radius override.")
    blocks = []
    design = yplus_design(p)

    def settings(depth, layers, reduction):
        if not design:
            return dict(p, layers=layers)
        # All local marches run in rotor radii, including the disk patches.
        h = reduction*min(design["first_spacing_m"]/p["radius"], depth/(4*layers))
        ratio = p["growth_limit"]
        if not 1. < ratio <= 1.3:
            raise ValueError("Use a nominal growth_limit in (1, 1.3]")
        levels = max(layers, 1+int(np.ceil(np.log1p(depth*(ratio-1.)/h)/np.log(ratio))))
        return dict(p, layers=levels, first_spacing=h)
    # Construct the surfaces in rotor radii. Apply one common scale on export.
    def grow(patches, name, depth, layers, edge=None):
        # pyHyp can redistribute the requested spacing. Correct only the
        # affected patch family, before instancing and post-motion checks.
        reduction = 1.
        for _ in range(4):
            cfg = settings(depth, layers, reduction)
            grids = march(patches, cfg, work, name, depth, edge)
            if not design:
                return grids
            peak = max(normal_distance(x).max() for x in grids)*p["radius"]
            if peak <= design["centre_limit_m"]:
                return grids
            reduction *= float(.9*design["centre_limit_m"]/peak)
        raise ValueError(f"{name}: measured first-cell spacing still above the design limit after refinement")

    def wall(name, patch, depth, edge=None, layers=7, group="fixed"):
        grid = grow([patch], name, depth, layers, edge)[0]
        blocks.append((name, group, grid))

    a = np.linspace(0., TAU, 25)[:, None]
    span = np.linspace(0., 1., 9)[None, :]
    chord = .145*(1-.24*span)
    # Both roots penetrate the drums. A banded rotor carries its clearance
    # on the outside of the rotating ring, with the blade ends buried.
    # US12291977B2 Fig. 11D shows the fixed vanes meeting the stator housing.
    for row, count, station, stagger, tip in [
            ("rotor", p["blades"], -.155, p["rotor_stagger_deg"], 1.),
            ("stator", p["vanes"], .155, p["ogv_stagger_deg"], 1.+p["tip_gap"]+.012)]:
        radius = .459+(tip-.459)*span
        local_chord = chord
        tilt = 0.
        if row == "rotor" and ratio:
            # Keep the baseline axial chord. In the shaft view the two
            # chord ends subtend exactly 2*atan(|t|/(2*r)) at each station.
            # The patent describes overlap but specifies no design ratio.
            axial = chord*np.cos(np.deg2rad(stagger))
            tangent = np.sign(stagger)*2.*radius*np.tan(np.pi*ratio/count)
            local_chord = np.hypot(axial, tangent)
            tilt = np.arctan2(tangent, axial)
            stagger = 0.  # the complete twist is applied before marching
        skin = xyz(-.5*local_chord*np.cos(a), radius, .066*local_chord*np.sin(a))
        if row == "rotor" and ratio:
            skin = rotate(skin, -tilt, axis=1)
        blade = grow([skin], "blade", .009, p["layers"], "yConst")[0]
        ends = zip(("", "_root", "_tip"), close_section(blade))
        # At azimuth zero, spin is +z. Right-handed rotation about +y sends +x towards -z.
        templates = [(suffix, rotate(grid, -np.deg2rad(stagger), axis=1) + [station, 0., 0.])
                     for suffix, grid in ends]
        for j in range(count):
            for suffix, template in templates:
                blocks.append((f"{row}_{j+1:02d}{suffix}", row, rotate(template, TAU*j/count)))

    phi = np.linspace(0., TAU, 81)[:, None]
    c, s = np.cos(phi), np.sin(phi)
    u = np.linspace(0., 1., 17)[None, :]
    def annulus(name, x, r, group="fixed", edge=None, front=None, back=None):
        wall(name, xyz(x, r*c, r*s), .042, edge, 7, group)
        body = blocks[-1][2]
        for label, loop in [(front, body[::-1, 0, 0]), (back, body[:, -1, 0])]:
            if label:
                cap = name+"_"+label
                distance = min(.008, .22*np.linalg.norm(loop[0, 1:]))
                volumes = grow(disk_surfaces(loop), cap, distance, 5)
                blocks.extend((f"{cap}_{idx}", group, v) for idx, v in enumerate(volumes))
    def fairing(name, group, label):
        # Let pyHyp march the five cap patches and the skin together.
        surfaces = fairing_patches(name, p["tail_length"])
        skin, *caps = grow(surfaces, name, .042, 9)
        blocks.append((name, group, skin))
        blocks.extend((f"{name}_{label}_{i}", group, cap) for i, cap in enumerate(caps))
        if name == "hub":
            base = grow(disk_surfaces(skin[:, -1, 0]), "hub_base", .008, 5)
            blocks.extend((f"hub_base_{i}", group, cap) for i, cap in enumerate(base))

    # Separate closed moving and fixed bodies. Recess the ends of the fixed
    # bodies under the drum so its azimuthal node spacing cannot expose a crack.
    if p["streamlined"]:
        fairing("hub", "rotor", "nose")
    else:
        annulus("hub", -.308-.482*np.cos(np.pi*u/2), .045+.419*np.sin(np.pi*u/2),
                group="rotor", front="nose", back="base")
    annulus("rotor_drum", -.32+.32*u, .47, "rotor", "xConst", "front", "back")
    annulus("stator_drum", -.012+.332*u, .47-.006*(1-u)**8, "stator", "xConst", "front")
    if p["streamlined"]:
        fairing("tail", "fixed", "end")
    else:
        # Fig. 12C exterior. Hermite taper ending in a short cylindrical exit.
        v = np.linspace(0., 1., 33)[None, :]
        q = np.minimum(v/.84, 1.)
        tail_r = .47-(.47-p["tail_exit_radius"])*q**2*(3.-2.*q)
        annulus("tail", .32+p["tail_length"]*v, tail_r, back="end")

    if p["rotor_ring"]:
        # A smooth external envelope for the tension ring in Figs. 9A–B.
        # The internal slots, bearings and exact clearance are unresolved.
        t = np.linspace(0., TAU, 49)[None, :]
        ring_r = 1.+.012*np.sin(t)
        wall("rotor_ring", xyz(-.155-.089*np.cos(t), ring_r*c, ring_r*s),
             .005, layers=8, group="rotor")

    # A toroidal surface closes the lips around a circular throat. The casing
    # broadens to a rounded rectangle at the inlet and outlet and meets the plates.
    t = np.linspace(0., TAU, 65)[None, :]
    q = (np.cos(t)**4 + np.sin(t)**4)**.25
    x, z = -.85*np.cos(t)/q, np.sin(t)/q
    lip = (x/.85)**4
    outer = .5*(1+z)
    radius = 1.30*outer + (1+p["tip_gap"]+.095*lip)*(1-outer)
    # Preserve overlap at all four duct / plate / lifting-surface corners.
    # A rounder outside contour leaves a tunnel at each triple junction.
    rect = (c**24+s**24)**(-1/24)
    r = radius*(1+(rect-1)*(outer+lip*(1-outer)))
    wall("duct", xyz(x, r*c, r*s), .037, layers=8)

    # Upper cowl and lower lifting surface have different chords and cambers.
    t = np.linspace(0., TAU, 81)[:, None]
    # Smooth clustering near the nose and tail improves the cap corners.
    t = t - .175*np.sin(2*t)/np.sqrt(1+16*np.sin(2*t)**2)
    f = .5*(1-np.cos(t))
    y = np.linspace(-1.29, 1.29, 33)[None, :]
    thick = np.sin(t)*(1+.43*np.cos(t))
    wall("cowl", xyz(-1.39+3.34*f, y, 1.32-.36*f**2+.10*np.sin(np.pi*f)+.158*thick),
         .065, "yConst", 9)
    wall("wing", xyz(-1.26+4.30*f, y, -1.32+.58*f**2-.14*np.sin(np.pi*f)+.17*thick),
         .075, "yConst", 9)
    for idx in range(len(blocks)-2, len(blocks)):
        name, group, volume = blocks[idx]
        body, lo, hi = close_section(volume)
        blocks[idx] = (name, group, body)
        blocks.extend([(name+"_port", group, hi), (name+"_starboard", group, lo)])

    # A plate has two broad wall patches and a perimeter connecting the same nodes.
    a, b = np.linspace(-1., 1., 49)[:, None], np.linspace(-1., 1., 29)[None, :]
    px = .65+2.95*a*np.sqrt(1-.065*b*b)
    pz = (1.83-.22*a-.65*np.maximum(0., a)**2)*b*np.sqrt(1-.34*a*a)-.36*((a+1)/2)**2
    patch = xyz(px, 0., pz)
    loop = np.concatenate([patch[:-1, 0], patch[-1, :-1], patch[:0:-1, -1],
                           patch[0, :0:-1], patch[:1, 0]])
    for side, sign in [("port", 1), ("starboard", -1)]:
        for face, k, orient in [("inner", 1.27, sign), ("outer", 1.35, -sign)]:
            wall(side+"_"+face, patch[::orient]+[0., sign*k, 0.], .062)
        rim = loop[:, None, :] + xyz(0., sign*1.31+np.linspace(.04, -.04, 5), 0.)
        wall(side+"_rim", rim, .044, "yConst")

    far = p["far_radii"]
    for label, extent in [
        ("passage", ((-1.25, 1.25, 33), (-1.37, 1.37, 39), (-1.37, 1.37, 39))),
        ("core", ((-2.8, 4.1, 43), (-2., 2., 29), (-2.3, 2.3, 33))),
        ("background", ((-far, far, 31), (-far, far, 27), (-far, far, 27)))]:
        blocks.append((label, "fixed", background(p, *extent)))
    return [(name, group, x*p["radius"]) for name, group, x in blocks]


def motion(p, group, ref, phase):
    return rotate(ref, TAU*phase) if group == "rotor" else ref
