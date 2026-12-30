"""Synthetic captures across storage folders. No external drives, live media or controller access."""
import io
from contextlib import contextmanager
import os
import stat
import subprocess
from unittest.mock import call
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import storage
import server
import study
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

    def link(self, path, target):
        if os.name == 'nt':
            subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(path),str(target)],check=True,capture_output=True)
        else:
            path.symlink_to(target,target_is_directory=True)


class PreviewTests(StorageCase):
    def setUp(self):
        super().setUp()
        self.root = self.base/'Preview data'
        self.outside = self.drive/'synthetic.txt'
        self.outside.write_bytes(b'Synthetic outside file')
        data = patch.object(server, 'DATA', self.root)
        data.start()
        self.addCleanup(data.stop)

    def check_outside(self):
        self.assertEqual(list(self.drive.iterdir()), [self.outside])
        self.assertEqual(self.outside.read_bytes(), b'Synthetic outside file')

    def start_preview(self):
        app = server.start(preview=True)
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        return app.processing

    def test_redirected_root_precedes_desktop_lock(self):
        self.link(self.root, self.drive)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            study.check_preview_folder(self.root, lock_only=True)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            self.start_preview()
        self.check_outside()

    def test_redirected_capture_folder_precedes_startup_writes(self):
        folder = self.root/'processing'/'captures'
        folder.parent.mkdir(parents=True)
        self.link(folder, self.drive)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            self.start_preview()
        self.assertFalse((self.root/'missions').exists())
        self.check_outside()

    def test_redirected_capture_folder_after_startup(self):
        preview = self.start_preview()
        self.link(self.root/'processing'/'captures', self.drive)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            preview.create(dict(name='Synthetic preview'))
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            preview.captures()
        self.check_outside()

    def test_redirected_capture_after_startup(self):
        preview = self.start_preview()
        folder = self.root/'processing'/'captures'
        folder.mkdir()
        cid = '1'*32
        self.link(folder/cid, self.drive)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            preview.capture_path(cid)
        with self.assertRaisesRegex(ValueError, 'link or junction'):
            preview.captures()
        self.check_outside()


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

    def test_previous_move_folders_are_not_disposable(self):
        before = self.contents(self.source)
        for folder in (self.target.parent/'.odp-moving', self.source.parent/'.odp-moved'):
            with self.subTest(folder=folder.name):
                entry = folder/self.cid
                entry.mkdir(parents=True)
                saved = entry/'synthetic-recovery.txt'
                saved.write_bytes(b'only known copy')
                with self.assertRaisesRegex(ValueError, 'earlier move'):
                    self.move()
                self.assertEqual(saved.read_bytes(), b'only known copy')
                self.assertEqual(self.contents(self.source), before)
                self.assertFalse(self.target.exists())
                saved.unlink()
                entry.rmdir()
                folder.rmdir()

    def test_readonly_file_and_empty_folder(self):
        original = self.source/'media/a.jpg'
        original.chmod(stat.S_IREAD)
        (self.source/'synthetic-empty').mkdir()
        before = self.contents(self.source)
        self.assertNotIn('warning', self.move())
        self.assertFalse((self.source.parent/'.odp-moved').exists())
        self.assertTrue((self.target/'synthetic-empty').is_dir())
        self.assertEqual(self.contents(self.target), before)
        self.assertFalse((self.target/'media/a.jpg').stat().st_mode & stat.S_IWRITE)

    def test_incomplete_cleanup_reports_where_to_recover_files(self):
        previous = self.source.parent/'.odp-moved'/self.cid
        before = self.contents(self.source)
        with patch.object(storage, 'clear_tree', side_effect=PermissionError('synthetic locked file')):
            result = self.move()
        self.assertIn(str(previous), result.get('warning', ''))
        self.assertEqual(self.p.capture_path(self.cid), self.target)
        self.assertEqual(self.contents(self.target), before)
        self.assertEqual(self.contents(previous), before)

    def check_interrupted_switch(self, missing):
        before = self.contents(self.source)
        previous = self.source.parent/'.odp-moved'/self.cid
        staged = self.target.parent/'.odp-moving'/self.cid
        real = storage.shift
        def switch(source, target):
            real(source, target)
            if target == previous:
                (self.target/missing).unlink()
        with patch.object(storage, 'shift', side_effect=switch), \
                self.assertRaisesRegex(ValueError, 'Move incomplete') as error:
            self.move()
        self.assertIn(str(self.source), str(error.exception))
        self.assertIn(str(staged), str(error.exception))
        self.assertEqual(self.contents(self.source), before)
        self.assertEqual(self.p.capture_path(self.cid), self.source)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.contents(staged), {k:v for k,v in before.items() if k != missing})

    def test_destination_photo_missing_after_switch(self):
        self.check_interrupted_switch('media/a.jpg')

    def test_destination_record_missing_after_switch(self):
        self.check_interrupted_switch('capture.json')

    def test_destination_disconnected_after_switch(self):
        before = self.contents(self.source)
        previous = self.source.parent/'.odp-moved'/self.cid
        real = storage.shift
        def disconnect(source, target):
            real(source, target)
            if target == previous:
                (self.target.parent/MARKER).rename(self.drive/'removed-marker')
        with patch.object(storage, 'shift', side_effect=disconnect), \
                self.assertRaisesRegex(ValueError, 'Move incomplete') as error:
            self.move()
        self.assertIn(str(previous), str(error.exception))
        self.assertIn(str(self.target), str(error.exception))
        self.assertEqual(self.contents(previous), before)
        self.assertEqual(self.contents(self.target), before)

    def test_failed_rollback_names_both_active_folders(self):
        before = self.contents(self.source)
        real = storage.shift
        def blocked(source, target):
            if source in (self.source, self.target):
                raise ValueError('synthetic lock')
            real(source, target)
        with patch.object(storage, 'shift', side_effect=blocked), \
                self.assertRaisesRegex(ValueError, 'Move incomplete') as error:
            self.move()
        self.assertIn(str(self.source), str(error.exception))
        self.assertIn(str(self.target), str(error.exception))
        self.assertNotIn('.odp-moving', str(error.exception))
        self.assertEqual(self.contents(self.source), before)
        self.assertEqual(self.contents(self.target), before)

    def test_inspection_save_as_soon_as_custody_ends(self):
        import photo_review
        original = self.p.read(self.cid)['files'][0]
        @contextmanager
        def custody():
            with self.p.lock:
                yield
            # Model a waiting inspection acquiring the lock immediately after the switch.
            photo_review.scan(self.p, dict(id=self.cid, name=original['name'], sha256=original['sha256']))
        result = self.p.move(dict(id=self.cid, place=self.place), custody())
        self.assertNotIn('warning', result)
        self.assertIn('inspection', self.p.read(self.cid)['files'][0])
        self.assertFalse((self.source.parent/'.odp-moved').exists())

    def test_unexpected_file_during_move_is_preserved(self):
        before = self.contents(self.source)
        unexpected = self.target.parent/'.odp-moving'/self.cid/'synthetic-unsaved.txt'
        real = storage.verified_copy
        def add_foreign_file(source, target):
            real(source, target)
            unexpected.write_text('keep')
        with patch.object(storage, 'verified_copy', side_effect=add_foreign_file), \
                self.assertRaisesRegex(ValueError, 'Check the temporary copy'):
            self.move()
        self.assertEqual(unexpected.read_text(), 'keep')
        self.assertEqual(self.contents(self.source), before)
        self.assertFalse(self.target.exists())

    def test_move_refuses_links_and_junctions(self):
        foreign = self.base/'synthetic unrelated'
        foreign.mkdir()
        (foreign/'keep').write_text('untouched')
        for link in (self.target.parent/'.odp-moving', self.source.parent/'.odp-moved',
                     self.source/'media/linked'):
            with self.subTest(link=link.name):
                self.link(link, foreign)
                try:
                    with self.assertRaisesRegex(ValueError, 'link or junction'):
                        self.move()
                    self.assertFalse(self.target.exists())
                    self.assertEqual(self.contents(foreign), {'keep': b'untouched'})
                    self.assertEqual(self.p.capture_path(self.cid), self.source)
                finally:
                    link.rmdir() if os.name == 'nt' else link.unlink()

    def test_destination_identity_must_still_match_at_switch(self):
        before = self.contents(self.source)
        marker = self.target.parent/MARKER
        saved = marker.read_bytes()
        real = storage.verified_copy
        def replace_marker(source, target):
            real(source, target)
            if source.name == 'b.srt':
                marker.write_text(json.dumps({'id': '0'*32}))
        with patch.object(storage, 'verified_copy', side_effect=replace_marker), \
                self.assertRaisesRegex(ValueError, 'storage folder changed'):
            self.move()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.contents(self.source), before)
        marker.write_bytes(saved)

    def test_file_changed_after_readback_is_not_accepted(self):
        before = self.contents(self.source)
        real = storage.verified_copy
        def change_prior_file(source, target):
            real(source, target)
            if source.name == 'b.srt':
                earlier = target.with_name('a.jpg')
                earlier.write_bytes(b'x'*earlier.stat().st_size)
                os.utime(earlier, (1_600_000_000, 1_600_000_000))
        with patch.object(storage, 'verified_copy', side_effect=change_prior_file), \
                self.assertRaisesRegex(ValueError, 'copy does not match'):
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
        if op in ('restore','erase'):
            return self.p.bin(dict(op=op, place='default', entry=self.entry, **more))
        rows = self.p.bin(dict(op=op, id=self.cid, **more))
        if op == 'discard':
            self.entry = next(r['entry'] for r in rows if r['id'] == self.cid)
        return rows

    def contents(self, folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def run_record(self, status='Completed'):
        capture = self.p.read(self.cid)
        capture['runs'].append(dict(id='a'*32, status=status, task='synthetic-task', project=7, assets=['dsm.tif']))
        self.p.write(capture)

    def task(self, **more):
        return dict({'id':'synthetic-task','project':7,'status':40,'pending_action':None},**more)

    def project(self):
        return dict(id=7,description='OpenDronePlanner capture '+self.cid)

    def test_a_deleted_capture_comes_back_unchanged(self):
        before = self.contents(self.source)
        row, = self.act('discard')
        self.assertEqual((row['name'], row['files'], row['size']),
                         ('Synthetic delete', 1, sum(map(len, before.values()))))
        self.assertEqual(self.p.captures(), [])
        self.assertEqual(self.contents(self.bin/self.entry), before)
        with self.assertRaisesRegex(ValueError, 'was deleted. Restore it'):
            self.p.read(self.cid)
        self.assertEqual(self.act('restore'), [])
        self.assertEqual(self.contents(self.source), before)
        self.assertFalse(self.bin.exists())

    def test_erase_needs_a_deleted_capture(self):
        with self.assertRaises(ValueError):
            self.p.bin(dict(op='erase',id=self.cid))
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
        self.assertTrue(any((self.drive/FOLDER/BIN).glob(far+'.*')))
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
        self.assertTrue((self.bin/self.entry/'media'/'a.jpg').is_file())

    def test_failed_erase_survives_restart_and_only_explicit_retry(self):
        from atlas import Atlas
        self.act('discard')
        with patch.object(Path,'unlink',side_effect=PermissionError), self.assertRaisesRegex(ValueError,'Erase not finished'):
            self.act('erase')
        self.p = Processing(self.base/'data')
        atlas = Atlas(self.p)
        self.assertEqual(atlas.index.library(atlas)['deleted'],1)
        row, = self.act('deleted')
        self.assertTrue(row['erasing'])
        self.assertEqual(row['name'],'Synthetic delete')
        self.assertTrue((self.bin/row['entry']/'media/a.jpg').exists())
        self.entry = row['entry']
        with self.assertRaises(ValueError):
            self.act('restore')
        self.assertEqual(self.act('erase'),[])

    def test_readonly_original(self):
        self.act('discard')
        original = self.bin/self.entry/'media/a.jpg'
        original.chmod(stat.S_IREAD)
        self.assertEqual(self.act('erase'),[])
        self.assertFalse(self.bin.exists())

    def test_listing_and_erase_do_not_follow_links(self):
        foreign = self.drive/'synthetic.erasing'
        foreign.mkdir()
        sentinel = foreign/'keep'
        sentinel.write_bytes(b'synthetic')
        self.link(self.bin,self.drive)
        self.assertEqual(self.act('deleted'),[])
        with self.assertRaises(ValueError):
            self.act('discard')
        self.bin.rmdir() if os.name == 'nt' else self.bin.unlink()
        self.act('discard')
        real = self.bin/self.entry
        real.rename(self.drive/'saved')
        self.link(real,foreign)
        self.assertEqual(self.act('deleted'),[])
        with self.assertRaises(ValueError):
            self.act('erase',leaveEngineCopies=True)
        real.rmdir() if os.name == 'nt' else real.unlink()
        (self.drive/'saved').rename(real)
        self.link(real/'linked',foreign)
        self.assertIsNone(self.act('deleted')[0]['size'])
        with self.assertRaises(ValueError):
            self.act('erase')
        self.assertEqual(sentinel.read_bytes(),b'synthetic')

    def test_discard_refuses_link_and_listing_leaves_unrelated_folder(self):
        self.source.rename(self.drive/'saved')
        self.link(self.source,self.drive/'saved')
        with self.assertRaises(ValueError):
            self.act('discard')
        unrelated = self.bin/'synthetic.erasing'
        unrelated.mkdir(parents=True,exist_ok=True)
        self.assertEqual(self.act('deleted'),[])
        self.assertTrue(unrelated.exists())

    def test_confirmation_does_not_follow_a_drive_or_reuse_a_generation(self):
        self.p.storage.add(str(self.drive))
        first, = self.act('discard')
        far = self.drive/FOLDER/BIN/first['entry']
        shutil.copytree(self.bin/self.entry,far)
        with self.assertRaises(ValueError):
            self.act('erase')
        request = dict(op='erase',place=self.p.storage.load()['active'],entry=first['entry'])
        (self.drive/FOLDER/MARKER).rename(self.drive/'marker')
        with self.assertRaises(ValueError):
            self.p.bin(request)
        self.act('restore')
        self.upload(self.cid,'new.jpg')
        self.act('discard')
        self.assertNotEqual(first['entry'],self.entry)
        for wrong in (first['entry'],'../'+self.entry,self.cid,self.entry+'.tmp',None):
            with self.assertRaises(ValueError):
                self.p.bin(dict(op='erase',place='default',entry=wrong))
        self.assertTrue((self.bin/self.entry/'media/new.jpg').is_file())

    def test_size_error_is_local(self):
        self.act('discard')
        other = self.p.create(dict(name='Synthetic neighbor'))['id']
        original = storage.tree_size
        def size(path):
            if path.name == self.entry:
                raise PermissionError
            return original(path)
        with patch.object(storage,'tree_size',size):
            rows = self.p.bin(dict(op='discard',id=other))
            sizes = {r['id']:r['size'] for r in rows}
            self.assertIsNone(sizes[self.cid])
            self.assertGreater(sizes[other],0)
            self.act('restore')
        self.assertTrue(self.source.is_dir())

    def test_uploads_expire_or_release_after_finish(self):
        from atlas import Atlas
        atlas = Atlas(self.p)
        self.p.upload(self.cid,'synthetic.jpg',0,2,io.BytesIO(b'a'),1)
        with self.assertRaisesRegex(ValueError,'import'):
            self.act('discard')
        self.p.upload(self.cid,'synthetic.jpg',1,2,io.BytesIO(b'b'),1)
        body = dict(id=self.cid,name='Synthetic map',size=2,kind='ortho')
        original = Path.mkdir
        def check(folder,*args,**kwargs):
            if folder.name == 'incoming':
                self.assertTrue(self.p.lock._is_owned() and atlas.lock._is_owned())
            original(folder,*args,**kwargs)
        with patch.object(Path,'mkdir',check):
            token = atlas.start_upload(body)['upload']
        with self.assertRaisesRegex(ValueError,'import'):
            self.act('discard')
        atlas.chunk(self.cid,token,0,io.BytesIO(b'a'),1)
        with self.assertRaisesRegex(ValueError,'import'):
            self.act('discard')
        atlas.finish(dict(id=self.cid,upload=token),cancel=True)
        self.assertFalse(self.p.imports)
        atlas.start_upload(body)
        with patch('processing.time.monotonic',return_value=10**12):
            self.act('discard')
        with self.assertRaises(ValueError):
            atlas.start_upload(body)
        self.assertFalse(self.source.exists())

    def test_check_all_tasks_even_when_local_state_is_stale(self):
        for status in ('Processing','Uploading','Completed','Upload failed'):
            c = self.p.read(self.cid)
            c['runs'] = []
            self.p.write(c)
            self.run_record(status)
            self.p.ready = True
            for answer in (TimeoutError(),self.task(status=20),self.task(status=None),{},self.task(id='other'),
                           self.task(project=3),self.task(pending_action=1)):
                with patch.object(self.p,'api',side_effect=[answer]), self.assertRaises(ValueError):
                    self.act('discard')
        self.p.ready = False
        self.act('discard')
        self.p.ready = True
        with patch.object(self.p,'api',return_value=self.task(status=10)) as api, self.assertRaises(ValueError):
            self.act('erase',leaveEngineCopies=True)
        self.assertEqual(api.call_count,1)
        with patch.object(self.p,'api',side_effect=EngineError(404,'gone')):
            self.assertEqual(self.act('erase'),[])

    def test_restart_serialized_with_discard(self):
        self.run_record()
        self.p.ready=True
        def restart(path,body=None):
            if body is None:
                return self.task(status=10)
            with self.assertRaisesRegex(ValueError,'current upload'):
                self.act('discard')
        with patch.object(self.p,'api',restart):
            self.p.control(dict(id=self.cid,run='a'*32,action='restart'))
        self.assertEqual(self.p.read(self.cid)['runs'][0]['status'],'Queued')

    def test_unknown_record_requires_explicit_consent(self):
        self.run_record()
        self.act('discard')
        file = self.bin/self.entry/'capture.json'
        record = json.loads(file.read_text())
        record['id'] = 'b'*32
        for text in ('{',json.dumps(record),'{"runs":[]}'):
            file.write_text(text)
            self.assertIsNone(self.act('deleted')[0]['engineRuns'])
            with patch.object(self.p,'api') as api, self.assertRaisesRegex(ValueError,'record'):
                self.act('erase')
            api.assert_not_called()
        self.assertEqual(self.act('erase',leaveEngineCopies=True),[])

    def test_shared_task_in_live_or_deleted_capture(self):
        self.run_record()
        other = self.p.create(dict(name='Synthetic duplicate'))
        other['runs'] = self.p.read(self.cid)['runs']
        self.p.write(other)
        self.act('discard')
        self.p.ready = True
        with patch.object(self.p,'api',return_value=self.task()) as api:
            for deleted in (False,True):
                if deleted:
                    self.p.bin(dict(op='discard',id=other['id']))
                with self.assertRaisesRegex(ValueError,'Another capture'):
                    self.act('erase')
            self.assertTrue(all('remove/' not in x.args[0] for x in api.call_args_list))

    def test_partial_engine_failure_can_be_restored(self):
        self.run_record()
        c = self.p.read(self.cid)
        c['runs'].append(dict(c['runs'][0],task='second',id='b'*32))
        self.p.write(c)
        self.act('discard')
        self.p.ready = True
        with patch.object(self.p,'api',side_effect=[
                self.task(),self.task(id='second'),self.project(),self.task(),{'success':True},EngineError(404,'gone'),
                self.project(),self.task(id='second'),EngineError(500,'fault')]), \
                patch.object(self.p,'clear_uploads'), self.assertRaisesRegex(ValueError,'removals: 1'):
            self.act('erase')
        self.act('restore')
        first,second = self.p.read(self.cid)['runs']
        self.assertTrue(first['engineRemoved'])
        self.assertNotIn('engineRemoved',second)

    def test_work_in_progress_blocks_deletion(self):
        self.run_record('Processing')
        with self.assertRaisesRegex(ValueError, 'Start the engine'):
            self.act('discard')
        for lock, text in ((self.p.submit_lock, 'current upload'), (self.p.delivery_lock, 'current export')):
            with lock, self.assertRaisesRegex(ValueError, text):
                self.act('discard')
        self.assertTrue(self.source.is_dir())

    def test_missing_remove_endpoint_does_not_confirm_task_removal(self):
        self.run_record()
        self.act('discard')
        before = self.contents(self.bin/self.entry)
        self.p.ready = True
        with patch.object(self.p,'api',side_effect=[
                self.task(),self.project(),self.task(),EngineError(404,'no remove endpoint')]), \
                patch.object(self.p,'clear_uploads') as cleanup, self.assertRaisesRegex(ValueError,'removals: 0'):
            self.act('erase')
        cleanup.assert_not_called()
        self.assertEqual(self.contents(self.bin/self.entry),before)
        self.assertEqual(self.p.storage.deleted()[0]['engineRuns'],1)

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
        self.assertTrue((self.bin/self.entry/'media'/'a.jpg').is_file())
        with patch.object(self.p,'api',side_effect=[self.task(),self.project(),self.task(),{'success':True},EngineError(404,'gone')]) as api, \
                patch.object(self.p,'clear_uploads',side_effect=lambda:self.assertFalse(self.p.delivery_lock.locked())) as cleanup:
            self.act('erase')
        cleanup.assert_called_once()
        task = 'projects/7/tasks/synthetic-task/'
        self.assertEqual(api.call_args_list,[call(task),call('projects/7/'),call(task),call(task+'remove/',{}),call(task)])
        self.assertFalse(self.bin.exists())

    def test_legacy_recovery_and_ownership(self):
        self.run_record()
        other = self.p.create(dict(name='Synthetic shared task'))
        other['runs'] = self.p.read(self.cid)['runs']
        self.p.write(other)
        self.act('discard')
        original = self.bin/self.entry
        for suffix in ('','.erasing'):
            legacy = self.bin/(self.cid+suffix)
            original.rename(legacy)
            row, = self.act('deleted')
            self.assertTrue(row['legacy'])
            self.assertEqual(row['erasing'],bool(suffix))
            self.assertIsNone(row['deleted'])
            with self.assertRaises(ValueError):
                self.p.bin(dict(op='erase',place='default',entry=legacy.name))
            self.p.ready = True
            with patch.object(self.p,'api') as api, self.assertRaisesRegex(ValueError,'Another capture'):
                self.p.control(dict(id=other['id'],run='a'*32,action='remove'))
            api.assert_not_called()
            row, = self.p.bin(dict(op='upgrade',place='default',entry=legacy.name))
            self.assertFalse(row['legacy'])
            self.assertIsNone(row['deleted'])
            self.assertEqual(row['erasing'],bool(suffix))
            original = self.bin/row['entry']
            self.assertTrue((original/'media/a.jpg').exists())

    def test_refuse_wrong_project_restarted_run_and_unconfirmed_removal(self):
        self.run_record()
        self.act('discard')
        self.p.ready = True
        for tail in ([dict(id=7,description='Different capture')],[self.project(),self.task(pending_action=2)],
                     [self.project(),self.task(status=20)],[self.project(),self.task(),{'success':False}],
                     [self.project(),self.task(),{}],[self.project(),self.task(),{'success':True}]+[self.task()]*7):
            with patch.object(self.p,'api',side_effect=[self.task(),*tail]) as api, \
                    patch('processing.time.sleep'),self.assertRaisesRegex(ValueError,'removals: 0'):
                self.act('erase')
            self.assertEqual(len(api.call_args_list),len(tail)+1)
            row, = self.act('deleted')
            self.assertFalse(row['erasing'])
            self.assertEqual(row['engineRuns'],1)
            self.assertTrue((self.bin/self.entry/'media/a.jpg').exists())

    def test_direct_removal_rechecks_task(self):
        self.run_record()
        self.p.ready = True
        request = dict(id=self.cid,run='a'*32,action='remove')
        with patch.object(self.p,'api',side_effect=[self.project(),self.task(status=20)]), self.assertRaises(ValueError):
            self.p.control(request)
        with patch.object(self.p,'api',side_effect=[self.project(),self.task(),{'success':False},EngineError(404,'gone')]), \
                patch.object(self.p,'clear_uploads'), self.assertRaises(ValueError):
            self.p.control(request)
        self.assertNotIn('engineRemoved',self.p.read(self.cid)['runs'][0])

    def test_engine_copies_can_be_left(self):
        self.run_record()
        self.act('discard')
        self.assertEqual(self.act('erase', leaveEngineCopies=True), [])


@unittest.skipUnless(os.name == 'nt','Windows directory rename semantics')
class WindowsDeleteTests(StorageCase):
    def test_open_file_blocks_erase_before_engine_removal(self):
        capture = self.p.create(dict(name='Synthetic locked original'))
        self.upload(capture['id'])
        capture = self.p.read(capture['id'])
        capture['runs'] = [dict(status='Completed',task='synthetic',project=1)]
        self.p.write(capture)
        row, = self.p.bin(dict(op='discard',id=capture['id']))
        self.p.ready = True
        with (Path(row['folder'])/BIN/row['entry']/'media/synthetic.jpg').open('rb'), \
                patch.object(self.p,'api',return_value=dict(id='synthetic',project=1,status=40,pending_action=None)) as api, self.assertRaises(ValueError):
            self.p.bin(dict(op='erase',place=row['place'],entry=row['entry']))
        self.assertEqual(api.call_args_list,[call('projects/1/tasks/synthetic/')])
        self.assertFalse(self.p.storage.deleted()[0]['erasing'])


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
