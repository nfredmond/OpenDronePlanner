"""Private horizontal differences between features on two unchanged orthomosaics."""
from itertools import combinations
import math
from statistics import median
import uuid

from rasterio.windows import Window

import checkerboard
import measurements
import rasters
import survey


MAX_PAIRS = 32


def observe(ds, product, side, label, pick, prior):
    if not isinstance(pick, dict):
        raise ValueError(f'Mark {label} on map {side}.')
    raw = pick.get('pixel')
    if not isinstance(raw, list) or len(raw) != 2 or any(type(v) not in (int, float) for v in raw):
        raise ValueError(f'Use a pixel pair for {label} on map {side}.')
    x, y = raw
    if not (0 <= x < product['width'] and 0 <= y < product['height']):
        raise ValueError(f'Mark {label} inside map {side}.')
    pixel = [float(x), float(y)]
    window = Window(math.floor(x), math.floor(y), 1, 1)
    _, valid = rasters.image_pixels(ds, product, window, 1, 1)
    if not valid[0, 0]:
        raise ValueError(f'{label} falls on missing data in map {side}. Choose a visible feature.')
    for other, pos in prior:
        if math.dist(pos, pixel) < 1:
            raise ValueError(f'{label} and {other} are less than one pixel apart on map {side}. Use distinct features.')
    prior.append((label, pixel))
    return dict(pixel=pixel, grid=rasters.to_grid(product, pixel),
                **checkerboard.method(pick, pixel, .5, product))


def summarize(pairs, factor):
    spans = []
    for first, last in combinations(pairs, 2):
        a, b = (math.dist(first[side]['grid'], last[side]['grid']) * factor for side in ('a', 'b'))
        if min(a, b) <= 0:
            raise ValueError('Use two distinct locations in each grid.')
        spans.append(dict(start=first['label'], end=last['label'], aM=a, bM=b,
                          differenceM=a-b, differencePct=100 * (a-b) / b))
    spans.sort(key=lambda row: row['bM'], reverse=True)
    pct = [span['differencePct'] for span in spans]
    count = len(pairs)
    summary = dict(count=count, spanCount=len(spans),
                   meanEastM=math.fsum(r['eastM'] for r in pairs) / count,
                   meanNorthM=math.fsum(r['northM'] for r in pairs) / count,
                   rmsM=math.sqrt(math.fsum(r['distanceM']**2 for r in pairs) / count),
                   maxM=max(r['distanceM'] for r in pairs),
                   medianPct=median(pct) if pct else None,
                   minPct=min(pct, default=None), maxPct=max(pct, default=None))
    return summary, spans


def compare(body, a, b, path):
    """A minus B in projected grid units converted to meters. No alignment is applied."""
    if a['kind'] != 'ortho' or b['kind'] != 'ortho':
        raise ValueError('Choose two orthomosaics to check alignment.')
    if a['id'] == b['id'] or a['sha256'] == b['sha256']:
        raise ValueError('Choose two different maps. These copies have identical bytes.')
    rasters.check_grid(a, b)
    title = survey.clean(body.get('title'), 'a title for this comparison', 100, True)
    choices = body.get('pairs')
    if not isinstance(choices, list) or not 1 <= len(choices) <= MAX_PAIRS:
        raise ValueError(f'Mark between 1 and {MAX_PAIRS} shared features.')
    pairs, names = [], set()
    first, second = [], []
    factor = survey.UNITS[a['frame']['unit']]
    with rasters.open_grid(path(a)) as left, rasters.open_grid(path(b)) as right:
        for choice in choices:
            if not isinstance(choice, dict):
                raise ValueError('Each feature needs a name and a mark on both maps.')
            label = survey.clean(choice.get('label'), 'a feature name', 60, True)
            if label.casefold() in names:
                raise ValueError(f'Give each feature a unique name. {label} repeats.')
            names.add(label.casefold())
            u = observe(left, a, 'A', label, choice.get('a'), first)
            v = observe(right, b, 'B', label, choice.get('b'), second)
            east, north = ((x-y)*factor for x, y in zip(u['grid'], v['grid']))
            pairs.append(dict(label=label, a=u, b=v, eastM=east, northM=north,
                              distanceM=math.hypot(east, north)))
    summary, spans = summarize(pairs, factor)
    warnings = []
    if len(pairs) == 1:
        warnings.append('One shared feature shows a local offset only. Use two or more features to compare lengths.')
    if not a['frame']['realization'] or a['frame']['epoch'] is None:
        warnings.append('The datum realization or coordinate epoch is unspecified. Confirm that the maps use the same frame.')
    if any(product['source'].get('type') == 'example' for product in (a, b)):
        warnings.append('Synthetic practice data. These measurements describe a fictional site.')
    if spans:
        warnings.append('Spans share endpoints. Short spans are especially sensitive to picking error.')
    return dict(id=uuid.uuid4().hex, kind='alignment', created=survey.timestamp(), title=title,
                product=measurements.identity(a), comparison=measurements.identity(b),
                pairs=pairs, summary=summary, spans=spans, warnings=warnings,
                scope='Private comparison of map A minus map B. Span percentages use map B as the denominator. '
                      'No correction was applied. Shared errors and actual site changes can affect the result. '
                      'This comparison cannot establish ground accuracy.')
