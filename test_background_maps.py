"""Synthetic planning backdrops. No flight files, hardware or public tile requests."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from pyproj import Transformer

import background_maps
from test_atlas import MapCase, tif
import test_server


class BackgroundTests(MapCase):
    def setUp(self):
        super().setUp()
        self.maps=background_maps.BackgroundMaps(self.processing.root)
        self.maps.choose(dict(provider='local'))
        self.data=np.zeros((3,100,120),dtype='uint8')
        self.data[1,:,:]=51
        self.data[0,40:60,10:30]=240
        self.data[2,60:90,70:110]=229
        self.p=self.upload(tif(self.data,nodata=None))
        self.item=dict(id=self.cid,product=self.p['id'],sha256=self.p['sha256'])

    def submit(self,action,**kw):
        return self.maps.command(self.atlas,action,self.item|kw)

    def test_reprojected_markers_and_zoom_are_display_only(self):
        self.upload(kind='dsm')
        snapshot=self.op('read')
        choices=self.submit('backgrounds')
        self.assertEqual(len(choices['items']),1)
        self.assertNotIn('PRIVATE NOTES',json.dumps(choices))
        bounds=self.submit('background-info')['bounds']
        west,south,east,north=bounds
        merc=Transformer.from_crs(4326,3857,always_xy=True)
        grid=Transformer.from_crs(32610,3857,always_xy=True)
        for crop in (bounds, [west,south,(west+east)*.5,north]):
            png=self.submit('background',width=476,height=398,bounds=crop)
            image=np.array(Image.open(io.BytesIO(png)))
            self.assertEqual(image.shape,(398,476,4))
            a,b=merc.transform(*crop[:2])
            c,d=merc.transform(*crop[2:])
            for i,j,channel in [(20,50,0),(90,75,2)]:
                u,v=grid.transform(600000+i,4300050-j)
                if not a<=u<c:continue
                rows,cols=np.where(image[:,:,channel]>200)
                self.assertAlmostEqual(cols.mean()+.5,(u-a)*476/(c-a),delta=.7)
                self.assertAlmostEqual(rows.mean()+.5,(d-v)*398/(d-b),delta=.7)
            self.assertTrue(np.any(image[:,:,3]==0))
        self.assertEqual(snapshot,self.op('read'))
        self.assertEqual(self.op('verify',product=self.p['id'])['sha256'],self.p['sha256'])

    def test_alpha_nodata_and_invalid_windows(self):
        for payload in (tif(np.pad(np.ones((40,40),dtype='float32'),5,constant_values=-9999)),
                        tif(np.concatenate([self.data,np.pad(np.full((1,90,110),255,dtype='uint8'),((0,0),(5,5),(5,5)))]),nodata=None)):
            p=self.upload(payload)
            self.item.update(product=p['id'],sha256=p['sha256'])
            box=self.submit('background-info')['bounds']
            form=dict(width=88,height=88,bounds=box)
            image=Image.open(io.BytesIO(self.submit('background',**form)))
            self.assertEqual(image.getpixel((44,44))[3],255)
            self.assertEqual(image.getpixel((2,2))[3],0)
            for params in [dict(width=True),dict(height=2049),dict(width=0),dict(bounds=box[:3]),
                           dict(bounds=[-180,-90,180,90]),dict(bounds=[0,1,2,3]),dict(bounds=[float('nan')]*4),
                           dict(sha256='wrong')]:
                with self.subTest(params=params), self.assertRaises(ValueError):
                    self.submit('background',**(form|params))

    def test_only_verified_originals_in_local_mode(self):
        book=self.atlas.read(self.cid)
        for modified in [dict(type='example'),dict(type='file',copyOf={'product':'synthetic'})]:
            book['products'][0]['source']=modified
            self.atlas.save(book)
            self.assertFalse(self.submit('backgrounds')['items'])
            with self.assertRaises(ValueError):self.submit('background-info')
        book['products'][0]['source']=dict(type='file')
        self.atlas.save(book)
        with patch.object(self.maps,'provider','street'),self.assertRaisesRegex(ValueError,'Local maps'):
            self.submit('background-info')
        file=self.atlas.path(self.cid,self.p)
        file.write_bytes(file.read_bytes()[:-1]+b'\x99')
        with self.assertRaisesRegex(ValueError,'changed'):self.submit('background-info')


class PrivacyTests(unittest.TestCase):
    def test_setting_persists_and_invalid_settings_do_not_start_a_network_map(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,ODP_LOCAL_MAPS='0'):
            root=Path(tmp)
            reader=background_maps.BackgroundMaps
            self.assertEqual(reader(root).provider,'street')
            reader(root).choose(dict(provider='local'))
            with self.assertRaisesRegex(ValueError,'Local maps'):reader(root).require_online()
            reader(root).choose(dict(provider='topo'))
            with patch.dict(os.environ,ODP_LOCAL_MAPS='1'):
                self.assertEqual(reader(root).status(),dict(provider='local',locked=True))
                with self.assertRaisesRegex(ValueError,'locked'):reader(root).choose(dict(provider='street'))
                reader(root).choose(dict(provider='local'))
            self.assertEqual(reader(root).provider,'topo')
            reader(root).path.write_text('not JSON')
            self.assertEqual(reader(root).provider,'local')

    def test_authenticated_switch_stops_online_search_and_usgs(self):
        api=test_server.ApiTests()
        self.addCleanup(api.doCleanups)
        with patch.dict(os.environ,ODP_LOCAL_MAPS='0'):api.setUp()
        headers={'X-ODP-Token':api.service.token}
        body=dict(provider='local')
        self.assertEqual(api.request('/api/map-provider',{},body)[0],403)
        self.assertEqual(api.request('/api/map-provider',headers,body)[0],200)
        self.assertEqual(json.loads(api.request('/api/status',headers)[1])['maps']['provider'],'local')
        with patch.object(api.service,'job',side_effect=AssertionError('Must not start a network job')):
            for action,params in [('search',dict(query='synthetic')),('terrain',dict(source='usgs'))]:
                code,data=api.request('/api/'+action,headers,params)
                self.assertEqual(code,400)
                self.assertIn('Local maps',json.loads(data)['error'])
        url='/api/processing/maps/backgrounds'
        self.assertEqual(api.request(url,{},{})[0],403)
        self.assertEqual(json.loads(api.request(url,headers,{})[1])['items'],[])
        self.assertEqual(api.request('/api/map-provider',headers,dict(provider='unspecified'))[0],400)
        self.assertEqual(api.request('/api/map-provider',headers,dict(provider='street'))[0],200)
