"""Synthetic planning, metadata and scouting examples. No hardware."""
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from planner import DEFAULTS, review, waypoint
from acquisition import phone_summary, CAMERAS
from imagery import dji_position, metadata, audit


class FieldTests(unittest.TestCase):
    def test_camera_geometry_timing_and_nadir_visibility(self):
        s = {**DEFAULTS, **CAMERAS['mini12'], 'cameraModel': 'mini12'}
        m = dict(settings=s, points=[waypoint([-121,39], s), waypoint([-121,39.0001],s)],
                 targets=[dict(lon=-121,lat=39,role='check'),dict(lon=-121,lat=39.1,role='control')])
        r = review(m)
        self.assertAlmostEqual(r['footprint']['gsd'],2.074,delta=.01)
        self.assertEqual(r['acquisition']['targetViews'],[2,0])
        self.assertEqual(r['acquisition']['coverage'][0][:2],[-121,39])
        self.assertAlmostEqual(r['acquisition']['coverage'][0][2],r['footprint']['height']/2)
        self.assertIsNone(r['acquisition']['motionPixels'])
        s.update(CAMERAS['mini48'], cameraModel='mini48', straight=False, interval=.5)
        q = review(m)
        self.assertAlmostEqual(q['footprint']['gsd'],r['footprint']['gsd']/2)
        self.assertAlmostEqual(q['acquisition']['speedLimit'],q['footprint']['photoSpacing']/5)
        self.assertAlmostEqual(q['acquisition']['motionPixels'],.35/q['footprint']['gsd'])
        m['points'][0].update(gimbal=-65)
        self.assertEqual(review(m)['acquisition']['targetViews'],[1,0])
        m['points'][1].update(alt=70,ground=155)
        s.update(terrain=True,homeElevation=100)
        self.assertAlmostEqual(review(m)['acquisition']['routeGsd'][0],q['footprint']['gsd']/4)
        m['points'][1]['ground']=None
        self.assertIsNone(review(m)['acquisition']['routeGsd'])
        self.assertEqual(review(m)['acquisition']['coverage'],[])
        self.assertRaises(ValueError,review,{**m,'targets':[dict(lon=float('nan'),lat=39,role='control')]})

    def test_repeated_shots_do_not_suppress_target_warning(self):
        s = {**DEFAULTS, **CAMERAS['mini12'], 'cameraModel': 'mini12'}
        points = [waypoint([-121,39+delta],s) for delta in (0,.00000001,-.00000001)]
        points[1]['alt'] = 80
        m = dict(settings=s,points=points,targets=[dict(lon=-121,lat=39.0003,role='check')])
        r = review(m)
        self.assertEqual(r['acquisition']['nadirPhotos'],3)
        self.assertEqual(r['acquisition']['targetViews'],[1])
        self.assertEqual(len(r['acquisition']['coverage']),1)
        self.assertAlmostEqual(r['acquisition']['coverage'][0][2],r['footprint']['height']*2/3)
        self.assertTrue(any('fewer than three' in w for w in r['warnings']))
        m['targets'][0]['lat'] = 39
        self.assertEqual(review(m)['acquisition']['targetViews'],[1])

    def test_phone_bias_and_wrap(self):
        v=phone_summary('latitude,longitude\n'+('39,-121\n'*1200))
        self.assertEqual((v['count'],v['distinct'],v['radius95'],v['role']),(1200,1,0,'scouting'))
        self.assertIsNone(v['accuracy'])
        v=phone_summary('longitude,latitude\n179.99999,0\n-179.99999,0')
        self.assertAlmostEqual(v['drift'],2.2264,places=3)
        self.assertAlmostEqual(abs(v['longitude']),180)
        example='latitude,longitude\n'+('39.000020,-121.000010\n'*1024)
        revisit='latitude,longitude\n39.00001,-121\n39.00001,-121\n'
        r=phone_summary(example,dict(latitude=39,longitude=-121),revisit)
        self.assertAlmostEqual(r['radius95'],0.,places=7)
        self.assertAlmostEqual(r['reference']['distance'],2.38,delta=.02)
        self.assertAlmostEqual(r['running'][0]['distance'],r['running'][-1]['distance'])
        self.assertEqual(r['running'][-1]['count'],1024)
        self.assertLess(r['reference']['east'],0)
        self.assertGreater(r['reference']['north'],2)
        self.assertGreater(r['repeat']['distance'],1)
        self.assertIsNone(r['accuracy'])
        with self.assertRaisesRegex(ValueError,'over 1 km'):
            phone_summary(example,dict(latitude=42,longitude=-121))
        for line in ['nan,1','100,1',',2','39,1','39,-121,0']:
            with self.assertRaises(ValueError):
                phone_summary('latitude,longitude\n39,-121\n'+line)

    def test_phone_logger_visit(self):
        # Synthetic logger rows include a long pause and unequal reported uncertainties.
        csv = ('\ufefflatitude,longitude,time_utc,device_estimate_m,target,role\r\n'
               '0,0,2026-01-10T23:59:00.000Z,2,001,scouting\r\n'
               '0,.00001,2026-01-10T23:59:00.750Z,99,001,scouting\r\n'
               '0,.00002,2026-01-11T00:00:00.500Z,1,001,scouting\r\n')
        other = csv.replace('2026-01-11','2026-01-12').replace('2026-01-10','2026-01-11')
        visit = phone_summary(csv, dict(latitude=0, longitude=.00002), other)
        self.assertEqual(visit['target'], '001')
        self.assertEqual(visit['timing']['elapsedSeconds'], 60.5)
        self.assertEqual(visit['timing']['longestGapSeconds'], 59.75)
        self.assertAlmostEqual(visit['longitude'], .00001, places=10)
        self.assertEqual([v['elapsedSeconds'] for v in visit['running']], [0,.75,60.5])
        self.assertAlmostEqual(visit['running'][1]['fromFirstM'], .55659745, places=6)
        self.assertAlmostEqual(visit['running'][1]['distance'], 1.66979236, places=6)
        self.assertAlmostEqual(visit['running'][-1]['distance'], visit['reference']['distance'])
        self.assertEqual(visit['running'][-1]['shift'], 0)
        self.assertEqual(visit['repeat']['gapSeconds'], 86400-60.5)
        self.assertEqual(visit['repeat']['target'], '001')
        self.assertEqual(visit['repeat']['distinct'], 3)
        self.assertEqual(visit['repeat']['timing']['longestGapSeconds'], 59.75)
        self.assertAlmostEqual(visit['repeat']['distance'], 0)
        self.assertIsNone(visit['accuracy'])
        self.assertEqual(visit['role'], 'scouting')

    def test_phone_target_identity_and_clocks(self):
        csv = ('target,time_utc,latitude,longitude\n'
               'S01,2026-01-10T08:00:00-08:00,39,-121\n'
               'S01,2026-01-10T16:01:00Z,39.00001,-121\n')
        self.assertEqual(phone_summary(csv)['timing']['elapsedSeconds'], 60)
        for value in ('', 'S02', 's01'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'target'):
                phone_summary(csv.replace('S01', value, 1))
        for value in ('', '2026-02-29T00:00:00Z', '2026-01-10T16:00:00Z',
                      '2026-01-10T24:00:00Z', '2026-01-10T16:60:00Z', '2026-01-10T16:01:60Z',
                      '2026-01-10T15:59:59Z','2026-01-10T16:01:00', '2026-01-10T16:01:00+00:60'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'time_utc'):
                phone_summary(csv.replace('2026-01-10T16:01:00Z', value))
        later = csv.replace('01-10', '01-11')
        repeated = later.replace('39.00001', '39')
        self.assertEqual(phone_summary(csv,repeat=repeated)['repeat']['distinct'],1)
        self.assertEqual(phone_summary(csv.replace('S01','Aé'))['target'],'Aé')
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            phone_summary(csv.replace('S01','A\ufffd'))
        with self.assertRaisesRegex(ValueError, 'target changes'):
            phone_summary(csv.replace('S01','Aé',1).replace('S01','Aè'))
        with self.assertRaisesRegex(ValueError,'Target IDs differ'):
            phone_summary(csv, repeat=later.replace('S01','S1'))
        for wrong in (csv, csv.replace('08:00','08:01',1).replace('16:01','16:02'),
                      csv.replace('01-10','01-09')):
            with self.assertRaisesRegex(ValueError, 'return visit must start after'):
                phone_summary(csv, repeat=wrong)
        with self.assertRaisesRegex(ValueError, 'CSV quoting'):
            phone_summary('latitude,longitude\n39,"-121')

    def test_phone_unknown_times_and_repeated_fixes(self):
        csv = 'latitude,longitude\n'+('39,-121\n'*50000)
        v = phone_summary(csv, repeat='latitude,longitude\n39.00001,-121\n39,-121\n')
        self.assertIsNone(v['timing'])
        self.assertIsNone(v['target'])
        self.assertIsNone(v['repeat']['gapSeconds'])
        self.assertIsNone(v['repeat']['target'])
        self.assertEqual(v['distinct'],1)
        self.assertLessEqual(len(v['running']), 77)
        self.assertEqual(v['running'][-1]['count'], 50000)
        for item in v['running']:
            self.assertIsNone(item['elapsedSeconds'])
            self.assertNotIn('distance',item)
            # The WGS 84 inverse on identical inputs can return a sub-nanometer
            # distance on Apple Silicon. Keep the bound in meters.
            self.assertAlmostEqual(item['fromFirstM'], 0, delta=1e-9)
        with self.assertRaisesRegex(ValueError,'identical'):
            phone_summary(csv, repeat=csv.replace('-121','-121.0'))
        with self.assertRaisesRegex(ValueError, '50,000'):
            phone_summary(csv+'39,-121\n')

    def test_photo_metadata_and_duplicate_audit(self):
        self.assertEqual(dji_position(b'drone:RtkFlag="50" drone:RtkStdHgt="0.02969"'),
                         {'RtkFlag':50,'RtkStdHgt':.02969})
        self.assertEqual(dji_position(b'untrusted-drone:RtkFlag="100"'),{})
        observed=audit([dict(name='synthetic.jpg',kind='photo',sha256='synthetic',telemetry={'RtkStdHgt':.03})])
        self.assertEqual(observed['reportedRanges']['RtkStdHgt'],[.03,.03,1])
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'synthetic.jpg'
            ex=Image.Exif()
            ex[274]=6
            ex[34665]={36867:'2026:01:01 12:03:04',37386:12,33434:.001}
            Image.new('RGB',(50,30)).save(f,exif=ex)
            result=metadata(f)
            self.assertEqual(result['captured'],'2026:01:01 12:03:04')
            self.assertEqual(result['orientation'],6)
            self.assertAlmostEqual(result['exposure'],.001)
        tags=dji_position(b'drone-dji:RtkFlag="50" drone-dji:RtkStdHgt="0.034"')
        self.assertEqual(tags,{'RtkFlag':50,'RtkStdHgt':.034})
        photo={'kind':'photo','sha256':'synthetic',**result,'telemetry':tags}
        a=audit([{**photo,'name':name} for name in ['File.JPG','file.dng']])
        self.assertEqual(a['pairedRaw'],['file.dng'])
        self.assertEqual(a['duplicates'],1)
