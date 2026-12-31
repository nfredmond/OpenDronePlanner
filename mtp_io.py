"""One bounded copy through KDE's MTP daemon, using an exact storage identifier."""

from pathlib import Path
import json
import sys
import tempfile
import uuid

from transfer import MAX_FILE, MISSION_ROOT, Slot, TransferError, MissingFlight, UnchangedFlight, UUID, digest


def resolve(bus, slot: Slot):
    import dbus
    service = 'org.kde.kmtpd5'
    daemon = dbus.Interface(bus.get_object(service, '/modules/kmtpd'), 'org.kde.kmtp.Daemon')
    matches = []
    for device_path in daemon.listDevices(timeout=15):
        device = bus.get_object(service, device_path)
        props = dbus.Interface(device, 'org.freedesktop.DBus.Properties')
        udi = str(props.Get('org.kde.kmtp.Device', 'udi'))
        serial_file = Path('/sys') / udi.split('/sys/', 1)[-1] / 'serial'
        if not serial_file.is_file() or serial_file.read_text().strip() != slot.serial:
            continue
        for storage_path in dbus.Interface(device, 'org.kde.kmtp.Device').listStorages():
            storage_obj = bus.get_object(service, storage_path)
            storage = dbus.Interface(storage_obj, 'org.kde.kmtp.Storage')
            parent = storage.getFileMetadata(MISSION_ROOT, timeout=15)
            if int(parent[0]) and int(parent[2]) == slot.storage_id:
                matches.append(storage)
    if len(matches) != 1:
        raise TransferError('The controller or selected storage is disconnected or ambiguous. No copy was started.')
    return matches[0]


def connect(slot):
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    DBusGMainLoop(set_as_default=True)
    return resolve(dbus.SessionBus(), slot)


def copy(operation: str, local: Path, slot: Slot, **options):
    try:
        storage = connect(slot)
    except Exception as error:
        if operation in ('write', 'repair'):
            raise UnchangedFlight('The controller could not be opened for this copy.') from error
        raise
    return copy_file(storage, operation, local, slot, **options)


def copy_file(storage, operation, local, slot, *, transaction=None, expected=None, replacement=None):
    if not UUID.fullmatch(slot.folder) or operation not in ('read', 'proof', 'write', 'repair'):
        raise TransferError('Invalid copy request.')
    if operation != 'read' and not UUID.fullmatch(transaction or ''):
        raise TransferError('Missing transaction identity.')
    folder = f'{MISSION_ROOT}/{slot.folder}'
    remote = f'{folder}/{slot.folder}.kmz'
    rollback = f'{folder}/rollback-{transaction}.kmz'

    def entry(path):
        rows, error = storage.getFilesAndFolders(folder, timeout=15)
        if error:
            raise TransferError('Cannot verify the selected flight folder.')
        name = path.rsplit('/', 1)[1]
        matches = [item for item in rows if str(item[3]).casefold() == name.casefold()]
        if not matches:
            return None
        row = matches[0]
        if (len(matches) != 1 or str(row[3]) != name or not int(row[0]) or int(row[2]) != slot.storage_id
                or str(row[6]) == 'inode/directory' or not 0 < int(row[4]) <= MAX_FILE):
            raise TransferError('The saved filename is ambiguous or invalid.')
        return int(row[0])

    def verify(path, checksum):
        key = entry(path)
        if key is None:
            raise TransferError('Unable to verify the controller copy.')
        with tempfile.TemporaryDirectory(prefix='waypoint-stage-') as directory:
            downloaded = Path(directory) / 'check.kmz'
            storage_copy(storage, 'read', downloaded, path)
            if digest(downloaded.read_bytes()) != checksum or entry(path) != key:
                raise TransferError('The controller copy changed or the staged copy did not match.')
        return key

    def rename(source, target, checksum):
        nonlocal attempted
        # Recheck both names after the potentially long staged upload.
        if entry(target) is not None:
            raise TransferError('A different file occupies the destination.')
        key = verify(source, checksum)
        if entry(target) is not None or entry(source) != key:
            raise TransferError('The controller changed during the transfer.')
        attempted = True
        if storage.setFileName(source, target.rsplit('/', 1)[1], timeout=15) != 0:
            # An explicit refusal can be retried only if the original object
            # is still intact and never appeared under the rollback name.
            # Exceptions, partial moves and failed checks remain uncertain.
            if source == remote and target == rollback and entry(rollback) is None:
                if verify(remote, checksum) == key and entry(rollback) is None:
                    attempted = False
            raise TransferError('The controller could not rename the staged file.')
        if entry(source) is not None:
            raise TransferError('The source still exists after the rename.')
        verify(target, checksum)

    if operation in ('read', 'proof'):
        if operation == 'proof' and entry(remote) is not None:
            raise TransferError('The flight exists. Missing-file recovery is unavailable.')
        path = remote if operation == 'read' else rollback
        key = entry(path)
        if key is None:
            if operation == 'read' and entry(remote) is None:
                raise MissingFlight('The saved flight is missing.')
            raise TransferError('No matching displaced copy was found.')
        storage_copy(storage, 'read', local, path)
        if entry(path) != key:
            raise TransferError('The saved file changed during download.')
        return
    repair = operation == 'repair'
    stage = f'{folder}/transfer-{uuid.uuid4().hex}.kmz'
    staged = attempted = False
    try:
        if (not local.is_file() or not 0 < local.stat().st_size <= MAX_FILE
                or digest(local.read_bytes()) != replacement or not expected):
            raise TransferError('The local file could not be verified.')
        if (entry(remote) is None) != repair or (entry(rollback) is not None) != repair:
            raise TransferError('The target changed before staging.')
        verify(rollback if repair else remote, expected)
        if entry(stage) is not None:
            raise TransferError('The staging name is unavailable.')
        storage_copy(storage, 'write', local, stage)
        staged = True
        verify(stage, replacement)
        if repair:
            verify(rollback, expected)
        else:
            rename(remote, rollback, expected)
        rename(stage, remote, replacement)
        staged = False
        # A verified replacement must survive a failed cleanup.
        try:
            verify(rollback, expected)
            if storage.deleteObject(rollback, timeout=15) != 0 or entry(rollback) is not None:
                return 'CLEANUP'
        except Exception:
            return 'CLEANUP'
    except Exception as error:
        if not attempted:
            raise UnchangedFlight('The staged copy or the original changed. No replacement was attempted.') from error
        raise
    finally:
        if staged:
            try:
                verify(stage, replacement)
                storage.deleteObject(stage, timeout=15)
            except Exception:
                # Leave unknown objects untouched.
                pass


def storage_copy(storage, operation: str, local: Path, remote: str):
    import dbus
    from gi.repository import GLib
    loop = GLib.MainLoop()
    result = []

    def finished(code):
        result.append(int(code))
        loop.quit()

    def expired():
        result.append(-1)
        loop.quit()
        return False

    signal = storage.connect_to_signal('copyFinished', finished)
    timer = GLib.timeout_add_seconds(60, expired)
    try:
        with local.open('rb' if operation == 'write' else 'xb') as file:
            descriptor = dbus.types.UnixFd(file.fileno())
            if operation == 'write':
                code = storage.sendFileFromFileDescriptor(descriptor, remote, timeout=15)
            else:
                code = storage.getFileToFileDescriptor(descriptor, remote, timeout=15)
            if code:
                raise TransferError('KDE could not begin the file copy.')
            if not result:
                loop.run()
            if result != [0]:
                raise TransferError('The controller copy failed or timed out. Keep USB connected.')
    finally:
        signal.remove()
        if not result or result[0] != -1:
            GLib.source_remove(timer)


if __name__ == '__main__':
    try:
        request = json.load(sys.stdin)
        outcome = copy(sys.argv[1], Path(sys.argv[2]), Slot(**request.pop('slot')), **request)
        if outcome:
            print(outcome)
    except MissingFlight:
        sys.exit(3)
    except UnchangedFlight:
        sys.exit(4)
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
