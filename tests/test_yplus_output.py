"""ADflow surface layout with small, controlled cell values and masks."""
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from check_yplus import check_yplus


@unittest.skipUnless(find_spec("h5py"), "HDF5 surface checks need h5py")
class YPlusTests(unittest.TestCase):
    def setUp(self):
        import h5py
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "test_surf.cgns")
        self.h5py = h5py
        with h5py.File(self.path, "w") as f:
            base = f.create_group("BaseSurfaceSol")
            base.attrs["label"] = np.bytes_("CGNSBase_t")
            base[" data"] = [2, 3]

    def zone(self, name, values, blank, rind=(0, 0, 0, 0)):
        nj, ni = np.shape(values)
        il, ih, jl, jh = rind
        with self.h5py.File(self.path, "a") as f:
            zone = f["BaseSurfaceSol"].create_group(name)
            zone.attrs["label"] = np.bytes_("Zone_t")
            zone[" data"] = [[ni+1, nj+1], [ni, nj], [0, 0]]
            sol = zone.create_group("Flow solution")
            sol["GridLocation/ data"] = np.frombuffer(b"CellCenter", dtype=np.int8)
            sol["Rind/ data"] = rind
            pad = ((jl, jh), (il, ih))
            sol["YPlus/ data"] = np.pad(values, pad, constant_values=999.)
            sol["Iblank/ data"] = np.pad(blank, pad, constant_values=1.)

    def test_pooled_active_faces(self):
        self.zone("wing_1_wall1", [[0., 1., np.nan], [2., .5, 77.]], [[1, 1, 0], [1, 1, -1]], (1, 0, 0, 2))
        self.zone("NSWallIsothermalBCZone2", [[3.]], [[1]])
        self.zone("NSWallAdiabaticBCZone3", [[4.]], [[0]])
        self.zone("FarFieldBCZone4", [[0.]], [[1]])
        result = check_yplus(self.path)
        self.assertEqual(result["skipped_zones"], ["FarFieldBCZone4"])
        self.assertEqual(result["zones"]["wing_1_wall1"]["above_target"], 1)
        self.assertIsNone(result["zones"]["NSWallAdiabaticBCZone3"]["peak"])
        total = result["total"]
        self.assertEqual((total["active"], total["blanked"], total["above_target"]), (5, 3, 2))
        self.assertEqual(total["peak"], 3.)
        self.assertAlmostEqual(total["p95"], 2.8)

    def test_cli_family_target_and_exit_status(self):
        self.zone("tip.wall12", [[1.1]], [[1]])
        self.zone("tipXwall3", [[19.]], [[1]])
        cmd = [sys.executable, str(TOOLS/"check_yplus.py"), str(self.path), "--family", "tip.wall"]
        for target, code in (("1", 1), ("1.1", 0), ("nan", 2)):
            run = subprocess.run(cmd+["--target", target], text=True, capture_output=True)
            self.assertEqual(run.returncode, code, run.stderr)
            if code != 2:
                self.assertEqual(json.loads(run.stdout)["total"]["peak"], 1.1)
        with self.assertRaisesRegex(ValueError, "Missing viscous"):
            check_yplus(self.path, families=["tip.wall", "absent"])

    def test_missing_or_invalid_data(self):
        self.zone("wing_1_wall1", [[.2, .4]], [[1., 1.]])
        for field, bad in (("YPlus", [[-1., 0.]]), ("YPlus", [[np.nan, 0.]]),
                           ("Iblank", [[1., .5]]), ("Iblank", [[0., 0.]]),
                           ("Rind", [0, 1, 0, 1]), ("YPlus", None), ("Iblank", None)):
            with self.subTest(field=field, bad=bad):
                with self.h5py.File(self.path, "a") as f:
                    node = f[f"BaseSurfaceSol/wing_1_wall1/Flow solution/{field}"]
                    old = node[" data"][()]
                    del node[" data"]
                    if bad is not None:
                        node[" data"] = bad
                with self.assertRaisesRegex(ValueError, field+"|No active"):
                    check_yplus(self.path)
                with self.h5py.File(self.path, "a") as f:
                    node = f[f"BaseSurfaceSol/wing_1_wall1/Flow solution/{field}"]
                    if " data" in node:
                        del node[" data"]
                    node[" data"] = old


if __name__ == "__main__":
    unittest.main()
