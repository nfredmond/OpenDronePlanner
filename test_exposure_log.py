"""Synthetic P4 RTK timestamps and camera metadata. No physical device or engine."""
from datetime import datetime, timedelta
import hashlib
import io
import json
import unittest
from unittest.mock import patch

import capture_spacing
import exposure_log
import test_server


LOG = '123_0042_Timestamp.MRK'
BASE = datetime(1980, 1, 6) + timedelta(weeks=2300, seconds=100000)


def photo(i, seconds=None, **overrides):
    when = BASE + timedelta(seconds=(i-1)*2.5 if seconds is None else seconds)
    values = dict(name=f'123_0042_{i:04d}.JPG', kind='photo', make='DJI', camera='FC6310R',
                  sha256=f'synthetic-{i}', captured=when.strftime('%Y:%m:%d %H:%M:%S'),
                  gps=[-121 + i/10000, 39], telemetry={'AbsoluteAltitude': 178., 'RtkFlag': 50.})
    return values | overrides


def event(i, t=None, week=2300, flag=50):
    t = 100000 + (i-1)*2.5 if t is None else t
    return (f'{i}\t{t:.6f}\t[{week}]\t    -2,N\t   4,E\t  180,V\t39.00000000,Lat\t'
            f'{-121+i/10000:.8f},Lon\t178.000,Ellh\t0.01, 0.02, 0.03\t{flag},Q\r\n').encode()


def log(n=6):
    return b''.join(event(i+1) for i in range(n))


class TimingTests(unittest.TestCase):
    def test_whole_seconds_and_event_intervals_remain_distinct(self):
        frames = [photo(i) for i in range(6,0,-1)]
        spacing = capture_spacing.spacing(frames)
        self.assertEqual(spacing['wholeSeconds'], 6)
        self.assertEqual(spacing['seconds'], 2)
        self.assertEqual(spacing['meanSeconds'], 2.4)
        review = exposure_log.evaluate(LOG, log(), frames)
        self.assertEqual((review['matched'],review['pairs']), (6,5))
        self.assertEqual((review['seconds'],review['cameraSeconds']), (2.5,2))
        self.assertEqual(review['flags'], {'50':6})
        self.assertEqual((review['absent'],review['wholeSeconds']),(0,6))
        self.assertAlmostEqual(review['speedMps'],3.465,places=2)
        self.assertEqual(review['alerts'], [])
        self.assertNotIn('gps',json.dumps(review))
        partial = capture_spacing.spacing([photo(1,subsecond='5'),photo(2)])
        self.assertEqual(partial['wholeSeconds'],1)
        self.assertIsNone(capture_spacing.spacing([photo(1)])['meanSeconds'])

    def test_gap_does_not_bridge_an_excluded_or_missing_image(self):
        frames = [photo(i) for i in [1,2,4,5,6,8]]
        frames.append(photo(7,name='123_0043_0007.JPG'))
        result = exposure_log.evaluate(LOG,log(),frames)
        self.assertEqual((result['matched'],result['pairs']), (5,3))
        self.assertEqual((result['withoutPhoto'],result['withoutEvent']), (1,1))
        self.assertEqual(result['missingPhotos'],['123_0042_0003.JPG'])
        self.assertEqual(result['missingEvents'],['123_0042_0008.JPG'])
        self.assertEqual(result['seconds'],2.5)
        self.assertEqual(result['alerts'],[])
        self.assertIsNone(exposure_log.evaluate(LOG,log(),[photo(1),photo(4)])['seconds'])
        jump=exposure_log.evaluate(LOG,event(1)+event(4),[photo(1),photo(4)])
        self.assertEqual((jump['pairs'],jump['absent']), (0,2))

    def test_flags_and_long_interval_do_not_change_stored_positions(self):
        frames = [photo(i) for i in range(1,6)] + [photo(6,17.5,telemetry={'AbsoluteAltitude':178.,'RtkFlag':34})]
        result = exposure_log.evaluate(LOG,log(5)+event(6,100017.5,flag=34),frames)
        self.assertEqual(result['flags'],{'50':5,'34':1})
        self.assertEqual(result['alertCount'],1)
        self.assertEqual(result['alerts'][0],dict(first=photo(5)['name'],second=photo(6)['name'],seconds=7.5))
        self.assertEqual(frames[0],photo(1))

    def test_wrong_camera_flight_or_record_fails_closed(self):
        for change in (dict(camera='FC8482'),dict(make='Unknown'),dict(gps=None),dict(gps=[-121,39]),
                       dict(telemetry={'AbsoluteAltitude':177.5,'RtkFlag':50}),
                       dict(telemetry={'AbsoluteAltitude':178.,'RtkFlag':34}),
                       dict(telemetry={'AbsoluteAltitude':float('nan'),'RtkFlag':50}),
                       dict(telemetry={}), dict(captured=''),dict(captured='1999:01:01 12:00:00'),
                       dict(seconds=6),dict(timeOffset='+06:00')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                exposure_log.evaluate(LOG,log(),[photo(1),photo(2,**change)])
        with self.assertRaises(ValueError):
            exposure_log.evaluate(LOG,log(),[photo(1,name='123_0041_0001.JPG')])
        with self.assertRaises(ValueError):
            exposure_log.evaluate(LOG,log(),[photo(1),photo(1,name='123_0042_0001.jpg')])

    def test_declared_zone_must_agree_and_photo_clock_cannot_run_backwards(self):
        for h,offset in [(5.5,'+05:30'),(-7,'-07:00'),(0,'+00:00')]:
            frames = [photo(i,seconds=h*3600 - 18 + (i-1)*2.5,timeOffset=offset) for i in (1,2)]
            self.assertEqual(exposure_log.evaluate(LOG,log(2),frames)['seconds'],2.5)
            with self.assertRaises(ValueError):
                exposure_log.evaluate(LOG,log(2),[f | {'timeOffset':'+01:00'} for f in frames])
        # A short interval can have two identical, whole-second photo times.
        brief = event(1)+event(2,100000.05)
        result = exposure_log.evaluate(LOG,brief,[photo(1),photo(2,0)])
        self.assertEqual((result['seconds'], result['cameraSeconds']),(.05,0))
        with self.assertRaises(ValueError):
            exposure_log.evaluate(LOG,brief,[photo(1),photo(2,-1)])

    def test_malformed_or_out_of_order_records(self):
        for data in (b'', b'\xff', event(1)+event(1), event(2)+event(1), event(1)+event(2,100000),
                     event(1,604800), event(1).replace(b',Lon',b',Lat'), event(1).replace(b'0.01',b'nan'),
                     event(1).replace(b'0.01',b'0_1'), event(1).replace(b'0.01',b'1e2'),
                     event(1).replace(b'39.00000000',b'91'),event(1)+b'\ttoo few\n',event(1,week=3),
                     event(1).replace(b',Ellh',b',Ht'), event(1).replace(b',Q',b',Q\textra')):
            with self.subTest(data=data), self.assertRaises(ValueError):
                exposure_log.evaluate(LOG,data,[photo(1),photo(2)])

    def test_gps_week_rollover_and_mixed_case_suffix(self):
        first=BASE+timedelta(seconds=604799-100000)
        frames=[photo(i+1,name=f'123_0042_{i+1:04d}.jpg',
                      captured=(first+timedelta(seconds=2*i)).strftime('%Y:%m:%d %H:%M:%S')) for i in range(2)]
        result=exposure_log.evaluate(LOG.lower(),event(1,604799)+event(2,1.125,2301),frames)
        self.assertEqual(result['seconds'],2.125)


class LogAPI(unittest.TestCase):
    setUp = test_server.ApiTests.setUp
    request = test_server.ApiTests.request

    def test_review_requires_current_selection_and_unchanged_sidecar(self):
        owner=self.service.processing
        c=owner.create(dict(name='Synthetic exposure timing'))
        cid=c['id']
        data=log()
        spec=dict(name=LOG,size=len(data))
        self.assertEqual(len(owner.import_check(dict(id=cid,files=[spec]))['accepted']),1)
        entry=owner.upload(cid,LOG,0,len(data),io.BytesIO(data),len(data))['file']
        self.assertEqual(entry['kind'],'sidecar')
        c=owner.read(cid)
        c['files'] += [photo(i) for i in range(1,7)]
        c['excludedPhotos']=[dict(name=photo(2)['name'])]
        c['reviewRevision']='synthetic-revision'
        owner.write(c)
        body=dict(id=cid,files=7,reviewRevision=c['reviewRevision'],file=LOG)
        auth={'X-ODP-Token':self.service.token}
        path='/api/processing/exposure-log'
        self.assertEqual(self.request(path,body=body)[0],403)
        code,payload=self.request(path,auth,body)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(payload)['pairs'],3)
        self.assertEqual(owner.read(cid),c)
        for change in (dict(files=6),dict(reviewRevision=None),dict(group='other'),dict(file='../'+LOG),
                       dict(file='other.MRK'),dict(file=photo(1)['name'])):
            with self.subTest(change=change):
                self.assertEqual(self.request(path,auth,body|change)[0],400)
        f=owner.capture_path(cid)/'media'/LOG
        f.write_bytes(data.replace(b'0.01',b'0.02',1))
        self.assertEqual(self.request(path,auth,body)[0],400)
        f.unlink()
        self.assertEqual(self.request(path,auth,body)[0],400)

    def test_engine_never_receives_the_mrk(self):
        owner=self.service.processing
        cid=owner.create(dict(name='Synthetic sidecar test'))['id']
        for name,data in [(LOG,log(2)),('a.jpg',b'Synthetic A'),('b.jpg',b'Synthetic B')]:
            owner.upload(cid,name,0,len(data),io.BytesIO(data),len(data))
        owner.ready=True
        def api(path,*args):
            return dict(id=7 if path=='projects/' else 'synthetic',status=10)
        with patch.object(owner,'options',return_value=[dict(name='max-concurrency')]), \
                patch.object(owner,'api',side_effect=api),patch.object(owner,'send_file') as send, \
                patch.object(owner,'docker_space',return_value=None):
            result=owner.submit(dict(id=cid,preset='custom'))
        self.assertEqual([call.args[2] for call in send.call_args_list],['a.jpg','b.jpg'])
        self.assertEqual(result['runs'][0]['positions']['source'],'embedded')
        self.assertEqual(result['files'][0]['sha256'],hashlib.sha256(log(2)).hexdigest())
