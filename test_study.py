"""Synthetic study library only. No real controller, engine, media or private settings."""
import http.client
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server
import study
from test_atlas import FRAME, tif
from transfer import save_json


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.marker = self.root/'study.json'
        self.cid = '1'*32
        self.folder = self.root/'processing'/'captures'/self.cid
        self.folder.mkdir(parents=True)
        self.site = dict(id=self.cid, product='a'*32, title='Synthetic library example',
                         camera='Synthetic', date='2026-01-01', location='Example', photos=1,
                         description='Synthetic map', note='No flight or field evidence.',
                         credit='Synthetic fixture', doi='10.0000/synthetic', crop=[0,0,5,5],
                         steps=[dict(title='Map',detail='Open study',view='map',product='a'*32)])
        self.manifest = dict(format='odp-study-1', sites=[self.site])
        self.capture = dict(id=self.cid, name='Synthetic study', created='2026-01-01',
                            files=[], runs=[], mission=None)
        save_json(self.folder/'capture.json', self.capture)
        self.local = patch.dict(os.environ, ODP_LOCAL_MAPS='0', ODP_STUDY='0')
        self.local.start()
        self.addCleanup(self.local.stop)
        data = patch.object(server,'DATA',self.root)
        data.start()
        self.addCleanup(data.stop)

    def start(self, with_marker=True):
        if with_marker:
            save_json(self.marker,self.manifest)
        self.app = server.start(0,False)
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def request(self, path, body=None, auth=True):
        conn = http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10)
        try:
            headers = {'X-ODP-Token':self.app.token, 'Origin':self.app.origin} if auth else {}
            conn.request('GET' if body is None else 'POST','/api/'+path,
                         None if body is None else json.dumps(body).encode(),headers)
            response = conn.getresponse()
            self.csp = response.getheader('Content-Security-Policy')
            data = response.read()
            return response.status,json.loads(data) if response.getheader('Content-Type')=='application/json' else data
        finally:
            conn.close()

    def test_isolated_without_launcher(self):
        save_json(self.root/'map-provider.json','street')
        self.start()
        self.assertEqual(self.request('status',auth=False)[0],403)
        code, status = self.request('status')
        self.assertEqual(code,200)
        self.assertEqual(status['study']['sites'],[self.site])
        self.assertTrue(status['offline'])
        self.assertEqual(status['maps'],dict(provider='local',locked=True))
        self.assertNotIn('https:',self.csp)
        self.assertEqual(self.request('processing/capture?id='+self.cid),(200,self.capture))
        self.assertFalse((self.root/'missions').exists())
        self.assertFalse((self.root/'processing/settings.json').exists())
        with self.assertRaisesRegex(ValueError,'disabled'):
            self.app.usb(lambda: self.fail('unexpected controller operation'))
        p = self.app.processing
        with patch('processing.subprocess.run') as command, patch('processing.engine_space') as space:
            for op,args in ((p.command,([],)),(p.api,('projects/',)),(p.start,({},)),(p.stop,())):
                with self.assertRaisesRegex(ValueError,'disabled'):
                    op(*args)
            self.assertIsNone(p.docker_space())
            command.assert_not_called()
            space.assert_not_called()

    def test_denied_routes_precede_actions(self):
        self.start()
        for path in ('profile','draft','library','processing/status','processing/activity',
                     'processing/log','processing/options','processing/download?kind=packet'):
            with self.subTest(path=path):
                self.assertEqual(self.request(path),(403,{'error':study.NOTICE}))
        for path in ('start','open','control','stop','submit','refresh','download-ticket','delivery',
                     'storage','notes','upload?id='+self.cid,'create','photo-review','scan-photo',
                     'field/mark','field/import','maps/begin','maps/chunk','maps/client','maps/report',
                     'maps/check','maps/copy','maps/viewer','maps/example','maps/background'):
            with self.subTest(path=path):
                self.assertEqual(self.request('processing/'+path,{}),(403,{'error':study.NOTICE}))
        for path in ('draft','save','search','terrain','transfer','restore','controller','map-provider'):
            with self.subTest(path=path):
                self.assertEqual(self.request(path,{}),(403,{'error':study.NOTICE}))
        self.assertFalse(self.app.jobs)
        self.assertFalse(self.app.downloads)
        self.assertEqual(json.loads((self.folder/'capture.json').read_bytes()),self.capture)

    def test_only_manifest_captures(self):
        self.start()
        other = '2'*32
        extra = self.folder.parent/other
        extra.mkdir()
        save_json(extra/'capture.json',dict(self.capture,id=other))
        save_json(self.root/'processing/storage.json',dict(places=[dict(id='4'*32,path=str(self.root))]))
        code,index = self.request('processing/library')
        self.assertEqual(code,200)
        self.assertEqual([v['id'] for v in index['entries']],[self.cid])
        self.assertEqual(self.app.processing.storage.load()['places'],[])
        self.assertEqual(self.request('processing/capture?id='+other)[0],400)
        self.assertEqual(self.request('processing/maps/read',dict(id=other))[0],400)

    def test_map_measurement_and_reopen(self):
        self.start()
        atlas = self.app.atlas
        data = tif()
        meta = dict(id=self.cid,name='Synthetic study raster',size=len(data),kind='ortho',
                    frame=FRAME,date='2026-01-01')
        token = atlas.command('begin',meta)['upload']
        atlas.chunk(self.cid,token,0,io.BytesIO(data),len(data))
        p = atlas.command('finish',dict(id=self.cid,upload=token))
        layer = dict(id=self.cid,product=p['id'])
        def post(operation,body):
            code,result = self.request('processing/maps/'+operation,body)
            self.assertEqual(code,200)
            return result
        self.assertTrue(post('preview',layer).startswith(b'\x89PNG'))
        rev = post('read',layer)['revision']
        line = post('measure',dict(layer,revision=rev,kind='line',pixels=[[5,5],[8,9]],title='Synthetic line'))
        self.assertAlmostEqual(line['observation']['result']['lengthM'],5)
        doc = post('read',layer)
        self.assertEqual(doc['measurements'],[line['observation']])
        self.assertEqual(doc['checks'],[])
        self.assertFalse((self.root/'processing/settings.json').exists())

    def test_invalid_manifest_and_settings(self):
        os.environ['ODP_STUDY']='1'
        with self.assertRaisesRegex(ValueError,'unavailable'):
            study.load(self.root)
        for value in ([],{},dict(self.manifest,sites=[]),dict(self.manifest,sites=[self.site]*2),
                      *(dict(self.manifest,sites=[dict(self.site,**change)]) for change in (
                          dict(id='invalid'),dict(product=123),dict(doi='bad'),dict(steps=[]),
                          dict(crop=[3,2,1,4]),dict(steps=[dict(self.site['steps'][0],view='reference')])))):
            save_json(self.marker,value)
            with self.assertRaises(ValueError):
                study.load(self.root)
        save_json(self.marker,self.manifest)
        self.assertEqual(study.load(self.root)['sites'],[self.site])
        for name in ('storage.json','settings.json','compose.json'):
            target = self.root/'processing'/name
            save_json(target,{})
            with self.assertRaisesRegex(ValueError,'separate'):
                study.load(self.root)
            target.unlink()

    def test_normal_workspace_unchanged(self):
        self.start(with_marker=False)
        code,status = self.request('status')
        self.assertEqual(code,200)
        self.assertNotIn('study',status)
        self.assertFalse(status['offline'])
        self.assertEqual(status['maps'],dict(provider='street',locked=False))
        self.assertIn('https:',self.csp)
        self.assertTrue((self.root/'processing/settings.json').is_file())
        self.assertEqual(self.request('draft'),(200,None))
