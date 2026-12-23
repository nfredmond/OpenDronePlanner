"""Read camera metadata without altering the original. Missing evidence remains unknown."""
import math
import re
from collections import Counter
from pathlib import Path
from PIL import Image

CAMERA_SOURCES = {
    'embedded': 'Embedded image metadata',
    'uploaded': 'Supplied geo.txt',
    'mixed': 'Supplied geo.txt and embedded metadata',
    'csv': 'Camera CSV declared RTK or PPK fixed',
    'autel': 'Experimental Autel XT705 camera weights',
    'unknown': 'Unknown',
}


def position_source(run):
    """Expose only the declared input category. Camera notes, locations and names stay private."""
    record = run.get('positions') or {}
    source = record.get('source')
    if source == 'uploaded' and record.get('missing'):
        return 'mixed'
    return source if source in ('embedded', 'uploaded', 'csv', 'autel') else 'unknown'


def positive(value):
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) and number > 0 else None


def coordinate(values, ref, axes):
    if ref not in axes or len(values) != 3:
        raise ValueError('GPS hemisphere or DMS missing')
    d, m, s = map(float, values)
    if not 0 <= d <= (90 if axes == ('N', 'S') else 180) or not 0 <= m < 60 or not 0 <= s < 60:
        raise ValueError('Invalid GPS coordinate')
    return (d + m / 60 + s / 3600) * (-1 if ref == axes[1] else 1)


def dji_position(data):
    """Preserve reported XMP values in DJI and Autel's observed drone namespaces."""
    tags = {}
    for key in ('RtkFlag', 'RtkStdLon', 'RtkStdLat', 'RtkStdHgt', 'RtkDiffAge',
                'GimbalPitchDegree', 'GimbalYawDegree', 'GimbalRollDegree', 'FlightYawDegree',
                'RelativeAltitude', 'AbsoluteAltitude', 'FlightXSpeed', 'FlightYSpeed', 'FlightZSpeed'):
        m = re.search(rb'(?<![A-Za-z0-9_-])drone(?:-dji)?:' + key.encode() + rb'\s*=\s*["\x27]([+\-0-9.]{1,24})["\x27]', data)
        if m:
            try:
                value = float(m[1])
                if math.isfinite(value):
                    tags[key] = value
            except ValueError:
                pass
    return tags


def camera_labels(data):
    """Only known camera labels. Keep device, owner and serial identifiers out."""
    result = {}
    for tag, field in [('ProductName', 'product'), ('AltitudeType', 'altitudeType'), ('ShutterType', 'shutter')]:
        match = re.search(rb'(?<![A-Za-z0-9_-])drone(?:-dji)?:' + tag.encode() +
                          rb"""\s*=\s*["']([a-zA-Z0-9 ._+()/-]{1,48})["']""", data)
        if match and match[1].strip():
            result[field] = match[1].strip().decode('ascii')
    return result


def metadata(path):
    result = {}
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            fields = ex.get_ifd(34665)
            result.update(width=im.width, height=im.height, orientation=int(ex.get(274, 1)),
                          make=str(ex.get(271, '')).strip('\x00 ')[:100],
                          camera=str(ex.get(272, '')).strip('\x00 ')[:150],
                          captured=str(fields.get(36867, ex.get(36867, '')))[:50],
                          focalLength=positive(fields.get(37386, ex.get(37386))),
                          exposure=positive(fields.get(33434, ex.get(33434))))
            for tag, key in ((37521, 'subsecond'), (36881, 'timeOffset')):
                value = fields.get(tag, ex.get(tag))
                if isinstance(value, str):
                    result[key] = value.strip('\x00 ')[:20]
            gps = ex.get_ifd(34853)
            if gps.get(2) or gps.get(4):
                try:
                    lon = coordinate(gps.get(4), gps.get(3), ('E', 'W'))
                    lat = coordinate(gps.get(2), gps.get(1), ('N', 'S'))
                    if abs(lat) > 90 or abs(lon) > 180:
                        raise ValueError()
                    result['gps'] = [lon, lat]
                except (TypeError, ValueError, ZeroDivisionError):
                    result['metadataWarning'] = 'Missing or invalid GPS fields.'
        if path.suffix.lower() in ('.jpg', '.jpeg', '.tiff', '.tif', '.dng'):
            with path.open('rb') as stream:
                header = stream.read(256 * 1024)
                result.update(camera_labels(header))
                tags = dji_position(header)
                if tags:
                    result['telemetry'] = tags
                if path.suffix.lower() in ('.jpg', '.jpeg'):
                    # Readable EXIF and even a thumbnail can survive a partial download.
                    # A trailer may follow a valid JPEG, so this is only a review flag.
                    stream.seek(max(0,path.stat().st_size-8192))
                    if b'\xff\xd9' not in stream.read():
                        result['checkEnding'] = True
    except Exception:
        result['metadataWarning'] = 'Camera metadata could not be fully read.'
    return result


def audit(files):
    photos = [f for f in files if f['kind'] == 'photo']
    names = {Path(f['name']).stem.casefold() for f in photos
             if Path(f['name']).suffix.lower() in ('.jpg', '.jpeg')}
    pairs = [f['name'] for f in photos if Path(f['name']).suffix.lower() == '.dng'
             and Path(f['name']).stem.casefold() in names]
    counts = Counter(f['sha256'] for f in photos)
    flags = Counter(str(f['telemetry']['RtkFlag']) for f in photos if 'RtkFlag' in f.get('telemetry', {}))
    ranges = {}
    for tag in ('RtkStdLon','RtkStdLat','RtkStdHgt','RtkDiffAge'):
        values = [f['telemetry'][tag] for f in photos if tag in f.get('telemetry',{})]
        if values:
            ranges[tag]=[min(values),max(values),len(values)]
    cameras = sorted({f['camera'] for f in photos if f.get('camera')})
    sizes = sorted({(f['width'], f['height']) for f in photos if f.get('width') and f.get('height')})
    return dict(pairedRaw=pairs, duplicates=sum(n - 1 for n in counts.values()),
                withoutGPS=sum(not f.get('gps') for f in photos), withoutTime=sum(not f.get('captured') for f in photos),
                rotated=sum(f.get('orientation', 1) != 1 for f in photos), cameras=cameras, sizes=sizes,
                rtkFlags=dict(flags), reportedRanges=ranges, hasGeo=any(f['name'].casefold() == 'geo.txt' for f in files))
