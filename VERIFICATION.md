# OversetGym Mesh v0.2 verification

The local run used Python 3.11.15, NumPy 2.4.3, patched pyHyp 2.6.3 and cgnsutilities 2.9.0 on Apple Silicon for the marching backend. The NumPy runs used a separate Python environment. Each row was built and regenerated from the saved script with each backend. All eight checks matched their own baselines.

| Preset | Blocks | Frames | Minimum corner scaled Jacobian, NumPy | Minimum corner scaled Jacobian, pyHyp |
| --- | ---: | ---: | ---: | ---: |
| Cylinder | 1 | 1 | 0.9992 | 0.9992 |
| Cylinder with background | 2 | 1 | 0.9992 | 0.9992 |
| Wings | 3 | 5 | 0.4962 | 0.4482 |
| JetFoil | 78 | 5 | 0.5247 | 0.6852 |

All twelve exported CGNS frames passed cgnscheck without warnings or errors. The readback compared zone coordinates, units, coordinate exponents and motion families. Values in the table describe the exported cells before any overset hole cutting.

Six tests cover reference provenance for all three input types, identical cylinder walls, the follower delay and path independence, rotating group membership, inverted cell detection, and standalone replay with a deliberately damaged output. Browser checks covered both desktop and 390-pixel layouts. Downloaded pyHyp scripts for each of the three examples ran and passed their own replay checks.

A separate three-frame test imported a regular Plot3D surface and applied prescribed motion. A legacy seven-patch aircraft surface failed the collapsed-edge preflight. MeshReplay reports the affected patches before calling pyHyp. It cannot automatically rebuild those caps.

The local verified folder contains generated scripts, grids and manifests. The compact archive omits that folder. Run ./mesh replay tools/verify_sources.py verified in a fresh checkout to regenerate the full set.

## What the quality panel measures

| Reference | Cells per frame | Max. first-layer deviation | Max. adjacent layer ratio |
| --- | ---: | ---: | ---: |
| Cylinder | 7,680 | <0.01° | 1.108 |
| Cylinder with background | 20,224 | <0.01° | 1.110 |
| Two wings | 36,672 | 43.65° | 1.450 |
| JetFoil | 194,648 | 19.97° | 1.300 |

The minimum signed scaled Jacobian covers all eight corners of every cell. The other two diagnostics apply to the pyHyp body grids only. The angle compares the first off-wall edge with the local surface normal estimated from neighboring wall nodes. The ratio is the larger of two consecutive layer lengths divided by the smaller. Values are extrema across the saved frames. These checks do not establish near-wall resolution, watertightness or solver accuracy. The 43.65° local deviation for the wings merits further work before a viscous simulation.

For JetFoil we increased the blade marching-point count from 6 to 12, adjusted pyHyp smoothing and marched the hub along elliptical meridian normals. The five-frame minimum scaled Jacobian increased from 0.167 to 0.685 and the maximum blade-layer ratio fell from 5.55 to 1.30. The k=0 wall geometry was preserved. These values describe this example and are not universal thresholds.

The three source interpretations are documented examples. They do not measure automatic reconstruction accuracy. The clip uses a separate simulation from XD² Lab. No trajectories were fitted from video pixels.

## PyVista

PyVista 0.46.4 and VTK 9.5.2 rendered the reference wall grids, collar surfaces, grid sections and background slices. The visualization checks the CGNS coordinate digest against the manifest before plotting. The 41-frame flight replay matched all five original coordinate sets at the shared times. The supplied movie has 41 frames at 1440 × 960. The native desktop viewer was checked during playback. The HTML exports are orbitable snapshots.

## Blender

The Blender 4.5.17 scene was reopened and evaluated at all 41 source times for both wing walls. The maximum absolute coordinate difference relative to the original Plot3D output was 1.76 × 10⁻⁷ m or less. The native animation lasts 121 frames at 24 fps. The MP4 preview shows the 41 source snapshots at 8 fps. The front and rear wings reach peak response at 45 ms and 105 ms respectively.

## Moving domain

The 37 × 25 × 15 grid sweeps over the stationary cylinder. At 41 equally spaced times the minimum scaled corner Jacobian of the moving grid was 1.0000. The viewer tests compare every node flag against the cylinder equation in ground coordinates. Contact times in the [guide](GUIDE.md#inspect-the-wing-and-cylinder-meshes) describe the geometric boundary. The first grid node can enter the solid slightly later.

| Time (ms) | 0 | 45 | 75 | 105 | 150 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Inactive nodes | 0 | 35 | 140 | 150 | 145 |

At these five times, the Ground and Domain views exported identical grids and masks. NumPy reproduced the masks byte for byte and the maximum absolute coordinate difference was less than 1.4 × 10⁻¹⁵ m. The cylinder mask alone does not establish overset connectivity.
