"""Synthetic captures across storage folders. No external drives, live media or controller access."""
import io
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import storage
import test_server
from processing import Processing
from storage import FOLDER, MARKER


class StorageCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.drive = self.base/'drive'
        self.drive.mkdir()
        self.p = Processing(self.base/'data')

    def upload(self, cid, name='synthetic.jpg', data=b'synthetic bytes'):
        return self.p.upload(cid, name, 0, len(data), io.BytesIO(data), len(data))

    def check(self, cid, *files):
        return self.p.import_check(dict(id=cid, files=[dict(name=n, size=s) for n, s in files]))


class PlaceTests(StorageCase):
    def test_new_captures_use_the_added_folder_and_old_ones_stay(self):
        old = self.p.create(dict(name='Synthetic original'))
        self.upload(old['id'])
        places = self.p.storage.add(str(self.drive))
        self.assertEqual([p['active'] for p in places], [False, True])
        new = self.p.create(dict(name='Synthetic drive flight'))
        self.upload(new['id'])
        self.assertTrue((self.drive/FOLDER/new['id']/'media/synthetic.jpg').is_file())
        self.assertTrue((self.base/'data/processing/captures'/old['id']/'media/synthetic.jpg').is_file())
        self.assertEqual({c['id'] for c in self.p.captures()}, {old['id'], new['id']})
        # A fresh service reads the same settings.
        again = Processing(self.base/'data')
        self.assertEqual(again.read(new['id'])['name'], 'Synthetic drive flight')
        self.p.storage.choose('default')
        third = self.p.create(dict(name='Synthetic back home'))
        self.assertTrue((self.base/'data/processing/captures'/third['id']).is_dir())

    def test_disconnected_drive_never_falls_back(self):
        self.p.storage.add(str(self.drive))
        c = self.p.create(dict(name='Synthetic away'))
        away = self.base/'unplugged'
        self.drive.rename(away)
        self.assertEqual(self.p.storage.status()[1]['state'], 'missing')
        self.assertEqual(self.p.captures(), [])
        with self.assertRaisesRegex(ValueError, 'not on a connected drive'):
            self.p.read(c['id'])
        with self.assertRaisesRegex(ValueError, 'not connected'):
            self.p.create(dict(name='Synthetic must not move'))
        self.assertFalse(list((self.base/'data/processing').glob('captures/*')))
        # A different disk at the same path is not this library.
        (self.drive/FOLDER/c['id']).mkdir(parents=True)
        self.assertEqual(self.p.storage.status()[1]['state'], 'different')
        with self.assertRaisesRegex(ValueError, 'not on a connected drive'):
            self.p.read(c['id'])
        # The same library at a new path reconnects under one entry.
        places = self.p.storage.add(str(away))
        self.assertEqual([p['path'] for p in places[1:]], [str(away/FOLDER)])
        self.assertEqual(self.p.read(c['id'])['name'], 'Synthetic away')

    def test_forget_leaves_every_file(self):
        place = self.p.storage.add(str(self.drive))[1]
        c = self.p.create(dict(name='Synthetic kept'))
        self.upload(c['id'])
        before = sorted(str(f) for f in self.drive.rglob('*'))
        self.assertEqual([p['id'] for p in self.p.storage.forget(place['id'])], ['default'])
        self.assertEqual(sorted(str(f) for f in self.drive.rglob('*')), before)
        self.assertEqual([p['id'] for p in self.p.storage.status() if p['active']], ['default'])
        self.p.storage.add(str(self.drive/FOLDER))
        self.assertEqual(self.p.read(c['id'])['files'][0]['name'], 'synthetic.jpg')

    def test_unsafe_folders_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'full folder path'):
            self.p.storage.add('drone work')
        with self.assertRaisesRegex(ValueError, 'not available'):
            self.p.storage.add(str(self.base/'absent'))
        inside = self.base/'data/processing/captures/sub'
        inside.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            self.p.storage.add(str(inside))
        used = self.drive/FOLDER
        used.mkdir()
        (used/'someone-elses.txt').write_text('synthetic')
        with self.assertRaisesRegex(ValueError, 'already has files'):
            self.p.storage.add(str(self.drive))
        self.assertFalse((used/MARKER).exists())
        self.assertEqual(len(self.p.storage.status()), 1)

    def test_copied_capture_is_ambiguous(self):
        c = self.p.create(dict(name='Synthetic copied'))
        self.p.storage.add(str(self.drive))
        shutil.copytree(self.p.capture_path(c['id']), self.drive/FOLDER/c['id'])
        with self.assertRaisesRegex(ValueError, 'two storage folders'):
            self.p.read(c['id'])


class ImportTests(StorageCase):
    def setUp(self):
        super().setUp()
        self.cid = self.p.create(dict(name='Synthetic import'))['id']

    def test_selection_is_reviewed_without_writing(self):
        self.upload(self.cid, 'done.jpg', b'12345')
        record = (self.p.capture_path(self.cid)/'capture.json').read_bytes()
        result = self.check(self.cid, ('done.JPG', 5), ('new.jpg', 700), ('notes.docx', 9), ('flight.mp4', 300))
        self.assertEqual((result['accepted'], result['present'], result['unsupported']),
                         (['new.jpg', 'flight.mp4'], ['done.JPG'], ['notes.docx']))
        self.assertEqual((result['required'], result['problems'], result['short']), (1000, [], 0))
        bad = self.check(self.cid, ('done.jpg', 6), ('a.jpg', 1), ('A.jpg', 1), ('empty.jpg', 0), ('CON.jpg', 3))
        self.assertEqual([p['name'] for p in bad['problems']], ['done.jpg', 'A.jpg', 'empty.jpg', 'CON.jpg'])
        self.assertEqual((self.p.capture_path(self.cid)/'capture.json').read_bytes(), record)
        self.assertEqual(sorted(p.name for p in self.p.capture_path(self.cid).iterdir()), ['capture.json', 'media'])

    def test_shortfall_counts_the_whole_selection_and_reserve(self):
        gig = 1024**3
        with patch.object(storage.shutil, 'disk_usage', return_value=type('Usage', (), dict(free=5*gig))()):
            files = [(f'synthetic-{n}.jpg', gig) for n in range(4)]
            self.assertEqual(self.check(self.cid, *files)['short'], 0)
            self.assertEqual(self.check(self.cid, *files, ('one-more.jpg', 7))['short'], 7)

    def test_space_is_read_from_the_drive_that_holds_the_capture(self):
        self.p.storage.add(str(self.drive))
        away = self.p.create(dict(name='Synthetic on drive'))['id']
        gig = 1024**3
        usage = lambda path: type('Usage', (), dict(free=50*gig if Path(path).is_relative_to(self.drive) else 0))()
        with patch.object(storage.shutil, 'disk_usage', side_effect=usage):
            self.assertEqual(self.check(away, ('synthetic.jpg', gig))['short'], 0)
            self.assertEqual(self.check(self.cid, ('synthetic.jpg', gig))['short'], 2*gig)
            self.upload(away)
            with self.assertRaisesRegex(ValueError, '1 GB'):
                self.upload(self.cid)

    def test_practice_site_refuses_flight_media(self):
        cid = self.p.create(dict(name='Synthetic practice'), practice=True)['id']
        with self.assertRaisesRegex(ValueError, 'synthetic practice'):
            self.check(cid, ('synthetic.jpg', 4))


class EngineSpaceTests(StorageCase):
    def test_docker_folder_is_found_or_unknown(self):
        home = self.base/'home'
        self.assertIsNone(storage.engine_space('Windows', home, home/'local'))
        usual = home/'local/Docker/wsl'
        usual.mkdir(parents=True)
        self.assertEqual(storage.engine_folder('Windows', home, home/'local'), usual)
        settings = home/'AppData/Roaming/Docker'
        settings.mkdir(parents=True)
        (settings/'settings-store.json').write_text(json.dumps(dict(CustomWslDistroDir=str(self.drive))))
        self.assertEqual(storage.engine_folder('Windows', home, home/'local'), self.drive)
        mac = home/'Library/Containers/com.docker.docker/Data'
        mac.mkdir(parents=True)
        self.assertEqual(storage.engine_space('Darwin', home)['path'], str(mac))

    def test_low_engine_drive_needs_confirmation(self):
        gig = 1024**3
        self.assertEqual(storage.engine_warning(None, 900*gig), '')
        self.assertEqual(storage.engine_warning(dict(path='X', free=25*gig), 10*gig), '')
        self.assertIn('20.0 GB', storage.engine_warning(dict(path='X', free=25*gig-1), 10*gig))
        cid = self.p.create(dict(name='Synthetic low engine drive'))['id']
        self.upload(cid, 'a.jpg', b'one')
        self.upload(cid, 'b.jpg', b'two')
        self.p.ready = True
        body = dict(id=cid, preset='custom', controlSource='none', acceptReadWarnings=True)
        with patch.object(self.p, 'docker_space', return_value=dict(path='X', free=5*gig)), \
                patch.object(self.p, 'options', side_effect=ValueError('reached the engine')) as engine:
            for answer in ({}, dict(acceptLowSpace='yes')):
                with self.assertRaisesRegex(ValueError, 'confirm that you want to continue'):
                    self.p.submit(body | answer)
            engine.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'reached the engine'):
                self.p.submit(body | dict(acceptLowSpace=True))


class StorageApiTests(test_server.ApiTests):
    def test_storage_and_import_requests(self):
        headers = {'X-ODP-Token': self.service.token}
        def post(path, body):
            code, data = self.request('/api/processing/'+path, headers, body)
            return code, json.loads(data)
        self.assertEqual(self.request('/api/processing/storage', body=dict(op='add', path=self.temp.name))[0], 403)
        drive = Path(self.temp.name)/'other drive'
        drive.mkdir()
        code, places = post('storage', dict(op='add', path=str(drive)))
        self.assertEqual((code, places[1]['active']), (200, True))
        cid = post('create', dict(name='Synthetic via API'))[1]['id']
        self.assertEqual(post('import-check', dict(id=cid, files=[dict(name='a.jpg', size=3)]))[1]['accepted'], ['a.jpg'])
        library = json.loads(self.request('/api/processing/library', headers)[1])
        self.assertEqual(library['entries'][0]['folder'], str((drive/FOLDER).resolve()))
        self.assertEqual(post('storage', dict(op='browse'))[0], 400)
        self.assertEqual(post('storage', dict(op='erase'))[0], 400)

    def test_native_folder_window_answers_the_request(self):
        processing = self.service.processing
        result = {}
        worker = threading.Thread(target=lambda: result.update(processing.pick_folder(self.service.stop_event)))
        worker.start()
        for _ in range(100):
            if processing.browse:
                break
            threading.Event().wait(.01)
        with self.assertRaisesRegex(ValueError, 'already open'):
            processing.pick_folder(self.service.stop_event)
        processing.browse['path'] = 'E:/Synthetic'
        processing.browse['done'].set()
        worker.join(5)
        self.assertEqual(result, {'path': 'E:/Synthetic'})
        self.assertIsNone(processing.browse)


# Run only the new API cases here. test_server covers the shared ones.
for name in [n for n in dir(test_server.ApiTests) if n.startswith('test_')]:
    setattr(StorageApiTests, name, None)
del name

if __name__ == '__main__':
    unittest.main()
