# OversetGym Mesh user guide

[Project overview](README.md) · [MACH image and ADflow walkthrough](MACH.md) · [Watch the two reference frames and cylinder section](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--tandem.mp4)

**From images, video or text to CFD meshes.**

Get a quality-checked mesh and the Python script to rebuild it. MeshReplay is the script generator and verification layer.

[Open the three worked examples](oversetgym.html) · [Read the quality report](VERIFICATION.md)

| Start with | What the source tells us | What we prescribe |
| --- | --- | --- |
| [Dimensioned image](references/cylinder.svg) | Circular section with a diameter of 1 m | Span, outer extent and grid topology |
| [Flight clip](references/gust.mp4) from [XD² Lab](https://sichenghe.github.io/) | Two swept wings in tandem. The website specifies a 0.9 m separation. | Planform details, gust speed, heave, pitch, bending and twist |
| [04F release](examples/installed/README.md) | CGNS, wall families, drum radii and explicit cuts | Use the released configuration and identify any changed inputs |
| Archived [patent drawing](references/jetfoil-patent.png) and [prompt](references/jetfoil.txt) | The drawing shows the fan assembly. The prompt specifies 45 rotating blades and 28 stationary vanes. | Profiles, dimensions and rotation law |

Attach a reference to the $mesh-replay skill in Codex or simply describe the case. The agent interprets the input. Inspect the declared assumptions and settings before relying on a dimension or motion. The offline page illustrates three prepared mappings. The web viewer does not upload files or reconstruct unknown 3D geometry.

For all optional media and meshes, run `./mesh fetch all` with GitHub CLI signed in, then enable **Use fetched files** in the browser. See [optional downloads](DOWNLOADS.md) to select smaller groups. The flight example then plays the local [Blender animation](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--gust.mp4). Play, pause or drag the time slider to compare the video and mesh at the same point in the gust. Choosing **Rigid only** changes the interactive mesh while the video continues to show the flexible wings. The original XD² Lab clip remains the input recorded in the replay script.

Keep the unpacked repository together for offline use. The reference download provides a checked MACH grid at a fixed phase. Extract the `.cgns.gz` file with `gunzip` before opening it in a grid reader. The earlier Blender and PyVista views use the original pyHyp grids with analytic motion. The new MACH script uses IDWarp for elastic deformation. The script download uses the selected settings and current phase. The report summarizes the reference run only. Checks apply before connectivity assembly.

Use **mesh.json** in the viewer to save the selected parameters. From the repository root, run `./mesh build path/to/mesh.json --out trial --check`. The [recipe guide](recipes/README.md) explains units, compatible backends and how the generated script corresponds to the saved grid files. The 04F import requires the separate source release.

To carry the main demo as a single file, run `./mesh fetch meshes media`, then `python3 tools/landing.py`. It creates `verified/oversetgym-standalone.html` with the movie, sample grids and 04F viewer. Keep the checkout for secondary scenes and source files.

Start with two flying wings. Change the distance between them, switch off the tip twist or replay the motion at a different instant. A colleague can regenerate the grid from the same Python file, without an AI session.

[Open the lightweight MeshReplay viewer](index.html) · [First script](examples/gust/replay.py) · [Skill](mesh-replay/SKILL.md)

## Inspect the wing and cylinder meshes

Run `./mesh fetch meshes viewers` to restore the two Plot3D baselines and the interactive HTML files. Add `./mesh fetch blender` if you plan to render the scenes.

Open the [mesh inspector](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--Tandem-3D.html) in a WebGL 2 browser. It starts paused. **Assembly** shows the moving computational domain passing over a fixed ground cylinder. **Cylinder** isolates the actual wall, top and ground faces. **Axial section** cuts the volume through the cylinder axis. Download the local cylinder grid and its script from the side panel.

The [ground cylinder](examples/ground_cylinder/replay.py) is a separate NumPy component with an assumed diameter of 0.53 m and height of 0.62 m. The side has an O-grid with 80 circumferential cells and 24 radial layers. A central square and four curved sectors cover the fluid above the lid. The first cell width is 4 mm on the curved wall and 5 mm normal to the ground and lid. All 13 shared faces match node for node, including the periodic seam. One stationary snapshot contains 100,800 hexahedra in six blocks. Its minimum scaled corner Jacobian is 0.7071. The flat grey plane outside the circular grid is a visual reference. The moving domain has its own grid and solid mask. The two grids still need overset connectivity and solver boundary conditions. Wall spacing has not been validated for a particular Reynolds number or target y+.

To compare against the included baseline use Python 3.11.15 and NumPy 2.4.3. In another environment run the script with `--out my-run` and repeat with `--check --out my-run`. The manifest records the Python and NumPy versions.

~~~sh
python3 examples/ground_cylinder/replay.py --check
~~~

The [moving computational domain](examples/sliding_block/replay.py) is a rigid Cartesian grid of 37 × 25 × 15 nodes with 12,096 hexahedra. Its centre travels 2.25 m along a circular arc and turns 30° over 150 ms. The 925 nodes on its underside slide at z = −1.22 m. The front boundary crosses the fixed cylinder while the wings pass overhead.

| Time | Position of the moving boundary |
| --- | --- |
| 19.4 ms | First contact with the outer edge of the cylinder grid |
| 37.7 ms | First contact with the cylinder wall |
| 70.7 ms | Entire solid inside the computational domain |
| 88.0 ms | Entire cylinder grid inside the computational domain |

Select **Ground** to watch the domain move or **Domain** to see the cylinder enter from the left. The wings rise, pitch and flex relative to the domain. The leader reaches peak heave at 45 ms and the follower at 105 ms. Their 60 ms delay comes from the 0.9 m spacing and prescribed 15 m/s gust speed.

Under **Moving domain**, use **Plot3D** and **Mask** to download the grid and node flags at the same instant. Coordinates stay in the ground frame in both views. The grid retains all 13,875 nodes. The headerless ASCII `.iblank` file follows the same order, with i varying fastest and one line for each (j, k) pair. A zero marks a node on or inside the finite cylinder. A one marks every other node. The viewer hides grid edges that intersect the solid. The mask covers the cylinder only. Fringe selection, donor search, interpolation and a flow solve remain separate.

Select **Script** to reproduce both files at the chosen time. Check the packaged 45 ms sample with `python3 examples/sliding_block/replay.py --check`. The [verification report](VERIFICATION.md#moving-domain) compares the browser exports with NumPy. The original Blender movie retains its local wing view.

To rebuild the offline view from `Tandem.blend`, use Blender 4.5 LTS and Node.js 22. Set `BLENDER` to the executable path if it is outside the usual locations.

~~~sh
./mesh fetch meshes viewers blender
cd tools/tandem_web
npm ci
npm test
npm run build
~~~

For changes to the domain or viewer alone, `npm run build -- --reuse-wings` reuses the embedded wing data from the existing HTML file and skips the Blender export.

### Record the video

The [movie script](tools/tandem_web/movie.js) steps through the bundled inspector at fixed simulation times and streams each frame to FFmpeg. It uses the same camera and mesh data as the interactive page. Each six-second pass represents 150 ms of prescribed motion. The last four seconds show the cylinder and its axial section.

With Node.js 22, Chrome and FFmpeg installed, run the following from the repository root. Set `CHROME` to the path of your Chromium executable if needed. Recording from the included HTML does not require Blender.

~~~sh
cd tools/tandem_web
npm ci
npm run movie
./preview.sh
~~~

These commands regenerate `media/tandem.mp4` and the shorter `media/tandem.gif` used in the README.

## Blender visualization

Run `./mesh fetch blender` to restore the Blender files. To restore the videos and stills, add `./mesh fetch media`.

[Watch JetFoil](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--jetfoil.mp4) · [JetFoil scene](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--JetFoil.blend) · [Watch the gust](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--gust.mp4) · [Tandem wings](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--Tandem.blend) · [Cylinder comparison](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--Cylinder.blend)

Open the self-contained scenes in Blender 4.5 LTS. Space plays or pauses the animation. F12 renders the current camera view with Cycles. The desktop viewport uses solid shading for interactive playback.

The wings use 41 verified mesh snapshots as shape keys over frames 1–121. Intermediate frames interpolate linearly. The teal wave shows the prescribed 1−cos gust with an illustrative vertical scale. The thin outer cages show selected grid lines. The JetFoil rotor and hub turn together while the stator and duct stay fixed. The cylinder panels share a spatial scale. All three scenes visualize mesh geometry before hole cutting.

### Render JetFoil

Select the archived preview for these earlier Blender examples. For the current case use the [04F viewer](examples/installed/interactive.html).

In [the viewer](oversetgym.html), select **JetFoil**, open the archived isolated preview, and choose the earlier Blender video. Keep the `blender_views` directory next to the HTML file. The first four seconds separate and assemble the components for inspection. The prescribed turn starts at frame 97. Follow the gold blade through one revolution, or jump to frames 97, 145, 193, 241 and 289 in Blender to inspect the five verified positions. The film shows selected surface grid lines and a cutaway of the duct. The background grid is hidden.

Render directly from the bundled scene with Blender 4.5 and FFmpeg with `drawtext` and `libx264`. The optional WebP preview uses `libwebp_anim`. Set `BLENDER` to the executable path if needed. Append `--metal` for Apple GPU rendering.

~~~sh
python3 tools/jetfoil_movie.py fan.mp4 --preview fan.webp
~~~

To rebuild the scene from the MACH mesh, first generate the [reference cases](VERIFICATION.md) under `verified/mach`. The Blender script checks the Plot3D file hashes and compares the transformed coordinates of all 78 blocks at each reference position before saving the scene.

~~~sh
blender -b --factory-startup --python-exit-code 1 -P tools/blender_fan.py
~~~

### Render the wings and cylinder

After building the reference cases and 41 flight snapshots, run the following from the project folder with Blender and FFmpeg available.

~~~sh
blender -b --factory-startup --python-exit-code 1 -P tools/blender_flight.py
blender -b --factory-startup --python-exit-code 1 -P tools/blender_cylinder.py
tools/blender_movie.sh
~~~

## PyVista visualization

[Elastic wings](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--gust.html) · [Animation](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--gust.mp4) · [JetFoil](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--jetfoil.html) · [Cylinder](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--cylinder.html) · [Cylinder with background](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--overlap.html)

The PyVista scenes come directly from the pyHyp CGNS grid coordinates. The interactive HTML files show individual reference frames with orbit and zoom. Keep pyvista_views beside oversetgym.html. The web page also retains the lightweight parameter preview. The movie shows 150 ms of prescribed motion in 41 frames. It runs at eight frames per second for inspection.

On macOS, double-click **Open PyVista.command** for the desktop viewer. Space pauses or resumes, dragging rotates the view, the slider selects the frame and R returns to the starting camera. Without the local CGNS files the launcher opens the browser snapshot.

To rebuild from the compact archive, first run tools/verify_sources.py as described in the verification section. The PyVista viewer uses a separate Python environment with PyVista, h5py and NumPy. HTML export needs trame, trame-vtk and trame-vuetify. Movie export uses imageio and imageio-ffmpeg.

~~~sh
python3 tools/flight_frames.py
python3 tools/render_pyvista.py gust
python3 tools/render_pyvista.py jetfoil
python3 tools/render_pyvista.py all --export --movie
~~~

## First run

Open oversetgym.html or index.html in a browser. Select an example and a backend, drag the time slider, then download replay.py into a fresh folder. The viewer renders sampled grids from the recipes. It interpolates between sampled shapes for playback. The script evaluates the full mesh at the selected phase.

For the default MACH option, follow the [image instructions](MACH.md). The cylinder with overset off also has a steady Euler driver. For the NumPy preview, run the following in the download folder on macOS or Linux.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy
python replay.py
python replay.py --check
~~~

Open run/mesh_000.xyz as a formatted multiblock Plot3D grid. Inspect run/manifest.json for settings, versions, units, motion groups, frame times, sampled quality and fingerprints. Change SETTINGS at the top of replay.py and run again with --out trial2. Keep the first run for comparison. Verify the second with --out trial2 --check.

## Ask for a mesh

Copy or link the mesh-replay directory into ~/.codex/skills. Start a new Codex session and try this.

> $mesh-replay Generate two wings 0.9 m apart in a 1−cos gust. Prescribe 13.5 cm of tip bending and 12 degrees of twist. Give me five snapshots and verify the replay.

The skill interprets a request and saves a script. The offline page provides the presets directly. The command line works independently from either interface.

~~~sh
./mesh cylinder --overset off --out plain
./mesh cylinder --overset on --out overlapping
./mesh gust --set wings=2 --set spacing=0.9 --set bend=0.135 --set twist_deg=12 --frames 5 --out flight
./mesh jetfoil --release "$HOME/Downloads/JetFoil_patent_release_2026-12-15.zip" --out fan
./mesh replay --backend mach flight/replay.py --check
~~~

Record how you interpreted a local source with the command below. The CLI records the reference hash and notes inside the generated script and manifest. It uses the explicit parameters supplied by the agent or user. Replay works without the original media.

~~~sh
./mesh cylinder --set radius=0.5 --reference references/cylinder.svg --observed "Diameter 1 m" --assume "Uniform span 1 m" --out drawing
./mesh replay --backend mach drawing/replay.py --check
~~~

Use --script-only to generate a script for another machine. Lengths are metres, time is seconds and angular settings are degrees. A single snapshot uses phase in [0,1]. Multiple frames include both endpoints. These frame options apply to the parametric cases. The 04F import reads one CGNS plus evidence for 40 rotor positions.

## What the three examples teach

| Example | Change one thing | Look for |
| --- | --- | --- |
| Cylinder | Toggle overset | Identical wall points. One extended O-grid versus a short collar and a Cartesian background. |
| Gust | Switch between rigid motion and prescribed bending plus twist | The 0.9 m separation at 15 m/s gives a 60 ms delay. Tip deformation grows quadratically with normalized span. |
| JetFoil | Drag through one revolution | Only 45 rotor blades and their drum move around y. The other 211 blocks are fixed. |

The gust example uses a translating frame and a finite 1−cos envelope inspired by the OversetGym tandem flight demonstration. The response is prescribed. The source clip shows a separate simulation. The example meshes contain no flow fields or source CAD.

The [archived isolated JetFoil preview](examples/jetfoil-preview/replay.py) uses the [cover drawing](https://patentimages.storage.googleapis.com/65/29/39/5a161104e96b7f/US12291977-20250506-D00000.png) from Whisper Aero's [*Propulsor fan array*, US 12,291,977 B2, Fig. 2A](https://patents.google.com/patent/US12291977B2/en). Open the drawing in the viewer to see the hub (205), fan (209), housing (217) and stator vanes (219A). The mesh models one propulsor with idealized dimensions. Only the view cuts away the duct. The script records the original PNG's SHA-256 and the prompt that specifies the blade counts and motion.

## Check a finite wing

The default `gust` mesh has seven blocks. Each wing has a pyHyp collar and two domed tip caps on the MACH backend. Both wings share a Cartesian background. The caps close the physical wall at `kMin`. The outer faces at `kMax` are reserved for overset interpolation.

At `tip_bulge=0.20`, the centre of each undeformed cap rises about **4.81 mm** beyond its rim, 20% of the local section thickness. The rise tapers to zero along the entire rim. Use `--set tip_bulge=0` for a flat cap.

Open `run/manifest.json` and inspect `snapshots[].wall_topology`. For two wings expect `closed_shells=2`, `closed_tips=4` and zero `open_edges`, `nonmanifold_edges` and `winding_errors` in each frame. The mesh also checks that each tip perimeter matches its wing at every layer. The MACH replay verifies the CGNS one-to-one connections.

| Gust setting | Wall and resolution |
| --- | --- |
| `--equations euler` (default) | Slip wall with 4 cells across the cap thickness. Resolve pressure gradients and the tip wake. Euler has no wall y+ target. |
| `--equations rans --first-spacing 2e-5` | Viscous wall with 6 cells across the cap thickness and denser contour and span sampling. The example requests a 20 µm first layer. |

Both settings keep the same rounded trailing edge and closed tips. For RANS you can also size the mesh with `--y-plus 1` and your own `--nu` and `--u-tau` in place of `--first-spacing`. See [MACH meshing choices](MACH.md#5-mesh-a-finite-wing) and [checking y+](MACH.md#6-size-and-check-the-first-layer).

## Change the installed fan

Use [JetFoil 04F](examples/installed/README.md) for the default case. Start with the released CGNS and preserve its surface masks and family names. The replay remarches 73 wall-ended O-grids. The separate `./mesh build-04f` command plans a full rebuild in a new folder. A changed grid needs new solver checks.

### Archived 270-block concepts

Open the [installed fan](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) to inspect the closed rotor and outlet guide vane (OGV) ends. Both rows, the wing and the cowl have matching end caps through all layers. Other installed components have shell checks at `kMin` only. The simpler `jetfoil` layout is an open preview.

The default `installed` geometry draws on [US 12,291,977 B2, figures 7–9 and 12C](https://patents.google.com/patent/US12291977B2/en). With `rotor_ring=True`, the spinner, rotor drum, blades and outer tension ring turn together. The blade tips end inside the ring. Check clearance between the **ring and casing** in each frame. The ring uses part of the nominal `tip_gap`. The OGVs remain attached to the fixed casing.

The dimensions are illustrative. With rotor radius R = 0.125 m, the default tail is 1.74R long (`tail_length`) with exit radius 0.16R (`tail_exit_radius`). This model covers the exterior only and omits internal cooling flow. The ring attachment alone does not establish how the motor drives the rotor.

Select **Centrebody → Rounded** in [Profile](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html) for a smooth spinner and a tail that tapers all the way to the axis. Use `--set streamlined=True` to generate this assumed contour. Leave `tail_exit_radius` at its default when using this option. Only the flat-ended variant uses that radius.

The separate 04F video shows no visible outer ring. Use `--set rotor_ring=False` for a free-tip comparison and measure clearance from the blade tips. The free-tip example below also approximates the shorter tail in that view. The 04F XH1 operating point enters only the optional [first-layer estimate](MACH.md#6-size-and-check-the-first-layer).

~~~sh
./mesh replay --backend mach -m pip install manifold3d==4.0.0
./mesh installed --preview --frames 5 --out banded
./mesh installed --preview --set rotor_ring=False --set tail_length=0.68 --set tail_exit_radius=0.045 --out free-tip
~~~

In the single-frame free-tip check, all 45 rotor caps remained exposed after trimming and the minimum blade-to-housing gap was 3.378 mm. The default ring encloses those caps. Its outer surface came within 2.020 mm of the casing across the five samples.

Compare the [baseline](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) with an [assumed overlapping rotor](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--projected--interactive.html) along the shaft. Both viewers pause at zero degrees. Figures 6A–B describe overlap without specifying the angle. The optional setting below keeps the axial chord and sets the projected leading-to-trailing-edge angle to 1.08 × 8° = 8.64° at each span station. This changes blade length and twist. Read `wall_topology` for projected overlap and `junctions` for the minimum 3D separation of adjacent untrimmed blades.

~~~sh
./mesh installed --preview --frames 5 --reuse banded/run --set rotor_pitch_ratio=1.08 --out twisted
./mesh replay --backend mach twisted/replay.py --check
~~~

### Rebuild a component

Use `--reuse` with an existing installed **run** folder and a fresh output folder. Changing the tail length also moves its end cap. The generator detects both changes from their surfaces. To force regeneration even for an unchanged surface, repeat `--remesh LABEL` for each pyHyp call you want to rerun.

~~~sh
./mesh installed --preview --frames 5 --reuse banded/run --set tail_length=1.81 --out longer
./mesh installed --preview --frames 5 --reuse banded/run --remesh tail --out refreshed
./mesh replay --backend mach longer/replay.py --check
~~~

Each installed run saves compressed reference volumes in `run/march_cache/`. Reuse requires matching surfaces, marching settings, code and dependency fingerprints. `--remesh blade` forces both blade rows because they share that label. Motion, mesh quality, CGNS output and enabled junction checks run again for the full assembly.

Read `longer/run/reuse.json` for reused and regenerated calls plus changed, added, removed and bitwise unchanged reference blocks. The replay check verifies the local cache and regenerates independently from scratch. You can move the new case without the original run.

After editing a saved script, use the same options on the replay command. For example, `./mesh replay --backend mach banded/replay.py --reuse banded/run --remesh rotor_ring --out ring-trial` writes the new manifest directly in `ring-trial`. Verify it with `./mesh replay --backend mach banded/replay.py --check --out ring-trial`.

## Use pyHyp or your own surface

The default `mach` backend uses pyHyp for body grids, cgnsutilities for Cartesian backgrounds and CGNS, and IDWarp for elastic motion. It prescribes wall displacement and lets IDWarp propagate it into the volume before rigid placement. The CLI retains `--backend pyhyp` for the original analytic deformation and `--backend numpy` for a portable Plot3D preview. Neither preview path uses IDWarp.

~~~sh
./mesh gust --frames 5 --out marched
./mesh replay --backend mach marched/replay.py --check
./mesh surface --input wing.xyz --set closed=True --set distance=0.05 --set first_spacing=0.0005 --set layers=17 --out custom
~~~

The surface entry point accepts formatted multiblock Plot3D, i-fastest and nk=1, with outward i-cross-j normals. It copies the input beside replay.py. Inspect patch junctions and edge conditions before using an unfamiliar grid. Split collapsed poles and caps first. For a y-span wing use root_y, half_span and axis_x, then prescribe heave, pitch_deg, bend and twist_deg. This default law treats all input patches as one moving body.

Declare `--set closed=True` for one complete shell with no handles, such as a free wing with both tips supplied. This checks the supplied wall and does not fill missing patches. Use `--set closed=False` (default) for intentional openings such as a symmetry cut. Closure is then unverified. Record the intended boundary condition at each opening.

Use the [official container](MACH.md) or an environment with compiled pyHyp, IDWarp and cgnsutilities. The launcher detects an optional Apple Silicon build in ~/Library/Caches/MeshReplay. The included tools/bootstrap-mac.sh targets a pre-existing mach-pyhyp conda environment and Homebrew PETSc 3.24, CGNS, Open MPI, libomp and gfortran. It builds pyHyp 2.6.3 and IDWarp 2.6.4 in the user cache. The accompanying patches adapt PETSc Fortran calls and the macOS linker. The [native environment](STACK.md) covers meshing. The ADflow driver needs a separate solver installation and has only been checked through input preparation here. Other platforms can use their own pyHyp installation. See the [upstream installation guide](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/install.html).

## Keep the interface small

The editable script defines two operations. The build function returns ordered blocks with unique names, motion groups and reference coordinates shaped (ni, nj, nk, 3). Motion starts from that immutable reference. For elastic MACH cases, mach_motion sends only the wall positions to IDWarp before applying rigid placement. New geometry or motion laws can use these functions directly.

Use existing [CGNS conventions](https://cgns.org/standard/SIDS/time.html) for mesh exchange. This release writes one grid per frame. The versioned [JSON recipe](mesh-replay/mesh.schema.json) specifies the input. The manifest records the replay environment and maps those inputs to grid files, quality metrics and hashes.

The check builds in a temporary directory, compares the manifest and Plot3D hashes, then checks saved CGNS zone coordinates, units and motion families where present. It expects the same script and software environment. Rebuild a local baseline after changing machines or dependencies. It makes no cross-platform bitwise guarantee.

## Scope and verification

Use `./mesh check-cfd path/to/run` to inspect saved MACH grids without rerunning mesh generation. For installed fans and gust wings, `--overlap` adds a geometric stencil screen. See the [CFD preflight report](CFD_CHECK.md) for prerequisites, exit codes and examples. The [software list](STACK.md) distinguishes the active mesh and viewer packages from solver and optimization dependencies.

These are educational structured grids. Overlap placement leaves hole cutting, donor search, interpolation weights and assembly to a solver or connectivity tool. Check boundary assignments and active donors throughout the motion. Only the single-grid MACH cylinder has a built-in Euler driver. Wall resolution, aerodynamic loads and structural response still require case-specific verification. The check requires positive scaled Jacobians at the eight corners of each cell in each exported frame. It does not certify the cell interior, overset interpolation or unsampled times.

~~~sh
./mesh replay --backend mach -m unittest discover -s tests
tests/replay.sh numpy /tmp/mesh-numpy-new
tests/replay.sh pyhyp /tmp/mesh-pyhyp-new
# In a fresh unpacked archive, create the reference set before rebuilding the full page.
./mesh replay tools/verify_sources.py verified
./mesh replay tools/verify_sources.py --backend mach verified/mach
./mesh replay tools/quality_evidence.py
./mesh replay --backend mach tools/build_demo.py
~~~

The last command regenerates the offline viewer and bundled MACH examples from the templates. The pyHyp test also runs cgnscheck when available. See [verification results](VERIFICATION.md).
