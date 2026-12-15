# Mesh and media downloads

The [project ZIP](https://github.com/SichengHe/OversetGym-Mesh/archive/refs/heads/main.zip) contains the code, recipes, compact previews and interactive 04F viewer. The [assets-v1 release](https://github.com/SichengHe/OversetGym-Mesh/releases/tag/assets-v1) holds the large files. Browser downloads are public.

The [interactive pressure coefficient viewer](https://xd2lab.github.io/oversetgym/#solution) loads 3.34 MB of wall data for step 489. Playback loads another 3.94 MB for steps 490–504 and loops through all 16 samples automatically. Browsers that request reduced motion or data saving start paused. Press **Play** or move the slider to load the sequence. The [mesh view](https://xd2lab.github.io/oversetgym/#jetfoil) skips both downloads. The offline viewer and grid ZIP contain geometry only.

## Get a grid without installing a solver

Choose a [mesh on the project page](README.md#download-a-mesh) or open `oversetgym.html` in the unzipped project and select a grid download. The browser can download a single file without the GitHub CLI. Keep the extracted project folders together. On machines with GitHub CLI, run the following from the project root.

```sh
./mesh fetch --list
./mesh fetch media/samples/gust-reference.cgns.gz
./mesh fetch --check media/samples/gust-reference.cgns.gz
gunzip -c media/samples/gust-reference.cgns.gz > gust.cgns
```

Run `gh auth login --hostname github.com` first if needed. The downloader uses Python's standard library and GitHub CLI. It verifies the release file size and SHA-256 against [assets.json](assets.json) before installing each file. Matching files are reused. Move a conflicting file aside before retrying. If using the browser, save a file to the path listed in the manifest to verify it with `./mesh fetch --check PATH`.

| Group | Size | Command | Use |
| --- | ---: | --- | --- |
| Meshes | 14.23 MB | `./mesh fetch meshes` | Four compressed CGNS samples and two Plot3D baselines |
| 04F | 208.44 MB | `./mesh fetch jetfoil` | Original 19.6-million-cell grid, mesh report and explicit cuts |
| Viewers | 24.65 MB | `./mesh fetch viewers` | Blender, PyVista and archived interactive HTML files, plus the portable 04F ZIP |
| Media | 57.55 MB | `./mesh fetch media` | Full-size videos, stills and animations |
| Blender | 14.49 MB | `./mesh fetch blender` | Editable Blender scenes |
| Paper | 8.28 MB | `./mesh fetch paper` | Wing coordinates and probes from the stencil experiment |

For an offline workstation, `./mesh fetch all` restores all 48 files (327.6 MB before extraction). Select **Use fetched files** in the local viewer. For the website's smaller reference downloads, `./mesh fetch meshes` is sufficient. Choose `./mesh fetch --list viewers` or another group to see individual paths without downloading anything.

The project ZIP excludes Git history. To work with Git and limit the initial transfer, use `git clone --depth 1 https://github.com/SichengHe/OversetGym-Mesh.git`. A full clone also downloads older revisions with the original media.

## JetFoil 04F

[Download JetFoil-04F-LT_nac.zip](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/JetFoil-04F-LT_nac.zip) or run the commands below. Allow about 800 MB for the ZIP and extracted files together.

```sh
./mesh fetch jetfoil
unzip downloads/JetFoil-04F-LT_nac.zip -d downloads
./mesh check-cfd downloads/LT_nac
```

The last step requires the [MACH environment](MACH.md). Keep the CGNS, report, `explicit.json` and six cut surfaces together. The grid is from Dewang Sahay's 15 December 2026 JetFoil test case. This subset supports the static mesh audit. The [full release workflow](examples/installed/README.md#install-or-verify) additionally needs the original archive for the recorded donor checks. The mesh ZIP excludes the simulation logs, CAD and third-party source scripts.

## Reproduce the paper

Run `./mesh fetch paper` at the repository root before following the [experiment instructions](paper/README.md). Alternatively, [download the pose array](https://github.com/SichengHe/OversetGym-Mesh/releases/download/assets-v1/paper--analysis--wings.npz) and save it as `paper/analysis/wings.npz`. The paper PDF and the smaller analysis files are already in the project ZIP.
