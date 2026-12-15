<p align="center">
  <img src="./media/oversetgym.svg" width="680" alt="OversetGym Mesh">
</p>

<p align="center">
  by <a href="https://sichenghe.github.io/">Sicheng He</a>
</p>

<p align="center">
  <a href="#try-it">Quick start</a> ·
  <a href="./media/tandem.mp4?raw=true">Flight video</a> ·
  <a href="./media/airfoil-collar.mp4?raw=true">Airfoil collar video</a> ·
  <a href="./media/jetfoil-cad-to-mesh.mp4?raw=true">JetFoil · CAD to mesh</a> ·
  <a href="./STACK.md">MACH-Aero &amp; PyVista</a> ·
  <a href="./CFD_CHECK.md">CFD checks</a> ·
  <a href="./MACH.md">ADflow</a> ·
  <a href="./VERIFICATION.md">Verification</a> ·
  <a href="./mesh-replay/SKILL.md">Skill</a>
</p>

---

**OversetGym Mesh** is a Python tool for building, moving, and checking structured CFD meshes. With the [Codex skill](./mesh-replay/SKILL.md), you can start with a sketch, a video, or a written request. You get a mesh **and the Python script that made it**.

**Prompt → Mesh → CFD → Optimization**

Our focus is **Prompt → Mesh**. A drawing might give you a cylinder diameter and leave the span, grid topology, and wall spacing unspecified. The script makes these choices explicit so a colleague can review them, change them, and regenerate the grid.

Suppose you have a [video of two wings flying through a gust](./references/gust.mp4). What happens if you move the wings farther apart? Change `spacing` from `0.9` to `1.2` metres in [the generated script](./examples/gust/replay.py). At a prescribed gust speed of 15 m/s, the delay between the wings increases **from 60 to 80 ms**. The script updates the geometry and timing, then checks every cell at each saved instant.

<p align="center">
  <a href="./media/tandem.mp4?raw=true"><img src="./media/tandem.gif" width="800" alt="The moving computational domain slides over a fixed ground cylinder during a 30-degree turn. Two wing meshes pitch and flex inside the moving grid."></a>
</p>

<p align="center">
  <a href="./media/tandem.mp4?raw=true"><strong>Full video (MP4, 16 s)</strong></a> ·
  <a href="./GUIDE.md#inspect-the-wing-and-cylinder-meshes">Inspect in 3D</a>
</p>

*The computational domain turns 30° and sweeps over a fixed cylinder. In this [visual example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) the wings use prescribed motion and the moving grid blanks nodes inside the cylinder. The MACH workflow below uses IDWarp for the volume deformation.*

The default workflow uses [MACH-Aero](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/). We supply the structured surface, [pyHyp](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/) generates the volume mesh, [IDWarp](https://mdolab-idwarp.readthedocs-hosted.com/en/latest/tutorial.html) propagates prescribed wall deformation into the volume, and [cgnsutilities](https://github.com/mdolab/cgnsutilities) builds Cartesian backgrounds and writes CGNS. [PyVista](https://docs.pyvista.org/) and VTK let you inspect the saved CGNS grids. See the [full software list](./STACK.md) for versions and upstream links.

## Try it

[Download the repository](https://github.com/SichengHe/OversetGym-Mesh/archive/refs/heads/main.zip) and open `oversetgym.html` in a browser. Pick a case, move the time slider, and download the Python script. To inspect the scene above, open `blender_views/Tandem-3D.html` and switch between **Ground** and **Domain**.

With [Docker and the MACH image](./MACH.md), run these commands from the repository root.

```sh
./mesh image gust --frames 5 --out flight
./mesh image replay flight/replay.py --check
./mesh image check-cfd flight/run
```

This produces five snapshots of the two wings and their background grid in the local frame. Each contains **39,232 hexahedral cells** in seven blocks, including four conforming wingtip grids. The second command rebuilds the mesh and checks the saved files. The third reads each CGNS grid and checks boundary coverage without regenerating it. Open `flight/run/manifest.json` for the worst block and [quality metrics](./VERIFICATION.md) at each time.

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
| [A flight clip](./references/gust.mp4) from [XD² Lab](https://sichenghe.github.io/) | [Tandem wings](./examples/gust/replay.py) | Change the wing spacing, bend, or twist. Compare the earlier open-tip [Blender](./blender_views/gust.mp4) and [PyVista](./pyvista_views/gust.mp4) views. |
| [A patent drawing](./references/jetfoil-patent.png) and a [short prompt](./references/jetfoil.txt) | [JetFoil](./examples/jetfoil/replay.py) | Rotate 45 blades and the hub past 28 fixed vanes in a 78-block open preview. |
| A structured Plot3D surface | [Custom geometry](./GUIDE.md#use-pyhyp-or-your-own-surface) | Choose the first cell height, marching distance, and motion law. |

The [MeshReplay skill](./GUIDE.md#ask-for-a-mesh) helps Codex interpret a reference and write down which dimensions came from it and which you assumed. For example, the flight clip shows the formation, and the accompanying description gives the spacing. We prescribe the wing profiles and deformation. The command line takes explicit parameters, so you can also skip the skill entirely.

### How a collar mesh grows

[Watch the 19-second video](./media/airfoil-collar.mp4?raw=true) or select **Wings in a gust → Collar growth** in `oversetgym.html`. At midspan, follow the orange nodes as each new layer joins the last. The 3D cutaway then shows how those rings form cells along the span.

The animation uses the first wing's undeformed pyHyp grid. The eight layers contain 13,568 hexahedral cells per wing, including 1,280 in the two tip blocks. The spacing label measures one edge at the upper mid-chord station. The playback interpolates between saved grid planes to illustrate the march. [Rebuild the video](./VERIFICATION.md#airfoil-collar-video).

The default Euler case has an inviscid wall. For a viscous mesh, try `./mesh gust --equations rans --first-spacing 2e-5 --out flight-rans`. [Review the spacing and trailing-edge assumptions](MACH.md) before choosing a first layer. Each free tip rises 4.81 mm at mid-chord. Set `tip_bulge=0` for flat ends. Both examples keep the same rounded trailing edge.

### JetFoil from a patent drawing

<p align="center">
  <a href="./media/jetfoil-cad-to-mesh.mp4?raw=true"><img src="./media/jetfoil-cad-to-mesh.webp" width="800" alt="A patent drawing leads into a three-dimensional fan assembly. Grid lines appear across the rounded spinner and tail, the rotor turns, and a cutaway reveals the fan in the wing."></a>
</p>

<p align="center">
  <a href="./media/jetfoil-cad-to-mesh.mp4?raw=true"><strong>Watch CAD to mesh (1080p, 19 s)</strong></a> ·
  <a href="./examples/installed/streamlined/interactive.html#profile">Explore this mesh</a> ·
  <a href="./examples/installed/streamlined/replay.py">Get the script</a>
</p>

The opening [Whisper Aero drawing](./references/jetfoil-patent.png) shows the assembly layout. The [prompt](./references/jetfoil.txt) specifies 45 blades and 28 guide vanes. The spinner, rotor, guide vanes and tail take shape in place on the drawing. The camera then follows the assembly, surface grids and one rotor revolution. The rounded centrebody is an illustrative design. The cutaway shows the installed configuration with 270 blocks and 535,920 cells before hole cutting. [How the film was made](./VERIFICATION.md#jetfoil-cad-to-mesh).

<details>
<summary>Original patent figure and isolated fan in Blender</summary>

| Whisper Aero · [US 12,291,977 B2, Fig. 2A](https://patents.google.com/patent/US12291977B2/en) | [JetFoil mesh](./examples/jetfoil/replay.py) · Blender cutaway |
| :---: | :---: |
| [<img src="./references/jetfoil-patent.png" width="400" alt="Exploded view of a Whisper Aero propulsor">](./references/jetfoil-patent.png) | [<img src="./media/jetfoil.webp" width="400" alt="The ducted fan mesh comes together, then the rotor and hub turn past the stationary vanes">](./blender_views/jetfoil.mp4?raw=true) |

[Watch the Blender video (12.5 s)](./blender_views/jetfoil.mp4?raw=true) · [Open the scene](./blender_views/JetFoil.blend) · [Inspect the mesh at 90°](./blender_views/jetfoil.png)

</details>

To see the fan inside a wing, open the [installed fan viewer](./examples/installed/interactive.html) locally. Select **Cutaway** to reveal the rotor or **Stator** to inspect the outlet guide vanes. The [270-block example](./examples/installed/README.md) adds the cowl, wing, end plates and nested background grids. The spinner, inner drum, 45 blades and outer tension ring turn together. Open [Profile](./examples/installed/interactive.html#profile) to see the longer fixed tail. Open [Tip section](./examples/installed/interactive.html#tip) to follow the mesh from the blade to its cap. Replay checks every interface node on the blades and vanes through all layers, trims buried walls and checks each vane joint. Full overset connectivity is pending.

Use **Centrebody → Rounded** to inspect the [smoothly closed spinner and tail](./examples/installed/streamlined/interactive.html#profile). The two ends use curved multiblock caps with matching nodes through every layer. **Flat exit** restores the original profile.

In the [front view](./examples/installed/interactive.html#axial), switch from **Baseline** to [**1.08× pitch**](./examples/installed/projected/interactive.html#axial). The patent describes blades that overlap in this view. The second rotor uses an assumed twist to illustrate that arrangement. The blades remain 4.69 mm apart in 3D. [Watch the baseline rotate](./examples/installed/installed.mp4?raw=true) or [compare both designs](examples/installed/README.md#geometry-and-angle-convention).

Select **Estimate wall y+** inside the tip section to compare the fast preview against a [separate near-wall mesh](examples/installed/yplus/replay.py). The XH1 sizing example uses an assumed skin friction. It still needs a viscous flow solution.

The drawing shows where the hub (205), fan (209) and stator vanes (219A) sit inside one propulsor. The [prompt](./references/jetfoil.txt) sets the blade counts and says which parts rotate. The [script](./examples/jetfoil/replay.py) uses idealized profiles and dimensions.

### Can I remesh just the part that changed?

For an installed fan, save the first run and reuse it when changing the tail length. Both runs stay independently replayable.

```sh
./mesh installed --out fan-base
./mesh installed --reuse fan-base/run --set tail_length=1.81 --out fan-long
```

In this test the generator reused 20 of 22 pyHyp calls. The tail and its five end patches changed. All 264 other CGNS blocks retained identical coordinates. See `fan-long/run/reuse.json`. The full assembly checks still run.

## How do I know the mesh is good?

Each run records its settings, software versions, file fingerprints, and the minimum scaled Jacobian over all eight corners of every cell in every exported frame. A nonpositive value stops the run. [The verification report](./VERIFICATION.md) also covers first-layer angles, spacing ratios, and CGNS readback.

## Can I run CFD on it?

Run `./mesh check-cfd flight/run` in a native MACH environment. Add `--overlap` to screen interpolation stencils for the wings or installed fan and `--json` to locate issues by block. The [CFD check report](./CFD_CHECK.md) covers dependencies, commands and results.

| Mesh | What the checks show |
| --- | --- |
| Single-grid cylinder | Boundary coverage is complete. An [Euler driver](MACH.md) is included. |
| Moving wings | All 41 frames have complete boundaries. The geometric overlap screen flags 33 frames for donor review. |
| Installed fan | Both centrebodies have closed surfaces. All 24 CGNS files lack boundary conditions, so ADflow cannot use them directly. |

The [moving domain example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) includes a cylinder mask. Overset assembly, donor selection and flow convergence still require solver checks. No flow solution was computed for these examples.

## Built with MACH-Aero and PyVista

| Step | Packages used here |
| --- | --- |
| Volume grids and CGNS | pyHyp 2.6.3, cgnsUtilities 2.9.0 |
| Deformation and shared utilities | IDWarp 2.6.4, baseClasses 1.8.5 |
| Mesh inspection | PyVista 0.46.4, VTK 9.5.2, h5py and trame |
| Web views and films | Three.js, Blender and FFmpeg |

The [complete MACH-Aero list](./STACK.md) includes the optional ADflow cylinder driver and explains where pySpline, pyGeo, pyOptSparse, multiPoint and DAFoam fit in the upstream framework.
