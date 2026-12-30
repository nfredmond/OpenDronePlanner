"""Synthetic guided marks and engine output. Never use these records for a flight."""
from copy import deepcopy
import hashlib
import http.client
import io
import json
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import threading
import zipfile
from unittest.mock import patch

import control_fit
import survey
from test_atlas import MapCase, tif
from test_survey import CONFIG, fake_photo


def response(data):
    stream=io.BytesIO(data)
    stream.headers={'Content-Length':str(len(data))}
    return stream


class FitCase(MapCase):
    def setUp(self):
        super().setUp()
        p=self.processing
        for i in range(3):
            data=fake_photo(i)
            p.upload(self.cid,f'synthetic{i}.png',0,len(data),io.BytesIO(data),len(data))
        c=p.read(self.cid)
        book=survey.import_book(CONFIG,c['files'])
        features=[]
        for j,point in enumerate('ABCDE'):
            observations=[]
            for i in range(3):
                x,y=10*j+i,4*j+2.75
                name=f'synthetic{i}.png'
                book=survey.mark(book,c['files'],dict(point=point,photo=name,x=x,y=y))
                # Non-square images. Distinct 3-4-5 and 6-8-10 pixel triangles.
                k=2 if i==j==0 else 1
                observations.append(dict(shot_id=name,annotated=[x/100,y/80],
                                         reprojected=[(x+3*k)/100,(y+4*k)/80]))
            features.append(dict(type='Feature',geometry=dict(type='Point',coordinates=[0,0,0]),
                                 properties=dict(id=point,observations=observations,
                                                 error=[.003*(j+1),-.004*(j+1),-.002*(j+1)])))
        self.output=dict(type='FeatureCollection',features=features)
        generated=survey.control_bytes(book,c['files'])
        inputs=[{key:f[key] for key in ('name','kind','size','sha256')} for f in c['files']]
        digest=hashlib.sha256(generated).hexdigest()
        inputs.append(dict(name='gcp_list.txt',kind='generated',size=len(generated),sha256=digest))
        self.run=dict(id='2'*32,project=1,task='synthetic',status='Processing',created='now',mode='cpu',options={},
                      inputs=inputs,control=dict(source='register',supplied=5,hash=digest,register=book['id'],
                                                 revision=book['revision']))
        self.frozen=p.field.freeze(c,self.run,book,generated)/'gcp_list.txt'
        c['runs']=[self.run]
        p.write(c)
        p.ready=True
        self.task=dict(status=40,pending_action=None,processing_time=50,available_assets=[control_fit.ASSET,'orthophoto.tif'])
        self.events=[]

    def api(self,path,*args,**kwargs):
        if 'output/' in path:return ['[INFO] Synthetic completion']
        return self.task

    def asset(self,cid,rid,name):
        self.assertTrue(self.processing.delivery_lock.locked())
        self.events.append(name)
        if name=='orthophoto.tif':return response(tif())
        self.assertEqual((cid,rid,name),(self.cid,self.run['id'],control_fit.ASSET))
        return response(json.dumps(self.output).encode())

    def refresh(self,asset=None,*,poll=False):
        p=self.processing
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'clear_uploads'), \
                patch.object(p,'asset_response',side_effect=asset or self.asset):
            c=p.refresh(self.cid,poll=poll)
        self.assertFalse(p.delivery_lock.locked())
        self.assertEqual(c,p.read(self.cid))
        return c['runs'][0]


class FitTests(FitCase):
    def test_full_match_uses_submitted_pixels_and_local_meter_errors(self):
        self.task.update(statistics=dict(area=188569.1963267491,gsd=1.7409863434,
                                         pointcloud=dict(points=5991699)))
        fit=self.refresh()['controlFit']
        self.assertEqual(fit['state'],'matched')
        self.assertEqual((fit['reported'],fit['points'],fit['matched'],fit['marks']),(5,5,15,15))
        self.assertEqual(fit['sha256'],hashlib.sha256(json.dumps(self.output).encode()).hexdigest())
        self.assertAlmostEqual(fit['metrics']['horizontalM'],.005*math.sqrt(11))
        self.assertAlmostEqual(fit['metrics']['verticalM'],.002*math.sqrt(11))
        self.assertAlmostEqual(fit['metrics']['reprojectionPx'],math.sqrt((100+14*25)/15))
        first=fit['rows'][0]
        self.assertEqual((first['point'],first['marks'],first['photo']),('A',3,'synthetic0.png'))
        self.assertAlmostEqual(first['maxPx'],10)
        self.assertAlmostEqual(first['upM'],-.002)
        self.assertEqual(fit,self.refresh(poll=True)['controlFit'])
        self.assertEqual(self.events,[control_fit.ASSET])
        report=self.processing.report(self.cid).decode()
        self.assertIn('Horizontal RMSE 16.58 mm',report)
        self.assertIn('Vertical RMSE 6.63 mm',report)
        self.assertIn('separate checkpoints',report)
        self.assertIn(fit['sha256'],report)
        self.assertIn('188,569.20',report)
        self.assertIn('5,991,699',report)
        self.assertIn('<td>1.74</td>',report)
        self.assertNotIn('1.7409863434',report)
        self.assertIn('<section aria-label="Ground control review">',report)

    def test_untrusted_labels_in_private_record_are_plain_text(self):
        run=self.refresh()
        row=run['controlFit']['rows'][0]
        row['photo']='synthetic&<b>.png'
        row['point']='<script>'
        result=control_fit.report(run)
        self.assertIn('synthetic&amp;&lt;b&gt;.png',result)
        self.assertIn('&lt;script&gt;',result)
        self.assertNotIn('<script>',result)
        run['controlFit'].update(state='mismatch',affected=['<script>'])
        self.assertNotIn('<script>',control_fit.report(run))
        self.assertNotIn('synthetic&amp;',control_fit.report(run))

    def test_missing_changed_duplicate_and_unexpected_marks_hide_statistics(self):
        original=deepcopy(self.output)
        for case in ('point','photo','pixel','extra','duplicate','other-role','repeat-photo','case'):
            with self.subTest(case=case):
                self.task['processing_time']+=1
                self.output=deepcopy(original)
                features=self.output['features']
                obs=features[0]['properties']['observations']
                if case=='point':features.pop()
                if case=='photo':obs.pop()
                if case=='pixel':obs[0]['annotated'][0]+=.0002
                if case=='extra':obs.append(dict(shot_id='PRIVATE.jpg'))
                if case=='duplicate':features.append(features[0])
                if case=='other-role':features[0]['properties']['id']='CHK-PRIVATE'
                if case=='repeat-photo':obs.append(obs[0])
                if case=='case':obs[0]['shot_id']='SYNTHETIC0.PNG'
                run=self.refresh()
                fit=run['controlFit']
                self.assertEqual(fit['state'],'mismatch')
                self.assertEqual(fit['extra'],int(case in ('extra','duplicate','other-role','repeat-photo','case')))
                self.assertEqual(fit['affected'],['E' if case=='point' else 'A'])
                self.assertNotIn('metrics',fit)
                self.assertNotIn('PRIVATE',json.dumps(fit))
                self.assertIn('controlMismatch',run['engineReview']['codes'])
                self.assertNotIn('Horizontal RMSE',self.processing.report(self.cid).decode())

    def test_submitted_pixels_allow_only_a_small_serialization_difference(self):
        obs=self.output['features'][0]['properties']['observations'][0]
        obs['annotated'][1]+=.009/80
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        self.task['processing_time']+=1
        obs['annotated'][1]+=.002/80
        self.assertEqual(self.refresh()['controlFit']['state'],'mismatch')

    def test_bad_numbers_and_partial_responses_never_look_like_zero(self):
        first=self.output['features'][0]['properties']
        for value in (None,[True,0,0],[1,0],[0,float('nan'),0],[0,0,float('inf')],[1e307,0,0],['1',1,1]):
            with self.subTest(value=value):
                first['error']=value
                self.assertEqual(self.refresh()['controlFit']['state'],'unavailable')
        first['error']=[0,0,0]
        bad=response(json.dumps(self.output).encode())
        bad.headers['Content-Length']='1'
        for data in (bad,response(b'{'),response(b'null'),response(b'[]')):
            run=self.refresh(lambda *args:data)
            self.assertEqual(run['controlFit'],dict(state='unavailable'))
            self.assertEqual(run['engineReview']['codes'],['controlUnknown'])
        with patch.object(control_fit,'MAX_BYTES',self.frozen.stat().st_size+1):
            self.assertEqual(self.refresh()['controlFit']['state'],'unavailable')
        whole=json.dumps(self.output).encode()
        with patch.object(control_fit,'MAX_BYTES',len(whole)):
            large=response(whole+b' ')
            large.headers={}
            self.assertEqual(self.refresh(lambda *args:large)['controlFit']['state'],'unavailable')
        duplicate=whole.replace(b'"id": "A"',b'"id": "B", "id": "A"',1)
        self.assertNotEqual(duplicate,whole)
        self.assertEqual(self.refresh(lambda *args:response(duplicate))['controlFit']['state'],'unavailable')
        def broken(*args):raise http.client.IncompleteRead(b'PRIVATE')
        self.assertEqual(self.refresh(broken)['controlFit'],dict(state='unavailable'))
        recovered=self.refresh()
        self.assertEqual(recovered['controlFit']['state'],'matched')
        self.assertEqual(recovered['engineReview']['codes'],[])

    def test_verify_both_frozen_records_and_photo_identity(self):
        p=self.processing
        original=p.read(self.cid)
        submission=self.frozen.with_name('submission.json')
        saved=submission.read_bytes()
        for case in ('hash','input','size','id','photo','manifest','width','orientation','ambiguous','damaged'):
            with self.subTest(case=case):
                c=deepcopy(original)
                run=c['runs'][0]
                manifest=json.loads(saved)
                if case=='hash':
                    manifest['control']['hash']=run['control']['hash']='a'*64
                if case=='input':
                    manifest['inputs'][-1]['sha256']=run['inputs'][-1]['sha256']='b'*64
                if case=='size':
                    manifest['inputs'][-1]['size']=run['inputs'][-1]['size']=1
                if case=='id':manifest['id']='4'*32
                if case=='photo':c['files'][0]['sha256']='f'*64
                if case=='manifest':
                    manifest['inputs'][0]['sha256']=run['inputs'][0]['sha256']='f'*64
                if case=='width':c['files'][0]['width']=False
                if case=='orientation':c['files'][0]['orientation']=6
                if case=='ambiguous':c['files'].append(c['files'][0])
                submission.write_bytes(b'{' if case=='damaged' else json.dumps(manifest).encode())
                p.write(c)
                result=self.refresh(poll=True)
                self.assertEqual(result['controlFit'],dict(state='inputUnavailable'))
                self.assertEqual(result['engineReview']['codes'],['controlUnknown'])
                self.assertEqual(self.events,[])
        submission.write_bytes(saved)
        p.write(original)
        self.assertEqual(self.refresh(poll=True)['controlFit']['state'],'matched')

    def test_frozen_register_must_agree_with_the_actual_submission(self):
        register=self.frozen.with_name('register.json')
        saved=register.read_bytes()
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        for key in ('point','marks','revision','id','duplicate','missing'):
            book=json.loads(saved)
            if key=='point':book['points'][-1]['description']='Synthetic changed field notes'
            if key=='marks':book['marks'][0]['x']+=.00000001
            if key in ('revision','id'):book[key]='0'*64
            if key=='duplicate':register.write_bytes(b'{"marks":[],'+saved.lstrip()[1:])
            elif key=='missing':register.unlink()
            else:register.write_text(json.dumps(book),encoding='utf8')
            with self.subTest(case=key):
                self.assertEqual(self.refresh(poll=True)['controlFit'],dict(state='inputUnavailable'))
        register.write_bytes(saved)
        with patch.object(control_fit,'MAX_REGISTER',len(saved)-1):
            self.assertEqual(self.refresh()['controlFit'],dict(state='inputUnavailable'))
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        # Coherent edits to control text and its two hash records cannot
        # replace the marks that were frozen when the inputs were selected.
        replaced=self.frozen.read_bytes().replace(b'2.750000 ',b'3.750000 ',1)
        self.assertNotEqual(replaced,self.frozen.read_bytes())
        self.frozen.write_bytes(replaced)
        c=self.processing.read(self.cid)
        run=c['runs'][0]
        submission=self.frozen.with_name('submission.json')
        original=json.loads(submission.read_bytes())
        for record in (run,original):
            record['inputs'][-1]['sha256']=record['control']['hash']=hashlib.sha256(replaced).hexdigest()
        submission.write_text(json.dumps(original),encoding='utf8')
        self.processing.write(c)
        self.assertEqual(self.refresh()['controlFit'],dict(state='inputUnavailable'))

    def test_explicit_refresh_and_cache_expiry_recheck_same_duration_assets(self):
        first=self.refresh(poll=True)['controlFit']
        self.output['features'][0]['properties']['observations'].pop()
        self.assertEqual(self.refresh(poll=True)['controlFit'],first)
        self.assertEqual(len(self.events),1)
        changed=self.refresh()
        self.assertEqual(changed['controlFit']['state'],'mismatch')
        self.assertEqual(changed['engineReview']['codes'],['controlMismatch'])
        self.assertEqual(len(self.events),2)
        self.output['features'][0]['geometry']['coordinates']=[0,None,3]
        with patch.object(control_fit,'POLL_CACHE_SECONDS',0):
            self.assertEqual(self.refresh()['controlFit'],dict(state='unavailable'))
        self.assertEqual(self.refresh(poll=True)['controlFit'],dict(state='unavailable'))
        self.assertEqual(self.refresh(poll=True)['controlFit'],dict(state='unavailable'))
        self.assertEqual(len(self.events),4)
        self.processing.fit_reads.clear()
        self.refresh(poll=True)
        self.assertEqual(len(self.events),5)

    def test_new_map_never_reuses_an_earlier_good_fit(self):
        self.assertEqual(self.refresh(poll=True)['controlFit']['state'],'matched')
        self.output['features'].pop()
        p=self.processing
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=self.asset):
            layer=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic layer')
        self.assertEqual(layer['source']['engineFindings'],['controlMismatch'])
        self.assertEqual(self.events,[control_fit.ASSET,control_fit.ASSET,'orthophoto.tif',control_fit.ASSET])
        self.assertFalse(p.delivery_lock.locked())

    def test_pending_restart_and_partial_tasks_never_restore_old_outputs(self):
        p=self.processing
        before=self.refresh()
        self.assertEqual(before['controlFit']['state'],'matched')
        args=dict(id=self.cid,run=self.run['id'],action='restart')
        self.task.update(pending_action=3,statistics=dict(area=500))
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'clear_uploads'), \
                patch.object(p,'asset_response',side_effect=self.asset):
            run=p.control(args)['runs'][0]
            self.assertEqual(run['status'],'Updating')
            self.assertFalse(run['assets'])
            self.assertIsNone(run['statistics'])
            self.assertIsNone(run['processingTime'])
            self.assertNotIn('controlFit',run)
            self.assertNotIn('engineReview',run)
            self.assertNotIn('Horizontal RMSE',p.report(self.cid).decode())
            with self.assertRaisesRegex(ValueError,'unavailable'):
                self.op('cache',run=run['id'],asset='orthophoto.tif',name='Forbidden old map')
            with self.assertRaisesRegex(ValueError,'Wait for processing'):
                p.build_delivery(dict(id=self.cid,run=run['id'],assets=['orthophoto.tif']))
            with self.assertRaisesRegex(ValueError,'engine action'):
                p.control(args)
        for pending in (1,2,3,4,5,6,0,'unknown'):
            self.task['pending_action']=pending
            self.assertEqual(self.refresh(poll=True)['status'],'Updating')
        self.task.pop('pending_action')
        self.assertEqual(self.refresh()['status'],'Updating')
        self.task.update(pending_action=None,partial=True)
        self.assertEqual(self.refresh()['status'],'Updating')
        self.task.update(partial=False,status=20)
        running=self.refresh()
        self.assertEqual(running['status'],'Processing')
        self.assertEqual(running['assets'],[])
        self.assertEqual(self.events,[control_fit.ASSET])
        self.task['status']=40
        self.output['features'].pop()
        self.assertEqual(self.refresh(poll=True)['controlFit']['state'],'mismatch')
        self.assertFalse(p.submit_lock.locked() or p.delivery_lock.locked())

    def test_live_download_needs_current_completed_task(self):
        p=self.processing
        for diff in (dict(pending_action=3),dict(status=20),dict(available_assets=[]),
                     dict(partial=True),dict(processing_time=51)):
            run=self.refresh()
            with self.subTest(change=diff),patch.object(p,'api',return_value=self.task|diff), \
                    patch('processing.urllib.request.urlopen') as readable:
                with self.assertRaisesRegex(ValueError,'changed'):
                    p.asset_response(self.cid,run['id'],control_fit.ASSET)
                readable.assert_not_called()
                saved=p.read(self.cid)['runs'][0]
                self.assertEqual(saved['status'],'Updating')
                self.assertFalse(saved['assets'])
                self.assertNotIn('controlFit',saved)

    def test_pending_during_final_optional_read_rejects_both_transfers(self):
        p=self.processing
        p.token='synthetic'
        body=dict(id=self.cid,run=self.run['id'],assets=['orthophoto.tif'])
        for optional in (control_fit.ASSET,'shots.geojson'):
            self.task.update(available_assets=[optional,'orthophoto.tif'],statistics={'area':100})
            for action in ('map','archive'):
                after=0
                copied=False
                def api(path,**kwargs):
                    nonlocal after
                    if 'output/' in path:return ['[INFO] Synthetic']
                    if copied:after+=1
                    # The final refresh sees completion. Only the asset preflight sees a restart.
                    return self.task | dict(pending_action=3 if after==2 else None)
                def download(req,**kwargs):
                    nonlocal copied
                    if req.full_url.endswith('orthophoto.tif'):
                        copied=True
                        return response(tif())
                    return response(b'Unreadable synthetic evidence')
                with self.subTest(action=action,optional=optional),patch.object(p,'api',side_effect=api), \
                        patch.object(p,'clear_uploads'),patch('processing.urllib.request.urlopen',side_effect=download):
                    with self.assertRaisesRegex(ValueError,'task changed'):
                        if action=='map':self.op('cache',run=body['run'],asset='orthophoto.tif',name='Synthetic')
                        else:p.build_delivery(body)
                    self.assertEqual(after,2)
                    run=p.read(self.cid)['runs'][0]
                    self.assertEqual((run['status'],run['assets'],run['statistics']),('Updating',[],None))
                    self.assertFalse({'shotRecord','engineReview','controlFit'} & run.keys())
                    self.assertFalse(self.op('read')['products'])
                    self.assertFalse(list((self.atlas.folder(self.cid)/'incoming').glob('*.part')))
                    self.assertFalse(list((p.capture_path(self.cid)/'deliveries').glob('*')))
                    self.assertFalse(p.delivery_lock.locked())

    def test_private_archive_distinguishes_unchecked_history_from_selected_outputs(self):
        p=self.processing
        first=self.refresh()
        c=p.read(self.cid)
        old=dict(first,id='6'*32,task='synthetic-old')
        c['runs'].append(old)
        p.write(c)
        def api(path,**kwargs):
            if 'synthetic-old' in path:return self.task | dict(pending_action=3)
            return self.api(path,**kwargs)
        with patch.object(p,'api',side_effect=api),patch.object(p,'asset_response',side_effect=self.asset):
            result=p.build_delivery(dict(id=self.cid,run=first['id'],assets=['orthophoto.tif']))
        with zipfile.ZipFile(p.delivery_path(self.cid,result['id'])) as z:
            manifest=json.loads(z.read('capture-manifest.json'))
            report=z.read('report.html').decode()
        self.assertEqual(manifest['outputArchive'],dict(run=first['id'],historicalRuns=[old['id']]))
        self.assertEqual(report.count('Selected run'),1)
        self.assertEqual(report.count('Historical record'),1)
        self.assertIn('not refreshed for the archive',report.split('synthetic-old')[0])
        self.assertNotIn('outputArchive',p.read(self.cid))

    def test_download_contention_defers_poll_instead_of_erasing_review(self):
        p=self.processing
        before=self.refresh()
        p.fit_reads.clear()
        started=threading.Event()
        resume=threading.Event()
        def pause_transfer():
            with p.delivery():
                started.set()
                if not resume.wait(5):raise TimeoutError('Paused synthetic download')
        with ThreadPoolExecutor(1) as pool:
            transfer=pool.submit(pause_transfer)
            try:
                self.assertTrue(started.wait(3))
                with patch.object(p,'api',side_effect=self.api) as status,patch.object(p,'asset_response') as asset:
                    self.assertEqual(p.refresh(self.cid,poll=True)['runs'][0],before)
                    status.assert_not_called()
                    self.assertEqual(p.refresh(self.cid)['runs'][0],before)
                    asset.assert_not_called()
                    self.assertEqual(p.fit_reads,{})
            finally:resume.set()
            transfer.result(timeout=3)
        self.output['features'].pop()
        self.assertEqual(self.refresh(poll=True)['controlFit']['state'],'mismatch')
        self.assertEqual(self.events,[control_fit.ASSET]*2)

    def test_many_runs_share_a_bounded_fair_poll_budget_including_failures(self):
        p=self.processing
        c=p.read(self.cid)
        frozen=json.loads(self.frozen.with_name('register.json').read_bytes())
        for i in range(1,33):
            run=dict(self.run,id=f'{i:032x}',task=f'synthetic-{i}')
            p.field.freeze(c,run,frozen,self.frozen.read_bytes())
            c['runs'].append(run)
        p.write(c)
        reads=Counter()
        def retrieve(cid,rid,asset):
            reads[rid]+=1
            if int(rid,16)%2:raise OSError('Synthetic missing asset')
            return response(json.dumps(self.output).encode())
        with patch('control_fit.time.monotonic',return_value=1000):
            for _ in range(12):
                old=reads.total()
                self.refresh(retrieve,poll=True)
                self.assertLessEqual(reads.total()-old,4)
        self.assertEqual(reads,Counter(r['id'] for r in c['runs']))
        self.assertEqual(Counter(r['controlFit']['state'] for r in p.read(self.cid)['runs']),
                         Counter(matched=17,unavailable=16))
        with patch('control_fit.time.monotonic',return_value=1061):
            self.refresh(retrieve,poll=True)
        self.assertEqual(reads.total(),37)

    def test_changed_evidence_blocks_map_and_archive_without_exposing_digest(self):
        p=self.processing
        def changed(cid,rid,name):
            if name=='orthophoto.tif':
                self.output['features'][0]['properties']['error'][0]+=5
            return self.asset(cid,rid,name)
        body=dict(id=self.cid,run=self.run['id'],assets=['orthophoto.tif'])
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic layer')
            self.assertFalse(self.op('read')['products'])
            self.assertFalse(list((self.atlas.folder(self.cid)/'incoming').glob('*.part')))
            with self.assertRaisesRegex(ValueError,'changed'):
                p.build_delivery(body)
            self.assertFalse(list((p.capture_path(self.cid)/'deliveries').iterdir()))
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=self.asset):
            layer=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic layer')
        fit=p.read(self.cid)['runs'][0]['controlFit']
        self.assertEqual(fit['state'],'matched')
        self.assertNotIn(fit['sha256'],json.dumps(layer))
        self.assertNotIn('synthetic0.png',json.dumps(layer))
        self.assertFalse(p.delivery_lock.locked())

    def test_archived_control_bytes_must_match_both_review_reads(self):
        p=self.processing
        def changed(*args):
            original=self.asset(*args)
            if len(self.events)==2:
                with original as stream:return response(stream.read()+b' ')
            return original
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'control result changed'):
                p.build_delivery(dict(id=self.cid,run=self.run['id'],assets=[control_fit.ASSET]))
        self.assertFalse(list((p.capture_path(self.cid)/'deliveries').iterdir()))

    def test_recheck_after_input_or_response_change_and_restart(self):
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        original=self.frozen.read_bytes()
        self.frozen.write_bytes(original+b' ')
        self.assertEqual(self.refresh()['controlFit']['state'],'inputUnavailable')
        self.frozen.write_bytes(original)
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        self.task['available_assets']=['orthophoto.tif']
        self.assertEqual(self.refresh()['controlFit']['state'],'notReported')
        self.task['available_assets'].append(control_fit.ASSET)
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        self.task['status']=20
        self.assertNotIn('controlFit',self.refresh())
        self.task['status']=40
        self.assertEqual(self.refresh()['controlFit']['state'],'matched')
        p=self.processing
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'refresh',side_effect=p.read):
            p.control(dict(id=self.cid,run=self.run['id'],action='restart'))
        self.assertNotIn('controlFit',p.read(self.cid)['runs'][0])

    def test_asset_failure_does_not_block_maps_or_disclose_engine_errors(self):
        def unavailable(*args):raise OSError('PRIVATE PATH')
        run=self.refresh(unavailable)
        self.assertEqual(run['controlFit']['state'],'unavailable')
        self.assertNotIn('PRIVATE PATH',json.dumps(run))
        self.output['features'].pop()
        p=self.processing
        with patch.object(p,'api',side_effect=self.api),patch.object(p,'asset_response',side_effect=self.asset):
            layer=self.op('cache',run=self.run['id'],asset='orthophoto.tif',name='Synthetic layer')
        self.assertEqual(layer['source']['engineFindings'],['controlMismatch'])
        state=self.op('read')
        client=self.report(product=layer['id'],revision=state['revision'],brief=dict(title='Synthetic report',limitations='Synthetic only')).decode()
        self.assertIn('Reported ground control differs',client)
        for value in ('synthetic0.png','controlFit','Largest gap','Reprojection RMS','gcp_list.txt'):
            self.assertNotIn(value,json.dumps(layer)+client)

    def test_external_or_no_control_never_assumes_point_roles(self):
        for source in ('none','uploaded'):
            c=self.processing.read(self.cid)
            c['runs'][0]['control']['source']=source
            self.processing.write(c)
            self.assertNotIn('controlFit',self.refresh())
            self.assertEqual(self.events,[])
