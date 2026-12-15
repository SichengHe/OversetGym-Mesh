<p align="center">
  <img src="./media/oversetgym.svg" width="680" alt="OversetGym Mesh">
</p>

<p align="center">
  by <a href="https://sichenghe.github.io/">Sicheng He</a>, Dewang Sahay, and Rohit Sunil Kanchi
</p>

<p align="center">
  <strong><a href="https://xd2lab.github.io/oversetgym/">Explore the meshes in 3D</a></strong> ·
  <strong><a href="https://xd2lab.github.io/oversetgym/#solution">Probe the 04F wall fields</a></strong> ·
  <strong><a href="https://xd2lab.github.io/oversetgym/#video">Watch the pressure video</a></strong>
</p>

<p align="center">
  <a href="#try-it">Quick start</a> ·
  <a href="#download-a-mesh">Download a mesh</a> ·
  <a href="./recipes/README.md">Mesh recipes</a> ·
  <a href="./paper/OversetGym-Mesh.pdf">Paper (PDF)</a> ·
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--tandem.mp4">Flight video</a> ·
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--airfoil-collar.mp4">Airfoil collar video</a> ·
  <a href="#jetfoil-04f">JetFoil 04F</a> ·
  <a href="#built-with-mach-aero-and-pyvista">MACH-Aero &amp; PyVista</a> ·
  <a href="#references">References</a> ·
  <a href="./CFD_CHECK.md">CFD checks</a> ·
  <a href="./MACH.md">ADflow</a> ·
  <a href="./VERIFICATION.md">Verification</a> ·
  <a href="./mesh-replay/SKILL.md">Skill</a>
</p>

---

**OversetGym Mesh** is a Python tool for building, moving, and checking structured CFD meshes. With the [Codex skill](./mesh-replay/SKILL.md), you can start with a sketch, a video, or a written request. You get a mesh, its [editable parameters](./recipes/README.md) and **the Python script that made it**.

## JetFoil 04F tour

Explore Dewang Sahay’s 19.6-million-cell mesh in 16 seconds, from the cutaway and inlet to the duct profile, blade O-grids and full assembly.

https://github.com/user-attachments/assets/c01cd562-92e7-49c2-bdfb-f29a3ce590c7

<p align="center">
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--JetFoil-04F-viewer.zip"><strong>Download the interactive 3D viewer (ZIP)</strong></a> ·
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-04f.mp4">Video (MP4)</a> ·
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/JetFoil-04F-LT_nac.zip">04F mesh (208 MB)</a> ·
  <a href="./examples/installed/README.md">Mesh checks</a>
</p>

Unzip and open <code>JetFoil-04F.html</code> in your browser. Drag to orbit, scrub the rotor angle or select <strong>Blade grids</strong> to inspect the rotor and stator sections. The viewer works offline.

**Prompt → Mesh → CFD → Optimization**

Our focus is **Prompt → Mesh**. A drawing might give you a cylinder diameter and leave the span, grid topology, and wall spacing unspecified. The script makes these choices explicit so a colleague can review them, change them, and regenerate the grid.

OversetGym Mesh builds the structured surface and uses [MDO Lab’s MACH-Aero](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/) for volume meshing, deformation and CGNS output. You can inspect the saved grids in [PyVista](https://docs.pyvista.org/). See [which packages do what](#built-with-mach-aero-and-pyvista) and [how to cite them](#references).

## Download a mesh

[Download the project ZIP](https://github.com/SichengHe/OversetGym-Mesh/archive/refs/heads/main.zip) (about 9 MB) for the code, recipes and offline 3D previews. Extract it and open `oversetgym.html` to inspect 04F or export a cylinder or wing configuration. For a ready-made grid, select a file below.

| Mesh | Download | Cells | Contents |
| --- | --- | ---: | --- |
| Cylinder | [0.14 MB](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--samples--cylinder-reference.cgns.gz) | 7,680 | Single O-grid |
| Cylinder with overlap | [0.14 MB](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--samples--overlap-reference.cgns.gz) | 20,224 | Collar and background |
| Two wings in a gust | [0.64 MB](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--samples--gust-reference.cgns.gz) | 39,232 | Seven blocks at phase 0.25 |
| **JetFoil 04F** | [208 MB](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/JetFoil-04F-LT_nac.zip) | 19,633,626 | Original 257-block CGNS, report and six cut surfaces |
| Isolated fan preview | [4.70 MB](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--samples--jetfoil-78-block-preview-reference.cgns.gz) | 194,648 | Earlier 78-block concept at phase 0.25 |

Decompress the four `.cgns.gz` snapshots with `gunzip`. Extract the 04F ZIP as a folder to keep its companion files together. See [download instructions and checksums](DOWNLOADS.md) for selective downloads, the moving domain, Blender files and paper data.

## Try it

Open `oversetgym.html` in the extracted project to download the selected `mesh.json` and Python script. The core viewer works offline. For the [moving wing inspector](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--Tandem-3D.html), open the downloaded HTML and switch between **Ground** and **Domain**.

### One command for every recipe

Choose a [JSON recipe](./recipes/README.md), edit its parameters and run `./mesh build`. For example, set `spacing` to 1.2 m in [gust.json](./recipes/gust.json) to move the wings farther apart. With [Docker and the MACH image](./MACH.md), run these commands from the repository root. In a native MACH environment omit `image`.

```sh
./mesh image build recipes/gust.json --out flight
./mesh image verify flight
./mesh image check-cfd flight/run
```

This produces five snapshots of the two wings and their background grid in the local frame. Each contains **39,232 hexahedral cells** in seven blocks, including four conforming wingtip grids. The second command rebuilds the mesh and checks the saved files. The third reads each CGNS grid and checks boundary coverage without regenerating it. The output folder contains the resolved `mesh.json` and `replay.py`. Open `flight/run/manifest.json` to find each grid, its coordinate hash and [quality metrics](./VERIFICATION.md).

Try [one O-grid](./recipes/cylinder.json), [a cylinder with overlap](./recipes/overlap.json), [a viscous wing](./recipes/gust_rans.json) or [your own surface](./recipes/surface.json). The [04F recipe](./recipes/jetfoil_04f.json) imports the original release and checks the blade grids. The [parameter guide](./recipes/README.md) covers units, defaults and all ten examples.

For a first CFD case, start with the [single-grid cylinder](./MACH.md). Its script also defines the boundary conditions and an optional steady Euler run. The longer-term goal is to reuse the mesh in an ADflow adjoint loop with pyGeo design variables and pyOptSparse. Optimization is future work.

<details>
<summary>Try the geometry and motion with Python and NumPy only</summary>

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy
./mesh gust --backend numpy --frames 5 --out preview
python preview/replay.py --check
```

This lightweight preview uses analytic layers and prescribed motion, and writes Plot3D. You can send the generated script to a colleague who has NumPy.

</details>

## What can I start with?

| Input | Example | What you can change |
| --- | --- | --- |
| [A dimensioned sketch](./references/cylinder.svg) | [Cylinder](./examples/cylinder/replay.py) | Switch from a single O-grid to a [collar and background grid](./examples/overlap/replay.py) while keeping every wall node in place. |
| [A flight clip](./references/gust.mp4) from [XD² Lab](https://sichenghe.github.io/) | [Tandem wings](./examples/gust/replay.py) | Change the wing spacing, bend, or twist. Compare the earlier open-tip [Blender](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--gust.mp4) and [PyVista](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--gust.mp4) views. |
| Dewang Sahay’s 04F release and the [patent drawing](./references/jetfoil-patent.png) | [JetFoil 04F](./examples/installed/README.md) | Inspect 45 rotor blades, 28 stator vanes and the surrounding wing. Remarch the blade O-grids and compare all 73 blocks with the supplied CGNS. |
| A structured Plot3D surface | [Custom geometry](./GUIDE.md#use-pyhyp-or-your-own-surface) | Choose the first cell height, marching distance, and motion law. |

The [MeshReplay skill](./GUIDE.md#ask-for-a-mesh) helps Codex interpret a reference and write down which dimensions came from it and which you assumed. For example, the flight clip shows the formation, and the accompanying description gives the spacing. We prescribe the wing profiles and deformation. The command line takes explicit parameters, so you can also skip the skill entirely.

### Two wings in a gust

In [XD² Lab’s OversetGym video](./references/gust.mp4), one wing follows another through a gust at a distance of 0.9 m. What happens if you move the wings farther apart? Change `spacing` from `0.9` to `1.2` metres in [the wing recipe](./recipes/gust.json). At a prescribed gust speed of 15 m/s, the delay between the wings increases **from 60 to 80 ms**. The script updates the geometry and timing, then checks every cell at each saved instant.

<p align="center">
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--tandem.mp4"><img src="media/thumbs/tandem.webp" width="800" alt="The moving computational domain slides over a fixed ground cylinder during a 30-degree turn. Two wing meshes pitch and flex inside the moving grid."></a>
</p>

<p align="center">
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--tandem.mp4"><strong>Full video (MP4, 16 s)</strong></a> ·
  <a href="./GUIDE.md#inspect-the-wing-and-cylinder-meshes">Inspect in 3D</a>
</p>

*The computational domain turns 30° and sweeps over a fixed cylinder. In this [visual example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) the wings use prescribed motion and the moving grid blanks nodes inside the cylinder. The MACH workflow below uses IDWarp for the volume deformation.*

### How a collar mesh grows

[Watch the 19-second video](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--airfoil-collar.mp4) or select **Wings in a gust → Collar growth** in `oversetgym.html`. At midspan, follow the orange nodes as each new layer joins the last. The 3D cutaway then shows how those rings form cells along the span.

The animation uses the first wing's undeformed pyHyp grid. The eight layers contain 13,568 hexahedral cells per wing, including 1,280 in the two tip blocks. The spacing label measures one edge at the upper mid-chord station. The playback interpolates between saved grid planes to illustrate the march. [Rebuild the video](./VERIFICATION.md#airfoil-collar-video).

The default Euler case has an inviscid wall. For a viscous mesh, try `./mesh gust --equations rans --first-spacing 2e-5 --out flight-rans`. [Review the spacing and trailing-edge assumptions](MACH.md) before choosing a first layer. Each free tip rises 4.81 mm at mid-chord. Set `tip_bulge=0` for flat ends. Both examples keep the same rounded trailing edge.

### JetFoil 04F

[![Animated preview of the 04F cutaway, inlet, duct, blade O-grids and assembly](media/thumbs/jetfoil-04f.webp)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--JetFoil-04F-viewer.zip)

[Watch the full tour](#jetfoil-04f-tour) · [Download the 3D viewer](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--JetFoil-04F-viewer.zip) · [Reproduce the checks](./examples/installed/README.md) · [Inspect the measurements](./examples/installed/audit.json)

Dewang Sahay’s LT_nac test case places a ducted fan in a wing with solid end plates. The grid has **257 blocks and 19,633,626 cells**. Each blade O-grid ends on the hub and casing walls. The rotor drum and 45 blades turn about the y axis. The other 211 blocks, including all stator vanes, stay fixed.

[Select a blade or duct face in the live viewer](https://xd2lab.github.io/oversetgym/#solution) to read its wall pressure, pressure coefficient or skin-friction coefficient magnitude. The viewer holds the rotor at 235.5° for this single ADflow snapshot in a crosswind. The [mapping checks](./VERIFICATION.md#jetfoil-04f-wall-fields) explain how the viewer selects active faces across overlapping grids and how precisely the probe reads them.

[Watch the pressure video](https://xd2lab.github.io/oversetgym/#video) or [download the MP4](https://xd2lab.github.io/oversetgym/jetfoil-pressure.mp4) (19 s, 4.9 MB). Track three blades through a turn, see the rotor pass the stationary vanes and watch pressure fluctuations on the duct and wing. Dewang Sahay supplied the animations from the unsteady ADflow run.

With the original release ZIP and a MACH environment, run

```sh
./mesh build recipes/jetfoil_04f.json --release "$HOME/Downloads/JetFoil_patent_release_2026-12-15.zip" --out fan
./mesh verify fan
./mesh check-cfd fan/run
```

The importer checks the original files, rebuilds both blade rows from the wall sections and audits every cell and block face. The smaller [mesh download](#download-a-mesh) supports static checks. The recorded donor evidence and source scripts require the original release. The [method and build instructions](./examples/installed/README.md#how-to-mesh-the-junctions) cover blade sections, drum spacing, end plates and the 100 m outer sphere.

<details>
<summary>Earlier drawing-based previews and CAD-to-mesh film</summary>

### JetFoil from a patent drawing

<p align="center">
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-cad-to-mesh.mp4"><img src="media/thumbs/jetfoil-cad-to-mesh.webp" width="800" alt="A patent drawing leads into a three-dimensional fan assembly. Grid lines appear across the rounded spinner and tail, the rotor turns, and a cutaway reveals the fan in the wing."></a>
</p>

<p align="center">
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-cad-to-mesh.mp4"><strong>Watch CAD to mesh (1080p, 19 s)</strong></a> ·
  <a href="https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html">Explore this mesh</a> ·
  <a href="./examples/installed-preview/streamlined/replay.py">Get the script</a>
</p>

The opening [drawing](./references/jetfoil-patent.png) is figure 2A of [Moore et al. (2025), US 12,291,977 B2](https://patents.google.com/patent/US12291977B2/en). It shows how the fan fits inside the propulsor. The [prompt](./references/jetfoil.txt) specifies 45 blades and 28 guide vanes. The spinner, rotor, guide vanes and tail take shape in place on the drawing. The camera then follows the assembly, surface grids and one rotor revolution. The rounded centrebody is an illustrative design. The cutaway shows the installed configuration with 270 blocks and 535,920 cells before hole cutting. [How the film was made](./VERIFICATION.md#jetfoil-cad-to-mesh).

<details>
<summary>Original patent figure and isolated fan in Blender</summary>

| Whisper Aero · [US 12,291,977 B2, Fig. 2A](https://patents.google.com/patent/US12291977B2/en) | [JetFoil mesh](./examples/jetfoil-preview/replay.py) · Blender cutaway |
| :---: | :---: |
| [<img src="./references/jetfoil-patent.png" width="400" alt="Exploded view of a Whisper Aero propulsor">](./references/jetfoil-patent.png) | [<img src="media/thumbs/jetfoil.webp" width="400" alt="The ducted fan mesh comes together, then the rotor and hub turn past the stationary vanes">](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--jetfoil.mp4) |

[Watch the Blender video (12.5 s)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--jetfoil.mp4) · [Open the scene](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--JetFoil.blend) · [Inspect the mesh at 90°](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/blender_views--jetfoil.png)

</details>

To see the fan inside a wing, open the [installed fan viewer](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) locally. Select **Cutaway** to reveal the rotor or **Stator** to inspect the outlet guide vanes. The [270-block example](./examples/installed-preview/README.md) adds the cowl, wing, end plates and nested background grids. The spinner, inner drum, 45 blades and outer tension ring turn together. Open [Profile](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) to see the longer fixed tail. Open [Tip section](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html) to follow the mesh from the blade to its cap. Replay checks every interface node on the blades and vanes through all layers, trims buried walls and checks each vane joint. Full overset connectivity is pending.

Use **Centrebody → Rounded** to inspect the [smoothly closed spinner and tail](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--streamlined--interactive.html). The two ends use curved multiblock caps with matching nodes through every layer. **Flat exit** restores the original profile.

In the [front view](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--interactive.html), switch from **Baseline** to [**1.08× pitch**](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--projected--interactive.html). The patent describes blades that overlap in this view. The second rotor uses an assumed twist to illustrate that arrangement. The blades remain 4.69 mm apart in 3D. [Watch the baseline rotate](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/examples--installed-preview--installed.mp4) or [compare both designs](examples/installed-preview/README.md#geometry-and-angle-convention).

Select **Estimate wall y+** inside the tip section to compare the fast preview against a [separate near-wall mesh](examples/installed-preview/yplus/replay.py). The [XH1 sizing example](./mesh-replay/scripts/yplus.py) applies a [flat-plate correlation from Miner and Campbell (1975), equation 4](https://ntrs.nasa.gov/api/citations/19750007533/downloads/19750007533.pdf#page=13) using the fan diameter and tip speed. This estimates the first cell height. Actual wall y⁺ requires a viscous flow solution.

The [installed model](./examples/installed-preview/README.md#geometry-and-angle-convention) also uses the 04F mesh video for the installation layout and row counts. The [replay script](./examples/installed-preview/replay.py#L26) records the SHA-256 fingerprint of that input and the assumed dimensions.

</details>

### Can I remesh just the part that changed?

The 04F builder refines the two drums independently of the blade O-grids. In the earlier installed preview, you can also reuse the first run when changing the tail length. Both runs stay independently replayable.

```sh
./mesh installed --preview --out fan-base
./mesh installed --preview --reuse fan-base/run --set tail_length=1.81 --out fan-long
```

In this test the generator reused 20 of 22 pyHyp calls. The tail and its five end patches changed. All 264 other CGNS blocks retained identical coordinates. See `fan-long/run/reuse.json`. The full assembly checks still run.

## How do I know the mesh is good?

Each run records its settings, software versions, file fingerprints, and the minimum scaled Jacobian over all eight corners of every cell in every exported frame. A nonpositive value stops the run. [The verification report](./VERIFICATION.md) also covers first-layer angles, spacing ratios, and CGNS readback.

## Can I run CFD on it?

Run `./mesh check-cfd flight/run` in a native MACH environment. Add `--overlap` to screen interpolation stencils for the wings or the earlier installed preview and `--json` to locate issues by block. The [CFD check report](./CFD_CHECK.md) covers dependencies, commands and results.

| Mesh | What the checks show |
| --- | --- |
| Single-grid cylinder | Boundary coverage is complete. An [Euler driver](MACH.md) is included. |
| Moving wings | All 41 frames have complete boundaries. The geometric overlap screen flags 33 frames for donor review. |
| [JetFoil 04F](./examples/installed/README.md) | All faces assigned. The supplied ADflow logs report zero final orphans at 40 angles with the original solver configuration. |
| Earlier 270-block preview | Both centrebodies have closed surfaces. All 24 CGNS files lack boundary conditions, so ADflow cannot use them directly. |

The [moving domain example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) includes a cylinder mask. A new grid or solver configuration needs its own overset checks. We did not run a flow simulation locally.

## Research note

Sicheng He, Dewang Sahay, and Rohit Sunil Kanchi. [*Checking Cartesian stencil clearance on moving overset grids with OversetGym Mesh*](./paper/OversetGym-Mesh.pdf) (draft, 5 pages).

Can eight trial shifts of the background grid miss a stencil that enters a wing? At sevenfold refinement, all eight shifts passed at every saved pose. For **25 of the 41 poses**, we then constructed a shift that put a cell centre inside a wing. The test covers the eight Cartesian centres around each probe, before the solver selects donors.

[Get the 41 wing poses](./DOWNLOADS.md#reproduce-the-paper) · [Reproduce the experiment](./paper/README.md) · [Read the LaTeX source](./paper/main.tex) · [Inspect the 25 shifts](./paper/analysis/constructed.csv)

## Built with MACH-Aero and PyVista

OversetGym Mesh supplies the [case geometry and motion](./mesh-replay/scripts/cases), [tip closures](./mesh-replay/scripts/wing_tip.py), [junction checks](./mesh-replay/scripts/installed_audit.py) and [selective remeshing](./mesh-replay/scripts/remesh.py). The table lists all ten packages in [MDO Lab’s MACH-Aero framework](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/). **Core** and **optional** describe MACH-Aero. Our default `mach` backend requires both pyHyp and cgnsUtilities.

| MACH-Aero package | Upstream | Role in this repository |
| --- | --- | --- |
| [pyHyp 2.6.3](https://github.com/mdolab/pyhyp/tree/476c682c10a298859a7b657ca7c9b78f6ca7ee5a) | Optional | [Marches](./mesh-replay/scripts/runtime.py) structured surface patches outward to generate body-fitted volume cells. |
| [cgnsUtilities 2.9.0](https://github.com/mdolab/cgnsutilities/tree/v2.9.0) | Optional | Builds Cartesian backgrounds with `simpleCart`, writes multiblock CGNS files and reads them back for [verification](./mesh-replay/scripts/check_cfd.py). |
| [IDWarp 2.6.4](https://github.com/mdolab/idwarp/tree/d399e6d214453abc509435b58340dea7fded01c3) | Core | [Propagates](./mesh-replay/scripts/mach.py) prescribed bend and twist from the wall into the volume with `USMesh`. NumPy handles rigid motion. |
| [baseClasses 1.8.5](https://github.com/mdolab/baseclasses/tree/v1.8.5) | Core | Supports pyHyp and IDWarp. Its `AeroProblem` defines the cylinder flow conditions. |
| [ADflow](https://mdolab-adflow.readthedocs-hosted.com/en/latest/) | Core | The optional [Euler driver](./mesh-replay/scripts/euler.py) targets the stationary single-grid cylinder. We verified the grid inputs only. |
| [pySpline](https://mdolab-pyspline.readthedocs-hosted.com/en/latest/) | Core | B-spline curves, surfaces and volumes. The current examples use analytic profiles. |
| [pyGeo](https://mdolab-pygeo.readthedocs-hosted.com/en/latest/) | Core | Geometry parameterization and constraints for future optimization work. [Hajdik et al. (2023)](https://doi.org/10.21105/joss.05319) |
| [pyOptSparse](https://mdolab-pyoptsparse.readthedocs-hosted.com/en/latest/) | Core | Optimizer interface for that planned workflow. [Wu et al. (2020)](https://doi.org/10.21105/joss.02564) |
| [multiPoint](https://github.com/mdolab/multipoint) | Optional | Distributes analyses across operating points. No current integration. |
| [DAFoam](https://dafoam.github.io/) | Optional | OpenFOAM-based adjoint framework. No current integration. [He et al. (2020)](https://doi.org/10.2514/1.J058853) |

### Mesh inspection and rendering

The [PyVista viewer](./tools/render_pyvista.py) reads the saved CGNS coordinates with h5py and verifies their hash against the replay manifest. Use it to inspect wall panels, outer layers and grid sections. Mesh generation and replay run independently of the viewer.

| Output | Software used |
| --- | --- |
| [Desktop mesh viewer](./GUIDE.md#pyvista-visualization) | [PyVista 0.46.4](https://docs.pyvista.org/) and [VTK 9.5.2](https://vtk.org/) |
| [Single-frame HTML exports](https://github.com/SichengHe/OversetGym-Mesh/releases/tag/assets-v1) | [trame](https://kitware.github.io/trame/) 3.13.2, trame-vtk 2.11.8 and trame-vuetify 3.2.2 |
| [PyVista wing movie](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/pyvista_views--gust.mp4) | imageio 2.37.0 and imageio-ffmpeg 0.6.0 |
| [Interactive web scenes and CAD-to-mesh film](./tools/tandem_web) | [Three.js](https://threejs.org/) 0.180.0, esbuild 0.25.12 and Node.js 22. The film uses playwright-core 1.66.0, Chrome and [FFmpeg](https://ffmpeg.org/). |
| [Blender scenes](https://github.com/SichengHe/OversetGym-Mesh/releases/tag/assets-v1) | [Blender](https://www.blender.org/) 4.5.17 and its Python API |

<details>
<summary>Reference environments and PyVista launch command</summary>

The native mesh runs used Python 3.11.15, NumPy 2.4.3, SciPy 1.17.1, mpi4py 4.1.1, Open MPI 5.0.9, PETSc 3.24.4, CGNS 4.5.1 and parallel HDF5 2.0.0 on Apple Silicon. [Manifold](https://github.com/elalish/manifold) (`manifold3d` 4.0.0) handles solid unions, clearance and point-in-solid tests. The [build script](./tools/bootstrap-mac.sh) pins the pyHyp and IDWarp revisions linked above and applies local PETSc compatibility patches.

Generate the wings in the MACH environment. For the second command, stay in the same directory and switch to the viewer environment. We used Python 3.13.2, NumPy 2.2.6 and h5py 3.14.0 with PyVista and VTK.

```sh
./mesh gust --backend mach --frames 5 --out wing-view
FLIGHT_RUN="$PWD/wing-view/run" python3 tools/render_pyvista.py gust
```

</details>

## References

Cite the software used in your results. [MDO Lab](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machFramework/citeUs.html) recommends the same paper for [pyHyp](https://github.com/mdolab/pyhyp#citation) and [IDWarp](https://github.com/mdolab/idwarp#citation). The visualization references follow the [PyVista](https://docs.pyvista.org/getting-started/authors) and [VTK](https://vtk.org/about/#citation) citation guides.

### Meshing and visualization

- **pyHyp and IDWarp** — Secco, N. R., Kenway, G. K. W., He, P., Mader, C. A., & Martins, J. R. R. A. (2021). [Efficient mesh generation and deformation for aerodynamic shape optimization](https://doi.org/10.2514/1.J059491). *AIAA Journal*, **59**(4), 1151–1168.
- **PyVista** — Sullivan, C. B., & Kaszynski, A. A. (2019). [PyVista: 3D plotting and mesh analysis through a streamlined interface for the Visualization Toolkit (VTK)](https://doi.org/10.21105/joss.01450). *Journal of Open Source Software*, **4**(37), 1450.
- **VTK** — Schroeder, W., Martin, K., & Lorensen, B. (2006). [*The Visualization Toolkit: An Object-Oriented Approach to 3D Graphics*](https://vtk.org/vtk-textbook/) (4th ed.). Kitware.

### Optional cylinder solver

The [cylinder driver](./mesh-replay/scripts/euler.py) enables `useANKSolver`. The [ADflow citation guide](https://mdolab-adflow.readthedocs-hosted.com/en/latest/citation.html) recommends both papers for runs using this option.

- **ADflow** — Mader, C. A., Kenway, G. K. W., Yildirim, A., & Martins, J. R. R. A. (2020). [ADflow: An open-source computational fluid dynamics solver for aerodynamic and multidisciplinary optimization](https://doi.org/10.2514/1.I010796). *Journal of Aerospace Information Systems*, **17**(9), 508–527.
- **Approximate Newton–Krylov solver** — Yildirim, A., Kenway, G. K. W., Mader, C. A., & Martins, J. R. R. A. (2019). [A Jacobian-free approximate Newton–Krylov startup strategy for RANS simulations](https://doi.org/10.1016/j.jcp.2019.06.018). *Journal of Computational Physics*, **397**, 108741.

<details>
<summary>Further reading on pyGeo, pyOptSparse and DAFoam</summary>

These papers describe related MACH-Aero packages outside the current mesh workflow.

- **pyGeo** — Hajdik, H. M., Yildirim, A., Wu, E., Brelje, B. J., Seraj, S., Mangano, M., Anibal, J. L., Jonsson, E., Adler, E. J., Mader, C. A., Kenway, G. K. W., & Martins, J. R. R. A. (2023). [pyGeo: A geometry package for multidisciplinary design optimization](https://doi.org/10.21105/joss.05319). *Journal of Open Source Software*, **8**(87), 5319.
- **pyOptSparse** — Wu, E., Kenway, G., Mader, C. A., Jasa, J., & Martins, J. R. R. A. (2020). [pyOptSparse: A Python framework for large-scale constrained nonlinear optimization of sparse systems](https://doi.org/10.21105/joss.02564). *Journal of Open Source Software*, **5**(54), 2564.
- **DAFoam** — He, P., Mader, C. A., Martins, J. R. R. A., & Maki, K. J. (2020). [DAFoam: An open-source adjoint framework for multidisciplinary design optimization with OpenFOAM](https://doi.org/10.2514/1.J058853). *AIAA Journal*, **58**(3), 1304–1319.

</details>

### Example sources

- **Tandem wings** — [XD² Lab](https://sichenghe.github.io/). [*OversetGym* demonstration video](https://sichenghe.github.io/files/oversetgym_demo.mp4). The caption gives the 0.9 m spacing and 1−cos gust. The replay prescribes the gust speed and wing motion.
- **JetFoil 04F mesh and construction method** — Dewang Sahay (Purdue University), XD² Lab, University of Tennessee, Knoxville. *JetFoil patent fan: geometry, mesh and the scripts that build them*, 15 December 2026. Case `04F_jetfoil_patent_crossflow`, [LT_nac release and provenance](./examples/installed/README.md).
- **JetFoil drawing** — Moore, M. D., Villa, I. A., Jedamski, D., & Fei, X. (2025, May 6). [*Propulsor fan array*](https://patents.google.com/patent/US12291977B2/en). U.S. Patent No. 12,291,977 B2, Whisper Aero Inc. The film opens with [figure 2A](./references/jetfoil-patent.png). Figures 7–9 and 12C informed the rotating ring and extended tail.
- **Wall spacing** — Miner, D. D., & Campbell, J. F. (1975). [*Experimental measurements of skin friction on upper surface blown wing*](https://ntrs.nasa.gov/citations/19750007533). NASA TM X-72634, equation (4).
