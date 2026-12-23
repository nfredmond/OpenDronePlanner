"""Synthetic repeat surveys. No field observations or flight files."""
import json
from unittest.mock import patch

import numpy as np
from rasterio.transform import from_origin

from test_atlas import MapCase,FRAME,STABLE,tif


class RepeatTests(MapCase):
    def setUp(self):
        super().setUp()
        self.destination=self.cid
        self.processing.notes(dict(id=self.destination,client='Synthetic company A'))
        self.main=self.upload(name='Synthetic new image')
        self.current=self.upload(tif(np.ones((50,50),dtype='float32')*8),kind='dsm',name='Synthetic current height')
        self.cid=self.source=self.processing.create(dict(name='PRIVATE OTHER CAPTURE'))['id']
        self.processing.notes(dict(id=self.source,client='Synthetic company A',notes='PRIVATE NOTE'))
        self.photo=self.upload(tif(np.arange(2500,dtype='float32').reshape(50,50)),date='2026-01-01',name='PRIVATE IMAGE')
        self.earlier=self.upload(tif(np.ones((50,50),dtype='float32')*7),kind='dsm',date='2026-01-01',name='PRIVATE HEIGHT')
        self.upload(tif(transform=from_origin(605000,4310000,1,1)),name='Unrelated area')
        self.upload(tif(np.zeros((50,50),dtype='float32')),frame=FRAME|dict(epoch=2004.5),name='Other epoch')
        self.cid=self.destination

    def form(self):
        state=self.op('read')
        body=dict(revision=state['revision'],product=self.main['id'])
        results=self.op('related',**body)
        self.assertNotIn('PRIVATE NOTE',json.dumps(results))
        self.assertEqual(len(results['maps']),2)
        return body|dict(layers=[dict(review=row['review'],name='Synthetic earlier '+row['product']['kind'])
                                 for row in results['maps']])

    def test_byte_identity_change_area_and_private_handoff(self):
        self.controls()
        form=self.form()
        before=self.atlas.read(self.source)
        result=self.op('copy',**form)
        refs=result['products']
        self.assertEqual(self.atlas.read(self.source),before)
        self.assertEqual({p['sha256'] for p in refs},{self.photo['sha256'],self.earlier['sha256']})
        prior=next(p for p in refs if p['kind']=='dsm')
        old=next(p for p in refs if p['kind']=='ortho')
        self.assertNotEqual(prior['id'],self.earlier['id'])
        self.assertEqual(prior['source']['copyOf']['capture'],self.source)
        self.assertEqual(prior['frame'],self.earlier['frame'])
        self.assertEqual(prior['date'],'2026-01-01')
        self.assertFalse(self.op('related',product=self.main['id'],revision=result['revision'])['maps'])
        with self.assertRaisesRegex(ValueError,'original capture'):
            self.check(old)
        with self.assertRaisesRegex(ValueError,'original capture'):
            self.check(self.main,prior)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('copy',**form)
        # Independent copies survive removal of the original in this synthetic fixture.
        self.atlas.path(self.source,self.earlier).unlink()
        self.assertTrue(self.atlas.path(self.cid,prior).is_file())
        sample=self.measure(self.main,'stable',pixels=STABLE,surface=self.current['id'],baseline=prior['id'])
        self.assertAlmostEqual(sample['result']['deltaRmsM'],1.)
        request=dict(revision=self.op('read')['revision'],product=self.main['id'],measurements=[sample['id']],
              brief=dict(title='Synthetic comparison',limitations='Synthetic test only'))
        import client_export
        handoff,_=client_export.assemble(self.atlas,dict(id=self.cid,**request),True)
        text=json.dumps(handoff)
        for private in ('PRIVATE','company A',self.source,self.earlier['id']):
            self.assertNotIn(private,text)
        self.assertIn('Local comparison copy',text)

    def test_comparison_copy_keeps_camera_caveat(self):
        catalog=self.atlas.read(self.source)
        catalog['products'][0]['source']['camera']='autel'
        self.atlas.save(catalog)
        products=self.op('copy',**self.form())['products']
        photo=next(p for p in products if p['kind']=='ortho')
        self.assertEqual(photo['source']['camera'],'autel')
        review=self.op('contents',revision=self.op('read')['revision'],product=photo['id'],
                       brief=dict(title='Synthetic review',limitations='Synthetic comparison'))
        self.assertTrue(any('fix status' in w for w in review['warnings']))

    def test_client_change_duplicate_and_explicit_review(self):
        old=self.form()
        self.processing.notes(dict(id=self.source,client='Synthetic company B'))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('copy',**old)
        new=self.form()
        with self.assertRaisesRegex(ValueError,'client names'):
            self.op('copy',**new)
        with self.assertRaisesRegex(ValueError,'twice'):
            self.op('copy',**(new|dict(layers=new['layers']*2,otherClient=True)))
        with patch.object(self.atlas,'save',side_effect=OSError('Synthetic disk failure')),self.assertRaises(OSError):
            self.op('copy',**new,otherClient=True)
        self.assertEqual(len(list(self.atlas.folder(self.cid).glob('*.tif'))),2)
        self.assertEqual(len(self.op('copy',**new,otherClient=True)['products']),2)
        self.assertFalse(self.processing.delivery_lock.locked())

    def test_mismatched_bytes_add_nothing(self):
        request=self.form()
        path=self.atlas.path(self.source,self.earlier)
        with path.open('r+b') as fp:
            fp.seek(-2,2);fp.write(b'xy')
        with self.assertRaisesRegex(ValueError,'differ'):
            self.op('copy',**request)
        self.assertEqual(len(self.op('read')['products']),2)
        self.assertEqual(len(list(self.atlas.folder(self.cid).glob('*.tif'))),2)
        self.assertFalse(self.processing.delivery_lock.locked())
