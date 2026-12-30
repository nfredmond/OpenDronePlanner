"""Read P4 RTK exposure intervals without changing camera positions or survey records."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
import math
import re
import stat
from statistics import median

from acquisition import GEOD, finite
from capture_spacing import camera_time, position, review as spacing_review
from storage import plain


MAX_BYTES = 4 * 1024**2
GPS_EPOCH = datetime(1980, 1, 6)
LOG_NAME = re.compile(r'([0-9]{3}_[0-9]{4})_Timestamp\.MRK', re.I | re.ASCII)
DECIMAL = re.compile(r'[+-]?[0-9]+(?:\.[0-9]+)?')


@dataclass(frozen=True)
class Event:
    index: int
    micros: int
    lon: float
    lat: float
    height: float
    flag: int


def event(line):
    """Require the tab-separated layout in the EuroSDR Phantom 4 RTK files."""
    def number(text, unit, lo, hi):
        value, suffix = text.strip().split(',')
        if suffix != unit or not DECIMAL.fullmatch(value):
            raise ValueError()
        return finite(value, unit, lo, hi)

    parts = [v.strip() for v in line.split('\t')]
    idx, sec, week, north, east, down, lat, lon, height, sigma, flag = parts
    if (not re.fullmatch(r'[1-9][0-9]{0,3}',idx) or not re.fullmatch(r'\[[0-9]{1,4}\]',week)
            or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6})?',sec)
            or not re.fullmatch(r'[0-9]{1,3},Q',flag)):
        raise ValueError()
    whole, _, fraction = sec.partition('.')
    if int(whole) >= 604800:
        raise ValueError()
    micros = (604800 * int(week[1:-1]) + int(whole)) * 1_000_000 + int(fraction.ljust(6,'0'))
    # Validate the layout only. Do not apply an antenna offset or infer weights.
    for value, unit in ((north,'N'),(east,'E'),(down,'V')):
        number(value,unit,-10000,10000)
    if len(sigma.split(',')) != 3:
        raise ValueError()
    for value in sigma.split(','):
        if not DECIMAL.fullmatch(value.strip()):
            raise ValueError()
        finite(value, 'Reported deviation', 0, 10000)
    return Event(int(idx), micros, number(lon,'Lon',-180,180), number(lat,'Lat',-90,90),
                 number(height,'Ellh',-50000,50000), int(flag[:-2]))


def read_events(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Choose a nonempty Phantom 4 RTK exposure log up to 4 MiB.')
    events = {}
    last = None
    for n, line in enumerate(data.splitlines(),1):
        try:
            if len(line)>512:
                raise ValueError()
            row = event(line.decode('ascii'))
        except ValueError:
            raise ValueError(f'Check the Phantom 4 RTK exposure log at line {n}. Use the original tab-separated file.') from None
        if last and (row.index <= last.index or row.micros <= last.micros):
            raise ValueError(f'Exposure numbers and GPS times must increase. Check line {n}.')
        events[row.index] = last = row
    return events


def evaluate(name, data, frames):
    match = LOG_NAME.fullmatch(name)
    if not match:
        raise ValueError('Use a Phantom 4 RTK file named like 100_0004_Timestamp.MRK.')
    prefix = match[1] + '_'
    pattern = re.compile(prefix + r'([0-9]{4})\.JPG', re.I | re.ASCII)
    events = read_events(data)
    photos = {}
    for f in frames:
        key = pattern.fullmatch(f['name'])
        if not key:
            continue
        i = int(key[1])
        if i in photos:
            raise ValueError('Two photos have the same exposure number. Check the original filenames.')
        photos[i] = f
    paired = sorted(photos.keys() & events.keys())
    if not paired:
        raise ValueError(f'No matching {prefix}####.JPG files in this camera group. Check the log and selection.')
    times, shifts, offsets = {}, [], set()
    for i in paired:
        photo, row = photos[i], events[i]
        if (photo.get('make') or '').upper() != 'DJI' or photo.get('camera')!='FC6310R':
            raise ValueError('This log check supports original Phantom 4 RTK (FC6310R) JPEGs only.')
        tags, xy = photo.get('telemetry',{}), position(photo)
        clock = camera_time(photo)
        z = tags.get('AbsoluteAltitude')
        # These tolerances test agreement between two records of the same
        # exposure. Neither record is an independent check of the other.
        if (not xy or clock is None or type(z) not in (int, float) or not math.isfinite(z)
                or type(tags.get('RtkFlag')) not in (int, float) or tags['RtkFlag'] != row.flag
                or GEOD.inv(*xy,row.lon,row.lat)[2] > .05 or abs(z-row.height) > .05):
            raise ValueError(f"Cannot match {photo['name']}. Check its GPS, camera time, height and raw RTK flag.")
        times[i] = clock
        offsets.add(photo.get('timeOffset') or '')
        shifts.append(row.micros/1e6 - (clock-GPS_EPOCH).total_seconds())
    # GPS and camera time are different clocks. Check plausibility without
    # treating GPS time as UTC. A declared offset narrows the allowed range.
    offset = next(iter(offsets))
    zone = 0
    if offset:
        zone = (int(offset[1:3])*3600 + int(offset[4:])*60) * (-1 if offset[0]=='-' else 1)
    if (len(offsets)!=1 or max(abs(s+zone) for s in shifts) > (120 if offset else 15*3600)
            or max(shifts)-min(shifts) > 1.1
            or any(times[b] < times[a] for a,b in zip(paired,paired[1:]))):
        raise ValueError('Log times disagree with the camera clock. Check the flight, date and camera time settings.')

    pairs, speeds, camera = [], [], []
    for a,b in zip(paired,paired[1:]):
        if b != a + 1:
            continue
        dt = (events[b].micros-events[a].micros)/1e6
        pairs.append(dict(first=photos[a]['name'],second=photos[b]['name'],seconds=dt))
        speeds.append(GEOD.inv(*photos[a]['gps'],*photos[b]['gps'])[2]/dt)
        camera.append((times[b]-times[a]).total_seconds())
    intervals = [p['seconds'] for p in pairs]
    typical = median(intervals) if pairs else None
    alerts = [p for p in pairs if len(pairs)>=4 and p['seconds']>=1.8*typical]
    alerts.sort(key=lambda p:-p['seconds'])
    no_photo = sorted(events.keys()-photos.keys())
    no_event = sorted(photos.keys()-events.keys())
    ids = events.keys() | photos.keys()
    return dict(file=name,events=len(events),photos=len(photos),matched=len(paired),pairs=len(pairs),
                absent=max(ids)-min(ids)+1-len(ids),
                wholeSeconds=sum(not photos[i].get('subsecond') for i in paired),
                seconds=typical,cameraSeconds=median(camera) if pairs else None,
                speedMps=median(speeds) if pairs else None,
                flags=dict(Counter(str(events[i].flag) for i in paired)),
                withoutPhoto=len(no_photo),withoutEvent=len(no_event),
                missingPhotos=[f'{prefix}{i:04d}.JPG' for i in no_photo[:5]],
                missingEvents=[photos[i]['name'] for i in no_event[:5]],
                alerts=alerts[:100],alertCount=len(alerts))


def review(owner, body):
    name = body.get('file')
    if not isinstance(name,str) or not LOG_NAME.fullmatch(name):
        raise ValueError('Choose an original Phantom 4 RTK log such as 100_0004_Timestamp.MRK.')
    with owner.lock:
        capture = owner.read(body['id'])
        entry = next((f for f in capture['files'] if f['kind']=='sidecar' and f['name']==name),None)
        if not entry:
            raise ValueError('Select an exposure log from this capture.')
        folder = owner.capture_path(capture['id'])/'media'
        try:
            plain(folder)
            path = folder/name
            if not stat.S_ISREG(plain(path).st_mode):
                raise ValueError('Choose an original exposure log file.')
            with path.open('rb') as stream:
                data = stream.read(MAX_BYTES+1)
        except OSError:
            raise ValueError('Cannot read the exposure log. Reconnect the drive and check the original.') from None
    if len(data)>MAX_BYTES:
        raise ValueError('Choose an exposure log up to 4 MiB.')
    if len(data)!=entry['size'] or hashlib.sha256(data).hexdigest()!=entry['sha256']:
        raise ValueError('Exposure log changed since import. Check the original file.')
    selected = spacing_review(capture,{k:body.get(k) for k in ('files','reviewRevision','group')})
    names = set(selected.get('names',[]))
    return evaluate(name,data,[f for f in capture['files'] if f['name'] in names])
