"""Install and independently check Dewang Sahay's JetFoil 04F LT_nac release.

Only data from the pinned 2026-12-15 archive are imported. No downloaded program
is run. For the separate, opt-in MACH construction use 'mesh build-04f'.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZipFile, BadZipFile

import numpy as np
from jetfoil_build import CGNS, CUTS, grid_files, check_gate
from jetfoil_omesh import verify_rows
from runtime import quality_metrics, coordinate_digest

CASE = "jetfoil_04f"
RELEASE = "JetFoil_patent_release_2026-12-15"
ARCHIVE_SHA = "c9e4de3c8c195306f6882f316fe45868b84c39b6609fd6c7efcb0cadcb26efb5"
GRID_SHA = "89d86cafcc26e8b30306ea7ab6ced9948670b1cecbede27fffe00444f199f2d1"
# SHA-256 of the sorted relative-name -> SHA-256 map, including solver evidence.
FILES_SHA = "3f314c5c051280f2469eef4848cd4dd935dd0562f876a5c6af4691e0dfea30d6"
ROOT = Path(__file__).resolve().parents[2]
MESH = Path('mesh/LT_nac')
GATES = Path('overset_gate')
SWEEPS = (("fine", range(17), .5), ("rev", range(1,24), 15))


def inputs():
    yield from (CGNS, 'explicit.json', 'mesh_report.json', 'sponge_LT_nac.json',
                'fwh_permeable.json', 'fwh_permeable.xyz', 'mics_arcs_LT_nac.json',
                'mics_ring_LT_nac.json')
    for cut in CUTS:
        yield f'explicit_{cut}.xyz'
    yield 'overset_gate/overset_all_nw0.002_summary.json'
    for suffix in ('.log','_analysis.log'):
        yield f'overset_gate/logs/overset_all_nw0.002{suffix}'
    for tag,steps,angle in SWEEPS:
        yield f'overset_gate/logs/gate_OVERALL_04F_LT_nac_{tag}_a00_d{angle}_nw0.002_prio.txt'
        for k in steps:
            prefix = f'overset_gate/positions/{tag}_n{k:02d}'
            yield prefix+'/overset.log'
            if k:
                yield prefix+'/rotate.log'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024**2),b''):
            h.update(chunk)
    return h.hexdigest()


def verify_inputs(run):
    hashes = {}
    for name in inputs():
        p = run/name
        if not p.is_file() or p.resolve() != run.resolve()/name:
            raise ValueError(f"Missing or linked 04F input: {name}")
        hashes[name] = digest(p)
    if hashes[CGNS] != GRID_SHA:
        raise ValueError("CGNS differs from the original LT_nac. Recorded donor evidence is inapplicable.")
    if hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()!=FILES_SHA:
        raise ValueError("Changed LT_nac sidecar or gate record. Reinstall the original release.")
    return hashes


def unpack(release, dest):
    """Copy a fixed allowlist into a temporary folder. Never unpack programs."""
    if release.is_file():
        if digest(release) != ARCHIVE_SHA:
            raise ValueError(f"Unexpected archive. Use the original {RELEASE}.zip or its extracted root.")
        with ZipFile(release) as z:
            for name in inputs():
                target = dest/name
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(f'{RELEASE}/{MESH}/{name}') as src, target.open('xb') as out:
                    shutil.copyfileobj(src,out,1024**2)
    else:
        source = release/MESH if (release/MESH).is_dir() else release
        verify_inputs(source)
        for name in inputs():
            (dest/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/name,dest/name)


def last_pass(log):
    counts = re.findall(r"Total number of orphans:\s*(\d+)", log)
    if not counts or int(counts[-1]) != 0 or "'nearWallDist': 0.002," not in log:
        raise ValueError("Missing or failing final orphan count at nearWallDist=0.002 m")


def recorded_gates(run):
    gate = run/GATES
    check_gate(gate)
    frozen = json.loads((gate/'overset_all_nw0.002_summary.json').read_text())
    if frozen['orphans_total'] != 0 or frozen['orphans_by_zone']:
        raise ValueError("Frozen overset gate failed")
    last_pass((gate/'logs/overset_all_nw0.002.log').read_text())
    angles = []
    for tag,steps,step in SWEEPS:
        report = (gate/f'logs/gate_OVERALL_04F_LT_nac_{tag}_a00_d{step}_nw0.002_prio.txt').read_text()
        rows = re.findall(r"^\s*(\d+)\s+([\d.]+)\s+(\d+)\s+\d+\s+s\s*$",report,re.M)
        if len(rows) != len(steps):
            raise ValueError(f"Missing positions in {tag} report")
        for k, (index,angle,orphans) in zip(steps,rows):
            frame = gate/f'positions/{tag}_n{k:02d}'
            last_pass((frame/'overset.log').read_text())
            if (int(index),float(angle),int(orphans)) != (k,(-k*step)%360,0):
                raise ValueError(f"Inconsistent gate at {frame.name}")
            angles.append(float(angle))
    return dict(source="supplied ADflow logs, not a local solver run", near_wall_dist_m=.002,
                frozen_orphans=0, positions=len(angles), max_final_orphans=0, angles_deg=angles)


def _face(x, bounds):
    """Inclusive structured face, in the direction of the supplied PointRange."""
    part = x[tuple(slice(min(a,b)-1,max(a,b)) for a,b in bounds)]
    return np.flip(part,axis=tuple(i for i,(a,b) in enumerate(bounds) if a>b))


def interfaces(blocks):
    """Verify every transform, reciprocal patch and corresponding interface node."""
    links = Counter()
    for name,b in blocks.items():
        for c in b.B2Bs:
            src, dst, tr = c.ptRange,c.donorRange,c.transform
            axes = np.abs(tr)-1
            if c.donorName not in blocks or sorted(axes)!=[0,1,2]:
                raise ValueError(f"Unknown donor or invalid transform in {name}")
            if not np.array_equal(dst[axes,1]-dst[axes,0],np.sign(tr)*(src[:,1]-src[:,0])):
                raise ValueError(f"Inconsistent donor orientation in {name}")
            links[(name,c.donorName,tuple(src.min(axis=1)),tuple(src.max(axis=1)),
                   tuple(dst.min(axis=1)),tuple(dst.max(axis=1)),tuple(tr))] += 1
    for (a,b,x,y,u,v,t), n in links.items():
        inv = [0]*3
        for i,j in enumerate(t):
            inv[abs(j)-1] = (i+1)*int(np.sign(j))
        if n!=1 or links[(b,a,u,v,x,y,tuple(inv))]!=1:
            raise ValueError(f"Missing reciprocal connection {a} -> {b}")
    worst = 0.
    for name,b in blocks.items():
        for c in b.B2Bs:
            x = _face(b.coords,c.ptRange)
            y = _face(blocks[c.donorName].coords,c.donorRange).transpose(*list(abs(c.transform)-1),3)
            if x.shape!=y.shape or not np.allclose(x,y,rtol=0,atol=1.e-9):
                raise ValueError(f"Nonmatching grid interface {name} -> {c.donorName}")
            worst = max(worst,float(np.max(abs(x-y))))
    return worst


def read_04f_grid(path):
    """CGNS can retain HDF5 as the process default after a previous write."""
    import ctypes as ct
    from cgnsutilities import libcgns_utils
    from cgnsutilities.cgnsutilities import readGrid
    lib = ct.CDLL(libcgns_utils.__file__)
    kind = ct.c_int()
    if lib.cg_is_cgns(os.fsencode(path),ct.byref(kind)) or lib.cg_set_file_type(kind):
        raise ValueError(f"Cannot detect CGNS encoding for {path}")
    try:
        return readGrid(str(path))
    finally:
        lib.cg_set_file_type(0)  # CG_FILE_NONE, restore automatic detection


def audit(run, *, original=True):
    """Static checks also work on a new build, without inheriting donor evidence."""
    from check_cfd import coverage
    grid_files(run)
    if original:
        verify_inputs(run)
    report = json.loads((run/'mesh_report.json').read_text())
    blocks = {b.name:b for b in read_04f_grid(run/CGNS).blocks}
    spec = {b['name']:b for b in report['blocks']}
    if len(blocks)!=257 or blocks.keys()!=spec.keys():
        raise ValueError("Grid zones differ from the 04F report")
    for name,b in blocks.items():
        if (list(b.dims)!=spec[name]['dims'] or len(b.bocos)!=spec[name]['bcs']
                or len(b.B2Bs)!=spec[name]['links']):
            raise ValueError(f"Unexpected dimensions or face counts at {name}")
    rotor = sorted(n for n in blocks if re.fullmatch(r'(R1_b\d\d|drum_R1)\.00001',n))
    if len(rotor)!=46 or rotor!=sorted(n for n,s in spec.items() if s['motion']!='static'):
        raise ValueError("Rotor and static blocks differ from LT_nac")
    faces = coverage(blocks.values())
    if not faces['bc_count'] or faces['uncovered_faces'] or faces['multiply_assigned_faces']:
        raise ValueError("Incomplete or multiply assigned boundary coverage")
    diff = interfaces(blocks)
    omesh = verify_rows(blocks)
    quality = {}
    with np.errstate(over='raise',invalid='raise',divide='raise'):
        for name,b in blocks.items():
            quality[name] = quality_metrics(b.coords,wall=name.startswith(('R1_b','S_b')))
    extrema = {}
    for key in ('min_scaled_jacobian','min_corner_determinant_m3','max_edge_aspect_ratio',
                'max_adjacent_spacing_ratio','first_cell_normal_min_m','first_cell_normal_max_m',
                'first_layer_min_m','first_layer_max_m','max_wall_angle_deg','max_layer_growth'):
        choose = min if 'min' in key else max
        value,zone = choose((q[key],n) for n,q in quality.items() if key in q)
        extrema[key] = value
        extrema[key+'_zone'] = zone
    cells = sum(int(np.prod(b.dims-1)) for b in blocks.values())
    nodes = sum(int(np.prod(b.dims)) for b in blocks.values())
    if (cells,nodes)!=(report['total_cells'],report['total_nodes']):
        raise ValueError("Cells or nodes differ from the build report")
    if extrema['min_scaled_jacobian']<=0 or extrema['min_corner_determinant_m3']<=0:
        raise ValueError("Nonpositive corner Jacobian")
    counts = Counter(bc.internalType for b in blocks.values() for bc in b.bocos)
    row = dict(case=CASE,file=CGNS,zones=len(blocks),cells=cells,nodes=nodes,
               **faces,bc_types=dict(counts),max_interface_error_m=diff,
               rotor_blocks=rotor,rotation_axis=[0,1,0],omega_rad_s=-1097.28,
               stationary_blocks=len(blocks)-len(rotor),blade_rows=omesh,
               wall_metrics_scope='blade and vane kMin only',**extrema,
               cgns_sha256=GRID_SHA if original else digest(run/CGNS),
               cgns_coordinates_sha256=coordinate_digest((n,b.coords) for n,b in blocks.items()),
               blockers=[],overset_assembly_pending=True)
    if original:
        row['recorded_gates'] = recorded_gates(run)
    return row


def default_release():
    if os.environ.get('JETFOIL_RELEASE'):
        return Path(os.environ['JETFOIL_RELEASE']).expanduser()
    choices = [ROOT/'verified/jetfoil_20261215', Path.cwd()/(RELEASE+'.zip'),
               Path.home()/'Downloads'/(RELEASE+'.zip')]
    return next((p for p in choices if p.exists()),None)


def specification():
    return dict(version=1, case=CASE, backend="mach", parameters=dict(overset=True, frames=1))


def manifest(result):
    spec = specification()
    return dict(settings=dict(case=CASE, backend=spec["backend"], **spec["parameters"]),
                source=RELEASE,author='Dewang Sahay',units='m',input_map_sha256=FILES_SHA,
                snapshots=[dict(cgns=CGNS,phase=0.,cgns_coordinates_sha256=result['cgns_coordinates_sha256'])],
                audit=result)


def check(run):
    data = json.loads((run/'manifest.json').read_text())
    result = audit(run)
    # Allow floating point reductions to differ across numerical builds.
    for key in ('settings','source','input_map_sha256','snapshots'):
        if data[key]!=manifest(result)[key]:
            raise ValueError(f"04F {key} differs from the recorded mesh")
    return result


def install(out, release):
    out.mkdir(parents=True,exist_ok=True)
    run = out/'run'
    script = out/'replay.py'
    recipe = out/'mesh.json'
    if recipe.is_symlink() or (recipe.exists() and json.loads(recipe.read_text()) != specification()):
        raise ValueError(f"{recipe} already holds a different recipe")
    replay = Path(__file__).with_name('jetfoil_replay.py').read_bytes()
    if run.exists() or run.is_symlink() or script.is_symlink() or (script.exists() and script.read_bytes()!=replay):
        raise ValueError(f"{out} already contains a run or another replay script. Use --check or a new --out.")
    with tempfile.TemporaryDirectory(dir=out,prefix='.04f-') as temp:
        stage = Path(temp)/'run'
        stage.mkdir()
        unpack(release,stage)
        result = audit(stage)
        (stage/'manifest.json').write_text(json.dumps(manifest(result),indent=2,allow_nan=False)+'\n')
        if not script.exists():
            # A standalone case carries the code for future checks, even away from this checkout.
            code = out/'scripts'
            code.mkdir()
            for name in ('jetfoil_04f','jetfoil_omesh','jetfoil_build','runtime','check_cfd','mesh'):
                shutil.copyfile(Path(__file__).with_name(name+'.py'), code/(name+'.py'))
            script.write_bytes(replay)
        if not recipe.exists():
            recipe.write_text(json.dumps(specification(),indent=2)+'\n')
        stage.rename(run)
    return result


def main(argv=None, default_out=None):
    ap = argparse.ArgumentParser(description=__doc__,
        epilog="Use 'mesh installed --preview' or 'mesh jetfoil --preview' for the old concept cases.")
    ap.add_argument('--release',type=Path,help="original ZIP, extracted root, or original mesh/LT_nac")
    ap.add_argument('--out',type=Path,default=default_out or Path('jetfoil-04f'),help='case folder containing run/')
    ap.add_argument('--backend',choices=['mach'],default='mach')
    ap.add_argument('--check',action='store_true',help="verify the saved run and remarch both blade rows")
    ap.add_argument('--json',action='store_true',help="emit the audit report")
    args = ap.parse_args(argv)
    out = args.out.resolve()
    try:
        if args.check:
            if args.release:
                ap.error("Use --check with an existing case only")
            result = check(out/'run')
        else:
            release = args.release or default_release()
            if not release or not release.exists():
                ap.error(f"Supply --release /path/to/{RELEASE}.zip or set JETFOIL_RELEASE")
            result = install(out,release.resolve())
        if args.json:
            print(json.dumps(result,indent=2,allow_nan=False))
        else:
            print(f"Checked {out/'run'/CGNS}")
            print(f"{result['zones']} blocks | {result['cells']:,} cells | "
                  f"minimum scaled corner Jacobian {result['min_scaled_jacobian']:.6f}")
            print("Rebuilt both wall-ended blade rows. All 73 O-grids match within 1e-10 m.")
            print("Supplied ADflow logs report zero final orphans at 40 angles. No solver ran here.")
    except (OSError, BadZipFile, ValueError, KeyError, TypeError, ImportError, FloatingPointError) as exc:
        ap.error(str(exc))


if __name__=='__main__':
    main()
