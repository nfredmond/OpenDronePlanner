"""Folders that hold captures. Each added folder is marked, so another drive cannot stand in for it."""
import hashlib
import json
import os
import re
import shutil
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


def listing(folder):
    """Size and time of every regular file, by relative path."""
    rows = {}
    for path in sorted(folder.rglob('*')):
        if path.is_symlink():
            raise ValueError('This capture contains a link: '+path.name+'. Move it by hand.')
        if path.is_file():
            stat = path.stat()
            rows[path.relative_to(folder).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return rows


def verified_copy(source, target):
    """Read the written bytes back and compare them with the source."""
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open('rb') as reader, target.open('wb') as writer:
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
            if any((folder/BIN/cid).is_dir() for folder in self.folders()):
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
            rows = [(p['id'], Path(p['path']), p['state']) for p in self.status()]
            root = next((path for key, path, state in rows if key == ident and state == 'ready'), None)
            if root is None:
                raise ValueError('Choose a connected storage folder.')
            source = self.path(cid)
        target = root/cid
        if source.parent == root:
            raise ValueError('This capture is already in that folder.')
        if target.exists():
            raise ValueError('That folder already holds a capture with this identifier.')
        root.mkdir(parents=True, exist_ok=True)
        old = source.parent/'.odp-moved'/cid
        if os.stat(source).st_dev == os.stat(root).st_dev:
            with guard, self.lock:
                shift(source, target)
            return target, False
        first = listing(source)
        size = sum(row[0] for row in first.values())
        if free_bytes(root) < size+MARGIN:
            raise ValueError(f'This capture needs {size_text(size)} plus a 1 GB reserve. {root} has {size_text(free_bytes(root))} free.')
        work = root/'.odp-moving'/cid
        if work.exists():
            shutil.rmtree(work)
        try:
            work.mkdir(parents=True, mode=0o700)
            done = 0
            for name, row in first.items():
                note(f'Copying and checking {size_text(done)} of {size_text(size)}')
                verified_copy(source/name, work/name)
                done += row[0]
            with guard, self.lock:
                # Bring over anything saved while the large files were copied.
                last = listing(source)
                changed = [name for name, row in last.items() if first.get(name) != row]
                if sum(last[name][0] for name in changed) > LATE:
                    raise ValueError('This capture changed during the move. Nothing was moved. Try again when imports and exports finish.')
                for name in first.keys()-last.keys():
                    (work/name).unlink()
                for name in changed:
                    verified_copy(source/name, work/name)
                for folder in source.rglob('*'):
                    if folder.is_dir():
                        (work/folder.relative_to(source)).mkdir(parents=True, exist_ok=True)
                if {name: row[0] for name, row in listing(work).items()} != {name: row[0] for name, row in last.items()}:
                    raise ValueError('The copy does not match. Nothing was moved.')
                old.parent.mkdir(exist_ok=True)
                if old.exists():
                    shutil.rmtree(old)
                shift(work, target)
                try:
                    shift(source, old)
                except ValueError:
                    shift(target, work)
                    raise
        except OSError as error:
            raise ValueError('The move stopped and the original was kept: '+(error.strerror or str(error))) from error
        finally:
            shutil.rmtree(work, ignore_errors=True)
            tidy(work.parent)
        note('Removing the earlier copy')
        shutil.rmtree(old, ignore_errors=True)
        tidy(old.parent)
        return target, True

    def discard(self, cid, guard):
        """Set a capture aside on its own drive. Nothing is erased and no space is freed."""
        with guard, self.lock:
            source = self.path(cid)
            target = source.parent/BIN/cid
            if target.exists():
                raise ValueError('An earlier copy of this capture is already in Deleted captures. Restore or erase that copy first.')
            target.parent.mkdir(exist_ok=True, mode=0o700)
            try:
                shift(source, target)
            finally:
                tidy(target.parent)

    def binned(self, cid):
        found = [folder/BIN/cid for folder in self.folders() if (folder/BIN/cid).is_dir()]
        if len(found) != 1:
            raise ValueError('This deleted capture is not on a connected drive.' if not found else
                             'This deleted capture is in two storage folders. Move one copy out by hand.')
        return found[0]

    def restore(self, cid, guard):
        with guard, self.lock:
            source = self.binned(cid)
            if any((folder/cid).exists() for folder in self.folders()):
                raise ValueError('The library already holds a capture with this identifier. Nothing was restored.')
            shift(source, source.parent.parent/cid)
            tidy(source.parent)

    def erase(self, cid, guard):
        """Rename first. A blocked or interrupted erase never leaves a partial capture that looks restorable."""
        with guard, self.lock:
            source = self.binned(cid)
            work = source.with_name(cid+'.erasing')
            if work.exists():
                shutil.rmtree(work)
            shift(source, work)
        self.sweep(work.parent)

    @staticmethod
    def sweep(folder):
        for work in folder.glob('*.erasing'):
            shutil.rmtree(work, ignore_errors=True)
        tidy(folder)

    def set_aside(self):
        with self.lock:
            return [path for folder in self.folders() for path in sorted((folder/BIN).glob('*'))
                    if CID.fullmatch(path.name) and path.is_dir()]

    def deleted(self):
        """Every capture set aside on a connected drive, with the space it still uses."""
        rows = []
        for folder in self.folders():
            self.sweep(folder/BIN)
        for path in self.set_aside():
            row = dict(id=path.name, name='Unreadable capture record', files=None, engineRuns=None,
                       folder=str(path.parent.parent), size=sum(p.stat().st_size for p in path.rglob('*') if p.is_file()))
            try:
                doc = read_json(path/'capture.json')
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
