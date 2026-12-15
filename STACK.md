# Built with MACH-Aero and PyVista

OversetGym Mesh uses [MDO Lab’s MACH-Aero](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/) for mesh generation, deformation and CGNS handling. [PyVista](https://docs.pyvista.org/) provides a separate viewer for inspecting the resulting grids. You can generate and replay a mesh without installing the viewer.

## MACH-Aero components

The table covers all six core and four optional packages in the [upstream module list](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/). The classification belongs to MACH-Aero. OversetGym’s default `mach` backend requires both pyHyp and cgnsUtilities.

| Package | Upstream | Use in OversetGym Mesh |
| --- | --- | --- |
| [pyHyp](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/) | Optional | **2.6.3** marches structured surface patches into body-fitted volume grids. [Marching code](mesh-replay/scripts/runtime.py) |
| [cgnsUtilities](https://github.com/mdolab/cgnsutilities) | Optional | **2.9.0** builds Cartesian backgrounds with `simpleCart`, assembles CGNS blocks and reads them back. [Grid setup](mesh-replay/scripts/mach.py) |
| [IDWarp](https://mdolab-idwarp.readthedocs-hosted.com/en/latest/) | Core | **2.6.4** propagates prescribed bend and twist into wing and imported volume meshes through `USMesh`. Rigid motion uses NumPy. [Deformation code](mesh-replay/scripts/mach.py) |
| [baseClasses](https://mdolab-baseclasses.readthedocs-hosted.com/en/latest/) | Core | **1.8.5** supports pyHyp and IDWarp. The optional cylinder driver also uses `AeroProblem`. |
| [ADflow](https://mdolab-adflow.readthedocs-hosted.com/en/latest/) | Core | The [optional Euler driver](mesh-replay/scripts/euler.py) targets a stationary single-grid cylinder. The native verification environment had no runnable ADflow installation. |
| [pySpline](https://mdolab-pyspline.readthedocs-hosted.com/en/latest/) | Core | B-spline routines for other MACH tools. Unused by the current recipes. |
| [pyGeo](https://mdolab-pygeo.readthedocs-hosted.com/en/latest/) | Core | Geometry design variables and constraints for a future optimization loop. |
| [pyOptSparse](https://mdolab-pyoptsparse.readthedocs-hosted.com/en/latest/) | Core | Optimizer interface for that future loop. |
| [multiPoint](https://mdolab-multipoint.readthedocs-hosted.com/en/latest/) | Optional | Distributed multipoint optimization. No current integration. |
| [DAFoam](https://dafoam.github.io/) | Optional | OpenFOAM-based adjoint solver. No current integration. |

**04F import.** The [LT_nac release](examples/installed/README.md) uses NumPy and cgnsutilities for mesh inspection. Its staged geometry rebuild uses the supplied scripts and pyHyp. Repeating the moving-grid donor checks requires the lab’s ADflow fork.

**What this repository adds.** The [case scripts](mesh-replay/scripts/cases) define the geometry, topology and motion. MeshReplay builds [wingtip caps](mesh-replay/scripts/wing_tip.py), checks [wall closure](mesh-replay/scripts/shell.py) and [fan junctions](mesh-replay/scripts/installed_audit.py), [reuses unchanged marches](mesh-replay/scripts/remesh.py) and records mesh quality and fingerprints for replay. The [verification report](VERIFICATION.md) covers mesh checks. The wing and fan examples still require solver-side overset assembly and validation.

## Native mesh environment

These versions describe the Apple Silicon mesh runs. Other platforms can use the [MACH image instructions](MACH.md). Record the image digest and the generated `run/manifest.json` to reproduce a particular run.

| Layer | Reference environment |
| --- | --- |
| Arrays and geometry | Python 3.11.15, NumPy 2.4.3 and SciPy 1.17.1. The archived installed preview also uses [Manifold](https://github.com/elalish/manifold) (`manifold3d` 4.0.0) for solid unions, clearance and inside tests. |
| Native libraries | mpi4py 4.1.1, Open MPI 5.0.9, PETSc 3.24.4, CGNS 4.5.1 and parallel HDF5 2.0.0. The replay runs on one MPI rank. |
| Build | The [macOS build script](tools/bootstrap-mac.sh) pins [pyHyp](https://github.com/mdolab/pyhyp/commit/476c682c10a298859a7b657ca7c9b78f6ca7ee5a) and [IDWarp](https://github.com/mdolab/idwarp/commit/d399e6d214453abc509435b58340dea7fded01c3) and applies local PETSc 3.24 patches. The native build uses GNU Fortran and NumPy F2PY. |

The lightweight `--backend numpy` preview writes Plot3D with analytic layers. The earlier `--backend pyhyp` path uses pyHyp with analytic motion. Use `--backend mach` for IDWarp.

## PyVista and other renderers

The [PyVista viewer](tools/render_pyvista.py) reads HDF5 CGNS coordinates with h5py, checks the coordinate hash against the replay manifest, and builds quadrilateral panels for walls, outer layers and slices. The desktop viewer supports scrubbing through frames. The [HTML exports](https://github.com/SichengHe/OversetGym-Mesh/releases/tag/assets-v1) each show one frame.

| Output | Reference environment |
| --- | --- |
| [Interactive mesh inspection](GUIDE.md#pyvista-visualization) | Python 3.13.2, NumPy 2.2.6, h5py 3.14.0, [PyVista](https://docs.pyvista.org/) 0.46.4 and [VTK](https://vtk.org/) 9.5.2 |
| PyVista HTML | trame 3.13.2, trame-vtk 2.11.8 and trame-vuetify 3.2.2 |
| PyVista gust movie | imageio 2.37.0 and imageio-ffmpeg 0.6.0 |
| [Interactive web scenes and CAD-to-mesh film](tools/tandem_web/package.json) | Three.js 0.180.0, esbuild 0.25.12 and Node.js 22. Film capture uses playwright-core 1.66.0, Chrome and FFmpeg. |
| [Blender scenes](https://github.com/SichengHe/OversetGym-Mesh/releases/tag/assets-v1) | Blender 4.5.17 and its Python API |

To inspect a newly generated wing mesh, run the first command in the MACH environment and the second in the PyVista environment, both from the repository root.

```sh
./mesh gust --backend mach --frames 5 --out wing-view
FLIGHT_RUN="$PWD/wing-view/run" python3 tools/render_pyvista.py gust
```

For publications, see the [MACH-Aero module citations](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machFramework/citeUs.html) and [PyVista citation](https://docs.pyvista.org/getting-started/authors).
