"""Synthetic image targets and control records only. No survey accuracy claim."""
import csv
import hashlib
import io
import json
import math
import zipfile

import numpy as np
from PIL import Image, ImageFilter

import checkerboard
import map_report
import ring_target
import target_search
from test_atlas import MapCase, tif
from test_checkerboard import checker
from test_client_export import BRIEF


CENTER = (80.27, 76.81)


def annulus(diameter=32, center=CENTER, offset=0, arc=False, brightness=229):
    """Cover fractional pixels at the inner and outer edges, then soften the image."""
    y, x = np.indices((162, 162), dtype=float)
    x -= center[0]
    y -= center[1]
    radius = diameter/2
    ink = np.clip(radius+.5-np.hypot(x, y), 0, 1)
    ink *= np.clip(np.hypot(x-offset, y)-radius*.33+.5, 0, 1)
    if arc:
        ink[(x > 0) & (y > 0)] = 0
    data = 50 + ink*(brightness-50)
    return Image.fromarray(data.round().astype('uint8')).filter(ImageFilter.GaussianBlur(.55))


class RingTests(MapCase):
    def add_photo(self, frame):
        stream = io.BytesIO()
        frame.save(stream, format='PNG')
        data = stream.getvalue()
        self.processing.upload(self.cid, 'synthetic.png', 0, len(data), io.BytesIO(data), len(data))
        return data

    def search(self, **params):
        return target_search.search(self.processing, self.atlas,
                                    dict(id=self.cid, pattern='ring', targetPx=32) | params)

    def test_subpixel_centers_and_six_pixel_bound(self):
        for diameter in (10, 12, 16, 24, 32, 44, 60, 74, 90):
            for center in (CENTER, (78.53, 80.36), (81., 74.)):
                with self.subTest(diameter=diameter, center=center):
                    tile = np.array(annulus(diameter, center))
                    pick = ring_target.refine(tile, center[0]+3, center[1]-2)
                    self.assertLess(math.dist(pick, center), .1)
        tile = np.array(annulus())
        self.assertIsNone(ring_target.search(tile, CENTER[0]+6.3, CENTER[1]))
        self.assertIsNone(ring_target.search(tile, 0, 0))
        self.assertIsNone(ring_target.search(tile[:10], 3, 3))

    def test_reject_offsets_arcs_edges_low_contrast_and_missing_cells(self):
        y, x = np.indices((162, 162))
        disk = np.hypot(x-80, y-77) < 12
        invalid = np.array(annulus(), dtype=float)
        invalid[76, 83] = np.nan
        for tile in (np.asarray(annulus(offset=3)), np.asarray(annulus(arc=True)),
                     np.asarray(annulus(brightness=75)), invalid,
                     255*disk, 255*(~disk), 255*(x > 80), np.ones_like(x)):
            self.assertIsNone(ring_target.search(tile, 80, 77))
        self.assertIsNone(ring_target.search(np.array(checker(37)), 26, 26))
        grid = np.array(annulus(), dtype='float32')
        grid[75:80, 78:83] = -9999
        p = self.upload(tif(grid))
        with self.assertRaisesRegex(ValueError, 'missing cells'):
            self.op('refine', product=p['id'], pixel=[81, 77], pattern='ring')
        self.assertFalse(self.search(product=p['id'])['candidates'])

    def test_large_eccentric_target_does_not_move_a_correct_mark(self):
        frame = annulus(90, offset=3)
        self.add_photo(frame)
        p = self.upload(tif(np.asarray(frame), nodata=None))
        with self.assertRaisesRegex(ValueError, 'No clear bright ring'):
            self.processing.field.command('refine', dict(id=self.cid, photo='synthetic.png',
                                          pixel=list(CENTER), pattern='ring'))
        with self.assertRaisesRegex(ValueError, 'No clear bright ring'):
            self.op('refine', product=p['id'], pixel=[v+.5 for v in CENTER], pattern='ring')

    def test_color_contrast_agrees_between_map_photo_and_search(self):
        ink = (np.asarray(annulus(), dtype=float)-50)/179
        background, rim = np.array([40, 40, 200]), np.array([60, 255, 0])
        rgb = (background + ink[:, :, None]*(rim-background)).round().astype('uint8')
        self.add_photo(Image.fromarray(rgb))
        p = self.upload(tif(rgb.transpose(2, 0, 1), nodata=None))
        for src in (dict(photo='synthetic.png'), dict(product=p['id'])):
            self.assertEqual(self.search(**src)['clearerCount'], 1)
        photo = self.processing.field.command('refine', dict(id=self.cid, photo='synthetic.png',
                                               pixel=[82, 75], pattern='ring'))
        ortho = self.op('refine', product=p['id'], pixel=[82.5, 75.5], pattern='ring')
        self.assertLess(math.dist(photo['pixel'], CENTER), .1)
        for a, b in zip(photo['pixel'], ortho['pixel']):
            self.assertAlmostEqual(a+.5, b)

    def test_search_only_navigates_and_refinement_respects_pixel_conventions(self):
        frame = annulus()
        data = self.add_photo(frame)
        p = self.upload(tif(np.array(frame), nodata=None))
        doc = self.op('read')
        before = self.processing.read(self.cid)
        self.assertIsNone(doc['register'])
        expected = [x+.5 for x in CENTER]
        src = dict(photo='synthetic.png')
        layer = dict(product=p['id'], revision=doc['revision'])
        for source in (src, layer):
            result = self.search(**source, window=[14, 10, 140, 150])
            self.assertEqual(len(result['candidates']), 1)
            self.assertEqual(result['clearerCount'], 1)
            chip = result['candidates'][0]
            self.assertEqual(set(chip), {'center', 'jpeg'})
            self.assertLess(math.dist(chip['center'], expected), .2)
            for bad in (None, False, 'unknown', ['ring']):
                with self.assertRaisesRegex(ValueError, 'pattern|bright ring'):
                    self.search(**source, pattern=bad)
        field = self.processing.field.command
        body = dict(id=self.cid, **src, pixel=[82, 75], pattern='ring')
        photo = field('refine', body)
        ortho = self.op('refine', **layer, pixel=[82.5, 75.5], pattern='ring')
        self.assertLess(math.dist(photo['pixel'], CENTER), .1)
        self.assertLess(math.dist(ortho['pixel'], expected), .1)
        self.assertAlmostEqual(photo['shiftPx'], ortho['shiftPx'])
        for a, b in zip(photo['pixel'], ortho['pixel']):
            self.assertAlmostEqual(a+.5, b)
        with self.assertRaisesRegex(ValueError, 'bright ring'):
            field('refine', body | dict(pattern='unrecognized'))
        with self.assertRaisesRegex(ValueError, 'bright ring'):
            self.op('refine', **layer, pixel=[82.5, 75.5], pattern='unrecognized')
        with self.assertRaises(ValueError):
            self.op('refine', product=p['id'], revision='stale', pixel=[82, 75], pattern='ring')
        self.assertEqual(self.op('read'), doc)
        self.assertEqual(self.processing.read(self.cid), before)
        path = self.processing.capture_path(self.cid)/'media'/'synthetic.png'
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(hashlib.sha256(self.atlas.path(self.cid, p).read_bytes()).hexdigest(), p['sha256'])
        path.write_bytes(b'Synthetic changed image')
        with self.assertRaisesRegex(ValueError, 'changed'):
            field('refine', body)
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.search(**src)

    def test_result_limit_and_search_sizes(self):
        frame = Image.new('L', (1100, 950), 50)
        for i in range(30):
            frame.paste(annulus(), (10+180*(i%6), 10+180*(i//6)))
        self.add_photo(frame)
        result = self.search(photo='synthetic.png')
        self.assertTrue(result['limited'])
        self.assertEqual(result['clearerCount'], target_search.MAX_HITS)
        for diameter in (10, 18, 32, 60, 90):
            with self.subTest(diameter=diameter):
                tile = annulus(diameter)
                plan = target_search.layout(dict(targetPx=diameter), *tile.size)
                gray = np.asarray(tile.resize(plan[2], Image.Resampling.BOX))
                result = target_search.result(plan, gray, None, tile.crop, True)
                self.assertEqual(len(result['candidates']), 1)
                self.assertLess(math.dist(result['candidates'][0]['center'], [x+.5 for x in CENTER]), .2)
        for diameter in (132, 250, 500):
            with self.subTest(diameter=diameter):
                wide = annulus(50).resize((diameter*3, diameter*3), Image.Resampling.BILINEAR)
                plan = target_search.layout(dict(targetPx=diameter), *wide.size)
                gray = np.asarray(wide.resize(plan[2], Image.Resampling.BOX))
                result = target_search.result(plan, gray, None, wide.crop, True)
                self.assertEqual(len(result['candidates']), 1)
                expected = [(v+.5)*wide.width/162 for v in CENTER]
                self.assertLess(math.dist(result['candidates'][0]['center'], expected), diameter*.01)

    def test_mark_restore_and_handoff_preserve_provenance(self):
        self.add_photo(annulus())
        book = self.controls()
        field = self.processing.field.command
        body = dict(id=self.cid, point='A', photo='synthetic.png', revision=book['revision'],
                    x=CENTER[0], y=CENTER[1], initialPixel=[82, 75], pattern='ring')
        with self.assertRaisesRegex(ValueError, 'withheld'):
            field('mark', body | dict(point='K'))
        with self.assertRaisesRegex(ValueError, 'far'):
            field('mark', body | dict(initialPixel=[12, 10]))
        with self.assertRaisesRegex(ValueError, 'bright ring'):
            field('mark', body | dict(pattern='other'))
        with self.assertRaisesRegex(ValueError, 'Initial mark'):
            field('mark', body | dict(x=161, y=75, initialPixel=[163, 75]))
        saved = field('mark', body)['book']
        record = field('read', dict(id=self.cid))['book']
        self.assertEqual(saved, record)
        mark = record['marks'][0]
        self.assertEqual(mark['pickMethod'], 'ring-assisted')
        self.assertEqual(mark['initialPixel'], [82, 75])
        self.assertAlmostEqual(mark['shiftPx'], math.dist(CENTER, [82, 75]))
        manual = field('mark', body | dict(x=82, y=75, initialPixel=None, revision=saved['revision']))
        restored = manual['book']['marks'][0]
        self.assertEqual(restored['pickMethod'], 'manual')
        self.assertNotIn('shiftPx', restored)
        self.assertNotIn('initialPixel', restored)
        self.assertEqual(checkerboard.method(dict(initialPixel=[82, 75]), CENTER)['pickMethod'],
                         'checkerboard-assisted')
        p = self.upload()
        with self.assertRaisesRegex(ValueError, 'Initial mark'):
            self.check(p, picks=[dict(id='K', pixel=[48, 40], initialPixel=[51, 41], pattern='ring'),
                                 dict(id='K2', reason='Synthetic cover')])
        picks = [dict(id='K', initialPixel=[32, 42], pixel=[30, 40], pattern='ring'),
                 dict(id='K2', initialPixel=[19, 20], pixel=[18, 20])]
        obs = self.check(p, picks=picks)
        self.assertEqual([r['pickMethod'] for r in obs['rows']], ['ring-assisted', 'checkerboard-assisted'])
        self.assertEqual(obs['rows'][0]['initialPixel'], [32, 42])
        body = dict(product=p['id'], measurements=[], checks=obs['id'], brief=BRIEF,
                    revision=self.op('read')['revision'])
        files = self.op('client', review=self.op('contents', **body)['review'], **body)
        with zipfile.ZipFile(self.atlas.handoff(self.cid, files['id'])) as z:
            html = z.read('report.html').decode()
            self.assertIn('The operator reported using local ring refinement for 1 horizontal pick.', html)
            self.assertIn('local ring refinement', html)
            self.assertIn('local checkerboard refinement', html)
            rows = list(csv.DictReader(io.StringIO(z.read('checkpoints.csv').decode('utf-8-sig'))))
            public = json.loads(z.read('map-record.json'))['checks']['rows']
            for entries in (rows, public):
                self.assertEqual(entries[0]['pickMethod'], 'ring-assisted')
                self.assertAlmostEqual(float(entries[0]['shiftPx']), math.sqrt(8), places=5)
                self.assertEqual(entries[1]['pickMethod'], 'checkerboard-assisted')
                self.assertNotIn('initialPixel', entries[0])

    def test_report_does_not_print_negative_zero(self):
        self.assertEqual(map_report.n(-.00001, 3), '0.000')
        self.assertEqual(map_report.n(-.0008, 3), '-0.001')
        self.assertEqual(map_report.n(None, 3), 'Unknown')
