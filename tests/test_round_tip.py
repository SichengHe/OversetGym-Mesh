"""Free-wing cap shape, k-line spacing and deformed interfaces."""
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mesh-replay/scripts"))
from mesh import recipe


def wing(backend="numpy", *changes):
    scope = {"__file__": __file__, "__name__": "tip_test"}
    exec(recipe("gust", backend, ["wings=1", *changes]), scope)
    return scope, scope["SETTINGS"]


class RoundTipTests(unittest.TestCase):
    def test_both_crowns_keep_the_entire_rim_and_spacing(self):
        f, p = wing()
        flat = {n: x for n, _, x in f["build"](dict(p, tip_bulge=0.), None)}
        for bulge in (p["tip_bulge"], .30):
            zones = {n: x for n, _, x in f["build"](dict(p, tip_bulge=bulge), None)}
            np.testing.assert_array_equal(zones["wing_1"], flat["wing_1"])
            f["wing_topology"](p, zones)
            for end, sign in (("lo", -1), ("hi", 1)):
                name = "wing_1_tip_" + end
                cap, base = zones[name], flat[name]
                i, j = cap.shape[0]//2, cap.shape[1]//2
                self.assertEqual(np.ptp(base[:, :, 0, 1]), 0.)
                rise = sign*(cap[:, :, 0, 1] - base[:, :, 0, 1])
                width = np.linalg.norm(base[i, 0, 0] - base[i, -1, 0])
                self.assertAlmostEqual(rise.max(), bulge*width)
                self.assertAlmostEqual(rise[i, j], rise.max())
                self.assertTrue(np.all(rise[1:-1, 1:-1] > 0.))
                np.testing.assert_array_equal(cap[..., (0, 2)], base[..., (0, 2)])
                np.testing.assert_allclose(np.diff(cap, axis=2), np.diff(base, axis=2), atol=3.e-16)
                self.assertGreater(f["min_quality"](cap), 0.)

    def test_invalid_bulge(self):
        f, p = wing()
        for value in (-.01, .31, .5, np.nan, np.inf):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "tip_bulge"):
                f["build"](dict(p, tip_bulge=value), None)

    def test_mach_peak_deflection(self):
        if not all(find_spec(m) for m in ("idwarp", "pyhyp", "cgnsutilities", "mpi4py")):
            self.skipTest("Use ./mesh replay --backend mach tests/test_round_tip.py")
        for eq in ("euler", "rans"):
            with self.subTest(equations=eq), tempfile.TemporaryDirectory() as folder:
                work = Path(folder)
                params = ["equations=rans", "first_spacing=2e-5"] if eq == "rans" else []
                f, p = wing("mach", "tip_bulge=.30", *params)
                blocks = f["build"](p, work)
                warp = f["prepare_mach"](p, blocks, work, {})
                zones = f["mach_motion"](p, blocks, .5, warp)
                self.assertEqual(f["wing_topology"](p, zones)["closed_tips"], 2)
                for name in ("wing_1_tip_lo", "wing_1_tip_hi"):
                    q = f["quality_metrics"](zones[name], wall=True)
                    self.assertGreater(q["min_scaled_jacobian"], 0.)
                    self.assertGreater(q["min_corner_determinant_m3"], 0.)
                    self.assertLess(q["max_wall_angle_deg"], 90.)


if __name__ == "__main__":
    unittest.main()
