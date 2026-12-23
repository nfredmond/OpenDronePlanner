"""Synthetic reference comparisons. They cannot become checkpoint reports."""
import json
import zipfile
from unittest.mock import patch
from test_atlas import MapCase, FRAME
from test_survey import CONFIG, ROWS


class ReferenceTests(MapCase):
    def setUp(self):
        super().setUp()
        self.map=self.upload()
        self.surface=self.upload(kind='dtm')
        self.controls()

    def inspect(self,**change):
        doc=self.op('read')
        body=dict(product=self.map['id'],register=doc['register']['id'],revision=doc['revision'],
                  reviewer='PRIVATE reference QA',picks=[dict(id='R',pixel=[34.03,10.04])])
        return self.op('references',**(body|change))['observation']

    def test_reference_only_register_and_private_record(self):
        d=self.op('read')
        self.assertEqual([r['id'] for r in d['register']['references']],['R'])
        self.assertNotIn('x',d['register']['references'][0])
        result=self.inspect()
        self.assertEqual(result['kind'],'reference')
        self.assertEqual(result['register'],d['register']['id'])
        self.assertIn('Exploratory',result['scope'])
        self.assertAlmostEqual(result['stats']['rmseH'],.05)
        self.assertEqual(result['stats']['nVertical'],0)
        after=self.op('read')
        self.assertEqual(after['references'],[result])
        self.assertEqual(after['checks'],[])
        self.assertEqual(after['measurements'],[])
        form=dict(product=self.map['id'],revision=after['revision'])
        plot=self.op('reference-residuals',reference=result['id'],**form)
        self.assertEqual(len(plot['positions']),1)
        with self.assertRaisesRegex(ValueError,'belong'):
            self.op('residuals',checks=result['id'],**form)
        with self.assertRaisesRegex(ValueError,'original product'):
            self.op('reference-residuals',reference=result['id'],**(form|dict(product=self.surface['id'])))
        body=form|dict(measurements=[],brief=dict(title='Synthetic viewer',limitations='Practice only'))
        with self.assertRaisesRegex(ValueError,'belong'):
            self.op('contents',checks=result['id'],**body)
        preview=self.op('contents',**body)
        record=self.op('client',**body,review=preview['review'])
        with zipfile.ZipFile(self.atlas.handoff(self.cid,record['id'])) as packet:
            self.assertNotIn('checkpoints.csv',packet.namelist())
            self.assertFalse(json.loads(packet.read('map-record.json'))['checks'])
            for file in packet.namelist():
                raw=packet.read(file)
                self.assertNotIn(result['sourceHash'].encode(),raw)
                self.assertNotIn(b'PRIVATE reference QA',raw)
        check=self.check(self.map)
        self.assertTrue(any('Reference differences' in msg for msg in check['warnings']))
        self.assertEqual(self.op('read')['references'],[result])

    def test_incompatible_roles_and_missing_references(self):
        for reason,change in [
            ('Account',dict(picks=[dict(id='K',pixel=[30,40])])),
            ('Account',dict(picks=[dict(id='A',pixel=[1,1])])),
            ('limits',dict(limits=dict(horizontalM=.2))),
            ('limits',dict(withheld=True)),('current',dict(register='wrong')),
            ('changed',dict(revision='old')),('No valid',dict(picks=[dict(id='R',reason='Hidden')]))]:
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                self.inspect(**change)
        with self.assertRaisesRegex(ValueError,'Account'):
            self.check(self.map,picks=[dict(id='R',pixel=[1,1])])
        with self.assertRaisesRegex(ValueError,'withheld'):
            self.check(self.map,withheld=False)
        self.assertEqual(self.op('read').get('references',[]),[])

    def test_height_reference_and_unmarked_points(self):
        cfg=dict(CONFIG,csv=ROWS.replace('4300040,600034,,reference','4300040,600034,60.22,reference'),id=self.cid)
        book=self.processing.field.command('preview',cfg)
        before=self.processing.field.read(self.processing.read(self.cid))
        self.processing.field.command('import',dict(**cfg,preview=book['id'],revision=before['revision']))
        wrong=self.upload(kind='dsm',frame=FRAME|dict(verticalName='Other'))
        with self.assertRaisesRegex(ValueError,'datum'):
            self.inspect(surface=wrong['id'])
        result=self.inspect(surface=self.surface['id'],picks=[dict(id='R',reason='Obscured')])
        self.assertEqual(result['stats']['nHorizontal'],0)
        self.assertAlmostEqual(result['stats']['rmseZ'],.22)
        self.assertEqual(result['rows'][0]['omitted'],'Obscured')

    def test_private_record_misfiled_in_check_list_still_blocked(self):
        ref=self.inspect()
        doc=self.op('read')
        doc['checks']=[ref]
        with patch.object(self.atlas,'status',return_value=doc):
            with self.assertRaisesRegex(ValueError,'Private reference'):
                self.op('contents',product=self.map['id'],checks=ref['id'],revision=doc['revision'],
                        brief=dict(title='Synthetic test',limitations='Practice'))
