"""Desktop controller setup. Only reviewed, server-side choices can become write targets."""
from dataclasses import asdict
import math
from pathlib import Path
import secrets
import sys
import tempfile
import uuid

from formats import import_file
from planner import GEOD
from transfer import (KdeMtp, Selection, TransferError, backup_for_restore, digest, remember,
                      remembered_slot, restore_original, transaction_lock, transfer, validate)
from windows_controller import WindowsWpd, helper_path


def support():
    if sys.platform == 'win32':
        return 'windows' if helper_path().is_file() else 'missing'
    return 'kde' if sys.platform == 'linux' else 'unsupported'


def transport():
    return WindowsWpd() if sys.platform == 'win32' else KdeMtp()


def unique(slots):
    identities = {(s.serial, s.storage_id, s.folder) for s in slots}
    if len(identities) != len(slots) or len({s.serial for s in slots}) > 1:
        raise TransferError('The saved flights are ambiguous. Connect one controller and check again.')
    return slots


def route_sketch(path):
    """North-up offsets from the first waypoint. Keep geographic vertices off the UI map."""
    if len(path) < 2:
        return None
    offsets = []
    for point in path:
        azimuth, _, distance = GEOD.inv(*path[0], *point)
        if not math.isfinite(azimuth) or not math.isfinite(distance) or distance > 100_000:
            return None
        angle = math.radians(azimuth)
        offsets.append((round(distance * math.sin(angle), 3), round(distance * math.cos(angle), 3)))
    if len(set(offsets)) < 2:
        return None
    return dict(eastNorthM=offsets, lengthM=round(GEOD.line_length(*zip(*path)), 3))


class ControllerSession:
    """Serialized by Service.usb. No scan, mission or device ID is trusted from the UI."""

    def __init__(self, backend, data_dir):
        self.backend = backend
        self.data_dir = data_dir
        self.slots = {}
        self.selection = self.review = self.backup = None

    def _clear(self):
        self.slots = {}
        self.selection = self.review = self.backup = None

    def _backup(self, selection=None):
        path, receipt = backup_for_restore(self.data_dir, selection=selection)
        self.backup = None
        if not path:
            return None
        pending = receipt['status'] != 'verified'
        if not pending and not selection:
            return None
        self.backup = path.parent.name
        return dict(id=self.backup, folder=receipt['slot']['folder'],
                    device=receipt['slot']['device'], storage=receipt['slot']['storage'], pending=pending)

    def scan(self):
        previous = tuple(self.slots.values())
        self._clear()
        backup = self._backup()
        if backup:
            # Discovery omits a missing KMZ. Recovery resolves the exact folder
            # from the durable receipt, even after a restart or a failed rename.
            return dict(state='recovery', slots=[], backup=backup)
        slots = unique(self.backend.discover())
        remembered = remembered_slot(self.data_dir)
        stored = next((s for s in slots if s.matches(remembered)), None)
        self.slots = {secrets.token_hex(16): s for s in slots}
        same_device = bool(previous and slots and previous[0].serial == slots[0].serial)
        before = {(s.storage_id, s.folder) for s in previous}
        entries = [dict(id=key, device=s.device, folder=s.folder, storage=s.storage,
                        added=same_device and (s.storage_id, s.folder) not in before)
                   for key, s in self.slots.items()]
        result = dict(slots=entries, state='missing' if remembered else 'choose')
        if not slots and getattr(self.backend, 'empty_reason', None):
            result['emptyReason'] = self.backend.empty_reason
        if stored:
            key = next(key for key, slot in self.slots.items() if slot == stored)
            result.update(self.inspect(key))
        return result

    def inspect(self, key):
        self.selection = self.review = self.backup = None
        slot = self.slots.get(key)
        if not slot:
            raise TransferError('Check the controller and choose a saved flight again.')
        saved = remembered_slot(self.data_dir)
        if saved and not slot.matches(saved):
            raise TransferError('Forget the previous choice before selecting another flight.')
        content = self.backend.read(slot)
        selection = Selection(slot, digest(content))
        if saved.get('sha256') and not selection.matches(saved):
            # An unrelated or damaged replacement must not strand the user
            # behind a parse error with no way to forget the old selection.
            return dict(state='changed', detail=None, backup=None)
        check = validate(content, include_path=True)
        if selection.matches(saved):
            state = 'ready'
        else:
            state = 'review'
        self.review = secrets.token_hex(16)
        self.selection = selection
        detail = asdict(check)
        detail['sketch'] = route_sketch(detail.pop('path'))
        return dict(state=state, detail=dict(id=key, review=self.review, **detail),
                    backup=self._backup(selection if state == 'ready' else None))

    def _reviewed(self, review):
        if not self.selection or not review or review != self.review:
            raise TransferError('Review the saved flight again before continuing.')
        return self.selection

    def _current(self, selection):
        slots = unique(self.backend.discover())
        if not any(slot.matches(asdict(selection.slot)) for slot in slots):
            raise TransferError('The selected controller, storage or flight is missing. Check USB and scan again.')
        content = self.backend.read(selection.slot)
        if digest(content) != selection.sha256:
            raise TransferError('The flight changed since the review. Check the controller again.')
        return content

    def pair(self, review):
        selection = self._reviewed(review)
        with transaction_lock(self.data_dir):
            if self._backup():
                raise TransferError('Restore the unfinished transfer before choosing a flight.')
            saved = remembered_slot(self.data_dir)
            if saved and (not selection.slot.matches(saved) or
                          ('sha256' in saved and not selection.matches(saved))):
                raise TransferError('Forget the previous choice before selecting another flight.')
            content = self._current(selection)
            remember(self.data_dir, selection.slot, content)
            return dict(state='ready', backup=self._backup(selection))

    def profile(self, review):
        selection = self._reviewed(review)
        if not selection.matches(remembered_slot(self.data_dir)):
            raise TransferError('Choose the saved flight before loading its aircraft profile.')
        data = self._current(selection)
        profile = import_file('placeholder.kmz', data)['profile']
        if not profile or not profile.get('aircraft'):
            raise TransferError('This saved flight has no usable DJI aircraft profile.')
        return profile

    def send(self, review, content):
        selection = self._reviewed(review)
        self._clear()
        # The verified transaction retains only its own private backup pair.
        with tempfile.TemporaryDirectory(prefix='odp-export-') as folder:
            source = Path(folder) / 'mission.kmz'
            source.write_bytes(content)
            receipt = transfer(source, self.backend, self.data_dir, selection=selection)
        return {k: receipt[k] for k in ('status', 'waypoints', 'sha256', 'warning') if k in receipt}

    def restore(self, receipt_id):
        if not self.backup or self.backup != receipt_id:
            raise TransferError('Check the controller and review the backup before restoring.')
        selection = self.selection
        self._clear()
        result = restore_original(self.backend, self.data_dir, selection=selection, receipt_id=receipt_id)
        return dict(status=result['status'], warning=result.get('warning'))

    def reset(self):
        with transaction_lock(self.data_dir):
            if self._backup():
                raise TransferError('Restore the unfinished transfer before forgetting this flight.')
            path = self.data_dir / 'settings.json'
            if path.exists():
                path.rename(self.data_dir / ('settings-' + uuid.uuid4().hex + '.previous'))
            self._clear()
            return dict(reset=True)
