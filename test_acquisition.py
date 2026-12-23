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
