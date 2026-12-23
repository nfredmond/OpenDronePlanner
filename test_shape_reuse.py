"""Synthetic repeat measurements on grids of different resolutions and dates."""
import json
import zipfile
import numpy as np
from rasterio.transform import from_origin

from test_atlas import MapCase,tif,FRAME,STABLE,SQUARE


class ShapeTests(MapCase):
    def setUp(self):
        super().setUp()
        self.a=self.upload(tif(np.full((50,50),42,dtype='float32')),name='PRIVATE previous map',date='2026-02-02')
        self.b=self.upload(tif(np.ones((100,100),dtype='uint8'),transform=from_origin(600000,4300050,.5,.5),nodata=None),
                           name='Synthetic latest',date='2026-03-03')
        self.source=self.measure(self.a,'area',description='PRIVATE original note')
        self.ring=[[x*2,y*2] for x,y in SQUARE]

    def archive(self,item,action='archive'):
        return self.op(action,observation=item['id'],revision=self.op('read')['revision'])

    def test_grid_identity_and_fresh_measurements(self):
        s=self.upload(kind='dsm')
        r=self.measure(self.b,'volume',pixels=self.ring,surface=s['id'],shapeSource=self.source['id'],
                       baseMode='constant',baseM=59,biasM=.01)
        self.assertEqual(r['shapeOrigin']['method'],'unchanged')
        self.assertEqual(r['coordinates'],self.source['coordinates'])
        self.assertEqual(r['result']['areaM2'],100)
        self.assertEqual(r['result']['aboveM3'],100)
        self.assertIn('shapeOrigin',r)
        self.assertNotIn('aboveM3',self.source['result'])
        changed=self.measure(self.b,'area',pixels=[[0,0],[20,0],[20,20]],shapeSource=self.source['id'])
        self.assertEqual(changed['shapeOrigin']['method'],'edited')
        self.assertEqual(changed['result']['areaM2'],50)
        # Original title, note, ID and source hash are not included for an unselected map.
        body=dict(product=self.b['id'],revision=self.op('read')['revision'],measurements=[r['id'],changed['id']],
                  brief=dict(title='Synthetic repeat',limitations='Practice only.'))
        approval=self.op('contents',**body)
        result=self.op('client',review=approval['review'],**body)
        with zipfile.ZipFile(self.atlas.handoff(self.cid,result['id'])) as archive:
            for file in archive.namelist():
                raw=archive.read(file)
                for private in (b'PRIVATE',self.source['id'].encode(),self.a['sha256'].encode()):
                    self.assertNotIn(private,raw)
            record=json.loads(archive.read('map-record.json'))
            self.assertEqual([o['shapeMethod'] for o in record['measurements']],['unchanged','edited'])
            self.assertIn(b'without moving',archive.read('report.html'))
            self.assertIn(b'Adjusted the vertices',archive.read('report.html'))

    def test_reject_wrong_epoch_outside_extent_or_changed_original(self):
        old=self.upload(frame=FRAME|dict(epoch=2020))
        edge=self.upload(tif(transform=from_origin(600003,4300050,1,1)))
        with self.assertRaisesRegex(ValueError,'epoch'):
            self.measure(old,shapeSource=self.source['id'])
        with self.assertRaisesRegex(ValueError,'entire source'):
            self.measure(edge,shapeSource=self.source['id'])
        with self.assertRaisesRegex(ValueError,'matching'):
            self.measure(self.b,'line',pixels=[[1,1],[2,2]],shapeSource=self.source['id'])
        with self.assertRaisesRegex(ValueError,'belong'):
            self.measure(self.b,shapeSource='unrelated')
        path=self.atlas.path(self.cid,self.a)
        path.write_bytes(b'x'*path.stat().st_size)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.measure(self.b,shapeSource=self.source['id'])
        self.assertEqual(len(self.op('read')['measurements']),1)

    def test_archives_and_restores_keep_dependencies(self):
        earlier=self.upload(kind='dsm',date='2026-01-01')
        later=self.upload(tif(np.full((50,50),60.01,dtype='float32')),kind='dsm')
        pair=dict(surface=later['id'],baseline=earlier['id'])
        stable=self.measure(self.b,'stable',[[x*2,y*2] for x,y in STABLE],**pair)
        change=self.measure(self.b,'change',self.ring,**pair,stable=stable['id'],thresholdM=.02,biasM=.01)
        with self.assertRaisesRegex(ValueError,'Archive linked'):
            self.archive(stable)
        self.archive(change)
        self.archive(stable)
        with self.assertRaisesRegex(ValueError,'linked unchanged'):
            self.archive(change,'restore')
        with self.assertRaisesRegex(ValueError,'archived'):
            self.measure(self.b,shapeSource=change['id'])
        self.archive(stable,'restore')
        self.archive(change,'restore')
        item=self.op('read')['measurements'][-1]
        self.assertEqual(item['id'],change['id'])
        self.assertEqual(item['result'],change['result'])
        self.assertEqual(len(item['archiveHistory']),1)
        self.assertNotIn('archived',item)
        with self.assertRaisesRegex(ValueError,'already active'):
            self.archive(change,'restore')
        self.archive(change)
        self.atlas.path(self.cid,earlier).unlink()
        with self.assertRaisesRegex(ValueError,'changed'):
            self.archive(change,'restore')

    def test_no_practice_shapes_on_real_layers(self):
        doc=self.atlas.read(self.cid)
        doc['products'][0]['source']['type']='example'
        self.atlas.save(doc)
        with self.assertRaisesRegex(ValueError,'practice shapes'):
            self.measure(self.b,shapeSource=self.source['id'])
