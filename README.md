<p align="center">
  <img src="./media/oversetgym.svg" width="680" alt="OversetGym Mesh">
</p>

<p align="center">
  by <a href="https://sichenghe.github.io/">Sicheng He</a>
</p>

<p align="center">
  <a href="#try-it">Quick start</a> ·
  <a href="./media/tandem.mp4?raw=true">Video</a> ·
  <a href="./GUIDE.md">Guide</a> ·
  <a href="./VERIFICATION.md">Verification</a> ·
  <a href="./mesh-replay/SKILL.md">Skill</a>
</p>

---

**OversetGym Mesh** is a Python tool for building, moving, and checking structured CFD meshes. With the [Codex skill](./mesh-replay/SKILL.md), you can start with a sketch, a video, or a written request. You get a mesh **and the Python script that made it**.

Suppose you have a [video of two wings flying through a gust](./references/gust.mp4). What happens if you move the wings farther apart? Change `spacing` from `0.9` to `1.2` metres in [the generated script](./examples/gust/replay.py). At a prescribed gust speed of 15 m/s, the delay between the wings increases **from 60 to 80 ms**. The script updates the geometry and timing, then checks every cell at each saved instant.

<p align="center">
  <a href="./media/tandem.mp4?raw=true"><img src="./media/tandem.gif" width="800" alt="The moving computational domain slides over a fixed ground cylinder during a 30-degree turn. Two wing meshes pitch and flex inside the moving grid."></a>
</p>

<p align="center">
  <a href="./media/tandem.mp4?raw=true"><strong>Full video (MP4, 16 s)</strong></a> ·
  <a href="./GUIDE.md#inspect-the-wing-and-cylinder-meshes">Inspect in 3D</a>
</p>

*The computational domain turns 30° and sweeps over a fixed cylinder. As the wings pitch and flex overhead, the background grid marks nodes inside the cylinder as inactive. The full video shows the same prescribed motion in both reference frames.*

The built-in cases run with **Python and NumPy**. For volume meshing from your own structured surface, you can use [pyHyp](https://github.com/mdolab/pyhyp). Both backends write multiblock Plot3D files. The pyHyp backend also writes CGNS.

## Try it

After [downloading the repository](https://github.com/SichengHe/OversetGym-Mesh/archive/refs/heads/main.zip), open `oversetgym.html` in a browser. You can change the geometry, inspect the grid, and download a standalone script. Open `blender_views/Tandem-3D.html` to orbit the scene above or switch between **Ground** and **Domain**.

To build your first mesh from a terminal on macOS or Linux, run these commands from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy

./mesh gust --frames 5 --out flight
python flight/replay.py --check
```

This gives you five snapshots of the two wings and their background grid in the block frame. Each snapshot contains **36,672 hexahedral cells**. The check rebuilds them in a temporary directory and compares the results with the files in `flight/run/`.

Now edit `spacing` in `flight/replay.py` and save the wider formation separately.

```sh
python flight/replay.py --out wider
python flight/replay.py --out wider --check
```

You can send a colleague just `replay.py`. They can regenerate this example with NumPy, without the video, a model, or this repository.

## What can I start with?

| Input | Example | What you can change |
| --- | --- | --- |
| [A dimensioned sketch](./references/cylinder.svg) | [Cylinder](./examples/cylinder/replay.py) | Switch from a single O-grid to a [collar and background grid](./examples/overlap/replay.py) while keeping every wall node in place. |
| [A flight clip](./references/gust.mp4) from [XD² Lab](https://sichenghe.github.io/) | [Tandem wings](./examples/gust/replay.py) | Change the wing spacing, bend, or twist. Compare the [Blender](./blender_views/gust.mp4) and [PyVista](./pyvista_views/gust.mp4) views. |
| [A written request](./references/jetfoil.txt) | [JetFoil](./examples/jetfoil/replay.py) | Rotate 45 blades and the hub past 28 fixed vanes in a 78-block mesh. |
| A structured Plot3D surface | [Custom geometry](./GUIDE.md#use-pyhyp-or-your-own-surface) | Choose the first cell height, marching distance, and motion law. |

The [MeshReplay skill](./GUIDE.md#ask-for-a-mesh) helps Codex interpret a reference and write down which dimensions came from it and which you assumed. For example, the flight clip shows the formation, and the accompanying description gives the spacing. We prescribe the wing profiles and deformation. The command line takes explicit parameters, so you can also skip the skill entirely.

## How do I know the mesh is good?

Each run records its settings, software versions, file fingerprints, and the minimum scaled Jacobian over all eight corners of every cell in every exported frame. A nonpositive value stops the run. [The verification report](./VERIFICATION.md) also covers first-layer angles, spacing ratios, and CGNS readback.

These checks cover individual grids before overset assembly. The [moving domain example](./GUIDE.md#inspect-the-wing-and-cylinder-meshes) includes a cylinder mask. General hole cutting, donor search, interpolation, boundary conditions, and a flow solve remain separate steps. The [user guide](./GUIDE.md#scope-and-verification) describes what to check before using a grid in a simulation.
