"""Synthetic map snapshots only. No external files, aircraft, or survey evidence."""
from concurrent.futures import ThreadPoolExecutor
import io
import os
from unittest.mock import patch

import numpy as np
from PIL import Image

import raster_bytes
import rasters
from test_atlas import MapCase, tif
from test_checkerboard import checker
from test_ring_target import annulus


class VerifiedRasterTests(MapCase):
    def setUp(self):
        super().setUp()
        self.data = tif()
        self.other = self.upload(tif(scale=2))

    def preview(self,layer,**options):
        return self.op('preview',product=layer['id'],sha256=layer['sha256'],**options)

    def compare(self,a,b,pixel):
        pick = dict(pixel=pixel)
        return self.op('alignment', revision=self.op('read')['revision'], product=a['id'],comparison=b['id'],
                       pairs=[dict(label='Synthetic corner',a=pick,b=pick)], title='Synthetic comparison')

    def test_unchanged_stamp_does_not_authorize_replacement(self):
        source = self.upload(self.data)
        path = self.atlas.path(self.cid,source)
        self.op('verify',product=source['id'])
        self.preview(source)
        changed = tif(np.full((50,50),42,dtype='float32'))
        self.assertEqual(len(changed),len(self.data))
        path.write_bytes(changed)
        os.utime(path,ns=(source['modified'],source['modified']))
        self.assertEqual(path.stat().st_mtime_ns,source['modified'])
        with self.assertRaisesRegex(ValueError,'changed'):
            self.preview(source)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('verify',product=source['id'])
        path.write_bytes(self.data)
        self.assertTrue(self.preview(source).startswith(b'\x89PNG'))

    def test_replace_after_hash_cannot_save_hidden_points(self):
        rgba = np.full((4,50,50),200,dtype='uint8')
        changed = tif(rgba,nodata=None)
        rgba[3,12,14] = 0
        original = tif(rgba,nodata=None)
        self.assertEqual(len(original),len(changed))
        layer = self.upload(original)
        path = self.atlas.path(self.cid,layer)
        index = raster_bytes.index
        def replace(file,product,**kw):
            hashes = index(file,product,**kw)
            if file==path:
                path.write_bytes(changed)
                os.utime(path,ns=(layer['modified'],layer['modified']))
            return hashes
        for a,b in [(layer,self.other),(self.other,layer)]:
            with self.assertRaisesRegex(ValueError,'missing data'):
                self.compare(a,b,[14.5,12.5])
            with patch.object(raster_bytes,'index',side_effect=replace), self.assertRaisesRegex(ValueError,'changed'):
                self.compare(a,b,[14.5,12.5])
            self.assertEqual(path.read_bytes(),changed)
            path.write_bytes(original)
        self.assertNotIn('alignments',self.op('read'))

    def test_change_outside_the_read_window_stops_save(self):
        source = self.upload(self.data)
        path = self.atlas.path(self.cid,source)
        observe = rasters.visible_mark
        def change(*args,**kwargs):
            valid = observe(*args,**kwargs)
            path.write_bytes(self.data[:-1]+bytes([self.data[-1]^1]))
            return valid
        with patch.object(rasters,'visible_mark',side_effect=change),self.assertRaisesRegex(ValueError,'changed'):
            self.compare(source,self.other,[10,10])
        self.assertNotIn('alignments',self.op('read'))

    def test_later_blocks_and_read_only_parallel_windows(self):
        raw = np.arange(1300*1300,dtype='float32').reshape(1300,1300)
        layer = self.upload(tif(raw))
        path = self.atlas.path(self.cid,layer)
        windows = [[110,100,129,123],[850,1200,869,1223]]*4
        with ThreadPoolExecutor(max_workers=4) as workers:
            images = list(workers.map(lambda box:self.preview(layer,window=box),windows))
        self.assertEqual(images[0::2],[images[0]]*4)
        self.assertEqual(images[1::2],[images[1]]*4)
        self.assertNotEqual(images[0],images[1])
        with self.assertRaisesRegex(ValueError,'changed'):
            with raster_bytes.verified(path,layer) as src:
                view = src(src.name,'rb')
                with self.assertRaises(FileNotFoundError):
                    src('unrelated.tif','rb')
                with self.assertRaises(io.UnsupportedOperation):
                    view.fileno()
                with path.open('r+b') as f:
                    f.seek(-1,os.SEEK_END)
                    last = f.read(1)[0]
                    f.seek(-1,os.SEEK_END)
                    f.write(bytes([last ^ 1]))
                view.seek(-1,os.SEEK_END)
                self.assertEqual(view.read(1),b'')

    def test_transparent_checkerboards_rings_and_initial_clicks(self):
        self.controls()
        for ring,pattern in [(False,checker()),(True,annulus())]:
            gray = np.array(pattern)
            rgba = np.stack([gray,gray,gray,np.zeros_like(gray)])
            x,y = (81,77) if ring else (27,26)
            rgba[3,y,x] = 200
            layer = self.upload(tif(rgba,nodata=255))
            alpha = np.array(Image.open(io.BytesIO(self.preview(layer))))[:,:,3]
            self.assertEqual(np.count_nonzero(alpha),1)
            pattern_name = 'ring' if ring else 'checkerboard'
            pick = dict(pixel=[x+.5,y+.5],initialPixel=[x+1.5,y-1.5],pattern=pattern_name)
            with self.assertRaisesRegex(ValueError,'missing cells'):
                self.op('refine',product=layer['id'],pixel=pick['initialPixel'],pattern=pattern_name)
            with self.assertRaisesRegex(ValueError,'missing data'):
                self.op('alignment',revision=self.op('read')['revision'],product=layer['id'],
                        comparison=self.other['id'],title='Synthetic',pairs=[
                            dict(label='Synthetic corner',a=pick,b=dict(pixel=[13,17]))])
            with self.assertRaisesRegex(ValueError,'empty pixel'):
                self.check(layer,picks=[dict(id='K',**pick),dict(id='K2',reason='Hidden')])
        self.assertFalse(self.op('read')['checks'])
        self.assertNotIn('alignments',self.op('read'))
