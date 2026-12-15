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
                                       ("gust", [], False), ("jetfoil", [], False), ("installed", [], False)):
            scope = load(case, *changes)
            self.assertEqual(scope["cylinder_euler"](), enabled)

    def test_installed_motion_and_walls(self):
        with self.assertRaisesRegex(ValueError, "mach"):
            recipe("installed", "numpy")
        f = load("installed")
        for name in ("cowl", "wing", "tail", "port_inner", "starboard_rim"):
            self.assertTrue(f["has_wall"](name, "installed"))
        for name in ("core", "passage", "background"):
            self.assertFalse(f["has_wall"](name, "installed"))
        q = np.array([[.2, .5, .8]])
        for group in ("fixed", "stator"):
            np.testing.assert_array_equal(f["motion"](f["SETTINGS"], group, q, .25), q)
        np.testing.assert_allclose(f["motion"](f["SETTINGS"], "rotor", q, .25), [[.2, -.8, .5]])

    def test_installed_cap_and_audit_contracts(self):
        f = load("installed")
        with self.assertRaisesRegex(ValueError, "closed contour"):
            f["section_cap"](np.arange(81.).reshape(9, 3, 3), 1)
        with self.assertRaisesRegex(ValueError, "four equal arcs"):
            f["disk_surfaces"](np.zeros((10, 3)))
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            audit = {}
            for name in ("surface", "masks"):
                audit[name] = name+".npz"
                (out / audit[name]).write_bytes(b"data")
                audit[name+"_sha256"] = f["sha"](out / audit[name])
            f["verify_junction_files"](out, audit)
            (out / "masks.npz").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "masks.npz"):
                f["verify_junction_files"](out, audit)

    def test_smooth_centrebody_profiles(self):
        f = load("installed", "streamlined=True")
        p = f["SETTINGS"]
        with self.assertRaisesRegex(ValueError, "tail_exit_radius"):
            f["build"](dict(p, tail_exit_radius=.09), None)
        for body, x0, dx, r0, factor in (("hub", -.308, -.482, .464, 0.),
                                         ("tail", .32, 1.74, .47, 3.)):
            skin, core, *sectors = f["fairing_patches"](body, p["tail_length"])
            for wall in [skin, core, *sectors]:
                s2 = ((wall[..., 0]-x0)/dx)**2
                h2 = np.sum(wall[..., 1:]**2, axis=-1)/r0**2
                np.testing.assert_allclose(s2+h2+factor*s2*h2, 1., rtol=0., atol=2.e-14)
                du, dv = np.diff(wall, axis=0)[:, :-1], np.diff(wall, axis=1)[:-1]
                self.assertTrue((np.linalg.norm(np.cross(du, dv), axis=-1)>0.).all())
            np.testing.assert_allclose(core[len(core)//2, len(core)//2], [x0+dx, 0., 0.], atol=1.e-14)
            self.assertTrue((np.diff(skin[0, :, 0])>0.).all())
            self.assertTrue((np.diff(skin[0, :, 1])*dx<0.).all())
            self.assertGreater(np.ptp(core[..., 0]), 0.)
            self.assertGreater(np.min(skin[0, :, 1]), 0.)

    @unittest.skipUnless(find_spec("cgnsutilities") and find_spec("pyhyp"), "MACH dependencies unavailable")
    def test_smooth_centrebody_seams(self):
        from cgnsutilities.cgnsutilities import Block
        f = load("installed", "streamlined=True")
        p = f["SETTINGS"]
        with tempfile.TemporaryDirectory() as folder:
            blocks = f["build"](p, Path(folder))
        zones = {name: f["motion"](p, g, x, .137) for name, g, x in blocks}
        topo = f["wall_topology"](p, zones)
        self.assertEqual(topo["exact_fairing_seams"], 26)
        self.assertEqual(topo["closed_shells"], 82)
        ends = {n: Block(n, np.array(x.shape[:3], dtype=np.int32), x)
                for n, x in zones.items() if n.startswith(("hub", "tail"))}
        f["_fairing_interfaces"](ends, True)
        self.assertEqual(sum(len(b.B2Bs) for b in ends.values()), 52)
        f["_fairing_interfaces"](ends, False)
        ends["tail"].B2Bs.pop()
        with self.assertRaisesRegex(ValueError, "fairing 1-to-1"):
            f["_fairing_interfaces"](ends, False)
        for name in ("hub_nose_1", "tail_end_4"):
            for k in (3, -1):
                altered = zones[name].copy()
                altered[2, 0, k, 0] += 1.e-10
                with self.assertRaisesRegex(ValueError, "fairing seam"):
                    f["check_fairing_seams"](p, {**zones, name: altered})

    @unittest.skipUnless(find_spec("cgnsutilities") and find_spec("pyhyp"), "MACH dependencies unavailable")
    def test_projected_rotor(self):
        f = load("installed", "rotor_pitch_ratio=1.08")
        p = f["SETTINGS"]
        with tempfile.TemporaryDirectory() as folder:
            for change in (dict(rotor_pitch_ratio=-1.), dict(rotor_pitch_ratio=p["blades"]/2),
                           dict(rotor_stagger_deg=0.)):
                with self.assertRaisesRegex(ValueError, "Projected pitch ratio"):
                    f["build"](dict(p, **change), Path(folder))
            blocks = f["build"](p, Path(folder))
        for phase in (0., .137):
            zones = {n: f["motion"](p, g, x, phase) for n, g, x in blocks}
            topo = f["wall_topology"](p, zones)
            np.testing.assert_allclose(topo["projected_chord_range_deg"], [8.64, 8.64])
            self.assertAlmostEqual(topo["min_projected_overlap_deg"], .64)
            np.testing.assert_allclose(topo["rotor_stagger_range_deg"], [-56.122, -27.454], atol=.001)
            # Directly compare neighbouring chord endpoints along the shaft.
            a, b = (zones[n][:, :, 0] for n in ("rotor_01", "rotor_02"))
            angles = np.unwrap(np.arctan2([b[len(b)//2,:,2], a[0,:,2]],
                                          [b[len(b)//2,:,1], a[0,:,1]]), axis=0)
            np.testing.assert_allclose(np.degrees(angles[1]-angles[0]), .64)
            if find_spec("manifold3d"):
                audit = {}
                skin, gap = f["trimmed_walls"](p, f["installed_shells"](p, zones), zones, audit)
                self.assertEqual(skin.genus(), p["blades"]+p["vanes"])
                self.assertGreater(gap, 0.)
                self.assertGreater(audit["min_adjacent_rotor_blade_distance_m"], .0046)
        with self.assertRaisesRegex(ValueError, "projected pitch"):
            f["wall_topology"](dict(p, rotor_pitch_ratio=1.09), zones)
        shifted = {n: f["rotate"](x, .001) if n.startswith("rotor_45") else x for n, x in zones.items()}
        with self.assertRaisesRegex(ValueError, "azimuthal pitch"):
            f["wall_topology"](p, shifted)

    @unittest.skipUnless(find_spec("cgnsutilities") and find_spec("pyhyp"), "MACH dependencies unavailable")
    def test_installed_assembly(self):
        f = load("installed")
        p = f["SETTINGS"]
        with tempfile.TemporaryDirectory() as folder:
            blocks = f["build"](p, Path(folder))
        self.assertEqual(len(blocks), 3*(p["blades"]+p["vanes"])+51)
        moving = {name for name, group, _ in blocks if group == "rotor"}
        blades = {f"rotor_{i+1:02d}{end}" for i in range(p["blades"]) for end in ("", "_root", "_tip")}
        disks = {f"rotor_drum_{end}_{j}" for end in ("front", "back") for j in range(5)}
        spinner = {"hub"} | {f"hub_{face}_{j}" for face in ("nose", "base") for j in range(5)}
        self.assertEqual(moving, {"rotor_drum", "rotor_ring"} | spinner | disks | blades)
        meta = [dict(name=n, group=g) for n, g, _ in blocks]
        parents = f["component_parents"](p, meta)
        self.assertEqual(parents["rotor_01_tip"], "rotor_01")
        meta[0]["group"] = "fixed"
        with self.assertRaisesRegex(ValueError, "motion groups"):
            f["component_parents"](p, meta)
        walls = {name: x[:, :, 0] for name, _, x in blocks}
        casing = walls["duct"]
        np.testing.assert_allclose(casing[0], casing[-1], atol=1e-12)
        np.testing.assert_allclose(casing[:, 0], casing[:, -1], atol=1e-12)
        throat = np.linalg.norm(casing[:, :, 1:], axis=-1).min()
        self.assertGreater(throat, np.linalg.norm(walls["rotor_01"][:, :, 1:], axis=-1).max())
        ring = np.linalg.norm(walls["rotor_ring"][..., 1:], axis=-1)
        self.assertGreater(throat, ring.max())
        self.assertLess(ring.min(), p["radius"])
        self.assertGreater(ring.max(), p["radius"])
        tail = walls["tail"]/p["radius"]
        self.assertAlmostEqual(np.ptp(tail[..., 0]), p["tail_length"])
        np.testing.assert_allclose(np.linalg.norm(tail[:, -4:, 1:], axis=-1), p["tail_exit_radius"])
        np.testing.assert_allclose(tail[:, 0], walls["stator_drum"][:, -1]/p["radius"], atol=1.e-14)
        self.assertLess(throat, np.linalg.norm(walls["stator_01_tip"][:, :, 1:], axis=-1).min())
        for name, _, grid in blocks:
            self.assertGreater(f["min_quality"](grid), 0., name)
        # Rim displacements now bisect the corner between two wall patches.
        # The reflected cap must still be detected as an inward march.
        cap = dict((n, x) for n, _, x in blocks)["cowl_port"]
        self.assertLess(f["wall_metrics"](cap)["max_wall_angle_deg"], 50.)
        inward = 2*cap[:, :, :1]-cap
        self.assertGreater(f["wall_metrics"](inward)["max_wall_angle_deg"], 130.)
        self.assertLess(f["min_quality"](inward), 0.)

        # Half a drum cell and an arbitrary phase expose cracks hidden at 90 degrees.
        for phase in (0., 1/160, .137):
            zones = {n: f["motion"](p, g, x, phase) for n, g, x in blocks}
            shells = f["installed_shells"](p, zones)
            check = f["wall_topology"](p, zones, shells)
            self.assertLess(check["min_projected_overlap_deg"], 0.)
            np.testing.assert_allclose(check["rotor_stagger_range_deg"], [-23., -23.])
            self.assertEqual(check["closed_shells"], p["blades"]+p["vanes"]+9)
            self.assertEqual(check["open_edges"]+check["nonmanifold_edges"], 0)
            self.assertEqual(check["exact_tip_edges"], {"rotor": 24*p["blades"], "stator": 24*p["vanes"]})
            self.assertEqual(check["conforming_end_caps"], 2*(p["blades"]+p["vanes"]+2))
            self.assertGreater(check["min_rotor_gap_bound_m"], 0.)
            self.assertEqual(check["min_tip_gap_bound_m"], 0.)
            self.assertEqual(check["clearance_surface"], "rotor_ring")
            self.assertGreater(check["min_root_embed_bound_m"], 0.)
            if find_spec("manifold3d"):
                skin, gap = f["trimmed_walls"](p, shells, zones)
                self.assertEqual(len(skin.decompose()), 1)
                self.assertEqual(skin.genus(), p["vanes"]+p["blades"])
                self.assertGreater(gap, check["min_rotor_gap_bound_m"]-1.e-12)
                # In the free-tip variant, removing only the ring must expose
                # all the blade ends. Check their orientation and total area.
                free = dict(p, rotor_ring=False)
                uncapped = {k: x for k, x in zones.items() if k != "rotor_ring"}
                fs = f["installed_shells"](free, uncapped)
                free_check = f["wall_topology"](free, uncapped, fs)
                self.assertGreater(free_check["min_tip_gap_bound_m"], gap)
                skin, free_gap = f["trimmed_walls"](free, fs, uncapped)
                self.assertEqual(skin.genus(), p["vanes"])
                self.assertGreater(free_gap, gap)
                mesh = skin.to_mesh64()
                v, faces = mesh.vert_properties[:, :3], mesh.tri_verts
                for i in range(p["blades"]):
                    rim = zones[f"rotor_{i+1:02d}"][:, -1, 0]
                    points = rim-rim[0]
                    area = np.cross(points[:-1], points[1:]).sum(axis=0)
                    normal = area/np.linalg.norm(area)
                    plane = np.abs((v-rim[0]) @ normal) < 1.e-10*p["radius"]
                    on_tip = plane[faces].all(axis=1)
                    a, b, c = v[faces[on_tip]].transpose(1, 0, 2)
                    projected = np.cross(b-a, c-a) @ normal
                    self.assertTrue(np.all(projected > 0))
                    np.testing.assert_allclose(projected.sum(), np.linalg.norm(area), rtol=1.e-10)

        # A gap smaller than the topology welding tolerance must still fail.
        for row in ("rotor", "stator"):
            key = f"{row}_01_tip"
            damaged = zones.copy()
            damaged[key] = zones[key].copy()
            damaged[key][1, 0, 0, 0] += check["seam_tolerance_m"]*.1
            with self.assertRaisesRegex(ValueError, "tip perimeter"):
                f["wall_topology"](p, damaged)

        # Break only interior k planes, leaving a perfect wall and outer envelope.
        for key in ("rotor_01_tip", "stator_02_root", "wing_starboard", "cowl_port"):
            damaged = dict(zones)
            damaged[key] = zones[key].copy()
            damaged[key][2, 0, 2, 0] += 1.e-7
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "tip perimeter"):
                f["wall_topology"](p, damaged)

        for missing in ("rotor_01_tip", "stator_02_root", "hub_nose_0", "tail_end_4",
                        "wing_starboard", "cowl_port", "port_inner"):
            damaged = zones.copy()
            del damaged[missing]
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "open"):
                f["wall_topology"](p, damaged)
        for damaged, message in (
            (dict(zones, rotor_01_tip=zones["rotor_01_tip"][::-1]), "winding"),
            (dict(zones, hub_nose_copy=zones["hub_nose_0"]), "nonmanifold"),
            (dict(zones, wing_port=zones["wing_port"]+[1.e-6, 0., 0.]), "open"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                f["wall_topology"](p, damaged)
        if find_spec("manifold3d"):
            missing = dict(zones, stator_01_tip=zones["stator_01_tip"]-[0., .05*p["radius"], 0.])
            with self.assertRaisesRegex(ValueError, "OGV tip"):
                f["trimmed_walls"](p, shells, missing)
            detached = dict(zones, rotor_01_tip=zones["rotor_01_tip"]*.9)
            with self.assertRaisesRegex(ValueError, "rotor tip"):
                f["trimmed_walls"](p, shells, detached)
            # A fully closed duct can still leave a tunnel at the plate junction.
            verts, faces = shells["port"]
            with self.assertRaisesRegex(ValueError, "triple junction"):
                f["trimmed_walls"](p, dict(shells, port=(verts+[0., .04*p["radius"], 0.], faces)), zones)
        with self.assertRaisesRegex(ValueError, "unexpected stagger"):
            f["wall_topology"](dict(p, ogv_stagger_deg=-29.), zones)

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
