"""Synthetic target print tests. Never use fixture coordinates on hardware."""
import json
import re
import unittest

import acquisition
import survey
import target_print as kit
import test_server


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.body = dict(widthCm=50, marks=['SYN-01'], paper='letter')

    def test_physical_layout_xref_and_ink_saver(self):
        for paper, width, height, count in [
            ('letter', 215.9, 279.4, 9),
            ('a4', 210, 297, 9),
            ('shop', 536, 536, 1),
        ]:
            sheet = kit.layout(dict(self.body, paper=paper))
            self.assertEqual((sheet['board'], sheet['side'], sheet['pages']), (536, 500, count))
            data = kit.render(sheet)
            self.assertTrue(data.startswith(b'%PDF-1.4'))
            self.assertEqual(data.count(b'/Type /Page '), count)
            self.assertEqual(data.count(b'250 250 re f'), count * 2)
            self.assertEqual(data.count(b'(100 mm)'), count)
            self.assertNotIn(b'FILL BLACK', data)
            for w, h in re.findall(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]', data):
                self.assertAlmostEqual(float(w)*25.4/72, width, places=6)
                self.assertAlmostEqual(float(h)*25.4/72, height, places=6)
            start = int(data.split(b'startxref\n')[1].splitlines()[0])
            cross = data[start:].splitlines()
            self.assertEqual(cross[0], b'xref')
            objects = int(cross[1].split()[1])
            self.assertEqual(objects, 4 + count * 2)
            for i in range(1, objects):
                offset = int(cross[2+i].split()[0])
                self.assertTrue(data[offset:].startswith(f'{i} 0 obj\n'.encode()))
        outline = kit.render(kit.layout(dict(self.body, outline=True, paper='shop', widthCm=10)))
        self.assertEqual(outline.count(b'FILL BLACK'), 2)
        self.assertIn(b'(50 mm)', outline)
        self.assertNotIn(b're f', outline)

    def test_limits_unique_ids_and_old_missions(self):
        for extra in [dict(marks=[]), dict(marks=['S1','s1']),dict(marks=['CHK-a']),
                      dict(marks=['A) Tj']),dict(marks=['_'*25]),dict(marks=[None]),
                      dict(marks=['valid']*101),dict(widthCm=False),dict(widthCm='NaN'),
                      dict(widthCm=9),dict(widthCm=401),dict(paper=['letter']),dict(paper='legal')]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                kit.layout(self.body | extra)
        plan = kit.layout(dict(self.body, widthCm=400))
        self.assertGreater(plan['pages'], 250)
        with self.assertRaisesRegex(ValueError, 'fewer'):
            kit.render(plan)
        first = dict(lon=-121,lat=39,role='control')
        other = dict(lon=-121,lat=39.01,role='check')
        acquisition.validate_targets([first, other])
        with self.assertRaisesRegex(ValueError, 'distinct'):
            acquisition.validate_targets([first, other | dict(id='g01')])

    def test_blank_register_has_no_observed_position(self):
        csv = ('\ufeffid,easting,northing,elevation,role,method,solution,horizontal,vertical,'
               'pole,occupation,correction,description\r\nSYN-01,,,,check,,,,,,,,\r\n')
        inputs = dict(csv=csv, frame=dict(epsg=32610, unit='m', zUnit='m'), method='example')
        self.assertEqual(survey.columns(csv)['mapping']['vertSigma'], 'vertical')
        with self.assertRaisesRegex(ValueError, 'SYN-01 x'):
            survey.import_book(inputs, [])
        inputs['csv'] = csv.replace('SYN-01,,,,', 'SYN-01,675000,4300000,,')
        book = survey.import_book(inputs, [])
        self.assertEqual(book['points'][0]['role'], 'check')
        self.assertIsNone(book['points'][0]['z'])

    def test_authenticated_layout_and_binary_download(self):
        # Share the offline loopback fixture without re-running its other cases.
        t = test_server.ApiTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        path = '/api/field-target'
        headers = {'X-ODP-Token': t.service.token}
        self.assertEqual(t.request(path, {}, self.body)[0], 403)
        code, content = t.request(path, headers, self.body)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(content)['pages'], 9)
        form = self.body | dict(print=True, latitude=39.055293, longitude=-121.572532)
        code, pdf = t.request(path, headers, form)
        self.assertEqual(code, 200)
        self.assertEqual(pdf, kit.render(kit.layout(self.body)))
        self.assertNotIn(b'39.055293', pdf)
        self.assertNotIn(b'-121.572532', pdf)
        self.assertEqual(t.request(path, headers, form | dict(widthCm=400))[0], 400)
        self.assertEqual(t.request(path, headers, form | dict(marks=['bad\nmark']))[0], 400)
