"""Synthetic intersections only. These tests do not establish field accuracy."""
import hashlib
import io
import math

import numpy as np
from PIL import Image, ImageFilter
from rasterio.transform import from_origin

import checkerboard
from test_atlas import MapCase, tif


def checker(angle=0):
    y,x=np.mgrid[0:55:.1,0:55:.1]-.45
    x-=26.7
    y-=26.25
    a=math.radians(angle)
    u=x*math.cos(a)+y*math.sin(a)
    v=-x*math.sin(a)+y*math.cos(a)
    arr=np.where(np.maximum(abs(u),abs(v))<=12,np.where(u*v>0,200,65),123)
    arr=arr.reshape(55,10,55,10).mean(axis=(1,3))
    return Image.fromarray(arr.astype('uint8')).filter(ImageFilter.GaussianBlur(.85))


class CheckerTests(MapCase):
    def test_synthetic_rotations_and_rejection(self):
        for a in (0,5,15,25,45,60,85,90,114,135):
            im=np.array(checker(a))
            pick=checkerboard.refine(im,28.,24.)
            self.assertLess(math.dist(pick,[26.7,26.25]),.08)
        y,x=np.indices((55,55))
        for arr in [np.ones_like(x),x*2,255*(x>25),255*((x>25)&(y>25)),np.array(checker())*.06]:
            with self.assertRaises(ValueError):
                checkerboard.refine(arr,26.,26.)

    def test_no_reference_input_and_distinct_pixel_conventions(self):
        frame=checker(26)
        raw=io.BytesIO()
        frame.save(raw,format='PNG')
        data=raw.getvalue()
        self.processing.upload(self.cid,'synthetic.png',0,len(data),io.BytesIO(data),len(data))
        photo=self.processing.field.command('refine',dict(id=self.cid,photo='synthetic.png',pixel=[28.,24.]))
        grid=self.upload(tif(np.array(frame),transform=from_origin(600000,4300050,1,1),nodata=None))
        ortho=self.op('refine',product=grid['id'],pixel=[28.5,24.5])
        self.assertLess(math.dist(ortho['pixel'],[27.2,26.75]),.1)
        self.assertAlmostEqual(photo['shiftPx'],ortho['shiftPx'])
        self.assertAlmostEqual(photo['pixel'][0]+.5,ortho['pixel'][0])
        self.assertAlmostEqual(photo['pixel'][1]+.5,ortho['pixel'][1])
        self.assertEqual(hashlib.sha256(data).hexdigest(),self.processing.read(self.cid)['files'][0]['sha256'])
        with self.assertRaises(ValueError):
            self.op('refine',product=grid['id'],pixel=[.1,.1])
        with self.assertRaisesRegex(ValueError,'original|Original'):
            path=self.processing.capture_path(self.cid)/'media'/'synthetic.png'
            path.write_bytes(b'changed')
            self.processing.field.command('refine',dict(id=self.cid,photo='synthetic.png',pixel=[28.,24.]))
        with self.assertRaisesRegex(ValueError,'far'):
            checkerboard.method(dict(initialPixel=[12,10]),[40,25])
