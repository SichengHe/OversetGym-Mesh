# Checking Cartesian stencil clearance on moving overset grids with OversetGym Mesh

Sicheng He, Dewang Sahay, and Rohit Sunil Kanchi

[Read the five-page draft](./OversetGym-Mesh.pdf) · [LaTeX source](./main.tex) · [Figures](./figures/)

This companion reproduces the clearance experiment, Table 1 and all four figures from saved geometry. It runs without MACH-Aero, a CFD solver or access to the main project. The cylinder and fan files document separate mesh audits. Those grids are not needed for the clearance experiment.

## Run the experiment

First run `./mesh fetch paper` from the repository root to restore `paper/analysis/wings.npz`. For a browser download, see [the data instructions](../DOWNLOADS.md#reproduce-the-paper).

Run the following from the folder containing this README. The numerical run used Python 3.11.15, NumPy 2.4.3, SciPy 1.17.1 and manifold3d 4.0.0. Use a fresh environment. Keep Python assertions enabled.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy==2.4.3 scipy==1.17.1 manifold3d==4.0.0 reportlab==4.4.9
python analysis/stencils.py --out results
python analysis/check.py results
python analysis/figures.py
```

The first script checks all 2,624 lattice combinations, finds a closest probe and triangle at each pose, and cross-checks each selected pair by linear programming. It produces `results/screen.csv`, `results/constructed.csv` and `results/witness.json`. Without `--out` it overwrites the recorded outputs beside the script.

The second script checks the counts against the recorded table. It also independently sums oriented solid angles for all eight centres of the selected stencil at each constructed shift and for the rounded example at 105 ms. To check the supplied outputs directly, run `python analysis/check.py` with NumPy alone. The last few digits of distances and a choice between tied closest pairs can depend on numerical libraries.

The figure script reads the recorded CSV and geometric arrays in `analysis/` and writes four vector PDFs to `figures/`. The manuscript figures used Python 3.12.14, NumPy 2.3.5 and ReportLab 4.4.9. To draw from a new run, copy the verified `results/screen.csv` over `analysis/screen.csv` in a working copy. To rebuild the paper from the included figures and LaTeX source, run `pdflatex main.tex` twice in this directory. The output is `main.pdf`.

## What to expect

| Refinement | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Flagged pose–offset pairs out of 328 | 292 | 312 | 320 | 307 | 72 | 16 | 0 | 0 |
| Largest number of flagged probes out of 6,784 | 6,436 | 2,384 | 308 | 44 | 8 | 2 | 0 | 0 |

The reciprocal minimum clearance is approximately 7.237505. At refinement 7, all eight trial shifts pass at every pose. At 25 poses a separately constructed shift puts a bracketing centre inside a wing. Each such shift flags one probe. At 105 ms, the rounded fractional shift (0.854, 0.408, 0.214) flags probe 4734. At refinement 8 the bound excludes such intrusions for every translation at these poses.

A flag refers to the eight Cartesian cell centres bracketing a prescribed probe. No hole cutting, solver donor assignment, flow integration or interpolation error estimation is performed. No guarantee is made between poses.

## Data and conventions

- All indices start at zero. Coordinates are in metres. Array component order is x, y, z. Times are in milliseconds.
- `wings.npz` contains 41 poses. Each has two triangulated walls (`vertices`, `faces`) and 6,784 probe coordinates (`probes`). Each probe is the mean of the eight vertices of a cell in the outer two layers of a wing block. `h`, `edge` and `dims` are the base spacing, lower background corner and cell counts. `times_ms` holds the sample times. `baseline` contains the original unshifted counts from the CGNS audit. `first` contains the front wing's main block at time zero.
- `screen.csv` has one row per pose and refinement. In a column such as `shift_011`, the three digits specify multiples of half a refined spacing in each coordinate. The background cell centres are given by `edge + (k + 0.5 + delta) * h / refinement`. The eight integer neighbours follow from the floor of the probe's coordinates relative to the first centre.
- `constructed.csv` records one additional shift per qualifying pose at refinement 7. The three shift values are fractions of a full refined spacing. `witness.json` records the selected closest pair, its coordinates and the interior point at 105 ms. The triangle index runs across the front wing followed by the rear wing.
- `panels.npz` contains the cylinder section and rotor surfaces used in Figure 2. Its hub is schematic. The drawing of the second wing uses the first wing translated by 0.9 m at time zero. Figure 3 is a schematic in scaled coordinates.
- `cfd-preflight.csv` records the 41 wing and 24 fan CGNS audits. `cylinder.json` reports the single-grid cylinder check. `fan-reuse.json` contains the two fan settings, cache records and reference block digests. The baseline has five saved frames and the edit has one. The reuse comparison is between the undeformed reference volumes. The check compares records and does not regenerate the fan volumes.

## Provenance and optional full regeneration

The [OversetGym Mesh](https://github.com/SichengHe/OversetGym-Mesh) grid records are from revision `96176d8`. The analysis used checkout `c1320d2bf8c13b5a6df8aa24110c2f765754ce68`. Access to the main repository and its MACH environment is required only to regenerate the CGNS inputs. The tandem motion follows the [XD² Lab demonstration](https://sichenghe.github.io/files/oversetgym_demo.mp4) with prescribed wing geometry and motion. The fan uses the layout in [Moore et al., US 12,291,977 B2](https://patents.google.com/patent/US12291977B2/en) with assumed profiles.

For a full regeneration, use a clean checkout containing `paper/analysis` and follow the [MACH instructions](../MACH.md). The run used pyHyp 2.6.3, IDWarp 2.6.4 and cgnsUtilities 2.9.0. Run these commands from the repository root in a working copy. The extractor writes both NPZ files and requires exact coordinate hashes for the original 41 frames. A different numerical build can fail this check. The bundled data remain usable independently.

```sh
./mesh gust --frames 41 --out flight
./mesh cylinder --overset off --out cylinder-single
./mesh replay --backend mach examples/installed/streamlined/replay.py
./mesh replay --backend mach paper/analysis/extract.py flight/run --cylinder cylinder-single/run
./mesh check-cfd --overlap flight/run
./mesh installed --frames 5 --out fan-base
./mesh installed --reuse fan-base/run --set tail_length=1.81 --out fan-long
./mesh replay --backend mach fan-long/replay.py --check
```

See [the CFD check report](../CFD_CHECK.md) for the individual fan audits. The reported fan files lack boundary assignments and require further preparation before a solver run.
