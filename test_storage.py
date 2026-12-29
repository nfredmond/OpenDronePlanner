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
from processing import EngineError, Processing
from storage import BIN, FOLDER, MARKER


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


    def test_late_save_cannot_leave_a_partial_record(self):
        place = self.p.storage.add(str(self.drive))[1]
        c = self.p.create(dict(name='Synthetic in flight'))
        held = self.p.read(c['id'])
        self.p.storage.forget(place['id'])
        with self.assertRaisesRegex(ValueError, 'not in a listed storage folder'):
            self.p.write(held)
        self.assertFalse((self.base/'data/processing/captures'/c['id']).exists())
        self.p.busy.set()
        self.p.storage.add(str(self.drive))
        with self.assertRaisesRegex(ValueError, 'Wait for the current'):
            self.p.storage_command(dict(op='forget', place=place['id']))
        self.assertEqual(self.p.read(c['id'])['name'], 'Synthetic in flight')

    def test_copied_library_cannot_replace_a_connected_one(self):
        self.p.storage.add(str(self.drive))
        c = self.p.create(dict(name='Synthetic live'))
        backup = self.base/'backup'
        shutil.copytree(self.drive/FOLDER, backup/FOLDER)
        with self.assertRaisesRegex(ValueError, 'is a copy of'):
            self.p.storage.add(str(backup))
        self.assertEqual(self.p.capture_path(c['id']), self.drive/FOLDER/c['id'])
        # Adding the connected folder again is harmless.
        self.assertEqual(len(self.p.storage.add(str(self.drive))), 2)

    def test_library_flags_a_duplicate_after_it_was_cached(self):
        from atlas import Atlas
        atlas = Atlas(self.p)
        c = self.p.create(dict(name='Synthetic cached'))
        self.assertEqual(len(atlas.index.library(atlas)['entries']), 1)
        self.p.storage.add(str(self.drive))
        shutil.copytree(self.p.capture_path(c['id']), self.drive/FOLDER/c['id'])
        result = atlas.index.library(atlas)
        self.assertEqual((result['entries'], result['unavailable']), ([], 2))


class MoveTests(StorageCase):
    def setUp(self):
        super().setUp()
        self.cid = self.p.create(dict(name='Synthetic move'))['id']
        self.upload(self.cid, 'a.jpg', b'first synthetic original')
        self.upload(self.cid, 'b.srt', b'second synthetic original')
        self.source = self.p.capture_path(self.cid)
        self.place = self.p.storage.add(str(self.drive))[1]['id']
        self.target = self.drive/FOLDER/self.cid
        # Both test folders share a disk. Take the path used between drives.
        real = storage.os.stat
        class Apart:
            def __init__(self, value, dev):
                self.value, self.st_dev = value, dev
            def __getattr__(self, name):
                return getattr(self.value, name)
        fake = type('Os', (), dict(__getattr__=lambda _, name: getattr(real_os, name),
            stat=lambda _, path: Apart(real(path), Path(path).is_relative_to(self.drive))))()
        real_os = storage.os
        patcher = patch.object(storage, 'os', fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def contents(self, folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def move(self):
        return self.p.move(dict(id=self.cid, place=self.place))

    def unmoved(self, before):
        self.assertEqual(self.contents(self.source), before)
        self.assertEqual(sorted(p.name for p in (self.drive/FOLDER).iterdir()), [MARKER])
        self.assertEqual(self.p.read(self.cid)['name'], 'Synthetic move')

    def test_every_file_arrives_before_the_source_goes(self):
        before = self.contents(self.source)
        self.assertEqual(self.move(), dict(id=self.cid, folder=str(self.drive/FOLDER), copied=True))
        self.assertEqual(self.contents(self.target), before)
        self.assertFalse(self.source.exists())
        self.assertEqual(sorted(p.name for p in self.source.parent.iterdir()), [])
        self.assertEqual(self.p.read(self.cid)['files'][0]['name'], 'a.jpg')
        with self.assertRaisesRegex(ValueError, 'already in that folder'):
            self.move()
        self.place = 'default'
        self.move()
        self.assertEqual(self.contents(self.source), before)

    def test_damaged_copy_keeps_the_source(self):
        before = self.contents(self.source)
        def corrupt(source, target):
            if target.name == 'a.jpg':
                target.write_bytes(b'x'*target.stat().st_size)
        with patch.object(storage.shutil, 'copystat', side_effect=corrupt), \
                self.assertRaisesRegex(ValueError, 'does not match'):
            self.move()
        self.unmoved(before)

    def test_edits_made_during_the_copy_are_kept(self):
        real = storage.verified_copy
        def edit(source, target):
            real(source, target)
            if target.name == 'b.srt':
                self.p.notes(dict(id=self.cid, name='Synthetic edited', notes='Saved during the move'))
        with patch.object(storage, 'verified_copy', side_effect=edit):
            try:
                self.move()
            except ValueError as error:
                self.fail('An edit saved during the copy was not carried over: '+str(error))
        self.assertEqual(self.p.read(self.cid)['notes'], 'Saved during the move')
        self.assertEqual(self.p.capture_path(self.cid), self.target)

    def test_blocked_switch_puts_everything_back(self):
        before = self.contents(self.source)
        real = storage.shift
        def blocked(source, target):
            if source == self.source:
                raise ValueError('A file in this capture is in use.')
            real(source, target)
        with patch.object(storage, 'shift', side_effect=blocked), self.assertRaisesRegex(ValueError, 'in use'):
            self.move()
        self.unmoved(before)

    def test_space_and_activity_are_checked_first(self):
        before = self.contents(self.source)
        with patch.object(storage.shutil, 'disk_usage', return_value=type('Usage', (), dict(free=1024**3))()), \
                self.assertRaisesRegex(ValueError, '1 GB reserve'):
            self.move()
        with self.p.submit_lock, self.assertRaisesRegex(ValueError, 'current upload'):
            self.move()
        with self.p.delivery_lock, self.assertRaisesRegex(ValueError, 'current export'):
            self.move()
        self.unmoved(before)


class DeleteTests(StorageCase):
    def setUp(self):
        super().setUp()
        self.cid = self.p.create(dict(name='Synthetic delete'))['id']
        self.upload(self.cid, 'a.jpg', b'synthetic original')
        self.source = self.p.capture_path(self.cid)
        self.bin = self.source.parent/BIN

    def act(self, op, **more):
        return self.p.bin(dict(op=op, id=self.cid, **more))

    def contents(self, folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def run_record(self, status='Completed'):
        capture = self.p.read(self.cid)
        capture['runs'].append(dict(id='a'*32, status=status, task='synthetic-task', project=7, assets=['dsm.tif']))
        self.p.write(capture)

    def test_a_deleted_capture_comes_back_unchanged(self):
        before = self.contents(self.source)
        row, = self.act('discard')
        self.assertEqual((row['name'], row['files'], row['size']),
                         ('Synthetic delete', 1, sum(map(len, before.values()))))
        self.assertEqual(self.p.captures(), [])
        self.assertEqual(self.contents(self.bin/self.cid), before)
        with self.assertRaisesRegex(ValueError, 'was deleted. Restore it'):
            self.p.read(self.cid)
        self.assertEqual(self.act('restore'), [])
        self.assertEqual(self.contents(self.source), before)
        self.assertFalse(self.bin.exists())

    def test_erase_needs_a_deleted_capture(self):
        with self.assertRaisesRegex(ValueError, 'not on a connected drive'):
            self.act('erase')
        self.assertTrue(self.source.is_dir())
        self.act('discard')
        self.assertEqual(self.act('erase'), [])
        self.assertFalse(self.source.exists() or self.bin.exists())
        with self.assertRaises(ValueError):
            self.act('restore')

    def test_other_captures_and_drives_are_untouched(self):
        other = self.p.create(dict(name='Synthetic neighbor'))['id']
        self.upload(other)
        kept = self.contents(self.p.capture_path(other))
        self.p.storage.add(str(self.drive))
        far = self.p.create(dict(name='Synthetic far'))['id']
        self.act('discard')
        self.p.bin(dict(op='discard', id=far))
        self.assertTrue((self.drive/FOLDER/BIN/far).is_dir())
        self.act('erase')
        self.assertEqual([r['id'] for r in self.p.bin(dict(op='deleted'))], [far])
        self.assertEqual(self.contents(self.p.capture_path(other)), kept)

    def test_restore_never_replaces_a_capture(self):
        self.act('discard')
        self.source.mkdir()
        (self.source/'capture.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'already holds'):
            self.act('restore')
        self.assertEqual((self.source/'capture.json').read_text(), '{}')
        self.assertTrue((self.bin/self.cid/'media'/'a.jpg').is_file())

    def test_blocked_erase_is_finished_later(self):
        self.act('discard')
        with patch.object(storage.shutil, 'rmtree'):
            self.act('erase')
        self.assertTrue((self.bin/(self.cid+'.erasing')).is_dir())
        with self.assertRaises(ValueError):
            self.act('restore')
        self.assertEqual(self.p.bin(dict(op='deleted')), [])
        self.assertFalse(self.bin.exists())

    def test_work_in_progress_blocks_deletion(self):
        self.run_record('Processing')
        with self.assertRaisesRegex(ValueError, 'Start the engine'):
            self.act('discard')
        for lock, text in ((self.p.submit_lock, 'current upload'), (self.p.delivery_lock, 'current export')):
            with lock, self.assertRaisesRegex(ValueError, text):
                self.act('discard')
        self.assertTrue(self.source.is_dir())

    def test_engine_copies_go_first(self):
        self.run_record()
        self.act('discard')
        with self.assertRaisesRegex(ValueError, 'Start the engine first'):
            self.act('erase')
        self.assertEqual(self.p.storage.deleted()[0]['engineRuns'], 1)
        self.p.ready = True
        with patch.object(self.p, 'api', side_effect=EngineError(500, 'synthetic fault')), \
                self.assertRaises(EngineError):
            self.act('erase')
        self.assertTrue((self.bin/self.cid/'media'/'a.jpg').is_file())
        with patch.object(self.p, 'api') as api, patch.object(self.p, 'clear_uploads'):
            self.act('erase')
        api.assert_called_once_with('projects/7/tasks/synthetic-task/remove/', {})
        self.assertFalse(self.bin.exists())

    def test_engine_copies_can_be_left(self):
        self.run_record()
        self.act('discard')
        self.assertEqual(self.act('erase', leaveEngineCopies=True), [])


class RecordTests(StorageCase):
    def test_reads_and_saves_take_turns(self):
        import transfer
        path = self.base/'synthetic.json'
        value = dict(rows=list(range(4000)))
        transfer.save_json(path, value)
        done = threading.Event()
        problems = []
        def reader():
            while not done.is_set():
                try:
                    if transfer.read_json(path) != value:
                        problems.append('partial')
                except OSError as error:
                    problems.append(error)
        workers = [threading.Thread(target=reader) for _ in range(3)]
        [w.start() for w in workers]
        try:
            for _ in range(25):
                transfer.save_json(path, value)
        finally:
            done.set()
            [w.join() for w in workers]
        self.assertEqual(problems, [])

    def test_save_waits_for_another_program(self):
        import transfer
        path = self.base/'synthetic.json'
        real = Path.replace
        calls = []
        def busy(source, target):
            calls.append(source)
            if len(calls) < 3:
                raise PermissionError('synthetic lock')
            return real(source, target)
        with patch.object(Path, 'replace', busy), patch.object(transfer.time, 'sleep'):
            transfer.save_json(path, dict(saved=True))
        self.assertEqual(json.loads(path.read_text()), dict(saved=True))
        with patch.object(Path, 'replace', side_effect=PermissionError), patch.object(transfer.time, 'sleep'), \
                self.assertRaises(PermissionError):
            transfer.save_json(path, dict(saved=False))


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

    def test_missing_original_is_restored_only_by_its_exact_bytes(self):
        self.upload(self.cid, 'IMG.jpg', b'12345')
        stored = self.p.capture_path(self.cid)/'media/IMG.jpg'
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.upload(self.cid, 'IMG.jpg', b'12345')
        stored.unlink()
        result = self.check(self.cid, ('img.jpg', 5))
        self.assertEqual((result['accepted'], result['repairs'], result['present']), (['img.jpg'], ['img.jpg'], []))
        with self.assertRaisesRegex(ValueError, 'original checksum'):
            self.upload(self.cid, 'img.jpg', b'54321')
        self.assertFalse(stored.exists())
        self.assertTrue(self.upload(self.cid, 'img.jpg', b'12345')['repaired'])
        self.assertEqual(stored.read_bytes(), b'12345')
        self.assertEqual([f['name'] for f in self.p.read(self.cid)['files']], ['IMG.jpg'])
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
        code, ticket = post('storage', dict(op='move', id=cid, place='default'))
        for _ in range(200):
            state = json.loads(self.request('/api/job/'+ticket['job'], headers)[1])
            if state.get('done') or 'error' in state:
                break
            threading.Event().wait(.02)
        self.assertEqual((state['result']['id'], state['result']['copied']), (cid, False))
        self.assertFalse((drive/FOLDER/cid).exists())
        code, ticket = post('storage', dict(op='discard', id=cid))
        for _ in range(200):
            state = json.loads(self.request('/api/job/'+ticket['job'], headers)[1])
            if state.get('done') or 'error' in state:
                break
            threading.Event().wait(.02)
        self.assertEqual(state['result'][0]['id'], cid)
        self.assertEqual(post('storage', dict(op='deleted'))[1], state['result'])
        library = json.loads(self.request('/api/processing/library', headers)[1])
        self.assertEqual((library['entries'], library['deleted']), ([], 1))
        self.assertEqual(post('storage', dict(op='browse'))[0], 400)
        self.assertEqual(post('storage', dict(op='shred'))[0], 400)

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
        code, places = self.request('/api/processing/status', {'X-ODP-Token': self.service.token})
        self.assertEqual(json.loads(places)['task'], '')
        self.assertIsNone(processing.browse)


# Run only the new API cases here. test_server covers the shared ones.
for name in [n for n in dir(test_server.ApiTests) if n.startswith('test_')]:
    setattr(StorageApiTests, name, None)
del name

if __name__ == '__main__':
    unittest.main()
