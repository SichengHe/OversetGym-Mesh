"""Small MeshReplay preflight fixtures. No fan generation or solver required."""
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

TOOLS = Path(__file__).resolve().parents[1] / "mesh-replay/scripts"
sys.path.insert(0, str(TOOLS))
from check_cfd import coverage, recipe
from cfd_overlap import cartesian_stencil, other_body_boxes


def patch(*rows):
    return SimpleNamespace(ptRange=np.array(rows), family="wall")


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.block = SimpleNamespace(name="test", dims=[4, 5, 3], B2Bs=[], bocos=[])

    def test_zero_boundary_conditions(self):
        r = coverage([self.block])
        self.assertEqual((r["bc_count"], r["uncovered_faces"]), (0, 6))
        self.assertEqual(sum(r["uncovered_quads"].values()), 52)

    def test_mixed_partial_and_reversed_ranges(self):
        b = self.block
        b.B2Bs.append(patch([4, 4], [1, 3], [3, 1]))
        self.assertEqual(coverage([b])["uncovered_quads"]["test/iMax"], 4)
        b.bocos.append(patch([4, 4], [5, 3], [1, 3]))
        r = coverage([b])
        self.assertEqual((r["directed_1to1"], r["bc_count"]), (1, 1))
        self.assertNotIn("test/iMax", r["uncovered_quads"])
        self.assertEqual(r["multiply_assigned_faces"], 0)
        b.bocos.append(patch([4, 4], [1, 5], [1, 2]))
        self.assertEqual(coverage([b])["multiply_assigned_quads"], {"test/iMax": 4})

    def test_bad_patch_indices(self):
        for rows in (([2, 2], [1, 5], [1, 3]), ([1, 1], [0, 5], [1, 3]),
                     ([1, 5], [1, 5], [1, 1]), ([1, 1], [1, 1], [1, 3])):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "PointRange"):
                self.block.bocos = [patch(*rows)]
                coverage([self.block])


class StencilTests(unittest.TestCase):
    def setUp(self):
        self.grid = np.moveaxis(np.indices((4, 4, 4), dtype=float), 0, -1)
        self.inside = np.zeros((3, 3, 3), dtype=bool)
        self.points = np.array([[1., 1., 1.], [2., 2., 2.], [.2, 1., 1.]])

    def test_cartesian_stencil_needs_all_eight_centres(self):
        self.inside[0, 0, 0] = True
        ok = cartesian_stencil(self.points, self.grid, self.inside)
        np.testing.assert_array_equal(ok, [False, True, False])
        self.grid[0, 0, 0] += .02
        with self.assertRaisesRegex(ValueError, "uniform"):
            cartesian_stencil(self.points, self.grid, self.inside)

    @unittest.skipUnless(find_spec("scipy"), "other-block box test requires SciPy")
    def test_no_self_donor_or_solid_centres(self):
        zones = {"a": self.grid, "b": self.grid}
        masks = {"a": self.inside, "b": self.inside.copy()}
        masks["b"][0, 0, 0] = True
        for bodies, expected in [(["a"], [False]*3), (["a", "b"], [False, True, False])]:
            ok = other_body_boxes(self.points, np.zeros(3), bodies, zones, masks)
            np.testing.assert_array_equal(ok, expected)


@unittest.skipUnless(find_spec("cgnsutilities"), "native grid readback requires cgnsutilities")
class NativeTests(unittest.TestCase):
    def test_exit_codes_and_readback(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            path = run / "mesh_000.cgns"
            manifest = run / "manifest.json"
            for case in ("cylinder", "surface"):
                scope = {"__name__": "cfd_test", "__file__": __file__}
                exec(recipe(case, "mach"), scope)
                settings = scope["SETTINGS"]
                if case == "cylinder":
                    name, group, x = scope["build"](dict(settings, backend="numpy", layers=3), None)[0]
                else:
                    name, group = "zone_1", "body"
                    x = np.moveaxis(np.indices((4, 4, 4), dtype=float), 0, -1)
                digest = scope["write_cgns"](path, {name: group}, [x])
                frame = dict(cgns=path.name, phase=0., cgns_coordinates_sha256=digest)
                data = dict(settings=settings, blocks=[dict(name=name, group=group)], snapshots=[frame])
                manifest.write_text(json.dumps(data))
                cmd = [sys.executable, str(TOOLS / "check_cfd.py"), "--json"]
                proc = subprocess.run(cmd+[str(run)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, int(case == "surface"), proc.stderr)
                result, = json.loads(proc.stdout)
                self.assertEqual(result["uncovered_faces"], 0 if case == "cylinder" else 6)
                self.assertGreater(result["min_scaled_jacobian"], 0.)
                frame["cgns_coordinates_sha256"] = "wrong"
                manifest.write_text(json.dumps(data))
                proc = subprocess.run(cmd+[str(path)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("digest", proc.stderr)


if __name__ == "__main__":
    unittest.main()
