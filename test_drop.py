"""Exercise native Qt drop events without contacting the controller."""

import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'

import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from PyQt6.QtWidgets import QApplication
from app import DropArea, Window
from test_transfer import FakeDevice, SLOT, kmz
import transfer


class DropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication([])

    def test_drop_is_always_a_copy_and_emits_local_filename(self):
        area = DropArea()
        received = []
        area.dropped.connect(received.append)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile('/tmp/synthetic-test.kmz')])
        actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
        enter = QDragEnterEvent(QPoint(2, 2), actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        enter.setDropAction(Qt.DropAction.MoveAction)
        area.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        self.assertEqual(enter.dropAction(), Qt.DropAction.CopyAction)
        drop = QDropEvent(QPointF(2, 2), actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        drop.setDropAction(Qt.DropAction.MoveAction)
        area.dropEvent(drop)
        self.assertEqual(drop.dropAction(), Qt.DropAction.CopyAction)
        self.assertEqual(received, ['/tmp/synthetic-test.kmz'])

    def test_remote_and_multiple_files_are_rejected(self):
        area = DropArea()
        for urls in [[QUrl('https://example.com/test.kmz')],
                     [QUrl.fromLocalFile('/tmp/a.kmz'), QUrl.fromLocalFile('/tmp/b.kmz')]]:
            mime = QMimeData()
            mime.setUrls(urls)
            event = QDragEnterEvent(QPoint(2, 2), Qt.DropAction.CopyAction, mime,
                                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            area.dragEnterEvent(event)
            self.assertFalse(event.isAccepted())

    def synthetic_window(self):
        data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('app.DATA', data))
        device = FakeDevice()
        self.enterContext(patch('app.KdeMtp', return_value=device))
        with patch('app.QTimer'):
            window = Window()
        self.addCleanup(window.close)
        def immediate(action, callback):
            try:
                result = action()
            except Exception as error:
                callback(None, str(error))
            else:
                callback(result, '')
        window.start_work = immediate
        source = data / 'synthetic-dropped.kmz'
        source.write_bytes(kmz(marker='synthetic incoming'))
        return data, device, window, source

    def test_no_automatic_send_after_dropping_a_file(self):
        data, device, window, source = self.synthetic_window()
        with patch.object(window, 'confirm', return_value=False) as confirm:
            window.send(str(source))
            confirm.assert_not_called()
            self.assertIn('Choose', window.status.text())
            transfer.remember(data, SLOT, device.data)
            window.send(str(source))
            confirm.assert_called_once()
            text = confirm.call_args.args[1]
            for expected in (SLOT.device, SLOT.storage, SLOT.folder, source.name, 'original-test'):
                self.assertIn(expected, text)
            self.assertIn('Canceled', window.status.text())
        self.assertFalse(device.writes)

    def test_recheck_file_after_confirmation(self):
        data, device, window, source = self.synthetic_window()
        transfer.remember(data, SLOT, device.data)
        def changed(*args):
            source.write_bytes(kmz(marker='synthetic third file'))
            return True
        with patch.object(window, 'confirm', side_effect=changed):
            window.send(str(source))
        self.assertIn('changed', window.status.text())
        self.assertFalse(device.writes)

    def test_confirmed_send_and_restore_are_bound_to_the_selected_flight(self):
        data, device, window, source = self.synthetic_window()
        original = device.data
        transfer.remember(data, SLOT, original)
        with patch.object(window, 'confirm', return_value=True) as confirm:
            window.send(str(source))
            self.assertEqual(device.data, source.read_bytes())
            verified = transfer.remembered_slot(data)
            other = transfer.Slot(SLOT.device, SLOT.serial, 'Other', SLOT.folder, 2)
            transfer.remember(data, other, device.data)
            window.restore_backup()
            self.assertIn('No backup for this flight', window.status.text())
            self.assertEqual(len(device.writes), 1)
            transfer.save_json(data / 'settings.json', verified)
            confirm.return_value = False
            window.restore_backup()
            self.assertEqual(len(device.writes), 1)
            path, _ = transfer.backup_for_restore(data)
            self.assertIn(path.parent.name, confirm.call_args.args[1])
            self.assertIn(SLOT.folder, confirm.call_args.args[1])
            confirm.return_value = True
            window.restore_backup()
            self.assertEqual(device.data, original)
            self.assertEqual(len(device.writes), 2)

    def test_pending_receipt_blocks_forgetting_the_flight(self):
        data, device, window, _ = self.synthetic_window()
        transfer.remember(data, SLOT, device.data)
        transfer.save_json(data / 'backups/synthetic/receipt.json', {'status': 'writing'})
        with patch.object(window, 'confirm', return_value=True), patch('app.QMessageBox.warning') as alert:
            window.forget_slot()
            alert.assert_called_once()
        self.assertEqual(transfer.saved_selection(data).slot, SLOT)


if __name__ == '__main__':
    unittest.main()
