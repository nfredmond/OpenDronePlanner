"""Opt-in offline client viewer. Only the reviewed packet and freshly rendered pixels enter the file."""
import base64
import hashlib
import html
import io
import json
import math
from pathlib import Path

import map_report
import rasters
from map_report import e, n

ASSETS = Path(__file__).parent / 'viewer'
FILENAME = 'interactive-map.html'
MAX_SIDE = 2600


def comparison_window(main, earlier):
    if main['kind'] != 'ortho' or earlier['kind'] != 'ortho':
        raise ValueError('Choose two orthomosaics for a date comparison.')
    if not earlier['date'] or not main['date'] or earlier['date'] >= main['date']:
        raise ValueError('Choose an earlier dated orthomosaic.')
    if main['sha256'] == earlier['sha256']:
        raise ValueError('The two maps have identical contents.')
    rasters.check_grid(main, earlier)
    left, bottom, right, top = main['bounds']
    x0,y0 = rasters.to_pixel(earlier, [left,top])
    x1,y1 = rasters.to_pixel(earlier, [right,bottom])
    # Include whole earlier cells inside the current map extent. Do not
    # make an off-screen buffer of the earlier image available to the reader.
    x,y = max(0,math.ceil(x0-1e-7)), max(0,math.ceil(y0-1e-7))
    r,b = min(earlier['width'], math.floor(x1+1e-7)), min(earlier['height'], math.floor(y1+1e-7))
    if x>=r or y>=b:
        raise ValueError('The earlier map has no complete cells within this extent.')
    return x,y,r,b


def encoded_image(path,product,window=None):
    image = rasters.preview_image(path,product,window,limit=MAX_SIDE)
    if not image.getchannel('A').getbbox():
        raise ValueError('There are no visible preview pixels in the selected map extent.')
    # The rendered RGBA array has no source EXIF tags, names or GeoTIFF metadata.
    data = io.BytesIO()
    image.save(data,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(data.getvalue()).decode('ascii')


def shape(product, coordinates):
    return [[round(v,4) for v in rasters.to_pixel(product, xy)] for xy in coordinates]


def feature(number, title, description, detail, kind='observation', located=True):
    action = (f'<button data-feature="{number}" aria-expanded="false" aria-controls="detail-{number}">'
              if located else '<div class="unlocated">')
    end = '</button>' if located else '</div>'
    return (f'<div class="feature {kind}">{action}<b>{number}</b>'
            f'<span>{e(title)}<small>{e(description)}</small></span>{end}'
            f'<div class="detail" id="detail-{number}"{" hidden" if located else ""}>{detail}</div></div>')


def inspection(packet,grids):
    p = packet['product']
    shapes,items = [],[]
    rows = packet['measurements']
    for row in rows:
        key = str(row['number'])
        shapes.append(dict(key=key,kind=row['kind'],points=shape(p,row['coordinates'])))
        # Keep expensive insets bounded just as in the accompanying printable report.
        kind = map_report.KINDS[row['kind']]
        detail = map_report.observation(row,grids.get(row['number']))
        items.append(feature(key,row['title'],kind,detail))
    measurements = (f'<h2>Observations <span>{len(rows)}</span></h2>'+''.join(items)) if rows else ''
    checks = packet.get('checks')
    if not checks:
        return shapes, measurements+'<h2>Position checks</h2><p class="alert">No checkpoint assessment included. Positional accuracy remains unverified.</p>'
    stats = checks['stats']
    cards = []
    for label,key,total in [('Horizontal','rmseH','nHorizontal'),('Vertical','rmseZ','nVertical')]:
        count = stats[total]
        cards.append((f'{label} RMSE · n = {count}', n(stats[key],3)+' m' if count else 'No samples'))
    results = []
    for i,row in enumerate(checks['rows'],1):
        key='C'+str(i)
        located = row.get('observedE') is not None and row.get('observedN') is not None
        if located:
            points=shape(p,[[row['observedE'],row['observedN']]])
            shapes.append(dict(key=key,kind='check',points=points))
        notes=[row[k] for k in ('omitted','noHeight') if row.get(k)]
        for axis in ('horizontal','vertical'):
            if row.get(axis+'Review')=='over':
                notes.append(f"{axis.title()} over {n(row[axis+'LimitM'],3)} m point limit.")
        offsets=[name+' '+n(row[k],3)+' m' for k,name in (('horizontalError','H'),('dz','ΔZ')) if row.get(k) is not None]
        values=[(name,n(row[k],3)+' m') for k,name in (('dx','ΔE'),('dy','ΔN'),('dz','ΔZ')) if row.get(k) is not None]
        detail=map_report.metrics(values)+''.join(f'<p class="alert">{e(note)}</p>' for note in notes)
        results.append(feature(key,row['id'],' · '.join(offsets) or 'No measurement',detail,'checkpoint',located))
    return shapes, (measurements+f'<h2>Position checks <span>{len(results)}</span></h2>'+map_report.metrics(cards)
                    +f'<p>{e(checks["scope"])}</p><p>Signed differences use map minus reference. Only observed positions appear on the map.</p>'
                    +''.join(results))


def render(packet, path, earlier_path=None, grids=None):
    settings = packet.get('viewer')
    if not settings or FILENAME not in packet['files']:
        raise ValueError('Select the interactive map and review its contents first.')
    m, brief = packet['product'],packet['brief']
    current = encoded_image(path,m)
    pics = f'<img hidden id="current" alt="" src="{current}">'
    split=''
    features, items = inspection(packet,dict(list((grids or {}).items())[:12]))
    model = dict(w=m['width'],h=m['height'],resolution=m['resolution'],features=features)
    earlier=settings.get('comparison')
    if earlier:
        if not earlier_path:
            raise ValueError('Review the earlier image again before saving.')
        box = comparison_window(m,earlier)
        image = encoded_image(earlier_path,earlier,box)
        pics+=f'<img hidden id="earlier" alt="" src="{image}">'
        corners=[rasters.to_grid(earlier,xy) for xy in (box[:2],box[2:])]
        model['comparison']=shape(m,corners)
        split=f'''<div id="split"><span>{e(earlier['date'])}</span>
          <input id="swipe" aria-label="Earlier map on the left" type="range" min="0" max="100" value="50">
          <span>{e(m['date'])}</span></div>'''
    fields = ' · '.join(e(brief[key]) for key in ('client','author') if brief[key])
    label = 'SYNTHETIC PRACTICE' if packet['training'] else 'MAP REVIEW'
    warnings = ''.join(f'<p class="alert">{e(w)}</p>' for w in packet['warnings'])
    if 'usUnits' in packet:
        warnings+=f'<p>{e(packet["usUnits"])}</p>'
    styles=(ASSETS/'client.css').read_text(encoding='utf8')
    script=(ASSETS/'client.js').read_text(encoding='utf8')
    fingerprint=base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    record=html.escape(json.dumps(model,separators=(',',':'),allow_nan=False),quote=False)
    source = f'<p class="map-name">{e(m["name"])} · {e(m["date"] or "Undated")}</p>'
    if earlier:
        source+=f'<p>Swipe between <b>{e(earlier["name"])}</b> on the left and the current map on the right. Shaded gaps indicate unavailable imagery. Shapes refer to the current map.</p>'
    if m['kind'] in rasters.SURFACES:
        low,high=m['stretch'][0]
        unit='m' if m['frame']['zUnit']!='unknown' else 'units unknown'
        gradient=','.join(f'rgb{c}' for c in rasters.PALETTE)
        source+=f'<p>Display range · {n(low)} <i class="ramp" style="background:linear-gradient(90deg,{gradient})"></i> {n(high)} {unit}. Colors saturate outside this range.</p>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{fingerprint}'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>{e(brief['title'])} | Offline map</title><style>{styles}</style></head>
<body><header><div><small>OpenDronePlanner &nbsp; / &nbsp; {label}</small><h1>{e(brief['title'])}</h1></div>
<button id="shapes" aria-pressed="true">Shapes</button><button id="fit">Fit map</button></header>
<main><section id="map" aria-label="Reviewed map"><canvas tabindex="0" aria-label="Map, grid north up. Drag or use arrows to pan, plus and minus to zoom, Home to fit. Select observations in the review panel."></canvas>
<div class="north" aria-label="Grid north up">N ↑</div>
<div class="zoom"><button id="plus" aria-label="Zoom in">+</button><button id="minus" aria-label="Zoom out">−</button></div>
<div class="scale"><b id="scale"></b><span>Grid</span></div>
<p class="status" role="status">Opening map…</p>{split}</section>
<aside aria-label="Review panel"><div class="brief"><small>{e(map_report.PRODUCTS[m['kind']])} · EPSG:{m['frame']['epsg']}</small>
{source}<p>{fields}</p><h2>Findings</h2><p class="notes">{e(brief['findings'] or 'No findings supplied.')}</p>
<h2>Intended use and limits</h2><p class="notes">{e(brief['limitations'])}</p>{warnings}</div>
<div id="items">{items}</div>
<footer><strong>Offline preview</strong><p>Read the full report for methods, source hashes and omissions. Use the original grid for measurements. Cell size is {n(m['resolution']*100,2)} cm. This preview may have fewer pixels.</p>
<p>ODP {e(packet.get('appVersion',''))} · {e(packet['prepared'][:10])} UTC</p></footer></aside></main>
<noscript>Enable local JavaScript to use the interactive map or open report.html.</noscript>
<div hidden id="record">{record}</div>{pics}<script>{script}</script></body></html>'''.encode('utf8')
