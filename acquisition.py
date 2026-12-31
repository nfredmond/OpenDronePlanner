"""Field planning estimates. No flight identity, hardware access or certified accuracy."""
import csv
from datetime import datetime, timezone
import io
import math
import re
from statistics import fmean
from pyproj import Geod

GEOD = Geod(ellps='WGS84')
# Merge numerical/coordinate-rounding repeats only. This is not a GPS error model.
CENTER_TOLERANCE_M = .01


def optical_model(name, diagonal, width, height, interval):
    # The scale cancels. Only the ratio of sensor size to focal length is known.
    w = 12 * width / math.hypot(width, height)
    h = 12 * height / math.hypot(width, height)
    return dict(name=name, diagonal=diagonal, imageWidth=width, imageHeight=height,
                interval=interval, sensorWidth=w, sensorHeight=h,
                focalLength=6 / math.tan(math.radians(diagonal / 2)))


CAMERAS = {
    'mini12': optical_model('DJI Mini 4 Pro · 12 MP', 82.1, 4032, 3024, 2),
    'mini48': optical_model('DJI Mini 4 Pro · 48 MP', 82.1, 8064, 6048, 5),
    'm4e': optical_model('DJI Matrice 4E · wide', 84, 5280, 3956, .5),
}


def finite(x, label, low, high):
    try:
        value = float(x)
    except (TypeError, ValueError):
        raise ValueError(f'{label} is missing or invalid.') from None
    if isinstance(x, bool) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{label} must be between {low} and {high}.')
    return value


def camera_name(s):
    match = CAMERAS.get(s.get('cameraModel'))
    if match and all(math.isclose(s[k], match[k]) for k in
                     ('sensorWidth', 'sensorHeight', 'focalLength', 'imageWidth')):
        return match['name']
    return 'Custom geometry'


def valid_mark(value):
    if (not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,23}',value)
            or value.upper().startswith('CHK-')):
        raise ValueError('Use a short alphanumeric target ID without spaces or the reserved CHK- prefix.')
    return value


def validate_targets(targets):
    if not isinstance(targets, list) or len(targets) > 100:
        raise ValueError('Use up to 100 proposed field targets per plan.')
    seen=set()
    for index,t in enumerate(targets,1):
        if not isinstance(t, dict) or t.get('role') not in ('control', 'check', 'scale'):
            raise ValueError('Choose control, check or scale for each proposed target.')
        prefix={'control':'G','check':'C','scale':'S'}[t['role']]
        name=valid_mark(t.get('id',f'{prefix}{index:02d}')).casefold()
        if name in seen:
            raise ValueError('Give each proposed target a distinct ID.')
        seen.add(name)
        for k, limit in [('lon', 180), ('lat', 85)]:
            if not isinstance(t.get(k), (int, float)):
                raise ValueError('Target coordinates must be numeric.')
            finite(t[k], 'Target coordinate', -limit, limit)


def central_frames(m, s, points, fp):
    """Yield waypoint number, nadir frame radius and modeled height without assuming yaw."""
    if m.get('heightMode', 'relativeToStartPoint') != 'relativeToStartPoint':
        return
    for number, p in enumerate(points, 1):
        if (p['action'] != 'takePhoto' or p.get('unsupported')
                or p['gimbal'] != -90 or p.get('gimbalEnd') not in (None, -90)):
            continue
        agl = p['alt']
        if s['terrain']:
            if p.get('ground') is None or s['homeElevation'] is None:
                continue
            agl += s['homeElevation'] - p['ground']
        if agl > 0:
            yield number, .5 * min(fp['width'], fp['height']) * agl / s['altitude'], agl


def distinct_centers(frames):
    """Retain the widest circle per repeated horizontal position, in input order.

    Test neighboring metric buckets so rounding across a bucket boundary is
    harmless. Process wide circles first and never move their centers or grow
    groups transitively along a line of nearly coincident points.
    """
    buckets = {}
    tolerance = CENTER_TOLERANCE_M
    keep = set()
    for i in sorted(range(len(frames)), key=lambda i: -frames[i][2]):
        x, y = frames[i][:2]
        u, v = math.floor(x / tolerance), math.floor(y / tolerance)
        if any(math.hypot(x-a, y-b) <= tolerance
               for col in (u-1, u, u+1) for row in (v-1, v, v+1)
               for a, b in buckets.get((col, row), ())):
            continue
        buckets.setdefault((u, v), []).append((x, y))
        keep.add(i)
    return [frame for i, frame in enumerate(frames) if i in keep]


def estimate(m, s, points, fp):
    targets = m.get('targets', [])
    validate_targets(targets)
    views = [0] * len(targets)
    unknown = sum(p['action'] == 'takePhoto' for p in points)
    pixels = []
    disks = []
    timed = s['action'] == 'none' or not s['straight']
    camera = camera_name(s)
    interval = s['interval']
    if camera != 'Custom geometry':
        interval = max(interval, CAMERAS[s['cameraModel']]['interval'])
    # A target inside the inscribed circle stays inside a nadir frame regardless
    # of yaw. Corners outside that circle are deliberately not counted.
    frames = []
    for number, radius, agl in central_frames(m, s, points, fp):
        p = points[number-1]
        unknown -= 1
        pixels.append(fp['gsd'] * agl / s['altitude'])
        # Use local metric offsets, including when a plan crosses the date line.
        bearing, _, distance = GEOD.inv(points[0]['lon'], points[0]['lat'], p['lon'], p['lat'])
        angle = math.radians(bearing)
        frames.append((distance * math.sin(angle), distance * math.cos(angle), radius, number))
    for _, _, radius, number in distinct_centers(frames):
        p = points[number-1]
        disks.append([p['lon'],p['lat'],radius])
        for i, t in enumerate(targets):
            if GEOD.inv(t['lon'], t['lat'], p['lon'], p['lat'])[2] <= radius:
                views[i] += 1
    return dict(camera=camera, interval=interval,
                speedLimit=fp['photoSpacing'] / interval,
                secondsBetween=fp['photoSpacing'] / s['speed'],
                motionPixels=s['speed'] * 100 / s['shutterDenominator'] / fp['gsd'] if timed else None,
                timed=timed, targetPixels=s['targetWidthCm'] / fp['gsd'],
                targetViews=views if pixels else [None] * len(views),
                routeGsd=[min(pixels), max(pixels)] if pixels else None,
                excludedPhotos=unknown, nadirPhotos=len(pixels), coverage=disks,
                differentRoute=bool(points) and any(
                    p['speed'] != s['speed'] or p['gimbal'] != s['gimbal'] or
                    (not s['terrain'] and p['alt'] != s['altitude']) for p in points))


def _fix_time(value, row):
    """Use the logger's ISO timestamps. Compare instants, including any UTC offset."""
    try:
        # Use the same 00..23 clock on every runtime. Newer ISO parsers can
        # normalize 24:00 to the following date, unlike the phone logger.
        if not re.fullmatch(r'\d{4}-\d\d-\d\d[T ](?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)', value):
            raise ValueError
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError(f'Check time_utc at row {row}. Include the date, seconds and Z or a UTC offset.') from None


def _phone_rows(text):
    if not isinstance(text, str) or len(text) > 4_000_000:
        raise ValueError('Use a CSV of up to 4 million characters for one stationary visit.')
    reader = csv.reader(io.StringIO(text.lstrip('\ufeff')), strict=True)
    header = [s.strip().lower() for s in next(reader, [])]
    if len(set(header)) != len(header) or not {'latitude', 'longitude'} <= set(header):
        raise ValueError('Use a CSV header with latitude and longitude in decimal degrees.')
    idx = [header.index(k) for k in ('longitude', 'latitude')]
    target_index = header.index('target') if 'target' in header else None
    time_index = header.index('time_utc') if 'time_utc' in header else None
    raw, times, target = [], [], None
    for n, row in enumerate(reader, 2):
        if not row:
            continue
        if len(row) != len(header) or len(raw) >= 50000:
            raise ValueError(f'Check row {n}. Use up to 50,000 fixes with consistent columns.')
        if target_index is not None:
            name = row[target_index].strip()
            if '\ufffd' in name:
                raise ValueError(f'Unreadable target ID at row {n}. Export the original file as UTF-8 CSV.')
            if not name or len(name) > 80 or not name.isprintable():
                raise ValueError(f'Check the target ID at row {n}. Use 1 to 80 visible characters.')
            if target is not None and name != target:
                raise ValueError(f'The target changes at row {n}. Use one target per visit.')
            target = name
        if time_index is not None:
            stamp = _fix_time(row[time_index].strip(), n)
            if times and stamp <= times[-1]:
                raise ValueError(f'Check time_utc at row {n}. Each fix must be later than the previous fix.')
            times.append(stamp)
        raw.append((finite(row[idx[0]], f'Row {n} longitude', -180, 180),
                    finite(row[idx[1]], f'Row {n} latitude', -90, 90)))
    if len(raw) < 2:
        raise ValueError('Include at least two fixes in time order from one stationary visit.')
    return raw, times, target


def _visit(raw, times, target, reference):
    """Center and scatter in a local azimuthal equidistant frame, never a control fix."""
    xy = []
    for pt in raw:
        a, _, d = GEOD.inv(*raw[0], *pt)
        if d > 1000:
            raise ValueError('Fixes are over 1 km apart. Check coordinate order or split the visits.')
        xy.append((d * math.sin(math.radians(a)), d * math.cos(math.radians(a))))
    def center(pts):
        return tuple(map(fmean, zip(*pts)))
    x, y = center(xy)
    lon, lat, _ = GEOD.fwd(*raw[0], math.degrees(math.atan2(x, y)), math.hypot(x, y))
    distances = sorted(math.dist(v, (x, y)) for v in xy)
    half = len(xy) // 2
    stride = max(1, math.ceil(len(xy) / 600))
    result = dict(role='scouting', target=target, timing=None,
                count=len(xy), distinct=len(set(raw)), latitude=lat, longitude=lon,
                radius95=distances[math.ceil(.95 * len(xy)) - 1], maximum=distances[-1],
                drift=math.dist(center(xy[:half]), center(xy[-half:])),
                offsets=[[a - x, b - y] for a, b in xy[::stride]],
                accuracy=None, warning='The radius describes scatter around this visit’s mean. '
                'Repeated fixes can share the same bias. No absolute accuracy or height is established.')
    if times:
        result['timing'] = dict(firstUtc=times[0].isoformat(), lastUtc=times[-1].isoformat(),
                                elapsedSeconds=(times[-1]-times[0]).total_seconds(),
                                longestGapSeconds=max((b-a).total_seconds() for a,b in zip(times,times[1:])))
    if reference is not None:
        if not isinstance(reference,dict):
            raise ValueError('Enter the independently known WGS 84 position of the same target.')
        ref_lon=finite(reference.get('longitude'),'Reference longitude',-180,180)
        ref_lat=finite(reference.get('latitude'),'Reference latitude',-90,90)
        a,_,d=GEOD.inv(ref_lon,ref_lat,lon,lat)
        if d>1000:
            raise ValueError('Reference is over 1 km from the visit. Check the point, datum and coordinate order.')
        result['reference']=dict(distance=d,east=d*math.sin(math.radians(a)),north=d*math.cos(math.radians(a)))
    # Keep the early doublings and sample the rest of the visit. Each mean includes
    # all fixes so far, regardless of recording interval. No time weighting or interpolation.
    counts = set(range(1, len(xy), math.ceil(len(xy)/60)))
    counts.update(1 << i for i in range(len(xy).bit_length()))
    counts.add(len(xy))
    result['running']=[]
    sx = sy = 0.
    for count,(dx,dy) in enumerate(xy,1):
        sx += dx
        sy += dy
        if count not in counts:
            continue
        mx,my = (x,y) if count == len(xy) else (sx/count,sy/count)
        item=dict(count=count,shift=math.hypot(mx-x,my-y),fromFirstM=math.hypot(mx,my),
                  elapsedSeconds=(times[count-1]-times[0]).total_seconds() if times else None)
        if reference is not None:
            cx,cy,_=GEOD.fwd(*raw[0],math.degrees(math.atan2(mx,my)),math.hypot(mx,my))
            item['distance']=GEOD.inv(ref_lon,ref_lat,cx,cy)[2]
        result['running'].append(item)
    return result


def phone_summary(text, reference=None, repeat=None):
    """Keep separate visits separate, including when both files have identical coordinates."""
    try:
        raw, times, target = _phone_rows(text)
        result = _visit(raw, times, target, reference)
        if repeat is None:
            return result
        other, clock, marker = _phone_rows(repeat)
        if target is not None and marker is not None and marker != target:
            raise ValueError('Target IDs differ. Choose a return visit to the same target.')
        if times and clock and clock[0] <= times[-1]:
            raise ValueError('The return visit must start after the first visit ends. Check for a repeated file or reversed visits.')
        if not (times and clock) and raw == other:
            raise ValueError('The fixes are identical. Use two separate visits with time_utc to confirm their order.')
        second = _visit(other, clock, marker, reference)
    except csv.Error:
        raise ValueError('Check CSV quoting and column lengths in each phone visit.') from None
    delta=GEOD.inv(result['longitude'],result['latitude'],second['longitude'],second['latitude'])[2]
    if delta>1000:
        raise ValueError('The two visits are over 1 km apart. Choose the same target.')
    result['repeat']=dict(distance=delta,radius95=second['radius95'],count=second['count'],distinct=second['distinct'],
                          reference=second.get('reference'),target=marker,timing=second['timing'],
                          gapSeconds=(clock[0]-times[-1]).total_seconds() if times and clock else None)
    return result
