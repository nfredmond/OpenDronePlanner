"""Synthetic client viewer tests. No field evidence or external network."""
import base64
import hashlib
import html
import io
import json
import re
import zipfile

import numpy as np
from PIL import Image
from rasterio.transform import from_origin
from test_atlas import MapCase,tif


class ViewerTests(MapCase):
    def setUp(self):
        super().setUp()
        self.controls()
        self.map=self.upload(name='Synthetic primary')
        self.first=self.upload(tif(np.full((80,80),40,dtype='float32'),transform=from_origin(599990,4300060,1,1)),
                               name='Synthetic original',date='2026-01-01')
        self.unrelated=self.upload(name='PRIVATE UNSELECTED MAP')
        self.line=self.measure(self.map,'line',[[2,3],[20,3]])
        self.measure(self.map,description='PRIVATE OBSERVATION')
        self.checks=self.check(self.map)
        self.body=dict(product=self.map['id'],revision=self.op('read')['revision'],checks=self.checks['id'],
                       measurements=[self.line['id']],includeViewer=True,
                       brief=dict(title='Synthetic <sample>',client='Synthetic owner',limitations='Demonstration only.',
                                  findings='</script><script>bad()</script><img src="https://example.invalid">'))

    def submit(self,**changes):
        body=self.body|changes
        preview=self.op('contents',**body)
        return body|dict(review=preview['review'])

    def test_edited_or_missing_review_blocks_all_formats(self):
        form=self.submit(comparison=self.first['id'],comparisonReviewed=True)
        for action in ('report','viewer','client'):
            for edit in (dict(brief=form['brief']|dict(client='Another company')),
                         dict(comparison=''),dict(measurements=[]),dict(review=None)):
                with self.subTest(action=action,field=list(edit)),self.assertRaisesRegex(ValueError,'contents changed'):
                    self.op(action,**(form|edit))
        self.assertFalse(self.processing.delivery_lock.locked())
        self.assertFalse((self.atlas.folder(self.cid)/'handoffs').exists())

    def test_viewer_is_optional_and_uses_only_selected_content(self):
        form=self.submit()
        output=self.op('viewer',**form).decode()
        self.assertNotIn('PRIVATE',output)
        self.assertNotIn('Synthetic original',output)
        self.assertNotIn('Synthetic receiver',output)
        self.assertNotIn('<script>bad()',output)
        self.assertNotIn('<img src="https:',output)
        self.assertIn('&lt;sample&gt;',output)
        scripts=re.findall('<script>(.*?)</script>',output,re.S)
        self.assertEqual(len(scripts),1)
        signature=base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+signature+"'",output)
        self.assertIn("default-src 'none'",output)
        model=json.loads(html.unescape(re.search(r'<div hidden id="record">(.+?)</div>',output).group(1)))
        self.assertEqual([v['key'] for v in model['features']],['1','C1'])
        self.assertEqual(model['features'][0]['points'],[[2,3],[20,3]])
        self.assertIn('Obscured',output)
        self.assertNotIn('comparison',model)
        with self.assertRaisesRegex(ValueError,'Select the interactive'):
            self.op('viewer',**self.submit(includeViewer=False))
        self.assertNotIn('interactive-map.html',self.op('contents',**(self.body|dict(includeViewer=False)))['files'])

    def test_reviewed_comparison_is_clipped_and_digest_bound(self):
        extra=dict(comparison=self.first['id'],comparisonReviewed=True)
        with self.assertRaisesRegex(ValueError,'earlier image'):
            self.submit(comparison=self.first['id'])
        with self.assertRaisesRegex(ValueError,'interactive'):
            self.submit(includeViewer=False,**extra)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.op('client',**(self.submit()|extra))
        form=self.submit(**extra)
        out=self.op('client',**form)
        with zipfile.ZipFile(self.atlas.handoff(self.cid,out['id'])) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(out['files'],archive.namelist())
            text=archive.read('interactive-map.html')
            self.assertIn(hashlib.sha256(text).hexdigest().encode(),archive.read('SHA256SUMS.txt'))
            self.assertIn(b'2026-01-01',text)
            self.assertIn(b'2026-12-01',text)
            self.assertNotIn(b'PRIVATE',text)
            self.assertNotIn('source-map.tif',archive.namelist())
            self.assertNotIn(b'<script>',archive.read('report.html'))
            png=re.search(b'id="earlier" alt="" src="data:image/png;base64,([^"]+)"',text).group(1)
            image=Image.open(io.BytesIO(base64.b64decode(png)))
            self.assertEqual(image.size,(50,50))
            self.assertEqual(image.info,{})
        prior=self.atlas.path(self.cid,self.first)
        prior.write_bytes(b'incomplete')
        with self.assertRaisesRegex(ValueError,'missing or has changed'):
            self.op('viewer',**form)

    def test_reject_wrong_layer_or_epoch(self):
        bad=[
            self.upload(kind='dsm',date='2025-01-01'),
            self.upload(tif(np.zeros((50,50),dtype='float32')),date='2026-12-02'),
            self.upload(tif(transform=from_origin(700000,4300050,1,1)),date='2026-01-01'),
            self.upload(tif(np.zeros((50,50),dtype='float32')),frame=self.map['frame']|dict(epoch=2010),date='2026-01-01'),
            self.upload(date='2026-01-01'),
        ]
        self.body['revision']=self.op('read')['revision']
        for layer in bad:
            with self.subTest(name=layer['id']),self.assertRaises(ValueError):
                self.submit(comparison=layer['id'],comparisonReviewed=True)
