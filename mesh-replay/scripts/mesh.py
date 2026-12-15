"""Write a portable script and execute it once. This generator uses only stdlib."""
import argparse
import ast
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = ("cylinder", "gust", "jetfoil", "installed", "surface")


def template(case):
    if case not in CASES:
        raise ValueError(f"Unknown case {case!r}")
    header, body = (HERE / "cases" / (case + ".py")).read_text().split("# ---", 1)
    return ast.literal_eval(header.strip()), body


def recipe(case, backend="numpy", changes=(), reference=None):
    return render(case, backend, changes, reference)[1]


def render(case, backend, changes, reference):
    if case == "installed" and backend != "mach":
        raise ValueError("The installed fan uses pyHyp and cgnsutilities. Select --backend mach.")
    defaults, body = template(case)
    settings = {"case": case, "backend": backend, **defaults}
    for item in changes:
        key, sep, val = item.partition("=")
        if not sep or key not in settings or key in ("backend", "case"):
            raise ValueError(f"Unknown setting {item!r}. Choose from {list(settings)[2:]}")
        value = val if val in ("euler", "rans") else ast.literal_eval(val)
        kind = type(settings[key])
        if type(value) is not kind and not (kind is float and type(value) is int):
            raise ValueError(f"{key} expects {kind.__name__}")
        settings[key] = kind(value)
    top = ('"""Edit SETTINGS and run python replay.py. Verify with python replay.py --check."""\n'
           'SETTINGS = {\n' + "".join(f'    "{k}": {v!r},\n' for k, v in settings.items()) + '}\n')
    core = (HERE / "runtime.py").read_text()
    if case in ("gust", "installed", "surface"):
        body += "\n\n" + (HERE / "shell.py").read_text()
    if case in ("gust", "installed"):
        body += "\n\n" + (HERE / "yplus.py").read_text()
        if case == "gust":
            body += "\n\n" + (HERE / "wing_tip.py").read_text()
        body += "\n\n" + (HERE / "section_caps.py").read_text()
        if backend != "numpy":
            body += "\n\n" + (HERE / "wing_bc.py").read_text()
    if backend == "mach":
        core = core.replace("# MACH HELPERS", (HERE / "mach.py").read_text())
        if case == "cylinder":
            body += "\n\n" + (HERE / "euler.py").read_text()
        if case == "installed":
            core = core.replace("def march(", "def _march_uncached(")
            body += "\n\n" + (HERE / "remesh.py").read_text()
            body += "\n\n" + (HERE / "installed_quality.py").read_text()
            body += "\n\n" + (HERE / "installed_audit.py").read_text()
    head, tail = core.split("# CASE FUNCTIONS")
    if reference:
        top += f"REFERENCE = {reference!r}\n"
        tail = tail.replace("info = dict(mesh_replay=", "info = dict(reference=REFERENCE, mesh_replay=", 1)
    return settings, top + head + body + tail


def reference_note(path, observed, assumptions):
    """Only record the evidence. The skill interprets it before calling this CLI."""
    types = {"image": ".png .jpg .jpeg .webp .heic .svg .tif .tiff",
             "video": ".mov .mp4 .m4v .webm .avi .mkv",
             "text": ".txt .md"}
    kind = next((k for k, exts in types.items() if path.suffix.lower() in exts.split()), None)
    if not kind or not path.is_file() or not path.stat().st_size:
        raise ValueError("Expected an existing, nonempty image, video or text reference")
    if not observed.strip() or not assumptions.strip():
        raise ValueError("Pair --reference with --observed and --assume to explain how parameters were chosen")
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            digest.update(chunk)
    return dict(kind=kind, sha256=digest.hexdigest(), observed=observed, assumed=assumptions)


def save(out, text, spec, surface=None, script_only=False, extra=()):
    """The CLI and JSON routes write exactly the same portable case."""
    import json
    if out.exists() or out.is_symlink():
        raise ValueError(f"{out} exists. Choose a new --out folder.")
    out.mkdir(parents=True)
    if surface:
        shutil.copyfile(surface, out / "surface.xyz")
    (out / "mesh.json").write_text(json.dumps(spec, indent=2, allow_nan=False) + "\n")
    script = out / "replay.py"
    script.write_text(text)
    print(f"Script saved at {script}", flush=True)
    if script_only:
        return
    code = subprocess.call([sys.executable, str(script), *extra], cwd=out)
    if not (out / "run" / "manifest.json").is_file():
        if spec["backend"] == "mach":
            print("MACH needs compiled dependencies. In the same folder with Docker, run "
                  "'./mesh image replay <case>/replay.py' with the saved script. "
                  "For a separate preview use --backend numpy on a built-in case.", file=sys.stderr)
        sys.exit("Mesh run failed. See the log above and inspect " + str(script))
    if code:
        sys.exit(code)


def main():
    from mesh_spec import resolved
    ap = argparse.ArgumentParser(description=__doc__,
                                 epilog="Use ./mesh build FILE.json --out DIR for a recipe, ./mesh verify DIR to check it, "
                                        "or ./mesh schema to print the parameter format. See ./mesh fetch --list for downloads. JetFoil and installed use 04F by default. Run './mesh jetfoil --help' for release import, "
                                        "'./mesh build-04f --help' for the build plan, or place '--preview' immediately "
                                        "after the case for the archived geometry. Run './mesh check-cfd RUN' to audit a grid.")
    ap.add_argument("case", choices=CASES)
    ap.add_argument("--reference", type=Path, help="optional source image, clip or text for the record")
    ap.add_argument("--observed", default="", help="what is known from the reference")
    ap.add_argument("--assume", default="", help="parameters prescribed or inferred by the modeller")
    ap.add_argument("--input", type=Path, help="formatted multiblock Plot3D surface, nk=1")
    ap.add_argument("--out", type=Path, help="new folder, default ./<case>")
    ap.add_argument("--backend", choices=("mach", "numpy", "pyhyp"), default="mach",
                    help="MACH-Aero (default), NumPy preview, or pyHyp with analytic motion")
    ap.add_argument("--equations", choices=("euler", "rans"), help="gust wall treatment")
    ap.add_argument("--first-spacing", type=float, help="gust nominal first spacing in metres, alternative to y+ sizing")
    ap.add_argument("--reuse", type=Path, help="installed pyHyp cache from a previous run")
    ap.add_argument("--remesh", action="append", default=[], help="force a new march for this installed patch")
    ap.add_argument("--y-plus", type=float, help="design y+ for installed or gust RANS")
    ap.add_argument("--nu", type=float, help="wall kinematic viscosity in m^2/s")
    ap.add_argument("--u-tau", type=float, help="design friction velocity in m/s")
    ap.add_argument("--overset", choices=("on", "off"), help="cylinder only")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--frames", type=int, default=1, help="equally spaced snapshots on [0,1] if >1")
    ap.add_argument("--script-only", action="store_true")
    args = ap.parse_args()
    backend = args.backend
    extra = []
    if args.reuse or args.remesh:
        if args.case != "installed" or args.script_only or not args.reuse:
            ap.error("Use installed --reuse RUN [--remesh LABEL] with mesh generation enabled")
        extra = ["--reuse", str(args.reuse.resolve())]
        for label in args.remesh:
            extra += ["--remesh", label]
    for name, value in (("target_yplus",args.y_plus),("nu",args.nu),("u_tau",args.u_tau)):
        if value is not None:
            if args.case not in ("gust", "installed") or not 0. < value < float("inf"):
                ap.error(f"{name} needs a positive finite value for installed or gust RANS")
            args.set.append(f"{name}={value}")
    if args.case == "surface":
        if backend == "numpy" or not args.input or not args.input.is_file():
            ap.error("surface requires --input file.xyz and the mach or pyhyp backend")
    elif args.input:
        ap.error("--input is for surface only")
    if args.equations or args.first_spacing is not None:
        if args.case != "gust":
            ap.error("--equations and --first-spacing apply to gust only")
        if args.equations:
            args.set.append("equations=" + args.equations)
        if args.first_spacing is not None:
            args.set.append(f"first_spacing={args.first_spacing}")
    if args.overset:
        if args.case != "cylinder":
            ap.error("--overset applies to cylinder only")
        args.set.append("overset=" + str(args.overset == "on"))
    if args.frames < 1:
        ap.error("frames must be positive")
    if args.frames > 1:
        args.set.append(f"frames={args.frames}")
    try:
        ref = None
        if args.reference:
            ref = reference_note(args.reference, args.observed, args.assume)
        elif args.observed or args.assume:
            ap.error("--observed and --assume require --reference")
        settings, text = render(args.case, backend, args.set, ref)
        spec = resolved(settings, args.input, ref)
        save((args.out or Path(args.case)).absolute(), text, spec, args.input, args.script_only, extra)
    except (ValueError, SyntaxError, OSError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
