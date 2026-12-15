def curve_wingtips(p, lo, hi):
    """Bow the free tips outward, keeping the full collar interface fixed."""
    import numpy as np

    bulge = p["tip_bulge"]
    # Taller crowns can fold the collar at peak IDWarp deformation.
    if not 0. <= bulge <= .30:
        raise ValueError("tip_bulge must be between 0 and 0.30 of the local section thickness")
    if bulge == 0.:
        return
    for sign, cap in ((-1., lo), (1., hi)):
        # The H patch runs chordwise in i and across the thickness in j.
        # Taper the parabolic crown at both ends of the chord, where the
        # first and last i lines already follow the airfoil contour.
        u = np.linspace(-1., 1., cap.shape[0])[:, None]
        v = np.linspace(-1., 1., cap.shape[1])[None, :]
        thickness = np.linalg.norm(cap[:, 0, 0] - cap[:, -1, 0], axis=-1)
        height = bulge * thickness[:, None] * (1. - u**6) * (1. - v**2)
        # Translate each interior k-line as a whole to retain its spacing.
        cap[1:-1, 1:-1, :, 1] += sign * height[1:-1, 1:-1, None]
