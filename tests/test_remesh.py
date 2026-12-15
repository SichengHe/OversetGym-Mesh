"""Exercise installed pyHyp reuse with a deterministic stand-in and tiny grids."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "mesh-replay" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from mesh import recipe


class RemeshTests(unittest.TestCase):
    def setUp(self):
        folders = tempfile.TemporaryDirectory()
        self.addCleanup(folders.cleanup)
        self.root = Path(folders.name)
        self.f = {"__name__": "test_replay", "__file__": __file__}
        exec(recipe("installed", "mach"), self.f)
        self.assertIn("_march_uncached", self.f)
        self.f["_march_uncached"] = self.solve
        self.f["_march_environment"] = lambda: {"revision": 1}
        self.calls = []
        self.parser = argparse.ArgumentParser()
        self.parser.add_argument("--out", type=Path)
        self.parser.add_argument("--check", action="store_true")
        self.f["add_reuse_options"](self.parser)
        self.p = dict(case="installed", backend="mach", layers=3, overset=True, frames=1)
        self.patch = np.arange(18.).reshape(3, 2, 3)
        self.old = self.root / "old"
        self.baseline = self.generate(self.old)
        self.calls.clear()

    def solve(self, patches, p, directory, label, distance, edge=None, **overrides):
        self.calls.append(label)
        return [a[:, :, None] + np.linspace(0., distance, p["layers"])[:, None] for a in patches]

    def generate(self, work, *options, tail=None, tilt=0., distance=.01, edge=None, **kw):
        work.mkdir()
        args = self.parser.parse_args([str(o) for o in options])
        self.f["prepare_reuse"](args, work)
        march = self.f["march"]
        # The two blade requests share a family but use different surfaces.
        volumes = [(name, march([self.patch+k], self.p, work, "blade", .02)[0]+tilt)
                   for k, name in enumerate(("rotor_01", "stator_01"))]
        volumes.append(("tail", march([self.patch if tail is None else tail], self.p, work,
                                      "tail", distance, edge, **kw)[0]))
        ring = march([self.patch, self.patch[::-1]], self.p, work, "ring", .03)
        volumes.extend((f"ring_{i}", x) for i, x in enumerate(ring))
        info = {"settings": self.p.copy()}
        self.f["finish_reuse"](info, [(name, "fixed", x) for name, x in volumes], work)
        (work / "manifest.json").write_text(json.dumps(info))
        return info

    def test_force_then_independent_cold_check(self):
        self.assertEqual(len(self.baseline["march_cache"]), 4)
        before = {p: p.read_bytes() for p in self.old.rglob("*") if p.is_file()}
        new = self.root / "new"
        result = self.generate(new, "--reuse", self.old, "--remesh", "tail")
        self.assertEqual(self.calls, ["tail"])
        self.assertEqual(result, self.baseline)
        self.assertNotIn(str(self.root), json.dumps(result))
        report = json.loads((new / "reuse.json").read_text())
        self.assertEqual(report["reused"], ["blade", "blade", "ring"])
        self.assertEqual(report["unchanged_blocks"], sorted(result["reference_sha256"]))
        self.assertEqual(before, {p: p.read_bytes() for p in self.old.rglob("*") if p.is_file()})
        self.old.rename(self.root / "moved")
        self.calls.clear()
        self.assertEqual(self.generate(self.root / "check", "--out", new, "--check"), result)
        self.assertEqual(self.calls, ["blade", "blade", "tail", "ring"])

    def test_only_changed_request_invalidated(self):
        changed = self.patch.copy()
        changed[0, 0, 1] = np.nextafter(1., 2.)
        for i, options in enumerate([dict(tail=changed), dict(distance=.02), dict(edge="yConst"), dict(epsE=.1)]):
            self.calls.clear()
            path = self.root / str(i)
            self.generate(path, "--reuse", self.old, **options)
            self.assertEqual(self.calls, ["tail"])
            if i == 0:
                report = json.loads((path / "reuse.json").read_text())
                self.assertEqual(report["changed_blocks"], ["tail"])

    def test_downstream_changes_are_measured_independently(self):
        self.p["frames"] = 5
        path = self.root / "tilted"
        self.generate(path, "--reuse", self.old, tilt=.5)
        self.assertEqual(self.calls, [])
        report = json.loads((path / "reuse.json").read_text())
        self.assertEqual(report["changed_blocks"], ["rotor_01", "stator_01"])

    def test_new_marcher_or_layer_options_rebuild(self):
        self.f["_march_environment"] = lambda: {"revision": 2}
        self.generate(self.root / "new", "--reuse", self.old)
        self.assertEqual(len(self.calls), 4)
        self.f["_march_environment"] = lambda: {"revision": 1}
        self.p["first_spacing"] = .0001
        self.calls.clear()
        self.generate(self.root / "spacing", "--reuse", self.old)
        self.assertEqual(len(self.calls), 4)

    def test_corrupt_cache_fails_on_reuse_and_check(self):
        next((self.old / "march_cache").glob("*.npz")).write_bytes(b"corrupted")
        for i, opts in enumerate([("--reuse", self.old), ("--check", "--out", self.old)]):
            with self.assertRaisesRegex(ValueError, "changed pyHyp template"):
                self.generate(self.root / str(i), *opts)

    def test_invalid_reuse_options(self):
        for i, opts in enumerate([("--remesh", "tail"), ("--reuse", self.old, "--check"),
                                  ("--reuse", self.old, "--remesh", "typo")]):
            with self.assertRaisesRegex(ValueError, "--remesh|--check"):
                self.generate(self.root / str(i), *opts)


if __name__ == "__main__":
    unittest.main()
