"""Validate KMZ files and replace one identified DJI Fly flight with a verified backup."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import hashlib
try:
    import fcntl
except ImportError:
    fcntl=None
import io
import json
import math
import os
import re
import subprocess
import tempfile
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile

DATA = Path.home() / '.local/share/waypoint-transfer'
MISSION_ROOT = '/Android/data/dji.go.v5/files/waypoint'
UUID = re.compile(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
MAX_FILE = 20 * 1024 * 1024
CLEANUP_WARNING = ('The saved flight was verified, but the controller may still contain a temporary backup. '
                   'Keep your local backup and check the flight in DJI Fly.')


class TransferError(Exception):
    pass


class MissingFlight(TransferError):
    """The exact folder was rechecked and the file alone is missing."""


class UnchangedFlight(TransferError):
    """The device rejected the request before it touched the saved file."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Windows refuses to replace a file while another thread is reading it.
RECORDS = threading.Lock()


def read_json(path: Path):
    with RECORDS:
        text = path.read_text(encoding='utf8')
    return json.loads(text)


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as output:
        json.dump(value, output, indent=2)
        output.flush()
        os.fsync(output.fileno())
    for pause in (.01, .03, .1, .3, 1, None):
        try:
            with RECORDS:
                temporary.replace(path)
            return
        except PermissionError:
            # Backup and security programs can hold a file open briefly.
            if pause is None:
                raise
            time.sleep(pause)


@dataclass(frozen=True)
class Mission:
    waypoints: int
    aircraft: str
    finish: str
    sub: str | None = None
    name: str = ''
    first: tuple[float, float] | None = None
    path: tuple[tuple[float, float], ...] = field(default=(), repr=False)


def validate(data: bytes, *, include_path=False) -> Mission:
    if len(data) > MAX_FILE:
        raise TransferError('This KMZ exceeds the 20 MB transfer limit.')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [e.filename for e in entries]
            if len(entries) > 128 or len(set(names)) != len(names):
                raise ValueError('too many or duplicate archive entries')
            if sum(e.file_size for e in entries) > 64 * 1024 * 1024:
                raise ValueError('expanded archive too large')
            if any(PurePosixPath(n).is_absolute() or '..' in PurePosixPath(n).parts for n in names):
                raise ValueError('unsafe archive path')
            documents = {}
            for name in ('wpmz/template.kml', 'wpmz/waylines.wpml'):
                text = archive.read(name).decode('utf-8-sig')
                if '\x00' in text or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
                    raise ValueError('XML declarations are not supported')
                documents[name] = ET.fromstring(text)
            route = documents['wpmz/waylines.wpml']
            points = route.findall('.//{*}Placemark')
            if not points:
                raise ValueError('no executable waypoints')
            # A sketch must not connect separate waylines, invent ordering or
            # silently omit points. The ordinary validator needs no path copy.
            path = []
            if include_path and 2 <= len(points) <= 1000:
                folders = route.findall('.//{*}Folder')
                include_path = len(folders) == 1 and folders[0].findall('{*}Placemark') == points
            else:
                include_path = False
            for i, point in enumerate(points):
                coords = point.findtext('.//{*}coordinates', '')
                values = [float(v) for v in coords.strip().split(',')]
                if len(values) < 2 or not all(math.isfinite(v) for v in values):
                    raise ValueError('invalid waypoint coordinates')
                if not -180 <= values[0] <= 180 or not -90 <= values[1] <= 90:
                    raise ValueError('coordinates out of range')
                if i == 0:
                    first = (values[1], values[0])
                if include_path:
                    indices = point.findall('{*}index')
                    if (len(indices) != 1 or (indices[0].text or '').strip() != str(i)
                            or len(point.findall('.//{*}coordinates')) != 1
                            or point.find('{*}Point/{*}coordinates') is None):
                        include_path = False
                    else:
                        path.append((values[0], values[1]))
            def identity(tag):
                values = {(node.text or '').strip() for document in documents.values()
                          for node in document.findall('.//{*}' + tag)}
                if len(values) > 1 or '' in values:
                    raise ValueError('inconsistent aircraft identifiers')
                return next(iter(values), None)
            aircraft = identity('droneEnumValue')
            if not aircraft or not route.findtext('.//{*}droneEnumValue'):
                raise ValueError('missing aircraft identifier')
            title = route.findtext('.//{*}Document/{*}name') or documents['wpmz/template.kml'].findtext('.//{*}Document/{*}name')
            return Mission(len(points), aircraft, route.findtext('.//{*}finishAction', 'unspecified'),
                           identity('droneSubEnumValue'), (title or '').strip()[:100], first,
                           tuple(path) if include_path else ())
    except (zipfile.BadZipFile, KeyError, ValueError, ET.ParseError, RuntimeError, OSError) as error:
        raise TransferError(f'Not a usable DJI waypoint KMZ: {error}') from error


@dataclass(frozen=True)
class Slot:
    device: str
    serial: str
    storage: str
    folder: str
    storage_id: int | str

    def matches(self, remembered):
        return (self.serial == remembered.get('serial') and self.folder == remembered.get('folder')
                and self.storage_id == remembered.get('storage_id'))


@dataclass(frozen=True)
class Selection:
    slot: Slot
    sha256: str

    def matches(self, record):
        return self.slot.matches(record) and record.get('sha256') == self.sha256


def remembered_slot(data_dir):
    path = data_dir / 'settings.json'
    return read_json(path) if path.exists() else {}


def remember(data_dir, slot, content):
    save_json(data_dir / 'settings.json', {**asdict(slot), 'sha256': digest(content)})


def saved_selection(data_dir):
    """Only a flight previously reviewed with its contents can be reused."""
    record = remembered_slot(data_dir)
    if not record.get('sha256'):
        raise TransferError('Choose a dedicated saved flight in OpenDronePlanner under Export first.')
    return Selection(Slot(**{f.name: record[f.name] for f in fields(Slot)}), record['sha256'])


@contextmanager
def transaction_lock(data_dir):
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (data_dir / 'transfer.lock').open('a+b') as lock:
        try:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise TransferError('Another transfer is already running. Wait for it to finish.') from error
        yield


def backup_for_restore(data_dir, *, selection=None):
    """An interrupted write takes priority. Never choose by a random same-second suffix."""
    receipts = []
    for path in (data_dir / 'backups').glob('*/receipt.json'):
        receipt = read_json(path)
        if receipt.get('status') in ('writing', 'recovery_needed'):
            return path, receipt
        if receipt.get('status') == 'verified' and (not selection or selection.matches(
                {**receipt['slot'], 'sha256': receipt['sha256']})):
            receipts.append((receipt.get('created_ns', path.stat().st_mtime_ns), path, receipt))
    if receipts:
        _, path, receipt = max(receipts)
        return path, receipt
    return None, None


class KdeMtp:
    """Use KDE's existing MTP session, shared with Dolphin, without USB resets."""

    def discover(self) -> list[Slot]:
        if sys.platform!='linux':raise TransferError('Direct USB transfer currently requires Linux/KDE. Export the KMZ for your controller file manager.')
        if getattr(sys,'frozen',False):
            helper=Path(__file__).with_name('controller_discover.py')
            result=subprocess.run(['/usr/bin/python3',str(helper)],capture_output=True,text=True,timeout=90)
            if result.returncode:raise TransferError('KDE USB support requires python3-dbus, python3-gi and kio-extras. '+result.stderr[-700:])
            return [Slot(**s) for s in json.loads(result.stdout)]
        import dbus
        # Listing mtp:/ activates KDE's daemon when no file manager is open.
        subprocess.run(['kioclient', '--noninteractive', 'ls', 'mtp:/'],
                       capture_output=True, check=True, timeout=30)
        bus = dbus.SessionBus()
        service = 'org.kde.kmtpd5'
        daemon = dbus.Interface(bus.get_object(service, '/modules/kmtpd'), 'org.kde.kmtp.Daemon')
        slots = []
        seen = set()
        for device_path in daemon.listDevices(timeout=20):
            device = bus.get_object(service, device_path)
            props = dbus.Interface(device, 'org.freedesktop.DBus.Properties')
            name = str(props.Get('org.kde.kmtp.Device', 'friendlyName'))
            if not name.upper().startswith('DJI'):
                continue
            udi = str(props.Get('org.kde.kmtp.Device', 'udi'))
            sys_path = Path('/sys') / udi.split('/sys/', 1)[-1]
            serial_path = sys_path / 'serial'
            if not serial_path.is_file():
                raise TransferError('Cannot establish the controller identity. Reconnect it and try again.')
            serial = serial_path.read_text().strip()
            for storage_path in dbus.Interface(device, 'org.kde.kmtp.Device').listStorages():
                storage_obj = bus.get_object(service, storage_path)
                storage_name = str(dbus.Interface(storage_obj, 'org.freedesktop.DBus.Properties').Get(
                    'org.kde.kmtp.Storage', 'description'))
                storage = dbus.Interface(storage_obj, 'org.kde.kmtp.Storage')
                folders, error = storage.getFilesAndFolders(MISSION_ROOT, timeout=20)
                if error:
                    continue
                for folder in folders:
                    folder_name = str(folder[3])
                    if not UUID.fullmatch(folder_name) or str(folder[6]) != 'inode/directory':
                        continue
                    files, error = storage.getFilesAndFolders(f'{MISSION_ROOT}/{folder_name}', timeout=20)
                    if error:
                        continue
                    for item in files:
                        if str(item[3]) != folder_name + '.kmz' or not 0 < int(item[4]) <= MAX_FILE:
                            continue
                        # KDE can expose the same physical storage twice. Its MTP ID
                        # and file ID identify that alias without guessing by its name.
                        key = (serial, int(item[2]), int(item[0]))
                        if key not in seen:
                            seen.add(key)
                            slots.append(Slot(name, serial, storage_name, folder_name, int(item[2])))
        if len({s.serial for s in slots}) > 1:
            raise TransferError('More than one DJI controller is connected. Connect only the one to update.')
        return sorted(slots, key=lambda s: (s.storage_id, s.folder))

    def read(self, slot: Slot, *, proof=None) -> bytes:
        with tempfile.TemporaryDirectory(prefix='waypoint-read-') as temporary:
            target = Path(temporary) / 'mission.kmz'
            self._io('proof' if proof else 'read', slot, target, transaction=proof)
            if target.stat().st_size > MAX_FILE:
                raise TransferError('Controller file exceeds the transfer limit.')
            return target.read_bytes()

    def compare_write(self, slot, expected, replacement, *, transaction, recover=False, repair=False):
        with tempfile.TemporaryDirectory(prefix='waypoint-write-') as temporary:
            source = Path(temporary) / 'mission.kmz'
            source.write_bytes(replacement)
            return self._io('repair' if repair else 'write', slot, source, transaction=transaction,
                            expected=digest(expected), replacement=digest(replacement))

    @staticmethod
    def _io(operation: str, slot: Slot, local: Path, **options):
        helper = Path(__file__).with_name('mtp_io.py')
        result = subprocess.run(['/usr/bin/python3', str(helper), operation, str(local)],
                                input=json.dumps(dict(slot=asdict(slot), **options)), capture_output=True,
                                text=True, timeout=180)
        if result.returncode == 3 and operation == 'read':
            raise MissingFlight('The saved KMZ is missing from the matched folder.')
        if result.returncode == 4:
            raise UnchangedFlight('The saved flight changed before replacement. Check it again.')
        if result.returncode:
            raise TransferError('USB copy failed. ' + result.stderr.strip()[-700:])
        return CLEANUP_WARNING if result.stdout.strip() == 'CLEANUP' else None


def read_source(source):
    if source.suffix.lower() != '.kmz' or not source.is_file():
        raise TransferError('Drop one local .kmz file.')
    if source.stat().st_size > MAX_FILE:
        raise TransferError('This KMZ exceeds the 20 MB transfer limit.')
    incoming = source.read_bytes()
    return incoming, validate(incoming)


def transfer(source: Path, backend, data_dir: Path = DATA, *, selection: Selection | None = None,
             source_sha256=None) -> dict:
    """Back up, replace exactly one slot, read it back, and recover on failure."""
    with transaction_lock(data_dir):
        return _transfer(source, backend, data_dir, selection, source_sha256)


def _transfer(source: Path, backend, data_dir: Path, selection, source_sha256) -> dict:
    for receipt_path in (data_dir / 'backups').glob('*/receipt.json'):
        receipt = read_json(receipt_path)
        if receipt.get('status') in ('writing', 'recovery_needed'):
            raise TransferError('A previous transfer needs recovery. Use Restore original before sending another flight.')
    if not selection:
        raise TransferError('Choose and confirm the saved flight before transferring.')
    incoming, mission = read_source(source)
    if source_sha256 is not None and digest(incoming) != source_sha256:
        raise TransferError('The local KMZ changed after confirmation. Review the file again.')
    slots = backend.discover()
    if not slots:
        raise TransferError('No saved DJI flight was found. Connect and unlock the controller. '
                            'If needed, save a placeholder waypoint flight in DJI Fly first.')
    remembered = remembered_slot(data_dir)
    if not remembered.get('sha256') or not selection.matches(remembered):
        raise TransferError('The remembered flight changed. Check the controller again.')
    matches = [s for s in slots if s.matches(remembered)]
    if len(matches) != 1:
        raise TransferError('The remembered flight is missing or ambiguous. Check the controller and its storage.')
    slot, = matches
    original = backend.read(slot)
    if 'sha256' in remembered and digest(original) != remembered['sha256']:
        raise TransferError('DJI Fly changed the remembered flight. Review it again before choosing a replacement.')
    previous = validate(original)
    if previous.aircraft != mission.aircraft or previous.sub != mission.sub:
        raise TransferError('The KMZ aircraft identifier differs from the saved flight. '
                            'Export a plan for the same aircraft before transferring.')
    if original == incoming:
        remember(data_dir, slot, incoming)
        return {'status': 'unchanged', 'source': source.name, 'waypoints': mission.waypoints,
                'slot': asdict(slot), 'sha256': digest(incoming)}
    backup = data_dir / 'backups' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
                                     + '-' + uuid.uuid4().hex[:8])
    backup.mkdir(parents=True, mode=0o700)
    for name, content in [('original.kmz', original), ('incoming.kmz', incoming)]:
        with (backup / name).open('xb') as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
    if (backup / 'original.kmz').read_bytes() != original or (backup / 'incoming.kmz').read_bytes() != incoming:
        raise TransferError('The local backup could not be verified. Nothing was replaced.')
    receipt = {'status': 'backup_ready', 'slot': asdict(slot), 'source': str(source), 'created_ns': time.time_ns(),
               'original_sha256': digest(original), 'sha256': digest(incoming),
               'waypoints': mission.waypoints, 'finish': mission.finish,
               'backup': str(backup), 'transaction': str(uuid.uuid4())}
    save_json(backup / 'receipt.json', receipt)
    # Recheck after backup in case DJI Fly changed its file during preparation.
    if backend.read(slot) != original:
        raise TransferError('DJI Fly changed the saved flight during preparation. Nothing was replaced. Try again.')
    receipt['status'] = 'writing'
    save_json(backup / 'receipt.json', receipt)
    try:
        warning = backend.compare_write(slot, original, incoming, transaction=receipt['transaction'])
        if warning:
            receipt['warning'] = warning
        actual = backend.read(slot)
        if actual != incoming:
            raise TransferError('The file read from the controller did not match the dropped KMZ.')
    except UnchangedFlight:
        receipt['status'] = 'rejected_before_write'
        save_json(backup / 'receipt.json', receipt)
        raise
    except Exception as error:
        receipt['error'] = str(error)
        try:
            _recover(backend, slot, backup, receipt, original)
            receipt['status'] = 'restored_after_failure'
        except Exception as restore_error:
            receipt['status'] = 'recovery_needed'
            receipt['restore_error'] = str(restore_error)
        save_json(backup / 'receipt.json', receipt)
        if receipt['status'] == 'recovery_needed':
            raise TransferError(f'Transfer failed and the original could not be restored. '
                                f'Do not use this flight slot. Reconnect and restore original.kmz from {backup}') from error
        raise TransferError(f'Transfer failed. The original flight is intact and verified. Backup: {backup}') from error
    remember(data_dir, slot, incoming)
    receipt['status'] = 'verified'
    save_json(backup / 'receipt.json', receipt)
    return receipt


def _recover(backend, slot, backup, receipt, original):
    repair = False
    verified = receipt['status'] == 'verified'
    if verified:
        # This is a new restore. A leftover rollback file from the completed
        # send cannot authorize recreating a subsequently deleted flight.
        current = backend.read(slot)
        if digest(current) != receipt['sha256']:
            raise TransferError('The saved flight has changed since this backup. Nothing was restored.')
    else:
        try:
            current = backend.read(slot)
        except MissingFlight:
            # An empty folder alone cannot distinguish an interrupted rename from
            # a deletion in DJI Fly. Require the displaced copy from THIS write.
            if not receipt.get('transaction'):
                raise TransferError('No transaction record can verify the missing file. Keep the local backup.')
            current = backend.read(slot, proof=receipt['transaction'])
            repair = True
        if not repair and current == original:
            return
        if digest(current) != receipt['sha256'] and not (repair and current == original):
            raise TransferError('The saved flight has other edits. They were left untouched. Keep the local backup.')
    prior = receipt.copy()
    receipt.pop('warning', None)
    if not repair:
        # A restore over a known file can itself be interrupted. Give its
        # displaced copy a fresh name and save the ID before changing anything.
        receipt['transaction'] = str(uuid.uuid4())
        receipt['status'] = 'recovery_needed'
        save_json(backup / 'receipt.json', receipt)
    try:
        warning = backend.compare_write(slot, current, original, transaction=receipt['transaction'],
                                        recover=True, repair=repair)
    except UnchangedFlight:
        # A confirmed rejection before the first rename is safe to retry. An
        # already unfinished transaction must still block further transfers.
        save_json(backup / 'receipt.json', prior)
        raise
    if warning:
        receipt['warning'] = warning
    if backend.read(slot) != original:
        raise TransferError('The restored file did not match its backup. Keep this flight slot unused.')


def restore_original(backend, data_dir: Path = DATA, *, selection=None, receipt_id=None) -> dict:
    """Restore the last backup, preferring an unfinished transaction, to its exact slot."""
    with transaction_lock(data_dir):
        path, receipt = backup_for_restore(data_dir, selection=selection)
        if not path:
            raise TransferError('There is no matching flight backup to restore.')
        if not receipt_id or path.parent.name != receipt_id:
            raise TransferError('The backup changed. Check the controller again.')
        expected = (path.parent / 'original.kmz').read_bytes()
        validate(expected)
        if digest(expected) != receipt['original_sha256']:
            raise TransferError('The backup checksum does not match. Nothing was restored.')
        slot = Slot(**receipt['slot'])
        if receipt['status'] == 'verified' and (not selection or not selection.matches(remembered_slot(data_dir))):
            raise TransferError('The remembered flight changed. Check the controller again.')
        if selection and not selection.slot.matches(receipt['slot']):
            raise TransferError('The backup is for another flight. Check the controller again.')
        _recover(backend, slot, path.parent, receipt, expected)
        if slot.matches(remembered_slot(data_dir)):
            remember(data_dir, slot, expected)
        receipt['status'] = 'restored_by_user'
        save_json(path, receipt)
        return receipt
