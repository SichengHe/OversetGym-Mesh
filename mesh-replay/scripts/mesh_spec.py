"""Read a versioned JSON recipe, generate a mesh, or check the mapping on disk."""
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import mesh

PREVIEWS = {"jetfoil_preview": "jetfoil", "installed_preview": "installed"}
EXPORT_NAMES = {v: k for k, v in PREVIEWS.items()}
EXAMPLES = mesh.HERE.parents[1] / "examples"
DEMOS = tuple(name for name in ("ground_cylinder", "sliding_block")
              if (EXAMPLES / name / "replay.py").is_file())
FAN = "jetfoil_04f"
BACKENDS = {
    "cylinder": ["mach", "pyhyp", "numpy"], "gust": ["mach", "pyhyp", "numpy"],
    "surface": ["mach", "pyhyp"], FAN: ["mach"],
    "jetfoil_preview": ["mach", "pyhyp", "numpy"], "installed_preview": ["mach"],
    **{case: ["numpy"] for case in DEMOS},
}
TYPES = {"integer": int, "boolean": bool, "number": float, "string": str, "object": dict}
SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
STRING = {"type": "string", "minLength": 1}


def demo(case):
    # Only allow the shipped flight demo scripts. A recipe cannot select executable code.
    if case not in DEMOS:
        raise ValueError("Unknown demo")
    path = EXAMPLES / case / "replay.py"
    source = path.read_text()
    node = ast.parse(source).body[1]
    if not isinstance(node, ast.Assign) or node.targets[0].id != "SETTINGS":
        raise ValueError(f"Missing SETTINGS in {path}")
    return ast.literal_eval(node.value), source.splitlines(keepends=True), node


def defaults(case):
    if case in DEMOS:
        return {k: v for k, v in demo(case)[0].items() if k not in ("case", "backend")}
    if case == FAN:
        return {"overset": True, "frames": 1}
    return mesh.template(PREVIEWS.get(case, case))[0]


def fields(properties, required=()):
    return dict(type="object", properties=properties, required=list(required), additionalProperties=False)


def parameter(case, name, value):
    if isinstance(value, dict):
        return fields({k: parameter(case, k, v) for k, v in value.items()}, value)
    rule = dict(type=next(k for k, t in TYPES.items() if t is type(value)), default=value)
    if case == FAN or (name == "overset" and case != "cylinder"):
        rule["const"] = value
    elif name == "phase":
        rule.update(minimum=0, maximum=1, description="Cycle fraction for a single snapshot.")
    elif name == "equations":
        rule["enum"] = ["euler", "rans"]
    elif name == "tip_bulge":
        rule.update(minimum=0, maximum=0.30, description="Fraction of local section thickness.")
    elif name == "tip_gap":
        rule.update(exclusiveMinimum=0.01, exclusiveMaximum=0.05)
    elif name in ("rotor_stagger_deg", "ogv_stagger_deg"):
        rule.update(exclusiveMinimum=-90, exclusiveMaximum=90)
    elif name == "layers":
        rule.update(minimum=3, description="Requested radial or vertical grid points, including endpoints.")
    elif type(value) is int:
        rule["minimum"] = 1
    elif name in ("radius", "height", "outer_radius", "chord", "spacing", "half_span",
                  "speed", "gust_length", "distance", "cap_height", "vertical_spacing", "wall_spacing"):
        rule["exclusiveMinimum"] = 0
    elif name == "first_spacing" and case == "surface":
        rule["exclusiveMinimum"] = 0
    elif name in ("target_yplus", "nu", "u_tau", "first_spacing", "arc_length", "rotor_pitch_ratio"):
        rule["minimum"] = 0
    return rule


def case_schema(case):
    props = {"$schema": STRING, "version": {"type": "integer", "const": 1},
             "case": {"type": "string", "const": case},
             "backend": {"type": "string", "enum": BACKENDS[case]},
             "parameters": fields({k: parameter(case, k, v) for k, v in defaults(case).items()})}
    required = ["version", "case", "backend", "parameters"]
    if case == "surface":
        props.update(input=STRING, input_sha256=SHA)
        required.append("input")
    if case not in DEMOS and case != FAN:
        props["reference"] = fields({"kind": {"type": "string", "enum": ["image", "text", "video"]},
                                     "sha256": SHA, "observed": STRING, "assumed": STRING},
                                    ("kind", "sha256", "observed", "assumed"))
    return fields(props, required)


def schema():
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "OversetGym Mesh recipe v1",
            "description": "SI units, angles in degrees. See recipes/README.md for case-specific units.",
            "oneOf": [case_schema(case) for case in BACKENDS]}


def validate(value, rule, path="mesh"):
    """Apply only the keywords used above, without adding dependencies to MACH."""
    kind = TYPES[rule["type"]]
    if kind is float and type(value) in (int, float):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(f"{path} must be finite")
    if type(value) is not kind:
        raise ValueError(f"{path} must be a {rule['type']}")
    if kind is dict:
        props = rule["properties"]
        unknown = value.keys() - props.keys()
        missing = set(rule["required"]) - value.keys()
        if unknown or missing:
            raise ValueError(f"{path}: unknown {sorted(unknown)}, missing {sorted(missing)}")
        return {key: validate(val, props[key], f"{path}.{key}") for key, val in value.items()}
    if "const" in rule and value != rule["const"]:
        raise ValueError(f"{path} must be {rule['const']!r}")
    if "enum" in rule and value not in rule["enum"]:
        raise ValueError(f"{path} must be one of {rule['enum']}")
    if kind is str:
        if len(value) < rule.get("minLength", 0) or ("pattern" in rule and not re.fullmatch(rule["pattern"], value)):
            raise ValueError(f"Invalid {path}")
    if kind in (float, int):
        if (value < rule.get("minimum", -math.inf) or value > rule.get("maximum", math.inf)
                or value <= rule.get("exclusiveMinimum", -math.inf)
                or value >= rule.get("exclusiveMaximum", math.inf)):
            raise ValueError(f"{path} out of range: {value}")
    return value


def unique(pairs):
    result = {}
    for key, val in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = val
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def resolved(settings, surface=None, reference=None):
    p = settings.copy()
    case = p.pop("case")
    case = EXPORT_NAMES.get(case, case)
    spec = dict(version=1, case=case, backend=p.pop("backend"), parameters=p)
    if surface:
        spec.update(input="surface.xyz", input_sha256=hashlib.sha256(surface.read_bytes()).hexdigest())
    if reference:
        spec["reference"] = reference
    return validate(spec, case_schema(case))


def prepare(path):
    data = read(path)
    case = data.get("case") if isinstance(data, dict) else None
    if not isinstance(case, str) or case not in BACKENDS:
        raise ValueError(f"Choose case from {', '.join(BACKENDS)}")
    data = validate(data, case_schema(case))
    params = {**defaults(case), **data["parameters"]}
    backend = data["backend"]
    ref = data.get("reference")
    surface = None
    if case == FAN:
        from jetfoil_04f import specification
        return specification(), None, None
    if case == "surface":
        surface = path.parent / data["input"]
        if not surface.is_file():
            raise ValueError(f"Missing Plot3D surface {surface}")
    if case in DEMOS:
        settings, lines, node = demo(case)
        if params != defaults(case):
            settings.update(params)
            lines[node.lineno-1:node.end_lineno] = [f"SETTINGS = {settings!r}\n"]
        text = "".join(lines)
    else:
        changes = [f"{k}={v!r}" for k, v in params.items()]
        settings, text = mesh.render(PREVIEWS.get(case, case), backend, changes, ref)
    spec = resolved(settings, surface, ref)
    if "input_sha256" in data and data["input_sha256"] != spec["input_sha256"]:
        raise ValueError("Surface hash changed. Confirm the new geometry before updating input_sha256.")
    return spec, text, surface


def verify(out):
    """Bind the resolved input to the exact script, then check its stored grids."""
    spec, text, _ = prepare(out / "mesh.json")
    script = out / "replay.py"
    case = spec["case"]
    expected = dict(case=PREVIEWS.get(case, case), backend=spec["backend"], **spec["parameters"])
    saved = read(out / "run/manifest.json")
    if saved.get("settings") != expected:
        raise ValueError("mesh.json and manifest settings disagree")
    if case == FAN:
        from jetfoil_04f import check
        if script.read_bytes() != (mesh.HERE / "jetfoil_replay.py").read_bytes():
            raise ValueError("The saved 04F replay script has changed")
        check(out / "run")
        print("PASS  Verified original 04F records, mesh and both blade rows")
    else:
        if script.read_bytes() != text.encode():
            raise ValueError("mesh.json and replay.py disagree with the current templates")
        subprocess.run([sys.executable, script, "--check"], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    commands = ap.add_subparsers(dest="action", required=True)
    commands.add_parser("schema", help="print the recipe JSON Schema")
    check = commands.add_parser("verify", help="check a generated case and its mesh")
    check.add_argument("folder", type=Path)
    build = commands.add_parser("build", help="build one JSON recipe into a new directory")
    build.add_argument("recipe", type=Path)
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--release", type=Path, help="original 04F archive or extracted folder")
    mode = build.add_mutually_exclusive_group()
    mode.add_argument("--script-only", action="store_true")
    mode.add_argument("--check", action="store_true", help="also verify the resulting files by replay")
    args = ap.parse_args()
    try:
        if args.action == "schema":
            print(json.dumps(schema(), indent=2))
            return
        if args.action == "verify":
            verify(args.folder.absolute())
            return
        out = args.out.absolute()
        if out.exists() or out.is_symlink():
            ap.error(f"{out} already exists. Choose a fresh folder or use ./mesh verify DIR")
        spec, text, surface = prepare(args.recipe)
        if spec["case"] == FAN:
            if args.script_only:
                ap.error("04F imports a pinned grid. Use ./mesh build-04f for the source construction plan.")
            from jetfoil_04f import main as install
            install(["--out", str(out)] + (["--release", str(args.release)] if args.release else []))
        else:
            if args.release:
                ap.error("--release applies only to jetfoil_04f")
            mesh.save(out, text, spec, surface, args.script_only)
        if args.check:
            verify(out)
    except (OSError, ImportError, ValueError, OverflowError, subprocess.CalledProcessError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
