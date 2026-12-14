# From a drawing to an ADflow input

Start with the [one-metre cylinder](references/cylinder.svg). The drawing supplies the diameter. We assume a one-metre span, slip at the wall and symmetry at the two ends. This gives a small, steady Euler example with one connected grid. The [moving wings](media/tandem.mp4) are a separate meshing demonstration.

With the [skill](mesh-replay/SKILL.md) installed, attach the drawing in Codex and try this prompt.

> $mesh-replay Build a single O-grid around this cylinder with the MACH backend. Use a one-metre span and symmetry at both ends. Give me the CGNS grid, a replay script, and the worst cell quality measurements. Check the boundary conditions for a steady Euler run.

## 1. Use the MACH image

Install Docker and start the engine. Run the following from the repository root on a machine with room for the image. The wrapper uses [MDO Lab's Ubuntu 24.04 stable image](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/installInstructions/dockerInstructions.html), which supports both Apple Silicon and x86-64.

```sh
docker pull mdolab/public:u24-gcc-ompi-stable
./mesh image cylinder --overset off --out cyl \
  --reference references/cylinder.svg \
  --observed "The diameter is 1 m" \
  --assume "Use a uniform 1 m span with symmetry at both ends"
./mesh image replay cyl/replay.py --check
```

The [wrapper](mesh-replay/scripts/mesh) mounts the script templates read-only and the working directory at `/home/mdolabuser/mount`. It sources the image's MACH environment and runs the same CLI as a native installation. Use relative paths under the working directory. For a reproducible environment, record the image digest and set `MACH_IMAGE` to that digest for subsequent runs.

```sh
export MACH_IMAGE="$(docker image inspect --format '{{index .RepoDigests 0}}' mdolab/public:u24-gcc-ompi-stable)"
```

If you already have a native MACH installation, omit `image`. On the optional macOS cache build use `./mesh replay --backend mach cyl/replay.py --check`. Build and check in the same environment. When switching environments, transfer the script and create a fresh baseline.

## 2. Inspect the grid

| File | What to inspect |
| --- | --- |
| [`cyl/replay.py`](examples/cylinder/replay.py) | Parameters, assumptions, surface construction, mesh generation and the optional solver call |
| `cyl/run/mesh_000.xyz` | Formatted Plot3D coordinates |
| `cyl/run/mesh_000.cgns` | The grid, SI units, boundary families and reciprocal seam connections |
| `cyl/run/manifest.json` | Input and script fingerprints, software versions, grid topology and quality by frame and block |

The default grid has 81 × 5 × 25 nodes and 7,680 cells. Follow the circumferential direction around the cylinder. The two ends of that loop must connect to each other. The two spanwise ends are symmetry planes. The radial direction starts at the cylinder wall and ends at the farfield. The [boundary checks](mesh-replay/scripts/mach.py) read the CGNS file back and verify each assignment.

The generator rejects nonfinite coordinates, collapsed edges and nonpositive corner Jacobians. Read the worst block and frame in the terminal. The [quality report](VERIFICATION.md) explains why wall angles, spacing ratios and aspect ratios still need engineering judgement. When available, run `cgnscheck cyl/run/mesh_000.cgns` as a separate file-format check.

## 3. Run the optional Euler example

```sh
./mesh image replay cyl/replay.py --simulate
```

The script first runs the replay and boundary checks. The [ADflow driver](mesh-replay/scripts/euler.py) uses one process, Mach 0.2, zero incidence, a reference length of one diameter and a reference area of diameter times span. It requests a relative residual of 10⁻⁸ within 500 cycles. The solver writes its output under `cyl/flow/`. The driver writes `summary.json` with the grid fingerprint, residual ratio, lift coefficient and drag coefficient only after its convergence and finiteness checks pass. For another attempt, use `--flow-out cyl/flow-2`.

This is a small test of the mesh-to-solver workflow. Inviscid flow omits viscous separation and vortex shedding. The outer radius is only four diameters. A physical drag prediction would require a different model and verification of domain size and resolution. The [ADflow tutorial](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/airfoilanalysis_adflow.html) covers a viscous airfoil case.

**Verification status.** We tested the native mesh build, CGNS readback, boundary coverage, replay and command construction. The container and the ADflow solve still need an end-to-end run. No flow coefficients are reported here.

## 4. Change the geometry or motion

```sh
./mesh image gust --set spacing=1.2 --frames 5 --out formation
./mesh image replay formation/replay.py --check
./mesh image jetfoil --frames 5 --out fan
./mesh image surface --input wing.xyz --set distance=0.05 --out custom
```

The [surface interface](GUIDE.md#use-pyhyp-or-your-own-surface) accepts structured Plot3D patches. [pyHyp](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/) grows volume layers from those patches. When bending or twist is specified, [IDWarp](https://mdolab-idwarp.readthedocs-hosted.com/en/latest/tutorial.html) takes the displaced wall coordinates and updates the volume. Each wing uses the same undeformed reference. Imported patches share one warp. Rigid pitch, heave and placement are applied last. [cgnsutilities](https://github.com/mdolab/cgnsutilities) generates Cartesian backgrounds and writes the assembled coordinates.

The overset examples still require closed component surfaces, boundary conditions, suitable hole cutting, donor search and interpolation checks. The built-in `--simulate` option is limited to the stationary, single-grid cylinder. The [MACH-Aero tutorials](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/) cover the subsequent steps toward overset CFD and adjoint-based design optimization.
