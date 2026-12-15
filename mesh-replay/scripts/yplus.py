def yplus_design(p):
    """Set a nominal first edge. Actual y+ is a solution quantity."""
    target, nu, ut = p["target_yplus"], p["nu"], p["u_tau"]
    if not all(np.isfinite(q) and q >= 0 for q in (target, nu, ut)):
        raise ValueError("Use finite positive y+, nu (m^2/s) and u_tau (m/s)")
    if not target:
        if nu or ut:
            raise ValueError("Supply --y-plus with --nu and --u-tau")
        return None
    if p["case"] == "gust" and (p["equations"] != "rans" or p["backend"] == "numpy"):
        raise ValueError("y+ applies to viscous meshes. Use gust --equations rans with MACH or pyHyp")
    if p.get("first_spacing"):
        raise ValueError("Choose first_spacing or a y+ design target, not both")
    model = "user friction velocity"
    if not nu and not ut and p["case"] == "installed":
        if p["radius"] != .125:
            raise ValueError("The 04F XH1 estimate assumes R=0.125 m. Supply --nu and --u-tau for another radius.")
        # 04F XH1 final slate. Diameter-based turbulent flat-plate proxy, not
        # a local blade, duct, transition or rotating-wall shear prediction.
        nu = 1.46e-5
        cf = .0592*(2.4e6)**(-.2)
        ut = 137.*np.sqrt(.5*cf)
        model = "04F XH1 proxy, Utip=137 m/s, Re_D=2.4e6, flat-plate Cf=0.0592 Re_D^-0.2"
    if min(nu, ut) <= 0:
        raise ValueError("Supply both --nu and --u-tau, or use the installed XH1 example")
    distance = target*nu/ut
    if not np.isfinite(distance) or distance <= 0:
        raise ValueError("Invalid y+ length scale")
    # Leave a margin for the nonuniform march, the cap blend and deformation.
    return dict(model=model, target=target, nu_m2_s=nu, u_tau_m_s=float(ut),
                centre_limit_m=float(distance), first_spacing_m=float(2.*.80*distance))


def wall_distance_summary(p, zones, inside=None):
    """Measure a local projection, before solver wall association and blanking."""
    design = yplus_design(p)
    samples = {}
    for name, x in zones.items():
        if not has_wall(name, p["case"]):
            continue
        d = normal_distance(x)
        keep = ~inside[name][:, :, 0] if inside is not None else np.ones(d.shape, bool)
        if p["case"] == "installed":
            # Buried caps do not face the fluid. Keep all measured raw distances
            # separately in the per-block quality record for diagnostics.
            if name.endswith("_root") or (name.endswith("_tip") and
                    (name.startswith("stator_") or p["rotor_ring"])):
                continue
        if not keep.any():
            continue
        region = name
        row, _, number = name.partition("_")
        section = row in ("rotor", "stator", "wing") and number.isdigit()
        if row in ("rotor", "stator") and number.split("_")[0].isdigit():
            region = row + ("_tip" if name.endswith("_tip") else "_skin")
        samples.setdefault(region, []).append(d[keep])
        if section or name in ("wing", "cowl"):
            # Two faces adjacent to the rounded aftmost contour station.
            band = slice(len(d)//2-1, len(d)//2+1)
            if keep[band].any():
                samples.setdefault(region+"_TE", []).append(d[band][keep[band]])
    def stats(items):
        d = np.concatenate(items)
        out = dict(count=d.size, max_m=float(d.max()), p95_m=float(np.percentile(d, 95)))
        if design:
            y = d*design["u_tau_m_s"]/design["nu_m2_s"]
            out.update(estimated_max=float(y.max()), estimated_p95=float(np.percentile(y, 95)),
                       above_target=int((y>design["target"]).sum()))
        return out
    if not samples:
        raise ValueError("No candidate first wall cells outside the solids")
    regions = {k: stats(items) for k, items in samples.items()}
    pooled = stats([x for k, items in samples.items() if not k.endswith("_TE") for x in items])
    return dict(method="projected first-cell centre, geometric mask" if inside is not None else
                "projected first-cell centre, no inside mask", solver_verified=False,
                worst=max(regions, key=lambda n: regions[n]["max_m"]), overall=pooled, regions=regions)
