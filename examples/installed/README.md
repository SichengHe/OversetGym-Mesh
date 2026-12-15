# JetFoil 04F · LT_nac

[Download the interactive viewer](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--JetFoil-04F-viewer.zip) · [Watch the tour](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/media--jetfoil-04f.mp4) · [Audit results](audit.json) · [Replay](replay.py)

![JetFoil 04F cutaway, wing and duct layers and midspan blade O-grids](jetfoil-04f.png)

**Source.** Dewang Sahay, *JetFoil patent fan: geometry, mesh and the scripts that build them*, 15 December 2026, case `04F_jetfoil_patent_crossflow`, grid `LT_nac`. The release credits Purdue University and XD² Lab at the University of Tennessee, Knoxville. This is a research test case with assumed dimensions and blade profiles. The [patent figure](https://patents.google.com/patent/US12291977B2/en) provides layout context. The release provides the actual mesh.

Extract the ZIP and open `JetFoil-04F.html` in a browser. In a local checkout, open `examples/installed/interactive.html`. The 325 mm cruise wing cell contains a 250 mm fan with 45 rotor blades and 28 vanes. The supplied CAD uses millimetres. The CFD mesh uses metres and adds two 37.5 mm solid end plates absent from the CAD. The offline viewer shows selected surface grids and sections from 122 near-body zones. It hides the plates in the initial view and omits the 135 background blocks. Turn the rotor or inspect a blade section without loading the full volume.

[Explore the pressure coefficient in 3D](https://xd2lab.github.io/oversetgym/#solution) or [inspect the mesh](https://xd2lab.github.io/oversetgym/#jetfoil). The solution viewer loops through steps 489–504. Drag to orbit, click a face to pause and probe, or scrub through the individual steps. The [reproduction notes](../../VERIFICATION.md#jetfoil-04f-wall-fields) describe the units, masking and data checks.

## Download just the grid

[JetFoil 04F grid and six cuts (ZIP, 208 MB)](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/JetFoil-04F-LT_nac.zip) contains the original CGNS, mesh report and explicit cuts. From the project root, use the following for the static mesh audit.

```sh
./mesh fetch jetfoil
unzip downloads/JetFoil-04F-LT_nac.zip -d downloads
./mesh check-cfd downloads/LT_nac
```

The standalone mesh excludes the original solver logs, build scripts and CAD. The command below uses the complete source release to check recorded donor evidence.

## Install or verify

Run from the repository root with [MACH](../../MACH.md), NumPy and cgnsutilities. Both `./mesh installed` and `./mesh jetfoil` select 04F. For a new checkout, supply the original ZIP or the extracted release folder. The binary and solver logs stay local. The archive is not distributed in Git.

```sh
./mesh installed --release "$HOME/Downloads/JetFoil_patent_release_2026-12-15.zip" --out examples/installed
```

For an existing installation, run only the checks. They leave the files untouched.

```sh
./mesh replay --backend mach examples/installed/replay.py --check
./mesh check-cfd --json examples/installed/run
```

A new output folder such as `--out fan` gets its own replay script and local checking modules. To supply the archive once, set `JETFOIL_RELEASE`. The importer also recognises the local `verified/jetfoil_20261215` extraction and the release ZIP in the current folder or Downloads. An unknown archive fails closed. Import copies only the 98 named data files, verifies their hashes and atomically installs the checked run. It executes no release scripts.

The solver input is `run/OVERALL_04F_LT_nac.cgns`. Keep the six explicit cut surfaces with `explicit.json`, the build report, sponge, FW-H and microphone files alongside it. The source archive includes separate CAD and generator files. The mesh and ten STEP/STL files matched the release checksums. Its SHA-256 is `c9e4de3c8c195306f6882f316fe45868b84c39b6609fd6c7efcb0cadcb26efb5`. The CGNS SHA-256 is `89d86cafcc26e8b30306ea7ab6ced9948670b1cecbede27fffe00444f199f2d1`.

## How to mesh the junctions

1. **Match the drum radii.** At each of the 54 graded radii, unwrap a closed section into circumferential distance and axial position, `(r θ, y)`. Include the blunt trailing-edge base. Grow a periodic O-grid with smoothed normals and tangential redistribution. Wrap each layer back to its cylinder. The 32 outward steps start at 30 µm, grow by 1.25 and are capped at 0.75 mm before smoothing.
2. **End the blade grid on the walls.** Each O-grid has 35 × 54 × 33 nodes. Join the duplicated i seam. Assign k-min to the blade or vane wall and k-max to the overset fringe. The two j faces are hub and casing walls with patch families split by axial position. A free blade tip needs its own closure and a resolved gap. Applying a free-tip cap here would introduce a surface inside the wall junction.
3. **Keep each row in its own drum.** The two drums have 720 circumferential cells, or 16 cells per rotor pitch. The rows have at least 17.08 mm and 17.53 mm of axial margin inside their respective drums. The drums overlap axially by 7.5 mm. The rotor moves about +y at −1097.28 rad/s. Only `R1_b00` through `R1_b44` and `drum_R1` move. All 211 other blocks are static. Wall velocity is specified independently from block motion.
4. **Close the wing cell.** Use the passage, cowl, wing and 14 hub zones, plus 15 zones per plate. The cowl, wing, two ribs and two plates have distinct explicit cut masks and target zones. Preserve those mappings. Three nested Cartesian levels contribute 81 blocks. The 54 outer blocks reach a sphere of radius 100 m.

[Row replay](../../mesh-replay/scripts/jetfoil_omesh.py) uses just the two first blade skins at k-min and their drum radii. It remarches both template volumes, rotates them through the row pitches and checks all 73 volumes against the delivered coordinates. The source method and parameters are described in the release's `shared/ducted_fan/mesh/blade_omesh.py` and `drums.py`. This test is independent of the full geometry-to-volume build.

## What passed

| Local readback | Result |
| --- | ---: |
| Structured blocks / cells / nodes | 257 / 19,633,626 / 21,069,727 |
| Minimum scaled Jacobian over all eight corners | 0.227060 in the passage |
| Minimum signed corner determinant | 4.419 × 10⁻¹⁴ m³ |
| Maximum edge aspect ratio | 334.89 on the left plate |
| Maximum adjacent spacing ratio | 2.613 in the passage |
| Viscous / overset / far-field BC patches | 2,771 / 238 / 54 |
| Directed one-to-one interfaces | 994 with coincident nodes |
| Uncovered / multiply assigned face quads | 0 / 0 |
| Maximum remarched coordinate difference | 1.74 × 10⁻¹⁶ m |
| First cell-centre normal distance on blade and vane skins | 12.29–15.00 µm |
| Largest blade or vane first-layer angle from normal | 17.99° |

The high aspect ratio and adjacent spacing change identify areas to inspect in a refinement study. Actual wall y⁺ requires a viscous solution. The supplied ADF file passes the local `cgnscheck` read with 7,154 metadata warnings. The warning counts are 771 missing data classes, 257 missing zone families, 3,063 unresolved family references and 3,063 explicit BC types paired with family names. The audit reads the explicit face types and verifies complete coverage. It does not rewrite the original file.

**Solver evidence.** The supplied frozen summary and 40 position logs report zero final orphans with `nearWallDist=0.002` m. The fine check uses 0° through −8° in 0.5° steps. The other sweep uses −15° through −345° in 15° steps. The release uses selected outer-slab priorities of 1.01. Early passes contain orphans. The final pass is the relevant count. These records apply to this exact grid and solver setup only. No local flow solution or new donor search is claimed.

## Rebuild or rerun the donor checks

Extract the trusted release first. These commands print the four-stage build plan and a separate solver check plan without executing external scripts. Choose new output folders. The build stages are the near-body meshes, drum refinement, plate and passage generation, and background assembly. Set `RELEASE` to your extracted root.

```sh
RELEASE=verified/jetfoil_20261215
./mesh build-04f "$RELEASE" --out verified/04f-build
./mesh build-04f "$RELEASE" --gate --grid-dir examples/installed/run --out verified/04f-gate
```

Append `--run` only in the appropriate environment. The [build wrapper](../../mesh-replay/scripts/jetfoil_build.py) checks the script and geometry inputs before staging a clean copy. The release reports a 12 GB container for generation. A newly built grid under `scripts/cases/04F_jetfoil_patent_crossflow/mesh/grids/LT_nac` can be passed directly to `./mesh check-cfd`. Use that directory as `--grid-dir` to run its own donor checks. The lab’s patched solver is required for selective rotor motion, independently prescribed wall speeds and the original acoustic setup. The archive does not include that fork. The full construction and gate were checked in plan mode only on this machine.

To regenerate the offline viewer, install the dependencies from `tools/tandem_web/package-lock.json` with `npm ci` in that directory, then run `./mesh replay --backend mach tools/jetfoil_04f_view.py --preview --bundle media/JetFoil-04F-viewer.zip` from the repository root. The PNG capture needs Chrome. See [how to record the viewer](../../VERIFICATION.md#jetfoil-04f-viewer-tour).

The [270-block installed concepts](../installed-preview/README.md) and [78-block isolated preview](../jetfoil-preview/replay.py) remain available through `./mesh installed --preview` and `./mesh jetfoil --preview`. The earlier movie and paper used these approximations.
