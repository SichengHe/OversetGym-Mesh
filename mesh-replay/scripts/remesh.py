# Cache only reference volumes from pyHyp. Rebuild the assembly and all audits.
_reuse = None


def add_reuse_options(ap):
    ap.add_argument("--reuse", type=Path, metavar="RUN", help="Read matching pyHyp templates from a previous run")
    ap.add_argument("--remesh", action="append", default=[], metavar="LABEL",
                    help="Force a pyHyp family to regenerate with --reuse (repeatable, e.g. tail)")


def _march_environment():
    import inspect
    import cgnsutilities
    import pyhyp

    def package(module):
        root = Path(module.__file__).parent
        files = {f.name: sha(f) for f in root.iterdir() if f.suffix in (".py", ".so", ".dylib", ".pyd")}
        return dict(version=module.__version__, files=files)

    return dict(revision=1, marcher=hashlib.sha256(inspect.getsource(_march_uncached).encode()).hexdigest(),
                python=platform.python_version(), numpy=np.__version__, system=platform.system(),
                machine=platform.machine(), pyhyp=package(pyhyp), cgnsutilities=package(cgnsutilities),
                petsc_options=hashlib.sha256(os.environ.get("PETSC_OPTIONS", "").encode()).hexdigest())


def _verified_template(root, key, record):
    import re
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid pyHyp template fingerprint")
    path = root / "march_cache" / (key + ".npz")
    if not path.is_file() or sha(path) != record["sha256"]:
        raise ValueError(f"Missing or changed pyHyp template for {record['label']}")
    return path


def prepare_reuse(args, work):
    global _reuse
    _reuse = None
    if args.check and args.reuse:
        raise ValueError("--check regenerates independently. Use --reuse only for a new run.")
    if args.remesh and not args.reuse:
        raise ValueError("--remesh requires --reuse RUN")
    source = args.out if args.check else args.reuse
    previous = {}
    if source:
        source = source.resolve()
        if work.resolve().is_relative_to(source):
            raise ValueError("Choose a separate output directory outside the previous run")
        previous = json.loads((source / "manifest.json").read_text())
        if (previous.get("settings", {}).get("case") != "installed"
                or not previous.get("march_cache") or not previous.get("reference_sha256")):
            raise ValueError("Expected an installed run with a pyHyp cache and reference block fingerprints")
        if args.check:
            # Validate the stored files but never feed them into a verification run.
            for key, record in previous["march_cache"].items():
                _verified_template(source, key, record)
            previous = {}
    cache = work / "march_cache"
    cache.mkdir()
    _reuse = dict(cache=cache, source=source, previous=previous, force=set(args.remesh),
                  environment=_march_environment(), records={}, reused=[], remeshed=[])


def march(patches, p, directory, label, distance, edge=None, **overrides):
    state = _reuse
    if state is None:  # Standalone calls to build() outside the replay CLI.
        return _march_uncached(patches, p, directory, label, distance, edge, **overrides)
    # Only settings read by _march_uncached affect this operation. In particular,
    # copies, stagger, physical scaling and motion are applied after pyHyp.
    request = dict(environment=state["environment"], label=label, distance=distance, edge=edge,
                   settings={k: p.get(k) for k in ("case", "backend", "layers", "overset", "first_spacing")},
                   overrides=overrides, patches=[(a.shape, a.dtype.str, hashlib.sha256(a.tobytes()).hexdigest())
                                                 for a in patches])
    key = hashlib.sha256(json.dumps(request, sort_keys=True, allow_nan=False).encode()).hexdigest()
    path = state["cache"] / (key + ".npz")
    record = state["previous"].get("march_cache", {}).get(key)
    if record and label not in state["force"]:
        import shutil
        source = _verified_template(state["source"], key, record)
        shutil.copyfile(source, path)
        with np.load(path, allow_pickle=False) as saved:
            if saved["request"].item() != key or len(saved.files) != len(patches)+1:
                raise ValueError(f"Mismatched pyHyp template for {label}")
            grids = [saved[f"arr_{i}"] for i in range(len(patches))]
        state["reused"].append(label)
    else:
        grids = _march_uncached(patches, p, directory, label, distance, edge, **overrides)
        np.savez_compressed(path, *grids, request=key)
        state["remeshed"].append(label)
    layers = overrides.get("N", p["layers"])
    if len(grids) != len(patches) or any(
            x.shape != a.shape[:2]+(layers, 3) or x.dtype != np.float64 or not np.isfinite(x).all()
            for a, x in zip(patches, grids)):
        raise ValueError(f"Invalid pyHyp template dimensions or coordinates for {label}")
    state["records"][key] = dict(label=label, sha256=sha(path))
    return grids


def finish_reuse(info, blocks, work):
    global _reuse
    state, _reuse = _reuse, None
    if state is None:
        return
    unknown = state["force"].difference(state["remeshed"])
    if unknown:
        raise ValueError("Unknown --remesh label(s): " + ", ".join(sorted(unknown)))
    info["march_cache"] = state["records"]
    current = {name: coordinate_digest([(name, x)]) for name, _, x in blocks}
    info["reference_sha256"] = current
    if not state["previous"]:
        return
    # History belongs outside the reproducible manifest. New runs stand alone.
    old = state["previous"]["reference_sha256"]
    shared = old.keys() & current.keys()
    changed = sorted(n for n in shared if old[n] != current[n])
    report = dict(reused=state["reused"], remeshed=state["remeshed"],
                  unchanged_blocks=sorted(shared.difference(changed)), changed_blocks=changed,
                  added_blocks=sorted(current.keys()-old.keys()), removed_blocks=sorted(old.keys()-current.keys()))
    (work / "reuse.json").write_text(json.dumps(report, indent=2) + "\n")
    print(len(report["reused"]), "pyHyp calls reused |", len(report["remeshed"]), "remeshed |",
          len(report["unchanged_blocks"]), "reference blocks bitwise unchanged. See reuse.json.")
