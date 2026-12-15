"""Regression tests for parameter → portable recipe → checked grid."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay/scripts"))
import mesh_spec as spec
import mesh


class Recipes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.input = self.folder / "case.json"

    def cli(self, *args, fail=False):
        cmd = [ROOT / "mesh", *args]
        proc = subprocess.run(cmd, cwd=self.folder, capture_output=True, text=True)
        self.assertEqual(proc.returncode == 0, not fail, proc.stdout + proc.stderr)
        return proc

    def write(self, case="cylinder", backend="numpy", **params):
        self.input.write_text(json.dumps({"version": 1, "case": case, "backend": backend,
                                          "parameters": params}))

    def test_schema_and_every_example(self):
        self.assertEqual(spec.schema(), spec.read(ROOT / "mesh-replay/mesh.schema.json"))
        covered = set()
        for path in (ROOT / "recipes").glob("*.json"):
            data, text, surface = spec.prepare(path)
            covered.add(data["case"])
            self.assertEqual(data["parameters"].keys(), spec.defaults(data["case"]).keys())
            if data["case"] == spec.FAN:
                self.assertIsNone(text)
            else:
                compile(text, str(path), "exec")
            if surface:
                self.assertTrue(surface.is_file())
        self.assertEqual(covered, spec.BACKENDS.keys())

    def test_offline_recipes_regenerate_the_downloaded_scripts(self):
        data = (ROOT / "media/samples/recipes.js").read_text()
        page = json.loads(data.split("=", 1)[1].strip().rstrip(";"))
        for backend in ("mach", "numpy"):
            for name, sample in page[backend].items():
                with self.subTest(backend=backend, name=name):
                    self.input.write_text(json.dumps(sample["recipe"]))
                    data, text, _ = spec.prepare(self.input)
                    self.assertEqual(data["backend"], backend)
                    self.assertEqual(text, sample["script"])
        self.assertEqual(page["release04"], spec.prepare(ROOT/"recipes/jetfoil_04f.json")[0])

    def test_build_round_trip_and_parameter_change(self):
        self.write(radius=0.65, layers=9, overset=True)
        self.cli("build", self.input, "--out", "test case", "--check")
        out = self.folder / "test case"
        resolved = spec.read(out / "mesh.json")
        manifest = spec.read(out / "run/manifest.json")
        self.assertEqual(resolved["parameters"]["frames"], 1)
        self.assertEqual(manifest["settings"], dict(case="cylinder", backend="numpy", **resolved["parameters"]))
        self.assertEqual(len(manifest["blocks"]), 2)
        self.assertEqual(manifest["blocks"][0]["shape"][-1], 9)
        self.cli("build", out / "mesh.json", "--out", "again")
        self.assertEqual((out / "run/manifest.json").read_bytes(),
                         (self.folder / "again/run/manifest.json").read_bytes())
        self.cli("build", self.input, "--out", "again", fail=True)
        resolved["parameters"]["radius"] = .7
        (out / "mesh.json").write_text(json.dumps(resolved))
        self.assertIn("disagree", self.cli("verify", out, fail=True).stderr)
        self.cli("build", out / "mesh.json", "--out", "wider")
        changed = spec.read(self.folder / "wider/run/manifest.json")
        self.assertNotEqual(manifest["snapshots"][0]["sha256"], changed["snapshots"][0]["sha256"])
        (self.folder / "again/run/mesh_000.xyz").write_text("changed")
        self.assertIn("Stored mesh has changed", self.cli("verify", "again", fail=True).stderr)

    def test_existing_flags_emit_the_same_portable_script(self):
        self.cli("gust", "--backend", "numpy", "--frames", "3", "--set", "spacing=1.1",
                 "--reference", ROOT / "references/gust.mp4", "--observed", "Two wings",
                 "--assume", "Gap 1.1 m", "--script-only", "--out", "flags")
        recipe = self.folder / "flags/mesh.json"
        self.assertNotIn(str(ROOT), recipe.read_text())
        self.cli("build", recipe, "--out", "json", "--script-only")
        for name in ["mesh.json", "replay.py"]:
            self.assertEqual((self.folder / "flags" / name).read_bytes(),
                             (self.folder / "json" / name).read_bytes())

    def test_surface_input_is_relative_copied_and_pinned(self):
        self.cli("build", ROOT / "recipes/surface.json", "--out", "patch", "--script-only")
        copied = self.folder / "patch/surface.xyz"
        data = spec.read(self.folder / "patch/mesh.json")
        self.assertEqual(data["input"], "surface.xyz")
        self.assertEqual(data["input_sha256"], hashlib.sha256(copied.read_bytes()).hexdigest())
        copied.write_text("wrong")
        self.assertIn("hash changed", self.cli("build", "patch/mesh.json", "--out", "bad",
                                               "--script-only", fail=True).stderr)
        self.assertFalse((self.folder / "bad").exists())

    def test_invalid_inputs_fail_before_writing(self):
        for case, backend, settings in [
                ("cylinder", "numpy", {"radius": True}), ("gust", "mach", {"layers": 2}),
                ("gust", "mach", {"phase": 1.01}), ("cylinder", "numpy", {"radius": float("inf")}),
                ("cylinder", "numpy", {"layers": 4.5}), ("cylinder", "numpy", {"overset": "false"}),
                ("cylinder", "mach", {"raduis": .23}), ("surface", "numpy", {}),
                ("jetfoil", "mach", {}), (spec.FAN, "mach", {"blades": 50}),
                (spec.FAN, "numpy", {}), (spec.FAN, "mach", {"frames": 2}),
                ("../bad", "mach", {}), ("installed_preview", "numpy", {}),
                ("sliding_block", "numpy", {"cylinder": {"x": 1}})]:
            with self.subTest(case=case, settings=settings):
                self.write(case, backend, **settings)
                with self.assertRaises(ValueError):
                    spec.prepare(self.input)
        self.input.write_text('{"version":1,"case":"gust","case":"cylinder","parameters":{},"backend":"mach"}')
        self.assertIn("Duplicate", self.cli("build", self.input, "--out", "bad", fail=True).stderr)
        self.assertFalse((self.folder / "bad").exists())

    def test_demo_nested_parameters_and_blank_mask(self):
        obstacle = spec.defaults("sliding_block")["cylinder"]
        obstacle["radius"] = 0.31
        self.write("sliding_block", cylinder=obstacle, frames=2)
        self.cli("build", self.input, "--out", "sliding", "--check")
        data = spec.read(self.folder / "sliding/run/manifest.json")
        self.assertEqual(data["settings"]["cylinder"], obstacle)
        self.assertEqual(len(data["snapshots"]), 2)
        self.assertIn("iblank_sha256", data["snapshots"][0])

    def test_old_preview_name_is_explicit(self):
        self.cli("jetfoil", "--preview", "--backend", "numpy", "--script-only", "--out", "old")
        data, text, _ = spec.prepare(self.folder / "old/mesh.json")
        self.assertEqual(data["case"], "jetfoil_preview")
        self.assertEqual(text, mesh.recipe("jetfoil", "numpy"))


if __name__ == "__main__":
    unittest.main()
