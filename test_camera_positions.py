"""Synthetic camera solutions. No flight, receiver, controller or Docker required."""
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import camera_positions as positions
import test_server
from processing import Processing

CSV = """filename,longitude,latitude,altitude_m,horizontal_m,vertical_m,solution
synthetic-A.jpg,-121,39,84.51,.021,.042,RTK fixed
synthetic-B.jpg,-121.0001,39,84.63,.030,.050,PPK fixed
"""
NOTE = 'Synthetic camera centers. WGS 84 ellipsoidal height in meters.'


def jpeg(secondary=None):
    exif = Image.Exif()
    exif[271] = 'Autel Robotics'
    exif[272] = 'XT705'
    exif[34853] = {1:'N',2:(39.,0.,0.),3:'W',4:(121.,0.,0.),5:b'\0',6:84.51}
    out = io.BytesIO()
    photo=Image.new('RGB',(32,24),'black')
    if secondary is None:
        photo.save(out,'JPEG',exif=exif)
    else:
        photo.save(out,'MPO',exif=exif,save_all=True,append_images=[Image.new('RGB',(16,12))])
    tags = (b'xmlns:drone="http://www.dji.com/drone-dji/1.0/" drone:GpsLatitude="39" '
            b'drone:GpsLongtitude="-121" drone:AbsoluteAltitude="84.51" drone:RtkFlag="50" '
            b'drone:RtkStdLon=".009" drone:RtkStdLat=".014" drone:RtkStdHgt=".025"')
    # Standalone synthetic APP1 segment. No camera identity beyond the tested tag schema.
    content = out.getvalue()
    if secondary is not None:
        # Pillow writes a little-endian MP index with the second type unspecified.
        # Set its type using the MPEntry offset stored in the 0xB002 field.
        start=content.index(b'MPF\x00')+4
        tag=content.index(b'\x02\xb0\x07\x00',start)
        pos=start+int.from_bytes(content[tag+8:tag+12],'little')+16
        content=content[:pos]+secondary.to_bytes(4,'little')+content[pos+4:]
    return content[:2] + b'\xff\xe1'+(len(tags)+2).to_bytes(2,'big')+tags+content[2:]


class PositionTests(unittest.TestCase):
    def setUp(self):
        engine=patch('processing.engine_space',return_value=None)
        engine.start()
        self.addCleanup(engine.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Processing(tmp.name)
        self.cid = self.p.create(dict(name='Synthetic camera intake'))['id']
        self.body = dict(id=self.cid,preset='custom')
        for name in ['synthetic-A.jpg','synthetic-B.jpg']:
            self.add(name, jpeg())
        self.p.ready = True

    def add(self,name,content):
        return self.p.upload(self.cid,name,0,len(content),io.BytesIO(content),len(content))

    def form(self,source,**kw):
        return self.body|dict(cameraInput=dict(source=source,heightNote=NOTE,**kw))

    def verified(self,source,**kw):
        form = self.form(source,**kw)
        record = positions.preview(self.p,form)
        form['cameraInput'].update(confirmed=True,review=record['review'])
        return form

    def test_autel_adapter_double_weights_and_corroboration(self):
        form = self.verified('autel')
        report = positions.preview(self.p,form)
        self.assertEqual(report['horizontal'],[.028,.028,2])
        self.assertEqual(report['vertical'],[.05,.05,2])
        self.assertLess(report['offset']['worstM'],1e-6)  # A micrometre: chips round the projection differently.
        output = positions.preview(self.p,form,export=True)
        self.assertEqual(hashlib.sha256(output).hexdigest(),report['sha256'])
        self.assertIn(b'nan nan nan 0.02800000 0.05000000',output)
        path = self.p.capture_path(self.cid)/'media'/'synthetic-B.jpg'
        good = path.read_bytes()
        path.write_bytes(good+b'unchanged headers but different bytes')
        with self.assertRaisesRegex(ValueError,'changed on disk'):
            positions.preview(self.p,form,export=True)
        for old,new in [(b'"50"',b'"34"'),(b'"-121"',b'"-120"'),(b'84.51',b'88.51'),
                        (b'".009"',b'".000"'),(b'XT705',b'OTHER'),(b'RtkStdHgt',b'BadHeight')]:
            path.write_bytes(good.replace(old,new))
            with self.subTest(field=old),self.assertRaises(ValueError):
                positions.geotagged_camera(path)

    def test_autel_primary_with_thumbnail_is_one_position(self):
        path = self.p.capture_path(self.cid)/'media'/'synthetic-A.jpg'
        expected=positions.geotagged_camera(path)
        path.write_bytes(jpeg(0x010001))
        with Image.open(path) as original:
            self.assertEqual((original.format,original.n_frames),('MPO',2))
            self.assertTrue(positions.primary_jpeg(original))
            original.seek(1)
            self.assertFalse(positions.primary_jpeg(original))
        self.assertEqual(positions.geotagged_camera(path),expected)
        for other in (0,0x020001,0x020002,0x020003):
            path.write_bytes(jpeg(other))
            with self.subTest(mp_type=other),self.assertRaisesRegex(ValueError,'XT705'):
                positions.geotagged_camera(path)

    def test_csv_import_and_live_review(self):
        self.add('synthetic.csv',b'\xef\xbb\xbf'+CSV.replace(',',';').encode())
        form = self.verified('csv',file='synthetic.csv')
        result = positions.preview(self.p,form)
        self.assertEqual(result['matched'],2)
        self.assertAlmostEqual(result['offset']['worstM'],8.66,delta=.02)
        self.assertEqual(result['height'],[84.51,84.63,2])
        form['cameraInput']['heightNote']='Synthetic changed source'
        with self.assertRaisesRegex(ValueError,'current photo'):
            positions.preview(self.p,form,export=True)
        form['cameraInput']['heightNote']=NOTE
        self.add('synthetic-C.jpg',jpeg())
        with self.assertRaisesRegex(ValueError,'every selected photo'):
            positions.preview(self.p,form,export=True)
        for value in [CSV.replace('RTK fixed','Float'), CSV.replace('84.51',''),
                      CSV.replace('.021','0'), CSV.replace('39','nan'),CSV.replace('B.jpg','A.jpg'),
                      CSV.replace('longitude','lat'),CSV.replace('horizontal_m','horizontal_ft')]:
            with self.assertRaises(ValueError):
                positions.csv_positions(value)

    def test_original_geo_requires_choice_and_preserves_exact_bytes(self):
        data = b'\xef\xbb\xbfEPSG:4326\r\n# public synthetic\r\nsynthetic-A.jpg -121 39 84.21\r\nextra.jpg -120 37\r\n'
        self.add('geo.txt',data)
        with self.assertRaisesRegex(ValueError,'explicitly review'):
            self.p.submit(self.body)
        original = self.form('uploaded')
        report = positions.preview(self.p,original)
        self.assertEqual((report['matched'],report['missing'],report['extra']),(1,1,1))
        self.assertEqual(report['missingExamples'],['synthetic-B.jpg'])
        self.assertTrue(any('uncertainties' in v for v in report['warnings']))
        with self.assertRaisesRegex(ValueError,'current photo'):
            self.p.submit(original)
        approved = self.verified('uploaded')
        self.assertEqual(positions.preview(self.p,approved,export=True),data)
        self.add('synthetic-C.jpg',jpeg())
        with self.assertRaisesRegex(ValueError,'current photo'):
            self.p.submit(approved)
        path = self.p.capture_path(self.cid)/'media'/'geo.txt'
        path.write_bytes(b'edited')
        with self.assertRaisesRegex(ValueError,'changed on disk'):
            positions.preview(self.p,approved)
        for bad in ['invalid\nF 2 4','EPSG:4326\nF 1 2\nF 3 4','EPSG:4326\nF 1 NaN',
                    'EPSG:4326\nF 2 3 1 2','EPSG:4326\nF 1 2 3 nan 1 nan','EPSG:4326\nF 45 -121']:
            with self.assertRaises(ValueError):
                positions.parse_geo(bad)
        self.assertAlmostEqual(positions.parse_geo('WGS84 UTM 10N\nF 500000 4300000')[1]['F'][0],-123.)

    def test_uploaded_angles_are_disclosed_only_for_selected_images(self):
        self.add('geo.txt',b'EPSG:4326\nsynthetic-A.jpg -121 39 84 2 3 4\nsynthetic-B.jpg -121 39 84 nan nan nan\nother.jpg 1 2 3 4 5 6\n')
        obj=positions.preview(self.p,self.form('uploaded'))
        self.assertEqual(obj['angleOverrides'],1)
        self.assertTrue(any('yaw' in w for w in obj['warnings']))

    def test_sidecars_frozen_and_independent_of_ground_control(self):
        self.add('gcp_list.txt',b'Unreviewed synthetic control')
        self.add('geo.txt',b'EPSG:4326\nsynthetic-A.jpg -121 39 84.51\n')
        self.add('ppk.csv',CSV.encode())
        form = self.verified('csv',file='ppk.csv')
        geo = positions.preview(self.p,form,export=True)
        form['controlSource'] = 'none'
        media = {}
        with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]), \
             patch.object(self.p,'api',return_value={'id':'synthetic','status':40}), \
             patch.object(self.p,'send_file',side_effect=lambda _,p,name:media.update({name:p.read_bytes()})):
            for bad in [{'geo':'unreviewed'},{'gps-accuracy':1},{'gps-z-offset':3}]:
                with self.subTest(option=bad),self.assertRaisesRegex(ValueError,'camera'):
                    self.p.submit(form|dict(options=bad))
            run = self.p.submit(form)['runs'][-1]
            self.assertEqual(set(media),{'synthetic-A.jpg','synthetic-B.jpg','geo.txt'})
            self.assertEqual(media['geo.txt'],geo)
            self.assertIsNone(run['control']['hash'])
            self.assertEqual(run['positions']['source'],'csv')
            self.assertEqual(len(run['inputs']),3)
            frozen = self.p.capture_path(self.cid)/'run-inputs'/run['id']
            self.assertEqual((frozen/'geo.txt').read_bytes(),geo)
            self.assertEqual(json.loads((frozen/'submission.json').read_bytes())['positions'],run['positions'])
            self.assertNotEqual((self.p.capture_path(self.cid)/'media'/'geo.txt').read_bytes(),geo)
            media.clear()
            run2 = self.p.submit(self.form('embedded')|dict(controlSource='uploaded'))['runs'][-1]
            self.assertEqual(set(media),{'synthetic-A.jpg','synthetic-B.jpg','gcp_list.txt'})
            self.assertEqual(run2['positions']['source'],'embedded')
            self.assertIsNotNone(run2['control']['hash'])
            self.assertEqual((frozen/'geo.txt').read_bytes(),geo)

    def test_authenticated_preview_and_exact_download(self):
        api = test_server.ApiTests()
        self.addCleanup(api.doCleanups)
        api.setUp()
        api.service.processing = self.p
        headers = {'X-ODP-Token':api.service.token}
        form = self.form('autel')
        prefix = '/api/processing/camera-'
        self.assertEqual(api.request(prefix+'preview',{},form)[0],403)
        code,body = api.request(prefix+'preview',headers,form)
        self.assertEqual(code,200)
        summary = json.loads(body)
        form['cameraInput']['review']=summary['review']
        self.assertEqual(api.request(prefix+'export',headers,form)[0],400)
        form['cameraInput']['confirmed']=True
        code,data = api.request(prefix+'export',headers,form)
        self.assertEqual(code,200)
        self.assertEqual(hashlib.sha256(data).hexdigest(),summary['sha256'])
        self.assertEqual(api.request(prefix+'export',headers,self.form('embedded'))[0],400)
        self.assertEqual(api.request(prefix+'export',{},form)[0],403)
