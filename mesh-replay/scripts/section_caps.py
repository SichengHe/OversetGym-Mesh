def section_cap(loop, r):
    """H patch at each k, with 2*r intervals across the thickness and no poles."""
    m = len(loop)//2
    if len(loop) != 2*m+1 or r < 1 or 2*r+1 >= m or not np.array_equal(loop[0], loop[-1]):
        raise ValueError("Expected a closed contour with equal counts on the two sides")
    a, b = loop[r:m-r+1], loop[-r-1:m+r-1:-1]
    left = loop[np.arange(r, -r-1, -1) % (2*m)]
    right = loop[m-r:m+r+1]
    v = np.linspace(0., 1., 2*r+1)[:, None, None]
    patch = (1.-v)*a[:, None] + v*b[:, None]
    # For wider caps, carry the curvature at the nose and tail into the
    # interior with a cubic blend. Copy all four boundaries exactly.
    if r > 1:
        u = np.linspace(0., 1., len(a))[:, None, None, None]
        patch += (1.-u)**3*(left-patch[0]) + u**3*(right-patch[-1])
    patch[:, 0], patch[:, -1] = a, b
    patch[0], patch[-1] = left, right
    return patch


def close_section(volume, r=1, end_slope=1.):
    """Turn a y-span collar out at both ends, preserving its wall and midspan."""
    x = volume.copy()
    span = x[:, :, 0, 1]
    extent = np.ptp(span)
    if extent <= 0 or not np.allclose(x[0], x[-1], atol=1.e-10*extent, rtol=0.):
        raise ValueError("Open or degenerate section before capping")
    x[-1] = x[0]
    s = 2.*(span-span.min())/extent-1.
    step = np.linalg.norm(np.diff(x[:-1, x.shape[1]//2], axis=1), axis=-1).mean(axis=0)
    # Split the displacement into in-plane and out-of-plane parts at the rim.
    # The seventh power localises the change near each end. The side and end
    # blocks now share the same diagonal interface, from k=0 through kMax.
    w = s**7
    for axis in (0, 2):
        x[..., axis] -= .30*np.abs(w[..., None])*(x[..., axis]-x[:, :, :1, axis])
    # Near the wall use a local bisector at a square rim. Farther away
    # relax towards a common step to prevent corrugations of outer planes.
    radial = np.linalg.norm(x[..., (0, 2)]-x[:, :, :1, (0, 2)], axis=-1)
    mean = .70*np.r_[0., step.cumsum()]
    if mean[-1] <= 0:
        raise ValueError("Collapsed collar before capping")
    blend = np.exp(-4.*mean/mean[-1])
    x[..., 1] += w[..., None]*(mean + blend*(end_slope*radial-mean))
    return x, section_cap(x[::-1, 0], r), section_cap(x[:, -1], r)


def check_section_rim(name, loop, cap):
    """Compare every layer, including the duplicate node on the section seam."""
    import numpy as np
    r = (cap.shape[1]-1)//2
    rim = np.concatenate((cap[:-1, 0], cap[-1, :-1], cap[:0:-1, -1], cap[0, :0:-1]))
    rim = np.roll(rim, r, axis=0)
    if (cap.shape[1] != 2*r+1 or not np.array_equal(rim, loop[:-1])
            or not np.array_equal(loop[0], loop[-1])):
        raise ValueError(f"{name}: tip perimeter does not exactly match the skin at all layers")
    return len(rim)
