"""Compare synthetic visits in Node 22.18+ with the desktop WGS 84 calculation.

Run from the repository root with .venv/Scripts/python.exe -B website/tests/visits_parity.py
"""
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from acquisition import GEOD, phone_summary


def illustration(day, north):
    # Same 601 synthetic one-second fixes and common bias as web/src/phone.ts.
    start = datetime(2026, 1, day, 12)
    rows = ['latitude,longitude,time_utc,target,role']
    for i in range(601):
        lat = 39 + north + .0000013*math.cos(i/8) + .000001*math.sin(i/42)
        lon = -121.000010 + .000002*math.sin(i/6)
        stamp = (start + timedelta(seconds=i)).isoformat(timespec='milliseconds')
        rows.append(f'{lat:.8f},{lon:.8f},{stamp}Z,SYNTHETIC-01,scouting')
    return '\n'.join(rows)


def radial(lat, lon, meters):
    lines = ['latitude,longitude', f'{lat},{lon}']
    for azimuth in (15, 95, 230, 350):
        x, y, _ = GEOD.fwd(lon, lat, azimuth, meters)
        lines.append(f'{y},{x}')
    return '\n'.join(lines)


HEADER = 'latitude,longitude\n'
PLAIN = HEADER + '39,-121\n39.00001,-121'
LOGGER = ('\ufefftarget,time_utc,LATITUDE, Longitude ,device_estimate_m,notes\r\n'
          '001,2026-01-10T15:59:00-08:00,39,-121,1,"two,\nlines"\r\n'
          '\r\n001,2026-01-10 23:59:00.750001Z,39.00001,-121,99,\r\n'
          '001,2026-01-11T00:00:00.50Z,39,-121,2,\r\n')
LATER = LOGGER.replace('01-11', '01-12').replace('01-10', '01-11')
MICRO = ('latitude,longitude,time_utc\n0,0,2026-01-10T23:59:59.999999Z\n'
         '0,0,2026-01-11T01:00:00+01:00')
KNOWN = dict(latitude=39, longitude=-121)
LIMIT = HEADER + '39,-121\n'*50000
EXACT = HEADER + '0,0\n0,0\n'
VALID = [
    dict(csv=illustration(1, .000020), reference=KNOWN, repeat=illustration(2, .000021)),
    dict(csv=LOGGER, reference=dict(latitude='39', longitude='-121'), repeat=LATER),
    dict(csv=LOGGER, repeat=LATER.replace('39.00001', '39')),
    dict(csv=LOGGER.replace('001,2026', '"Aé, ""01""",2026')),
    dict(csv=LOGGER.replace('001,2026', '📍'*80+',2026')),
    dict(csv=LOGGER.replace('2026', '1960')),
    dict(csv=LOGGER.replace('2026', '0001')),
    dict(csv=MICRO, repeat=MICRO.replace('10T23:59:59.999999', '11T00:00:00.000001')
                               .replace('01:00:00+', '01:00:00.000002+')),
    dict(csv=PLAIN, reference=None, repeat=None),
    dict(csv=LIMIT, repeat=PLAIN),
    dict(csv=PLAIN, repeat=LOGGER),
    dict(csv=HEADER+'39,-121\n'*1200),
    dict(csv='longitude,latitude\n179.99999,0\n-179.99999,0', reference=dict(latitude=0, longitude=-180)),
    dict(csv=HEADER+'0,180\n0,-180\n0,-180', repeat=HEADER+'0,-179.99999\n0,179.99999'),
    dict(csv=HEADER+'90,10\n90,-150'),
    dict(csv=HEADER+'-90,-35\n-89.9999,150'),
    dict(csv=HEADER+'+3.9e1,-1_21.\n39.,-121'),
    dict(csv=HEADER+'٣٩,-121\n３９,-121'),
    dict(csv=EXACT + '\n'*(4_000_000-len(EXACT))),
    dict(csv='latitude,longitude,note\n0,0,'+'a'*131072+'\n0,0,'),
    *[dict(csv=radial(lat, lon, 999.9999), reference=dict(latitude=lat, longitude=lon))
      for lat, lon in [(0, 0), (39, -121), (-55, 179.99999), (89.999, 65), (-89.999, -10)]],
]
INVALID = [
    *[dict(csv=s) for s in (None, 123, [], '', HEADER, 'latitude,lon\n0,0\n0,0',
                            'latitude,longitude, LATITUDE \n0,0,0\n0,0,0', HEADER+'0,0',
                            'latitude,longitude\n39,"-121', HEADER+'39,"-121" ',
                            'latitude,longitude\r39,-121\r39,-121', LIMIT+'39,-121',
                            EXACT+' '*4_000_000, HEADER+'0,'+'0'*131073+'\n0,0',
                            radial(39, -121, 1000.0001), HEADER+'0,0\n0,180')],
    *[dict(csv=HEADER+'39,-121\n'+s) for s in ('nan,1', 'inf,1', '-91,0', '39,181', '39,0',
                                               ',2', '39,', '39,-121,0', '39', '0x27,-121')],
    *[dict(csv=LOGGER.replace('001,2026', target+',2026', 1))
      for target in ('', '1', 'Aé', 'A\ufffd', 'A\tB', 'a'*81, 'A\u200bB')],
    *[dict(csv=LOGGER.replace('2026-01-10 23:59:00.750001Z', stamp)) for stamp in (
        '', '2026-02-29T12:00:00Z', '2026-01-10T24:00:00Z', '2026-01-10T23:59:00Z',
        '2026-01-10T23:58:59Z', '2026-01-10T23:59:10', '2026-01-10T23:59:59+00:60',
        '2026-01-10T23:59:10.0000001Z', '0001-01-01T00:00:00+01:00')],
    *[dict(csv=PLAIN, reference=r) for r in ([], False, {}, 'bad', dict(latitude=39, longitude=''),
                                            dict(latitude=True, longitude=-121),
                                            dict(latitude=42, longitude=-121))],
    *[dict(csv=LOGGER, repeat=s) for s in (LOGGER, LATER.replace('001,2026', '1,2026'), '',
                                          LOGGER.replace('2026','2025'), PLAIN+'\n39,-121')],
    dict(csv=PLAIN, repeat=PLAIN.replace('-121','-121.0')),
    dict(csv=MICRO, repeat=MICRO.replace('10T23:59:59.999999', '11T00:00:00')
                               .replace('01:00:00+', '01:00:00.000001+')),
    dict(csv=PLAIN, repeat=EXACT),
    dict(csv=PLAIN, repeat=EXACT, reference=KNOWN),
]


def desktop(settings):
    return phone_summary(settings['csv'], settings.get('reference'), settings.get('repeat'))


class VisitParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = Path(__file__).with_name('visits_runner.mjs')
        run = subprocess.run(['node', str(runner)], cwd=ROOT, input=json.dumps(VALID+INVALID),
                             encoding='utf-8', stdout=subprocess.PIPE, check=True, timeout=60)
        cls.output = json.loads(run.stdout)

    def compare(self, actual, expected, path):
        if isinstance(expected, dict):
            self.assertEqual(actual.keys(), expected.keys(), path)
            for key, value in expected.items():
                self.compare(actual[key], value, f'{path}.{key}')
        elif isinstance(expected, list):
            self.assertEqual(len(actual), len(expected), path)
            for i, value in enumerate(expected):
                self.compare(actual[i], value, f'{path}[{i}]')
        elif isinstance(expected, float):
            if path.endswith('Seconds'):
                self.assertEqual(actual, expected, path)
            elif path.endswith('.longitude'):
                self.assertAlmostEqual(math.remainder(actual-expected, 360), 0, delta=1e-8, msg=path)
            else:
                tolerance = 1e-10 if path.endswith('.latitude') else 1e-6  # degrees or meters
                self.assertAlmostEqual(actual, expected, delta=tolerance, msg=path)
        else:
            self.assertIs(type(actual), type(expected), path)
            self.assertEqual(actual, expected, path)

    def test_synthetic_visits(self):
        self.assertEqual(len(self.output), len(VALID)+len(INVALID))
        for i, settings in enumerate(VALID):
            with self.subTest(case=i):
                self.assertNotIn('error', self.output[i])
                self.compare(self.output[i]['visit'], desktop(settings), 'visit')

    def test_rejections(self):
        for i, settings in enumerate(INVALID):
            with self.subTest(case=i):
                with self.assertRaises(ValueError) as error:
                    desktop(settings)
                self.assertEqual(self.output[len(VALID)+i].get('error'), str(error.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
