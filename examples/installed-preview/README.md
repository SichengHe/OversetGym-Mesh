# Archived 270-block fan in a wing segment

For the current grid see [JetFoil 04F](../installed/README.md). These concept cases preserve the earlier film and paper inputs.

[Watch CAD to mesh with the rounded centrebody](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-cad-to-mesh.mp4) · [Rebuild the film](../../VERIFICATION.md#jetfoil-cad-to-mesh)

[Explore the 3D mesh](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) · [Watch the flat-ended model in Blender](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--installed.mp4) · [Open the Blender scenes](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--Installed.blend) · [Inspect the script](replay.py)

[Compare the rounded centrebody in profile](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html) · [Rounded centrebody with overlapping blades](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--projected--streamlined--interactive.html)

Download the desired HTML above or run `./mesh fetch viewers` at the repository root. Open `interactive.html` in a local WebGL 2 browser. Drag to orbit, scroll to zoom, and click a wall to inspect its block and minimum scaled Jacobian. [Profile](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) shows the fixed tail and rotating tension ring in side view. **Cutaway** moves the duct section. **Opaque near plate** shows both plates as solids. **Domain** draws the three background grids. Select **Stator** to inspect the outlet guide vanes (OGVs) and their stagger. The counts include end patches and drums. In [Tip section](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html), switch between rotor and OGV and drag the slider through all 12 grid planes. The dots mark matching nodes on a projection of the mid-chord grid lines. The section uses actual untrimmed blocks.

| Installed view | Cutaway |
| --- | --- |
| ![Inlet, cowl, lower wing and end plates](../../media/thumbs/installed.webp) | ![Rotor, stator and centrebody](../../media/thumbs/installed-cutaway.webp) |

[![Mid-chord grid planes at the rotor tip. The highlighted sixth plane matches across both interfaces.](../../media/thumbs/tip-section.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html)

## Before running CFD

The flat and rounded grids have 720 and 674 block faces with at least one unassigned quadrilateral, respectively. Both need boundary conditions. After generating the two runs, use `./mesh check-cfd --overlap examples/installed-preview/run examples/installed-preview/streamlined/run` from the repository root. See [CFD checks and results](../../CFD_CHECK.md) for per-zone inspection and limitations.

## Geometry and angle convention

The 04F mesh video gives the installation layout and row counts. The [replay](replay.py) preserves its fingerprint. The larger assembly combines this reference with selected features in [US 12,291,977 B2](https://patents.google.com/patent/US12291977B2/en). It is an illustrative exterior with an assumed blade radius of 125 mm. Playback shows one revolution in eight seconds.

The 04F slate at 56 s describes a 19.6-million-cell test case with 257 overset blocks and a 100 m domain radius. This demonstration uses 270 blocks, a background box extending 1 m in each direction from the origin and 503,280 preview cells. The five snapshots sample prescribed geometry. The reference's 0.5° flow time step and ADflow setup are outside this replay.

| Feature | Reference and implementation |
| --- | --- |
| Blade support | Figures 7–9 show the roots retained by locking ring 210 and the tips by tension ring 211. We represent the inner lock with the rotor drum. The spinner, drum, rotor blades and outer ring turn together. The drive mechanism, slots and bearings are omitted. An outer ring alone does not identify the motor location. |
| Outer clearance | The external ring envelope and its clearance to the stationary duct are assumptions. The 04F isolated view at 47 s shows blades with no visible tip band. Use `--set rotor_ring=False` to study a free tip. |
| Stationary blades | All 28 OGVs extend from the central motor housing into the casing, following Fig. 11D. The case uses the 04F row counts. |
| Tail | In [Fig. 12C](https://patentimages.storage.googleapis.com/41/b9/98/a69a4b05fd2241/US12291977B2.pdf#page=22), drawing proportions suggest length/inlet diameter ≈ 1.85 and outlet/inlet diameter ≈ 0.34. The model uses a 217.5 mm taper and exit section together, a 117.5 mm inlet and a 40 mm outlet. The last 16% is cylindrical. This replaces a 0.68 R tail. The cooling bore 1207 in Fig. 12D is omitted and the exterior ends in a cap. |
| Blade overlap | Figures 6A–B describe overlap of adjacent leading and trailing edges in the axial view. The baseline leaves gaps. The second rotor illustrates overlap using an assumed projection of 1.08 blade pitches. The original chord, twist and camber distributions remain unknown. |

### Compare the centrebody profiles

| [Flat exit](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) | [Rounded](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html) |
| --- | --- |
| [![Original short cylindrical exit](../../media/thumbs/flat-profile.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) | [![Continuous taper to the axis](../../media/thumbs/rounded-profile.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html) |

Use **Centrebody** to switch profiles without changing the selected rotor. The flat-ended version retains the short cylindrical exit from the drawing and appears in the Blender video. The rounded version is an assumed solid fairing. Its outline is prescribed independently of the flow. The spinner still rotates and the 217.5 mm tail stays fixed. Both omit cooling flow.

The rounded profile joins a cylindrical shoulder tangentially and reaches the shaft with a rounded end. With normalized axial distance `s` from the shoulder and normalized radius `h`, the contour satisfies `s² + h² + a s² h² = 1`. The spinner uses `a = 0` and the tail uses `a = 3`. At each end, four sectors surround a central square patch. Each cap follows the same analytic curve as its skin. This avoids collapsing a ring of nodes onto the axis. pyHyp grows each set of six surfaces together. The 26 seam pairs, including periodic edges, match through every layer and contribute 52 directed CGNS connections.

Each rounded preview has 535,920 cells in 270 blocks. The minimum scaled corner Jacobian on the two curved skins and their end patches is 0.649. All 253 blocks outside the spinner and tail retain their original coordinates. The [near-wall sizing example](streamlined/yplus/replay.py) has 1,576,656 cells and uses the same XH1 estimate described below.

~~~sh
./mesh installed --preview --frames 5 --set streamlined=True --out rounded
./mesh replay --backend mach rounded/replay.py --check
~~~

### Compare the two rotors

Open either view below and switch rotors with the two buttons under **Rotor**. Each opens at 0° with only the blades and rotating ring visible.

| [Baseline](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) | [Assumed 1.08× pitch](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--projected--interactive.html) |
| --- | --- |
| [![Baseline rotor viewed along the shaft](../../media/thumbs/baseline-axial.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) | [![Twisted rotor viewed along the shaft](../../media/thumbs/axial.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--projected--interactive.html) |
| Constant stagger −23° | Stagger −27.45° at the root to −56.12° at the tip |
| Chord projection 7.06° to 2.47° | Chord projection 8.64° at all nine span stations |
| Full outline 7.39° to 2.58° | Full outline 8.91° to 8.64° |
| Closest adjacent blades 5.037 mm | Closest adjacent blades 4.693 mm |
| [Script](replay.py) · [Near-wall sizing](yplus/replay.py) | [Script](projected/replay.py) · [Near-wall sizing](projected/yplus/replay.py) |

The pitch is 360° / 45 = 8°. At each station the second rotor preserves the baseline axial chord and sets the tangential chord magnitude to `2 r tan(8.64° / 2)` at midpoint radius `r`. The resulting chord spans 0.64° more than one pitch. The full outline also includes thickness. Replay checks adjacent midpoint spacing, including blade 45 to 1, and measures the signed leading-to-trailing-edge angle through the ±180° seam. The 3D distances above include the buried roots and tips. Flow passage widths require a separate measurement on the exposed surface.

Stagger is the chord angle from downstream (+x), positive in the direction of rotation. The baseline uses `rotor_stagger_deg=-23.0` and `ogv_stagger_deg=29.0`. With `rotor_pitch_ratio=1.08`, the baseline angle controls the axial chord and handedness. All section profiles are symmetric. The OGVs remain untwisted with zero mean-line turning. Both stagger inputs are assumptions. Assessing swirl recovery would require the rotor exit velocity distribution, vane inlet and exit metal angles, incidence and deviation at the operating point. See [MIT's axial compressor velocity triangles](https://web.mit.edu/16.unified/OldFiles/www/FALL/thermodynamics/notes/node93.html).

## Reproduce the five snapshots

Run from the repository root in a MACH environment with pyHyp, cgnsutilities and SciPy. Install the geometry library once. Use a fresh output path for a new baseline. If the example already has a `run` folder, use the last command to check it.

~~~sh
./mesh replay --backend mach -m pip install manifold3d==4.0.0
./mesh replay --backend mach examples/installed-preview/replay.py
./mesh replay --backend mach examples/installed-preview/replay.py --check
./mesh replay --backend mach examples/installed-preview/projected/replay.py --reuse examples/installed-preview/run
./mesh replay --backend mach examples/installed-preview/projected/replay.py --check
~~~

The second run reuses 21 of 22 pyHyp calls. One new template generates 45 blades and both sets of caps. The other 135 blocks retain identical coordinates in all five CGNS snapshots. The final check rebuilds independently of the cache.

For another scale, use `./mesh installed --preview --set radius=0.15 --frames 5 --out new-fan`. Use `--set phase=0.137` with one frame for a non-quarter-turn sample. Setting `--set check_junctions=False` skips the Boolean geometry and stencil checks and their outputs. Per-component wall checks remain enabled.

## What the checks establish

Each of the five frames has 270 structured blocks and 503,280 cells before hole cutting. All five passed CGNS readback, `cgnscheck` and replay. The tests also evaluate motion at 2.25° and 49.32° and deliberately break seams, caps, winding, blade angles and junctions.

| Check | Baseline result |
| --- | --- |
| CGNS k-min walls | 82 closed component shells, 103,024 triangles, zero open or nonmanifold edges |
| Blade tip seams | Each of 45 rotor and 28 OGV caps matches its 24 skin edges exactly, before any tolerance-based welding |
| Conforming caps | All 150 caps on the blades, vanes, wing and cowl match through every layer. CGNS readback checks 1,650 directed connections including the periodic seams. |
| Trimmed union | One connected surface, 45 banded rotor passages, 28 OGV passages, all four duct / plate / wing or cowl junctions closed |
| Minimum ring-to-duct clearance | 2.020 mm over the five samples |
| Minimum scaled corner Jacobian | 0.25151 on the port cowl cap |
| Minimum corner determinant | 1.231 × 10⁻¹² m³ |
| Maximum edge aspect ratio | 633.24 on a stator vane |
| First off-wall edge | 13.91–435.07 µm |
| Maximum wall-normal deviation | 49.48° at a rotor rim |
| Maximum adjacent layer ratio | 2.31 on a hub nose patch |

The second rotor also has 270 blocks and 503,280 cells. The five samples have the same closure counts, minimum scaled Jacobian and casing clearance as the baseline. Maximum wall-normal deviation increases to 54.06° at the rotor. At 0° the Cartesian probe finds 22,506 of 77,808 tested centres without a complete stencil.

The [MACH Pointwise tutorial](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/aero_pointwise.html) uses five domains with an O-grid at the tip. The [MACH overset example](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/overset_surface_mesh.html) overlaps the tip and wing meshes along the span. This example uses its own conforming topology for flat ends. The pyHyp collar turns outward near the ends. At each k, the same rim defines a transfinite H patch with two cells across the thickness. The section seam splits the leading-edge connector, so each cap has five one-to-one subfaces. Only the wall geometry is checked on the remaining drum, hub, tail, duct and plate patches. The coarse cap and the 49.48° deviation at a sharp rim call for refinement before viscous analysis.

Each `run/mesh_*.cgns` retains the overlapping volume blocks. The viewer displays their original structured surface grids. The separately trimmed surface in `run/wall_*.npz` has vertices in metres and zero-based triangles. The rotor caps lie inside the rotating ring and the OGV caps lie inside the casing. Both sets disappear from the trimmed skin. With the ring removed, all 45 rotor tip surfaces must remain exposed. In `run/inside_*.npz`, each block has an (i,j,k) Boolean array with true for cell centres inside the union. These files and their hashes are checked on replay. No surface is added solely for display.

**Overset connectivity is pending.** The preliminary check takes the outer two cell layers of the body grids, excludes centres inside solids and looks for eight surrounding cell centres outside solids in a single Cartesian grid. At 0°, 21,219 of 78,033 centres lack such a stencil. The other four counts are 21,155, 21,217, 21,247 and 21,219. The probe omits body-grid donors, priorities, final blanking and fringe assignment. Even a complete stencil can span a thin wall. Review the blade resolution and junction overlaps, apply boundary conditions, run solver hole cutting and inspect active donors and orphan cells through rotation before CFD.

## Near-wall design example

At 56 s the 04F clip labels XH1 as an assumed sea-level test case. It gives 12 m/s at 45°, 10,478 rpm, tip speed 137 m/s and a tip-speed Reynolds number of 2.4 million based on diameter. It gives no local shear stress. The [sizing example](yplus/replay.py) uses a [flat-plate estimate](https://ntrs.nasa.gov/api/citations/19750007533/downloads/19750007533.pdf#page=13) as a common design input, with ν = 1.46 × 10⁻⁵ m²/s and uτ ≈ 5.42 m/s. Target y+ = 1 corresponds to a first-cell centre distance of 2.69 µm. The model applies that input to every wall. Actual relative velocity and shear depend on the local flow.

~~~sh
./mesh installed --preview --y-plus 1 --out fan-wall
./mesh replay --backend mach fan-wall/replay.py --check
~~~

On the baseline the trial maximum was 1.73 on the hub. Remarching 11 grid groups brought the estimate below 1. Each one-frame sizing grid has 1,481,136 cells and passed CGNS readback, `cgnscheck` and independent replay. Both peak at the outer ring. The second rotor's skin reaches 2.058 µm and an estimated y+ of 0.765. The table gives baseline projections onto local wall normals after excluding first-cell centres inside the geometric solid.

| Region | Maximum d (µm) | Estimated maximum y+ |
| --- | ---: | ---: |
| Rotor skin | 2.070 | 0.769 |
| Rotor trailing edge | 1.238 | 0.460 |
| Outer ring | 2.434 | 0.904 |
| Duct | 2.426 | 0.901 |
| Spinner | 2.423 | 0.900 |

The pooled 95th percentile was 0.834. Geometric masks can be sensitive to wall triangulation. Local face-normal projection approximates a solver's associated wall distance. The display mesh remains coarse. Use [the ADflow check](../../MACH.md#verify-a-viscous-solution) after convergence to evaluate actual values on active faces.

## Rebuild the views

For all four views, run the two flat-ended scripts above and their [rounded baseline](streamlined/replay.py) and [rounded overlapping rotor](projected/streamlined/replay.py) counterparts. Also run the `yplus/replay.py` in each folder to include the refined comparison in its tip dialog. Each offline file embeds the first and last wall-grid layers, three levels of each Cartesian grid and the editable script. Keep the HTML files in their relative locations for switching. Use Node.js 22 and Python with NumPy. For the baseline Blender scenes and movie use Blender 4.5 and FFmpeg. Choose a fresh movie destination.

~~~sh
(cd tools/tandem_web && npm ci && PYTHON=python3 npm run installed)
blender -b --factory-startup --python-exit-code 1 -P tools/blender_installed.py
INSTALLED_MP4="$PWD/new-fan.mp4" blender -b --factory-startup --python-exit-code 1 -P tools/installed_movie.py
~~~

With all four variants, their sizing runs and Chrome installed, run `npm --prefix tools/tandem_web run check:installed` to check the offline views, script downloads, movie paths, wall estimates and phone layout. Set `FAN_STILLS` to an absolute path to a new directory to capture the axial and profile views and the tip section.
