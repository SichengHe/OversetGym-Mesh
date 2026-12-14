"""Run with ./mesh replay --backend mach tests/test_mach.py in a MACH environment."""
from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay/scripts"))
from mesh import recipe


def load(case, *changes):
    scope = {"__name__": "replay_test", "__file__": __file__}
    exec(recipe(case, "mach", changes), scope)
    return scope


class HandoffTests(unittest.TestCase):
    def test_image_preserves_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder, "docker")
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"], MACH_IMAGE="test/image")
            result = subprocess.run([ROOT / "mesh", "image", "gust", "--out", "two wings"], cwd=folder,
                                    capture_output=True, text=True, env=env, check=True)
            args = result.stdout.splitlines()
            self.assertIn("test/image", args)
            self.assertIn("BASHRC_MDOLAB", args[-5])
            self.assertEqual(args[-4:], ["mesh", "gust", "--out", "two wings"])

    def test_simulation_is_only_offered_for_single_cylinder(self):
        for case, changes, enabled in (("cylinder", [], True), ("cylinder", ["overset=True"], False),
                                       ("gust", [], False), ("jetfoil", [], False)):
            scope = load(case, *changes)
            self.assertEqual(scope["cylinder_euler"](), enabled)

    @unittest.skipUnless(find_spec("cgnsutilities") and find_spec("pyhyp"), "MACH dependencies unavailable")
    def test_ogrid_boundaries_and_negative_control(self):
        from cgnsutilities.cgnsutilities import readGrid
        scope = load("cylinder")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            meta = scope["generate"](scope["SETTINGS"], path)
            self.assertEqual(meta["boundary_profile"], "cylinder_euler")
            grid = readGrid(str(path / "mesh_000.cgns"))
            scope["cylinder_boundaries"](grid)
            grid.blocks[0].B2Bs.pop()
            with self.assertRaisesRegex(ValueError, "boundary coverage"):
                scope["cylinder_boundaries"](grid)

    @unittest.skipUnless(find_spec("idwarp") and find_spec("pyhyp"), "IDWarp and pyHyp required")
    def test_wall_motion_and_volume_are_distinct(self):
        scope = load("gust")
        p = scope["SETTINGS"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            blocks = scope["build"](p, path)
            meta = {}
            warp = scope["prepare_mach"](p, blocks, path, meta)
            self.assertIn("idwarp", meta)
            moved = scope["mach_motion"](p, blocks, .3, warp)["wing_1"]
            expected = scope["motion"](p, "flight_0", blocks[0][2], .3)
            np.testing.assert_allclose(moved[:, :, 0], expected[:, :, 0], atol=1e-10)
            self.assertGreater(np.max(np.abs(moved[:, :, -1] - expected[:, :, -1])), 1e-6)
            self.assertGreater(scope["min_quality"](moved), 0.)
            # Re-use of the reference grid cannot accumulate a follower's earlier deformation.
            scope["mach_motion"](p, blocks, .65, warp)
            np.testing.assert_allclose(scope["mach_motion"](p, blocks, .3, warp)["wing_1"], moved, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
