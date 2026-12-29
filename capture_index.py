"""Small navigation records. Never use this display cache for processing or accuracy evidence."""
from collections import Counter
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import re

MAP_ASSETS = {'orthophoto.tif', 'dsm.tif', 'dtm.tif'}
UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError)


def identity(path: Path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def label(value, limit=180):
    return value[:limit] if isinstance(value, str) else ''


def recorded_days(files):
    """First and last valid camera clock dates. Do not infer a timezone or survey date."""
    days = set()
    for file in files:
        if file.get('kind') != 'photo':
            continue
        stamp = label(file.get('captured'), 19)
        if len(stamp) != 19:
            continue
        try:
            days.add(datetime.strptime(stamp, '%Y:%m:%d %H:%M:%S').date().isoformat())
        except ValueError:
            continue
    return [min(days), max(days)] if len(days) > 1 else list(days)


def summary(capture):
    files = capture['files']
    runs = []
    for run in capture['runs']:
        assets = [a for a in (run.get('assets') or []) if a in MAP_ASSETS]
        progress = run.get('progress')
        runs.append(dict(id=label(run['id'], 32), status=label(run['status'], 48), assets=assets,
                         progress=progress if type(progress) in (float, int) and 0 <= progress <= 1 else None))
    return dict(id=capture['id'], name=label(capture['name']), created=label(capture['created'], 48),
                practice=bool(capture.get('practice')),
                client=label(capture.get('client')), operator=label(capture.get('operator')),
                missionName=label((capture.get('mission') or {}).get('name')),
                fileCount=len(files), photoCount=sum(f['kind']=='photo' for f in files),
                cameraDates=recorded_days(files), runs=runs)


def map_summary(doc):
    products = doc['products']
    dates = sorted({p['date'] for p in products if p.get('date')})
    return dict(mapCount=len(products), practice=any(p['source']['type']=='example' for p in products),
                mapDates=dates, observationCount=sum(not m.get('archived') for m in doc['measurements']))


class CaptureIndex:
    """Derived, per-service cache. Read at most one full record at a time on first open."""
    def __init__(self):
        self.captures = {}
        self.maps = {}

    @staticmethod
    def entry(store, key, path, load):
        stamp = identity(path)
        current = store.get(key)
        if not current or current[0] != stamp:
            current = (stamp, load())
            store[key] = current
        return current[1]

    def library(self, atlas):
        entries = []
        unavailable = 0
        owner = atlas.owner
        with atlas.lock, owner.lock:
            active = set()
            records = list(owner.storage.records())
            copies = Counter(path.parent.name for path in records)
            for path in records:
                cid = path.parent.name
                try:
                    if copies[cid] > 1:
                        raise ValueError('This capture exists in two storage folders.')
                    if not re.fullmatch('[0-9a-f]{32}', cid):
                        raise ValueError('Unexpected capture folder.')
                    item = self.entry(self.captures, cid, path, lambda: summary(owner.read(cid)))
                except UNREADABLE:
                    unavailable += 1
                    continue
                active.add(cid)
                if path.parent.parent != owner.storage.default:
                    item = {**item, 'folder': str(path.parent.parent)}
                catalog = path.parent/'atlas'/'catalog.json'
                try:
                    if catalog.exists():
                        layers = self.entry(self.maps, cid, catalog, lambda: map_summary(atlas.read(cid)))
                    else:
                        self.maps.pop(cid, None)
                        layers = dict(mapCount=0, mapDates=[], practice=False, observationCount=0)
                except UNREADABLE:
                    # Original media can still be inspected if only a map catalog needs repair.
                    layers = dict(mapCount=None, mapDates=[], practice=False, observationCount=None)
                entries.append(deepcopy({**item, **layers, 'practice':item['practice'] or layers['practice']}))
            for store in (self.maps, self.captures):
                for cid in store.keys() - active:
                    del store[cid]
        entries.sort(key=lambda c: (c['created'], c['id']), reverse=True)
        return dict(entries=entries, unavailable=unavailable, deleted=len(owner.storage.set_aside()))
