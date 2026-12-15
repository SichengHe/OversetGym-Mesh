"""Render an offline concept page with traceable inputs and real reference CGNS snapshots."""
from base64 import b64encode
import gzip
import hashlib
import json
from pathlib import Path
from sources import JETFOIL_PATENT, JETFOIL_PROMPT, REFERENCES

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "media" / "samples"
RECIPES = SAMPLES / "recipes.js"


def relative(src):
    return src.relative_to(ROOT).as_posix()


def with_jetfoil(page):
    figure = (ROOT / "tools" / "jetfoil.html").read_text()
    figure = figure.replace("__PATENT__", relative(REFERENCES["jetfoil"][0]))
    prompt = json.dumps(f"“{JETFOIL_PROMPT}”").replace("</", "<\\/")
    figure = figure.replace("__PATENT_URL__", JETFOIL_PATENT)
    return page.replace("__JETFOIL__", figure).replace("__PROMPT__", prompt)


def render(data, src):
    # A classic script works from file://, where fetch() of local JSON can fail.
    # Both entry pages share one copy of the Python scripts and sampled grids.
    SAMPLES.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    RECIPES.write_text(f"const library={payload};\n")
    (ROOT / "index.html").write_text(with_jetfoil(src))
    if not (ROOT / "verified" / "mach").is_dir():
        return

    from quality_evidence import audit
    evidence = {}
    views = ROOT / "pyvista_views"
    # The XD² Lab clip remains the hashed input. Only the preview is rendered.
    movie = ROOT / "blender_views" / "gust.mp4"
    for key in ("cylinder", "overlap", "gust", "jetfoil"):
        folder = ROOT / "verified" / "mach" / key / "run"
        manifest = json.loads((folder / "manifest.json").read_text())
        ref = REFERENCES["cylinder" if key == "overlap" else key][0]
        if hashlib.sha256(ref.read_bytes()).hexdigest() != manifest["reference"]["sha256"]:
            raise ValueError(f"Stale reference for {key}")
        if hashlib.sha256((folder.parent / "replay.py").read_bytes()).hexdigest() != manifest["script_sha256"]:
            raise ValueError(f"Changed baseline for {key}")
        sample = manifest["snapshots"][0 if key in ("cylinder","overlap") else 1]
        stem = "jetfoil-78-block-preview" if key == "jetfoil" else key
        download = SAMPLES / f"{stem}-reference.cgns.gz"
        grid = (folder / sample["cgns"]).read_bytes()
        download.write_bytes(gzip.compress(grid, mtime=0))
        evidence[key] = dict(**audit(folder), phase=sample["phase"], file=relative(download), name=download.name)
        for field, ext in (("view", "html"), ("animation", "mp4")):
            asset = views / f"{key}.{ext}"
            if (field == "view" or key == "gust") and asset.is_file() and asset.stat().st_size:
                evidence[key][field] = asset.relative_to(ROOT).as_posix()
        src_key = "cylinder" if key == "overlap" else key
        stem = {"gust": "Tandem", "jetfoil": "JetFoil", "cylinder": "Cylinder"}[src_key]
        stills = {"py_render": views / (key+".png"),
                  "blender_render": ROOT / "blender_views" / (src_key+".png"),
                  "blend": ROOT / "blender_views" / (stem+".blend")}
        if all(path.is_file() for path in stills.values()):
            evidence[key].update({k: v.relative_to(ROOT).as_posix() for k,v in stills.items()})
        clip = movie.with_name(f"{key}.mp4")
        if key in ("gust", "jetfoil") and clip.is_file() and clip.stat().st_size:
            evidence[key]["blender_video"] = clip.relative_to(ROOT).as_posix()
        if key == "gust":
            interactive = movie.with_name("Tandem-3D.html")
            if interactive.is_file():
                evidence[key]["flight_view"] = interactive.relative_to(ROOT).as_posix()
            collar = ROOT / "media" / "airfoil-collar.mp4"
            if collar.is_file() and collar.stat().st_size:
                evidence[key]["collar_video"] = collar.relative_to(ROOT).as_posix()
        if key == "jetfoil":
            installed = ROOT / "examples" / "installed-preview" / "interactive.html"
            if installed.is_file() and installed.stat().st_size:
                evidence[key]["installed_view"] = installed.relative_to(ROOT).as_posix()
            film = ROOT / "media" / "jetfoil-cad-to-mesh.mp4"
            if film.is_file() and film.stat().st_size:
                evidence[key]["cad_video"] = film.relative_to(ROOT).as_posix()
    (ROOT/"oversetgym.html").write_text(assemble(src, evidence, movie))


def assemble(src, evidence, movie):
    """Reuse the same 04F panel and client logic on both offline entry pages."""
    extra = (ROOT/"tools"/"landing.html").read_text()
    release = src.split("<!--04F-->")[1].split("<!--/04F-->")[0]
    extra = extra.replace("__RELEASE04__", release)
    style, html, js = extra.split("<!--PART-->")
    page = src[:src.index("</style>")] + style + "</style>\n" + html
    page += src[src.index("<script"):]
    page = page.replace("MeshReplay · Moving grids, reproducible scripts", "OversetGym Mesh · From image, video or text to CFD meshes")
    page = page.replace("mode='numpy',flag=true", "mode='mach',flag=true")
    page = page.replace("function refresh(){", js + "\nfunction refresh(){")
    page = page.replace("meta=D.recipe.parameters", "meta=D.recipe.parameters;showSource()")
    page = page.replace("__VIDEO__", relative(movie)).replace("__IMAGE__", relative(REFERENCES["cylinder"][0]))
    page = with_jetfoil(page)
    page = page.replace("__EVIDENCE__", json.dumps(evidence,separators=(",",":")))
    return page


def standalone():
    """Bundle the tracked demo offline without rebuilding any MACH grid."""
    page = (ROOT / "oversetgym.html").read_text()

    def uri(path, mime):
        return f"data:{mime};base64," + b64encode((ROOT / path).read_bytes()).decode()

    # Keep the interactive demos, movie and reference grids. The much larger
    # optional Blender and PyVista scenes remain in the full checkout only.
    prefix, body = page.split("const bench=", 1)
    line, suffix = body.split("\n", 1)
    samples = json.loads(line)
    for q in samples.values():
        q["file"] = uri(q["file"], "application/gzip")
        for field in ("view", "animation", "py_render", "blender_render", "blend",
                      "blender_video", "flight_view", "collar_video", "cad_video", "installed_view"):
            q.pop(field, None)
    page = prefix + "const bench=" + json.dumps(samples, separators=(",", ":")) + "\n" + suffix
    for asset, mime in (("blender_views/gust.mp4", "video/mp4"), ("references/cylinder.svg", "image/svg+xml"),
                        ("references/jetfoil-patent.png", "image/png")):
        page = page.replace(f'src="{asset}"', f'src="{uri(asset, mime)}"')
    for link in ("examples/installed/README.md", "media/jetfoil-cad-to-mesh.mp4", "references/gust.mp4"):
        page = page.replace(f'href="{link}"', f'href="https://github.com/SichengHe/OversetGym-Mesh/blob/main/{link}"')

    # Reuse one Blob URL for the 04F iframe and its open-in-new-tab link.
    fan = (ROOT / "examples" / "installed" / "interactive.html").read_text()
    embedded = json.dumps(fan).replace("</", "<\\/")
    script = RECIPES.read_text() + (
        "document.getElementById('full04').href=URL.createObjectURL("
        f"new Blob([{embedded}],{{type:'text/html;charset=utf-8'}}));\n")
    page = page.replace(f'<script src="{relative(RECIPES)}"></script>', f"<script>{script}</script>")
    output = ROOT / "verified" / "oversetgym-standalone.html"
    output.parent.mkdir(exist_ok=True)
    output.write_text(page)
    print(output)


if __name__ == "__main__":
    standalone()
