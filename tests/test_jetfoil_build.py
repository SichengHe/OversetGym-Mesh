"""Exercise the 04F plans without requiring MACH, the lab release or MPI."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mesh-replay" / "scripts"))
import jetfoil_build as jb


def grid_fixture(grid):
    grid.mkdir(parents=True)
    (grid / jb.CGNS).write_bytes(b"placeholder")
    report = {"total_cells": 19633626, "total_nodes": 21069727, "K": 3, "blocks": [{}] * 257}
    (grid / "mesh_report.json").write_text(json.dumps(report))
    cuts = {}
    for part in jb.CUTS:
        fname = f"explicit_{part}.xyz"
        cuts[part] = {"surfFile": fname, "zones": jb.CUTS[part]}
        (grid / fname).write_text("surface")
    (grid / "explicit.json").write_text(json.dumps(cuts))


class JetFoilBuildTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name).resolve()
        self.release = self.root / "release"
        self.out = self.root / "fresh"
        self.release.mkdir()

    def test_geometry_and_motion_settings(self):
        first, drums, plates, background = list(jb.commands(False, 16))
        self.assertEqual(first[2]["WHISPER_PRESET"], "jetfoil_patent")
        self.assertEqual(first[2]["BLADE_HMAX"], "0.3")
        self.assertEqual(first[2]["GRIDTAG"], "_frs")
        self.assertEqual(drums[1][-2:], ["--nth", "720"])
        self.assertIn("mesh/grids/LT_frsD", plates[1])
        self.assertIn("--walls", background[1])
        self.assertIn("R1,S", background[1])
        self.assertIn("mesh/grids/LT_frsN", background[1])
        (work, cmd, env), = jb.commands(True, 24)
        self.assertEqual(work, jb.CASE)
        self.assertIn("mesh/sphere/check_positions.sh", cmd)
        self.assertEqual(env["GRID_FILE"], jb.CGNS)
        self.assertEqual([env[k] for k in ("FINE", "COARSE", "NEARWALL", "RANKS", "PRIORITY_OFF")],
                         ["0.5", "15", "0.002", "24", "0"])

    def test_paths_and_pinned_release(self):
        with self.assertRaisesRegex(ValueError, "Missing"):
            jb.source_files(self.release)
        for name in jb.INPUTS:
            path = self.release / "scripts" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "differ"):
            jb.source_files(self.release)
        for out in (self.root, self.release / "nested", self.root / "unsafe%path"):
            with self.assertRaises(ValueError):
                jb.run(self.release, out)
        self.assertFalse((self.release / "nested").exists())

    def test_untrusted_overrides_removed(self):
        values = dict(ADFLOW_ROOT="/tmp/unrelated", OUTDIR="/tmp/stale", JF_WALL_H="1",
                      BASH_ENV="file", MPIRUN="other", BLADE_HMAX="1", WHISPER_PARAMS="x")
        with patch.dict(os.environ, values):
            env = jb.environment(self.out)
        self.assertEqual(env["ADFLOW_ROOT"], str(self.out / "scripts"))
        self.assertFalse((values.keys() - {"ADFLOW_ROOT"}) & env.keys())

    def test_plan_is_read_only(self):
        with patch.object(jb, "source_files", return_value={}), patch.object(jb.subprocess, "run") as proc:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                jb.main([str(self.release), "--out", str(self.out)])
            self.assertIn("Plan only", out.getvalue())
        proc.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_gate_inputs_and_log_checks(self):
        grid = self.release / "mesh/LT_nac"
        grid_fixture(grid)
        self.assertEqual(len(jb.grid_files(grid)), 9)
        spec = json.loads((grid / "explicit.json").read_text())
        spec["cowl"]["surfFile"] = "../../other.xyz"
        (grid / "explicit.json").write_text(json.dumps(spec))
        with self.assertRaisesRegex(ValueError, "explicit"):
            jb.grid_files(grid)
        for group, steps in (("fine", range(17)), ("rev", range(1, 24))):
            for k in steps:
                log = grid / "positions" / f"{group}_n{k:02d}" / "overset.log"
                log.parent.mkdir(parents=True)
                if k:
                    angle = 360 - k * (.5 if group == "fine" else 15)
                    (log.parent / "rotate.log").write_text(f"rotated 46 rotor-1 blocks by {angle} deg (29 stator blocks")
                log.write_text("Total number of orphans: 777\nTotal number of orphans: 0\n"
                               "{'R1': 46, 'R2': 0, 'S': 211} blocks per frame\nVolume solution file(s) written\n")
        jb.check_gate(grid)
        rotation = log.parent / "rotate.log"
        record = rotation.read_text()
        rotation.write_text(record.replace("15 deg", "0 deg"))
        with self.assertRaisesRegex(ValueError, "rotor angle"):
            jb.check_gate(grid)
        rotation.write_text(record)
        log.write_text(log.read_text() + "Total number of orphans: 1\n")
        with self.assertRaisesRegex(ValueError, "rev_n23"):
            jb.check_gate(grid)

    def test_gate_uses_copies_only(self):
        grid = self.root / "input"
        grid_fixture(grid)
        stage = self.out / "scripts" / jb.GRID
        data = {jb.CASE / "case.json": b"unchanged"}

        def fake_gate(argv, *, cwd, env, check):
            self.assertEqual(cwd, self.out / "scripts" / jb.CASE)
            self.assertEqual((cwd / env["GRID_DIR"]).resolve(), stage)
            self.assertTrue(check)
            self.assertEqual(set(jb.grid_files(stage)), set(jb.grid_files(grid)))
            (stage / jb.CGNS).write_bytes(b"working copy")

        with patch.object(jb, "source_files", return_value=data), patch.object(jb.shutil, "which", return_value=True), \
             patch.object(jb, "find_spec", return_value=True), patch.object(jb.subprocess, "run", side_effect=fake_gate), \
             patch.object(jb, "check_gate") as gate, contextlib.redirect_stdout(io.StringIO()):
            jb.run(self.release, self.out, execute=True, gate=True, grid_dir=grid)
            gate.assert_called_once_with(stage)
        self.assertEqual((grid / jb.CGNS).read_bytes(), b"placeholder")

    def test_stages_stop_on_failure_and_keep_source(self):
        original = self.release / "scripts" / jb.CASE / "case.json"
        original.parent.mkdir(parents=True)
        original.write_text("original")
        data = {jb.CASE / "case.json": original.read_bytes()}

        def fake_stage(argv, *, cwd, env, check):
            self.assertIn(self.out, cwd.parents)
            self.assertTrue(check)
            copy = Path(env["ADFLOW_ROOT"]) / jb.CASE / "case.json"
            copy.write_bytes(b"new")
            raise jb.subprocess.CalledProcessError(1, argv)

        with patch.object(jb, "source_files", return_value=data), patch.object(jb.shutil, "which", return_value=True), \
             patch.object(jb, "find_spec", return_value=True), patch.object(jb.subprocess, "run", side_effect=fake_stage) as proc:
            with self.assertRaises(jb.subprocess.CalledProcessError), contextlib.redirect_stdout(io.StringIO()):
                jb.run(self.release, self.out, execute=True)
        self.assertEqual(proc.call_count, 1)
        self.assertEqual(original.read_text(), "original")


if __name__ == "__main__":
    unittest.main()
