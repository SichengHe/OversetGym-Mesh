<p align="center">
  <img src="./media/oversetgym.svg" width="680" alt="OversetGym Mesh">
</p>

<p align="center">
  by <a href="https://sichenghe.github.io/">Sicheng He</a>
</p>

<p align="center">
  <a href="#try-it">Quick start</a> ·
  <a href="./media/tandem.mp4?raw=true">Flight video</a> ·
  <a href="./blender_views/jetfoil.mp4?raw=true">JetFoil video</a> ·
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

The default workflow uses [MACH-Aero](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/). We supply the structured surface, [pyHyp](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/) generates the volume mesh, [IDWarp](https://mdolab-idwarp.readthedocs-hosted.com/en/latest/tutorial.html) propagates prescribed wall deformation into the volume, and [cgnsutilities](https://github.com/mdolab/cgnsutilities) builds Cartesian backgrounds and writes CGNS. Every saved frame includes [mesh quality measurements](./VERIFICATION.md).

## Try it

[Download the repository](https://github.com/SichengHe/OversetGym-Mesh/archive/refs/heads/main.zip) and open `oversetgym.html` in a browser. Pick a case, move the time slider, and download the Python script. To inspect the scene above, open `blender_views/Tandem-3D.html` and switch between **Ground** and **Domain**.

With [Docker and the MACH image](./MACH.md), run these commands from the repository root.

```sh
./mesh image gust --frames 5 --out flight
./mesh image replay flight/replay.py --check
```

This produces five snapshots of the two wings and their background grid in the local frame. Each contains **36,672 hexahedral cells**. The second command rebuilds the mesh and checks the saved files. Open `flight/run/manifest.json` for the worst block and [quality metrics](./VERIFICATION.md) at each time.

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
| [A flight clip](./references/gust.mp4) from [XD² Lab](https://sichenghe.github.io/) | [Tandem wings](./examples/gust/replay.py) | Change the wing spacing, bend, or twist. Compare the [Blender](./blender_views/gust.mp4) and [PyVista](./pyvista_views/gust.mp4) views. |
| [A patent drawing](./references/jetfoil-patent.png) and a [short prompt](./references/jetfoil.txt) | [JetFoil](./examples/jetfoil/replay.py) | Rotate 45 blades and the hub past 28 fixed vanes in a 78-block mesh. |
| A structured Plot3D surface | [Custom geometry](./GUIDE.md#use-pyhyp-or-your-own-surface) | Choose the first cell height, marching distance, and motion law. |

The [MeshReplay skill](./GUIDE.md#ask-for-a-mesh) helps Codex interpret a reference and write down which dimensions came from it and which you assumed. For example, the flight clip shows the formation, and the accompanying description gives the spacing. We prescribe the wing profiles and deformation. The command line takes explicit parameters, so you can also skip the skill entirely.

### JetFoil from a patent drawing

| Whisper Aero · [US 12,291,977 B2, Fig. 2A](https://patents.google.com/patent/US12291977B2/en) | [JetFoil mesh](./examples/jetfoil/replay.py) · Blender cutaway |
| :---: | :---: |
| [<img src="./references/jetfoil-patent.png" width="400" alt="Exploded view of a Whisper Aero propulsor">](./references/jetfoil-patent.png) | [<img src="./media/jetfoil.webp" width="400" alt="The ducted fan mesh comes together, then the rotor and hub turn past the stationary vanes">](./blender_views/jetfoil.mp4?raw=true) |

[Watch the Blender video (12.5 s)](./blender_views/jetfoil.mp4?raw=true) · [Open the scene](./blender_views/JetFoil.blend) · [Inspect the mesh at 90°](./blender_views/jetfoil.png)

The drawing shows where the hub (205), fan (209) and stator vanes (219A) sit inside one propulsor. The [prompt](./references/jetfoil.txt) sets the blade counts and says which parts rotate. The [script](./examples/jetfoil/replay.py) uses idealized profiles and dimensions.

## How do I know the mesh is good?

Each run records its settings, software versions, file fingerprints, and the minimum scaled Jacobian over all eight corners of every cell in every exported frame. A nonpositive value stops the run. [The verification report](./VERIFICATION.md) also covers first-layer angles, spacing ratios, and CGNS readback.

These checks cover individual grids before overset assembly. The [moving domain example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) includes a cylinder mask. General hole cutting, donor search, interpolation, boundary conditions, and a flow solve remain separate steps. The [user guide](./GUIDE.md#scope-and-verification) describes what to check before using a grid in a simulation.
