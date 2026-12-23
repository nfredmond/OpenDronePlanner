"""Pointwise review limits and a common scale for the map and printed report."""
import html
import math

from acquisition import finite

AXES = (('horizontal', 'horizontalError', 'Horizontal distance'),
        ('vertical', 'dz', 'Absolute height difference'))


def assess(values, rows, horizontal, vertical):
    """Use all attempted readings, including omissions. Never filter the RMSE sample."""
    if values is None:
        return {}
    if not isinstance(values, dict) or set(values) - {'horizontalM', 'verticalM'}:
        raise ValueError('Use separate horizontal and vertical limits in meters.')
    results = {}
    for name, key, label in AXES:
        raw = values.get(name+'M')
        if raw in (None, ''):
            continue
        if not (horizontal if name=='horizontal' else vertical):
            raise ValueError(f'Select a {name} comparison or clear its limit.')
        limit = finite(raw, label+' limit in meters', .001, 10000)
        if not math.isclose(limit, round(limit, 3), abs_tol=1e-10, rel_tol=0):
            raise ValueError('Enter review limits to the nearest millimeter.')
        limit = round(limit, 3)
        counts = dict(maxM=limit, within=0, over=0, missing=0)
        for row in rows:
            value = row.get(key)
            # Projected coordinate subtraction can add tiny roundoff at an exact boundary.
            status = 'missing' if value is None else ('over' if abs(value) > limit+1e-8 else 'within')
            row[name+'Review'] = status
            counts[status] += 1
        results[name] = counts
    return results


def limit_notes(check):
    for name, _, label in AXES:
        result = check.get('limits', {}).get(name)
        if result:
            yield (f"{label} · {result['maxM']:.3f} m per point. {result['within']} within, "
                   f"{result['over']} over and {result['missing']} missing.")


def diagram(check):
    """Equal horizontal axes, north up. Labels match the report table, never reveal point names."""
    rows = [(i,r) for i,r in enumerate(check['rows'],1) if r.get('dx') is not None and r.get('dy') is not None]
    if not rows:
        return dict(svg='', positions=[], caption='')
    worst = max(math.hypot(r['dx'],r['dy']) for _,r in rows)
    limit = check.get('limits',{}).get('horizontal',{}).get('maxM')
    # Keep tiny errors visible even if a generous review limit is set.
    extent = max(.001, worst)
    if limit and limit <= extent * 2:
        extent = max(extent, limit)
    power = 10**math.floor(math.log10(extent))
    extent = next(d*power for d in (1,1.5,2,2.5,3,4,5,6,8,10) if d*power>=extent)
    scale = 95/extent
    center = 126
    def place(e, n):
        return round(center+e*scale,3), round(center-n*scale,3)
    limit_text = ''
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 252 252" role="img" '
        'aria-label="Map minus surveyed positions. East right and north up.">',
        '<rect width="252" height="252" rx="8" fill="#f1f6f7"/>',
        '<g stroke="#bfced4" stroke-width=".9" fill="none">'
        '<circle cx="126" cy="126" r="95"/><circle cx="126" cy="126" r="47.5"/>'
        '<path d="M126 21V231M21 126H231" stroke="#8197a3"/></g>',
        '<g fill="#345268" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="600">'
        '<text x="126" y="15">N</text><text x="240" y="130">E</text>'
        '<text x="126" y="245">S</text><text x="12" y="130">W</text></g>',
    ]
    if limit:
        if limit <= extent:
            parts.append(f'<circle cx="126" cy="126" r="{limit*scale:.4f}" '
                         'fill="none" stroke="#aa520e" stroke-dasharray="4 4" stroke-width="1.5"/>')
            limit_text = f' Dashed ring at {limit:.3f} m.'
        else:
            limit_text = f' The {limit:.3f} m review limit is beyond the plot.'
    positions = []
    for index,row in rows:
        x,y = place(row['dx'], row['dy'])
        positions.append([index-1,x,y])
        if row.get('horizontalReview')=='over':
            parts.append(f'<path transform="translate({x} {y})" d="M0 -6L6 0 0 6 -6 0Z" '
                         'fill="#ad4b0b" stroke="white" stroke-width="1.4"/>')
        else:
            parts.append(f'<circle cx="{x}" cy="{y}" r="4.7" fill="#1761ae" stroke="white" stroke-width="1.4"/>')
    mean = check['stats']
    mx,my = place(mean['biasX'],mean['biasY'])
    # The plus stays legible if the mean and an observation coincide.
    parts.append(f'<g transform="translate({mx} {my})" fill="none">'
                 '<path d="M-6 0H6 M0 -6V6" stroke="white" stroke-width="4"/>'
                 '<path d="M-6 0H6 M0 -6V6" stroke="#122e3c" stroke-width="2.2"/></g>')
    # Unambiguous small labels only. Dense or coincident points remain in the full table.
    labels = []
    if len(rows)<=16:
        for i,x,y in positions:
            for dx,dy in ((11,-7),(-11,12),(11,12),(-11,-7),(0,-14),(0,18)):
                a,b = x+dx,y+dy
                if not (20<a<232 and 26<b<231):
                    continue
                if any(abs(a-u)<12 and abs(b-3-v)<10 for _,u,v in positions+[[None,mx,my]]):
                    continue
                if any(abs(a-u)<18 and abs(b-v)<12 for u,v in labels):
                    continue
                parts.append(f'<text x="{a:.2f}" y="{b:.2f}" text-anchor="middle" font-family="sans-serif" '
                             f'font-size="10.5" font-weight="600" fill="#19384a">{i+1}</text>')
                labels.append((a,b))
                break
    parts.append('</svg>')
    caption=(f'Outer ring {extent:g} m. Each mark is one horizontal difference. '
             'The plus shows the mean. North is up. Figures refer to table row numbers. '
             'Some marks may overlap.'+limit_text)
    if any(r.get('horizontalReview')=='over' for _,r in rows):
        caption+=' Diamonds exceed the horizontal limit.'
    return dict(svg=''.join(parts),positions=positions,caption=caption)


def report(check):
    plot = diagram(check)
    notes = list(limit_notes(check))
    if not plot['svg'] and not notes:
        return ''
    title = 'Horizontal differences' if plot['svg'] else 'Project review'
    text = [f'<b>{title}</b>']
    if plot['svg']:
        text.append(f'<p>{html.escape(plot["caption"])}</p>')
    if notes:
        text += [f'<p>{html.escape(note)}</p>' for note in notes]
        text.append('<p>Operator limits apply to individual readings. No overall compliance or certification is implied.</p>')
    return '<figure class="residuals">'+plot['svg']+'<figcaption>'+''.join(text)+'</figcaption></figure>'
