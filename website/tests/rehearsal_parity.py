"""Compare the synthetic yard in Node 22.18+ and Python. Run from the repo root.

.venv/Scripts/python.exe -B website/tests/rehearsal_parity.py
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import acquisition
import site_coverage


VALID = [
    {},
    dict(camera='mini12', image=True, missed=0),
    dict(camera='mini48', image=False),
    dict(camera='m4e', missed=1, minimum=1),
    dict(height=100, side=45),  # Sole pass skipped, no retained views.
    dict(height=15, side=45, front=50, minimum=1),
    dict(height=15, side=45, front=53, minimum=3, missed=0),  # 195 regions, 40 spots.
    dict(height=100, side=90, front=90, minimum=20),
    dict(crosshatch=True),
    dict(crosshatch=True, height=56, missed=1),  # 15 repeated centers before, 10 after.
    dict(crosshatch=True, height=15, side=90, front=90, minimum=20),
    dict(crosshatch=True, camera='mini48', height=100, front=50, side=60),  # Shorter vertical step.
    dict(crosshatch=True, camera='m4e', height=51.25, front=72.5, side=62.25, missed=1, minimum=8),
    dict(camera='m4e', height=15, side=45, front=50, minimum=20, missed=0),
    dict(camera='mini48', height=29, side=51, front=61, minimum=5, missed=1),
]
INVALID = [
    None, [], 'yard',
    *[dict(camera=x) for x in ('unknown', '__proto__', 'constructor', None, 0)],
    *[dict(minimum=x) for x in (0, 21, False, 1.1, '5', None)],
    *[dict(height=x) for x in (False, 14.99, 100.01, None, 'bad')],
    *[dict(front=x) for x in (49, 91, True)],
    *[dict(side=x) for x in (44, 91, [])],
    *[dict(missed=x) for x in (-1, 3, 1.5, False, '1')],
    *[dict(crosshatch=x) for x in (1, 'no', None)],
]


class RehearsalParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        payload = dict(cases=VALID + INVALID, image=site_coverage.yard_image())
        runner = Path(__file__).with_name('rehearsal_runner.mjs')
        run = subprocess.run(['node', str(runner)], cwd=ROOT, input=json.dumps(payload),
                             encoding='utf-8', stdout=subprocess.PIPE, check=True, timeout=60)
        cls.output = json.loads(run.stdout)

    def test_cameras(self):
        fields = ('name', 'diagonal', 'imageWidth', 'imageHeight', 'interval')
        self.assertEqual(self.output['cameras'], {
            k: {field: v[field] for field in fields} for k, v in acquisition.CAMERAS.items()
        })

    def compare(self, actual, expected, path):
        if isinstance(expected, dict):
            self.assertEqual(actual.keys(), expected.keys(), path)
            for k, v in expected.items():
                self.compare(actual[k], v, f'{path}.{k}')
        elif isinstance(expected, (tuple, list)):
            self.assertEqual(len(actual), len(expected), path)
            for i, v in enumerate(expected):
                self.compare(actual[i], v, f'{path}[{i}]')
        elif isinstance(expected, float):
            self.assertAlmostEqual(actual, expected, delta=1e-12, msg=path)
        elif isinstance(expected, str):
            # Keep large count rasters and JPEGs out of failure logs.
            self.assertTrue(actual == expected, f'{path} differs')
        else:
            self.assertIs(type(actual), type(expected), path)
            self.assertEqual(actual, expected, path)

    def test_synthetic_reviews(self):
        results = self.output['results']
        self.assertEqual(len(results), len(VALID) + len(INVALID))
        for settings, result in zip(VALID, results):
            with self.subTest(settings=settings):
                self.assertNotIn('error', result)
                self.compare(result['review'], site_coverage.practice(settings), 'review')

    def test_rejections(self):
        for settings, result in zip(INVALID, self.output['results'][len(VALID):], strict=True):
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError) as error:
                    site_coverage.practice(settings)
                self.assertEqual(result.get('error'), str(error.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
