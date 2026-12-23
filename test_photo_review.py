"""Synthetic photo review, original custody and explicit engine input choices."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import photo_review
from processing import Processing
from test_atlas import tif


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner=Processing(Path(tmp.name))
        self.cid=self.owner.create({'name':'Synthetic review'})['id']

    def add(self,name,content=None,orientation=1):
        if content is None:
            data=io.BytesIO()
            exif=Image.Exif()
            exif[274]=orientation
            Image.new('RGB',(1024,720),'navy').save(data,'TIFF' if name.endswith('.tif') else 'JPEG',exif=exif)
            content=data.getvalue()
        return self.owner.upload(self.cid,name,0,len(content),io.BytesIO(content),len(content))['file']

    def test_grid_products_never_enter_the_camera_set(self):
        with self.assertRaisesRegex(ValueError,'Analyze'):
            self.add('synthetic.tif',tif())
        with self.assertRaisesRegex(ValueError,'TIFF'):
            self.add('bad.tiff',b'not a photo')
        self.assertEqual(self.owner.read(self.cid)['files'],[])
        self.assertEqual(self.add('camera.tif')['kind'],'photo')

    def test_reviewer_orientation_checksum_and_area(self):
        f=self.add('synthetic 6.jpg',orientation=6)
        params=dict(id=self.cid,name=f['name'])
        with Image.open(io.BytesIO(photo_review.inspect(self.owner,params,True))) as thumb:
            self.assertEqual(thumb.size,(253,360))
        crop=photo_review.inspect(self.owner,params|dict(window=[0,400,720,1024]))
        with Image.open(io.BytesIO(crop)) as im:
            self.assertEqual(im.size,(720,624))
        (self.owner.capture_path(self.cid)/'media'/f['name']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'checksum'):
            photo_review.inspect(self.owner,params)

    def test_exclusions_require_review_and_do_not_rewrite_runs(self):
        f=self.add('frame1.jpg')
        self.add('frame2.jpg')
        self.add('frame3.jpg')
        body=dict(id=self.cid,name=f['name'],sha256=f['sha256'],action='exclude')
        with self.assertRaisesRegex(ValueError,'reason'):
            photo_review.change(self.owner,body)
        decision=photo_review.change(self.owner,body|dict(reason='Synthetic motion blur'))
        self.assertEqual(len(decision['files']),3)
        self.assertEqual(len(decision['excludedPhotos']),1)
        with self.assertRaisesRegex(ValueError,'selection changed'):
            photo_review.change(self.owner,body)
        self.owner.ready=True
        params=dict(id=self.cid,preset='custom')
        with self.assertRaisesRegex(ValueError,'selection changed'):
            self.owner.submit(params)
        params['reviewRevision']=decision['reviewRevision']
        self.add('gcp_list.txt',b'EPSG:32610\n0 0 0 30 30 frame1.jpg K\n')
        with self.assertRaisesRegex(ValueError,'omitted'):
            self.owner.submit(params|dict(controlSource='uploaded'))
        def result(path,body):
            if path=='projects/':return dict(id=1)
            if path.endswith('/tasks/'):return dict(id='task')
            if path.endswith('/commit/'):return dict(status=10)
            self.fail(path)
        sent=[]
        with patch.object(self.owner,'api',side_effect=result), patch.object(self.owner,'options',
                return_value=[dict(name='max-concurrency')]), patch.object(self.owner,'send_file',
                side_effect=lambda url,path:sent.append(path.name)):
            run=self.owner.submit(params|dict(controlSource='none'))['runs'][0]
        self.assertEqual(sent,['frame2.jpg','frame3.jpg'])
        restored=photo_review.change(self.owner,body|dict(action='include',reviewRevision=decision['reviewRevision']))
        self.assertEqual(restored['excludedPhotos'],[])
        record=self.owner.capture_path(self.cid)/'run-inputs'/run['id']/'submission.json'
        self.assertEqual(json.loads(record.read_text())['omittedPhotos'][0]['reason'],'Synthetic motion blur')
        self.assertEqual(restored['runs'][0]['omittedPhotos'],run['omittedPhotos'])
        self.assertEqual(len(restored['files']),4)
