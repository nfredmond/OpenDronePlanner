"""Read-only comparisons of surveyed points on separate visits. Never average or refit a register."""
import math

from acquisition import finite
import survey


def usable(p):
    fixed = ('fix','fixed','rtk fixed','ppk fixed')
    return (p['solution'] in fixed if p['method'] in ('rtk','ppk')
            else p['solution'] in ('','verified',*fixed))


def compare(book, body, files):
    """Pair exact point IDs on compatible projected grids and compare reduced coordinates."""
    layout = body.get('layout', 'header')
    mapping = body.get('mapping')
    if mapping is None:
        mapping = survey.columns(body.get('csv'), layout)['mapping']
    if not isinstance(mapping, dict):
        raise ValueError('Review the return file columns.')
    # Revisits are read-only references. Preserve the existing register's roles.
    fields = {k: v for k, v in mapping.items() if k != 'role'}
    later = survey.import_book(dict(body, mapping=fields, roles={}), files)
    if later['sourceHash'] == book['sourceHash']:
        raise ValueError('This is the original file. Select a separate occupation.')
    a, b = book['frame'], later['frame']
    if not a['realization'] or not survey.same_frame(a, b):
        raise ValueError('Both visits need the same projected grid, units, declared realization and coordinate epoch.')
    heights = survey.same_frame(a, b, True)
    if any(p['method']=='example' for p in book['points']) != any(p['method']=='example' for p in later['points']):
        raise ValueError('Keep training or public examples separate from field visits.')

    def limit(key, label):
        raw = body.get(key)
        return None if raw in (None,'') else finite(raw, label, .000001, 10000)

    h_limit = limit('horizontalM', 'Horizontal limit in meters')
    v_limit = limit('verticalM', 'Height limit in meters')
    old = {p['id']:p for p in book['points']}
    new = {p['id']:p for p in later['points']}
    common = old.keys() & new.keys()
    if not common:
        raise ValueError('No matching point IDs. Use the same spelling, case and leading zeros at each visit.')
    warnings = []
    if not heights:
        warnings.append('Height comparison is unavailable. Check height types, benchmarks, geoid and units.')
    if a['epoch'] is None:
        warnings.append('Neither file declares a coordinate epoch. Confirm compatibility with the survey lead.')
    if not later['setup']['source']:
        warnings.append('No return field record supplied. Preserve the original file and occupation notes separately.')
    if later.get('format', {}).get('nullHeight'):
        warnings.extend(w for w in later['warnings'] if 'declared null value' in w)
    rows = []
    for name in dict.fromkeys([*old, *new]):
        first, second = old.get(name), new.get(name)
        row = dict(id=name, role=first['role'] if first else None, first=first, second=second,
                   dx=None, dy=None, distance=None, dz=None, overH=None, overV=None, issue='')
        if first is None:
            row['issue'] = 'Only on return visit'
        elif second is None:
            row['issue'] = 'No return observation'
        elif not usable(first) or not usable(second):
            row['issue'] = 'Review solution status'
        else:
            x, y = [(second[k]-first[k])*survey.UNITS[a['unit']] for k in ('x','y')]
            distance = math.hypot(x,y)
            row.update(dx=x, dy=y, distance=distance)
            if h_limit is not None:
                row['overH'] = distance > h_limit + 1e-8
            if heights and first['z'] is not None and second['z'] is not None:
                dz = second['z']*survey.UNITS[b['zUnit']] - first['z']*survey.UNITS[a['zUnit']]
                row['dz'] = dz
                if v_limit is not None:
                    row['overV'] = abs(dz) > v_limit + 1e-8
            else:
                row['issue'] = 'No comparable height'
        rows.append(row)

    horizontal = [r['distance'] for r in rows if r['distance'] is not None]
    vertical = [abs(r['dz']) for r in rows if r['dz'] is not None]
    if horizontal and not any(horizontal+vertical):
        warnings.append('All comparable coordinates are identical. Check for duplicate exports or rounded coordinates.')
    if v_limit is not None and not vertical:
        warnings.append('No heights could be tested against the vertical limit.')
    if not horizontal:
        warnings.append('No usable pairs. Review the original fix status for both visits.')

    def source(record):
        return {k:record[k] for k in ('id','frame','setup','sourceHash','mapping','format') if k in record}

    return dict(type='field-revisit', created=survey.timestamp(), registerRevision=book['revision'],
                original=source(book), revisit=source(later), examples=any(p['method']=='example' for p in book['points']),
                common=len(common), rows=rows, nHorizontal=len(horizontal), nVertical=len(vertical),
                maximumH=max(horizontal, default=None), maximumV=max(vertical, default=None),
                horizontalM=h_limit, verticalM=v_limit,
                exceeded=sum(bool(r['overH'] or r['overV']) for r in rows), warnings=warnings,
                scope='Return visit minus register, in meters. These differences describe repeatability only. '
                      'Shared errors can persist. Verify the instrument setup, monuments, correction source and independence. '
                      'The register and all photo marks remain unchanged.')
