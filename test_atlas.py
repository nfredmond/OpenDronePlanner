"""Synthetic projected rasters and field records. Never fly or use for survey work."""
import hashlib
import io
import json
import struct
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import from_origin

from atlas import Atlas
from processing import Processing
import rasters
from test_survey import CONFIG, FRAME

SQUARE = [[0,0],[10,0],[10,10],[0,10]]
STABLE = [[10,10],[13,10],[13,13],[10,13]]


def tif(array=None,crs=32610,transform=None,nodata=-9999,scale=1,offset=0,unit=None):
    if array is None:
        array=np.ones((50,50),dtype='float32')*60
    if array.ndim==2:
        array=array[None,:,:]
    with rasterio.io.MemoryFile() as mem:
        with mem.open(driver='GTiff',width=array.shape[2],height=array.shape[1],
                      count=len(array),dtype=array.dtype,crs=crs,nodata=nodata,
                      transform=transform or from_origin(600000,4300050,1,1)) as ds:
            ds.write(array)
            ds.scales=(scale,)*len(array)
            ds.offsets=(offset,)*len(array)
            if unit:
                ds.set_band_unit(1,unit)
        return mem.read()


class MapCase(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.processing=Processing(temp.name)
        self.atlas=Atlas(self.processing)
        self.cid=self.processing.create(dict(name='PRIVATE CAPTURE',notes='PRIVATE NOTES',
                                             mission=dict(sourceOriginal='PRIVATE KMZ')))['id']

    def op(self,action,**body):
        return self.atlas.command(action,dict(id=self.cid,**body))

    def report(self,**body):
        return self.op('report',review=self.op('contents',**body)['review'],**body)

    def upload(self,data=None,kind='ortho',frame=FRAME,date='2026-12-01',name='Synthetic map'):
        if data is None:
            data=tif()
        token=self.op('begin',name=name,size=len(data),kind=kind,frame=frame,date=date)['upload']
        self.atlas.chunk(self.cid,token,0,io.BytesIO(data[:150]),150)
        self.atlas.chunk(self.cid,token,150,io.BytesIO(data[150:]),len(data)-150)
        return self.op('finish',upload=token)

    def measure(self,product,kind='area',pixels=SQUARE,**body):
        return self.op('measure',product=product['id'],kind=kind,pixels=pixels,
                       revision=self.op('read')['revision'],title='Synthetic observation',**body)['observation']

    def controls(self):
        form=dict(**CONFIG,id=self.cid)
        book=self.processing.field.command('preview',form)
        self.processing.field.command('import',dict(**form,preview=book['id']))
        return book

    def check(self,ortho,surface=None,**changes):
        state=self.op('read')
        params=dict(product=ortho['id'],surface=surface['id'] if surface else None,
                    revision=state['revision'],register=state['register']['id'],reviewer='Synthetic reviewer',
                    withheld=True,picks=[dict(id='K',pixel=[30.03,40.04]),dict(id='K2',reason='Obscured')])
        return self.op('check',**(params|changes))['observation']


class AtlasTests(MapCase):
    def test_reference_copy_requires_embedded_epsg(self):
        data=tif(crs=32630)
        copied=FRAME|dict(epsg=25830,realization='ETRS89')
        with self.assertRaisesRegex(ValueError,r'EPSG:32630 .*WGS 84.*EPSG:25830 .*ETRS89'):
            self.upload(data,frame=copied)
        self.assertFalse(self.op('read')['products'])
        self.assertFalse(list(self.atlas.folder(self.cid).glob('*.tif')))
        p=self.upload(data,frame={})
        self.assertEqual(p['frame']['epsg'],32630)
        self.assertEqual(p['frame']['realization'],'')
        self.assertEqual(p['frame']['vertical'],'unknown')
        self.assertEqual(p['sha256'],hashlib.sha256(data).hexdigest())

    def test_map_and_register_conflicts_are_specific_and_read_only(self):
        self.controls()
        p=self.upload()
        other=self.upload(tif(crs=26910),frame=FRAME|dict(epsg=26910,epoch=2010,realization='Other'))
        dsm=self.upload(kind='dsm',frame=FRAME|dict(verticalName='Other benchmark'))
        feet=self.upload(kind='dtm',frame=FRAME|dict(zUnit='ft'))
        unknown=self.upload(kind='dsm',frame=FRAME|dict(vertical='unknown',zUnit='unknown',verticalName=''))
        before=self.atlas.read(self.cid)
        reg=self.op('read')['register']
        self.assertEqual(self.atlas.read(self.cid),before)
        self.assertIn('WGS 84',reg['crsName'])
        self.assertEqual(reg['frameIssues'],{
            other['id']:['epsg','realization','epoch'],
            dsm['id']:['verticalName'],
            unknown['id']:['vertical','verticalName','zUnit']})
        self.assertTrue(all(set(point)=={'id','height','description'} for point in reg['points']))
        with self.assertRaisesRegex(ValueError,r'EPSG \(26910 vs 32610\).*datum realization.*epoch'):
            self.check(other)
        with self.assertRaisesRegex(ValueError,r'height datum .*Other benchmark.*Synthetic benchmark'):
            self.check(p,dsm)
        self.assertFalse(self.op('read')['checks'])
        result=self.check(p,feet)
        first=result['rows'][0]
        self.assertAlmostEqual(first['observedZM'],60*.3048)
        self.assertAlmostEqual(first['dz'],60*.3048-first['refZ'])

    def test_import_preview_reopen_and_custody(self):
        data=tif()
        p=self.upload(data)
        self.assertEqual(self.processing.read(self.cid)['files'],[])
        self.assertEqual(hashlib.sha256(data).hexdigest(),p['sha256'])
        self.assertEqual(p['bounds'],[600000.,4300000.,600050.,4300050.])
        reopened=Atlas(self.processing).status(self.cid)
        self.assertEqual(reopened['products'][0],p)
        png=self.op('preview',product=p['id'],window=[1,2,7,11])
        self.assertEqual(Image.open(io.BytesIO(png)).size,(6,9))
        with self.assertRaises(ValueError):
            self.op('preview',product=p['id'],window=[0,0,51,36])
        with self.assertRaises(ValueError):
            self.op('measure',product=p['id'],kind='area',pixels=SQUARE,revision='old')
        file=self.atlas.path(self.cid,p)
        file.write_bytes(data[:-1]+bytes([data[-1]^1]))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.measure(p)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('verify',product=p['id'])
        self.assertFalse(self.op('read')['measurements'])

    def test_corrupt_catalog(self):
        self.upload()
        path=self.atlas.folder(self.cid)/'catalog.json'
        doc=json.loads(path.read_text())
        doc['products'][0]['left']=42
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError,'catalog'):
            self.op('read')

    def test_import_validation(self):
        data=tif()
        token=self.op('begin',name='Synthetic import',size=len(data),kind='ortho')['upload']
        with self.assertRaises(ValueError):
            self.atlas.chunk(self.cid,token,1,io.BytesIO(data),20)
        with self.assertRaises(ValueError):
            self.op('finish',upload=token)
        with self.assertRaises(ValueError):
            self.op('cancel',upload='../capture')
        self.op('cancel',upload=token)
        for bad in [b'NOT A TIFF'*100,tif(crs=4326),tif(crs=3857),tif(transform=from_origin(20,50,1,2)),
                    tif(np.full((16,16),-9999,dtype='float32'))]:
            with self.subTest(data=len(bad)), self.assertRaises(ValueError):
                self.upload(bad,frame={})
        with self.assertRaises(ValueError):
            self.upload(tif(unit='ft'),kind='dsm')
        with self.assertRaises(ValueError):
            self.upload(frame=FRAME|dict(epsg=32611))
        with self.assertRaises(ValueError):
            self.upload(date='2024-02-30')
        self.assertEqual(self.op('read')['products'],[])

    def test_line_tape_sampled_profile_and_geometry(self):
        p=self.upload()
        arr=np.arange(2500,dtype='float32').reshape(50,50)
        arr[0,2]=-9999
        s=self.upload(tif(arr,scale=.5,offset=100),'dsm')
        obs=self.measure(p,'line',[[.5,.5],[4.5,.5]],surface=s['id'],tapeM=5)
        self.assertEqual(obs['result']['profile'],[[0,100],[1,100.5],[2,None],[3,101.5],[4,102]])
        self.assertEqual(obs['result']['scaleDifferencePct'],-20.)
        self.assertEqual(obs['result']['slopePct'],50.)
        self.assertEqual(obs['result']['azimuthDeg'],90.)
        self.assertEqual(self.measure(p,'area')['result'],dict(areaM2=100.,perimeterM=40.))
        point=self.measure(p,'point',[[2.1,.8]],surface=s['id'])
        self.assertIsNone(point['result']['elevationM'])
        self.assertEqual(self.measure(p,'line',[[.5,.5],[3.5,4.5]])['result']['lengthM'],5.)
        for kind,coords in [('point',[[50,20]]),('area',[[0,0],[2,2],[0,2],[2,0]]),
                            ('line',[[0,0],[0,0]]),('line',[[1,-2],[3,1]])]:
            with self.assertRaises(ValueError):
                self.measure(p,kind,coords)

    def test_grid_and_vertical_unit_conversions(self):
        p=self.upload(tif(crs=6413),frame=dict(unit='us-ft'))
        self.assertAlmostEqual(self.measure(p)['result']['areaM2'],100*(1200/3937)**2)
        s=self.upload(tif(crs=6413),'dsm',frame=FRAME|dict(epsg=6413,unit='us-ft',zUnit='ft'))
        obs=self.measure(s,'volume',surface=s['id'],baseMode='constant',baseM=0,biasM=.1)
        self.assertAlmostEqual(obs['result']['aboveM3'],60*.3048*100*(1200/3937)**2)
        unknown=self.upload(kind='dsm',frame={})
        with self.assertRaisesRegex(ValueError,'reference'):
            self.measure(unknown,'volume',surface=unknown['id'],baseMode='constant',baseM=0,biasM=.1)

    def test_volume_distribution_nodata_and_sensitivity(self):
        arr=np.full((50,50),61,dtype='float32')
        arr[:5,:10]=58
        arr[0,0]=-9999
        arr[8,8]=np.nan
        s=self.upload(tif(arr),'dsm')
        obs=self.measure(s,'volume',surface=s['id'],baseMode='constant',baseM=60,biasM=.05,
                         material='Synthetic gravel',density=1700,cost=12)
        r=obs['result']
        self.assertEqual((r['validCells'],r['totalCells'],r['coveragePct']),(98,100,98))
        self.assertEqual((r['aboveM3'],r['belowM3'],r['netM3']),(49,98,-49))
        self.assertEqual((r['aboveMassTonnes'],r['aboveValueUSD']),(83.3,588))
        self.assertAlmostEqual(r['sensitivityM3'],4.9)
        with self.assertRaisesRegex(ValueError,'complete elevations'):
            self.measure(s,'volume',surface=s['id'],baseMode='boundary',biasM=.1)

    def test_fitted_plane_and_change_guardrails(self):
        y,x=np.indices((50,50),dtype='float32')
        earlier=2*x+3*y+22
        later=earlier.copy()
        later[1:9,1:9]+=1
        s=self.upload(tif(later),'dsm')
        q=self.upload(tif(earlier),'dsm',date='2026-11-01')
        plain=self.measure(s,'volume',surface=s['id'],baseMode='boundary')['result']
        self.assertFalse({'biasM','sensitivityM3'}&plain.keys())
        r=self.measure(s,'volume',surface=s['id'],baseMode='boundary',biasM=.03)
        self.assertAlmostEqual(r['base']['slopeE'],2)
        self.assertAlmostEqual(r['base']['slopeN'],-3)
        self.assertAlmostEqual(r['result']['netM3'],64)
        params=dict(surface=s['id'],baseline=q['id'])
        with self.assertRaises(ValueError):
            self.measure(s,'change',**params,thresholdM=.1,biasM=.05)
        stable=self.measure(s,'stable',STABLE,**params)
        params.update(stable=stable['id'],thresholdM=.1,biasM=.05)
        change=self.measure(s,'change',**params)
        self.assertEqual(change['result']['netM3'],64)
        self.assertEqual(change['result']['ignoredCells'],36)
        with self.assertRaisesRegex(ValueError,'outside'):
            self.measure(s,'change',STABLE,**params)
        with self.assertRaisesRegex(ValueError,'linked'):
            self.op('archive',observation=stable['id'],revision=self.op('read')['revision'])
        for f in [FRAME|dict(verticalName='Other'),FRAME|dict(epoch=2025)]:
            wrong=self.upload(tif(earlier),'dsm',frame=f,date='2026-10-01')
            with self.assertRaisesRegex(ValueError,'differ'):
                self.measure(s,'stable',STABLE,surface=s['id'],baseline=wrong['id'])
        with self.assertRaisesRegex(ValueError,'active elevation grid'):
            self.measure(s,'stable',STABLE,surface=q['id'],baseline=s['id'])
        with self.assertRaisesRegex(ValueError,'earlier'):
            self.measure(q,'stable',STABLE,surface=q['id'],baseline=s['id'])
        unreliable=self.measure(s,'stable',SQUARE,surface=s['id'],baseline=q['id'])
        with self.assertRaisesRegex(ValueError,'RMS'):
            self.measure(s,'change',STABLE,**(params|dict(stable=unreliable['id'])))

    def test_shifted_grid_and_partial_intersection(self):
        over=self.upload()
        s=self.upload(tif(transform=from_origin(600002.25,4300048.75,1,1)),'dsm')
        r=self.measure(over,'area',surface=s['id'])['result']
        self.assertEqual(r['coveragePct'],72.)
        other=self.upload(tif(transform=from_origin(600500,4300500,1,1)),'dtm')
        with self.assertRaisesRegex(ValueError,'overlap'):
            self.measure(over,'area',surface=other['id'])

    def test_visual_relief_window_units_mask_and_bound(self):
        arr=np.arange(24,dtype='float32').reshape(4,6)
        arr[1,2]=-9999
        dsm=self.upload(tif(arr,scale=.5,offset=10),'dsm',frame={'zUnit':'ft'})
        blob=self.op('relief',product=dsm['id'],window=[1,1,5,3])
        self.assertEqual(struct.unpack('<II',blob[:8]),(4,2))
        expected=arr[1:3,1:5].copy()
        expected[0,1]=np.nan
        np.testing.assert_allclose(np.frombuffer(blob,offset=8,dtype='<f4').reshape(2,4),
                                   (expected*.5+10)*.3048,rtol=1e-6)
        with self.assertRaisesRegex(ValueError,'outside'):
            self.op('relief',product=dsm['id'],window=[1,0,7,2])
        with self.assertRaisesRegex(ValueError,'Height reference'):
            self.op('probe',product=dsm['id'],surface=dsm['id'],pixels=[[0,0]])
        for p in (self.upload(),self.upload(kind='dtm',frame={})):
            with self.assertRaisesRegex(ValueError,'units'):
                self.op('relief',product=p['id'])
        big=np.ones((960,1920),dtype='float32')
        big[31,15]=-9999
        packet=self.op('relief',product=self.upload(tif(big),'dtm')['id'])
        self.assertEqual(struct.unpack('<II',packet[:8]),(480,240))
        heights=np.frombuffer(packet,offset=8,dtype='<f4').reshape(240,480)
        self.assertTrue(np.isnan(heights[7,3]))
        self.assertEqual(heights[7,4],1.)
        self.assertEqual(np.count_nonzero(np.isnan(heights)),1)

    def test_checkpoints_omissions_and_signs(self):
        self.controls()
        states=self.op('read')['register']
        self.assertNotIn('x',states['points'][0])
        p=self.upload()
        arr=np.ones((50,50),dtype='float32')*100
        arr[40,30]=58.25
        s=self.upload(tif(arr),'dtm')
        with self.assertRaisesRegex(ValueError,'withheld'):
            self.check(p,s,withheld=False)
        with self.assertRaisesRegex(ValueError,'Account'):
            self.check(p,s,picks=[dict(id='K',pixel=[30,40])])
        with self.assertRaisesRegex(ValueError,'Account'):
            self.check(p,s,picks=[dict(id='K',pixel=[30,40])]*2)
        with self.assertRaisesRegex(ValueError,'why'):
            self.check(p,s,picks=[dict(id='K',pixel=[30,40]),dict(id='K2')])
        r=self.check(p,s)
        self.assertIn('External processing history is unverified.',r['warnings'])
        self.assertEqual(r['stats']['nHorizontal'],1)
        self.assertEqual(r['stats']['nVertical'],1)
        self.assertAlmostEqual(r['stats']['rmseH'],.05)
        self.assertAlmostEqual(r['stats']['biasY'],-.04)
        self.assertEqual(r['stats']['biasZ'],-1.75)
        self.assertEqual(r['rows'][1]['omitted'],'Obscured')
        self.assertTrue(any('exploratory' in msg for msg in self.check(p)['warnings']))
        wrong=self.upload(tif(arr),'dtm',frame=FRAME|dict(verticalName='Other'))
        with self.assertRaisesRegex(ValueError,'datum'):
            self.check(p,wrong)

    def test_cache_snapshot_and_changed_upstream(self):
        data=tif()
        run=dict(id='a'*32,status='Completed',assets=['orthophoto.tif'],processingTime=1000)
        capture=self.processing.read(self.cid)
        capture['runs']=[run]
        self.processing.write(capture)
        body=dict(run=run['id'],asset='orthophoto.tif',name='Synthetic map')
        with self.assertRaisesRegex(ValueError,'Start'):
            self.op('cache',**body)
        self.processing.ready=True
        def stream(size):
            out=io.BytesIO(data)
            out.headers={'Content-Length':str(size)}
            return out
        with patch.object(self.processing,'refresh',return_value=capture):
            with patch.object(self.processing,'asset_response',return_value=stream(len(data)+1)):
                with self.assertRaisesRegex(ValueError,'interrupted'):
                    self.op('cache',**body)
            with patch.object(self.processing,'asset_response',return_value=stream(len(data))):
                with self.assertRaisesRegex(ValueError,'EPSG:32610 .*EPSG:26910'):
                    self.op('cache',frame=FRAME|dict(epsg=26910),**body)
                self.assertFalse(self.op('read')['products'])
                self.assertFalse(list((self.atlas.folder(self.cid)/'incoming').iterdir()))
            with patch.object(self.processing,'asset_response',return_value=stream(len(data))):
                product=self.op('cache',**body)
        run['processingTime']=2000
        other={**capture,'runs':[dict(run,processingTime=3000)]}
        with patch.object(self.processing,'refresh',side_effect=[capture,other]), \
                patch.object(self.processing,'asset_response',return_value=stream(len(data))):
            with self.assertRaisesRegex(ValueError,'changed'):
                self.op('cache',**body)
        self.processing.write(capture)
        self.assertTrue(self.op('read')['alerts'][product['id']])
        self.assertFalse(self.processing.delivery_lock.locked())
        self.assertEqual(len(self.op('read')['products']),1)

    def test_camera_provenance_is_allowlisted_and_warns_on_experimental_or_partial_input(self):
        data=tif()
        self.processing.ready=True
        capture=self.processing.read(self.cid)
        for i,(fields,label,warning) in enumerate([
                ({},'Unknown',None),
                (dict(source='embedded'),'Embedded image metadata',None),
                (dict(source='autel'),'Experimental Autel XT705','fix status'),
                (dict(source='csv'),'Camera CSV',None),
                (dict(source='uploaded',missing=2),'Supplied geo.txt and embedded','only part'),
                (dict(source='PRIVATE VALUE'),'Unknown',None)]):
            positions=dict(fields,heightNote='PRIVATE NOTE <script>',file='PRIVATE.csv',
                           worstPhoto='PRIVATE.jpg',warnings=['PRIVATE WARNING'])
            run=dict(id=str(i)*32,status='Completed',assets=['orthophoto.tif'],processingTime=1000,
                     mode='cpu',positions=positions,options={})
            capture['runs'].append(run)
            self.processing.write(capture)
            out=io.BytesIO(data)
            out.headers={'Content-Length':str(len(data))}
            with patch.object(self.processing,'refresh',return_value=capture), \
                    patch.object(self.processing,'asset_response',return_value=out):
                p=self.op('cache',run=run['id'],asset='orthophoto.tif',name='Synthetic map')
            body=dict(product=p['id'],revision=self.op('read')['revision'],
                      brief=dict(title='Synthetic report',limitations='Software test only'))
            report=self.report(**body).decode('utf8')
            self.assertIn('Camera input · '+label,report)
            self.assertNotIn('PRIVATE',report+json.dumps(p))
            if warning:
                self.assertIn(warning,report)
            else:
                self.assertNotIn(p['id'],self.op('read')['alerts'])
        private=self.processing.report(self.cid).decode('utf8')
        self.assertIn('PRIVATE NOTE &lt;script&gt;',private)
        self.assertNotIn('<script>',private)
