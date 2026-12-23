"""Synthetic grid exports, repeated occupations and unverified observations. No receiver access."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from processing import Processing
import occupations
import survey
from test_survey import CONFIG, FRAME, ROWS

# Every observation is synthetic. The reported fix and hardware are simulated.
EN = '\ufeff01,600001,4300001,0,"center, north"\r\n02,600020,4300010,-9999.000,stone\r\n'
NE = '01;4300001;600001;0\n02;4300010;600020;-9999\n'
RETURN = """id,easting,northing,elevation,solution,role
A,600000.03,4299999.96,60.44,fixed,check
B,600050.3,4300000,60.5,float,control
C,600050,4300050.1,61.02,fix,control
K2,600018,4300030,64,fix,reference
NEW,600008,4300030,64,fix,check
"""


class GridFormats(unittest.TestCase):
    def test_no_header_order_missing_value_and_hash(self):
        for layout,data in [('en',EN),('ne',NE)]:
            preview = survey.columns(data,layout)
            self.assertEqual(preview['count'],2)
            self.assertEqual(preview['sample'][0]['Point name'],'01')
            book = survey.import_book(CONFIG|dict(csv=data,layout=layout,nullHeight='-9999'),[])
            self.assertEqual(book['sourceHash'],hashlib.sha256(data.encode()).hexdigest())
            self.assertEqual(book['format'],dict(layout=layout,nullHeight='-9999'))
            self.assertEqual(book['points'][0]['z'],0)
            self.assertEqual((book['points'][0]['x'],book['points'][0]['y']),(600001,4300001))
            self.assertIsNone(book['points'][1]['z'])
            self.assertTrue(any('declared null' in w for w in book['warnings']))
            with self.assertRaisesRegex(ValueError,'first row'):
                survey.columns(data)
            with self.assertRaisesRegex(ValueError,'possible null'):
                survey.import_book(CONFIG|dict(csv=data,layout=layout),[])
        self.assertEqual(survey.import_book(CONFIG|dict(csv=EN,layout='en',nullHeight='-9999'),[])['points'][0]['description'],'center, north')

    def test_invalid_and_custom_order(self):
        text='600001\tA\t4300001\n600002\tB\t4300002\n'
        self.assertEqual(survey.columns(text,'manual')['mapping'],{})
        result=survey.import_book(CONFIG|dict(csv=text,layout='manual',
            mapping={'x':'Column 1','id':'Column 2','y':'Column 3'}),[])
        self.assertEqual([p['id'] for p in result['points']],['A','B'])
        with self.assertRaisesRegex(ValueError,'area of use'):
            survey.import_book(CONFIG|dict(csv=EN,layout='ne',nullHeight='-9999'),[])
        for source,layout in [(text,'ne'),(NE,'heuristic'),(EN+'x,y,z\n','en')]:
            with self.assertRaises(ValueError):
                survey.columns(source,layout)
        self.assertFalse(survey.null_height('0',''))
        self.assertTrue(survey.null_height('0.0','0'))
        self.assertTrue(survey.null_height('Null','null'))
        self.assertFalse(survey.null_height('72','null'))
        self.assertFalse(survey.null_height('-9999.0001','-9999'))
        self.assertFalse(survey.null_height('1E+9','NaN'))

    def test_setup_round_trip_preserves_exact_file_and_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            owner=Processing(Path(tmp))
            c=owner.create(dict(name='Synthetic headerless grid'))
            body=dict(CONFIG,layout='en',csv=EN,nullHeight='-9999',id=c['id'])
            self.assertEqual(owner.field.command('columns',body)['count'],2)
            candidate=owner.field.command('preview',body)
            with self.assertRaisesRegex(ValueError,'Review'):
                owner.field.command('import',body|dict(preview='stale'))
            stored=owner.field.command('import',body|dict(preview=candidate['id']))['book']
            self.assertEqual(stored['points'][0]['z'],0)
            self.assertEqual((owner.field.folder(c)/(stored['sourceHash']+'.csv')).read_bytes(),EN.encode())
            self.assertEqual(owner.field.command('read',body)['book'],stored)


class VisitTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner=Processing(Path(tmp.name))
        self.c=self.owner.create(dict(name='Synthetic visits'))
        self.config=CONFIG|dict(id=self.c['id'])
        candidate=self.owner.field.command('preview',self.config)
        self.book=self.owner.field.command('import',self.config|dict(preview=candidate['id']))['book']
        self.body=dict(self.config,revision=self.book['revision'],csv=RETURN,horizontalM=.05,verticalM=.05)

    def compare(self,**params):
        return self.owner.field.command('revisit',self.body|params)

    def test_signs_exact_matches_limits_and_read_only(self):
        folder=self.owner.field.folder(self.c)
        before={p.name:p.read_bytes() for p in folder.iterdir()}
        result=self.compare()
        self.assertEqual(result['common'],4)
        self.assertEqual((result['nHorizontal'],result['nVertical'],result['exceeded']),(3,2,2))
        self.assertAlmostEqual(result['maximumH'],.1)
        self.assertAlmostEqual(result['maximumV'],.06)
        rows={p['id']:p for p in result['rows']}
        a=rows['A']
        self.assertEqual(a['role'],'control')
        self.assertAlmostEqual(a['dx'],.03)
        self.assertAlmostEqual(a['dy'],-.04)
        self.assertAlmostEqual(a['dz'],-.06)
        self.assertFalse(a['overH'])
        self.assertTrue(a['overV'])
        self.assertTrue(rows['C']['overH'])
        self.assertFalse(rows['C']['overV'])
        self.assertEqual(rows['B']['issue'],'Review solution status')
        self.assertIsNone(rows['B']['distance'])
        self.assertIsNone(rows['K2']['dz'])
        self.assertIsNone(rows['K']['second'])
        self.assertIsNone(rows['NEW']['first'])
        self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()},before)
        self.assertEqual(self.owner.field.command('read',self.body)['book'],self.book)
        self.assertEqual(self.owner.read(self.c['id'])['runs'],[])
        json.dumps(result,allow_nan=False)

    def test_frame_identity_and_individual_unit_conversion(self):
        mixed=self.compare(frame=FRAME|dict(zUnit='ft'),csv=RETURN.replace('60.44','200'))
        self.assertAlmostEqual(mixed['rows'][0]['dz'],.46)
        self.assertEqual(mixed['nVertical'],2)
        for frame in [dict(vertical='unknown'),dict(verticalName='Different benchmark')]:
            r=self.compare(frame=FRAME|frame)
            self.assertEqual(r['nVertical'],0)
            self.assertIsNone(r['maximumV'])
            self.assertIsNone(r['rows'][0]['overV'])
            self.assertEqual(r['exceeded'],1)
            self.assertTrue(any('No heights' in w for w in r['warnings']))
        for frame in [dict(epoch=2027),dict(realization='Different'),dict(realization='unknown')]:
            with self.assertRaisesRegex(ValueError,'realization'):
                self.compare(frame=FRAME|frame)
        old={**self.book,'frame':{**self.book['frame'],'realization':''}}
        with self.assertRaisesRegex(ValueError,'realization'):
            occupations.compare(old,self.body|dict(frame=FRAME|dict(realization='')),[])

    def test_reject_stale_identical_or_uncertain_visits(self):
        for params in (dict(revision='stale'),dict(csv=ROWS),dict(horizontalM=0),
                       dict(verticalM='NaN'),dict(method='example'),dict(csv=RETURN.lower())):
            with self.subTest(keys=list(params)),self.assertRaises(ValueError):
                self.compare(**params)
        result=self.compare(csv=RETURN.replace('fix','float'),verticalM='',horizontalM=None)
        self.assertEqual((result['nHorizontal'],result['nVertical']),(0,0))
        self.assertIsNone(result['maximumH'])
        self.assertTrue(any('No usable' in w for w in result['warnings']))
        same=self.compare(csv=ROWS.replace('\n','\r\n'))
        self.assertEqual(same['maximumH'],0)
        self.assertTrue(any('identical' in w for w in same['warnings']))
