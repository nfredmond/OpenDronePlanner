"""Synthetic US equivalents. Metric evidence, pricing and coordinates remain unchanged."""
import csv
import io
import json
import zipfile

import quantities
from test_atlas import MapCase


class UnitTests(MapCase):
    def test_international_foot_and_short_ton(self):
        us=quantities.equivalents(dict(lengthM=.3048,areaM2=4046.8564224,aboveM3=.764554857984,
                                       elevationM=None,netM3=-.764554857984,aboveMassTonnes=.90718474,
                                       usdPerM3=50,densityKgM3=1186.5528425599))
        for k in ('lengthFt','areaAcres','aboveYd3','aboveShortTons','densityShortTonsPerYd3'):
            self.assertAlmostEqual(us[k],1,places=8)
        self.assertEqual(us['areaFt2'],43560)
        self.assertAlmostEqual(us['netYd3'],-1)
        self.assertAlmostEqual(us['usdPerYd3'],38.2277428992)
        self.assertIsNone(us['elevationFt'])
        self.assertNotIn('tapeFt',us)

    def test_unit_options_bound_to_review_and_cost_invariant(self):
        p=self.upload()
        surface=self.upload(kind='dsm')
        row=self.measure(p,'volume',surface=surface['id'],baseMode='constant',baseM=59,biasM=.015,
                         cost=125,density=1800)
        state=self.op('read')
        self.assertEqual(state['quantities']['fields']['lengthFt'][1],.3048)
        source=dict(product=p['id'],measurements=[row['id']],revision=state['revision'],
                    includeViewer=True,brief=dict(title='Synthetic material',limitations='For training only.'))
        plain=self.op('contents',**source)
        self.assertNotIn(b'US equivalents',self.report(**source))
        form=source|dict(includeUS=True)
        with self.assertRaisesRegex(ValueError,'contents changed'):
            self.op('client',**form,review=plain['review'])
        delivery=self.op('client',**form,review=self.op('contents',**form)['review'])
        with zipfile.ZipFile(self.atlas.handoff(self.cid,delivery['id'])) as archive:
            report=json.loads(archive.read('map-record.json'))
            exported=report['measurements'][0]
            self.assertEqual(exported['coordinates'],row['coordinates'])
            self.assertEqual(exported['result']['aboveM3'],100)
            us=exported['us']
            self.assertAlmostEqual(us['aboveYd3'],130.7950619314)
            self.assertAlmostEqual(us['baseFt'],59/.3048)
            self.assertAlmostEqual(us['usdPerYd3']*us['aboveYd3'],12500.)
            self.assertAlmostEqual(us['densityShortTonsPerYd3']*us['aboveYd3'],us['aboveShortTons'])
            self.assertAlmostEqual(us['aboveShortTons']*.90718474,180)
            self.assertNotIn('eastingFt',us)
            table=list(csv.DictReader(io.StringIO(archive.read('measurements.csv').decode('utf-8-sig'))))
            self.assertEqual(float(table[0]['netYd3']),us['netYd3'])
            for name in ('report.html','interactive-map.html'):
                contents=archive.read(name).decode()
                self.assertIn('130.80 yd³',contents)
                self.assertIn('international foot',contents)
        self.assertEqual(state['measurements'],self.op('read')['measurements'])
