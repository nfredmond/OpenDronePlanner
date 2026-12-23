"""Synthetic, withheld observations exercise the shared report and interactive diagram."""
import csv
import io
import json
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

import residuals
import survey
from test_atlas import MapCase


class ResidualTests(unittest.TestCase):
    def test_opposite_signs_and_equal_scale(self):
        rows = [dict(dx=.03,dy=.04,horizontalError=.05,dz=-.2),
                dict(dx=-.03,dy=-.04,horizontalError=.05,dz=.201), {}]
        before = survey.stats(rows)
        limits = residuals.assess(dict(horizontalM=.05,verticalM=.2), rows, True, True)
        self.assertEqual(before, survey.stats(rows))
        self.assertEqual(limits['horizontal'], dict(maxM=.05,within=2,over=0,missing=1))
        self.assertEqual(limits['vertical'], dict(maxM=.2,within=1,over=1,missing=1))
        self.assertEqual((before['biasX'],before['biasY']), (0.,0.))
        self.assertAlmostEqual(before['rmseH'],.05)
        result = residuals.diagram(dict(rows=rows,stats=before,limits=limits))
        ElementTree.fromstring(result['svg'])
        self.assertIn('Dashed ring', result['caption'])
        self.assertEqual(result['positions'], [[0,183.,50.],[1,69.,202.]])
        self.assertNotIn('script',result['svg'])
        self.assertIn('translate(126.0 126.0)',result['svg'])

    def test_missing_component_never_counts_as_within(self):
        rows = [dict(dz=-1.), {}]
        scores = residuals.assess(dict(verticalM=.2), rows, False, True)
        check = dict(rows=rows,stats=survey.stats(rows),limits=scores)
        self.assertEqual(scores['vertical']['within'],0)
        self.assertEqual(residuals.diagram(check)['svg'],'')
        self.assertIn('1 over and 1 missing',residuals.report(check))
        for invalid in [[], dict(value=5), dict(verticalM='nan'), dict(verticalM=-2),
                        dict(verticalM=0), dict(verticalM=.0002), dict(verticalM=.1529),
                        dict(verticalM=True),dict(horizontalM=2)]:
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                residuals.assess(invalid, rows, False, True)
        check = dict(rows=[dict(dx=0.,dy=0.)],stats=dict(biasX=0.,biasY=0.))
        self.assertEqual(residuals.diagram(check)['positions'],[[0,126.,126.]])
        self.assertNotIn('limit',residuals.report(check))

    def test_dense_checks_preserve_coincident_points_and_omissions(self):
        rows = [dict(dx=-.5,dy=1.) for _ in range(2000)]
        rows[1] = {}
        plot = residuals.diagram(dict(rows=rows,stats=survey.stats(rows)))
        self.assertEqual(len(plot['positions']),1999)
        self.assertEqual(plot['positions'][1][0],2)
        self.assertEqual(plot['positions'][-1][0],1999)
        self.assertLess(len(plot['svg']),250000)


class ReviewExportTests(MapCase):
    def test_client_and_map_review_use_the_same_record(self):
        self.controls()
        p = self.upload()
        surface = self.upload(kind='dsm')
        with self.assertRaisesRegex(ValueError, 'vertical'):
            self.check(p,limits={'verticalM':1})
        check = self.check(p,surface,limits=dict(horizontalM=.04,verticalM=.1))
        self.assertEqual(check['limits']['horizontal'],dict(maxM=.04,within=0,over=1,missing=1))
        self.assertEqual(check['rows'][0]['horizontalReview'],'over')
        self.assertEqual(check['rows'][1]['horizontalReview'],'missing')
        params = dict(product=p['id'],checks=check['id'],revision=self.op('read')['revision'])
        plot = self.op('residuals',**params)
        self.assertIn('Diamonds exceed',plot['caption'])
        with self.assertRaisesRegex(ValueError,'original product'):
            self.op('residuals',**(params|dict(product=surface['id'])))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('residuals',**(params|dict(revision='stale')))
        params['brief'] = dict(title='Synthetic review',limitations='Synthetic exercise only')
        preview = self.op('contents',**params)
        output = self.op('client',review=preview['review'],**params)
        with ZipFile(self.atlas.handoff(self.cid,output['id'])) as archive:
            report = archive.read('report.html').decode('utf8')
            self.assertIn(plot['svg'],report)
            self.assertIn('Horizontal over limit',report)
            self.assertIn('0 within, 1 over and 1 missing',report)
            self.assertNotIn('PRIVATE',report)
            rows = list(csv.DictReader(io.StringIO(archive.read('checkpoints.csv').decode('utf-8-sig'))))
            self.assertEqual(rows[0]['horizontalReview'],'over')
            self.assertEqual(rows[1]['horizontalReview'],'missing')
            self.assertEqual(rows[0]['verticalReview'],'within')
            self.assertEqual(float(rows[0]['horizontalLimitM']),.04)
            self.assertEqual(json.loads(archive.read('map-record.json'))['checks']['limits'],check['limits'])
