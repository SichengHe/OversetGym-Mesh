"""Finite-wing closure and CGNS handoff in generated gust replays."""
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay/scripts"))
from mesh import recipe


def load(backend="numpy", *changes):
    scope = {"__name__": "replay_test", "__file__": __file__}
    exec(recipe("gust", backend, changes), scope)
    return scope, scope["SETTINGS"]


class WingTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("scipy"), "Needs the surface welding dependency")
    def test_imported_shell(self):
        scope = dict(__name__="check_surface", __file__=__file__)
        exec(recipe("surface", "mach", ["closed=True"]), scope)
        inspect = scope["surface_topology"]
        cube = scope["box"]((0., 1., 3), (0., 1., 3), (0., 1., 3))
        patches = [cube[0, ::-1], cube[-1], cube[:, 0], cube[::-1, -1],
                   cube[::-1, :, 0], cube[:, :, -1]]
        self.assertEqual(inspect(patches)["closed_shells"], 1)
        with self.assertRaisesRegex(ValueError, "open"):
            inspect(patches[:-1])
        with self.assertRaisesRegex(ValueError, "winding"):
            inspect([patches[0][::-1], *patches[1:]])
        with self.assertRaisesRegex(ValueError, "single connected"):
            inspect(patches + [x + 2. for x in patches])

    def test_moving_shells(self):
        f, p = load()
        self.assertEqual(p["equations"], "euler")
        blocks = f["build"](p, None)
        self.assertEqual(len(blocks), 3*p["wings"]+1)
        for phase in (.3, .7):  # Peak deformation of the leader and follower.
            zones = {n: f["motion"](p, group, x, phase) for n, group, x in blocks}
            topo = f["wing_topology"](p, zones)
            self.assertEqual(topo["closed_shells"], p["wings"])
            self.assertEqual(topo["closed_tips"], 2*p["wings"])
            self.assertEqual(topo["open_edges"], 0)
            for name, volume in zones.items():
                self.assertGreater(f["min_quality"](volume), 0., name)

    def test_missing_cap_and_interior_tears(self):
        f, p = load("numpy", "wings=1")
        zones = {n: x for n, _, x in f["build"](p, None)}
        with self.assertRaisesRegex(ValueError, "missing block"):
            f["wing_topology"](p, {n: x for n, x in zones.items() if n != "wing_1_tip_hi"})
        # The aftmost point of the rounded trailing edge meets the middle of the H cap's end.
        body, cap = zones["wing_1"], zones["wing_1_tip_hi"]
        mid = cap.shape[1]//2
        te = np.argmax(body[:, -1, 0, 0])
        np.testing.assert_array_equal(cap[-1, mid], body[te, -1])
        # Leave the wall intact. A wall-only check cannot detect these cracks.
        for name, point in (("wing_1_tip_lo", (1, 0, 1)), ("wing_1_tip_hi", (-1, mid, 1)),
                            ("wing_1", (-1, 5, 1))):
            with self.subTest(name=name):
                torn = zones[name].copy()
                torn[point] += [0., 0., 1.e-5]
                with self.assertRaisesRegex(ValueError, "tip perimeter|contour seam"):
                    f["wing_topology"](p, {**zones, name: torn})

    def test_rans_requires_valid_spacing_and_marcher(self):
        for backend, spacing in (("numpy", "2e-5"), ("mach", "0."), ("mach", "-1e-5"), ("mach", ".1")):
            with self.subTest(backend=backend, spacing=spacing), self.assertRaisesRegex(ValueError, "spacing|pyhyp|mach"):
                f, p = load(backend, "equations=rans", "first_spacing="+spacing)
                f["build"](p, None)

    def test_cgns_round_trip_and_corruption(self):
        hyp = find_spec("pyhyp")
        if not (hyp and Path(hyp.origin).with_name("hyp.so").is_file()
                and find_spec("cgnsutilities") and find_spec("mpi4py")):
            self.skipTest("Use ./mesh replay --backend mach tests/test_wings.py with native pyHyp")
        from cgnsutilities.cgnsutilities import readGrid
        for mode in ("euler", "rans"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                changes = ["equations=rans", "first_spacing=2e-5"] if mode == "rans" else []
                f, p = load("mach", "wings=1", "bend=0.", "twist_deg=0.", *changes)
                info = f["generate"](p, Path(folder))
                profile = info["wing_mesh"]
                self.assertEqual(profile["wall"], "BCWallInviscid" if mode == "euler" else "BCWallViscous")
                self.assertEqual(profile["trailing_edge"], "rounded")
                frame = info["snapshots"][0]
                self.assertEqual(frame["wall_topology"]["closed_tips"], 2)
                path = Path(folder, frame["cgns"])
                members = {b["name"]: b["group"] for b in info["blocks"]}
                f["cgns_tags"](path, members)
                self.assertEqual(f["cgns_digest"](path), frame["cgns_coordinates_sha256"])
                with patch.dict(p, equations="rans" if mode == "euler" else "euler"):
                    with self.assertRaisesRegex(ValueError, "boundary families"):
                        f["cgns_tags"](path, members)

                grid = readGrid(str(path))
                f["wing_boundaries"](grid)
                parts = {b.name: b for b in grid.blocks}
                for name, b in parts.items():
                    families = ["farfield"]*6 if name == "background" else ["wing_1_wall", "overset"]
                    self.assertCountEqual([face.family for face in b.bocos], families)
                body = parts["wing_1"]
                np.testing.assert_array_equal(body.coords[0], body.coords[-1])
                self.assertEqual(sum(link.donorName == body.name for link in body.B2Bs), 2)
                cap = parts["wing_1_tip_hi"]
                self.assertEqual(cap.dims[1]-1, profile["thickness_cells"])
                self.assertEqual(tuple(body.dims), (profile["contour"]+1, profile["span"]+1, profile["layers"]))
                if mode == "rans":
                    self.assertEqual(profile["first_spacing_m"], 2.e-5)
                    self.assertGreater(profile["layers"], p["layers"])
                    self.assertGreater(profile["thickness_cells"], 2)
                wall = next(bc for bc in cap.bocos if bc.family == "wing_1_wall")
                with patch.object(wall, "family", "overset"), self.assertRaisesRegex(ValueError, "wing_1_wall"):
                    f["wing_boundaries"](grid)
                link = cap.B2Bs.pop()
                damaged = Path(folder, "missing_link.cgns")
                grid.writeToCGNS(str(damaged))
                with self.assertRaisesRegex(ValueError, "1-to-1"):
                    f["cgns_digest"](damaged)
                cap.B2Bs.append(link)
                link.transform[0] *= -1
                with self.assertRaisesRegex(ValueError, "1-to-1"):
                    f["wing_boundaries"](grid)
                link.transform[0] *= -1
                cap.coords[1, 0, 1, 2] += 1.e-5
                with self.assertRaisesRegex(ValueError, "interface"):
                    f["wing_boundaries"](grid)


if __name__ == "__main__":
    unittest.main()
