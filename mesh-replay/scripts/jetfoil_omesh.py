"""Periodic, wall-ended blade rows for a cylindrical duct.

Geometry and marching parameters follow Dewang Sahay's JetFoil 04F LT_nac
release (2026-12-15), shared/ducted_fan/mesh/blade_omesh.py. This independent
NumPy implementation advances all radii together, starting from a wall skin.
Use a different topology for a free tip or open clearance.
"""
import numpy as np


def periodic_unit(v):
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    if not np.all(np.isfinite(length)) or np.any(length <= 0):
        raise ValueError("Degenerate edge or normal while growing the blade grid")
    return v/length


def march_wall(wall, radii, *, layers=32, first=30e-6, growth=1.25, cap=0.00075):
    """Return (i around section, j radius, k outwards, xyz) with a repeated seam."""
    wall = np.asarray(wall, float)
    radii = np.asarray(radii, float)
    if (wall.ndim != 3 or wall.shape[2] != 3 or wall.shape[0] < 5 or
            radii.shape != (wall.shape[1],) or len(radii)<2 or
            not np.all(np.diff(radii)>0) or radii[0] <= 0 or
            not np.allclose(wall[0],wall[-1],rtol=0,atol=1.e-12)):
        raise ValueError("Expected closed sections on increasing drum radii")
    if layers < 1 or not (0 < first <= cap and growth >= 1 and np.isfinite([first,growth,cap]).all()):
        raise ValueError("Invalid blade spacing")
    if not np.allclose(np.hypot(wall[...,0],wall[...,2]),radii,rtol=0,atol=1.e-11):
        raise ValueError("Blade stations must coincide with the drum radii")
    # Use a continuous circumferential coordinate even across the angle branch cut.
    angle = np.unwrap(np.arctan2(wall[...,0],wall[...,2]),axis=0)
    if np.max(abs(angle[-1]-angle[0])) > 1.e-10:
        raise ValueError("A blade loop must not encircle the axis")
    uv = np.stack((angle[:-1]*radii, wall[:-1,:,1]), axis=-1)
    # Positive signed area in (r*theta,y) gives clockwise outward normals.
    following = np.roll(uv,-1,axis=0)
    if np.any(np.sum(uv[...,0]*following[...,1]-uv[...,1]*following[...,0],axis=0)<=0):
        raise ValueError("Reverse clockwise blade loops before marching")
    steps = np.minimum(first*growth**np.arange(layers,dtype=float),cap)
    fractions = np.cumsum(steps)
    fractions /= fractions[-1]
    volume = np.empty((*wall.shape[:2],layers+1,3))
    volume[:,:,0] = wall

    def tangent(points):
        return periodic_unit(np.roll(points,-1,axis=0)-np.roll(points,1,axis=0))

    for k, (ds, f) in enumerate(zip(steps,fractions),1):
        n = tangent(uv)[...,::-1]*[1.,-1.]
        for _ in range(2+int(40*f)):
            n = periodic_unit(np.roll(n,1,0) + 2*n + np.roll(n,-1,0))
        uv = uv + ds*n
        for _ in range(3):
            t = tangent(uv)
            curvature = np.roll(uv,1,0)+np.roll(uv,-1,0)-2*uv
            uv += (.15*f*f)*np.sum(curvature*t,axis=-1,keepdims=True)*t
        theta = uv[...,0]/radii
        volume[:-1,:,k,0] = radii*np.sin(theta)
        volume[:-1,:,k,1] = uv[...,1]
        volume[:-1,:,k,2] = radii*np.cos(theta)
    volume[-1] = volume[0]
    return volume


def turn(points, radians):
    """Right-handed rotation about +y. The 04F rotor advances at negative angles."""
    c,s = np.cos(radians),np.sin(radians)
    out = points.copy()
    out[...,0] = c*points[...,0]+s*points[...,2]
    out[...,2] = c*points[...,2]-s*points[...,0]
    return out


def verify_rows(blocks):
    """Rebuild both O-grid templates and check every blade and vane against CGNS."""
    rows = {}
    for row, count, family in [('R1',45,'blade_R1'), ('S',28,'vane_S')]:
        drum = blocks[f'drum_{row}.00001'].coords
        radii = np.hypot(drum[0,0,:,0],drum[0,0,:,2])
        if drum.shape[0] != 721 or not np.allclose(radii[[0,-1]],[.0625,.125],rtol=0,atol=1.e-12):
            raise ValueError(f"{row} drum pitch or radii differ from LT_nac")
        # Every radial plane must be cylindrical. Only i is periodic.
        if not np.allclose(np.hypot(drum[...,0],drum[...,2]),radii,atol=1.e-12,rtol=0):
            raise ValueError(f"Non-cylindrical {row} drum")
        wall = blocks[f'{row}_b00.00001'].coords[:,:,0]
        template = march_wall(wall,radii)
        margin = min(template[...,1].min()-drum[...,1].min(),
                     drum[...,1].max()-template[...,1].max())
        if margin <= 0:
            raise ValueError(f"{row} grid extends outside its drum")
        worst = 0.
        for k in range(count):
            b = blocks[f'{row}_b{k:02d}.00001']
            if b.coords.shape != template.shape:
                raise ValueError(f"{b.name}: unexpected blade dimensions")
            for bc in b.bocos:
                pr = np.asarray(bc.ptRange)
                if pr[1,0] == pr[1,1]:
                    ok = bc.internalType == 'bcwallviscous'
                elif pr[2,0] == pr[2,1] == 1:
                    ok = bc.family == family and bc.internalType == 'bcwallviscous'
                else:
                    ok = pr[2,0] == pr[2,1] == template.shape[2] and bc.internalType == 'bcoverset'
                if not ok:
                    raise ValueError(f"{b.name}: incompatible wall, seam or outer BC")
            rebuilt = turn(template,2*np.pi*k/count)
            error = float(np.max(abs(rebuilt-b.coords)))
            if not np.isfinite(error) or error>1.e-10:
                raise ValueError(f"{b.name}: O-grid replay differs by {error:.3g} m")
            worst = max(error,worst)
        rows[row] = dict(blades=count, drum_theta_cells=drum.shape[0]-1,
                         min_axial_margin_m=float(margin), max_coordinate_error_m=worst)
    return rows
