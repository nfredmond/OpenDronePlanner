"""Synthetic DJI Fly placeholders and an in-memory Windows helper. Never enumerate USB."""
from dataclasses import asdict, replace
import base64
import io
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

import controller
import formats
import planner
import server
import test_planner
import transfer as t
from windows_controller import WindowsWpd

SLOT = t.Slot('DJI Synthetic', 'SYNTHETIC-SERIAL', 'Synthetic internal storage',
              '11111111-1111-1111-1111-111111111111', 'SYNTHETIC-STORAGE')
SECOND = replace(SLOT, folder='22222222-2222-2222-2222-222222222222')


def example(name='Synthetic placeholder'):
    mission = planner.generate(test_planner.mission())
    mission['name'] = name
    mission['points'] = mission['points'][:3]
    return mission


class SyntheticWindows(WindowsWpd):
    """Exercise the production binary framing with a simulated remote filesystem."""
    def __init__(self):
        self.files = {SLOT: formats.export_kmz(example())}
        self.calls = []
        self.writes = []
        self.proofs = {}
        self.fault = None

    def _run(self, mode, body=b''):
        self.calls.append(mode)
        if mode == 'discover':
            return json.dumps([asdict(s) for s, data in self.files.items() if data is not None]).encode()
        stream = io.BytesIO(body)
        serial, storage, folder, expected, data = [
            stream.read(struct.unpack('<I', stream.read(4))[0]) for _ in range(5)]
        if mode != 'read':
            transaction = stream.read(struct.unpack('<I', stream.read(4))[0]).decode('ascii')
            if not t.UUID.fullmatch(transaction):
                raise AssertionError('Missing transaction')
        if stream.read():
            raise AssertionError('Unexpected bytes in request')
        slots = [s for s in self.files if (s.serial, s.storage_id, s.folder) ==
                 (serial.decode(), storage.decode(), folder.decode())]
        if len(slots) != 1:
            raise t.TransferError('Synthetic controller disconnected')
        slot, = slots
        current = self.files[slot]
        if mode == 'proof':
            if current is not None or (slot, transaction) not in self.proofs:
                raise t.TransferError('Synthetic rollback copy missing')
            return self.proofs[slot, transaction]
        if mode == 'read':
            if expected or data:
                raise AssertionError('Read must not include writable data')
            if self.writes and self.fault == 'disconnect':
                raise t.TransferError('Synthetic disconnect')
            if current is None:
                raise t.MissingFlight('Synthetic confirmed missing KMZ')
            return current
        if mode == 'replace' and self.fault in ('deleted', 'unconfirmed-deletion'):
            self.files[slot] = None
            if self.fault == 'deleted':
                raise t.UnchangedFlight('Synthetic rejected prior deletion')
            raise t.TransferError('Synthetic read interrupted')
        if mode == 'repair':
            if current is not None:
                raise t.TransferError('Synthetic flight exists')
            current = self.proofs.get((slot, transaction))
        if not data or not expected or current != expected:
            raise t.TransferError('Synthetic precondition failed')
        self.writes.append((mode, slot, expected, data))
        self.files[slot] = data
        if mode == 'replace' and self.fault:
            if self.fault == 'missing':
                self.files[slot] = None
                self.proofs[slot, transaction] = current
            if self.fault == 'cleanup':
                self.proofs[slot, transaction] = current
                return b'CLEANUP'
            if self.fault == 'edited':
                self.files[slot] = b'synthetic foreign edit'
            raise t.TransferError('Synthetic uncertain write')
        return b'OK'


class ControllerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.usb = SyntheticWindows()
        self.session = controller.ControllerSession(self.usb, self.root)
        self.original = self.usb.files[SLOT]
        self.incoming = formats.export_kmz(example('Synthetic mission for testing'))

    def choose(self, slot=SLOT):
        scan = self.session.scan()
        key = next(s['id'] for s in scan['slots'] if s['folder'] == slot.folder)
        detail = self.session.inspect(key)['detail']
        self.session.pair(detail['review'])
        return detail['review']

    def test_empty_windows_scans_preserve_pairing_and_invalidate_review(self):
        with patch.object(self.usb, '_run', return_value=b'{"empty":"no-device"}'):
            self.assertEqual(self.session.scan(), dict(state='choose', slots=[], emptyReason='no-device'))
        review = self.choose()
        saved = t.remembered_slot(self.root)
        for reason in ('no-device', 'no-storage', 'no-folder', 'no-flight'):
            with self.subTest(reason=reason), patch.object(
                    self.usb, '_run', return_value=json.dumps({'empty': reason}).encode()) as run:
                self.assertEqual(self.session.scan(), dict(state='missing', slots=[], emptyReason=reason))
                with self.assertRaisesRegex(t.TransferError, 'Review'):
                    self.session.send(review, self.incoming)
                run.assert_called_once_with('discover')
                self.assertEqual(t.remembered_slot(self.root), saved)
        scan = self.session.scan()
        self.assertNotIn('emptyReason', scan)
        self.assertEqual(scan['state'], 'ready')
        self.assertFalse(scan['slots'][0]['added'])
        self.assertFalse(self.usb.writes)

    def test_identify_new_flight_then_reconnect_without_browsing(self):
        self.assertEqual(self.session.scan()['state'], 'choose')
        self.assertEqual(self.usb.calls, ['discover'])
        self.usb.files[SECOND] = formats.export_kmz(example('Synthetic new slot'))
        results = self.session.scan()
        self.assertNotIn(SLOT.serial, json.dumps(results))
        self.assertNotIn(SLOT.storage_id, json.dumps(results))
        added, = [s for s in results['slots'] if s['added']]
        self.assertEqual(added['folder'], SECOND.folder)
        detail = self.session.inspect(added['id'])['detail']
        self.assertEqual((detail['name'], detail['waypoints']), ('Synthetic new slot', 3))
        self.assertEqual(detail['aircraft'], '67')
        self.assertTrue(detail['first'])
        self.assertNotIn('path', detail)
        self.assertEqual(len(detail['sketch']['eastNorthM']), detail['waypoints'])
        self.assertEqual(detail['sketch']['eastNorthM'][0], (0, 0))
        self.assertAlmostEqual(detail['sketch']['lengthM'], 24.67, places=2)
        self.assertLess(detail['sketch']['eastNorthM'][-1][1], 0)
        self.assertFalse((self.root / 'settings.json').exists())
        self.session.pair(detail['review'])
        self.assertEqual(self.session.profile(detail['review'])['aircraft'], '67')
        self.assertFalse(self.usb.writes)
        self.session = controller.ControllerSession(self.usb, self.root)
        scan = self.session.scan()
        self.assertEqual(scan['state'], 'ready')
        self.assertEqual(scan['detail']['name'], 'Synthetic new slot')
        self.assertEqual(self.session.send(scan['detail']['review'], self.incoming)['status'], 'verified')
        self.assertEqual(self.usb.files, {SLOT: self.original, SECOND: self.incoming})
        self.assertEqual(self.usb.writes[0][1], SECOND)
        self.assertEqual(self.session.scan()['state'], 'ready')

    def test_sketch_preserves_order_and_scale_across_the_date_line(self):
        one = (179.9999, 0)
        two = (-179.9999, 0)
        three = (-179.9999, .0001)
        shape = controller.route_sketch([one, two, three])
        start, east, north = shape['eastNorthM']
        self.assertEqual(start, (0, 0))
        self.assertAlmostEqual(east[0], 22.264, places=3)
        self.assertEqual(east[1], 0)
        self.assertAlmostEqual(north[0], east[0], places=3)
        self.assertAlmostEqual(north[1], 11.057, places=3)
        self.assertAlmostEqual(shape['lengthM'], 33.321, places=3)
        self.assertIsNone(controller.route_sketch([one, one]))
        self.assertIsNone(controller.route_sketch([one, (0, 0)]))
        self.assertIsNone(controller.route_sketch([]))

    def test_ambiguous_or_unordered_waylines_never_show_a_partial_sketch(self):
        self.assertFalse(t.validate(self.original).path)
        index = b'<wpml:index>1</wpml:index>'
        for before, after in ((index, b''), (index, index+index), (index, index.replace(b'>1<', b'>2<')),
                              (b'</Placemark>', b'</Placemark></Folder><Folder>')):
            data = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.original)) as source, zipfile.ZipFile(data, 'w') as out:
                for path in source.namelist():
                    raw = source.read(path)
                    if path.endswith('.wpml'):
                        self.assertIn(before, raw)
                        raw = raw.replace(before, after, 1)
                    out.writestr(path, raw)
            self.usb.files[SLOT] = data.getvalue()
            detail = self.session.inspect(self.session.scan()['slots'][0]['id'])['detail']
            self.assertEqual(detail['waypoints'], 3)
            self.assertIsNone(detail['sketch'])
            self.assertFalse(self.usb.writes)

    def test_never_guess_or_reuse_a_superseded_review(self):
        self.usb.files[SECOND] = self.original
        result = self.session.scan()
        with self.assertRaises(t.TransferError):
            self.session.send(None, self.incoming)
        with self.assertRaises(t.TransferError):
            self.session.inspect(SLOT.folder)
        first = self.session.inspect(result['slots'][0]['id'])
        second = self.session.inspect(result['slots'][1]['id'])
        with self.assertRaises(t.TransferError):
            self.session.pair(first['detail']['review'])
        with self.assertRaises(t.TransferError):
            self.session.send(second['detail']['review'], self.incoming)
        with self.assertRaises(t.TransferError):
            self.session.inspect(result['slots'][1]['id'])
        self.assertFalse(self.usb.writes)

    def test_cannot_pair_a_different_file_after_preview(self):
        choice = self.session.scan()['slots'][0]
        detail = self.session.inspect(choice['id'])['detail']
        self.usb.files[SLOT] = self.incoming
        with self.assertRaisesRegex(t.TransferError, 'changed'):
            self.session.pair(detail['review'])
        self.assertFalse((self.root / 'settings.json').exists())
        self.assertFalse(self.usb.writes)

    def test_never_send_to_a_different_device_storage_or_folder(self):
        for other in (replace(SLOT, serial='SYNTHETIC-2'), replace(SLOT, storage_id='SYNTHETIC-2'), SECOND):
            with self.subTest(change=other):
                self.usb.files = {SLOT: self.original}
                review = self.choose()
                self.usb.files = {other: self.original}
                with self.assertRaisesRegex(t.TransferError, 'remembered'):
                    self.session.send(review, self.incoming)
                self.assertEqual(self.session.scan()['state'], 'missing')
                self.assertFalse(self.usb.writes)
                self.session.reset()

    def test_changed_content_requires_forget_and_a_new_choice(self):
        review = self.choose()
        self.usb.files[SLOT] = self.incoming
        with self.assertRaisesRegex(t.TransferError, 'changed'):
            self.session.send(review, self.original)
        result = self.session.scan()
        self.assertEqual(result['state'], 'changed')
        self.assertIsNone(result['detail'])
        with self.assertRaises(t.TransferError):
            self.session.pair(review)
        self.usb.files[SLOT] = b'broken synthetic edited file'
        self.assertEqual(self.session.scan()['state'], 'changed')
        self.session.reset()
        self.assertEqual(self.session.scan()['state'], 'choose')
        self.assertFalse(self.usb.writes)

    def test_profile_and_route_must_match_including_submodel(self):
        edited = example()
        edited['profile']['config'] = edited['profile']['config'].replace('>0</wpml:droneSub', '>1</wpml:droneSub')
        with self.assertRaisesRegex(t.TransferError, 'aircraft'):
            self.session.send(self.choose(), formats.export_kmz(edited))
        self.assertFalse(self.usb.writes)
        with zipfile.ZipFile(io.BytesIO(self.original)) as source:
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w') as z:
                for path in source.namelist():
                    data = source.read(path)
                    z.writestr(path, data.replace(b'>67<', b'>68<') if path.endswith('.kml') else data)
        with self.assertRaisesRegex(t.TransferError, 'aircraft'):
            t.validate(out.getvalue())

    def test_template_only_submodel_is_not_lost(self):
        def template_only(value):
            out = io.BytesIO()
            tag = b'<wpml:droneSubEnumValue>0</wpml:droneSubEnumValue>'
            with zipfile.ZipFile(io.BytesIO(self.original)) as source, zipfile.ZipFile(out, 'w') as z:
                for path in source.namelist():
                    row = tag.replace(b'>0<', b'>' + value + b'<') if path.endswith('.kml') else b''
                    z.writestr(path, source.read(path).replace(tag, row))
            return out.getvalue()
        self.usb.files[SLOT] = template_only(b'2')
        self.assertEqual(t.validate(self.usb.files[SLOT]).sub, '2')
        m = example('Synthetic with preserved submodel')
        review = self.choose()
        m['profile'] = self.session.profile(review)
        self.assertEqual(m['profile']['sub'], '2')
        exported = formats.export_kmz(m)
        self.assertEqual(t.validate(exported).sub, '2')
        with self.assertRaisesRegex(t.TransferError, 'aircraft'):
            self.session.send(review, template_only(b'3'))
        self.assertFalse(self.usb.writes)
        self.assertEqual(self.session.send(self.choose(), exported)['status'], 'verified')

    def test_verified_pair_and_restore_with_two_same_second_transfers(self):
        self.session.send(self.choose(), self.incoming)
        before = self.session.scan()
        newer = formats.export_kmz(example('Synthetic second mission'))
        self.session.send(before['detail']['review'], newer)
        scan = self.session.scan()
        with self.assertRaises(t.TransferError):
            self.session.restore(before['backup']['id'])
        self.session.restore(scan['backup']['id'])
        self.assertEqual(self.usb.files[SLOT], self.incoming)
        self.assertEqual(self.session.scan()['state'], 'ready')
        self.assertEqual(self.usb.writes[-1], ('recover', SLOT, newer, self.incoming))
        self.assertEqual(self.session.send(self.session.review, self.incoming)['status'], 'unchanged')
        self.assertEqual(len(self.usb.writes), 3)

    def test_reconnect_keeps_identical_flights_and_their_backups_on_separate_storage(self):
        card = replace(SLOT, storage='Synthetic SD card', storage_id='SYNTHETIC-CARD')
        self.usb.files[card] = self.original

        def reopen():
            self.session = controller.ControllerSession(self.usb, self.root)
            return self.session.scan()

        def select(slot):
            scan = reopen()
            self.assertEqual(scan['state'], 'choose')
            key, = [s['id'] for s in scan['slots'] if s['storage'] == slot.storage]
            review = self.session.inspect(key)['detail']['review']
            self.session.pair(review)

        select(SLOT)
        del self.usb.files[SLOT]
        self.assertEqual(reopen()['state'], 'missing')
        self.assertFalse(self.usb.writes)
        self.usb.files[SLOT] = self.original
        second = formats.export_kmz(example('Synthetic second plan'))
        for data in (self.incoming, second):
            scan = reopen()
            self.assertEqual(scan['state'], 'ready')
            self.assertEqual(self.session.send(scan['detail']['review'], data)['status'], 'verified')
            self.assertEqual(self.usb.files, {SLOT: data, card: self.original})

        # Even a byte-for-byte copy under the same filename has no backup on the card.
        self.session.reset()
        self.usb.files[card] = second
        select(card)
        self.assertIsNone(reopen()['backup'])
        self.session.reset()
        select(SLOT)
        for expected in (self.incoming, self.original):
            scan = reopen()
            self.session.restore(scan['backup']['id'])
            self.assertEqual(self.usb.files, {SLOT: expected, card: second})
        self.assertIsNone(reopen()['backup'])
        self.assertEqual([slot for _, slot, *_ in self.usb.writes], [SLOT] * 4)

    def test_interrupted_write_can_recover_a_verified_incoming_or_confirmed_missing_file(self):
        for fault in ('missing', 'renamed'):
            with self.subTest(fault=fault):
                self.usb.fault = fault
                with self.assertRaisesRegex(t.TransferError, 'intact and verified'):
                    self.session.send(self.choose(), self.incoming)
                self.assertEqual(self.usb.files[SLOT], self.original)
                self.assertEqual(self.usb.writes[-1][2], self.original if fault == 'missing' else self.incoming)

    def test_rejection_or_disappearance_without_proof_never_recreates_flight(self):
        for fault in ('deleted', 'unconfirmed-deletion'):
            with self.subTest(fault=fault):
                self.usb.files[SLOT] = self.original
                self.usb.fault = fault
                with self.assertRaises(t.TransferError):
                    self.session.send(self.choose(), self.incoming)
                self.assertIsNone(self.usb.files[SLOT])
                self.assertFalse(self.usb.writes)
                self.assertNotIn('repair', self.usb.calls)
                self.assertEqual(self.session.scan()['state'], 'missing' if fault=='deleted' else 'recovery')

    def test_cleanup_warning_keeps_independently_verified_replacement(self):
        self.usb.fault = 'cleanup'
        receipt = self.session.send(self.choose(), self.incoming)
        self.assertEqual(receipt['status'], 'verified')
        self.assertIn('temporary backup', receipt['warning'])
        self.assertEqual(self.usb.files[SLOT], self.incoming)
        self.assertEqual(len(self.usb.writes), 1)

    def test_stale_cleanup_copy_never_authorizes_a_new_restore(self):
        self.usb.fault = 'cleanup'
        self.session.send(self.choose(), self.incoming)
        scan = self.session.scan()
        self.usb.files[SLOT] = None
        with self.assertRaises(t.MissingFlight):
            self.session.restore(scan['backup']['id'])
        self.assertNotIn('proof', self.usb.calls)
        self.assertNotIn('repair', self.usb.calls)
        self.assertEqual(t.backup_for_restore(self.root)[1]['status'], 'verified')
        self.assertEqual(self.session.scan()['state'], 'missing')
        self.session.reset()

    def test_rejected_restore_uses_new_transaction_and_keeps_prior_receipt(self):
        self.usb.fault = 'cleanup'
        self.session.send(self.choose(), self.incoming)
        scan = self.session.scan()
        path, prior = t.backup_for_restore(self.root)
        def reject(slot, before, after, *, transaction, **kw):
            self.assertNotEqual(prior['transaction'], transaction)
            self.assertEqual(t.read_json(path)['transaction'], transaction)
            self.usb.files[slot] = None
            raise t.UnchangedFlight('Synthetic deletion during staging')
        with patch.object(self.usb, 'compare_write', side_effect=reject):
            with self.assertRaises(t.UnchangedFlight):
                self.session.restore(scan['backup']['id'])
        self.assertEqual(t.read_json(path), prior)
        self.assertEqual(len(self.usb.writes), 1)
        self.session.reset()

    def test_an_uncertain_restore_stays_pending(self):
        self.session.send(self.choose(), self.incoming)
        scan = self.session.scan()
        with patch.object(self.usb, 'compare_write', side_effect=t.TransferError('Synthetic timed out')):
            with self.assertRaisesRegex(t.TransferError, 'timed out'):
                self.session.restore(scan['backup']['id'])
        self.assertEqual(self.session.scan()['state'], 'recovery')
        with self.assertRaisesRegex(t.TransferError, 'unfinished'):
            self.session.reset()

    def test_interrupted_write_cannot_overwrite_unrecognized_bytes(self):
        self.usb.fault = 'edited'
        with self.assertRaisesRegex(t.TransferError, 'Do not use'):
            self.session.send(self.choose(), self.incoming)
        result = self.session.scan()
        self.assertEqual(result['state'], 'recovery')
        with self.assertRaisesRegex(t.TransferError, 'other edits'):
            self.session.restore(result['backup']['id'])
        self.assertEqual(self.usb.files[SLOT], b'synthetic foreign edit')
        self.assertEqual(len(self.usb.writes), 1)

    def test_disconnect_preserves_backup_and_blocks_reset_until_recovery(self):
        self.usb.fault = 'disconnect'
        with self.assertRaisesRegex(t.TransferError, 'Do not use'):
            self.session.send(self.choose(), self.incoming)
        self.assertEqual(len(self.usb.writes), 1)
        self.session = controller.ControllerSession(self.usb, self.root)
        with self.assertRaises(t.TransferError):
            self.session.reset()
        result = self.session.scan()
        self.assertTrue(result['backup']['pending'])
        self.usb.fault = None
        self.session.restore(result['backup']['id'])
        self.assertEqual(self.usb.files[SLOT], self.original)
        self.assertEqual(self.session.scan()['state'], 'ready')

    def test_invalid_and_ambiguous_discovery_and_helper_responses(self):
        for entries in ([asdict(SLOT)] * 2, [{**asdict(SLOT), 'storage_id': 0}],
                        [{**asdict(SLOT), 'folder': '../synthetic'}], 'invalid',
                        {'empty': 'unknown'}, {'empty': 'no-folder', 'slots': [asdict(SLOT)]}):
            with patch.object(self.usb, '_run', return_value=json.dumps(entries).encode()):
                with self.assertRaises(t.TransferError):
                    self.usb.discover()
        with patch.object(self.usb, '_run', return_value=b''):
            with self.assertRaises(t.TransferError):
                self.usb.read(SLOT)
            with self.assertRaises(t.TransferError):
                self.usb.compare_write(SLOT, self.original, self.incoming, transaction=SECOND.folder)
        with self.assertRaises(t.TransferError):
            self.usb.compare_write(SLOT, b'', self.incoming, transaction=SECOND.folder)

    def test_helper_errors_distinguish_absence_from_unavailable_storage(self):
        with patch('windows_controller.helper_path', return_value=Path(__file__)), \
             patch('windows_controller.subprocess.run') as run:
            run.return_value.stdout = b''
            run.return_value.returncode = 3
            with self.assertRaises(t.MissingFlight):
                WindowsWpd().read(SLOT)
            self.assertNotIn(SLOT.serial, str(run.call_args.args))
            self.assertNotIn(SLOT.folder, str(run.call_args.args))
            run.return_value.returncode = 1
            with self.assertRaises(t.TransferError) as error:
                WindowsWpd().read(SLOT)
            self.assertNotIsInstance(error.exception, t.MissingFlight)
            run.return_value.returncode = 4
            for mode in ('replace', 'recover', 'repair'):
                with self.subTest(mode=mode), self.assertRaises(t.UnchangedFlight):
                    WindowsWpd()._run(mode)


class ControllerApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.usb = SyntheticWindows()
        for target, value in [('server.DATA', self.root), ('server.TRANSFER_DATA', self.root/'usb'),
                              ('controller.transport', lambda: self.usb)]:
            self.enterContext(patch(target, value))
        self.service = server.start()
        self.addCleanup(self.service.server_close)
        self.addCleanup(self.service.shutdown)

    def request(self, endpoint, body=None):
        encoded = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.service.origin+'/api/'+endpoint, data=encoded,
                                     headers={'X-ODP-Token': self.service.token})
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)

    def job(self, path, **body):
        job = self.request(path, body)['job']
        self.service.jobs[job].result(timeout=5)
        result = self.request('job/'+job)['result']
        self.assertNotIn(SLOT.serial, json.dumps(result))
        self.assertNotIn(SLOT.storage_id, json.dumps(result))
        return result

    def test_real_loopback_endpoints_with_simulated_controller(self):
        slot = self.job('controller')['slots'][0]['id']
        review = self.job('controller', slot=slot)['detail']['review']
        self.job('remember-slot', review=review)
        self.assertEqual(self.job('controller-profile', review=review), self.request('profile'))
        self.assertFalse(self.usb.writes)
        self.assertFalse((self.root/'draft.json').exists())
        sent = self.job('transfer', review=review, mission=example('Synthetic planned'), original=False)
        self.assertEqual(sent['status'], 'verified')
        scan = self.job('controller')
        self.job('restore', backup=scan['backup']['id'])
        other = formats.export_kmz(example('Synthetic original'))
        self.job('transfer', review=self.job('controller')['detail']['review'],
                 mission=dict(sourceOriginal=base64.b64encode(other).decode()), original=True)
        self.assertEqual(self.usb.files[SLOT], other)
        self.assertTrue(self.request('reset-slot', {})['reset'])
        self.assertEqual(self.job('controller')['state'], 'choose')
        self.assertTrue(list((self.root/'usb/backups').glob('*/original.kmz')))

    def test_pending_or_running_job_blocks_a_second_request(self):
        wait = threading.Event()
        try:
            job = self.service.usb(lambda: wait.wait(3), background=True)
            with self.assertRaisesRegex(ValueError, 'busy'):
                self.service.usb(self.fail)
            self.assertTrue(self.service.usb_lock.locked())
        finally:
            wait.set()
        self.service.jobs[job['job']].result(timeout=5)
        self.assertFalse(self.service.usb_lock.locked())
