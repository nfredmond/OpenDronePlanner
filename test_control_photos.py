"""Synthetic, isolated control photo reviews. No flight or controller access."""
import copy
import hashlib
import io
import json
from unittest.mock import patch

from PIL import Image

import control_fit
import control_photos
import engine_review
import photo_bytes
import photo_review
import survey
import test_server
from test_control_fit import FitCase
from test_survey import fake_photo


class PhotoTests(FitCase):
    def setUp(self):
        super().setUp()
        space=patch('control_photos.free_bytes',return_value=4*1024**3)
        self.space=space.start()
        self.addCleanup(space.stop)
        self.p=self.processing
        self.folder=self.p.capture_path(self.cid)
        self.path=control_photos.review_path(self.folder,self.run)

    def request_body(self):
        run=self.refresh()
        return dict(id=self.cid,run=run['id'],inspection=run['controlFit']['inspection'],point='A')

    def test_exact_original_pixels_and_signed_projection_without_register_or_engine(self):
        o=self.output['features'][0]['properties']['observations']
        o[1]['annotated']=[.01005,2.75/80]  # Reported position differs by 0.005 px.
        o[1]['reprojected']=[-.01,1/80]
        o[2]['reprojected']=o[2]['annotated']
        query=self.request_body()
        self.p.ready=False
        c=self.p.read(self.cid)
        c['register']={'id':'Synthetic replacement register','revision':'changed'}
        self.p.write(c)
        original=(self.folder/'capture.json').read_bytes()
        with patch.object(self.p,'api',side_effect=AssertionError('No engine access')), \
                patch.object(self.p.field,'read',side_effect=AssertionError('Never consult current marks')):
            result=self.p.control_views(query)
            self.assertEqual({k:result[k] for k in query},query)
            first,second,third=result['views']
            self.assertEqual(first['photo'],'synthetic0.png')
            self.assertEqual(first['submitted'],[0,2.75])
            self.assertEqual(first['projected'],[6,10.75])
            self.assertAlmostEqual(first['gapPx'],10)
            self.assertEqual((second['width'],second['height']),(100,80))
            self.assertEqual(second['submitted'],[1,2.75])
            self.assertAlmostEqual(second['annotated'][0],1.005)
            self.assertEqual(second['projected'],[-1,1])
            self.assertAlmostEqual(second['gapPx'],(2.005**2+1.75**2)**.5)
            self.assertEqual(third['gapPx'],0)
            detail=query | dict(photo=second['photo'],window=[0,2,20,16])
            with Image.open(io.BytesIO(self.p.control_views(detail,image=True))) as crop:
                self.assertEqual((crop.format,crop.size),('PNG',(20,14)))
                self.assertEqual(crop.getpixel((9,8)),(10,30,180))
            self.assertEqual((self.folder/'capture.json').read_bytes(),original)
            self.assertEqual(self.events,[control_fit.ASSET])

    def test_skip_wrong_run_missing_ids_and_other_photos(self):
        self.p.upload(self.cid,'more.png',0,len(fake_photo(4)),io.BytesIO(fake_photo(4)),len(fake_photo(4)))
        query=self.request_body()
        for change in (dict(point='K'),dict(point='a'),dict(point=None),dict(inspection=None),
                       dict(run='3'*32),dict(run='../other'),dict(inspection='0'*64)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.p.control_views(query|change)
        for change in (dict(photo='more.png'),dict(photo='../synthetic0.png'),dict(photo='SYNTHETIC0.PNG'),
                       dict(photo='synthetic0.png',window=[0,0,101,70])):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.p.control_views(query|change,image=True)

    def test_verify_every_source_and_attempt_before_serving(self):
        query=self.request_body() | dict(photo='synthetic0.png')
        c=self.p.read(self.cid)
        for path in (self.path,self.frozen,self.frozen.with_name('submission.json'),self.folder/'media'/query['photo']):
            prior=path.read_bytes()
            try:
                path.write_bytes(prior+b' ' if path.name!='submission.json' else b'{}')
                with self.subTest(name=path.name),self.assertRaisesRegex(ValueError,'verif'):
                    self.p.control_views(query,image=True)
            finally:path.write_bytes(prior)
        for change in (dict(restarts=['later']),dict(task='different'),dict(processingTime=111),
                       dict(status='Updating'),dict(control={'source':'uploaded'})):
            modified=copy.deepcopy(c)
            modified['runs'][0].update(change)
            self.p.write(modified)
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.p.control_views(query,image=True)
        self.p.write(c)
        self.output['features'][0]['properties']['observations'][1]['reprojected']=[.02,.04]
        updated=self.request_body()
        self.assertNotEqual(updated['inspection'],query['inspection'])
        with self.assertRaisesRegex(ValueError,'changed'):self.p.control_views(query)
        self.assertEqual(len(self.p.control_views(updated)['views']),3)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_reject_replacement_during_decode(self):
        query=self.request_body() | dict(photo='synthetic1.png')
        decode=survey.photo_preview
        def changed(*args,**kwargs):
            data=decode(*args,**kwargs)
            self.task.update(pending_action=3)
            self.refresh()
            return data
        with patch('survey.photo_preview',side_effect=changed),self.assertRaisesRegex(ValueError,'changed'):
            self.p.control_views(query,image=True)

    def test_pixels_are_decoded_from_the_verified_bytes_for_overview_and_window(self):
        query=self.request_body() | dict(photo='synthetic1.png')
        path=self.folder/'media'/query['photo']
        original=path.read_bytes()
        replacement=fake_photo(4)
        self.assertEqual(len(original),len(replacement))
        decode=Image.open
        def replace_then_decode(stream,*args,**kwargs):
            path.write_bytes(replacement)
            return decode(stream,*args,**kwargs)
        for window in (None,[1,1,15,19]):
            with self.subTest(window=window):
                path.write_bytes(original)
                with patch('survey.Image.open',side_effect=replace_then_decode):
                    data=self.p.control_views(query|dict(window=window),image=True)
                with Image.open(io.BytesIO(data)) as image:
                    self.assertAlmostEqual(image.getpixel((1,1))[0],10,delta=2)
                with self.assertRaisesRegex(ValueError,'verify'):
                    self.p.control_views(query,image=True)

    def test_private_spool_closes_and_rejects_insufficient_space(self):
        path=self.folder/'media'/'synthetic1.png'
        f=survey.lookup(self.p.read(self.cid)['files'],path.name,'name')
        with patch.object(photo_bytes,'MEMORY_LIMIT',4):
            with patch('photo_bytes.free_bytes',return_value=1),self.assertRaisesRegex(ValueError,'temporary drive'):
                with photo_bytes.verified(path,f):self.fail('Opened a large preview without space')
            with patch('photo_bytes.free_bytes',return_value=4*1024**3):
                with photo_bytes.verified(path,f) as stream:
                    self.assertEqual(stream.read(),path.read_bytes())
                self.assertTrue(stream.closed)

    def test_temporary_space_errors_preserve_scan_and_do_not_request_restoration(self):
        query=self.request_body() | dict(photo='synthetic1.png')
        f=survey.lookup(self.p.read(self.cid)['files'],query['photo'],'name')
        scan=dict(id=self.cid,name=f['name'],sha256=f['sha256'])
        self.assertEqual(photo_review.scan(self.p,scan)['state'],'decoded')
        before=self.p.read(self.cid)
        for fault in (patch('photo_bytes.free_bytes',return_value=1),
                      patch('photo_bytes.free_bytes',side_effect=OSError('No temporary volume')),
                      patch('photo_bytes.tempfile.TemporaryFile',side_effect=PermissionError('Private path'))):
            with patch.object(photo_bytes,'MEMORY_LIMIT',4),fault:
                with self.assertRaisesRegex(ValueError,'temporary drive'):
                    photo_review.scan(self.p,scan)
                with self.assertRaisesRegex(ValueError,'temporary drive'):
                    self.p.control_views(query,image=True)
            self.assertFalse(self.p.scan_lock.locked())
            self.assertEqual(self.p.read(self.cid),before)

    def test_coordinated_photo_and_submission_replacement_cannot_reopen(self):
        query=self.request_body() | dict(photo='synthetic1.png')
        path=self.folder/'media'/query['photo']
        data=fake_photo(4)
        self.assertEqual(len(data),path.stat().st_size)
        path.write_bytes(data)
        changed=hashlib.sha256(data).hexdigest()
        c=self.p.read(self.cid)
        run=c['runs'][0]
        for records in (c['files'],run['inputs']):
            survey.lookup(records,path.name,'name')['sha256']=changed
        submission=self.frozen.with_name('submission.json')
        saved=json.loads(submission.read_bytes())
        saved['inputs']=run['inputs']
        submission.write_text(json.dumps(saved),encoding='utf8')
        self.p.write(c)
        with self.assertRaisesRegex(ValueError,'verif'):self.p.control_views(query,image=True)
        for poll in (True,False):
            replaced=self.refresh(poll=poll)
            self.assertEqual(replaced['controlFit'],dict(state='inputUnavailable'))
            self.assertIn('controlUnknown',replaced['engineReview']['codes'])
        self.assertEqual(self.events,[control_fit.ASSET])
        with self.assertRaisesRegex(ValueError,'changed'):self.p.control_views(query,image=True)

    def test_unmarked_inputs_invalidate_the_revision_and_poll_cache(self):
        query=self.request_body()
        c=self.p.read(self.cid)
        run=c['runs'][0]
        run['inputs'].append(dict(name='extra.txt',kind='record',sha256='1'*64,size=70))
        path=self.frozen.with_name('submission.json')
        saved=json.loads(path.read_bytes())|dict(inputs=run['inputs'])
        path.write_text(json.dumps(saved),encoding='utf8')
        self.p.write(c)
        with self.assertRaisesRegex(ValueError,'verif'):self.p.control_views(query)
        self.assertNotEqual(self.refresh(poll=True)['controlFit']['inspection'],query['inspection'])
        self.assertEqual(self.events,[control_fit.ASSET]*2)

    def test_legacy_offline_review_requires_the_actual_original_marks(self):
        query=self.request_body()|dict(photo='synthetic1.png',window=[0,0,10,10])
        c=self.p.read(self.cid)
        run=c['runs'][0]
        marks=control_fit.submitted(self.frozen,c['files'],run)
        summary={k:v for k,v in run['controlFit'].items() if k!='inspection'}
        old={k:run.get(k) for k in ('id','project','task','processingTime','restarts','control')}
        legacy=control_fit.fingerprint([self.folder.name,old,summary,marks]).hex()
        self.assertNotEqual(legacy,query['inspection'])
        query['inspection']=run['controlFit']['inspection']=legacy
        self.p.forget_task(run)
        self.p.write(c)
        self.p.ready=False
        with patch.object(self.p,'api',side_effect=AssertionError('Offline review contacted the engine')):
            self.assertEqual(len(self.p.control_views(query)['views']),3)
            with Image.open(io.BytesIO(self.p.control_views(query,image=True))) as crop:
                self.assertEqual(crop.getpixel((1,1)),(10,30,180))
            self.assertEqual(self.p.read(self.cid),c)
            frozen=self.frozen.with_name('register.json')
            record=json.loads(frozen.read_bytes())
            record['marks'][0]['sha256']='7'*64
            frozen.write_text(json.dumps(record),encoding='utf8')
            for image in (False,True):
                with self.assertRaisesRegex(ValueError,'verif'):self.p.control_views(query,image=image)

    def test_late_pending_state_reaches_poll_and_invalidates_open_review(self):
        query=self.request_body()
        self.p.fit_reads.clear()
        with patch.object(self.p,'api',side_effect=[self.task,self.task|dict(pending_action=3)]), \
                patch('processing.urllib.request.urlopen') as download:
            c=self.p.refresh(self.cid,poll=True)
        self.assertEqual(c,self.p.read(self.cid))
        self.assertEqual(c['runs'][0]['status'],'Updating')
        self.assertNotIn('controlFit',c['runs'][0])
        download.assert_not_called()
        with self.assertRaisesRegex(ValueError,'changed'):self.p.control_views(query)

    def test_disk_pressure_or_cache_damage_never_changes_engine_metrics(self):
        self.space.return_value=1
        plain=self.refresh()
        self.assertEqual(plain['controlFit']['state'],'matched')
        self.assertNotIn('inspection',plain['controlFit'])
        self.assertFalse(self.path.exists())
        self.space.return_value=4*1024**3
        with patch('control_photos.os.fsync',side_effect=OSError('Synthetic full disk')):
            result=control_photos.save(self.folder,self.run,b'bytes',{}, {})
        self.assertIsNone(result)
        self.assertFalse(list(self.path.parent.iterdir()))
        saved=self.refresh()
        self.assertEqual(engine_review.output_revision(saved),engine_review.output_revision(plain))
        self.assertIn('inspection',saved['controlFit'])
        expected=self.path.read_bytes()
        with patch('control_photos.tempfile.NamedTemporaryFile',side_effect=AssertionError('Unchanged copy rewritten')):
            self.assertEqual(self.refresh(),saved)
        self.path.write_bytes(expected+b' ')
        self.assertEqual(self.refresh(),saved)
        self.assertEqual(self.path.read_bytes(),expected)
        self.path.unlink()
        self.output['features'].pop()
        self.assertNotIn('inspection',self.refresh()['controlFit'])
        self.assertFalse(self.path.exists())

    def test_saved_inspection_survives_engine_removal_but_never_enters_client_material(self):
        query=self.request_body()
        with patch.object(self.p,'api',side_effect=self.api),patch.object(self.p,'asset_response',side_effect=self.asset):
            layer=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic layer')
        state=self.op('read')
        client=self.report(product=layer['id'],revision=state['revision'],
                           brief=dict(title='Synthetic report',limitations='Synthetic only')).decode()
        for secret in (query['inspection'],'synthetic0.png','control-reviews','control-views','gapPx'):
            self.assertNotIn(secret,json.dumps(layer)+client)
        c=self.p.read(self.cid)
        self.p.forget_task(c['runs'][0])
        self.p.write(c)
        self.assertEqual(len(self.p.control_views(query)['views']),3)

    def test_authenticated_review_returns_only_the_requested_point_and_photo(self):
        body=self.request_body()|dict(photo='synthetic1.png')
        test_server.ApiTests.setUp(self)
        self.service.processing=self.p
        auth={'X-ODP-Token':self.service.token}
        def post(op,auth=None,**change):
            return test_server.ApiTests.request(self,'/api/processing/control-'+op,auth,body|change)
        for op in ('views','photo'):
            self.assertEqual(post(op)[0],403)
            self.assertEqual(post(op,auth,point='K')[0],400)
        response,data=post('views',auth)
        self.assertEqual(response,200)
        self.assertEqual(json.loads(data)['point'],'A')
        self.assertNotIn('features',json.loads(data))
        self.assertTrue(post('photo',auth)[1].startswith(b'\xff\xd8'))
        self.assertTrue(post('photo',auth,window=[1,2,50,72])[1].startswith(b'\x89PNG'))
