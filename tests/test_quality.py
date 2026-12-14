"""Exercise the quality checks included in standalone replay scripts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay" / "scripts"))
from mesh import recipe
from runtime import box, has_wall, min_quality, quality_metrics


class QualityTests(unittest.TestCase):
    def test_anisotropic_and_graded_cells(self):
        x = np.stack(np.meshgrid([0., 1., 5.], [0., 3.], [0., 2., 3.], indexing="ij"), axis=-1)
        q = quality_metrics(x, wall=True)
        self.assertEqual(q["min_scaled_jacobian"], 1.)
        self.assertEqual(q["min_corner_determinant_m3"], 3.)
        self.assertEqual(q["max_edge_aspect_ratio"], 4.)
        self.assertEqual(q["max_adjacent_spacing_ratio"], 4.)
        self.assertEqual(q["max_layer_growth"], 2.)
        self.assertEqual(q["first_layer_min_m"], 2.)
        self.assertEqual(q["first_layer_max_m"], 2.)
        self.assertEqual(q["max_wall_angle_deg"], 0.)

    def test_skewed_first_layer(self):
        x = box(*([(0., 1., 2)] * 3))
        x[..., 0] += x[..., 2]
        q = quality_metrics(x, wall=True)
        self.assertAlmostEqual(q["max_wall_angle_deg"], 45.)
        self.assertAlmostEqual(q["min_scaled_jacobian"], np.sqrt(.5))
        self.assertAlmostEqual(q["first_layer_max_m"], np.sqrt(2.))
        self.assertEqual(q["max_adjacent_spacing_ratio"], 1.)

    def test_inverted_far_corner_and_collapsed_edge(self):
        x = box(*([(0., 1., 2)] * 3))
        x[1, 1, 1] = .5
        self.assertLess(quality_metrics(x)["min_corner_determinant_m3"], 0.)
        self.assertLess(min_quality(x), 0.)
        x[1, 1, 1] = x[1, 1, 0]
        self.assertEqual(min_quality(x), 0.)
        with self.assertRaisesRegex(ValueError, "Zero length edge"):
            quality_metrics(x)
        for v in (np.inf, np.nan):
            x[1, 1, 1] = v
            with self.assertRaisesRegex(ValueError, "finite"):
                quality_metrics(x)

    def test_only_extruded_grids_have_wall_metrics(self):
        for name in ("cylinder", "wing_3", "rotor_100", "stator_01", "zone_1"):
            self.assertTrue(has_wall(name))
        for name in ("background", "duct", "rotor_drum", "stator_drum"):
            self.assertFalse(has_wall(name))

    def test_metrics_in_portable_replay_and_periodic_seam(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "replay.py"
            script.write_text(recipe("cylinder", changes=["overset=True", "frames=2"]))
            for args in ([], ["--check"]):
                cmd = [sys.executable, str(script), *args]
                result = subprocess.run(cmd, text=True, capture_output=True, check=True)
                self.assertRegex(result.stdout, r"Min scaled corner Jacobian.*cylinder\s+frame 0")
            manifest = json.loads((script.parent / "run" / "manifest.json").read_text())
            self.assertEqual(len(manifest["snapshots"]), 2)
            for frame in manifest["snapshots"]:
                self.assertEqual(set(frame["quality"]), {"cylinder", "background"})
                wall = frame["quality"]["cylinder"]
                self.assertLess(wall["max_wall_angle_deg"], 1e-9)
                self.assertEqual(frame["min_scaled_jacobian"], wall["min_scaled_jacobian"])
                self.assertNotIn("max_wall_angle_deg", frame["quality"]["background"])

    def test_invalid_deformation_names_frame_and_block(self):
        scope = {"__name__": "test", "__file__": __file__}
        exec(recipe("cylinder", changes=["frames=2"]), scope)
        scope["motion"] = lambda p, group, ref, phase: ref if phase == 0 else ref[::-1]
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "cylinder at frame 1"):
                scope["generate"](scope["SETTINGS"], Path(d))
            self.assertFalse((Path(d) / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
