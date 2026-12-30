"""Synthetic map pairs only. No survey, flight or hardware evidence."""
import json
import math
from unittest.mock import patch
import zipfile

import numpy as np
from rasterio.transform import from_origin

from atlas import Atlas
from test_atlas import MapCase, FRAME, tif


def pair(label, a, b):
    return dict(label=label, a=dict(pixel=a), b=dict(pixel=b))


class AlignmentTests(MapCase):
    def setUp(self):
        super().setUp()
        self.a = self.upload(name='Synthetic A')
        self.b = self.upload(tif(transform=from_origin(600002,4300048,.5,.5)), name='Synthetic B')
        self.pairs = [pair('Post', [7.25,9.25], [4.5,6.5]),
                      pair('Corner', [17.25,9.25], [20.5,6.5]),
                      pair('Paint', [7.25,16.75], [4.5,18.5])]

    def compare(self, **changes):
        body = dict(product=self.a['id'], comparison=self.b['id'], pairs=self.pairs,
                    title='PRIVATE synthetic alignment', revision=self.op('read')['revision'])
        return self.op('alignment', **(body | changes))

    def test_signed_offsets_native_cells_and_lengths(self):
        before = self.op('read')
        self.pairs[0]['a'].update(initialPixel=[7.5,9.5], pattern='ring')
        result = self.compare()
        obs = result['observation']
        self.assertEqual(obs['kind'], 'alignment')
        self.assertEqual(obs['product']['sha256'], self.a['sha256'])
        self.assertEqual(obs['comparison']['sha256'], self.b['sha256'])
        self.assertIn('cannot establish ground accuracy', obs['scope'])
        self.assertEqual(obs['pairs'][0]['a']['grid'], [600007.25,4300040.75])
        self.assertEqual(obs['pairs'][0]['b']['grid'], [600004.25,4300044.75])
        self.assertEqual(obs['pairs'][0]['a']['pickMethod'], 'ring-assisted')
        self.assertAlmostEqual(obs['pairs'][0]['a']['shiftPx'], math.sqrt(.125))
        self.assertEqual(obs['pairs'][0]['b']['pickMethod'], 'manual')
        self.assertEqual([(r['eastM'],r['northM']) for r in obs['pairs']], [(3,-4),(5,-4),(3,-5.5)])
        self.assertEqual([r['distanceM'] for r in obs['pairs']], [5,math.sqrt(41),math.sqrt(39.25)])
        summary = obs['summary']
        self.assertEqual((summary['count'],summary['spanCount']), (3,3))
        self.assertAlmostEqual(summary['meanEastM'], 11/3)
        self.assertAlmostEqual(summary['meanNorthM'], -4.5)
        self.assertAlmostEqual(summary['rmsM'], math.sqrt((25+41+39.25)/3))
        self.assertAlmostEqual(summary['maxM'], math.sqrt(41))
        self.assertEqual([(s['start'],s['end'],s['aM'],s['bM'],s['differenceM'],s['differencePct'])
                          for s in obs['spans']], [('Corner','Paint',12.5,10,2.5,25),
                                                  ('Post','Corner',10,8,2,25),
                                                  ('Post','Paint',7.5,6,1.5,25)])
        self.assertEqual(summary['medianPct'], 25)
        reopened = Atlas(self.processing).status(self.cid)
        self.assertEqual(reopened['alignments'], [obs])
        self.assertEqual(reopened['revision'], result['revision'])
        self.assertNotEqual(result['revision'], before['revision'])
        self.assertEqual(reopened['products'], before['products'])
        self.assertEqual(reopened['measurements'], [])
        self.assertEqual(reopened['checks'], [])
        reverse = self.compare(product=self.b['id'], comparison=self.a['id'],
                               pairs=[p | dict(a=p['b'], b=p['a']) for p in self.pairs])['observation']
        self.assertEqual(reverse['summary']['medianPct'], -20)
        self.assertEqual(reverse['summary']['meanNorthM'], 4.5)
        self.assertAlmostEqual(reverse['summary']['rmsM'], summary['rmsM'])

    def test_translation_and_one_mark(self):
        first = self.compare(pairs=self.pairs[:1])['observation']
        self.assertEqual(first['spans'], [])
        for key in ('minPct','maxPct','medianPct'):
            self.assertIsNone(first['summary'][key])
        self.assertEqual(first['summary']['rmsM'], 5)
        self.assertIn('local offset', first['warnings'][0])
        self.pairs[1]['a']['pixel'][0] = 15.25
        self.pairs[2]['a']['pixel'][1] = 15.25
        shifted = self.compare()['observation']['summary']
        self.assertEqual(shifted['rmsM'], 5)
        self.assertEqual(shifted['medianPct'], 0)
        self.assertEqual(shifted['maxPct'], 0)
        self.assertEqual(shifted['minPct'], 0)

    def test_private_save_receipts_are_single_use(self):
        with self.assertRaisesRegex(ValueError,'identifier'):
            self.compare(requestId='not valid')
        first = self.compare(requestId='a'*32)
        with self.assertRaisesRegex(ValueError,'already saved'):
            self.compare(requestId='a'*32)
        latest = self.op('read')
        self.assertEqual(latest['revision'],first['revision'])
        self.assertEqual([r['requestId'] for r in latest['alignments']],['a'*32])

    def test_us_feet_unknown_frame_and_even_median(self):
        foot = 1200/3937
        a = self.upload(tif(crs=2227), frame={})
        b = self.upload(tif(crs=2227, transform=from_origin(600003,4300054,1,1)), frame={})
        pairs = [pair(str(i), [x,5], [y,5]) for i,(x,y) in enumerate([(1,1),(3,2),(5,5),(6,9)])]
        obs = self.compare(product=a['id'],comparison=b['id'],pairs=pairs)['observation']
        self.assertIn('epoch', ' '.join(obs['warnings']))
        self.assertEqual(obs['product']['frame']['unit'], 'us-ft')
        self.assertAlmostEqual(obs['pairs'][0]['eastM'], -3*foot, places=12)
        self.assertAlmostEqual(obs['pairs'][0]['northM'], -4*foot, places=12)
        self.assertAlmostEqual(obs['pairs'][0]['distanceM'], 5*foot, places=12)
        self.assertAlmostEqual(obs['spans'][0]['bM'], 8*foot, places=12)
        self.assertAlmostEqual(obs['spans'][0]['differenceM'], -3*foot, places=12)
        s = obs['summary']
        self.assertEqual(s['spanCount'], 6)
        self.assertAlmostEqual(s['maxPct'], 100)
        self.assertAlmostEqual(s['minPct'], -75)
        self.assertAlmostEqual(s['medianPct'], (-37.5-100/3)/2)

    def test_bad_pairs_and_revisions_do_not_write(self):
        first = self.pairs[0]
        before = self.op('read')['revision']
        for body in [dict(pairs=[]),dict(pairs=[first]*33),dict(pairs=[None]),dict(pairs=[{}]),
                     dict(pairs=[first, self.pairs[1] | dict(label='  post ')]),dict(title=' '),
                     dict(revision=0),dict(revision='old'),dict(comparison=None),
                     dict(pairs=[first | dict(b=None)]),dict(pairs=[first | dict(label='')]),
                     dict(pairs=[first | dict(a=dict(pixel=[1,2],initialPixel=[8,2]))]),
                     dict(pairs=[first | dict(b=dict(pixel=[1,2],initialPixel=[0,2]))])]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.compare(**body)
        for field in ('a','b'):
            for bad in (True, None, [1,False], [1,'2'], [1], [0,50], [-.01,0], [50,4],
                        [math.inf,1], [2,math.nan]):
                with self.subTest(field=field,bad=bad), self.assertRaises(ValueError):
                    self.compare(pairs=[first | {field:dict(pixel=bad)}])
            near = [v+.3 for v in first[field]['pixel']]
            with self.assertRaisesRegex(ValueError, 'less than one pixel'):
                self.compare(pairs=[first,self.pairs[1] | {field:dict(pixel=near)}])
        self.assertEqual(self.op('read')['revision'], before)

    def test_distinct_compatible_originals_only(self):
        with self.assertRaisesRegex(ValueError, 'source map changed'):
            self.op('preview',product=self.a['id'],sha256=self.b['sha256'])
        self.assertTrue(self.op('preview',product=self.a['id'],sha256=self.a['sha256']).startswith(b'\x89PNG'))
        for wrong, cause in [(self.a,'identical'), (self.upload(),'identical'),
                             (self.upload(kind='dsm'),'orthomosaics'), (self.upload(kind='plan'),'orthomosaics'),
                             (self.upload(tif(transform=from_origin(600050,4300050,1,1))),'overlap'),
                             (self.upload(tif(crs=26910),frame=FRAME|dict(epsg=26910)),'EPSG'),
                             (self.upload(tif(scale=2),frame=FRAME|dict(epoch=2010)),'epoch')]:
            with self.subTest(cause=cause), self.assertRaisesRegex(ValueError, cause):
                self.compare(comparison=wrong['id'])
        before = self.op('read')['revision']
        for layer in (self.a,self.b):
            file = self.atlas.path(self.cid,layer)
            data = file.read_bytes()
            file.write_bytes(data[:-1]+bytes([data[-1]^1]))
            with self.assertRaisesRegex(ValueError, 'changed'):
                self.compare()
            file.write_bytes(data)
        self.assertEqual(self.op('read')['revision'],before)

    def test_missing_or_invisible_points(self):
        gray = np.ones((50,50),dtype='float32')
        gray[2,3],gray[3,3],gray[4,3] = -9999,math.nan,math.inf
        rgba = np.full((4,50,50),127,dtype='uint8')
        rgba[3,2,3] = 0
        for data,rows in [(tif(gray),[2,3,4]),(tif(rgba,nodata=None),[2])]:
            layer = self.upload(data)
            for y in rows:
                for key in ('comparison','product'):
                    with self.subTest(y=y,key=key),self.assertRaisesRegex(ValueError, 'missing data'):
                        self.compare(**{key:layer['id']},pairs=[pair('Corner',[3.4,y+.8],[3.4,y+.8])])
            self.assertFalse(self.op('read').get('alignments'))

    def test_private_comparisons_stay_out_of_handoffs(self):
        obs = self.compare()['observation']
        doc = self.op('read')
        body = dict(product=self.a['id'],revision=doc['revision'],measurements=[],
                    brief=dict(title='Synthetic map',limitations='Practice only'))
        for field,value in [('checks',obs['id']),('measurements',[obs['id']])]:
            with self.assertRaisesRegex(ValueError, 'belong'):
                self.op('contents', **(body | {field:value}))
            with patch.object(self.atlas,'status',return_value=doc | {field:[obs]}), \
                    self.assertRaisesRegex(ValueError, 'Private'):
                self.op('contents', **(body | {field:value}))
        preview = self.op('contents',**body)
        record = self.op('client',**body,review=preview['review'])
        with zipfile.ZipFile(self.atlas.handoff(self.cid,record['id'])) as archive:
            packet = json.loads(archive.read('map-record.json'))
            self.assertNotIn('alignments',packet)
            self.assertFalse(packet['checks'])
            self.assertFalse(packet['measurements'])
            for name in archive.namelist():
                data = archive.read(name)
                for hidden in (obs['title'],obs['id'],self.b['sha256']):
                    self.assertNotIn(hidden.encode(), data)
