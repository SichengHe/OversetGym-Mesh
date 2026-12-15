BOXES = {"core", "passage", "background"}


def component_parents(cfg, blocks):
    """Check the block layout and link each end patch to its physical component."""
    names = BOXES | {"hub", "tail", "duct", "wing", "cowl"}
    names.update(f"{side}_{face}" for side in ("port", "starboard") for face in ("rim", "inner", "outer"))
    groups = dict.fromkeys(names, "fixed")
    groups["hub"] = "rotor"
    if cfg["rotor_ring"]:
        groups["rotor_ring"] = "rotor"
    caps = {f"{body}_{side}": body for body in ("wing", "cowl") for side in ("port", "starboard")}
    for row, count in [("rotor", cfg["blades"]), ("stator", cfg["vanes"])]:
        groups[f"{row}_drum"] = row
        for i in range(count):
            blade = f"{row}_{i+1:02d}"
            groups[blade] = row
            caps.update({f"{blade}_{end}": blade for end in ("root", "tip")})
    for body, ends in [("hub", ("nose", "base")), ("rotor_drum", ("front", "back")),
                       ("stator_drum", ("front",)), ("tail", ("end",))]:
        caps.update({f"{body}_{end}_{i}": body for end in ends for i in range(5)})
    groups.update({name: groups[body] for name, body in caps.items()})
    if len(blocks) != len(groups) or {b["name"]: b["group"] for b in blocks} != groups:
        raise ValueError("Installed component names or motion groups differ from the expected layout")
    return {name: caps.get(name, name) for name in groups}


def installed_shells(p, zones):
    """Separate moving and fixed bodies, even if their coordinates coincide."""
    pieces = {}
    for name, grid in zones.items():
        if name in BOXES:
            continue
        part, *rest = name.split("_")
        if part in {"rotor", "stator"}:
            part += "_" + rest[0]
        if part == "tail":  # Fixed tail and stator share a single rim.
            part = "stator_drum"
        pieces.setdefault(part, []).append(grid[:, :, 0])
    expected = {"hub", "rotor_drum", "stator_drum", "duct", "wing", "cowl", "port", "starboard"}
    if p["rotor_ring"]:
        expected.add("rotor_ring")
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        expected.update(f"{row}_{i+1:02d}" for i in range(count))
    if pieces.keys() != expected:
        raise ValueError(f"Missing or unexpected shells: {sorted(expected ^ pieces.keys())}")
    return {name: shell_mesh(name, patches, 1.e-9*p["radius"]) for name, patches in pieces.items()}


def installed_sections(p):
    for name in ("wing", "cowl"):
        yield name, name+"_starboard", name+"_port"
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        for i in range(count):
            name = f"{row}_{i+1:02d}"
            yield name, name+"_root", name+"_tip"


def _fairing_pairs(zones):
    """Each physical seam once, in 1-based CGNS ranges with k unchanged."""
    import numpy as np

    def face(i, j):
        return np.array([i, j, (1, nk)], dtype=np.int32)

    for body, cap, front in (("hub", "hub_nose", True), ("tail", "tail_end", False)):
        ni, nj, nk, _ = zones[body].shape
        n = (ni-1)//4
        core = cap+"_0"
        arcs = [f"{cap}_{i+1}" for i in range(4)]
        depth = zones[arcs[0]].shape[1]
        if (n < 2 or ni != 4*n+1 or min(nj, nk, depth) < 2
                or zones[core].shape != (n+1, n+1, nk, 3)
                or any(zones[a].shape != (n+1, depth, nk, 3) for a in arcs)):
            raise ValueError(f"{cap}: inconsistent disk or fairing dimensions")
        lo, hi = (1, 1), (n+1, n+1)
        along, reverse = (1, n+1), (n+1, 1)
        identity = (1, 2, 3)
        # The body has a duplicate i seam. The nose starts at body iMax
        # and runs backwards at jMin, the tail runs forwards at jMax.
        yield body, body, face(lo, (1, nj)), face((ni, ni), (1, nj)), identity
        ends = ((along, lo, identity), (hi, along, (2, -1, 3)),
                (reverse, hi, (-1, -2, 3)), (lo, reverse, (-2, 1, 3)))
        for s, arc in enumerate(arcs):
            start = ni-(s+1)*n if front else 1+s*n
            rim = face((start, start+n), lo if front else (nj, nj))
            yield body, arc, rim, face(reverse if front else along, lo), (-1, -2, 3) if front else identity
            yield arc, arcs[(s+1)%4], face(hi, (1, depth)), face(lo, (1, depth)), identity
            i, j, transform = ends[s]
            yield arc, core, face(along, (depth, depth)), face(i, j), transform


def _checked_fairing_pairs(zones):
    """Require exact agreement through the last extrusion layer on both fairings."""
    import numpy as np

    def patch(name, bounds):
        slices = tuple(slice(min(a, b)-1, max(a, b)) for a, b in bounds)
        flips = tuple(slice(None, None, -1 if a > b else 1) for a, b in bounds)
        return zones[name][slices][flips]

    for src, dst, here, there, transform in _fairing_pairs(zones):
        axes = [abs(t)-1 for t in transform]
        if not np.array_equal(patch(src, here), patch(dst, there).transpose(*axes, 3)):
            raise ValueError(f"{src} / {dst}: fairing seam differs across extrusion layers")
        yield src, dst, here, there, transform


def check_fairing_seams(p, zones):
    return sum(1 for _ in _checked_fairing_pairs(zones)) if p.get("streamlined") else 0


def _fairing_interfaces(blocks, assign):
    """Write or verify both directions of each fairing connection."""
    import numpy as np
    from cgnsutilities.cgnsutilities import B2B
    zones = {name: b.coords for name, b in blocks.items()}
    expected = {}

    def link(src, dst, here, there, transform):
        links = expected.setdefault(src, [])
        links.append(B2B(f"interface_{len(links)}", dst, here, there, np.array(transform, dtype=np.int32)))

    for src, dst, here, there, transform in _checked_fairing_pairs(zones):
        link(src, dst, here, there, transform)
        # Keep the source range increasing in both directions. On the
        # reciprocal link a reversed index now belongs to the other donor.
        inverse = [0]*3
        donor = here.copy()
        for axis, t in enumerate(transform):
            j = abs(t)-1
            inverse[j] = axis+1 if t > 0 else -(axis+1)
            if there[j, 0] > there[j, 1]:
                donor[axis] = here[axis, ::-1]
        link(dst, src, np.sort(there, axis=1), donor, inverse)

    def signature(links):
        return sorted((c.donorName, tuple(c.ptRange.ravel()), tuple(c.donorRange.ravel()), tuple(c.transform))
                      for c in links)

    for name, links in expected.items():
        if assign:
            blocks[name].B2Bs = links
        elif signature(blocks[name].B2Bs) != signature(links):
            raise ValueError(f"{name}: missing or inconsistent fairing 1-to-1 interface")


def installed_interfaces(grid, assign=False):
    blocks = {b.name: b for b in grid.blocks}
    for group in installed_sections(SETTINGS):
        blade_interfaces([blocks[name] for name in group], assign)
    if SETTINGS.get("streamlined"):
        _fairing_interfaces(blocks, assign)


def wall_topology(p, zones, shells=None):
    """Check the actual CGNS surfaces, including the swept blade clearances."""
    import numpy as np
    if shells is None:
        shells = installed_shells(p, zones)
    fairing_seams = check_fairing_seams(p, zones)
    def radial(x):
        return np.linalg.norm(x[..., 1:], axis=-1)

    # A polygonal ring's chord lies inside the nodal radius. Use the inscribed
    # radius as a conservative lower bound, including between rotor samples.
    def inner_bound(name):
        wall = zones[name][:, :, 0]
        return radial(wall).min() * np.cos(np.pi/(len(wall)-1))

    clearance = embed = float("inf")
    if p["rotor_ring"]:
        clearance = inner_bound("duct") - radial(shells["rotor_ring"][0]).max()
    tip_edges = {"rotor": 0, "stator": 0}
    rotor_stagger, chord_angles = [], []
    interfaces = 0
    for name, lo, hi in installed_sections(p):
        x = zones[name]
        check_section_rim(lo, x[::-1, 0], zones[lo])
        n = check_section_rim(hi, x[:, -1], zones[hi])
        interfaces += 2
        if name.startswith(("rotor_", "stator_")):
            tip_edges[name.split("_")[0]] += n
    for row, count in (("rotor", p["blades"]), ("stator", p["vanes"])):
        drum = row+"_drum"
        azimuths = []
        low, high = zones[drum][:, :, 0, 0].min(), zones[drum][:, :, 0, 0].max()
        for i in range(count):
            blade = f"{row}_{i+1:02d}"
            root = zones[blade+"_root"][:, :, 0]
            if not low < root[..., 0].min() < root[..., 0].max() < high:
                raise ValueError(f"{blade}: root outside drum")
            embed = min(embed, inner_bound(drum) - radial(root).max())
            if row == "rotor":
                clearance = min(clearance, inner_bound("duct") - radial(shells[blade][0]).max())
            # Measure the chord in the local axial/tangential plane at every span station.
            section = zones[blade][:, :, 0]
            le, te = section[0], section[len(section)//2]
            mid = (le+te)*.5
            azimuths.append(np.arctan2(mid[:, 2], mid[:, 1]))
            tangent = np.cross([1., 0., 0.], mid)/radial(mid)[:, None]
            angle = np.degrees(np.arctan2(np.sum((te-le)*tangent, axis=1), (te-le)[:, 0]))
            key = "rotor_stagger_deg" if row == "rotor" else "ogv_stagger_deg"
            if row == "rotor":
                # Signed subtended angle is independent of the current azimuth
                # and remains continuous across the -pi / +pi branch cut.
                turn = np.degrees(np.arctan2(le[:, 1]*te[:, 2]-le[:, 2]*te[:, 1],
                                             np.sum(le[:, 1:]*te[:, 1:], axis=1)))
                chord_angles.extend(abs(turn))
                rotor_stagger.extend(angle)
                if p["rotor_pitch_ratio"]:
                    target = np.sign(p[key])*360.*p["rotor_pitch_ratio"]/count
                    span = (radial(mid)/p["radius"]-.459)/.541
                    axial = .145*(1.-.24*span)*np.cos(np.deg2rad(p[key]))
                    if (not np.allclose(turn, target, rtol=0., atol=1.e-8)
                            or not np.allclose((te-le)[:, 0]/p["radius"], axial, rtol=0., atol=1.e-10)):
                        raise ValueError(f"{blade}: projected pitch or axial chord differs from the design")
                    continue
            if not np.allclose(angle, p[key], rtol=0., atol=1.e-8):
                raise ValueError(f"{blade}: unexpected stagger from the axial direction")
        # A rigidly misclocked blade retains its stagger and subtended angle.
        # Verify actual centre spacing, including the last-to-first pair.
        residual = np.roll(azimuths, -1, axis=0) - np.asarray(azimuths) - 2*np.pi/count
        if not np.allclose(np.arctan2(np.sin(residual), np.cos(residual)), 0., atol=1.e-10):
            raise ValueError(f"{row}: nonuniform azimuthal pitch at a span station")
    if min(clearance, embed) <= 0:
        raise ValueError("Blade intersects casing or root is not embedded")
    return dict(closed_shells=len(shells), wall_triangles=sum(len(f) for _, f in shells.values()),
                rotor_stagger_range_deg=[float(min(rotor_stagger)),float(max(rotor_stagger))],
                rotor_pitch_deg=360./p["blades"],
                projected_chord_range_deg=[float(min(chord_angles)),float(max(chord_angles))],
                min_projected_overlap_deg=float(min(chord_angles)-360./p["blades"]),
                exact_tip_edges=tip_edges, conforming_end_caps=interfaces,
                open_edges=0, nonmanifold_edges=0, winding_errors=0,
                seam_tolerance_m=p["radius"]*1.e-9, min_rotor_gap_bound_m=float(clearance),
                clearance_surface="rotor_ring" if p["rotor_ring"] else "blade_tips",
                min_tip_gap_bound_m=0. if p["rotor_ring"] else float(clearance),
                min_root_embed_bound_m=float(embed),
                **({"exact_fairing_seams": fairing_seams} if fairing_seams else {}))
