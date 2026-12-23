"""Synthetic capture libraries. No controller access, live media or external requests."""
from unittest.mock import patch
import json
import unittest

from test_atlas import MapCase
import test_server


class IndexTests(MapCase):
    def index(self):
        return self.atlas.index.library(self.atlas)

    def test_metadata_only_for_many_photos_and_client_changes(self):
        c = self.processing.read(self.cid)
        c.update(name='Synthetic visit', client='Client A', operator='Crew 1', notes='private-field-note')
        c['mission'].update(name='Synthetic flight', points=[{'lon':-.5,'alt':14}]*900)
        c['files'] = [dict(kind='photo', name=f'private-{n}.jpg', sha256='f'*64,
                           gps=[-121,39], captured='2026:05:02 01:02:03') for n in range(2000)]
        c['files'][0]['captured']='not a date'
        c['files'][-1]['captured']='2026:05:01 23:59:59'
        c['runs']=[dict(id='f'*32, status='Completed', progress=1, options={'private':'testing'},
                        inputs=c['files'],assets=['shots.geojson','orthophoto.tif','dsm.tif'])]
        self.processing.write(c)
        index = self.index()
        row = index['entries'][0]
        self.assertEqual((row['fileCount'],row['photoCount']),(2000,2000))
        self.assertEqual(row['cameraDates'], ['2026-05-01','2026-05-02'])
        self.assertEqual(row['runs'][0]['assets'],['orthophoto.tif','dsm.tif'])
        self.assertEqual(row['missionName'],'Synthetic flight')
        text=json.dumps(index)
        for field in ('private','PRIVATE KMZ','gps','sha256','points','inputs','options','photo.jpg','shots.geojson'):
            self.assertNotIn(field, text)
        self.assertLess(len(text),1000)
        row['runs'].clear()
        with patch.object(self.processing,'read',side_effect=AssertionError('Unexpected full read')):
            self.assertEqual(len(self.index()['entries'][0]['runs']),1)
        self.processing.notes({'id':self.cid,'name':'Synthetic moved','client':'Client B'})
        self.assertEqual(self.index()['entries'][0]['client'],'Client B')

    def test_maps_and_damaged_records_stay_separate(self):
        self.assertEqual(self.index()['entries'][0]['mapCount'],0)
        p=self.upload()
        self.measure(p)
        row=self.index()['entries'][0]
        self.assertEqual((row['mapCount'],row['observationCount'],row['mapDates']),(1,1,['2026-12-01']))
        self.assertNotIn('Synthetic observation',json.dumps(row))
        path=self.atlas.folder(self.cid)/'catalog.json'
        original=path.read_bytes()
        path.write_bytes(b'incomplete synthetic catalog')
        self.assertIsNone(self.index()['entries'][0]['mapCount'])
        path.write_bytes(original)
        self.assertEqual(self.index()['entries'][0]['mapCount'],1)
        other=self.processing.create(dict(name='Other synthetic client'))
        other_path=self.processing.capture_path(other['id'])/'capture.json'
        other_path.write_text('{')
        self.assertEqual(self.index()['unavailable'],1)
        other_path.write_text(json.dumps({**other,'id':self.cid}))
        with self.assertRaisesRegex(ValueError,'identity mismatch'):
            self.processing.read(other['id'])
        self.assertEqual([c['id'] for c in self.index()['entries']],[self.cid])
        self.assertEqual(self.index()['unavailable'],1)
        self.processing.write(other)
        self.assertEqual(len(self.index()['entries']),2)
        self.assertEqual(self.index()['unavailable'],0)

    def test_project_maps_cannot_be_added_to_synthetic_practice(self):
        import io
        practice=self.processing.create({'name':'Synthetic site'},practice=True)
        with self.assertRaisesRegex(ValueError,'synthetic practice'):
            self.processing.upload(practice['id'],'synthetic.jpg',0,1,io.BytesIO(b'x'),1)
        self.assertFalse(self.processing.read(practice['id'])['files'])
        self.upload()
        doc=self.atlas.read(self.cid)
        doc['products'][0]['source']['type']='example'
        self.atlas.save(doc)
        self.assertTrue(all(row['practice'] for row in self.index()['entries']))
        with self.assertRaisesRegex(ValueError,'practice'):
            self.upload()
        with self.assertRaisesRegex(ValueError,'practice'):
            self.op('cache',run='a'*32,asset='orthophoto.tif')
        self.assertEqual(sum(row['mapCount'] for row in self.index()['entries']),1)


class IndexApi(unittest.TestCase):
    setUp=test_server.ApiTests.setUp
    request=test_server.ApiTests.request

    def test_individual_record_and_minimal_listing(self):
        for name in ('library','capture?id=none'):
            self.assertEqual(self.request('/api/processing/'+name)[0],403)
        headers={'X-ODP-Token':self.service.token}
        for label in ('Synthetic A','Synthetic B'):
            c=self.service.processing.create(dict(name=label,mission={'sourceOriginal':'private kmz'}))
            self.service.processing.notes({'id':c['id'],'notes':label+' private notes'})
        status, data=self.request('/api/processing/library',headers)
        self.assertEqual(status,200)
        self.assertEqual(len(json.loads(data)['entries']),2)
        self.assertNotIn(b'private',data)
        status, data=self.request('/api/processing/capture?id='+c['id'],headers)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)['notes'],'Synthetic B private notes')
        self.assertNotIn(b'Synthetic A',data)
        self.assertEqual(self.request('/api/processing/capture?id=invalid',headers)[0],400)


if __name__=='__main__':
    unittest.main()
