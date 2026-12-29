"""Synthetic camera files and geometry only. No USB, engine or map service."""
import base64
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

import capture_spacing as review
import imagery
import test_server
from acquisition import GEOD


def frame(i, **fields):
    x, y, _ = GEOD.fwd(-121, 39, 90, i*6)
    return dict(dict(name=f'synthetic-{i}.jpg', kind='photo', sha256=str(i), width=8064, height=6048,
                     orientation=1, camera='FC8482', product='Mini4 Pro', make='DJI', focalLength=6.72,
                     captured=f'2026:01:01 10:05:{i*2:02d}', gps=[x, y],
                     telemetry=dict(GimbalPitchDegree=-90, GimbalYawDegree=0,
                                    GimbalRollDegree=0, RelativeAltitude=11.9)), **fields)


def review_set(files, **params):
    return review.review(dict(files=files), dict(files=len(files), **params))


def pixels(model):
    with Image.open(io.BytesIO(base64.b64decode(model['png']))) as im:
        return np.array(im)


class CameraReview(unittest.TestCase):
    def test_plan_locations_are_nearest_not_assigned_exposures(self):
        files = [frame(0), frame(2), frame(3, gps=None), frame(4, camera='other'),
                 frame(5), frame(6, sha256='0')]
        points = [dict(lon=f['gps'][0], lat=f['gps'][1], action='takePhoto')
                  for f in map(frame, (0, 1, 2, 4, 6))]
        points[1]['action'] = 'none'
        c = dict(files=files, mission=dict(points=points),
                 excludedPhotos=[dict(name=files[4]['name'])])
        body = dict(files=len(files))
        self.assertNotIn('comparison', review.review(c, body))
        result = review.review(c, body | dict(comparePlan=True))
        plan = result['comparison']
        self.assertEqual((plan['positioned'], plan['distinct']), (2, 2))
        self.assertAlmostEqual(plan['medianM'], 6, places=5)
        self.assertEqual(plan['pairs'], 2)
        self.assertAlmostEqual(plan['spacingM'], 12, places=5)
        rows = plan['rows']
        self.assertEqual([r['waypoint'] for r in rows], [5, 4, 1, 3])
        self.assertAlmostEqual(rows[0]['meters'], 24, places=5)
        self.assertEqual(rows[0]['name'], files[1]['name'])
        self.assertEqual(rows[0]['position'], frame(6)['gps'])
        self.assertEqual([r['uses'] for r in rows], [3, 3, 1, 3])
        self.assertEqual(rows[-1]['meters'], 0)
        other = review.review(c, body | dict(group=result['choices'][1]['key'], comparePlan=True))
        self.assertEqual(other['comparison']['positioned'], 1)
        self.assertEqual(other['comparison']['rows'][0]['name'], files[3]['name'])

    def test_nearest_across_dateline_and_invalid_comparisons(self):
        origin = [179.99998, 80]
        plan = dict(points=[dict(lon=origin[0], lat=origin[1], action='takePhoto')])
        a, b = frame(1, gps=[-179.99999, 80]), frame(2, gps=[179.9997, 80])
        row = review.plan_comparison(plan, [a, b])['rows'][0]
        self.assertEqual(row['name'], a['name'])
        self.assertAlmostEqual(row['meters'], GEOD.inv(*origin, *a['gps'])[2], places=7)
        for bad in (None, [0], [True, 0], [float('nan'), 34], [120, 90], ['1', '2']):
            with self.assertRaisesRegex(ValueError, 'No photo positions'):
                review.plan_comparison(plan, [frame(0, gps=bad)])
        for bad in (None, {}, dict(points=[dict(action='none')]),
                    dict(points=[dict(action='takePhoto', lon=200, lat=0)])):
            with self.assertRaises(ValueError):
                review.plan_comparison(bad, [a])
        with self.assertRaisesRegex(ValueError, '5,000'):
            review.plan_comparison(plan, [a] * 5001)

    def test_repeated_fixes_and_transit_breaks(self):
        first, second = frame(0), frame(1, gps=frame(0)['gps'])
        pt = dict(action='takePhoto', lon=-121, lat=39)
        plan = dict(points=[pt, dict(action='none'), pt])
        result = review.plan_comparison(plan, [second, first])
        self.assertEqual((result['positioned'], result['positions'], result['distinct']), (2, 1, 1))
        self.assertEqual([row['name'] for row in result['rows']], [first['name']] * 2)
        self.assertEqual(result['pairs'], 0)
        self.assertIsNone(result['spacingM'])

    def test_observed_fields_and_private_labels(self):
        exif = Image.Exif()
        exif[271] = 'DJI'
        exif[272] = 'FC8482'
        exif[34665] = {36867: '2026:01:02 03:04:05', 37521: '051', 36881: '-07:00'}
        out = io.BytesIO()
        Image.new('RGB', (64, 48)).save(out, 'JPEG', exif=exif)
        tags = (b'drone-dji:ProductName="Mini4 Pro" drone-dji:RelativeAltitude="+21.800" '
                b'drone-dji:AltitudeType="GpsFusionAlt" drone-dji:ShutterType="Electronic" '
                b'drone-dji:GimbalYawDegree="-61.60" drone-dji:GimbalPitchDegree="-90" '
                b'drone-dji:GimbalRollDegree="+0.0" drone-dji:SerialNumber="synthetic-private"')
        data = out.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'synthetic.jpg'
            path.write_bytes(data[:2]+b'\xff\xe1'+(len(tags)+2).to_bytes(2, 'big')+tags+data[2:])
            info = imagery.metadata(path)
        self.assertEqual((info['make'], info['product'], info['shutter']), ('DJI','Mini4 Pro','Electronic'))
        self.assertEqual((info['altitudeType'], info['timeOffset']), ('GpsFusionAlt','-07:00'))
        self.assertEqual(review.camera_time(info).microsecond, 51000)
        self.assertEqual(info['telemetry']['GimbalYawDegree'], -61.6)
        self.assertNotIn('synthetic-private', json.dumps(info))
        self.assertIsNone(review.pose_problem(dict(info, gps=[-121,39])))
        self.assertEqual(imagery.camera_labels(b'bad-drone:ProductName="Mini4 Pro"'), {})

    def test_unambiguous_sequence_and_gap(self):
        files = [frame(i) for i in (9, 1, 4, 0, 3, 2)]
        result = review_set(files)
        self.assertEqual(result['timed'], 5)
        self.assertEqual(result['seconds'], 2)
        self.assertAlmostEqual(result['meters'], 6, places=5)
        self.assertEqual(result['flagged'], 1)
        gap = result['gaps'][0]
        self.assertEqual((gap['first'],gap['second']), ('synthetic-4.jpg','synthetic-9.jpg'))
        self.assertTrue(gap['timeGap'] and gap['distanceGap'])
        self.assertEqual(result['choices'][0]['diagonal'], 82.1)
        self.assertIsNone(review_set([frame(0,make='')])['choices'][0]['diagonal'])
        self.assertFalse(review_set(files[:4])['gaps'])

    def test_ties_and_clock_boundaries_do_not_invent_order(self):
        files = [frame(0), frame(1), frame(2,captured=frame(1)['captured']), frame(3), frame(4,gps=None),
                 frame(5,timeOffset='-08:00'), frame(6,captured='2026:01:02 10:06:12'),
                 frame(7,captured='2026:02:30 10:06:12'), frame(8,subsecond='bad')]
        result = review_set(files)
        self.assertEqual((result['tied'], result['unknownTime'], result['sessions']), (2,2,3))
        self.assertEqual((result['timed'], result['located'], result['seconds']), (1,0,2))
        self.assertIsNone(result['meters'])
        self.assertEqual(review_set([frame(0),frame(1, captured=frame(0)['captured'], subsecond='5')])['seconds'], .5)

    def test_exclusions_camera_groups_and_omissions(self):
        files = [frame(0), frame(1, name='synthetic-0.dng'), frame(2, sha256='0'), frame(3),
                 frame(4, inspection=dict(state='unreadable')), frame(5, checkEnding=True),
                 frame(6, width=4032, height=3024), frame(7, checkEnding=True, inspection=dict(state='decoded'))]
        c = dict(files=files, reviewRevision='fixed', excludedPhotos=[files[3]])
        with self.assertRaisesRegex(ValueError,'selection changed'):
            review.review(c,dict(files=len(files)))
        body = dict(files=len(files), reviewRevision='fixed')
        result = review.review(c,body)
        self.assertEqual(result['skipped'], dict(duplicate=1,pairedRaw=1,excluded=1,warnings=2))
        self.assertEqual(result['decoded'],1)
        self.assertEqual(result['names'],[files[0]['name'],files[7]['name']])
        group = result['choices'][1]['key']
        self.assertEqual(review.review(c,body|dict(group=group))['names'],[files[6]['name']])
        with self.assertRaisesRegex(ValueError,'current camera'):
            review.review(c,body|dict(group='missing'))
        self.assertFalse(review.review(dict(files=[files[4]]),dict(files=1))['choices'])

    def test_footprint_orientation_map_counts_and_explicit_height(self):
        f = frame(0)
        self.assertNotIn('model',review_set([f]))
        for params in ({}, dict(diagonal=80), dict(agl=12), dict(diagonal=80,agl=0), dict(diagonal=180,agl=12)):
            with self.assertRaises(ValueError):
                review_set([f],model=params)
        model = dict(agl=60,diagonal=90)
        result = review_set([f],model=model)['model']
        self.assertAlmostEqual(result['width'],96)
        self.assertAlmostEqual(result['depth'],72)
        self.assertAlmostEqual(result['cmPerPixel'],9600/8064)
        a,b,c,d = result['footprints'][0]['corners']
        self.assertLess(a[0],b[0])
        self.assertGreater(a[1],d[1])
        self.assertAlmostEqual(GEOD.inv(*a,*b)[2],96,places=5)
        self.assertAlmostEqual(GEOD.inv(*d,*a)[2],72,places=5)
        self.assertEqual(pixels(result)[270,360].tolist(),[225,134,33,176])
        g = frame(1,gps=f['gps'],telemetry=f['telemetry']|dict(GimbalYawDegree=90))
        east = review_set([g],model=model)['model']['footprints'][0]['corners']
        self.assertGreater(east[0][1],east[1][1])
        self.assertGreater(east[0][0],east[3][0])
        both = review_set([f,g],model=model)['model']
        data = pixels(both)
        self.assertEqual(data[360,360].tolist(),[247,203,101,190])
        self.assertEqual(data[10,10,3],0)
        self.assertEqual(data[360,15,3],176)

    def test_ineligible_poses_and_remote_sites(self):
        tags = frame(0)['telemetry']
        files = [frame(0,gps=None),frame(1,orientation=6),frame(2,telemetry=dict(GimbalPitchDegree=-90,FlightYawDegree=10)),
                 frame(3,telemetry=tags|dict(GimbalPitchDegree=-80)),frame(4,telemetry=tags|dict(GimbalRollDegree=4))]
        result = review_set(files)
        self.assertEqual(result['unusable'],dict(position=1,orientation=1,angles=1,oblique=2))
        model = dict(agl=25,diagonal=82.1)
        with self.assertRaisesRegex(ValueError,'near-nadir'):
            review_set(files,model=model)
        result = review_set(files+[frame(6)],model=model)
        self.assertEqual(result['eligible'],1)
        self.assertEqual([x['name'] for x in result['model']['footprints']],['synthetic-6.jpg'])
        with self.assertRaisesRegex(ValueError,'wide an area'):
            review_set([frame(1,gps=[-179.99999,39])],model=model)


class ReviewApi(unittest.TestCase):
    setUp = test_server.ApiTests.setUp
    request = test_server.ApiTests.request

    def test_spacing_is_read_only_and_authenticated(self):
        owner = self.service.processing
        c = owner.create(dict(name='Synthetic camera timing'))
        c['files'] = [frame(i) for i in range(6)]
        c['mission'] = dict(points=[dict(action='takePhoto', lon=-121, lat=39)])
        owner.write(c)
        path = '/api/processing/spacing'
        body = dict(id=c['id'], files=6, model=dict(agl=30, diagonal=82.1), comparePlan=True)
        self.assertEqual(self.request(path,body=body)[0],403)
        auth = {'X-ODP-Token':self.service.token}
        code,payload = self.request(path,auth,body)
        self.assertEqual(code,200)
        self.assertEqual(len(json.loads(payload)['model']['footprints']),6)
        self.assertEqual(json.loads(payload)['comparison']['rows'][0]['name'], 'synthetic-0.jpg')
        self.assertEqual(self.request(path,auth,body|dict(files=5))[0],400)
        self.assertEqual(owner.read(c['id']),c)
