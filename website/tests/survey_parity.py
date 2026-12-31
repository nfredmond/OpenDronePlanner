"""Check synthetic browser sketches against the actual desktop importer and generator.

No KMZ, hardware calls, saved projects, aircraft profiles or real flight records.
"""
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import formats
import planner

# Local synthetic corner offsets on three parts of the ellipsoid. Stay away
# from exact interval multiples when comparing different geodesic libraries.
SITE_A = [[0, 0], [157, 1], [132, 83], [9, 97]]
SITE_B = [[0, 0], [160, 4], [159, 99], [96, 100],
          [97, 31], [65, 32], [63, 99], [1, 104]]


def cases():
    for lon, lat, corners in [(-121, 39, SITE_A), (15, -31, SITE_B), (173, 79, SITE_A)]:
        _, inverse = planner.projection([[lon, lat]])
        boundary = [list(inverse(*xy)) for xy in corners]
        for camera, (angle, cross) in itertools.product(
                ('mini12', 'mini48', 'm4e', 'custom'), ((0, False), (30, True), (180, False))):
            yield dict(name='Synthetic geometry check', camera=camera, angle=angle, crosshatch=cross,
                       boundary=boundary, interval=.5, speed=6.2, height=53.25,
                       front=79, side=72, shutter=800, target=48,
                       focalLength=16, sensorWidth=22, sensorHeight=15, imageWidth=5248)


class SurveyParity(unittest.TestCase):
    def test_browser_to_desktop(self):
        sketches = list(cases())
        runner = Path(__file__).with_name('survey_runner.mjs')
        run = subprocess.run(['node', str(runner)], cwd=ROOT, input=json.dumps(sketches),
                             encoding='utf-8', stdout=subprocess.PIPE, check=True, timeout=60)
        results = json.loads(run.stdout)
        self.assertEqual(len(results), 36)
        for original, web in zip(sketches, results, strict=True):
            with self.subTest(camera=original['camera'], angle=original['angle'],
                              origin=original['boundary'][0]):
                content = json.dumps(web['project']).encode('utf-8')
                imported = formats.import_file('Synthetic.odp.json', content)
                self.assertIsNone(imported['profile'])
                self.assertIsNone(imported['home'])
                self.assertEqual(imported['points'], [])
                self.assertEqual(imported['shapes'], [dict(kind='area', coords=original['boundary'])])
                self.assertNotIn('id', imported)
                mission = planner.generate(imported)
                desktop = planner.review(mission)
                fp, acquisition = desktop['footprint'], desktop['acquisition']
                self.assertFalse(acquisition['timed'])
                self.assertEqual(web['shots'], desktop['photoCount'])
                self.assertAlmostEqual(web['area'], desktop['area'], delta=1e-4)
                self.assertAlmostEqual(web['gsd'], fp['gsd'], places=10)
                self.assertAlmostEqual(web['maxSpacing'], fp['spacing'], places=10)
                self.assertAlmostEqual(web['maxStep'], fp['photoSpacing'], places=10)
                self.assertAlmostEqual(web['limit'], acquisition['speedLimit'], places=10)
                self.assertEqual(web['interval'], acquisition['interval'])
                self.assertAlmostEqual(web['targetPx'], acquisition['targetPixels'], places=10)
                self.assertEqual(web['timedOverlapMet'], original['speed'] <= acquisition['speedLimit'])
                self.assertAlmostEqual(web['blur'], original['speed'] * 100 / original['shutter'] / fp['gsd'])
                # Ignore transit points and pass order, which belong to the desktop router.
                project, _ = planner.projection(original['boundary'])
                frames = [project(p['lon'], p['lat']) for p in mission['points'] if p['action'] == 'takePhoto']
                self.assertEqual(len(frames), len(web['frames']))
                for xy in web['frames']:
                    closest = min(range(len(frames)), key=lambda i: math.dist(xy, frames[i]))
                    self.assertLess(math.dist(xy, frames.pop(closest)), 1e-5)


if __name__ == '__main__':
    unittest.main(verbosity=2)
