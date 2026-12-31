"""Local tests with synthetic KMZ fixtures and a simulated device. No USB access."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import transfer as t


def kmz(aircraft='68', coordinate='-121,39', marker='test'):
    stream = io.BytesIO()
    xml = (f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{marker}</name>'
           f'<droneEnumValue>{aircraft}</droneEnumValue><finishAction>noAction</finishAction>'
           '<Folder><Placemark><Point>'
           f'<coordinates>{coordinate}</coordinates></Point></Placemark></Folder></Document></kml>')
    with zipfile.ZipFile(stream, 'w') as z:
        z.writestr('wpmz/template.kml', '<kml/>')
        z.writestr('wpmz/waylines.wpml', xml)
    return stream.getvalue()


SLOT = t.Slot('DJI Test', 'TEST-SERIAL', 'Storage', '11111111-1111-1111-1111-111111111111', 65537)


class FakeDevice:
    def __init__(self):
        self.data = kmz(marker='original-test')
        self.slots = [SLOT]
        self.writes = []
        self.reads = 0
        self.fail_write = False
        self.disconnected = False
        self.conflict = False

    def discover(self):
        return self.slots

    def read(self, slot):
        self.reads += 1
        if self.disconnected and self.writes:
            raise OSError('simulated disconnect')
        if self.conflict and self.reads == 2:
            return kmz(marker='concurrent-test-edit')
        return self.data

    def compare_write(self, slot, expected, replacement, **options):
        if self.data != expected:
            raise t.UnchangedFlight('simulated concurrent edit')
        self.writes.append((slot, replacement))
        if self.disconnected or self.fail_write and len(self.writes) == 1:
            raise OSError('simulated USB failure')
        self.data = replacement


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'incoming.kmz'
        self.source.write_bytes(kmz(marker='incoming-test'))
        self.data = self.root / 'data'
        self.device = FakeDevice()
        t.remember(self.data, SLOT, self.device.data)

    def run_transfer(self):
        return t.transfer(self.source, self.device, self.data, selection=t.saved_selection(self.data))

    def restore(self):
        selection = t.saved_selection(self.data)
        path, _ = t.backup_for_restore(self.data, selection=selection)
        return t.restore_original(self.device, self.data, selection=selection, receipt_id=path.parent.name)

    def receipt(self):
        return json.loads(next((self.data / 'backups').glob('*/receipt.json')).read_text())

    def test_success_backs_up_and_reads_back_unchanged_bytes(self):
        original = self.device.data
        result = self.run_transfer()
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(self.device.data, self.source.read_bytes())
        self.assertGreaterEqual(self.device.reads, 3)
        self.assertEqual((Path(result['backup']) / 'original.kmz').read_bytes(), original)
        self.assertEqual(len(self.device.writes), 1)
        self.assertEqual(json.loads((self.data / 'settings.json').read_text())['storage_id'], 65537)

    def test_identical_source_does_not_write(self):
        self.source.write_bytes(self.device.data)
        self.assertEqual(self.run_transfer()['status'], 'unchanged')
        self.assertFalse(self.device.writes)

    def test_bad_zip_does_not_write(self):
        self.source.write_bytes(b'not a zip')
        with self.assertRaisesRegex(t.TransferError, 'KMZ'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_wrong_aircraft_does_not_write(self):
        self.source.write_bytes(kmz(aircraft='OTHER'))
        with self.assertRaisesRegex(t.TransferError, 'aircraft'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_missing_device_does_not_write(self):
        self.device.slots = []
        with self.assertRaisesRegex(t.TransferError, 'No saved'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_remembered_missing_slot_never_falls_back(self):
        t.save_json(self.data / 'settings.json', {**t.remembered_slot(self.data), 'serial': 'DIFFERENT'})
        with self.assertRaisesRegex(t.TransferError, 'remembered'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_same_names_different_storage_remembered_exactly(self):
        second = t.Slot(SLOT.device, SLOT.serial, SLOT.storage, SLOT.folder, 131073)
        self.device.slots.append(second)
        t.remember(self.data, second, self.device.data)
        self.run_transfer()
        self.assertEqual(self.device.writes[0][0].storage_id, 131073)

    def test_moved_to_different_storage_is_not_a_match(self):
        t.save_json(self.data / 'settings.json', {**t.remembered_slot(self.data), 'storage_id': 131073})
        with self.assertRaisesRegex(t.TransferError, 'remembered'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_failed_backup_never_writes(self):
        with patch('transfer.os.fsync', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_controller_changed_after_backup_never_writes(self):
        self.device.conflict = True
        with self.assertRaisesRegex(t.TransferError, 'changed'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_corrupt_copy_is_restored_and_never_success(self):
        original = self.device.data
        # A single bad read is followed by a fresh check of the actual file.
        # Only the exact incoming bytes can be rolled back automatically.
        read = self.device.read
        def corrupt_read(slot):
            data = read(slot)
            return b'corrupt-test' if self.device.reads == 3 else data
        self.device.read = corrupt_read
        with self.assertRaisesRegex(t.TransferError, 'intact and verified'):
            self.run_transfer()
        self.assertEqual(self.device.data, original)
        self.assertEqual(self.receipt()['status'], 'restored_after_failure')

    def test_failed_copy_is_restored(self):
        original = self.device.data
        self.device.fail_write = True
        with self.assertRaisesRegex(t.TransferError, 'intact and verified'):
            self.run_transfer()
        self.assertEqual(self.device.data, original)

    def test_disconnect_keeps_original_and_recovery_record(self):
        original = self.device.data
        self.device.disconnected = True
        with self.assertRaisesRegex(t.TransferError, 'Do not use this flight slot'):
            self.run_transfer()
        receipt = self.receipt()
        self.assertEqual(receipt['status'], 'recovery_needed')
        self.assertEqual((Path(receipt['backup']) / 'original.kmz').read_bytes(), original)

    def test_second_process_cannot_transfer(self):
        with t.transaction_lock(self.data):
            with self.assertRaisesRegex(t.TransferError, 'already running'):
                self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_no_automatic_first_of_multiple_flights(self):
        (self.data / 'settings.json').unlink()
        self.device.slots.append(t.Slot(SLOT.device, SLOT.serial, SLOT.storage, SLOT.folder, 2))
        with self.assertRaisesRegex(t.TransferError, 'Choose'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_never_send_without_confirmed_slot_or_to_a_lone_unpaired_flight(self):
        with self.assertRaisesRegex(t.TransferError, 'confirm'):
            t.transfer(self.source, self.device, self.data)
        prior = t.saved_selection(self.data)
        t.save_json(self.data / 'settings.json', t.asdict(SLOT))
        with self.assertRaisesRegex(t.TransferError, 'Choose'):
            self.run_transfer()
        with self.assertRaisesRegex(t.TransferError, 'remembered'):
            t.transfer(self.source, self.device, self.data, selection=prior)
        self.assertFalse(self.device.writes)

    def test_local_file_and_selected_flight_are_bound_to_drop_confirmation(self):
        prior = t.saved_selection(self.data)
        expected = t.digest(self.source.read_bytes())
        self.source.write_bytes(kmz(marker='synthetic replacement during confirmation'))
        with self.assertRaisesRegex(t.TransferError, 'local KMZ changed'):
            t.transfer(self.source, self.device, self.data, selection=prior, source_sha256=expected)
        t.remember(self.data, t.Slot('DJI', 'TEST-SERIAL', 'Other', SLOT.folder, 2), self.device.data)
        with self.assertRaisesRegex(t.TransferError, 'remembered'):
            t.transfer(self.source, self.device, self.data, selection=prior)
        self.assertFalse(self.device.writes)

    def test_restore_requires_the_confirmed_receipt_and_still_remembered_flight(self):
        result = self.run_transfer()
        prior = t.saved_selection(self.data)
        receipt_id = Path(result['backup']).name
        for selection, identifier in [(prior, None), (prior, 'another'), (None, receipt_id)]:
            with self.assertRaises(t.TransferError):
                t.restore_original(self.device, self.data, selection=selection, receipt_id=identifier)
        t.remember(self.data, t.Slot('DJI', 'TEST-SERIAL', 'Other', SLOT.folder, 2), self.device.data)
        with self.assertRaisesRegex(t.TransferError, 'remembered'):
            t.restore_original(self.device, self.data, selection=prior, receipt_id=receipt_id)
        self.assertEqual(len(self.device.writes), 1)

    def test_user_edit_after_transfer_blocks_restore_and_next_send(self):
        self.run_transfer()
        self.device.data = kmz(marker='synthetic edit in DJI Fly')
        with self.assertRaisesRegex(t.TransferError, 'changed'):
            self.restore()
        with self.assertRaisesRegex(t.TransferError, 'changed'):
            self.run_transfer()
        self.assertEqual(len(self.device.writes), 1)
        self.assertEqual(self.receipt()['status'], 'verified')

    def test_bad_coordinates_refused(self):
        for coords in ['nan,39', '181,39', '-121,91', 'not-a-coordinate']:
            with self.subTest(coords=coords), self.assertRaises(t.TransferError):
                t.validate(kmz(coordinate=coords))

    def test_missing_wpml_refused(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr('doc.kml', '<kml/>')
        with self.assertRaises(t.TransferError):
            t.validate(stream.getvalue())

    def test_xml_entity_refused(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr('wpmz/template.kml', '<!DOCTYPE kml [<!ENTITY x "test">]><kml/>')
            archive.writestr('wpmz/waylines.wpml', '<kml/>')
        with self.assertRaisesRegex(t.TransferError, 'XML declarations'):
            t.validate(stream.getvalue())

    def test_pending_recovery_blocks_new_transfer(self):
        t.save_json(self.data / 'backups/pending/receipt.json', {'status': 'writing'})
        with self.assertRaisesRegex(t.TransferError, 'recovery'):
            self.run_transfer()
        self.assertFalse(self.device.writes)

    def test_restore_original_uses_recorded_slot_and_bytes(self):
        original = self.device.data
        self.run_transfer()
        result = self.restore()
        self.assertEqual(result['status'], 'restored_by_user')
        self.assertEqual(self.device.data, original)
        self.assertEqual(self.device.writes[-1][0], SLOT)

    def test_changed_backup_cannot_be_restored(self):
        result = self.run_transfer()
        (Path(result['backup']) / 'original.kmz').write_bytes(kmz(marker='tampered-test'))
        before = len(self.device.writes)
        with self.assertRaisesRegex(t.TransferError, 'checksum'):
            self.restore()
        self.assertEqual(len(self.device.writes), before)


if __name__ == '__main__':
    unittest.main()
