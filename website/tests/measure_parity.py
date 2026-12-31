"""Check every synthetic height against the desktop source and both illustrations.

.venv/Scripts/python.exe -B website/tests/measure_parity.py
"""
import hashlib
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import training

PUBLIC = ROOT / 'website' / 'public'


class SyntheticYard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arrays = training.surfaces()

    def test_cell_means_and_volume(self):
        binary = (PUBLIC / 'yard-surfaces.bin').read_bytes()
        self.assertEqual(binary[:4], b'YRD1')
        self.assertEqual(hashlib.sha256(binary).hexdigest(),
                         '5ffbf3e3cfd0c33d7efe574fc0d063c1765cd157d84eb258c53d866b8fc44562')
        actual = np.frombuffer(binary, dtype='<u2', offset=4).reshape(2, 256, 384)
        # Independent strided sum in mm. Each floating-point source pixel
        # contributes equally to exactly one cell on each date.
        for source, stored in zip(self.arrays[:2], actual, strict=True):
            mm = (source.astype(np.float64) - 100) * 1000
            means = sum(mm[j::4, i::4] for j in range(4) for i in range(4)) / 16
            # Different NumPy trigonometry implementations can place a 4x4
            # mean just across a half-mm boundary. Permit one float32 elevation
            # step (~0.00763 mm) in the regenerated source. Check packaged bytes
            # and integrated volumes exactly, independently of this comparison.
            step_mm = float(np.spacing(np.float32(115))) * 1000
            self.assertLessEqual(float(np.abs(means-stored).max()), .5 + step_mm)
            unambiguous = np.abs(means - np.rint(means)) < .5 - step_mm
            np.testing.assert_array_equal(stored[unambiguous], np.rint(means[unambiguous]))
        delta = actual[1].astype(np.int64) - actual[0]
        self.assertEqual(delta[59:162, 75:185].sum() / 6250, 1205.26832)
        self.assertEqual(delta[delta > 0].sum() / 6250, 1442.93376)
        self.assertEqual(delta[delta < 0].sum() / 6250, -501.27168)
        self.assertEqual(delta.sum() / 6250, 941.66208)

    def test_synthetic_images_match_dates(self):
        for earlier, name in [(True, 'synthetic-march.jpg'), (False, 'synthetic-yard.jpg')]:
            with self.subTest(name=name):
                encoded = io.BytesIO()
                training.illustration(self.arrays, earlier=earlier).save(encoded, 'JPEG', quality=88)
                with Image.open(encoded) as expected, Image.open(PUBLIC / name) as actual:
                    self.assertEqual(actual.size, (1536, 1024))
                    # Allow small encoder differences across platforms.
                    diff = np.asarray(actual, dtype=np.float32) - np.asarray(expected)
                    self.assertLess(float(np.abs(diff).mean()), 1)


if __name__ == '__main__':
    unittest.main()
