"""Synthetic guided marks and engine output. Never use these records for a flight."""
from copy import deepcopy
import hashlib
import http.client
import io
import json
import math
from unittest.mock import patch

import control_fit
import survey
from test_atlas import MapCase, tif
from test_survey import CONFIG, fake_photo


def response(data):
    stream=io.BytesIO(data)
    stream.headers={'Content-Length':str(len(data))}
    return stream


class FitTests(MapCase):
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
        self.task=dict(status=40,processing_time=50,available_assets=[control_fit.ASSET,'orthophoto.tif'])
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
        for case in ('hash','input','size','id','photo','width','orientation','ambiguous','damaged'):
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
