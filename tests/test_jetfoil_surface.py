"""Exercise the wall-field format and mapping without distributing the solution."""
import json
from pathlib import Path
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import jetfoil_04f_surface as wall


class JetFoilSurfaceTests(unittest.TestCase):
    def test_patch_strips_cover_each_cell_and_share_nodes(self):
        x, z = np.indices((4, 4))
        xyz = np.stack([x, x * z, z], axis=2).astype("<f4")
        cells = np.arange(54, dtype="<f4").reshape(3, 3, 6)
        strips = [(xyz[:, :2], cells[:, :1]),
                  (xyz[:2, 1:], cells[:1, 1:]),
                  (xyz[1:, 1:], cells[1:, 1:])]
        nodes, data = wall.stitch(strips, 4, 4)
        np.testing.assert_array_equal(nodes, xyz)
        np.testing.assert_array_equal(data, cells)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            wall.stitch(strips[:-1], 4, 4)
        with self.assertRaisesRegex(ValueError, "order"):
            wall.stitch(strips + strips[:1], 4, 4)
        bad = strips[-1][0].copy()
        bad[0, -1, 2] += 0.001
        with self.assertRaisesRegex(ValueError, "Discontinuous"):
            wall.stitch(strips[:-1] + [(bad, strips[-1][1])], 4, 4)

    def test_junction_geometry_repeats_but_solution_does_not(self):
        x, y = np.indices((3, 2))
        xyz = np.stack([x + 1, y, x * 0], axis=2).astype("<f4")
        instances = []
        for k, (c, s) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
            nodes = xyz @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
            cells = np.zeros((2, 1, 6))
            cells[:, 0, 1] = [2*k, 2*k + 1]
            cells[..., 0] = 1 + 0.7 * wall.MACH**2 * cells[..., 1]
            cells[..., 5] = 1
            instances.append((nodes, cells))
        instances[2][1][0, 0, 5] = -2
        groups = [("hub", "Root", instances), ("plates", "End", [instances[1]])]
        data = wall.pack_joins(groups)
        magic, size = struct.unpack_from("<4sI", data)
        self.assertEqual((magic, size % 4), (b"OGJ1", 0))
        self.assertEqual(json.loads(data[8:8 + size]),
                         [["hub", "Root", 3, 2, 4], ["plates", "End", 3, 2, 1]])
        coords = np.frombuffer(data, dtype="<f4", count=2 * xyz.size, offset=8 + size)
        np.testing.assert_array_equal(coords.reshape(2, 3, 2, 3), [xyz, instances[1][0]])
        pos = 8 + size + coords.nbytes
        self.assertEqual(struct.unpack_from("<4sI", data, pos), (b"OGF1", 10))
        self.assertEqual(len(data), pos + 8 + 10 * 8)
        self.assertEqual(struct.unpack_from("<i", data, pos + 8 + 4*4)[0], wall.MISSING)
        self.assertEqual(struct.unpack_from("<10h", data, pos + 8 + 40),
                         (0, 50, 100, 150, 0, 250, 300, 350, 100, 150))
        instances[1][0][1, 1, 2] += 1e-5
        with self.assertRaisesRegex(ValueError, "Root copy 1"):
            wall.pack_joins(groups)

    def test_asymmetric_rind_and_axis_order(self):
        a = np.arange(30).reshape(5, 6)
        cells = wall.trim(a, (1, 2, 2, 0), (3, 3))
        np.testing.assert_array_equal(cells, a[2:, 1:4].T)
        with self.assertRaisesRegex(ValueError, "Cell count"):
            wall.trim(a, (1, 2, 2, 0), (3, 4))

    def test_coincident_drum_quads_keep_their_own_patch_data(self):
        x, y = np.indices((4, 3))
        xyz = np.stack([x, y, x * 0], axis=2).astype(float)
        a, b = xyz[:3], xyz[1:]
        first = np.arange(24).reshape(2, 2, 6)
        second = first + 100
        patches = [(b, second), (a, first)]
        mapped = wall.match_walls([a, b], patches)
        np.testing.assert_array_equal(mapped, np.concatenate([first, second]).reshape(-1, 6))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            wall.match_walls([a, a], [(a, first)])
        with self.assertRaisesRegex(ValueError, "same viewer"):
            wall.match_walls([a, b], patches + [(a, first)])
        shifted = b.copy()
        shifted[-1, -1, 2] = 1e-4
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            wall.match_walls([a, b], [(a, first), (shifted, second)])

    def test_binary_columns_units_mask_and_overflow(self):
        rows = np.full((5, 6), np.nan)
        rows[:, 5] = [1, -1, 0, -2, -4]
        rows[:2, 1] = [-2, 3]
        rows[:2, 0] = 1 + 0.7 * wall.MACH**2 * rows[:2, 1]
        rows[:2, 2:5] = [[0.3, 0, -0.4], [0, 0, -1.8]]
        data = wall.pack(rows)
        self.assertEqual(struct.unpack("<4sI5i5h5H", data),
                         (b"OGF1", 5, -188, 281, -2147483648, -2147483648, -2147483648,
                          -100, 150, 0, 0, 0, 15000, 54000, 0, 0, 0))
        rows[0, 2] = 3
        with self.assertRaisesRegex(ValueError, "range"):
            wall.pack(rows)
        rows[0, 0] = 1.5
        with self.assertRaisesRegex(ValueError, "freestream"):
            wall.pack(rows)


if __name__ == "__main__":
    unittest.main()
