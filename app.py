#!/usr/bin/env python3
"""Native KDE drag-and-drop transfer window. No web server or login startup."""

from pathlib import Path
import sys

from PyQt6.QtCore import QLockFile, QObject, QThread, QTimer, QUrl, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PyQt6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel,
                            QMainWindow, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from transfer import (DATA, KdeMtp, TransferError, backup_for_restore, digest, read_source,
                      remembered_slot, restore_original, saved_selection, transfer,
                      transaction_lock, validate)


def review_drop(source, backend):
    """Read the remembered destination and bind both files to the upcoming confirmation."""
    selection = saved_selection(DATA)
    _, receipt = backup_for_restore(DATA, selection=selection)
    if receipt and receipt['status'] != 'verified':
        raise TransferError('An unfinished transfer needs recovery. Check it in OpenDronePlanner under Export.')
    slots = [s for s in backend.discover() if s.matches(vars(selection.slot))]
    if len(slots) != 1:
        raise TransferError('The remembered flight is missing or ambiguous. Check it in OpenDronePlanner.')
    saved = backend.read(slots[0])
    if digest(saved) != selection.sha256:
        raise TransferError('The remembered flight changed. Check it again in OpenDronePlanner.')
    previous = validate(saved)
    data, incoming = read_source(source)
    if (previous.aircraft, previous.sub) != (incoming.aircraft, incoming.sub):
        raise TransferError('The two flights use different aircraft profiles. Nothing was changed.')
    return selection, previous, incoming, digest(data)


def destination(slot):
    return f'{slot.device} · {slot.storage}\n{slot.folder}.kmz'


class Work(QObject):
    finished = pyqtSignal(object, str)

    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        try:
            self.finished.emit(self.action(), '')
        except Exception as error:
            self.finished.emit(None, str(error))


class DropArea(QFrame):
    dropped = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName('dropArea')
        layout = QVBoxLayout(self)
        heading = QLabel('Drop your KMZ here')
        heading.setObjectName('dropTitle')
        layout.addWidget(heading)
        layout.addWidget(QLabel('Review the saved flight and confirm before copying.'))
        choose = QPushButton('Choose a KMZ file…')
        choose.clicked.connect(self.choose)
        layout.addWidget(choose)

    def choose(self):
        filename, _ = QFileDialog.getOpenFileName(self, 'Choose a waypoint plan',
                                                str(Path.home() / 'Downloads'), 'DJI flight plans (*.kmz)')
        if filename:
            self.dropped.emit(filename)

    def dragEnterEvent(self, event: QDragEnterEvent):
        urls = event.mimeData().urls()
        if self.isEnabled() and len(urls) == 1 and urls[0].isLocalFile() and urls[0].toLocalFile().lower().endswith('.kmz'):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if self.isEnabled() and len(urls) == 1 and urls[0].isLocalFile():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.dropped.emit(urls[0].toLocalFile())


class Window(QMainWindow):
    def __init__(self, offline=False):
        super().__init__()
        self.setWindowTitle('Waypoint Transfer')
        self.resize(740, 590)
        self.busy = False
        self.confirming = False
        self.offline = offline
        self.thread = None
        self.worker = None
        content = QWidget()
        self.setCentralWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 26, 30, 26)
        layout.setSpacing(17)
        title = QLabel('Waypoint Transfer')
        title.setObjectName('title')
        layout.addWidget(title)
        subtitle = QLabel('OpenDronePlanner → your DJI controller')
        subtitle.setObjectName('subtitle')
        layout.addWidget(subtitle)
        self.connection = QLabel('Looking for a connected DJI controller…')
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        layout.addWidget(self.connection)
        self.drop = DropArea()
        self.drop.dropped.connect(self.send)
        layout.addWidget(self.drop)
        self.status = QLabel('Choose a saved flight in OpenDronePlanner under Export first.\n'
                             'Drop a KMZ here to check the destination before replacing it.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setMinimumHeight(86)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.refresh = QPushButton('Refresh connection')
        self.refresh.clicked.connect(self.scan)
        row.addWidget(self.refresh)
        self.reset = QPushButton('Reset slot choice')
        self.reset.clicked.connect(self.forget_slot)
        row.addWidget(self.reset)
        backups = QPushButton('Open backups')
        backups.clicked.connect(self.open_backups)
        row.addWidget(backups)
        layout.addLayout(row)
        self.restore = QPushButton('Restore original flight from backup')
        self.restore.clicked.connect(self.restore_backup)
        layout.addWidget(self.restore)
        note = QLabel('Copies the flight plan unchanged. Reopen the saved flight in DJI Fly and\n'
                      'check the route, altitude, and end action before flying. The thumbnail may be old.')
        note.setWordWrap(True)
        note.setObjectName('note')
        layout.addWidget(note)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(7000)
        self.timer.timeout.connect(self.scan)
        self.timer.start()
        QTimer.singleShot(0, self.scan)

    def start_work(self, action, callback):
        if self.busy or self.confirming:
            return
        self.busy = True
        self.refresh.setEnabled(False)
        self.reset.setEnabled(False)
        self.restore.setEnabled(False)
        self.drop.setEnabled(False)
        self.thread = QThread()
        self.worker = Work(action)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)

        def finished():
            self.busy = False
            self.refresh.setEnabled(True)
            self.reset.setEnabled(True)
            self.restore.setEnabled(True)
            self.drop.setEnabled(True)
            callback(*self.result)

        self.worker.finished.connect(self.record_result)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.finished.connect(finished)
        self.thread.start()

    @pyqtSlot(object, str)
    def record_result(self, result, error):
        self.result = (result, error)

    def scan(self):
        if self.offline:
            self.connection.setText('Controller access paused for local interface checks.')
            return
        def done(slots, error):
            if error:
                self.connection.setText('Controller unavailable. Unlock it and select USB file transfer, then refresh.')
                self.connection.setToolTip(error)
            elif not slots:
                self.connection.setText('No saved DJI flight found. Connect the controller and save a placeholder flight in DJI Fly.')
            else:
                try:
                    remembered = remembered_slot(DATA)
                except (ValueError, OSError):
                    self.connection.setText('Cannot read the saved flight choice. Check it in OpenDronePlanner.')
                    return
                candidates = [s for s in slots if s.matches(remembered)] if remembered.get('sha256') else []
                if len(candidates) != 1:
                    self.connection.setText('Choose a dedicated saved flight under Export in OpenDronePlanner.')
                    return
                selected, = candidates
                self.connection.setText(f'Remembered flight · {destination(selected)}')
                self.connection.setToolTip('The flight is checked again before each replacement.')
        self.start_work(lambda: KdeMtp().discover(), done)

    def confirm(self, title, detail):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(detail)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        self.confirming = True
        try:
            return box.exec() == QMessageBox.StandardButton.Yes
        finally:
            self.confirming = False

    def send(self, filename: str):
        if self.busy or self.confirming:
            return
        if self.offline:
            self.status.setText('Controller access is paused. No flight was changed.')
            return
        source = Path(filename)
        backend = KdeMtp()
        self.status.setText('Checking the selected flight and local file. Nothing has been copied.')
        self.status.setStyleSheet('')

        def done(result, error):
            if error:
                self.status.setStyleSheet('color: #fda4af;')
                self.status.setText(error)
                return
            self.status.setStyleSheet('color: #86efac;')
            if result['status'] == 'unchanged':
                self.status.setText(f'Already on the controller · {result["waypoints"]} waypoints\n'
                                    'The saved KMZ matches this file byte for byte.')
            else:
                self.status.setText(f'Transferred and verified · {result["waypoints"]} waypoints\n'
                                    f'{Path(filename).name}\nOriginal flight saved in Backups.')
            if result.get('warning'):
                self.status.setText(self.status.text() + '\n' + result['warning'])
            self.scan()

        def reviewed(result, error):
            if error:
                done(None, error)
                return
            selection, previous, incoming, checksum = result
            first = ', '.join(f'{x:.6f}' for x in previous.first)
            if not self.confirm('Back up and replace this flight?',
                    f'{destination(selection.slot)}\n\n'
                    f'Saved flight: {previous.name or "Untitled"} ({previous.waypoints} waypoints)\n'
                    f'First point: {first}\n\n'
                    f'Replace it with {source.name} ({incoming.waypoints} waypoints)?\n'
                    'Close the route in DJI Fly and keep USB connected.'):
                self.status.setText('Canceled. No file was replaced.')
                return
            self.status.setText('Backing up and verifying the copy. Keep USB connected.')
            self.start_work(lambda: transfer(source, backend, DATA, selection=selection,
                                             source_sha256=checksum), done)
        self.start_work(lambda: review_drop(source, backend), reviewed)

    def forget_slot(self):
        if self.offline or self.busy or self.confirming:
            return
        if self.confirm('Reset slot choice', 'Keep all backups and forget the flight choice? '
                        'Choose a flight under Export in OpenDronePlanner before the next drop.'):
            try:
                with transaction_lock(DATA):
                    _, receipt = backup_for_restore(DATA)
                    if receipt and receipt['status'] != 'verified':
                        raise TransferError('Resolve the unfinished transfer before forgetting the flight.')
                    (DATA / 'settings.json').unlink(missing_ok=True)
            except Exception as error:
                QMessageBox.warning(self, 'Could not forget the flight', str(error))
                return
            self.scan()

    def open_backups(self):
        path = DATA / 'backups'
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def restore_backup(self):
        if self.offline or self.busy or self.confirming:
            return
        try:
            selection = saved_selection(DATA)
            path, receipt = backup_for_restore(DATA, selection=selection)
            if not path or not selection.slot.matches(receipt['slot']):
                raise TransferError('No backup for this flight. Check recovery in OpenDronePlanner under Export.')
            receipt_id = path.parent.name
        except Exception as error:
            self.status.setText(str(error))
            return
        if not self.confirm('Restore original flight',
                f'{destination(selection.slot)}\n\nRestore this flight from backup {receipt_id}? '
                'Keep USB connected until verification finishes.'):
            self.status.setText('Canceled. No flight was restored.')
            return
        self.status.setText('Restoring the original flight and checking the copied file…')
        def done(result, error):
            self.status.setStyleSheet('color: #fda4af;' if error else 'color: #86efac;')
            self.status.setText(error or result.get('warning') or 'Original flight restored and verified. Check it in DJI Fly.')
        self.start_work(lambda: restore_original(KdeMtp(), DATA, selection=selection, receipt_id=receipt_id), done)

    def closeEvent(self, event):
        if self.busy or self.confirming:
            self.status.setText('Please wait for the current controller operation to finish before closing.')
            event.ignore()
        else:
            self.timer.stop()
            event.accept()


def main():
    application = QApplication(sys.argv)
    application.setApplicationName('Waypoint Transfer')
    application.setDesktopFileName('waypoint-transfer')
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = QLockFile(str(DATA / 'window.lock'))
    if not lock.tryLock(0):
        QMessageBox.information(None, 'Waypoint Transfer', 'Waypoint Transfer is already open.')
        return 0
    application.setStyleSheet('''
        QMainWindow, QWidget { background: #101b2b; color: #e7eef8; font-size: 14px; }
        QLabel#title { font-size: 30px; font-weight: 700; }
        QLabel#subtitle { color: #9cb7d7; font-size: 17px; }
        QFrame#dropArea { border: 2px dashed #4b87a3; border-radius: 14px; padding: 22px; background: #152b3d; }
        QFrame#dropArea QLabel { background: transparent; border: none; padding: 4px; }
        QLabel#dropTitle { font-size: 25px; font-weight: 600; }
        QPushButton { background: #254760; border: 1px solid #496780; border-radius: 7px; padding: 11px 14px; }
        QPushButton:hover { background: #315c78; }
        QPushButton:disabled { color: #8a99ab; background: #233044; }
        QLabel#note { color: #a4b5ca; font-size: 12px; }
    ''')
    window = Window(offline='--offline' in sys.argv)
    window.show()
    return application.exec()


if __name__ == '__main__':
    sys.exit(main())
