"""Real loopback requests, isolated local data, and controller access disabled."""
from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import http.client
import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error
import server


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.data=patch.object(server,'DATA',Path(self.temp.name));self.data.start();self.addCleanup(self.data.stop)
        self.service=server.start(0,True)
        self.addCleanup(self.service.server_close);self.addCleanup(self.service.shutdown)
    def request(self,path,headers=None,body=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(self.service.origin+path,data=data,headers=headers or {})
        try:
            with urllib.request.urlopen(req) as response:return response.status,response.read()
        except urllib.error.HTTPError as e:
            with e:return e.code,e.read()
    def test_coverage_reviews_never_save_or_issue_a_mission(self):
        from test_site_coverage import mission
        headers={'X-ODP-Token':self.service.token}
        def snapshot():
            root=Path(self.temp.name)
            return {p.relative_to(root):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob('*') if p.is_file()}
        initial=snapshot()
        self.assertEqual(self.request('/api/coverage/practice',body={})[0],403)
        code,data=self.request('/api/coverage/practice',headers,dict(image=True))
        self.assertEqual(code,200)
        example=json.loads(data)
        self.assertEqual(example['model'],'practice')
        self.assertTrue(example['practice']['image'].startswith('/9j/'))
        self.assertNotIn('mission',example)
        self.assertNotIn('location',example['current']['spots'][0])
        self.assertEqual(self.request('/api/coverage',headers,dict(mission=mission(),minimum=0))[0],400)
        code,data=self.request('/api/coverage',headers,dict(mission=mission(),minimum=4))
        self.assertEqual(code,200)
        area=json.loads(data)
        self.assertEqual(area['minimum'],4)
        self.assertEqual(area['model'],'plan')
        self.assertEqual(len(area['current']['views']),9)
        self.assertEqual(snapshot(),initial)
        self.assertFalse(self.service.jobs)

    def test_phone_visit_fields_and_mixed_target(self):
        headers={'X-ODP-Token':self.service.token}
        def snapshot():
            root = Path(self.temp.name)
            return {p.relative_to(root):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob('*') if p.is_file()}
        initial = snapshot()
        csv = ('latitude,longitude,time_utc,target\n39,-121,2026-01-01T00:00:00Z,SYNTHETIC1\n'
               '39,-121,2026-01-01T00:00:05Z,SYNTHETIC1\n')
        code,body=self.request('/api/phone',headers,{'csv':csv,'repeat':csv.replace('01T','02T')})
        self.assertEqual(code,200)
        visit=json.loads(body)
        self.assertEqual(visit['timing']['elapsedSeconds'],5)
        self.assertEqual(visit['repeat']['gapSeconds'],86395)
        self.assertIsNone(visit['accuracy'])
        for data in ({'csv':csv,'repeat':csv},{'csv':csv.replace('SYNTHETIC1','SYNTHETIC2',1)}):
            code,body=self.request('/api/phone',headers,data)
            self.assertEqual(code,400)
            self.assertIn('error',json.loads(body))
        self.assertEqual(snapshot(),initial)

    def test_token_and_origin_required(self):
        self.assertEqual(self.request('/api/status')[0],403)
        headers={'X-ODP-Token':self.service.token}
        self.assertEqual(self.request('/api/status',headers)[0],200)
        self.assertEqual(self.request('/api/status',headers|{'Origin':'https://attacker.invalid'})[0],403)
        self.assertEqual(self.request('/session.js',{'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(self.request('/session.js',{'Sec-Fetch-Site':'same-site'})[0],403)
    def test_draft_is_saved_outside_browser_origin(self):
        from test_planner import mission
        headers={'X-ODP-Token':self.service.token}
        self.assertEqual(self.request('/api/draft',headers,{'mission':mission()})[0],200)
        code,body=self.request('/api/draft',headers)
        self.assertEqual(code,200);self.assertIsInstance(json.loads(body),dict);self.assertEqual(json.loads(body)['name'],mission()['name'])
        self.assertEqual(json.loads((Path(self.temp.name)/'draft.json').read_text())['home'],[-121,39])

    def test_mission_and_camera_reviews_share_one_service(self):
        from test_planner import mission
        headers={'X-ODP-Token':self.service.token}
        def post(path,payload):
            status,response=self.request('/api/'+path,headers,payload)
            self.assertEqual(status,200,response)
            return json.loads(response)
        planned=post('generate',{'mission':mission()})
        self.assertGreater(len(planned['points']),0)
        report=post('review',{'mission':planned})
        self.assertEqual(report['waypoints'],len(planned['points']))
        self.assertIn('acquisition',report)
        capture=post('processing/create',{'name':'Synthetic linked capture','mission':planned})
        self.assertEqual(post('processing/spacing',{'id':capture['id'],'files':0})['choices'],[])
        self.assertEqual(post('review',{'mission':planned}),report)
        self.assertTrue(post('draft',{'mission':planned})['saved'])
        saved=post('save',{'value':planned})
        library=json.loads(self.request('/api/library',headers)[1])
        self.assertEqual(library['missions'][0]['id'],saved['id'])
        self.assertEqual(library['missions'][0]['points'],planned['points'])

    def test_browser_batch_reuses_connection_and_stops_at_invalid_body(self):
        connection=http.client.HTTPConnection('127.0.0.1',self.service.server_port,timeout=10)
        self.addCleanup(connection.close)
        headers={'X-ODP-Token':self.service.token,'Origin':self.service.origin}
        connection.request('POST','/api/processing/create',b'{"name":"Synthetic batch"}',headers)
        capture=json.loads(connection.getresponse().read())
        first=connection.sock
        self.assertIsNotNone(first)
        total=4*1024*32
        for start in range(0,total,4096):
            path=f"/api/processing/upload?id={capture['id']}&name=synthetic.jpg&offset={start}&total={total}"
            connection.request('POST',path,b's'*4096,headers)
            result=connection.getresponse()
            self.assertEqual(result.status,200)
            self.assertEqual(json.loads(result.read())['received'],start+4096)
            self.assertIs(connection.sock,first)
        connection.request('POST',path,b's'*4096,headers)
        refusal=connection.getresponse()
        self.assertEqual(refusal.status,400)
        self.assertTrue(refusal.will_close)
        refusal.read()
    def test_library_identity_survives_saved_project_id(self):
        from test_planner import mission
        headers={'X-ODP-Token':self.service.token};value=mission();value['id']='a'*32
        code,_=self.request('/api/save',headers,{'id':'b'*32,'value':value})
        self.assertEqual(code,200)
        code,body=self.request('/api/library',headers)
        self.assertEqual(code,200);self.assertEqual(json.loads(body)['missions'][0]['id'],'b'*32)
    def test_bad_host_and_traversal(self):
        self.assertEqual(self.request('/api/status',{'Host':'attacker.invalid','X-ODP-Token':self.service.token})[0],403)
        self.assertEqual(self.request('/../../server.py')[0],404)
    @unittest.skipIf(__import__('os').name=='nt','Creating symlinks requires extra Windows privileges')
    def test_mac_bundle_resource_symlinks(self):
        root=Path(self.temp.name)/'Frameworks';(root/'web').mkdir(parents=True)
        resources=Path(self.temp.name)/'Resources';resources.mkdir();(resources/'index.html').write_text('ODP packaged page')
        (root/'web/dist').symlink_to(resources,target_is_directory=True)
        with patch.object(server,'ROOT',root):
            self.assertEqual(self.request('/'),(200,b'ODP packaged page'))
            self.assertEqual(self.request('/../../../capture.json')[0],404)

    def test_processing_download_ticket_is_scoped_and_expires(self):
        headers={'X-ODP-Token':self.service.token}
        code,body=self.request('/api/processing/create',headers,{'name':'Synthetic capture'})
        self.assertEqual(code,200);cid=json.loads(body)['id']
        code,body=self.request('/api/processing/download-ticket',headers,{'id':cid,'kind':'report'})
        self.assertEqual(code,200);url=json.loads(body)['url']
        self.assertEqual(self.request(url)[0],200)
        self.assertEqual(self.request(url.replace('kind=report','kind=packet'))[0],403)
        self.assertEqual(self.request(url+'wrong')[0],403)
        ticket=url.split('ticket=')[1];self.service.downloads[ticket]['expires']=0
        self.assertEqual(self.request(url)[0],403)

    def asset_ticket(self,cid='a'*32):
        code,body=self.request('/api/processing/download-ticket',{'X-ODP-Token':self.service.token},
                               dict(id=cid,run='b'*32,kind='asset',asset='synthetic.tif'))
        self.assertEqual(code,200)
        return json.loads(body)['url']

    def test_active_download_blocks_stop_and_releases_on_completion(self):
        p=self.service.processing
        c=p.create(dict(name='Synthetic transfer'))
        c['runs']=[dict(id='b'*32,task='synthetic',project=1,status='Completed',assets=['synthetic.tif'])]
        p.write(c)
        url=self.asset_ticket(c['id'])
        reading=threading.Event()
        resume=threading.Event()
        class Paused(io.BytesIO):
            headers={'Content-Length':'9'}
            def read(self,size):
                reading.set()
                if not resume.wait(5):raise TimeoutError('Synthetic stream timed out')
                return super().read(size)
        source=Paused(b'synthetic')
        opened=[]
        def download(*args):
            opened.append(p.delivery_lock.locked())
            return source
        with patch.object(p,'asset_response',side_effect=ValueError('Unexpected request')) as attempted:
            self.assertEqual(self.request(url)[0],400)
            p.ready=True
            with p.engine_lock:self.assertEqual(self.request(url)[0],400)
            attempted.assert_not_called()
        with patch.object(p,'asset_response',side_effect=download),patch.object(p,'compose') as compose:
            with urllib.request.urlopen(self.service.origin+url,timeout=10) as response:
                try:
                    self.assertTrue(reading.wait(3))
                    self.assertEqual(opened,[True])
                    self.assertTrue(p.active())
                    self.assertTrue(p.status()['busy'])
                    with self.assertRaisesRegex(ValueError,'download'):p.stop()
                    with patch.object(p,'api') as api:
                        with self.assertRaisesRegex(ValueError,'download'):
                            p.control(dict(id=c['id'],run='b'*32,action='restart'))
                        api.assert_not_called()
                    self.assertEqual(self.request(url)[0],400)
                    self.assertEqual(self.request('/api/processing/stop',{'X-ODP-Token':self.service.token},{})[0],400)
                    compose.assert_not_called()
                finally:resume.set()
                self.assertEqual(response.read(),b'synthetic')
            self.assertTrue(p.delivery_lock.acquire(timeout=3))
            p.delivery_lock.release()
            self.assertTrue(source.closed)
            self.assertEqual(opened,[True])

    def test_restart_excludes_download_until_asset_list_is_updated(self):
        p=self.service.processing
        p.ready=True
        c=p.create(dict(name='Synthetic restart'))
        c['runs']=[dict(id='b'*32,task='synthetic',project=1,status='Completed',assets=['synthetic.tif'])]
        p.write(c)
        url=self.asset_ticket(c['id'])
        started=threading.Event()
        resume=threading.Event()
        def restart(*args):
            started.set()
            if not resume.wait(5):raise TimeoutError('Synthetic restart timed out')
        req=dict(id=c['id'],run='b'*32,action='restart')
        with patch.object(p,'api',side_effect=restart),patch.object(p,'refresh',side_effect=p.read),ThreadPoolExecutor(1) as pool:
            result=pool.submit(self.request,'/api/processing/control',{'X-ODP-Token':self.service.token},req)
            try:
                self.assertTrue(started.wait(3))
                with patch.object(p,'asset_response',side_effect=ValueError('Unexpected request')) as attempted:
                    self.assertEqual(self.request(url)[0],400)
                    attempted.assert_not_called()
            finally:resume.set()
            code,body=result.result(timeout=5)
            self.assertEqual(code,200)
            run=json.loads(body)['runs'][0]
            self.assertEqual((run['status'],run['assets']),('Queued',[]))
        self.assertFalse(p.submit_lock.locked() or p.delivery_lock.locked())
        code,body=self.request(url)
        self.assertEqual(code,400)
        self.assertIn('not available',json.loads(body)['error'])

    def test_interrupted_output_never_appends_an_error_response(self):
        p=self.service.processing
        p.ready=True
        url=self.asset_ticket()
        class Broken(io.BytesIO):
            def read(self,size):
                block=super().read(size)
                if not block:raise OSError('Synthetic transfer error')
                return block
        for headers in ({},{'Content-Length':'32'}):
            source=Broken(b'partial')
            source.headers=headers
            with self.subTest(headers=headers),patch.object(p,'asset_response',return_value=source):
                with self.assertRaises(http.client.IncompleteRead) as failure:self.request(url)
                self.assertEqual(failure.exception.partial,b'partial')
                self.assertTrue(source.closed)
                self.assertFalse(p.delivery_lock.locked())
        with patch.object(p,'asset_response',side_effect=ValueError('Synthetic unavailable')):
            code,body=self.request(url)
            self.assertEqual((code,json.loads(body)),(400,{'error':'Synthetic unavailable'}))
            self.assertFalse(p.delivery_lock.locked())

    def test_chunked_asset_and_saved_archives_work_without_a_live_source_after_copy(self):
        p=self.service.processing
        p.ready=True
        source=io.BytesIO(b'synthetic file')
        source.headers={}
        with patch.object(p,'asset_response',return_value=source):
            self.assertEqual(self.request(self.asset_ticket()),(200,b'synthetic file'))
        p.ready=False
        archive=Path(self.temp.name)/'synthetic.zip'
        archive.write_bytes(b'synthetic archive')
        for kind,owner,method in [('prepared',p,'delivery_path'),('client',self.service.atlas,'handoff')]:
            path='/api/processing/download?kind='+kind+'&id=synthetic&delivery=synthetic'
            with self.subTest(kind=kind),patch.object(owner,method,return_value=archive):
                with p.delivery_lock:
                    self.assertEqual(self.request(path,{'X-ODP-Token':self.service.token})[0],400)
                self.assertEqual(self.request(path,{'X-ODP-Token':self.service.token}),(200,archive.read_bytes()))
                self.assertTrue(p.delivery_lock.acquire(timeout=3))
                p.delivery_lock.release()

    def test_offline_blocks_controller_mutation(self):
        with self.assertRaisesRegex(ValueError,'disabled'):self.service.usb(lambda:None)
        for path in ('controller','remember-slot','controller-profile','transfer','restore','reset-slot'):
            with self.subTest(path=path):
                self.assertEqual(self.request('/api/'+path,{'X-ODP-Token':self.service.token},{} )[0],400)
        self.assertFalse(self.service.jobs)
        self.assertFalse(list((Path(self.temp.name)/'exports').iterdir()))

if __name__=='__main__':unittest.main()
