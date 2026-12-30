"""Synthetic receiver records and images. Never for hardware or a survey."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

import survey
from processing import Processing

ROWS = """id,northing,easting,elevation,role,horizontal,vertical
A,4300000,600000,60.5,control,0.01,0.03
B,4300000,600050,61,control,0.01,0.03
C,4300050,600050,61,control,0.01,0.03
D,4300050,600000,59,control,0.01,0.03
E,4300025,600025,62,control,0.01,0.03
K,4300010,600030,60,check,0.02,0.04
K2,4300030,600018,,check,0.02,
R,4300040,600034,,reference,,
"""
FRAME = dict(epsg=32610,unit='m',zUnit='m',vertical='local',verticalName='Synthetic benchmark',
             realization='Synthetic grid',epoch=2026.25)
CONFIG = dict(csv=ROWS,frame=FRAME,method='rtk',solution='fixed',receiver='Synthetic receiver',
              source='Synthetic test record',occupation='180 s',antenna='2 m, ground heights already reduced')


def fake_photo(i):
    data=io.BytesIO()
    # Keep equal-size replacements independent of the platform's PNG compressor.
    Image.new('RGB',(100,80),(i*10,30,180)).save(data,'PNG',compress_level=0)
    return data.getvalue()


class SurveyTests(unittest.TestCase):
    def test_import_and_resolution(self):
        result=survey.import_book(CONFIG,[])
        self.assertEqual(result['points'][0]['x'],600000)
        self.assertEqual(result['points'][0]['y'],4300000)
        self.assertIsNone(result['points'][6]['z'])
        for bad in (dict(method='phone'),dict(solution='float'),dict(solution=''),
                    dict(csv=ROWS.replace('K2,','k,')),dict(csv=ROWS.replace('control','maybe')),
                    dict(frame=FRAME|{'epsg':3857}),dict(frame=FRAME|{'epsg':4326}),
                    dict(csv=ROWS.replace('4300000,600000','600000,4300000')),
                    dict(csv=ROWS.replace('4300000,600000','4300000,600050')),
                    dict(csv=ROWS.replace('60.5','NaN')),dict(frame=FRAME|{'unit':'ft'}),
                    dict(mapping={'id':'id','x':'easting','y':'easting'}),
                    dict(csv=ROWS.replace('easting','easting (ft)'))):
            with self.subTest(bad=list(bad)), self.assertRaises(ValueError):
                survey.import_book(CONFIG|bad,[])
        with self.assertRaisesRegex(ValueError,'header'):
            survey.columns('id,id,easting,northing\nX,X,0,1')
        self.assertEqual(survey.grid(6413)[1],'us-ft')
        self.assertAlmostEqual(survey.UNITS['us-ft'],1200/3937,10)
        self.assertFalse(survey.same_frame(FRAME,FRAME|{'epoch':2026.0}))
        self.assertFalse(survey.same_frame(FRAME,FRAME|{'verticalName':'Other'},True))
        self.assertFalse(survey.same_frame(FRAME,FRAME|{'vertical':'unknown'},True))

    def test_reference_conflicts_never_convert_a_grid_or_guess_heights(self):
        frame=FRAME|dict(epsg=25830,geoid='',vertical='ellipsoid',verticalName='GRS 80')
        for key,other in dict(epsg=32630,unit='us-ft',epoch=None,realization='',vertical='unknown',
                             verticalName='Other',geoid='Other',zUnit='unknown').items():
            with self.subTest(field=key):
                alt=frame|{key:other}
                self.assertEqual(survey.frame_conflicts(frame,alt,True),[key])
                self.assertFalse(survey.same_frame(frame,alt,True))
                self.assertEqual(survey.same_frame(frame,alt),key in ('vertical','verticalName','geoid','zUnit'))
        unknown=frame|dict(vertical='unknown',zUnit='unknown')
        self.assertEqual(survey.frame_conflicts(unknown,unknown,True),['vertical','zUnit'])
        self.assertFalse(survey.same_frame(unknown,unknown,True))
        self.assertTrue(survey.same_frame(frame,frame|dict(zUnit='us-ft'),True))

    def test_residuals_missing_height(self):
        metrics=survey.stats([dict(dx=-.03,dy=.04,dz=-.09),dict(dx=.06,dy=-.08),dict(dz=.03),{}])
        self.assertEqual((metrics['nHorizontal'],metrics['nVertical']),(2,2))
        self.assertAlmostEqual(metrics['biasX'],.015)
        self.assertAlmostEqual(metrics['biasY'],-.02)
        self.assertAlmostEqual(metrics['biasZ'],-.03)
        self.assertAlmostEqual(metrics['rmseH'],(.0125/2)**.5)
        self.assertAlmostEqual(metrics['rmseZ'],(.009/2)**.5)
        self.assertIsNone(survey.stats([])['rmseH'])
        self.assertIsNone(survey.stats([{}])['rmseZ'])

    def test_controller_delimiters_and_bom(self):
        for sep in (';',',','\t'):
            sample='\ufeff'+'Name;Easting;Northing;Elevation;Code\nA;600005;4300000;61.73;marker'.replace(';',sep)
            result=survey.import_book(dict(CONFIG,csv=sample),[])
            self.assertEqual(result['points'][0]['x'],600005.)
            self.assertEqual(result['points'][0]['role'],'reference')
            self.assertEqual(result['sourceHash'],hashlib.sha256(sample.encode()).hexdigest())
        with self.assertRaisesRegex(ValueError,'delimiter'):
            survey.columns('Point|Easting|Northing\nA|2|3')


class RegisterTests(unittest.TestCase):
    def setUp(self):
        engine=patch('processing.engine_space',return_value=None)
        engine.start()
        self.addCleanup(engine.stop)
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p=Processing(temp.name)
        self.cid=self.p.create({'name':'Synthetic capture'})['id']
        for i in range(3):
            self.upload(f'synthetic{i}.png',fake_photo(i))
        preview=self.op('preview',**CONFIG)
        self.current=self.op('import',**CONFIG,preview=preview['id'])['book']

    def upload(self,name,data):
        return self.p.upload(self.cid,name,0,len(data),io.BytesIO(data),len(data))

    def op(self,operation,**data):
        return self.p.field.command(operation,dict(id=self.cid,**data))

    def mark(self,target,i,**data):
        self.current=self.op('mark',point=target,photo=f'synthetic{i}.png',
                             revision=self.current['revision'],**data)['book']

    def all_marks(self):
        for n,t in enumerate('ABCDE'):
            for i in range(3):
                self.mark(t,i,x=10*n+i,y=4*n+2.75)

    def test_marking_preflight_and_window(self):
        before=self.current['revision']
        for target,x,y in [('K',1,2),('A',100,2),('A',1,-1),('A',1,float('inf'))]:
            with self.assertRaises(ValueError):
                self.mark(target,0,x=x,y=y)
        self.all_marks()
        with self.assertRaisesRegex(ValueError,'register changed'):
            self.op('export',revision=before)
        self.mark('B',1,action='exclude')
        with self.assertRaisesRegex(ValueError,'three distinct'):
            self.op('export',revision=self.current['revision'])
        self.mark('B',1,x=1,y=23)
        self.assertEqual(len(self.op('export',revision=self.current['revision']).splitlines()),16)
        data=self.op('photo',photo='synthetic1.png',window=[20,10,60,40])
        self.assertEqual(Image.open(io.BytesIO(data)).size,(40,30))
        with self.assertRaises(ValueError):
            self.op('photo',photo='../synthetic1.png')
        with self.assertRaises(ValueError):
            self.op('photo',photo='synthetic1.png',window=[20,0,105,80])
        with self.assertRaisesRegex(ValueError,'orientation'):
            survey.usable_photo(self.p.read(self.cid)['files'][0]|{'orientation':8})
        (self.p.capture_path(self.cid)/'media/synthetic0.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('photo',photo='synthetic0.png')

    def test_missing_z_and_distinct_images(self):
        self.all_marks()
        files=self.p.read(self.cid)['files']
        self.current['points'][2]['z']=None
        with self.assertRaisesRegex(ValueError,'elevation'):
            survey.control_bytes(self.current,files)
        self.current['points'][2]['z']=10
        self.current['frame']['zUnit']='us-ft'
        self.assertAlmostEqual(float(survey.control_bytes(self.current,files).splitlines()[7].split()[2]),10*1200/3937,places=6)
        self.current['marks'][1]['sha256']=self.current['marks'][0]['sha256']
        with self.assertRaisesRegex(ValueError,'three distinct'):
            survey.control_bytes(self.current,files)

    def test_uppercase_control_file_is_offered_and_sent_under_the_engine_name(self):
        self.upload('GCP_LIST.TXT',b'External synthetic file')
        self.p.ready=True
        sent={}
        with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]), \
                patch.object(self.p,'api',side_effect=lambda path,body=None,**kw:{'id':'synthetic','status':10}), \
                patch.object(self.p,'send_file',side_effect=lambda path,file,name:sent.update({name:file.read_bytes()})):
            run=self.p.submit(dict(id=self.cid,preset='custom',controlSource='uploaded',revision=self.current['revision']))['runs'][-1]
        self.assertEqual(sent['gcp_list.txt'],b'External synthetic file')
        self.assertEqual(run['control']['hash'],hashlib.sha256(b'External synthetic file').hexdigest())

    def test_failed_capture_save_restores_the_matching_register(self):
        before=self.current['revision']
        with patch.object(self.p,'write',side_effect=OSError('Synthetic full disk')),self.assertRaises(OSError):
            self.mark('A',0,x=3,y=3)
        self.assertEqual(self.p.field.read(self.p.read(self.cid))['revision'],before)

    def test_run_without_an_engine_task_does_not_block_checks(self):
        c=self.p.read(self.cid)
        c['runs']=[dict(id='f'*32,status='Upload failed',control=dict(source='register',register='x',revision='y'))]
        self.p.write(c)
        self.assertEqual(len(self.p.field.history(c,self.current,dict(source=dict(type='file')))),1)

    def test_exact_submission_and_restart(self):
        self.all_marks()
        self.upload('gcp_list.txt',b'External file only')
        p=self.p
        p.ready=True
        inputs={}
        def send(path,file,name):
            inputs[name]=file.read_bytes()
        def api(path,body=None,*,limit=None):
            if path.endswith('output/?line=0'):
                self.assertIsNotNone(limit)
                return ['[INFO] Synthetic reconstruction completed']
            return {'id': 'synthetic', 'status': 40, 'pending_action':None, 'available_assets':['dsm.tif']}
        args=dict(id=self.cid,preset='custom',revision=self.current['revision'])
        with patch.object(p,'options',return_value=[{'name':'max-concurrency'}]),patch.object(p,'api',side_effect=api),patch.object(p,'send_file',side_effect=send):
            with self.assertRaisesRegex(ValueError,'control source'):
                p.submit(args)
            run=p.submit(args|{'controlSource':'register'})['runs'][-1]
            gcp=inputs['gcp_list.txt']
            self.assertIn(b'600000.000000000 4300000.000000000 60.500000 0.000000 2.750000',gcp)
            self.assertEqual({row.split()[-1] for row in gcp.splitlines()[1:]},set(b'ABCDE'[i:i+1] for i in range(5)))
            self.assertEqual(run['control']['hash'],hashlib.sha256(gcp).hexdigest())
            self.assertEqual(len(run['inputs']),4)
            self.assertEqual((p.capture_path(self.cid)/'media/gcp_list.txt').read_bytes(),b'External file only')
            frozen=p.capture_path(self.cid)/'run-inputs'/run['id']
            self.mark('A',0,action='remove')
            self.assertEqual((frozen/'gcp_list.txt').read_bytes(),gcp)
            self.assertEqual(len(json.loads((frozen/'register.json').read_text())['marks']),15)
            fake={'source':{'type':'run','run':run['id']}}
            self.assertEqual(p.field.history(p.read(self.cid),self.current,fake),[])
            changed=survey.import_book(CONFIG|{'csv':ROWS.replace('A,4300000,600000,60.5,control','X,4300000,600000,60.5,check')},[])
            with self.assertRaisesRegex(ValueError,'used as control'):
                p.field.history(p.read(self.cid),changed,fake)
            p.control({'id':self.cid,'run':run['id'],'action':'restart'})
            self.assertEqual(p.read(self.cid)['runs'][0]['engineReview']['codes'],['controlUnknown'])
            self.assertEqual(p.read(self.cid)['runs'][0]['controlFit']['state'],'notReported')
            self.assertIn('changed',str(p.field.history(p.read(self.cid),self.current,fake)))
            inputs.clear()
            p.submit(args|{'controlSource':'none','revision':self.current['revision']})
            self.assertNotIn('gcp_list.txt',inputs)
            p.submit(args|{'controlSource':'uploaded','revision':self.current['revision']})
            self.assertEqual(inputs['gcp_list.txt'],b'External file only')
