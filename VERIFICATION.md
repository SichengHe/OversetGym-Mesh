# OversetGym Mesh verification

## Parameter mapping and downloads

The [recipe table](recipes/README.md#checked-examples) gives measured block, cell and frame counts. Run `./mesh build recipes/gust.json --out flight --check` to verify a new case, then `./mesh verify flight` to repeat the comparison. The [recipe tests](tests/test_recipes.py) cross-check the schema and web downloads, change a radius, verify the change in coordinates and reject altered files. Use `./mesh schema` to regenerate the [JSON Schema](mesh-replay/mesh.schema.json) after intentional template changes.

Use `python3 tools/check_media.py --staged` to measure the source ZIP from the Git index. The limits are 10 MB for the ZIP, 6.5 MB per tracked display file and 3 MB of tracked video in total, in decimal units. Full-resolution media and grid downloads live in the [versioned release](DOWNLOADS.md). The compact WebP previews stay with the source. Use `./mesh fetch --check all` after restoring all downloads to compare both byte counts and SHA-256 digests.

## JetFoil 04F release

[The 257-block audit](examples/installed/audit.json) covers all 19,633,626 hexahedra. The minimum scaled corner Jacobian was 0.227060, in the passage. No missing or multiply assigned boundary faces were found. The largest absolute coordinate error after marching the two blade rows was 1.74 × 10⁻¹⁶ m. The source solver evidence and local checks have [different scopes](examples/installed/README.md#what-passed). The following smaller cases remain available to reproduce the earlier comparisons.

## JetFoil 04F wall fields

[Explore the wall fields](https://xd2lab.github.io/oversetgym/#solution) from Dewang Sahay’s *JetFoil patent fan in a hover crosswind*, 04F results package, 15 November 2026. This ADflow test case uses unsteady RANS with Spalart–Allmaras, a 12.4 m/s crosswind and a rotor speed of 10,478 rpm. No experimental validation is available for this fan.

The viewer shows one instant, recorded step 489 of 504 (absolute step 609, segment 09, step 9). The rotor starts this segment at 240° and turns −0.5° per step about +y. The display fixes it at 235.5° while the camera remains free. The separate mesh tab lets you turn the blades.

### Data selection and checks

- Read the ZIP central directory from the end of the archive. Request the compressed surface member and its run metadata by byte range, checking for HTTP 206 and the requested `Content-Range` before reading the body. This used 16.36 MB of a 1.48 GB archive. The volume solution and other time steps stayed on the server.
- The [exporter](tools/jetfoil_04f_surface.py) strips the CGNS rind, matches whole structured wall patches and checks every vertex to within 10⁻⁷ m after applying the rotor angle. It rejects ambiguous or duplicate assignments, unmatched viewer faces and changes in the grid or the selected data.
- All 354,372 wall quads in the mesh preview have a match. An additional 272,848 quads cover the blade roots, shrouds, inner drums and end strips. The exporter checks the repeated geometry of each blade row against the solver coordinates to within 10⁻⁷ m. Each instance retains its own values and mask.
- Across all 2,771 wall patches, 570,253 of 627,220 cells have `Iblank` equal to 1 or −1. The viewer removes both triangles of each inactive quad from the drawing and picking lists, allowing underlying active patches to show through. No value is interpolated across a blanked region. At a boundary the renderer samples the covered portion of the pixel to avoid picking up the colour of a masked neighbour.
- The exporter computes pressure relative to the freestream as `(Pressure − 1) × 101.325` kPa, reads `CoefPressure` directly and takes the Euclidean norm of the three `SkinFriction` components. It checks the pressure against the supplied coefficient and freestream Mach number.
- The browser reads the [base fields](https://xd2lab.github.io/oversetgym/wall-0489.bin) and [junction surfaces and fields](https://xd2lab.github.io/oversetgym/wall-0489-joins.bin) in structured face order. Together they take 3.34 MB. Quantization increments are 1 Pa, 0.02 in Cp and 1/30,000 in |Cf|. Colour limits of ±12 kPa, ±120 and 0–1 apply to the display only. Click a coloured face to read its stored value.

### Rebuild the web view

Use Node.js and Python with NumPy. For a local copy of the published visualization, run the following from the project root.

```sh
npm ci --prefix tools/tandem_web
python3 tools/jetfoil_04f_view.py --site --out verified/web
curl -fL https://xd2lab.github.io/oversetgym/wall-0489.bin -o verified/web/wall-0489.bin
curl -fL https://xd2lab.github.io/oversetgym/wall-0489-joins.bin -o verified/web/wall-0489-joins.bin
python3 -m http.server 8000 --bind 127.0.0.1 --directory verified/web
```

Open [the local viewer](http://127.0.0.1:8000/jetfoil.html?mode=solution). To regenerate the field file from the original surface output, replace both download commands with the following. This requires h5py and the CGNS `adf2hdf` utility for ADF input. The source CGNS is separate from the grid release.

```sh
python3 tools/jetfoil_04f_surface.py ta_LT_nac_rec09_000_surf_Timestep0009.cgns \
  --out verified/web/wall-0489.bin --joins verified/web/wall-0489-joins.bin
```

### Pressure video

The [18.75-second film](https://xd2lab.github.io/oversetgym/#video) uses four animations from Dewang Sahay’s 15 November 2026 results package. Each view replays a separate interval. The playback rate is for inspection. The angle is cumulative rotor travel, while the interactive snapshot reports the rotor orientation about +y.

| Playback | Source and quantity |
| --- | --- |
| 0–7.75 s | `rotor_revolution.gif` shows wall pressure relative to the freestream in kPa. Three magenta blades mark rotation during spin-up and recording. |
| 7.75–12.75 s | The first 60 frames of `rotor_in_duct.gif` and the last 60 of `blade_pressure.gif` follow the first 120 recorded steps at 0.5° per step. The camera stays aligned as the duct is removed. |
| 12.75–18.75 s | `wall_pressure_movie.gif` shows pressure minus the 96-step moving average on stationary walls. The signed logarithmic scale is in Pa. The grey rotor provides context. These data describe pressure fluctuations on solid surfaces. |

The [movie script](tools/tandem_web/pressure_movie.js) checks the four GIF hashes. It preserves the source frame order and holds each of the 72 fluctuation frames for two video frames. With Chrome, FFmpeg and the Node dependencies above installed, point it at the original animation directory.

```sh
node tools/tandem_web/pressure_movie.js /path/to/02_animations verified/pressure-film
```

## JetFoil 04F viewer tour

The [16-second capture](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-04f.mp4) runs the same [offline viewer](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--JetFoil-04F-viewer.zip) distributed with the project. It drives the angle slider, presets, camera drag and zoom in Chrome. The controls are sized for video and an overlaid pointer follows the gestures. The angle is prescribed for inspection. The 122 near-body zones supply the displayed surfaces and slices. Background blocks are omitted.

Use Node.js, Chrome and FFmpeg with H.264 and animated WebP support. From the repository root choose a fresh output folder.

```sh
cd tools/tandem_web
npm ci
npm run film:04f -- ../../verified/jetfoil-tour
cd ../../verified/jetfoil-tour
ffmpeg -i jetfoil-04f.mp4 -vf 'setpts=0.60*PTS,fps=12,scale=864:540:flags=lanczos' -an -c:v libwebp_anim -quality 76 -compression_level 4 -loop 0 jetfoil-04f.webp
```

For framing checks, append `--stills` to the npm command and skip the FFmpeg step. The WebP preview plays the tour in 9.6 seconds. The recording has 384 frames at 1440 × 900 and 24 fps. Rebuild the viewer from the CGNS with the [case instructions](examples/installed/README.md#rebuild-or-rerun-the-donor-checks). The earlier CAD film below uses the archived 270-block geometry.

## MACH workflow

See the [software and version list](STACK.md) and the [separate CFD checks](CFD_CHECK.md). The latter check every face for missing or duplicate assignments and screen possible overset donors. The archived 270-block fans have zero BC records despite passing the file-format and geometry checks.

These results use pyHyp 2.6.3, cgnsutilities 2.9.0, IDWarp 2.6.4 for the elastic wings, Python 3.11.15 and NumPy 2.4.3 on Apple Silicon. All four cases passed replay. All 12 CGNS snapshots passed `cgnscheck` without warnings or errors.

| Case | Blocks | Frames | Min. scaled Jacobian | Max. aspect ratio | Max. first-layer angle | Max. layer ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cylinder, Euler boundaries | 1 | 1 | 0.9992 | 8.3 | <0.01° | 1.108 |
| Cylinder with background | 2 | 1 | 0.9992 | 38.5 | <0.01° | 1.110 |
| Tandem wings with closed tips, IDWarp | 7 | 5 | 0.1426 | 34.1 | 66.06° | 1.551 |
| JetFoil, isolated layout with open blade ends | 78 | 5 | 0.6852 | 553.7 | 22.71° | 1.838 |

The five wing samples cover phases 0, 0.25, 0.5, 0.75 and 1. A denser sweep of the 39,232-cell grid passed independent replay and `cgnscheck` at all 41 phases. The five shared coordinate fingerprints matched exactly. The denser sweep caught a minimum scaled Jacobian of 0.1425 on the second wing tip near phases 0.3 and 0.7 and a maximum first-layer angle of 66.89°. The tests compare prescribed wall coordinates with IDWarp output, check that interior motion differs from the analytic preview and verify repeatability after changing phase. An imported 49 × 33 Plot3D wing surface also passed a three-frame replay with bending and twist.

In each wing frame, all four domed tips matched the skin through all nine k-planes. Each wall formed one outward shell with zero open or nonmanifold edges. CGNS readback checked all cap and contour connections, including their directions. Tests disconnect a cap away from the wall and corrupt a stored connection. Both defects stop verification. The [installed fan checks](examples/installed-preview/README.md) cover a separate 270-block assembly.

A single RANS wing at maximum deflection (`--set wings=1 --set phase=0.5 --equations rans --first-spacing 2e-5`) passed replay and `cgnscheck`. Its 38 planes and six cells across each tip gave a minimum scaled corner Jacobian of 0.08749. First edges measured 10.93–20.52 µm, maximum wall-normal deviation reached 65.76° and maximum local layer ratio reached 1.367. The 20 µm input and 1.2 nominal growth describe the march. The swept rim still needs work for a viscous calculation. No flow or wall y+ was computed.

Changing only the tail length from 1.74 R to 1.81 R reused 20 of 22 pyHyp marches. A comparison of CGNS coordinates confirmed bitwise identity in all 264 unchanged blocks. This saves local marching work. Regenerating motion, masks, junction audits and files still takes time.

The [installed rotor comparison](examples/installed-preview/README.md#compare-the-two-rotors) changes one pyHyp template. In both the five-frame preview and the one-frame near-wall design, 135 blade and cap blocks changed. The other 135 were bitwise identical by CGNS zone name. Both variants and their sizing runs passed independent replay and `cgnscheck` across 12 files. The tests include a blade rotated out of position without changing its stagger. This must fail the adjacent pitch check.

The CLI identifies the worst frame and block per metric. Each entry under `snapshots[i].quality[block]` in `run/manifest.json` records the following measurements.

- The minimum signed determinant in m³ and its normalized value cover all eight corners of every hexahedron. Nonfinite coordinates, collapsed edges or nonpositive determinants stop export.
- Aspect ratio compares the longest and shortest of the twelve edges in each cell. Adjacent spacing ratio compares successive lengths along every logical grid direction.
- For known wall patches, first-layer edge lengths are in metres. The angle measures deviation from the local surface normal. Layer growth is the larger ratio of successive edge lengths in the marching direction.

Review the wing wall angle and JetFoil aspect ratio before using these grids in a flow calculation. No universal cutoff is imposed on anisotropy or growth. These diagnostics do not check cell interiors, target y+, donor coverage or flow accuracy.

The single-grid cylinder has two matching seam connections and four physical boundary faces. A negative test removes a seam connection and verifies rejection. The [ADflow example](MACH.md) has been verified through CGNS input preparation. The Docker-based solve has not been run here.

~~~sh
./mesh replay --backend mach -m unittest discover -s tests
./mesh replay --backend mach tools/verify_sources.py --backend mach verified/mach
~~~

Use a fresh output directory when regenerating a reference set.

## JetFoil CAD to mesh

The [19-second film](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-cad-to-mesh.mp4) opens with [Figure 2A from US 12,291,977 B2](https://patents.google.com/patent/US12291977B2/en). The [orthographic camera](tools/tandem_web/fan_camera.js) uses the ellipse of the rotor front rim and the shaft direction to line up the [rounded fan](examples/installed-preview/streamlined/replay.py) with the drawing. Between 1.48 and 3.76 s a moving plane cuts through the actual wall geometry, revealing the spinner, rotor, guide vanes and tail in place. The drawing fades out before the camera moves at 3.85 s. The renderer shades the same surfaces and reveals the structured grid edges.

The [registration tests](tools/tandem_web/fan_camera.test.js) check four projected landmarks through frame 92 (counting from zero). For 22 points sampled by hand on the visible rotor front rim, the distance to the projected mesh rim has an RMS of 2.17 pixels and a maximum of 5.70 pixels at 1920 × 1080. This measures alignment in the film. The rounded nose, blade profiles and tail are design assumptions.

Run `./mesh fetch viewers` first. The script verifies the replay fingerprint and reads the wall planes from the downloaded viewer. The exploded offsets, section plane and grid reveal are presentation choices. The rotor follows a prescribed turn in eight seconds. The 535,920 cells include the three background grids, hidden in the cutaway. The original overlapping blocks still need donor connectivity for CFD.

To rebuild from the checked-in viewer with Node.js 22, Chrome and FFmpeg, run the commands below from the repository root. Pick a fresh output path.

~~~sh
npm --prefix tools/tandem_web ci
npm --prefix tools/tandem_web test
FAN_MP4="$PWD/jetfoil-preview.mp4" npm --prefix tools/tandem_web run fan-film
npm --prefix tools/tandem_web run fan-film -- --stills "$PWD/jetfoil-stills"
ffmpeg -n -i jetfoil-preview.mp4 -vf 'fps=10,scale=800:450:flags=lanczos' -c:v libwebp_anim -lossless 0 -q:v 78 -compression_level 4 -loop 0 -an jetfoil-preview.webp
~~~

## Airfoil collar video

[Airfoil collar mesh](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--airfoil-collar.mp4) shows the first wing in the MACH gust case at phase zero. The renderer checks the Plot3D hash, the periodic section seam, the dimensions and the recorded minimum scaled corner Jacobian. It reads all nine k-planes from `wing_1` and both tip blocks, and verifies the two cap perimeters at every plane. Every completed layer uses the original nodes. Between planes, only the advancing front is interpolated. The camera cuts the wing at midspan, then repeats the march on a spanwise segment. The 19-second timeline illustrates grid construction and carries no physical time.

With a MACH environment, Node.js 22, Chrome and FFmpeg, run the following from the repository root. Choose a fresh output folder for the grid.

~~~sh
./mesh gust --backend mach --frames 5 --out collar-source
./mesh replay --backend mach collar-source/replay.py --check
(cd tools/tandem_web && npm ci)
COLLAR_RUN="$PWD/collar-source/run" npm --prefix tools/tandem_web run collar
~~~

The default input is `verified/mach/gust/run`. Set `COLLAR_MP4` to an absolute path to keep the bundled video unchanged. The annotation measures the Euclidean k-edge length at zero-based indices i = 12 and j = 16, from 1.98 mm in the first layer to 21.25 mm in the last.

## Earlier NumPy and pyHyp references with analytic motion

The archived three-block wing data and the corresponding flight renders predate the closed tips. Use the seven-block MACH example above for current wing checks.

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
