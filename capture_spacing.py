"""Compare recorded exposures and preview a flat-ground, nadir-only camera model.

This is an inspection aid. Neither the footprint counts nor the timing flags are
used for control, measurement, run selection or reporting positional accuracy.
"""
import base64
from collections import Counter, defaultdict
from datetime import datetime
import io
import math
import re
from statistics import median

import numpy as np
from PIL import Image
from pyproj import Transformer

from acquisition import CAMERAS, GEOD, finite
from imagery import audit
from survey import digest


def camera_time(f):
    """Compare camera wall times within a day and offset only. Never assume UTC."""
    stamp = f.get('captured') or ''
    fraction = f.get('subsecond') or ''
    offset = f.get('timeOffset') or ''
    if (not re.fullmatch(r'\d{4}:\d\d:\d\d \d\d:\d\d:\d\d', stamp)
            or not re.fullmatch(r'[0-9]{0,12}', fraction)
            or (offset and not re.fullmatch(r'[+-](?:0\d|1[0-4]):[0-5]\d', offset))):
        return None
    try:
        return datetime.strptime(stamp, '%Y:%m:%d %H:%M:%S').replace(
            microsecond=int((fraction + '000000')[:6]))
    except ValueError:
        return None


def position(f):
    pair = f.get('gps')
    if (isinstance(pair, (tuple, list)) and len(pair) == 2
            and all(type(v) in (int, float) for v in pair)
            and abs(pair[0]) <= 180 and abs(pair[1]) <= 85):
        return pair
    return None


def plan_comparison(mission, frames):
    """Inspect proximity to explicit photo waypoints, without assigning exposures."""
    waypoints = mission.get('points') if isinstance(mission, dict) else None
    if not isinstance(waypoints, list):
        raise ValueError('Link a plan with photo waypoints to make this comparison.')
    shots = []
    for number, p in enumerate(waypoints, 1):
        if isinstance(p, dict) and p.get('action') == 'takePhoto':
            xy = position({'gps': [p.get('lon'), p.get('lat')]})
            if not xy:
                raise ValueError(f'Check the planned position at waypoint {number}.')
            shots.append((number, xy))
    if not shots:
        raise ValueError('The linked plan has no explicit photo waypoints. Timed shots have no saved positions.')
    located = [f for f in frames if position(f)]
    if not located:
        raise ValueError('No photo positions are available in this camera group.')
    if len(shots) > 5000 or len(located) > 5000:
        raise ValueError('Compare up to 5,000 photo waypoints and 5,000 recorded positions at a time.')

    # Straight chords between points on the ellipsoid cannot exceed surface
    # distance. Use them only to prune candidates, then compare WGS 84 geodesics.
    to_xyz = Transformer.from_crs(4979, 4978, always_xy=True)
    # Repeated GPS fixes are common in stopped sequences. Give tied locations
    # a stable representative and keep their exposure count in the summary.
    unique = {}
    for f in located:
        xy = tuple(f['gps'])
        unique[xy] = min(f['name'], unique.get(xy, f['name']))
    locations = list(unique)
    lons, lats = zip(*locations)
    xyz = np.column_stack(to_xyz.transform(lons, lats, [0.] * len(locations)))
    rows = []
    for number, point in shots:
        delta = xyz - to_xyz.transform(*point, 0.)
        squared = np.einsum('ij,ij->i', delta, delta)
        first = locations[int(squared.argmin())]
        upper = GEOD.inv(*point, *first)[2]
        candidates = np.flatnonzero(squared <= (upper + 1e-6) ** 2)
        distance, name = min((GEOD.inv(*point, *locations[i])[2], unique[locations[i]]) for i in candidates)
        rows.append(dict(waypoint=number, position=point, name=name, meters=distance))
    uses = Counter(r['name'] for r in rows)
    for row in rows:
        row['uses'] = uses[row['name']]
    rows.sort(key=lambda r: -r['meters'])
    steps = [GEOD.inv(*a, *b)[2] for (i, a), (j, b) in zip(shots, shots[1:]) if j == i + 1]
    return dict(rows=rows, medianM=median(r['meters'] for r in rows),
                spacingM=median(steps) if steps else None, pairs=len(steps),
                positioned=len(located), positions=len(locations), distinct=len(uses))


def valid_frames(c):
    # Keep original decisions and current engine settings separate from this
    # check. Viewing both RAW and JPEG at one exposure would double its support.
    omitted = {f['name'] for f in c.get('excludedPhotos', [])}
    raw = set(audit(c['files'])['pairedRaw'])
    seen, skipped, groups = set(), Counter(), defaultdict(list)
    for f in c['files']:
        if f['kind'] != 'photo':
            continue
        state = (f.get('inspection') or {}).get('state')
        if f['name'] in omitted:
            skipped['excluded'] += 1
        elif f['name'] in raw:
            skipped['pairedRaw'] += 1
        elif state in ('unreadable', 'missing', 'changed') or (f.get('checkEnding') and state != 'decoded'):
            skipped['warnings'] += 1
        elif f['sha256'] in seen:
            skipped['duplicate'] += 1
        else:
            seen.add(f['sha256'])
            group = tuple(f.get(k) for k in ('make', 'camera', 'product', 'width', 'height', 'focalLength'))
            groups[group].append(f)
    return groups, dict(skipped)


def spacing(frames):
    buckets = defaultdict(lambda: defaultdict(list))
    unknown = whole_seconds = 0
    for f in frames:
        stamp = camera_time(f)
        if stamp is None:
            unknown += 1
        else:
            if not f.get('subsecond'):
                whole_seconds += 1
            buckets[stamp.date(), f.get('timeOffset') or ''][stamp].append(f)
    pairs, tied = [], 0
    for times in buckets.values():
        previous = None
        for t, shots in sorted(times.items()):
            if len(shots) != 1:
                tied += len(shots)
                previous = None
                continue
            current = shots[0]
            if previous:
                before, first = previous
                a, b = position(first), position(current)
                distance = GEOD.inv(*a, *b)[2] if a and b else None
                pairs.append(dict(first=first['name'], second=current['name'],
                                  seconds=(t - before).total_seconds(), meters=distance))
            previous = t, current

    def middle(unit):
        values = [p[unit] for p in pairs if p[unit] is not None]
        return median(values) if values else None, len(values)

    seconds, timed = middle('seconds')
    meters, located = middle('meters')
    flagged = []
    for p in pairs:
        dt = p['seconds'] / seconds if timed >= 4 else 0
        ds = p['meters'] / meters if located >= 4 and meters and p['meters'] is not None else 0
        if max(dt, ds) >= 1.8:
            flagged.append(dict(**p, timeGap=dt >= 1.8, distanceGap=ds >= 1.8, score=max(dt, ds)))
    flagged.sort(key=lambda p: -p['score'])
    heights = [f['telemetry']['RelativeAltitude'] for f in frames
               if 'RelativeAltitude' in f.get('telemetry', {})]
    return dict(tied=tied, unknownTime=unknown, sessions=len(buckets), timed=timed, located=located,
                wholeSeconds=whole_seconds, meanSeconds=sum(p['seconds'] for p in pairs)/timed if timed else None,
                seconds=seconds, meters=meters, flagged=len(flagged), gaps=flagged[:100],
                relative=[min(heights), max(heights), len(heights)] if heights else None)


def pose_problem(f):
    """Do not infer camera yaw from aircraft heading or upright EXIF."""
    values = f.get('telemetry', {})
    if not position(f):
        return 'position'
    if f.get('orientation') != 1 or not (f.get('width') and f.get('height')):
        return 'orientation'
    if not all(type(values.get(k)) in (int, float) and math.isfinite(values[k])
               for k in ('GimbalPitchDegree', 'GimbalYawDegree', 'GimbalRollDegree')):
        return 'angles'
    if abs(values['GimbalYawDegree']) > 360:
        return 'angles'
    if abs(values['GimbalPitchDegree'] + 90) > 2 or abs(values['GimbalRollDegree']) > 2:
        return 'oblique'
    return None


def corners(f, width, depth):
    """Resolve camera right and image top in the local east/north plane."""
    yaw = f['telemetry']['GimbalYawDegree']
    result = []
    for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        bearing = yaw + math.degrees(math.atan2(x * width, y * depth))
        lon, lat, _ = GEOD.fwd(*f['gps'], bearing, math.hypot(width, depth) / 2)
        result.append([lon, lat])
    return result


def frame_geometry(frames, params):
    if not isinstance(params, dict):
        raise ValueError('Enter camera height above ground and diagonal field of view.')
    agl = finite(params.get('agl'), 'Assumed height in meters', .5, 1500)
    diagonal = finite(params.get('diagonal'), 'Diagonal view angle in degrees', 5, 150)
    usable = [f for f in frames if not pose_problem(f)]
    if not usable:
        raise ValueError('No upright photos with readable positions and near-nadir gimbal angles.')
    if len(usable) > 5000:
        raise ValueError('Use up to 5,000 near-nadir positions in one preview.')
    w, h = usable[0]['width'], usable[0]['height']
    scale = 2 * agl * math.tan(math.radians(diagonal / 2)) / math.hypot(w, h)
    width, depth = w * scale, h * scale
    return usable, width, depth, scale, agl, diagonal


def coverage(frames, params):
    """Rasterize for display only. Geographic corners are also returned for picking."""
    import rasterio.features
    from rasterio.enums import MergeAlg
    from rasterio.transform import from_bounds
    usable, width, depth, scale, agl, diagonal = frame_geometry(frames, params)
    footprints = [dict(name=f['name'], corners=corners(f, width, depth)) for f in usable]
    to_map = Transformer.from_crs(4326, 3857, always_xy=True)
    polygons = []
    xs, ys = [], []
    for item in footprints:
        ring = [to_map.transform(*p) for p in item['corners']]
        xs.extend(x for x, _ in ring)
        ys.extend(y for _, y in ring)
        polygons.append((dict(type='Polygon', coordinates=[ring + [ring[0]]]), 1))
    left, bottom, right, top = min(xs), min(ys), max(xs), max(ys)
    if (max(right-left, top-bottom) > 100_000 or
            any(abs(lat) > 85 for item in footprints for _, lat in item['corners'])):
        raise ValueError('Positions span too wide an area. Check GPS outliers and separate distant sites.')
    res = max(right-left, top-bottom) / 720
    cols, rows = max(1, math.ceil((right-left)/res)), max(1, math.ceil((top-bottom)/res))
    transform = from_bounds(left, bottom, right, top, cols, rows)
    counts = rasterio.features.rasterize(polygons, out_shape=(rows, cols), transform=transform,
                                         merge_alg=MergeAlg.add, dtype='uint16')
    if not counts.any():
        raise ValueError('The footprints are too small to preview together. Check the site extent and height.')
    # Fixed breaks keep two reviews comparable. Zero really means no predicted
    # support from eligible frames, not that the location was never imaged.
    palette = np.array([[0, 0, 0, 0], [225, 134, 33, 176], [247, 203, 101, 190],
                        [43, 166, 156, 189], [20, 100, 130, 198], [45, 57, 107, 209]], 'uint8')
    rgba = palette[np.digitize(counts, [1, 2, 3, 5, 10])]
    stream = io.BytesIO()
    Image.fromarray(rgba).save(stream, 'PNG')
    west, south = to_map.transform(left, bottom, direction='INVERSE')
    east, north = to_map.transform(right, top, direction='INVERSE')
    return dict(width=width, depth=depth, cmPerPixel=scale*100, agl=agl, diagonal=diagonal,
                bounds=[west, south, east, north], footprints=footprints,
                png=base64.b64encode(stream.getvalue()).decode('ascii'))


def review(c, body):
    if c.get('reviewRevision') != body.get('reviewRevision') or body.get('files') != len(c['files']):
        raise ValueError('Photo selection changed. Refresh this capture before reviewing spacing.')
    groups, skipped = valid_frames(c)
    keys = sorted(groups, key=lambda k: -len(groups[k]))
    choices = []
    for key in keys:
        make, camera, product, w, h, focal = key
        name = product or camera or make or 'Unknown camera'
        if w and h:
            name += f' · {w} × {h}'
        if focal:
            name += f' · {focal:g} mm'
        model = next((v for k, v in CAMERAS.items()
                      if (v['imageWidth'], v['imageHeight']) == (w, h)
                      and k.startswith('mini') and (make or '').strip().upper() == 'DJI'
                      and (product or '').lower().replace(' ', '') == 'mini4pro'), None)
        choices.append(dict(key=digest(key), name=name, count=len(groups[key]),
                            diagonal=model['diagonal'] if model else None))
    result = dict(choices=choices, skipped=skipped)
    if not choices:
        return result
    selected = body.get('group') or choices[0]['key']
    index = next((i for i, item in enumerate(choices) if item['key'] == selected), None)
    if index is None:
        raise ValueError('Select a current camera group.')
    frames = groups[keys[index]]
    excluded = Counter(reason for f in frames if (reason := pose_problem(f)))
    result.update(group=selected, names=[f['name'] for f in frames], **spacing(frames),
                  unusable=dict(excluded), eligible=len(frames)-sum(excluded.values()),
                  decoded=sum((f.get('inspection') or {}).get('state') == 'decoded' for f in frames))
    if 'site' in body:
        import site_coverage
        usable, width, depth, scale, agl, diagonal = frame_geometry(frames, body.get('model'))
        result['site'] = site_coverage.recorded(c.get('mission'), usable, width, depth, body['site'])
        result['site'].update(agl=agl, diagonal=diagonal, cmPerPixel=scale*100,
                              ineligible=len(frames)-len(usable),
                              decoded=sum((f.get('inspection') or {}).get('state') == 'decoded' for f in usable))
    elif body.get('model') is not None:
        result['model'] = coverage(frames, body['model'])
    if body.get('comparePlan') is True:
        result['comparison'] = plan_comparison(c.get('mission'), frames)
    return result
