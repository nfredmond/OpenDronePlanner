"""Folders that hold captures. Each added folder is marked, so another drive cannot stand in for it."""
import hashlib
import json
import os
import re
import shutil
import stat
import time
from datetime import datetime, timezone
import threading
import uuid
from pathlib import Path

from transfer import read_json, save_json

MARKER = 'odp-storage.json'
FOLDER = 'OpenDronePlanner captures'
MARGIN = 1024**3
LATE = 64*1024**2
BIN = '.odp-deleted'
CID = re.compile('[0-9a-f]{32}')


LEGACY = re.compile(r'([0-9a-f]{32})(\.erasing)?')
ENTRY = re.compile(r'([0-9a-f]{32})\.([0-9a-f]{8})[0-9a-f]{16}(\.erasing)?')


def plain(path):
    """Never descend into a symbolic link, junction or other reparse point."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('This folder contains a link or junction. Check the storage folder before continuing.')
    return info


def directory(path):
    try:
        return stat.S_ISDIR(plain(path).st_mode)
    except FileNotFoundError:
        return False


def tree_size(path):
    total = 0
    for child in path.iterdir():
        info = plain(child)
        total += tree_size(child) if stat.S_ISDIR(info.st_mode) else info.st_size
    return total


def clear_tree(path):
    """Keep the record until every original and map has gone. Never change a linked target."""
    if not directory(path):
        raise ValueError('The deleted folder is missing.')
    for child in sorted(path.iterdir(), key=lambda p: p.name == 'capture.json'):
        info = plain(child)
        if stat.S_ISDIR(info.st_mode):
            clear_tree(child)
        else:
            if os.name == 'nt' and not info.st_mode & stat.S_IWRITE:
                if info.st_nlink > 1:
                    raise ValueError('A read-only file has another hard link.')
                child.chmod(stat.S_IWRITE)
            child.unlink()
    path.rmdir()


def bin_record(path, cid):
    record = path/'capture.json'
    if not stat.S_ISREG(plain(record).st_mode):
        raise ValueError('Invalid capture record.')
    doc = read_json(record)
    if not isinstance(doc, dict) or doc.get('id') != cid or not isinstance(doc.get('runs'), list):
        raise ValueError('The capture record does not match its folder.')
    for run in doc['runs']:
        if not isinstance(run, dict) or not isinstance(run.get('status'), str):
            raise ValueError('A run record is damaged.')
        if 'task' not in run and run['status'] == 'Upload failed':
            continue
        if (type(run.get('project')) is not int or run['project'] <= 0
                or not isinstance(run.get('task'), str) or not re.fullmatch('[A-Za-z0-9_-]+', run['task'])):
            raise ValueError('A run is missing its engine identifiers.')
    return doc


def free_bytes(path):
    return shutil.disk_usage(path).free


def size_text(count):
    if count >= 1024**3/10:
        return f'{count/1024**3:.1f} GB'
    return f'{count/1024**2:.0f} MB' if count >= 1024**2 else 'under 1 MB'


def engine_folder(system, home, local=None):
    """The usual drive folder for Docker's data. None means unknown, never enough space."""
    home = Path(home)
    if system == 'Windows':
        base = Path(local or home/'AppData/Local')
        choices = [base/'Docker/wsl']
        for settings in (home/'AppData/Roaming/Docker/settings-store.json', home/'AppData/Roaming/Docker/settings.json'):
            try:
                doc = json.loads(settings.read_text(encoding='utf8'))
                moved = doc.get('CustomWslDistroDir') or doc.get('customWslDistroDir')
                if isinstance(moved, str) and moved:
                    choices.insert(0, Path(moved))
                    break
            except (OSError, ValueError, AttributeError):
                continue
    elif system == 'Darwin':
        choices = [home/'Library/Containers/com.docker.docker/Data']
    else:
        choices = [Path('/var/lib/docker')]
    return next((p for p in choices if p.is_dir()), None)


def engine_space(system, home, local=None):
    try:
        folder = engine_folder(system, home, local)
        return None if folder is None else dict(path=str(folder), free=free_bytes(folder))
    except OSError:
        return None


def engine_warning(space, size):
    """WebODM and the processing node each hold the inputs. Working files need more, by an unknown amount."""
    if space is None or space['free'] >= 2*size+5*MARGIN:
        return ''
    return (f"Docker's data folder {space['path']} is on a drive with {size_text(space['free'])} free. "
            f"This run stores two copies of the selected files there ({size_text(2*size)}) before working files. "
            "Reuse of space inside Docker's own disk is not counted.")


def file_state(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_dev, info.st_ino


def listing(folder, directories=None):
    """Size and time of every regular file, including its identity. Never skip an unreadable subtree."""
    rows = {}
    def visit(parent):
        for path in sorted(parent.iterdir()):
            info = plain(path)
            name = path.relative_to(folder).as_posix()
            if stat.S_ISDIR(info.st_mode):
                if directories is not None:
                    directories.add(name)
                visit(path)
            elif stat.S_ISREG(info.st_mode):
                rows[name] = file_state(info)
            else:
                raise ValueError('The capture contains a special file. Check it before moving this capture.')
    if not directory(folder):
        raise ValueError('The capture folder is unavailable.')
    visit(folder)
    return rows


def move_slot(path):
    """An interrupted move may hold the only remaining copy. Never reuse its folder."""
    if directory(path.parent) and os.path.lexists(path):
        raise ValueError(f'An earlier move left files at {path}. Back them up and check both copies before moving again.')


def check_move_copy(folder, verified, expected, directories):
    """Catch a changed file, an incomplete read or a missing empty folder before removing originals."""
    copied_dirs = set()
    if (listing(folder, copied_dirs) != verified or copied_dirs != directories or
            verified.keys() != expected.keys() or any(row[0] != expected[name][0] for name, row in verified.items())):
        raise ValueError('The copy does not match. Check both folders.')


class MoveRecoveryError(ValueError):
    """A switch failed. Keep all remaining folders for recovery."""


def switch_copy(source, target, work, old, original, staged, check_locations, verified, last, last_dirs):
    """Keep capture and map writers out until both renames and the final comparison have finished."""
    def return_to_stage():
        check_locations()
        if not directory(work.parent) or os.path.lexists(work) or not os.path.samestat(staged, plain(target)):
            raise ValueError('The destination changed.')
        shift(target, work)

    shift(work, target)
    try:
        shift(source, old)
    except ValueError:
        try:
            return_to_stage()
        except (OSError, ValueError) as error:
            raise MoveRecoveryError(f'Move incomplete. Keep both copies at {source} and {target}. '
                                    'Check the drives before reopening the capture.') from error
        raise
    try:
        check_locations()
        if (not directory(old.parent) or not os.path.samestat(original, plain(old)) or
                not os.path.samestat(staged, plain(target)) or listing(old) != last):
            raise ValueError('A folder changed during the switch.')
    except (OSError, ValueError) as error:
        raise MoveRecoveryError(f'Move incomplete. Reconnect the drives and verify the earlier folder at {old} '
                                f'and the destination at {target}. Keep both copies.') from error
    try:
        check_move_copy(target, verified, last, last_dirs)
    except (OSError, ValueError) as error:
        # A failed destination must not appear as a successfully moved capture.
        try:
            return_to_stage()
        except (OSError, ValueError) as rollback:
            raise MoveRecoveryError(f'Move incomplete. The destination at {target} failed verification. '
                                    f'The earlier copy is at {old}. Keep both copies.') from rollback
        try:
            if os.path.lexists(source):
                raise ValueError('The original location is occupied.')
            shift(old, source)
        except ValueError as rollback:
            raise MoveRecoveryError(f'Move incomplete. The earlier copy is at {old}. '
                                    f'The unverified copy is at {work}. Keep both copies.') from rollback
        raise MoveRecoveryError(f'Move incomplete. The original is back at {source}. '
                                f'Check the unverified copy at {work} before moving again.') from error


def verified_copy(source, target):
    """Read the written bytes back and compare them with the source."""
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open('rb') as reader, target.open('xb') as writer:
        while block := reader.read(4*1024**2):
            digest.update(block)
            writer.write(block)
        writer.flush()
        os.fsync(writer.fileno())
    shutil.copystat(source, target)
    with target.open('rb') as reader:
        if hashlib.file_digest(reader, 'sha256').digest() != digest.digest():
            raise ValueError(f'The copy of {source.name} does not match. Nothing was moved. Check the destination drive.')


def shift(source, target):
    try:
        source.rename(target)
    except OSError as error:
        raise ValueError('A file in this capture is in use. Nothing was changed. Close other views of it and try again.') from error


def tidy(folder):
    try:
        folder.rmdir()
    except OSError:
        pass


class Storage:
    """The original folder is always known. Extra folders are recorded by path and verified by marker."""
    def __init__(self, root):
        self.default = Path(root)/'captures'
        self.settings = Path(root)/'storage.json'
        self.lock = threading.RLock()

    def load(self):
        if not self.settings.exists():
            return dict(active='default', places=[])
        doc = read_json(self.settings)
        places = doc['places']
        if any(not CID.fullmatch(p['id']) or not Path(p['path']).is_absolute() for p in places):
            raise ValueError('The capture storage settings are damaged. Restore storage.json before continuing.')
        return doc

    @staticmethod
    def mark(folder):
        """The identity written in a storage folder, or None if it has no readable marker."""
        try:
            value = json.loads((folder/MARKER).read_text(encoding='utf8'))['id']
            return value if CID.fullmatch(value) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def state(self, place):
        path = Path(place['path'])
        if self.mark(path) == place['id']:
            return 'ready'
        return 'different' if path.is_dir() else 'missing'

    def folders(self):
        """Connected folders only."""
        with self.lock:
            found = [self.default]
            found += [Path(p['path']) for p in self.load()['places'] if self.state(p) == 'ready']
            return found

    def records(self):
        for folder in self.folders():
            yield from folder.glob('*/capture.json')

    def path(self, cid):
        with self.lock:
            found = [folder/cid for folder in self.folders() if (folder/cid).is_dir()]
            if len(found) > 1:
                raise ValueError('This capture exists in two storage folders. Move one copy out of the library before opening it.')
            if found:
                return found[0]
            if any(path.name.split('.')[0] == cid for path in self.set_aside()):
                raise ValueError('This capture was deleted. Restore it from Deleted captures to open it.')
            absent = [p['path'] for p in self.load()['places'] if self.state(p) != 'ready']
            if absent:
                raise ValueError('This capture is not on a connected drive. Reconnect '+' or '.join(absent)+'.')
            # Never invent a location. A late save would leave a partial record on the system drive.
            raise ValueError('This capture is not in a listed storage folder. Add its folder again to open it.')

    def new_path(self, cid):
        """Never fall back to the system drive when the chosen folder is disconnected."""
        with self.lock:
            doc = self.load()
            if doc['active'] == 'default':
                return self.default/cid
            place = next(p for p in doc['places'] if p['id'] == doc['active'])
            if self.state(place) != 'ready':
                raise ValueError('New captures are set to save in '+place['path']+', which is not connected. Reconnect it or choose another folder.')
            return Path(place['path'])/cid

    def status(self):
        with self.lock:
            doc = self.load()
            rows = []
            for place in [dict(id='default', path=str(self.default)), *doc['places']]:
                original = place['id'] == 'default'
                state = 'ready' if original else self.state(place)
                free = None
                if state == 'ready':
                    try:
                        free = free_bytes(self.settings.parent if original else place['path'])
                    except OSError:
                        state = 'missing'
                rows.append(dict(id=place['id'], path=place['path'], state=state, free=free,
                                 active=place['id'] == doc['active']))
            return rows

    def add(self, text):
        """Create or reconnect a storage folder, then use it for new captures."""
        if not isinstance(text, str) or not text.strip() or '\x00' in text:
            raise ValueError('Choose a folder for new captures.')
        chosen = Path(text.strip().strip('"'))
        if not chosen.is_absolute():
            raise ValueError('Enter the full folder path, including the drive.')
        if not chosen.is_dir():
            raise ValueError('That folder is not available. Connect the drive or create the folder first.')
        chosen = chosen.resolve()
        folder = chosen if self.mark(chosen) or chosen.name == FOLDER else chosen/FOLDER
        with self.lock:
            doc = self.load()
            mark = self.mark(folder)
            twin = next((p for p in doc['places'] if p['id'] == mark), None)
            if twin and self.state(twin) == 'ready' and not os.path.samefile(twin['path'], folder):
                raise ValueError('That folder is a copy of '+twin['path']+', which is connected. Remove that one from the list before using the copy.')
            for other in [self.default.resolve(), *(Path(p['path']) for p in doc['places'] if p['id'] != mark)]:
                if folder.is_relative_to(other) or other.is_relative_to(folder):
                    raise ValueError('That folder overlaps '+str(other)+'. Choose a separate folder.')
            if mark is None:
                if folder.exists() and any(folder.iterdir()):
                    raise ValueError('The folder '+str(folder)+' already has files but no capture library marker. Choose another folder.')
                mark = uuid.uuid4().hex
                try:
                    folder.mkdir(exist_ok=True, mode=0o700)
                    save_json(folder/MARKER, dict(id=mark, note='OpenDronePlanner capture library. Keep this file with the capture folders.'))
                except OSError as error:
                    raise ValueError('The app cannot write to that folder: '+(error.strerror or str(error))) from error
            # A drive letter can change. The marker reconnects the same library at its new path.
            doc['places'] = [p for p in doc['places'] if p['id'] != mark]+[dict(id=mark, path=str(folder))]
            doc['active'] = mark
            save_json(self.settings, doc)
        return self.status()

    def choose(self, ident):
        with self.lock:
            doc = self.load()
            place = next((p for p in doc['places'] if p['id'] == ident), None)
            if ident != 'default' and place is None:
                raise ValueError('Choose a listed storage folder.')
            if place and self.state(place) != 'ready':
                raise ValueError('Reconnect that folder before using it for new captures.')
            doc['active'] = ident
            save_json(self.settings, doc)
        return self.status()

    def forget(self, ident):
        """Drop the folder from the list. Its files stay where they are."""
        with self.lock:
            doc = self.load()
            if all(p['id'] != ident for p in doc['places']):
                raise ValueError('Choose a listed storage folder.')
            doc['places'] = [p for p in doc['places'] if p['id'] != ident]
            if doc['active'] == ident:
                doc['active'] = 'default'
            save_json(self.settings, doc)
        return self.status()

    def move(self, cid, ident, guard, note=lambda text: None):
        """Copy, compare every byte, then switch. The source is removed last."""
        with self.lock:
            places = dict(self.connected())
            root = places.get(ident)
            if root is None:
                raise ValueError('Choose a connected storage folder.')
            source = self.path(cid)
            origin = next((key for key, path in places.items() if path == source.parent), None)
            if not origin:
                raise ValueError('The capture storage folder changed. Reconnect the original drive.')
        target = root/cid
        if source.parent == root:
            raise ValueError('This capture is already in that folder.')
        if ident == 'default':
            root.mkdir(mode=0o700, exist_ok=True)
        roots = [(key, places[key], plain(places[key])) for key in (origin, ident)]
        original = plain(source)

        def check_locations():
            current = dict(self.connected())
            for key, path, expected in roots:
                if current.get(key) != path or not os.path.samestat(expected, plain(path)):
                    raise ValueError('A storage folder changed during the move. Reconnect the original drive.')

        def check_switch():
            check_locations()
            if not os.path.samestat(original, plain(source)) or self.path(cid) != source:
                raise ValueError('The source capture changed during the move. Check both folders.')
            if os.path.lexists(target):
                raise ValueError('That folder already holds a capture with this identifier.')

        check_switch()
        if os.stat(source).st_dev == os.stat(root).st_dev:
            with guard, self.lock:
                check_switch()
                shift(source, target)
            return target, False, ''

        work, old = root/'.odp-moving'/cid, source.parent/'.odp-moved'/cid
        move_slot(work)
        move_slot(old)
        first_dirs = set()
        first = listing(source, first_dirs)
        size = sum(row[0] for row in first.values())
        if free_bytes(root) < size+MARGIN:
            raise ValueError(f'This capture needs {size_text(size)} plus a 1 GB reserve. {root} has {size_text(free_bytes(root))} free.')
        def check_work():
            if not directory(work.parent) or not os.path.samestat(staged, plain(work)):
                raise ValueError('The temporary copy changed during the move. Check both folders.')

        verified, started = {}, set()
        def copy(name):
            check_work()
            dest = work/name
            if os.path.lexists(dest):
                raise ValueError('An unexpected file is in the temporary copy. Check both folders.')
            started.add(name)
            verified_copy(source/name, dest)
            verified[name] = file_state(plain(dest))

        work.parent.mkdir(exist_ok=True, mode=0o700)
        move_slot(work)
        work.mkdir(mode=0o700)
        staged = plain(work)
        try:
            done = 0
            for name, row in first.items():
                note(f'Copying and checking {size_text(done)} of {size_text(size)}')
                copy(name)
                done += row[0]
            with guard, self.lock:
                check_switch()
                check_work()
                # Bring over anything saved while the large files were copied.
                last_dirs = set()
                last = listing(source, last_dirs)
                changed = [name for name, row in last.items() if first.get(name) != row]
                if sum(last[name][0] for name in changed) > LATE:
                    raise ValueError('This capture changed during the move. Nothing was moved. Try again when imports and exports finish.')
                for name in (first.keys()-last.keys()) | (first.keys() & set(changed)):
                    (work/name).unlink()
                    del verified[name]
                for name in sorted(first_dirs-last_dirs, reverse=True):
                    if directory(work/name):
                        (work/name).rmdir()
                for name in sorted(last_dirs):
                    (work/name).mkdir(exist_ok=True)
                for name in changed:
                    copy(name)
                check_move_copy(work, verified, last, last_dirs)
                check_switch()
                check_work()
                old.parent.mkdir(exist_ok=True, mode=0o700)
                move_slot(old)
                switch_copy(source, target, work, old, original, staged, check_locations, verified, last, last_dirs)
        except MoveRecoveryError:
            raise
        except (OSError, ValueError) as error:
            try:
                check_locations()
                check_work()
                if listing(work).keys() - started:
                    raise ValueError('Unexpected files in the temporary copy.')
                clear_tree(work)
            except (OSError, ValueError) as cleanup:
                raise ValueError(f'{error} Check the temporary copy at {work} and both capture folders.') from cleanup
            tidy(work.parent)
            if isinstance(error, ValueError):
                raise
            raise ValueError('The move stopped and the original was kept. '+(error.strerror or str(error))) from error
        tidy(work.parent)
        note('Removing the earlier copy')
        try:
            check_locations()
            if (not directory(old.parent) or not os.path.samestat(original, plain(old)) or
                    not os.path.samestat(staged, plain(target)) or listing(old) != last):
                raise ValueError('The folders changed after copying.')
            clear_tree(old)
        except (OSError, ValueError):
            return target, True, f'Files may remain at {old}. Verify the new capture before clearing the earlier copy.'
        tidy(old.parent)
        return target, True, ''

    def connected(self):
        yield 'default', self.default
        for place in self.load()['places']:
            if self.state(place) == 'ready':
                yield place['id'], Path(place['path'])

    def entries(self, strict=False):
        """Listing is read-only. A bad link on one drive must not hide the others."""
        for key, folder in self.connected():
            try:
                if not directory(folder) or not directory(folder/BIN):
                    continue
                paths = sorted((folder/BIN).iterdir())
            except (OSError, ValueError):
                if strict:
                    raise
                continue
            for path in paths:
                if ENTRY.fullmatch(path.name) or LEGACY.fullmatch(path.name):
                    try:
                        if directory(path):
                            yield key, path
                    except (OSError, ValueError):
                        if strict:
                            raise

    def set_aside(self):
        with self.lock:
            return [path for _, path in self.entries()]

    def discard(self, cid):
        source = self.path(cid)
        if not directory(source.parent) or not directory(source):
            raise ValueError('The capture folder is unavailable.')
        if any(path.name.split('.')[0] == cid for _, path in self.entries(strict=True)):
            raise ValueError('An earlier copy is already in Deleted captures.')
        folder = source.parent/BIN
        folder.mkdir(exist_ok=True, mode=0o700)
        if not directory(folder):
            raise ValueError('Check the deleted folder.')
        generation = f'{int(time.time()):08x}'+uuid.uuid4().hex[:16]
        shift(source, folder/(cid+'.'+generation))

    def binned(self, place, entry, legacy=False):
        """Bind consent to one deletion on one marked drive, even after a restore."""
        match = isinstance(entry, str) and (LEGACY if legacy else ENTRY).fullmatch(entry)
        if not match:
            raise ValueError('Select the exact entry in Deleted captures again.')
        cid = match[1]
        copies = [(key, path) for key, path in self.entries(strict=True) if path.name.split('.')[0] == cid]
        if len(copies) != 1 or copies[0][0] != place or copies[0][1].name != entry:
            raise ValueError('This deleted copy is missing or duplicated. Check the drive and reopen Deleted captures.')
        if any(os.path.lexists(folder/cid) for folder in self.folders()):
            raise ValueError('The library already holds a capture with this identifier. Check both copies.')
        return copies[0][1]

    def upgrade(self, path):
        """Give a pre-release folder an identity. Never guess the original deletion date."""
        cid, retry = LEGACY.fullmatch(path.name).groups()
        try:
            bin_record(path, cid)
        except (OSError, ValueError) as error:
            raise ValueError('Cannot identify this older folder. Check its files and recover it by hand.') from error
        shift(path, path.with_name(cid+'.00000000'+uuid.uuid4().hex[:16]+(retry or '')))

    def restore(self, path):
        if path.name.endswith('.erasing'):
            raise ValueError('An incomplete erase cannot be restored. Retry the erase.')
        shift(path, path.parent.parent/path.name.split('.')[0])
        tidy(path.parent)

    def deleted(self):
        rows = []
        with self.lock:
            for key, path in self.entries():
                legacy = LEGACY.fullmatch(path.name)
                if legacy:
                    cid, retry = legacy.groups()
                    stamp = '00000000'
                else:
                    cid, stamp, retry = ENTRY.fullmatch(path.name).groups()
                row = dict(id=cid, place=key, entry=path.name, erasing=bool(retry), legacy=bool(legacy),
                           deleted=datetime.fromtimestamp(int(stamp, 16), timezone.utc).isoformat() if int(stamp,16) else None,
                           name='Unreadable capture record', files=None, engineRuns=None,
                           folder=str(path.parent.parent), size=None)
                try:
                    row['size'] = tree_size(path)
                except (OSError, ValueError):
                    pass
                try:
                    doc = bin_record(path, cid)
                    row.update(name=str(doc['name']), created=str(doc['created']), files=len(doc['files']),
                               engineRuns=sum('task' in run and not run.get('engineRemoved') for run in doc['runs']))
                except (OSError, ValueError, KeyError, TypeError):
                    pass
                rows.append(row)
        return rows

    def command(self, body):
        op = body.get('op')
        if op == 'add':
            return self.add(body.get('path'))
        if op in ('choose', 'forget'):
            return getattr(self, op)(body.get('place'))
        raise ValueError('Unknown storage action.')
