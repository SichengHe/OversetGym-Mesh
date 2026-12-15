# From a drawing to an ADflow input

Start with the [one-metre cylinder](references/cylinder.svg). The drawing supplies the diameter. We assume a one-metre span, slip at the wall and symmetry at the two ends. This gives a small, steady Euler example with one connected grid. The [moving wings](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--tandem.mp4) are a separate meshing demonstration.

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
./mesh image check-cfd cyl/run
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

## JetFoil 04F

For a [full installed-fan mesh](examples/installed/README.md), place the 04F release ZIP in the working directory mounted by Docker. The input CGNS uses ADF and requires a CGNS build that can read it.

```sh
./mesh image jetfoil --release JetFoil_patent_release_2026-12-15.zip --out fan
./mesh image check-cfd fan/run
```

The supplied logs use a patched ADflow with selective block rotation. A stock solver image alone cannot reproduce the reported moving-grid configuration. See the [separate build and solver plans](examples/installed/README.md#rebuild-or-rerun-the-donor-checks).

## 4. Change the geometry or motion

```sh
./mesh image gust --set spacing=1.2 --frames 5 --out formation
./mesh image replay formation/replay.py --check
./mesh image jetfoil --preview --frames 5 --out fan-preview
./mesh image surface --input wing.xyz --set closed=True --set distance=0.05 --out custom
```

The [surface interface](GUIDE.md#use-pyhyp-or-your-own-surface) accepts structured Plot3D patches. [pyHyp](https://mdolab-pyhyp.readthedocs-hosted.com/en/latest/) grows volume layers from those patches. When bending or twist is specified, [IDWarp](https://mdolab-idwarp.readthedocs-hosted.com/en/latest/tutorial.html) takes the displaced wall coordinates and updates the volume. Each wing uses the same undeformed reference. Imported patches share one warp. Rigid pitch, heave and placement are applied last. [cgnsutilities](https://github.com/mdolab/cgnsutilities) generates Cartesian backgrounds and writes the assembled coordinates.

The imported wing above must already include both tips and form one genus-zero shell. For an intentional opening use `--set closed=False` and specify the cut boundary separately. With that default setting, shell closure remains unverified.

## 5. Mesh a finite wing

Use a native MACH environment for the following commands or insert `image` after `./mesh` for Docker.

```sh
./mesh gust --backend mach --equations euler --out slip
./mesh gust --backend mach --equations rans --first-spacing 2e-5 --out viscous
./mesh replay --backend mach viscous/replay.py --check
```

The MACH preset marches the wing skin with pyHyp and builds two H caps by transfinite interpolation. The default `tip_bulge=0.20` raises each cap centre by 4.81 mm on the undeformed reference wing. It shifts internal grid lines together and leaves the perimeter fixed at every layer. Use `--set tip_bulge=0` for flat caps.

CGNS one-to-one connections join the contour seam and cap interfaces. Skin and tips share a wall family at `kMin`. The outer `kMax` faces carry the overset tag. The background carries farfield conditions. The [MACH-Aero Pointwise tutorial](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/aero_pointwise.html) illustrates an O-grid tip. The [overset tutorial](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/overset_surface_mesh.html) uses a separate overlapping tip mesh.

**Euler** uses `BCWallInviscid` and four cells across the cap thickness. Refine the tips and trailing edge until the pressure field and loads of interest converge. **RANS** uses `BCWallViscous`, six cells across the cap thickness, a finer contour and more stations near the tips. The layer count adapts to the specified first spacing and collar depth using a nominal `growth_limit=1.2`. See the [pyHyp volume meshing tutorial](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/aero_pyhyp.html) for the marching inputs.

The example requests a 20 µm first layer. Check `first_layer_min_m`, `first_layer_max_m`, `max_wall_angle_deg` and `max_layer_growth` for skin and caps after motion. The requested spacing and growth need not hold locally.

Both presets use a rounded analytic trailing edge. Preserve the intended geometry when preparing other sections.

- **Rounded** — resolve the curvature continuously around the edge.
- **Sharp** — join the two sides at one edge. Keep any wake cut separate from the physical wall and avoid a collapsed base face.
- **Blunt** — mesh the finite base with resolved cells, match the adjacent spacing and continue the base into both tips. The [preFoil example](https://mdolab-mach-aero.readthedocs-hosted.com/en/latest/machAeroTutorials/airfoilanalysis_prefoil.html) shows how to prescribe a blunt edge.

The [CFD preflight](CFD_CHECK.md) checks boundary coverage on saved grids. The wing commands generate grids only. Before overset CFD, verify wall and outer boundary conditions, hole cutting, active donors and interpolation throughout the motion. The built-in `--simulate` option is limited to the stationary, single-grid cylinder.

## 6. Size and check the first layer

Choose a y+ target for your turbulence model and wall treatment. The 04F blade skins have measured first cell-centre distances of 12.29 to 15.00 µm. Wall y+ requires a viscous solution. The following sizing example uses the archived preview. To size a viscous grid using your own flow estimates, set the shell variables `NU` to the kinematic viscosity in m²/s and `U_TAU` to the friction velocity in m/s. Both must be positive. For the [installed example](GUIDE.md#change-the-installed-fan), install the junction-check dependency first.

```sh
./mesh gust --equations rans --y-plus 1 --nu "$NU" --u-tau "$U_TAU" --out gust-wall
./mesh installed --preview --y-plus 1 --nu "$NU" --u-tau "$U_TAU" --out fan-wall
```

The generator estimates [y+ = uτ d / ν](https://turbmodels.larc.nasa.gov/Other_exp_Data/Speedbump_sep_exp/Smooth_Body_Separation_Exp_Final_Report.pdf#page=72) from the first cell centre's normal distance `d`. At target 1 the design limit is `d = ν / uτ`. An orthogonal first layer is twice that distance thick. The generator starts at 80% of this thickness and may reduce it for short installed collars.

### Optional XH1 estimate for the archived preview

```sh
./mesh installed --preview --y-plus 1 --out xh1-spacing
```

Omitting both flow inputs in this command selects the [04F XH1 estimate](mesh-replay/scripts/yplus.py) at the default radius of 0.125 m. The assumed test point is 12 m/s, 45°, 10,478 rpm and sea level. The model uses a tip speed of 137 m/s, a diameter Reynolds number of 2.4 million and ν = 1.46 × 10⁻⁵ m²/s. A flat-plate estimate `Cf = 0.0592 Re_D^(-0.2)` gives `uτ ≈ 5.42 m/s`, a centre limit of 2.69 µm and a nominal first edge of 4.31 µm.

This approximation supplies a single friction velocity for sizing. It leaves the default patent-inspired ring and long tail in place. Choose the [free-tip geometry](GUIDE.md#change-the-installed-fan) separately. For another radius or for gust RANS, supply both flow inputs when using `--y-plus`.

The [baseline](examples/installed-preview/yplus/replay.py) and [assumed overlapping rotor](examples/installed-preview/projected/yplus/replay.py) each use 1,481,136 cells for a single sizing frame. Both peak at an estimated y+ of 0.904 on the ring. They share the ring grid and the same friction velocity assumption. The calculation cannot predict how changing blade twist changes wall shear.

Inspect `yplus_design` and each `snapshots[].wall_resolution` in `run/manifest.json`. Compare the estimated maximum, 95th percentile and count above target by region, including the two faces adjacent to the trailing edge at each span station. The installed junction check uses a geometric mask and excludes buried blade ends. `solver_verified` remains false. Without a y+ design the report gives geometric distances only.

### Verify a viscous solution

For a separate ADflow run, add `yplus` and `blank` to [surfaceVariables](https://mdolab-adflow.readthedocs-hosted.com/en/latest/options.html) and `yplus` to `monitorVariables`. After checking convergence, run the [checker](tools/check_yplus.py) on one HDF5 CGNS surface solution with NumPy and h5py installed.

```sh
python3 tools/check_yplus.py case_surf.cgns --target 1
```

The checker selects MeshReplay wing walls and ADflow's unnamed viscous walls by default. For other viscous wall families, repeat `--family NAME` to select them explicitly. Review `skipped_zones`. The tool counts only physical faces with `Iblank=1` and gives each face equal weight. It reports the peak, 95th percentile and number above target. Exit codes are 0 within target, 1 above target and 2 for invalid input. Repeat for relevant phases of a moving case.
