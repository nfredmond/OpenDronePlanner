"""Synthetic, local-only client export privacy and cross-product isolation."""
import hashlib
import json
import sqlite3
import zipfile

from shapely import from_wkb

from test_atlas import MapCase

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

    def test_no_observations_no_accuracy_claims(self):
        body=self.body|dict(measurements=[],checks=None)
        report=self.op('report',**body)
        self.assertIn(b'Positional accuracy remains unverified',report)
        self.assertNotIn(b'Synthetic reviewer',report)
        self.assertNotIn(b'Horizontal sample RMSE',report)
        plan=self.op('contents',**body)
        self.assertEqual(plan['files'],['report.html','map-record.json','SHA256SUMS.txt'])
