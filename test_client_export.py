"""Synthetic, local-only client export privacy and cross-product isolation."""
import hashlib
import io
import json
import re
import sqlite3
import struct
import zipfile

import numpy as np
from PIL import Image
from rasterio.io import MemoryFile

from shapely import from_wkb

from test_atlas import MapCase, tif, SQUARE, STABLE

BRIEF=dict(title='Synthetic <inspection>',client='Fictional client',author='Synthetic field team',
           findings='A&B\n<iframe src="https://example.invalid"></iframe>',limitations='Training only.')


class HandoffTests(MapCase):
    def setUp(self):
        super().setUp()
        self.controls()
        self.p=self.upload()
        self.q=self.upload(name='PRIVATE SECOND MAP')
        self.s=self.upload(kind='dsm')
        self.measure(self.q)
        self.line=self.measure(self.p,'line',[[1,2],[4,6]],surface=self.s['id'],description='=A2+3')
        self.point=self.measure(self.p,'point',[[0,2]],severity='urgent')
        self.area=self.measure(self.p)
        self.obs=self.check(self.p,self.s)
        self.body=dict(product=self.p['id'],measurements=[r['id'] for r in (self.line,self.point,self.area)],
                       brief=BRIEF,checks=self.obs['id'],revision=self.op('read')['revision'])

    def test_allowlist_preview_checksums_and_vector_geometry(self):
        contents=self.op('contents',**self.body)
        out=self.op('client',review=contents['review'],**self.body)
        self.assertEqual(out['files'],contents['files'])
        data=self.atlas.handoff(self.cid,out['id'])
        with zipfile.ZipFile(data) as z:
            self.assertEqual(z.namelist(),['report.html','map-record.json','measurements.csv',
                             'observations.gpkg','profiles.csv','checkpoints.csv','SHA256SUMS.txt'])
            for name in z.namelist():
                with self.subTest(name=name):
                    file=z.read(name)
                    for excluded in (b'PRIVATE',b'sourceOriginal',b'run-inputs',b'token',b'Fictional correction',
                                     b'Synthetic receiver',b'delivery_lock',b'capture-manifest.json'):
                        self.assertNotIn(excluded,file)
            self.assertNotIn(b'<iframe',z.read('report.html'))
            self.assertIn(b'&lt;inspection&gt;',z.read('report.html'))
            self.assertIn(b"\x27=A2+3",z.read('measurements.csv'))
            self.assertIn(b'Obscured',z.read('checkpoints.csv'))
            self.assertIn(b'External processing history is unverified',z.read('report.html'))
            record=json.loads(z.read('map-record.json'))
            self.assertEqual(record['layers'][0]['sha256'],self.p['sha256'])
            self.assertEqual(record['checks']['stats']['nVertical'],1)
            self.assertTrue(len(record['measurements'])==3)
            for line in z.read('SHA256SUMS.txt').decode().splitlines():
                sha,name=line.split('  ')
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),sha)
            db=sqlite3.connect(':memory:')
            self.addCleanup(db.close)
            db.deserialize(z.read('observations.gpkg'))
            self.assertEqual(db.execute('PRAGMA application_id').fetchone()[0],0x47504B47)
            self.assertEqual(db.execute('SELECT count(*) FROM gpkg_geometry_columns').fetchone()[0],3)
            geom=db.execute('SELECT geom FROM lines').fetchone()[0]
            self.assertEqual(geom[:2],b'GP')
            self.assertEqual(from_wkb(geom[8:]).length,5.)
            self.assertEqual(db.execute('SELECT area_m2 FROM areas').fetchone()[0],100.)
        other=self.processing.create(dict(name='Synthetic other project'))
        with self.assertRaises(ValueError):
            self.atlas.handoff(other['id'],out['id'])

    def test_contents_bound_to_specific_product_and_review(self):
        contents=self.op('contents',**self.body)
        with self.assertRaisesRegex(ValueError,'contents changed'):
            self.op('client',review=contents['review'],**(self.body|dict(brief=BRIEF|dict(title='changed'))))
        with self.assertRaisesRegex(ValueError,'another product'):
            self.op('contents',**(self.body|dict(product=self.q['id'])))
        with self.assertRaisesRegex(ValueError,'another product'):
            self.op('contents',**(self.body|dict(measurements=[],product=self.q['id'])))
        body=self.body|dict(includeMap=True)
        approved=self.op('contents',**body)
        with self.assertRaisesRegex(ValueError,'metadata'):
            self.op('client',review=approved['review'],**body)
        out=self.op('client',review=approved['review'],metadataReviewed=True,**body)
        with zipfile.ZipFile(self.atlas.handoff(self.cid,out['id'])) as z:
            self.assertEqual(hashlib.sha256(z.read('source-map.tif')).hexdigest(),self.p['sha256'])
        self.measure(self.p)
        with self.assertRaisesRegex(ValueError,'workspace changed'):
            self.op('client',review=contents['review'],**self.body)

    def test_changed_associated_surface_blocks_export(self):
        contents=self.op('contents',**self.body)
        path=self.atlas.path(self.cid,self.s)
        path.write_bytes(b'x'*path.stat().st_size)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('client',review=contents['review'],**self.body)
        self.assertFalse(self.processing.delivery_lock.locked())

    def test_report_separates_labels_on_reused_outlines(self):
        repeat=self.measure(self.p)
        body=self.body|dict(checks=None,measurements=[self.area['id'],repeat['id']],revision=self.op('read')['revision'])
        html=self.report(**body).decode('utf8')
        pins=re.findall(r'<g transform="translate\(([^)]+)\)"><circle r="20"',html)
        self.assertEqual(len(set(pins)),2)
        polygons=re.findall(r'<polygon points="([^"]+)"',html)
        self.assertEqual(len(set(polygons)),1)

    def test_report_leads_with_sample_counts_and_scope(self):
        html=self.report(**self.body).decode('utf8')
        self.assertIn('Horizontal RMSE · n = 1',html)
        self.assertIn('Vertical RMSE · n = 1',html)
        self.assertIn('compact-checks',html)
        self.assertNotIn('Signed volumes use',html)
        untested=self.report(**(self.body|dict(checks=None,measurements=[]))).decode('utf8')
        self.assertIn('No checkpoint assessment included.',untested)
        self.assertNotIn('RMSE · n =',untested)
        self.assertNotIn('Height readings use',untested)
        self.assertNotIn('C1 · Checks',untested)

    def test_difference_cells_thresholds_masks_and_scope(self):
        z=np.full((50,50),60,dtype='float32')
        z[0,:4]=[61,57,60.125,-9999]
        after=self.upload(tif(z),'dsm',date='2026-12-18')
        pair=dict(surface=after['id'],baseline=self.s['id'])
        check=self.measure(self.p,'stable',STABLE,**pair)
        diff=self.measure(self.p,'change',SQUARE,**pair,stable=check['id'],thresholdM=.25,biasM=.01)
        volume=self.measure(self.p,'volume',SQUARE,surface=after['id'],baseMode='constant',baseM=60,biasM=.01)
        revision=self.op('read')['revision']
        with self.assertRaisesRegex(ValueError,'original map'):
            self.op('difference',product=self.q['id'],revision=revision,observation=diff['id'])
        overlay=self.op('difference',product=self.p['id'],revision=revision,observation=diff['id'])
        self.assertEqual(struct.unpack('<5d',overlay[:40])[:4],(600000,4300050,600010,4300040))
        img=np.array(Image.open(io.BytesIO(overlay[40:])))
        self.assertGreater(img[0,0,2],img[0,0,0])
        self.assertGreater(img[0,1,0],img[0,1,2])
        self.assertEqual(list(img[0,2]),[171,178,185,255])
        self.assertEqual(img[0,3,3],0)
        args=self.body|dict(measurements=[item['id'] for item in (check,diff,volume)],revision=revision)
        omitted=self.op('contents',**args)
        self.assertFalse(any(f.endswith('.tif') for f in omitted['files']))
        args['includeDifferences']=True
        with self.assertRaisesRegex(ValueError,'contents changed'):
            self.op('client',review=omitted['review'],**args)
        contents=self.op('contents',**args)
        package=self.op('client',review=contents['review'],**args)
        with zipfile.ZipFile(self.atlas.handoff(self.cid,package['id'])) as archive:
            self.assertEqual(contents['files'],archive.namelist())
            self.assertIn(b'Surface minus base',archive.read('report.html'))
            self.assertIn(b'Later minus earlier',archive.read('report.html'))
            for number,row in [(2,diff),(3,volume)]:
                name=f'difference-{number:03d}.tif'
                data=archive.read(name)
                self.assertIn(hashlib.sha256(data).hexdigest(),archive.read('SHA256SUMS.txt').decode())
                with MemoryFile(data) as memory, memory.open() as ds:
                    self.assertEqual(ds.crs.to_epsg(),32610)
                    self.assertEqual(ds.units[0],'m')
                    self.assertEqual(ds.xy(0,0),(600000.5,4300049.5))
                    v=ds.read(1,masked=True)
                    self.assertEqual(v.count(),99)
                    self.assertAlmostEqual(v[0,2],.125)
                    threshold=float(ds.tags()['ODP_THRESHOLD_M'])
                    self.assertAlmostEqual(v[v>threshold].sum(),row['result']['aboveM3'])
                    self.assertAlmostEqual(-v[v< -threshold].sum(),row['result']['belowM3'])

    def test_no_observations_no_accuracy_claims(self):
        body=self.body|dict(measurements=[],checks=None)
        report=self.report(**body)
        self.assertIn(b'Positional accuracy remains unverified',report)
        self.assertNotIn(b'Synthetic reviewer',report)
        self.assertNotIn(b'Horizontal sample RMSE',report)
        plan=self.op('contents',**body)
        self.assertEqual(plan['files'],['report.html','map-record.json','SHA256SUMS.txt'])
