"""Geometry-only wall resolution tests. No pyHyp, IDWarp or flow solver required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay/scripts"))
from mesh import recipe


def load(case, *changes):
    scope = {"__name__": "replay_test", "__file__": __file__}
    exec(recipe(case, "mach", changes), scope)
    return scope, scope["SETTINGS"]


def slab(distance):
    """Two layers with prescribed half-height at each i station."""
    i, j, k = np.meshgrid(np.arange(len(distance)), [0., 1.], [0., 1., 2.], indexing="ij")
    return np.stack((i, j, 2*k*np.asarray(distance)[:, None, None]), axis=-1)


class YPlusMeshTests(unittest.TestCase):
    def test_cell_centre_projection(self):
        f, _ = load("gust")
        x = slab([2., 2., 2.])
        np.testing.assert_allclose(f["normal_distance"](x), 2.)
        x[..., 0] += .75*x[..., 2]  # First edge is 5, projected height is 4.
        metrics = f["wall_metrics"](f["rotate"](x, .61, axis=1))
        self.assertAlmostEqual(metrics["first_layer_min_m"], 5.)
        self.assertAlmostEqual(metrics["first_cell_normal_max_m"], 2.)
        x[:, 1] = x[:, 0]
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            f["normal_distance"](x)

    def test_design_units_and_margin(self):
        f, p = load("gust", "equations=rans", "target_yplus=1.", "nu=1e-5", "u_tau=2.")
        design = f["yplus_design"](p)
        self.assertAlmostEqual(design["centre_limit_m"], 5.e-6)
        self.assertAlmostEqual(design["first_spacing_m"], 2*.8*5.e-6)
        self.assertEqual(f["wing_profile"](p)["first_spacing_m"], design["first_spacing_m"])

        f, p = load("installed", "target_yplus=1.")
        self.assertIn("XH1", f["yplus_design"](p)["model"])
        p["radius"] = .25
        with self.assertRaisesRegex(ValueError, "radius"):
            f["yplus_design"](p)
        p.update(nu=1.e-5, u_tau=2.)
        # Intercept the first march. The installed reference geometry uses rotor radii.
        f["march"] = Mock(side_effect=StopIteration)
        with self.assertRaises(StopIteration):
            f["build"](p, None)
        local = f["march"].call_args.args[1]
        self.assertAlmostEqual(local["first_spacing"]*p["radius"], design["first_spacing_m"])

    def test_invalid_design_inputs_and_euler(self):
        f, p = load("gust")
        self.assertIsNone(f["yplus_design"](p))
        viscous = dict(p, equations="rans", target_yplus=1., nu=1.e-5, u_tau=2.)
        for change in (dict(equations="euler"), dict(backend="numpy"), dict(nu=0.), dict(u_tau=0.),
                       dict(target_yplus=0.), dict(target_yplus=-1.), dict(nu=np.nan), dict(u_tau=np.inf)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                f["yplus_design"](dict(viscous, **change))

    def test_masked_trailing_edge_and_buried_caps(self):
        f, p = load("installed", "target_yplus=1.", "nu=1e-5", "u_tau=1.")
        # Six first-cell estimates are 0.5, 0.5, 1.5, 1.5, 0.5, 2.0.
        blade = slab(np.array([.5, .5, .5, 2.5, .5, .5, 3.5])*1.e-5)
        zones = {"rotor_01": blade, "rotor_02": slab([.75e-5]*7)}
        for name in ("rotor_01_root", "stator_01_root", "rotor_01_tip", "stator_01_tip", "background"):
            zones[name] = slab([9.e-5]*7)
        inside = {name: np.zeros((6, 1, 2), bool) for name in zones}
        inside["rotor_01"][[2, 5], 0, 0] = True
        inside["rotor_02"][:, :, 1] = True  # Only k=0 cells count.
        report = f["wall_distance_summary"](p, zones, inside)
        self.assertFalse(report["solver_verified"])
        self.assertIn("geometric mask", report["method"])
        self.assertEqual(set(report["regions"]), {"rotor_skin", "rotor_skin_TE"})
        self.assertEqual(report["regions"]["rotor_skin_TE"]["count"], 3)
        total = report["overall"]
        self.assertEqual(total["count"], 10)  # Do not count TE samples twice.
        self.assertEqual(total["above_target"], 1)
        self.assertAlmostEqual(total["estimated_max"], 1.5)
        self.assertAlmostEqual(total["estimated_p95"], np.percentile([.5]*3 + [1.5] + [.75]*6, 95))

        free = f["wall_distance_summary"](dict(p, rotor_ring=False), zones, inside)
        self.assertEqual(free["worst"], "rotor_tip")
        self.assertEqual(free["overall"]["count"], 16)

    def test_no_shear_assumption_reports_lengths_only(self):
        f, p = load("gust", "equations=rans", "first_spacing=2e-5")
        x = slab([1.e-5]*7)
        result = f["wall_distance_summary"](p, {"wing_1": x, "wing_1_tip_hi": x})
        self.assertIn("no inside mask", result["method"])
        self.assertEqual(result["overall"]["count"], 12)
        self.assertEqual(result["regions"]["wing_1_TE"]["count"], 2)
        self.assertNotIn("estimated_max", result["overall"])
        self.assertNotIn("above_target", result["overall"])


if __name__ == "__main__":
    unittest.main()
