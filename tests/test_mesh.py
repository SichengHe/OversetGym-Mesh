import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay" / "scripts"))
from mesh import recipe, reference_note


def load(name, changes=()):
    scope = {"__file__": str(ROOT / "example.py"), "__name__": "test"}
    exec(recipe(name, changes=changes), scope)
    return scope, scope["SETTINGS"]


class MeshTests(unittest.TestCase):
    def test_same_cylinder_wall(self):
        a, pa = load("cylinder")
        b, pb = load("cylinder", ["overset=True"])
        x, y = a["build"](pa, None), b["build"](pb, None)
        self.assertEqual((len(x), len(y)), (1, 2))
        np.testing.assert_array_equal(x[0][2][:, :, 0], y[0][2][:, :, 0])

    def test_gust_delay_and_reference(self):
        m, p = load("gust")
        blocks = m["build"](p, None)
        ref = blocks[0][2]
        ref.setflags(write=False)
        lead = m["motion"](p, "flight_0", ref, .3)
        trail = m["motion"](p, "flight_1", ref, .7)
        np.testing.assert_allclose(lead + [.9, 0., 0.], trail, atol=1e-13)
        root = m["motion"](dict(p, bend=0., twist_deg=0.), "flight_0", ref, .3)
        np.testing.assert_allclose(lead[:,16], root[:,16], atol=1e-14)
        self.assertGreater(np.max(abs(lead-root)), .1)
        for phase in [.8, 0., .2, 1., .3]:
            x = m["motion"](p, "flight_0", ref, phase)
            self.assertGreater(m["min_quality"](x), 0.)
        np.testing.assert_array_equal(lead, x)

    def test_rotor_only(self):
        m, p = load("jetfoil")
        blocks = m["build"](p, None)
        self.assertEqual(len(blocks), 78)
        for _, group, x in blocks:
            y = m["motion"](p, group, x, .25)
            if group == "rotor":
                np.testing.assert_allclose(y[...,1], -x[...,2], atol=1e-14)
                np.testing.assert_allclose(y[...,2], x[...,1], atol=1e-14)
            else:
                np.testing.assert_array_equal(y, x)

    def test_jetfoil_reference(self):
        sources = runpy.run_path(str(ROOT / "tools/sources.py"))
        ref = reference_note(*sources["REFERENCES"]["jetfoil"])
        self.assertEqual(ref["kind"], "image")
        self.assertIn(sources["JETFOIL_PATENT"], ref["observed"])
        self.assertIn(sources["JETFOIL_PROMPT"], ref["assumed"])
        example = runpy.run_path(str(ROOT / "examples/jetfoil-preview/replay.py"))
        self.assertEqual(example["REFERENCE"], ref)

    def test_multimodal_provenance(self):
        for kind, name, case in [("image", "cylinder.svg", "cylinder"),
                                 ("video", "gust.mp4", "gust"),
                                 ("text", "jetfoil.txt", "jetfoil")]:
            path = ROOT / "references" / name
            ref = reference_note(path, "Supplied dimensions", "Idealized profile")
            self.assertEqual(ref["kind"], kind)
            script = recipe(case, reference=ref)
            self.assertNotIn(str(path), script)
            with tempfile.TemporaryDirectory() as d:
                f = Path(d)/"replay.py"
                f.write_text(script)
                subprocess.run([sys.executable, str(f)], check=True, capture_output=True)
                info = json.loads((f.parent/"run"/"manifest.json").read_text())
                self.assertEqual(info["reference"], ref)
                subprocess.run([sys.executable, str(f), "--check"], check=True, capture_output=True)

    def test_inverted_cell(self):
        m, _ = load("cylinder")
        x = m["box"](*([(0,1,3)]*3))
        self.assertEqual(m["min_quality"](x), 1.)
        self.assertLess(m["min_quality"](x[::-1]), 0.)

    def test_portable_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "replay.py"
            path.write_text(recipe("cylinder"))
            def run(*args):
                return subprocess.run([sys.executable, str(path), *args], capture_output=True, text=True)
            self.assertEqual(run().returncode, 0)
            self.assertIn("PASS", run("--check").stdout)
            self.assertNotEqual(run().returncode, 0)
            folder = path.parent / "run"
            manifest = json.loads((folder / "manifest.json").read_text())
            (folder / manifest["snapshots"][0]["file"]).write_text("bad")
            self.assertNotEqual(run("--check").returncode, 0)
            self.assertEqual(run("--out", str(path.parent / "next")).returncode, 0)


if __name__ == "__main__":
    unittest.main()
