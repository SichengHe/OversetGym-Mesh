"""Test the temporal Cp transport without requiring the solution archive."""
import gzip
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


@unittest.skipUnless(find_spec("h5py"), "Surface exporter requires h5py")
class CpPassageTests(unittest.TestCase):
    def test_delta_planes_round_trip_with_blank_transitions(self):
        import jetfoil_04f_passage as cp
        rows = np.array([[n*50, -500*n, 3000 if n%2 else cp.BLANK, cp.BLANK if n%3 else -750]
                         for n in range(16)], dtype="<i2")
        with patch.object(cp, "CELLS", rows.shape[1]):
            raw = gzip.decompress(cp.encode(rows))
            self.assertEqual(struct.unpack_from("<4sIII", raw), (b"OCP1", 4, 489, 16))
            planes = np.frombuffer(raw, "u1", offset=16).reshape(15, 2, 4)
            delta = planes.transpose(0, 2, 1).copy().view("<i2")[:, :, 0]
            decoded = np.cumsum(np.vstack((rows[0], delta)), axis=0, dtype="<i2")
            np.testing.assert_array_equal(decoded, rows)
            with self.assertRaises(ValueError):
                cp.encode(rows[:-1])
            with self.assertRaises(ValueError):
                cp.encode(rows.astype(float))


if __name__ == "__main__":
    unittest.main()
