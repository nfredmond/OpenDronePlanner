"""Synthetic engine messages and maps only. No network, Docker or flight records."""
import io
import json
from unittest.mock import patch

import engine_review
from test_atlas import MapCase, tif


class EngineReviewTests(MapCase):
    def setUp(self):
        super().setUp()
        self.processing.ready=True
        self.run=dict(id='5'*32,project=1,task='synthetic',status='Processing',created='now',
                      mode='cpu',inputs=[{'kind':'photo'}]*3,options={})
        c=self.processing.read(self.cid)
        c['runs']=[self.run]
        self.processing.write(c)
        self.log=[
            '[INFO] Running synthetic stage',
            '\x1b[93m[WARNING] Corrupted image PRIVATE.JPG: Unable to load image\x1b[0m',
            '[WARNING] No features found in image PRIVATE.JPG',
            '[WARNING] Cannot classify using OpenPointClass: PRIVATE LOCATION',
            '[WARNING] Cannot classify using OpenPointClass: OTHER',
            '[WARNING] Shots and/or GCPs are aligned on a single-line. Using vertical prior',
        ]
        self.events=[]
        self.task={'status':40,'processing_time':100,'available_assets':['orthophoto.tif','shots.geojson']}

    def api(self,path,**kw):
        self.events.append(path)
        if path.endswith('output/?line=0'):
            self.assertEqual(kw['limit'],engine_review.MAX_LOG)
            return self.log
        return self.task

    def refresh(self):
        shots=io.BytesIO(json.dumps(dict(type='FeatureCollection',features=[{},{}])).encode())
        with patch.object(self.processing,'api',side_effect=self.api), \
                patch.object(self.processing,'asset_response',return_value=shots):
            c=self.processing.refresh(self.cid)
        self.assertEqual(c,self.processing.read(self.cid))
        return c['runs'][0]

    def test_allowlist_repeat_and_replacement(self):
        r=self.refresh()
        result=r['engineReview']
        self.assertEqual(result['codes'],['unreadable','noFeatures','cameraShortfall','classification','verticalPrior'])
        self.assertEqual(len(result['messages']),5)
        self.assertNotIn('PRIVATE',json.dumps(r))
        self.assertIn('OpenPointClass',self.processing.report(self.cid).decode())
        self.assertEqual(self.refresh()['engineReview'],result)
        self.assertEqual(sum('output/' in event for event in self.events),1)
        self.task.update(status=20,processing_time=None)
        self.assertNotIn('engineReview',self.refresh())
        self.task.update(status=40,processing_time=130,available_assets=['orthophoto.tif'])
        self.log=['[INFO] Finished synthetic reconstruction']
        self.assertEqual(self.refresh()['engineReview']['codes'],[])
        self.assertNotIn('OpenPointClass',self.processing.report(self.cid).decode())

    def test_snapshot_handoff_does_not_include_raw_log(self):
        self.refresh()
        c=self.processing.read(self.cid)
        review=c['runs'][0]['engineReview']
        review['codes'].append('PRIVATE CODE')
        review['messages'].append('PRIVATE MESSAGE')
        data=tif()
        response=io.BytesIO(data)
        response.headers={'Content-Length':str(len(data))}
        with patch.object(self.processing,'refresh',return_value=c), \
                patch.object(self.processing,'asset_response',return_value=response):
            p=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic review')
        state=self.op('read')
        self.assertEqual(len(state['alerts'][p['id']]),5)
        result=self.op('report',product=p['id'],revision=state['revision'],
                       brief=dict(title='Synthetic report',limitations='Practice only.')).decode()
        self.assertIn('OpenPointClass',result)
        self.assertIn('Fewer cameras',result)
        self.assertNotIn('PRIVATE',json.dumps(p)+result)

    def test_missing_log_preserves_unknown_and_ignores_filenames(self):
        for invalid in ([],{},None,'', ['garbled',10],['unrecognized text']):
            self.assertEqual(engine_review.inspect(invalid),['logUnknown'])
        self.assertEqual(engine_review.inspect('[INFO] Processing [WARNING] Corrupted image example'),[])
        self.assertEqual(engine_review.inspect('\n'.join(self.log)),engine_review.inspect(self.log))
        self.log=None
        self.assertIn('logUnknown',self.refresh()['engineReview']['codes'])
        for exc in [OSError('unavailable'), ValueError('oversize')]:
            def fail():
                raise exc
            run=dict(status='Completed')
            engine_review.review(run,fail)
            self.assertEqual(run['engineReview']['codes'],['logUnknown'])

    def test_oversize_log_is_bounded(self):
        self.processing.token='synthetic'
        self.processing.port=43111
        with patch('urllib.request.urlopen',return_value=io.BytesIO(b'["synthetic"]')):
            with self.assertRaisesRegex(ValueError,'limit'):
                self.processing.api('example',limit=6)
        with patch('urllib.request.urlopen',return_value=io.BytesIO(b'["ok"]')):
            self.assertEqual(self.processing.api('example',limit=6),['ok'])
