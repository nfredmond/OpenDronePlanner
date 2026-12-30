"""Synthetic engine messages and maps only. No network, Docker or flight records."""
import io
import json
import unittest
import zipfile
import hashlib
from unittest.mock import patch

import engine_review
import test_server
from test_atlas import MapCase, tif


class ActivityTests(unittest.TestCase):
    def test_fixed_labels_from_recent_output_only(self):
        cases = [
            ('Running dataset stage','Reading the photos'),
            ('Running odm_meshing stage','Building the mesh'),
            ('Running mvs_texturing stage','Texturing the mesh'),
            ('Running odm_texturing stage','Texturing the mesh'),
            ('Running odm_dem stage','Building elevation maps'),
            ('Running odm_orthophoto stage','Creating the orthophoto'),
            ('running "/synthetic/path/bin/opensfm" detect_features "/private"','Finding image features'),
            ('Found 7999 features for PRIVATE.JPG (DSPSIFT)','Finding image features'),
            ('Matching 141 image pairs','Matching photos'),
            ('Matching PRIVATE.JPG <=> PRIVATE2.JPG: 323 OK','Matching photos'),
            ('running "/synthetic/bin/opensfm" reconstruct --algorithm incremental','Solving camera positions'),
            ('PRIVATE.JPG resection inliers: 102 / 105','Solving camera positions'),
            ('Re-triangulating','Solving camera positions'),
            ('Undistorting image PRIVATE.JPG','Correcting lens distortion'),
            ('Running PRIVATE stage',None),
            ('running "/synthetic/bin/opensfm" unknown PRIVATE',None),
        ]
        for detail,expected in cases:
            with self.subTest(detail=detail):
                lines=['[INFO] Running opensfm stage','\x1b[32m[INFO] '+detail+'\x1b[0m','[WARNING] PRIVATE']
                self.assertEqual(engine_review.activity(dict(count=3,lines=lines)),dict(lines=3,stage=expected))
        tail=['[INFO] Unrecognized PRIVATE']*79+['[WARNING] Running odm_meshing stage']
        self.assertEqual(engine_review.activity(dict(count=9002,lines=tail)),dict(lines=9002,stage=None))

    def test_invalid_tail_stays_unknown(self):
        self.assertEqual(engine_review.activity(dict(count=1,lines=[''])),dict(stage=None,lines=0))
        for item in [None,[],{},'secret',dict(count=True,lines=['PRIVATE']),dict(count=2,lines=['a']),
                     dict(count=1,lines=[1]),dict(count=81,lines=['']*81),dict(count=-1,lines=[])]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                engine_review.activity(item)

    def test_depth_maps_are_a_pass_not_overall_progress(self):
        for label,stage in [('Estimated','Estimating'),('Geometric-consistent estimated','Checking'),
                            ('Filtered','Filtering'),('Fused','Combining')]:
            row=label+' depth-maps 42 (70.00%, 1m, ETA 2m)...'
            self.assertEqual(engine_review.activity(dict(count=2,lines=['[INFO] Running openmvs stage',row])),
                             dict(lines=2,stage=stage+' depth maps',depthMaps=42))
        for row in ['Estimated depth-maps PRIVATE', 'Unknown depth-maps 50 (90%, 1m)',
                    '[WARNING] Estimated depth-maps 12 (60.00%, 34s)']:
            self.assertEqual(engine_review.activity(dict(count=1,lines=[row])),dict(stage=None,lines=1))


class ActivityAPI(unittest.TestCase):
    setUp = test_server.ApiTests.setUp
    request = test_server.ApiTests.request

    def test_authenticated_bounded_read_does_not_change_capture(self):
        app = self.service.processing
        c = app.create(dict(name='Synthetic activity'))
        run = dict(id='5'*32,status='Processing',task='synthetic',project=13,progress=.03)
        c['runs']=[run]
        app.write(c)
        path='/api/processing/activity?id='+c['id']+'&run='+run['id']
        auth={'X-ODP-Token':self.service.token}
        with patch.object(app,'api') as upstream:
            self.assertEqual(self.request(path)[0],403)
            self.assertEqual(self.request(path,auth)[0],400)
            app.ready=True
            self.assertEqual(self.request(path+'invalid',auth)[0],400)
            for change in (dict(status='Completed'),dict(status='Queued'),dict(engineRemoved='yes'),
                           dict(task='../other'),dict(project='13'),dict(task=None)):
                app.write(c | dict(runs=[run | change]))
                self.assertEqual(self.request(path,auth)[0],400)
            upstream.assert_not_called()
            app.write(c)
            upstream.return_value=dict(count=2,lines=['[INFO] Running openmvs stage','[WARNING] PRIVATE'])
            code,response=self.request(path,auth)
            self.assertEqual(code,200)
            self.assertEqual(json.loads(response),dict(lines=2,stage='Building the dense point cloud'))
            upstream.assert_called_once_with('projects/13/tasks/synthetic/output/?f=json&limit=-80',limit=131072)
            for problem in (ValueError('PRIVATE location'),OSError('PRIVATE error'),{}):
                upstream.side_effect=problem if isinstance(problem,Exception) else None
                upstream.return_value=problem
                code,response=self.request(path,auth)
                self.assertEqual((code,json.loads(response)),(200,dict(lines=None,stage=None)))
        self.assertEqual(app.read(c['id']),c)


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
        self.task={'status':40,'pending_action':None,'processing_time':100,'available_assets':['orthophoto.tif','shots.geojson']}

    def api(self,path,**kw):
        self.events.append(path)
        if path.endswith('output/?line=0'):
            self.assertEqual(kw['limit'],engine_review.MAX_LOG)
            return self.log
        return self.task

    def refresh(self):
        shots=self.cameras(2)
        with patch.object(self.processing,'api',side_effect=self.api), \
                patch.object(self.processing,'clear_uploads'), \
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
        self.assertEqual(sum('output/' in event for event in self.events),2)
        self.task.update(status=20,processing_time=None)
        self.assertNotIn('engineReview',self.refresh())
        self.task.update(status=40,processing_time=130,available_assets=['orthophoto.tif'])
        self.log=['[INFO] Finished synthetic reconstruction']
        self.assertEqual(self.refresh()['engineReview']['codes'],[])
        self.assertNotIn('OpenPointClass',self.processing.report(self.cid).decode())

    @staticmethod
    def cameras(count):
        data=json.dumps(dict(type='FeatureCollection',features=[dict(type='Feature')]*count)).encode()
        response=io.BytesIO(data)
        response.headers={'Content-Length':str(len(data))}
        return response

    def test_refresh_rechecks_camera_count_and_rebuilds_warnings(self):
        p=self.processing
        old=self.refresh()
        self.assertIn('cameraShortfall',old['engineReview']['codes'])
        bad=self.cameras(3)
        bad.headers['Content-Length']=str(len(bad.getvalue())+1)
        with patch.object(p,'api',side_effect=self.api), \
                patch.object(p,'asset_response',side_effect=[self.cameras(3),bad,self.cameras(2)]) as download:
            self.assertEqual(p.refresh(self.cid,poll=True)['runs'][0],old)
            download.assert_not_called()
            latest=p.refresh(self.cid)['runs'][0]
            self.assertEqual(latest['shotRecord']['count'],3)
            self.assertNotIn('cameraShortfall',latest['engineReview']['codes'])
            failed=p.refresh(self.cid)['runs'][0]
            self.assertNotIn('shotRecord',failed)
            self.assertIn('cameraUnknown',failed['engineReview']['codes'])
            self.assertEqual(p.refresh(self.cid)['runs'][0],old)
            self.task['available_assets'].remove('shots.geojson')
            missing=p.refresh(self.cid,poll=True)['runs'][0]
            self.assertNotIn('shotRecord',missing)
            self.assertNotIn('cameraShortfall',missing['engineReview']['codes'])

    def test_camera_bytes_must_agree_with_both_review_reads(self):
        p=self.processing
        body=dict(id=self.cid,run=self.run['id'],assets=['shots.geojson'])
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'clear_uploads'):
            for counts in ((3,2,3),(3,3,2),(2,3,3)):
                with self.subTest(counts=counts),patch.object(p,'asset_response',side_effect=map(self.cameras,counts)):
                    with self.assertRaisesRegex(ValueError,'changed'):
                        p.build_delivery(body)
                    self.assertFalse(list((p.capture_path(self.cid)/'deliveries').iterdir()))
            with patch.object(p,'asset_response',side_effect=lambda *a:self.cameras(2)):
                result=p.build_delivery(body)
        with zipfile.ZipFile(p.delivery_path(self.cid,result['id'])) as z:
            data=z.read('outputs/shots.geojson')
            run=json.loads(z.read('capture-manifest.json'))['runs'][0]
            self.assertEqual(run['shotRecord']['sha256'],hashlib.sha256(data).hexdigest())
            self.assertEqual(run['shotRecord']['count'],len(json.loads(data)['features']))
            self.assertIn('cameraShortfall',run['engineReview']['codes'])
        self.assertFalse(p.delivery_lock.locked())

    def test_changed_camera_file_also_blocks_map_snapshot(self):
        p=self.processing
        data=io.BytesIO(tif())
        data.headers={}
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'clear_uploads'), \
                patch.object(p,'asset_response',side_effect=[self.cameras(3),data,self.cameras(2)]):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic')
        self.assertFalse(self.op('read')['products'])
        self.assertFalse(p.delivery_lock.locked())

    def test_unreadable_camera_files_are_retried_fairly(self):
        p=self.processing
        c=p.read(self.cid)
        c['runs']=[dict(self.run,id=f'{i:032x}',task=f'synthetic-{i}') for i in range(33)]
        p.write(c)
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'clear_uploads'), \
                patch.object(p,'asset_response',side_effect=OSError('Synthetic failure')) as read:
            with patch('processing.time.monotonic',return_value=1000):
                for i in range(12):
                    n=read.call_count
                    p.refresh(self.cid,poll=True)
                    self.assertLessEqual(read.call_count-n,4)
            self.assertEqual(read.call_count,33)
            self.assertEqual(len({call.args[1] for call in read.call_args_list}),33)
            with patch('processing.time.monotonic',return_value=1061):
                p.refresh(self.cid,poll=True)
            self.assertEqual(read.call_count,37)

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
        result=self.report(product=p['id'],revision=state['revision'],
                       brief=dict(title='Synthetic report',limitations='Practice only.')).decode()
        self.assertIn('OpenPointClass',result)
        self.assertIn('Fewer cameras',result)
        self.assertNotIn('PRIVATE',json.dumps(p)+result)

    def test_same_duration_log_rechecked_on_explicit_refresh_and_transfers(self):
        p=self.processing
        self.log=['[INFO] Completed']
        self.task['available_assets']=['orthophoto.tif']
        self.assertFalse(self.refresh()['engineReview']['codes'])
        warning=['[WARNING] Corrupted image PRIVATE.JPG']
        self.log=warning
        def raster(*args):
            data=io.BytesIO(tif())
            data.headers={}
            return data
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=raster):
            self.assertFalse(p.refresh(self.cid,poll=True)['runs'][0]['engineReview']['codes'])
            self.assertEqual(sum('output/' in event for event in self.events),1)
            self.assertEqual(p.refresh(self.cid)['runs'][0]['engineReview']['codes'],['unreadable'])
            self.log=['[INFO] Completed']
            self.assertFalse(p.refresh(self.cid)['runs'][0]['engineReview']['codes'])
            self.log=warning
            layer=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic')
            self.assertEqual(layer['source']['engineFindings'],['unreadable'])
            state=self.op('read')
            client=self.report(product=layer['id'],revision=state['revision'],
                               brief=dict(title='Synthetic',limitations='Synthetic only')).decode()
            self.assertIn('could not read some images',client)
            self.assertNotIn('PRIVATE.JPG',client)
            self.log=['[INFO] Completed']
            p.refresh(self.cid)
            self.log=warning
            result=p.build_delivery(dict(id=self.cid,run=self.run['id'],assets=['orthophoto.tif']))
        with zipfile.ZipFile(p.delivery_path(self.cid,result['id'])) as z:
            self.assertIn(b'could not read some images',z.read('report.html'))
            self.assertNotIn(b'PRIVATE.JPG',z.read('report.html'))

    def test_new_log_warning_during_download_aborts_both_transfers(self):
        p=self.processing
        self.task['available_assets']=['orthophoto.tif']
        def changed(*args):
            self.log=['[WARNING] Corrupted image PRIVATE.JPG']
            data=io.BytesIO(tif())
            data.headers={}
            return data
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=changed), \
                patch.object(p,'clear_uploads'):
            self.log=['[INFO] Completed']
            with self.assertRaisesRegex(ValueError,'changed'):
                self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic')
            self.log=['[INFO] Completed']
            with self.assertRaisesRegex(ValueError,'changed'):
                p.build_delivery(dict(id=self.cid,run=self.run['id'],assets=['orthophoto.tif']))
        self.assertFalse(self.op('read')['products'])
        self.assertFalse(list((p.capture_path(self.cid)/'deliveries').iterdir()))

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
