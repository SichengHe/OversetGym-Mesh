"""Exercise the wall-field format and mapping without distributing the solution."""
from pathlib import Path
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import jetfoil_04f_surface as wall


class JetFoilSurfaceTests(unittest.TestCase):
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
