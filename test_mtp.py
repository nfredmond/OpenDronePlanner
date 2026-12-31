"""Test storage selection and staged replacement with a synthetic KDE service."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mtp_io as m
from test_transfer import SLOT, kmz

TRANSACTION = '33333333-3333-3333-3333-333333333333'


class Storage:
    def __init__(self):
        self.path = f'{m.MISSION_ROOT}/{SLOT.folder}/{SLOT.folder}.kmz'
        self.files = {self.path: kmz(marker='old-test')}
        self.deleted = []
        self.renames = []

    def getFilesAndFolders(self, folder, **kwargs):
        return [(i, 0, SLOT.storage_id, path.rsplit('/', 1)[1], len(data), 0, 'application/octet-stream')
                for i, (path, data) in enumerate(self.files.items(), 1)], 0

    def deleteObject(self, path, **kwargs):
        self.deleted.append(path)
        self.files.pop(path, None)
        return 0

    def setFileName(self, path, filename, **kwargs):
        self.renames.append((path, filename))
        self.files[path.rsplit('/', 1)[0] + '/' + filename] = self.files.pop(path)
        return 0


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / 'new.kmz'
        self.file.write_bytes(kmz(marker='new-test'))
        self.storage = Storage()
        self.original = self.storage.files[self.storage.path]
        self.corrupt = False
        self.fail_copy = False
        self.edit = False
        self.displaced = self.storage.path.rsplit('/', 1)[0] + '/rollback-' + TRANSACTION + '.kmz'

    def simulated_io(self, storage, operation, local, remote):
        if self.fail_copy:
            raise m.TransferError('simulated staging failure')
        if operation == 'write':
            storage.files[remote] = b'corrupt-test' if self.corrupt else local.read_bytes()
            if self.edit:
                storage.files[storage.path] = b'other synthetic edit'
        else:
            local.write_bytes(storage.files[remote])

    def run_copy(self, operation='write'):
        with patch('mtp_io.storage_copy', side_effect=self.simulated_io):
            return m.copy_file(self.storage, operation, self.file, SLOT, transaction=TRANSACTION,
                               expected=m.digest(self.original), replacement=m.digest(self.file.read_bytes()))

    def test_valid_stage_then_replace(self):
        self.run_copy()
        self.assertEqual(self.storage.files, {self.storage.path: self.file.read_bytes()})
        self.assertEqual(self.storage.deleted, [self.displaced])
        self.assertEqual(len(self.storage.renames), 2)

    def test_staging_failure_leaves_original(self):
        self.fail_copy = True
        with self.assertRaises(m.TransferError):
            self.run_copy()
        self.assertEqual(self.storage.files[self.storage.path], self.original)
        self.assertNotIn(self.storage.path, self.storage.deleted)

    def test_refused_connection_or_listing_is_a_pre_write_rejection(self):
        for operation in ('write', 'repair'):
            with self.subTest(operation=operation):
                with patch('mtp_io.connect', side_effect=PermissionError('synthetic device refused access')):
                    with self.assertRaises(m.TransferError) as refused:
                        m.copy(operation, self.file, SLOT)
                    self.assertIsInstance(refused.exception, m.UnchangedFlight)
                    with self.assertRaises(PermissionError):
                        m.copy('read', self.file, SLOT)
                with patch.object(self.storage, 'getFilesAndFolders', side_effect=OSError('synthetic disconnect')):
                    with self.assertRaises(m.UnchangedFlight):
                        self.run_copy(operation)
        self.assertEqual(self.storage.files, {self.storage.path: self.original})
        self.assertFalse(self.storage.renames)

    def test_rename_error_still_requires_recovery(self):
        with patch.object(self.storage, 'setFileName', side_effect=m.TransferError('synthetic disconnect')):
            with self.assertRaises(m.TransferError) as reported:
                self.run_copy()
        self.assertNotIsInstance(reported.exception, m.UnchangedFlight)

    def test_refused_original_rename_requires_proof_of_unchanged_bytes(self):
        def refused(source, new_name, **kwargs):
            if change == 'moved':
                self.storage.files[self.displaced] = self.storage.files.pop(source)
            elif change == 'edited':
                self.storage.files[source] = b'other synthetic flight'
            elif change == 'duplicate':
                self.storage.files[self.displaced] = self.storage.files[source]
            return 1
        for change in ('none', 'edited', 'duplicate', 'moved'):
            with self.subTest(change=change):
                self.storage.files = {self.storage.path: self.original}
                with patch.object(self.storage, 'setFileName', side_effect=refused):
                    with self.assertRaises(m.TransferError) as reported:
                        self.run_copy()
                self.assertEqual(isinstance(reported.exception, m.UnchangedFlight), change == 'none')
                if change == 'none':
                    self.assertEqual(self.storage.files, {self.storage.path: self.original})

    def test_refused_promotion_does_not_clear_pending_recovery(self):
        rename = self.storage.setFileName
        def refuse_second(path, *args, **kwargs):
            return rename(path, *args, **kwargs) if path == self.storage.path else 1
        with patch.object(self.storage, 'setFileName', side_effect=refuse_second):
            with self.assertRaises(m.TransferError) as reported:
                self.run_copy()
        self.assertNotIsInstance(reported.exception, m.UnchangedFlight)
        self.assertEqual(self.storage.files, {self.displaced: self.original})

    def test_corrupt_stage_never_deletes_original(self):
        self.corrupt = True
        with self.assertRaisesRegex(m.UnchangedFlight, 'staged copy'):
            self.run_copy()
        self.assertEqual(self.storage.files[self.storage.path], self.original)
        self.assertFalse(self.storage.renames)
        self.assertNotIn(self.storage.path, self.storage.deleted)

    def test_edit_during_upload_blocks_rename(self):
        self.edit = True
        with self.assertRaises(m.TransferError) as error:
            self.run_copy()
        self.assertIsInstance(error.exception, m.UnchangedFlight)
        self.assertFalse(self.storage.renames)
        self.assertEqual(self.storage.files, {self.storage.path: b'other synthetic edit'})

    def test_missing_target_needs_displaced_copy_from_this_transaction(self):
        self.storage.files.clear()
        with self.assertRaises(m.UnchangedFlight):
            self.run_copy()
        with self.assertRaises(m.UnchangedFlight):
            self.run_copy('repair')
        self.storage.files[self.displaced] = b'unrelated synthetic file'
        with self.assertRaises(m.UnchangedFlight):
            self.run_copy('repair')
        self.assertFalse(self.storage.renames)
        self.storage.files[self.displaced] = self.original
        self.run_copy('repair')
        self.assertEqual(self.storage.files, {self.storage.path: self.file.read_bytes()})

    def test_cleanup_error_does_not_undo_verified_flight(self):
        with patch.object(self.storage, 'deleteObject', return_value=1):
            self.assertEqual(self.run_copy(), 'CLEANUP')
        self.assertEqual(self.storage.files[self.storage.path], self.file.read_bytes())
        self.assertEqual(self.storage.files[self.displaced], self.original)


if __name__ == '__main__':
    unittest.main()
