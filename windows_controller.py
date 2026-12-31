"""Bounded calls to the app's Windows Portable Devices helper. No drive letters or shell."""
import json
from pathlib import Path
import struct
import subprocess
import sys

from transfer import MAX_FILE, UUID, CLEANUP_WARNING, Slot, TransferError, MissingFlight, UnchangedFlight


def helper_path():
    root = Path(__file__).resolve().parent
    if not getattr(sys, 'frozen', False):
        root = root / 'build/desktop-resources'
    return root / 'odp-wpd.exe'


def _identifier(value):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise TransferError('The controller did not report a usable identity.')
    encoded = value.encode('utf-8')
    if len(encoded) > 4096:
        raise TransferError('The controller identity is too long.')
    return encoded


def _encode(slot, expected=b'', replacement=b'', transaction=None):
    if not UUID.fullmatch(slot.folder) or max(len(expected), len(replacement)) > MAX_FILE:
        raise TransferError('Invalid controller file or folder.')
    fields = (_identifier(slot.serial), _identifier(slot.storage_id), slot.folder.encode('ascii'),
              expected, replacement)
    if transaction is not None:
        if not UUID.fullmatch(transaction):
            raise TransferError('The transfer reference is invalid.')
        fields += (transaction.encode('ascii'),)
    return b''.join(struct.pack('<I', len(value)) + value for value in fields)


class WindowsWpd:
    """Use stdin for identity and file bytes. The helper accepts no remote paths."""

    empty_reason = None

    def _run(self, mode, body=b''):
        exe = helper_path()
        if not exe.is_file():
            raise TransferError('The Windows controller helper is missing. Use a desktop build with USB support.')
        try:
            result = subprocess.run([str(exe), mode], input=body, capture_output=True, timeout=180,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired) as error:
            raise TransferError('Windows could not finish the USB operation. Check the cable and controller.') from error
        if mode == 'read' and result.returncode == 3 and not result.stdout:
            raise MissingFlight('The saved KMZ is missing from the matched controller folder.')
        if mode in ('replace', 'recover', 'repair') and result.returncode == 4 and not result.stdout:
            raise UnchangedFlight('Windows could not confirm the original flight. Nothing was replaced. Check again.')
        if result.returncode:
            raise TransferError('Windows could not verify the controller or file. Connect one unlocked DJI '
                                'controller in USB file transfer mode. Some drivers restrict access or renaming.')
        return result.stdout

    def discover(self):
        self.empty_reason = None
        try:
            entries = json.loads(self._run('discover').decode('utf-8'))
            if (isinstance(entries, dict) and set(entries) == {'empty'}
                    and entries['empty'] in ('no-device', 'no-storage', 'no-folder', 'no-flight')):
                self.empty_reason = entries['empty']
                return []
            if not isinstance(entries, list):
                raise ValueError()
            slots = [Slot(**entry) for entry in entries]
            for slot in slots:
                _encode(slot)
                _identifier(slot.device)
                _identifier(slot.storage)
            if len({s.serial for s in slots}) > 1 or len({(s.storage_id, s.folder) for s in slots}) != len(slots):
                raise ValueError()
            return sorted(slots, key=lambda s: (s.storage_id, s.folder))
        except (TypeError, ValueError) as error:
            raise TransferError('Windows returned an incomplete or ambiguous list of saved flights.') from error

    def read(self, slot, *, proof=None):
        content = self._run('proof' if proof else 'read', _encode(slot, transaction=proof))
        if not 0 < len(content) <= MAX_FILE:
            raise TransferError('The saved KMZ is empty or exceeds the 20 MB transfer limit.')
        return content

    def compare_write(self, slot, expected, replacement, *, transaction, recover=False, repair=False):
        if not expected or not replacement or not transaction or (repair and not recover):
            raise TransferError('A verified original and replacement are required.')
        mode = 'repair' if repair else 'recover' if recover else 'replace'
        outcome = self._run(mode, _encode(slot, expected, replacement, transaction))
        if outcome == b'CLEANUP':
            return CLEANUP_WARNING
        if outcome != b'OK':
            raise TransferError('Windows did not confirm the copy. Keep the backup.')
