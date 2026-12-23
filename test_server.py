"""Real loopback requests, isolated local data, and controller access disabled."""
import json
import http.client
from pathlib import Path
import tempfile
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

    def test_offline_blocks_controller_mutation(self):
        with self.assertRaisesRegex(ValueError,'disabled'):self.service.usb(lambda:None)
        self.assertEqual(self.request('/api/reset-slot',{'X-ODP-Token':self.service.token},{} )[0],400)

if __name__=='__main__':unittest.main()
