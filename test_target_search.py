"""Synthetic images only. Candidate search is for navigation and cannot verify target identity."""
import base64
import io
import math

import numpy as np
from PIL import Image, ImageFilter

import target_search
import survey
from test_atlas import MapCase, tif


def patterns(width=32):
    frame=Image.new('L',(840,600),116)
    centers=[]
    for angle in (0,15,30,45,64,89):
        pos=(139+280*(len(centers)%3),145+300*(len(centers)//3))
        pattern=Image.new('L',(width,width),35)
        for corner in (0,width//2):
            pattern.paste(245,(corner,corner,corner+width//2,corner+width//2))
        patch=pattern.rotate(angle,expand=True,fillcolor=116,resample=Image.Resampling.BICUBIC)
        frame.paste(patch,(pos[0]-patch.width//2,pos[1]-patch.height//2))
        centers.append(pos)
    return frame.filter(ImageFilter.GaussianBlur(.65)),centers


def sector_disc(texture):
    """Synthetic colored circular sectors viewed obliquely, with vertical shading."""
    y, x = np.mgrid[-75:75, -75:75]+.5
    c, s = math.cos(math.radians(32)), math.sin(math.radians(32))
    u, v = x*c-y*s, (x*s+y*c)/.85
    paper = np.empty((*x.shape, 3), dtype='float32')
    paper[u*v > 0] = [229, 162, 213]
    paper[u*v <= 0] = [83, 64, 97]
    paper += texture*np.sin(x[:,:,None]*.62)
    paper[np.hypot(u,v) > 30] = 220
    return Image.fromarray(paper.clip(0, 255).astype('uint8'))


class SearchTests(MapCase):
    def add_image(self,frame,name='synthetic.png'):
        stream=io.BytesIO()
        frame.save(stream,format='PNG')
        data=stream.getvalue()
        self.processing.upload(self.cid,name,0,len(data),io.BytesIO(data),len(data))

    def search(self,**body):
        return target_search.search(self.processing,self.atlas,dict(id=self.cid,**body))

    def test_rotations_and_scale(self):
        for size in (14,24,32,60,130):
            with self.subTest(width=size):
                frame,centers=patterns(size)
                plan=target_search.layout(dict(targetPx=size),*frame.size)
                gray=np.asarray(frame.resize(plan[2],Image.Resampling.BOX))
                result=target_search.result(plan,gray,None,frame.crop)
                self.assertFalse(result['limited'])
                self.assertEqual(len(result['candidates']),6)
                for x,y in centers:
                    closest=min(math.dist((x,y),c['center']) for c in result['candidates'])
                    self.assertLess(closest,max(2,size*.16))

    def test_clean_sector_pairs_are_shown_first(self):
        frame = Image.new('RGB', (450, 150), (220, 220, 220))
        for i, texture in enumerate((22, 50, 0)):
            frame.paste(sector_disc(texture), (150*i, 0))
        self.add_image(frame)
        result = self.search(photo='synthetic.png', targetPx=60)
        self.assertEqual(result['clearerCount'], 1)
        self.assertEqual(len(result['candidates']), 2)
        # Clean crossing first, then the more textured one. A severely
        # mottled pattern should be left to visual search.
        for candidate, x in zip(result['candidates'], [375, 75]):
            self.assertLess(math.dist(candidate['center'], (x, 75)), 3)

    def test_bound_the_candidate_list(self):
        frame = Image.new('L', (1300, 1300), 116)
        board = patterns()[0].crop((90, 95, 190, 195))
        for k in range(30):
            frame.paste(board, (80 + 200*(k%6), 80 + 200*(k//6)))
        self.add_image(frame)
        result = self.search(photo='synthetic.png', targetPx=32)
        self.assertTrue(result['limited'])
        self.assertEqual(len(result['candidates']), target_search.MAX_HITS)
        self.assertEqual(result['clearerCount'], target_search.MAX_HITS)

    def test_inspect_without_relaxing_odm_name_or_orientation_checks(self):
        name = 'synthetic photo.png'
        self.add_image(patterns()[0],name)
        photo = self.processing.read(self.cid)['files'][0]
        self.assertEqual(self.search(photo=name,targetPx=32)['clearerCount'],6)
        with self.assertRaisesRegex(ValueError,'whitespace'):
            survey.usable_photo(photo)
        with self.assertRaisesRegex(ValueError,'orientation'):
            survey.usable_photo({**photo, 'orientation':6}, for_odm=False)

    def test_search_never_reads_reference_and_cannot_edit_a_pick(self):
        frame,centers=patterns()
        self.add_image(frame)
        p=self.upload(tif(np.array(frame),nodata=None))
        doc=self.op('read')
        before=self.processing.read(self.cid)
        self.assertIsNone(doc['register'])
        for source in (dict(photo='synthetic.png'),dict(product=p['id'],revision=doc['revision'])):
            result=self.search(**source,targetPx=32,window=[290,300,530,580])
            self.assertEqual(len(result['candidates']),1)
            chip=result['candidates'][0]
            self.assertEqual(set(chip),{'center','jpeg'})
            self.assertLess(math.dist(chip['center'],centers[4]),5)
            with Image.open(io.BytesIO(base64.b64decode(chip['jpeg']))) as im:
                self.assertLessEqual(max(im.size),128)
                self.assertEqual(im.format,'JPEG')
        self.assertEqual(doc,self.op('read'))
        self.assertEqual(before,self.processing.read(self.cid))
        with self.assertRaises(ValueError):
            self.search(product=p['id'],targetPx=32,revision='stale')
        (self.processing.capture_path(self.cid)/'media'/'synthetic.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'original photo changed'):
            self.search(photo='synthetic.png',targetPx=32)

    def test_empty_and_nodata(self):
        frame,_=patterns()
        a=np.asarray(frame).astype('float32')
        a[a<65]=-9999
        p=self.upload(tif(a))
        self.assertFalse(self.search(product=p['id'],targetPx=32)['candidates'])
        image=Image.new('L',(400,400),140)
        image.paste(245,(60,60,180,180))
        image.paste(5,(260,80,280,340))
        self.add_image(image)
        self.assertFalse(self.search(photo='synthetic.png',targetPx=20)['candidates'])

    def test_limits_and_single_search(self):
        for width in (9,501,0,'',float('nan'),True):
            with self.assertRaises(ValueError):
                target_search.layout(dict(targetPx=width),500,500)
        with self.assertRaisesRegex(ValueError,'smaller area'):
            target_search.layout(dict(targetPx=12),12000,15000)
        with self.assertRaisesRegex(ValueError,'window'):
            target_search.layout(dict(targetPx=24,window=[0,-1,10,10]),50,50)
        with self.assertRaisesRegex(ValueError,'one photo'):
            self.search(photo='synthetic.png',product='synthetic',targetPx=50)
        with target_search.BUSY:
            with self.assertRaisesRegex(ValueError,'already running'):
                self.search(photo='synthetic.png',targetPx=50)
        dsm=self.upload(kind='dsm')
        with self.assertRaisesRegex(ValueError,'orthomosaic'):
            self.search(product=dsm['id'],targetPx=25)
