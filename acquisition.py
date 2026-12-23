"""Field planning estimates. No flight identity, hardware access or certified accuracy."""
import csv
import io
import math
import re
from statistics import fmean
from pyproj import Geod

GEOD = Geod(ellps='WGS84')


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


def estimate(m, s, points, fp):
    targets = m.get('targets', [])
    validate_targets(targets)
    views = [0] * len(targets)
    unknown = 0
    pixels = []
    disks = []
    timed = s['action'] == 'none' or not s['straight']
    camera = camera_name(s)
    interval = s['interval']
    if camera != 'Custom geometry':
        interval = max(interval, CAMERAS[s['cameraModel']]['interval'])
    # A target inside the inscribed circle stays inside a nadir frame regardless
    # of yaw. Corners outside that circle are deliberately not counted.
    for p in points:
        if p['action'] != 'takePhoto':
            continue
        agl = p['alt']
        if s['terrain']:
            if p.get('ground') is None or s['homeElevation'] is None:
                unknown += 1
                continue
            agl += s['homeElevation'] - p['ground']
        if (m.get('heightMode', 'relativeToStartPoint') != 'relativeToStartPoint'
                or agl <= 0 or p['gimbal'] != -90 or p.get('gimbalEnd') not in (None, -90)):
            unknown += 1
            continue
        pixels.append(fp['gsd'] * agl / s['altitude'])
        radius = .5 * min(fp['width'], fp['height']) * agl / s['altitude']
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


def phone_summary(text, reference=None, repeat=None):
    """Center and scatter in a local azimuthal equidistant frame, never a control fix."""
    if not isinstance(text, str) or len(text) > 4_000_000:
        raise ValueError('Use a CSV of up to 4 million characters for one stationary visit.')
    reader = csv.reader(io.StringIO(text.lstrip('\ufeff')), strict=True)
    header = [s.strip().lower() for s in next(reader, [])]
    if len(set(header)) != len(header) or not {'latitude', 'longitude'} <= set(header):
        raise ValueError('Use a CSV header with latitude and longitude in decimal degrees.')
    idx = [header.index(k) for k in ('longitude', 'latitude')]
    raw = []
    for n, row in enumerate(reader, 2):
        if not row:
            continue
        if len(row) != len(header) or len(raw) >= 50000:
            raise ValueError(f'Check row {n}. Use up to 50,000 fixes with consistent columns.')
        raw.append((finite(row[idx[0]], f'Row {n} longitude', -180, 180),
                    finite(row[idx[1]], f'Row {n} latitude', -90, 90)))
    if len(raw) < 2:
        raise ValueError('Include at least two fixes in time order from one stationary visit.')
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
    result = dict(role='scouting', count=len(xy), distinct=len(set(raw)), latitude=lat, longitude=lon,
                radius95=distances[math.ceil(.95 * len(xy)) - 1], maximum=distances[-1],
                drift=math.dist(center(xy[:half]), center(xy[-half:])),
                offsets=[[a - x, b - y] for a, b in xy[::stride]],
                accuracy=None, warning='The radius describes scatter around this visit’s mean. '
                'Repeated fixes can share the same bias. No absolute accuracy or height is established.')
    if reference is not None:
        if not isinstance(reference,dict):
            raise ValueError('Enter the independently known WGS 84 position of the same target.')
        ref_lon=finite(reference.get('longitude'),'Reference longitude',-180,180)
        ref_lat=finite(reference.get('latitude'),'Reference latitude',-90,90)
        a,_,d=GEOD.inv(ref_lon,ref_lat,lon,lat)
        if d>1000:
            raise ValueError('Reference is over 1 km from the visit. Check the point, datum and coordinate order.')
        result['reference']=dict(distance=d,east=d*math.sin(math.radians(a)),north=d*math.cos(math.radians(a)))
    if repeat is not None:
        second=phone_summary(repeat, reference)
        delta=GEOD.inv(lon,lat,second['longitude'],second['latitude'])[2]
        if delta>1000:
            raise ValueError('The two visits are over 1 km apart. Choose the same target.')
        result['repeat']=dict(distance=delta,radius95=second['radius95'],count=second['count'],
                              reference=second.get('reference'))
    # Selected cumulative means show drift or convergence. No assumption of independent samples.
    sequence=[]
    count=1
    while count<len(xy):
        sequence.append(count)
        count*=2
    sequence.append(len(xy))
    result['running']=[]
    for count in sequence:
        mx,my=center(xy[:count])
        item=dict(count=count,shift=math.hypot(mx-x,my-y))
        if reference is not None:
            cx,cy,_=GEOD.fwd(*raw[0],math.degrees(math.atan2(mx,my)),math.hypot(mx,my))
            item['distance']=GEOD.inv(ref_lon,ref_lat,cx,cy)[2]
        result['running'].append(item)
    return result
