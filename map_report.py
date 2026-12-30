"""Offline, printable client map. All strings are escaped. No network or JavaScript."""
import base64
import html
import io
import math

import rasters
import residuals
import quantities

KINDS={'point':'Field note','line':'Distance & profile','area':'Area','volume':'Volume',
       'stable':'Unchanged ground','change':'Surface change'}
PRODUCTS={'ortho':'Orthomosaic','dsm':'Surface model','dtm':'Terrain model'}
STYLES="""
*{box-sizing:border-box}html{color:#163444;background:#ecf1f3}
body{margin:30px auto;padding:44px 52px;max-width:1040px;background:white;font:15px/1.45 system-ui,sans-serif}
header,footer,.row{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
header,footer{letter-spacing:.06em;text-transform:uppercase;font-size:11px;font-weight:650;color:#31505d}
header{border-top:5px solid #08685e;padding:16px 0}footer{border-top:1px solid #aebfc7;margin-top:32px;padding-top:12px}
h1,h2,h3,strong{letter-spacing:-.03em;line-height:1.15}h1{font-size:36px;margin:14px 0}
h2{border-top:2px solid #163444;font-size:23px;padding-top:14px;margin:30px 0 10px}
h3{font-size:19px;margin:8px 0}p{margin:6px 0 12px}small,.quiet,figcaption{color:#476473;font-size:13px}
strong{font-size:20px}b{font-weight:650}article{border-top:1px solid #cfdbdf;padding:16px 0}
article,figure,tr,.metrics,.notice{break-inside:avoid}h1,h2,h3{break-after:avoid}
figure{margin:18px 0 12px}.map{display:block;width:100%;height:auto;max-height:600px;background:#e8eef0}
.overview{display:grid;grid-template-columns:1fr;gap:0}
.overview>div{min-width:0}.overview h2{margin-top:14px}
.tall{grid-template-columns:1.08fr 1fr;gap:24px;align-items:start}
.tall figcaption{display:block}.tall figcaption span{display:block}
.legend{display:inline-flex;gap:12px;align-items:center}
.legend b{color:#00695e}.legend b.check{color:#235db4}
figcaption{display:flex;gap:16px;flex-wrap:wrap;justify-content:space-between;margin-top:6px}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(137px,1fr));gap:10px;margin:14px 0}
.metrics>div{border-left:3px solid #138578;padding:2px 12px}.metrics span{display:block;font-size:12px;color:#48636d}
.notice{background:#fff4df;border-left:4px solid #9d5210;padding:10px 14px;color:#794007}
.badge,.n{background:#163444;color:white;display:inline-block;padding:4px 9px;border-radius:4px;font-size:13px;font-weight:650}
.n{background:#00695e;margin-right:9px}.profile{width:100%;max-height:128px;display:block;background:#eff5f6}
.delta{display:flex;gap:20px;align-items:center;background:#f1f5f6;padding:12px}
.delta img{width:auto;height:auto;max-width:45%;max-height:180px}
.delta figcaption{display:block;max-width:55%;font-size:12px}
.residuals{display:flex;align-items:center;gap:22px;flex-wrap:wrap;break-inside:avoid}
.residuals svg{width:min(215px,100%);height:auto}
.residuals figcaption{display:block;flex:1 1 230px}
.residuals figcaption p{margin:6px 0}
.delta i{display:block;margin:5px 0;width:min(100%,240px);height:10px;background:linear-gradient(90deg,#be3f10,#f9dccf 44%,#abb2b9 44%,#abb2b9 56%,#cde2f7 56%,#125cb3)}
table{border-collapse:collapse;width:100%;font:12px/1.4 system-ui;text-align:left;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #cad8de;padding:6px 8px}th{background:#edf4f5}
code{font-size:11px;word-break:break-all}body{overflow-wrap:anywhere}p.text{white-space:pre-line}
@page{margin:15mm 16mm}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}
@media print{body,html{background:white;margin:0;padding:0;font-size:10pt;line-height:1.35}.map{max-height:108mm}h1{font-size:23pt;margin:8px 0}
h2{font-size:16pt;margin:18px 0 8px;padding-top:10px}h3{font-size:13pt}small,.quiet,figcaption,table{font-size:9pt}.metrics>div{padding:0 8px}
.overview{display:block}.overview.tall{display:grid;gap:16px}.tall .map{max-height:132mm}
figure{margin:12px 0 8px}td,th{padding:4px 6px}.notice{padding:8px 12px}
.compact-checks table{break-inside:avoid}.detail-page{break-before:page}.detail-page h2{margin-top:0}
strong{font-size:14pt}code{font-size:8pt}article{padding:10px 0}.metrics{margin:9px 0}header{padding:9px 0}
.methods{font-size:9pt;line-height:1.32}.methods p{margin:4px 0}.methods article{padding:6px 0}
.methods article .quiet{font-size:8.5pt;margin:2px 0}.methods h2{margin:16px 0 7px;padding-top:9px}
footer{margin-top:13px;padding-top:8px}.residuals{margin:8px 0}.residuals svg{width:46mm}}
@media screen and (max-width:760px){body{padding:20px;margin:0}.overview{display:block}table{display:block;overflow:auto}h1{font-size:28px}}
"""


def e(v):
    return html.escape(str(v if v is not None else ''))


def n(value,precision=2):
    return f'{value:z,.{precision}f}' if value is not None else 'Unknown'


def table(header,rows):
    return ('<table><thead><tr>'+''.join(f'<th>{e(t)}</th>' for t in header)+'</tr></thead><tbody>'+
            ''.join('<tr>'+''.join(f'<td>{e(cell)}</td>' for cell in row)+'</tr>' for row in rows)+'</tbody></table>')


def metrics(rows):
    return '<div class="metrics">'+''.join(f'<div><strong>{e(v)}</strong><span>{e(k)}</span></div>' for k,v in rows)+'</div>'


def scale_step(length):
    factor=10**math.floor(math.log10(length))
    return max(i*factor for i in (1,2,5,10) if i*factor<=length)


def figure(p,path,rows,check):
    image=rasters.preview_image(path,p,limit=1650)
    data=io.BytesIO()
    image.save(data,format='PNG')
    uri='data:image/png;base64,'+base64.b64encode(data.getvalue()).decode('ascii')
    scale=1000/max(p['width'],p['height'])
    w,h=p['width']*scale,p['height']*scale
    ox=max(0,(400-w)/2)
    oy=max(0,(200-h)/2)
    vw,vh=w+2*ox,h+2*oy
    def at(pos):
        x,y=rasters.to_pixel(p,pos)
        return ox+x*scale,oy+y*scale
    step=scale_step(w*.24*p['resolution']/scale)
    length=step*scale/p['resolution']
    labels=[]
    leaders=[]
    occupied=set()

    def pin(x,y,label,fill):
        size = 21 if len(str(label))<3 else 17 if len(str(label))==3 else 14
        # Reused outlines often start at exactly the same point. Offset only the label.
        cx,cy=min(vw-22,max(22,x)),min(vh-22,max(22,y))
        for dx,dy in ((0,0),(46,0),(-46,0),(0,-46),(0,46),(46,-46),(-46,-46),(46,46),(-46,46)):
            px,py=cx+dx,cy+dy
            if not (22 <= px <= vw-22 and 22 <= py <= vh-22):
                continue
            if (px < 34+max(length+26,130) and py > vh-86) or math.hypot(px-vw+35,py-44)<49:
                continue
            if all(math.hypot(px-a,py-b)>=44 for a,b in occupied):
                cx,cy=px,py
                break
        occupied.add((cx,cy))
        if math.hypot(cx-x,cy-y)>20:
            leaders.append(f'<path d="M{x:.2f},{y:.2f} L{cx:.2f},{cy:.2f}" stroke="{fill}" stroke-width="2"/>')
        labels.append(f'<g transform="translate({cx:.2f},{cy:.2f})"><circle r="20" fill="{fill}" stroke="white" stroke-width="2.5"/>'
                      f'<text y="{size*.35:.2f}" text-anchor="middle" font-weight="700" font-size="{size}" fill="white">{e(label)}</text></g>')
    shapes=[]
    for obs in rows:
        points=[at(pos) for pos in obs['coordinates']]
        if len(points)>1:
            t='polyline' if obs['kind']=='line' else 'polygon'
            coords=' '.join(f'{x:.2f},{y:.2f}' for x,y in points)
            shapes.append(f'<{t} points="{coords}" fill="none" stroke="#112f40" stroke-width="5"/>')
            shapes.append(f'<{t} points="{coords}" fill="#32d9c2" fill-opacity="{0 if t=="polyline" else .18}" stroke="#75fce2" stroke-width="3"/>')
        x,y=points[0]
        pin(x,y,obs['number'],'#00695e')
    if check:
        for i,row in enumerate(check['rows'],1):
            if 'observedE' in row:
                x,y=at([row['observedE'],row['observedN']])
                pin(x,y,'C'+str(i),'#235db4')
    legend=[]
    if rows:
        legend.append('<b>1 · Observations</b>')
    if check and check['stats']['nHorizontal']:
        legend.append('<b class="check">C1 · Checks</b>')
    key='<span class="legend">'+' '.join(legend)+'</span>' if legend else ''
    ramp=''
    if p['kind'] in rasters.SURFACES:
        low,high=p['stretch'][0]
        unit='m' if p['frame']['zUnit']!='unknown' else 'units unknown'
        stops=','.join(f'rgb{c}' for c in rasters.PALETTE)
        ramp=(f'<p class="quiet">Display range · {n(low)} <span style="display:inline-block;width:130px;height:10px;background:linear-gradient(90deg,{stops})"></span> '
              f'{n(high)} {unit}. Colors saturate outside this range.</p>')
    return f"""<figure><svg class="map" role="img" aria-label="Map with numbered observations and grid north" viewBox="0 0 {vw} {vh}">
    <image href="{uri}" x="{ox}" y="{oy}" width="{w}" height="{h}" preserveAspectRatio="none"/>
    {''.join(shapes+leaders+labels)}
    <g transform="translate(12,{vh-64})"><rect width="{max(length+26,130)}" height="52" rx="5" fill="#102c3e" opacity=".9"/>
    <text x="12" y="25" fill="white" font-size="21">{step:g} m</text><path d="M12,32 v7 h{length} v-7" stroke="white" stroke-width="3" fill="none"/></g>
    <g transform="translate({vw-35},44)"><circle r="25" fill="#102c3e" opacity=".88"/><path d="M0,-9 L-9,15 L0,10 L9,15 Z" fill="white"/>
    <text font-size="13" x="0" y="-11" text-anchor="middle" fill="white">N</text></g>
    </svg><figcaption><span>Grid north up · EPSG:{p['frame']['epsg']} · {e(p['crsName'])}</span>{key}<span>Preview only · Measure on the original grid.</span></figcaption>{ramp}</figure>"""


def profile(points):
    z=[h for d,h in points if h is not None]
    if not z:
        return '<p>Profile unavailable. No valid elevations.</p>'
    low,high=min(z),max(z)
    path=''
    start=True
    for d,h in points:
        if h is None:
            start=True
            continue
        x=94+650*d/points[-1][0]
        y=42 if high==low else 78-68*(h-low)/(high-low)
        path+=f'{"M" if start else "L"}{x:.2f},{y:.2f}'
        start=False
    return f"""<svg viewBox="0 0 780 108" class="profile" role="img" aria-label="Elevation profile in meters">
    <path d="M94 10H744 M94 78H744" stroke="#b6c9d3" fill="none"/>
    <path d="{path}" stroke="#00695e" fill="none" stroke-width="2.5"/>
    <g font-size="13" fill="#193e50"><text x="84" y="16" text-anchor="end">{n(high)} m</text>
    <text x="84" y="82" text-anchor="end">{n(low)} m</text><text x="94" y="99">0 m</text>
    <text x="744" y="99" text-anchor="end">{n(points[-1][0])} m</text></g></svg>"""


def difference_inset(grid):
    data=base64.b64encode(grid.preview(480)).decode('ascii')
    about='Later minus earlier surface' if grid.q else 'Surface minus base'
    return f"""<figure class="delta">
    <img src="data:image/png;base64,{data}" alt="Signed height differences within the outline">
    <figcaption><b>{about} · Grid north up</b><i></i>
    Orange indicates negative differences, blue positive. Colors saturate at ±{n(grid.span,3)} m.
    Gray indicates |difference| ≤ {n(grid.limit,4)} m. Blank areas are outside the outline or lack data.
    This inset samples the original cells.</figcaption></figure>"""


def observation(row,grid=None):
    r=row['result']
    kind=row['kind']
    fields=[('lengthM','Grid distance','m'),('areaM2','Plan area','m²'),('perimeterM','Perimeter','m'),
            ('riseM','Rise','m'),('slopePct','Average grade','%'),('elevationM','Cell elevation','m'),
            ('aboveM3','Above base' if kind=='volume' else 'Gain','m³'),
            ('belowM3','Below base' if kind=='volume' else 'Loss','m³'),('netM3','Signed net','m³'),
            ('aboveMassTonnes','Mass above','t'),('aboveValueUSD','Value above','USD')]
    cards=[(label,n(r[key])+' '+unit if r[key] is not None else 'Unknown') for key,label,unit in fields if key in r]
    text=[]
    if row.get('shapeMethod'):
        text.append('Reused a saved shape without moving its vertices.' if row['shapeMethod']=='unchanged'
                    else 'Adjusted the vertices of a saved shape before measuring.')
    if row.get('us'):
        converted=[f"{label} {n(value, digits)} {unit}" if value is not None else f"{label} unknown"
                   for label,value,unit,digits in quantities.labels(kind,row['us'])]
        text.append('<b>US equivalents</b> · '+' · '.join(converted)+'.')
    if kind=='point':
        text.append(f"Grid E {n(r['easting'],3)} · N {n(r['northing'],3)} {row['product']['frame']['unit']}.")
    if row.get('surface'):
        text.append(f"Surface · {e(row['surface']['name'])} ({e(row['surface']['date'] or 'undated')}).")
    if 'profile' in r:
        text.append(f"{r['validSamples']} of {r['sampleCount']} profile samples valid. Missing cells break the line. Vertical exaggeration varies.")
    if 'tapeM' in r:
        text.append(f"Measured horizontal span {n(r['tapeM'],3)} m. Grid minus tape {n(r['scaleDifferenceM'],3)} m ({n(r['scaleDifferencePct'])}%). Scale check only. Ground and grid distances can differ.")
    if 'base' in row:
        base=row['base']
        if base['method']=='constant':
            text.append(f"Horizontal base at {n(base['zM'],3)} m.")
        else:
            text.append(f"Plane fitted to {base['samples']} boundary cells. Fit RMS {n(base['fitRmseM'],3)} m. Check whether the boundary follows the toe.")
    if 'baseline' in row:
        text.append(f"Current minus {e(row['baseline']['name'])} ({e(row['baseline']['date'])}). Mean difference {n(r['deltaMeanM'],3)} m. RMS {n(r['deltaRmsM'],3)} m.")
    if 'stableRmsM' in row:
        text.append(f"Unchanged ground RMS {n(row['stableRmsM'],3)} m. Excluded {r['ignoredCells']:,} cells with absolute change ≤ {n(r['thresholdM'],4)} m from volume totals. No shift correction.")
    if 'validCells' in r:
        text.append(f"Covered {n(r['sampledAreaM2'])} m² ({n(r['coveragePct'],1)}% of cell centers). {r['missingCells']:,} missing. Elevations {n(r['minM'])} to {n(r['maxM'])} m, mean {n(r['meanM'])} m.")
    if 'biasM' in r:
        text.append(f"If every height were off by {n(r['biasM'],3)} m, the volume over the sampled area would shift by {n(r['sensitivityM3'])} m³ before thresholding. This is a scenario, not a measured error.")
    elif row['kind'] in ('volume','change'):
        text.append('The effect of a height error on this volume was not tested.')
    if row.get('material'):
        text.append('Material · '+e(row['material'])+'.')
    if 'densityKgM3' in r:
        text.append(f"Bulk density assumption {n(r['densityKgM3'])} kg/m³.")
    if 'usdPerM3' in r:
        text.append(f"Unit price assumption {n(r['usdPerM3'])} USD/m³.")
    return (f'<article><div class="row"><h3><span class="n">{row["number"]}</span>{e(row["title"])}</h3>'
            f'<small>{e(KINDS[kind])} · {e(row["severity"])}</small></div>'
            f'<p>{e(row["description"])}</p>'+metrics(cards)+(profile(r['profile']) if 'profile' in r else '')+
            (difference_inset(grid) if grid else '')+
            (f'<p class="quiet">{e(row["differenceFile"])} · Signed differences in meters before thresholding. Blank cells are NoData.</p>' if row.get('differenceFile') else '')+
            '<p class="quiet">'+' '.join(text)+'</p></article>')

def checkpoint_section(check):
    header='<h2>Position checks</h2>'
    if not check:
        return header+'<p class="notice">No checkpoint assessment included. Positional accuracy remains unverified.</p>'
    s=check['stats']
    cells=[]
    if s['nHorizontal']:
        cells.extend([('Horizontal sample RMSE',n(s['rmseH'],3)+' m'),('Worst horizontal',n(s['maxH'],3)+' m')])
    if s['nVertical']:
        cells.extend([('Vertical sample RMSE',n(s['rmseZ'],3)+' m'),('Largest |ΔZ|',n(s['maxZ'],3)+' m')])
    summary=(f"<p>Reviewer · {e(check['reviewer'])} · {e(check['created'][:10])}. "
             f"Withholding declared for {s['total']} points. Horizontal n = {s['nHorizontal']}. Vertical n = {s['nVertical']}.</p>")
    for pattern in ('checkerboard','ring'):
        assisted=sum(r.get('pickMethod')==pattern+'-assisted' for r in check['rows'])
        if assisted:
            noun='pick' if assisted==1 else 'picks'
            summary+=f"<p>The operator reported using local {pattern} refinement for {assisted} horizontal {noun}. See checkpoints.csv for pixel shifts. This does not establish survey accuracy.</p>"
    rows=[]
    for i,r in enumerate(check['rows'],1):
        notes=[r[k] for k in ('omitted','noHeight') if k in r]
        notes.extend(f"{axis.title()} over limit" for axis in ('horizontal','vertical') if r.get(axis+'Review')=='over')
        rows.append([f"C{i} · {r['id']}",*[n(r.get(k),3) if r.get(k) is not None else '·'
                     for k in ('dx','dy','horizontalError','dz')],'. '.join(notes)])
    means=[f"{axis} {n(s[key],3)} m" for axis,key in [('E','biasX'),('N','biasY'),('Z','biasZ')] if s.get(key) is not None]
    return (header+summary+f'<p class="notice">{e(check["scope"])}</p>'+metrics(cells)+
            ('<p>Mean signed error · '+' · '.join(means)+'.</p>' if means else '')+
            residuals.report(check)+
            table(['Point','ΔE m','ΔN m','Horizontal m','ΔZ m','Review / omission'],rows)+
            '<p class="quiet">Horizontal RMSE uses the mean squared radial error. Vertical RMSE uses signed height differences squared. See the checkpoint table for reference coordinates and reported uncertainties. A centered dot marks an unavailable component.</p>')


def render(packet,path,grids=None):
    p=packet['product']
    rows=packet['measurements']
    check=packet['checks']
    brief=packet['brief']
    f=p['frame']
    client=' · '.join(e(brief[k]) for k in ('client','author') if brief[k])
    tag='SYNTHETIC TRAINING · NO FIELD EVIDENCE' if packet['training'] else 'MAP REVIEW'
    def accuracy_card(label,count,value):
        total=check['stats'][count] if check else 0
        if not total:
            return label+' checks','No samples' if check else 'None included'
        return f'{label} RMSE · n = {total}',n(check['stats'][value],3)+' m'
    summary=metrics([('Grid spacing',n(p['resolution']*100,2)+' cm'),('Mapped items',str(len(rows))),
                     accuracy_card('Horizontal','nHorizontal','rmseH'),accuracy_card('Vertical','nVertical','rmseZ')])
    warnings='<p class="notice">'+' '.join(e(w) for w in packet['warnings'])+'</p>' if packet['warnings'] else ''
    # Bound the HTML in large reports. Native grid exports are independent of this display limit.
    insets=dict(list((grids or {}).items())[:12])
    cards=''.join(observation(row,insets.get(row['number'])) for row in rows)
    if grids and len(grids)>len(insets):
        cards+='<p>Insets show the first 12 volume and change observations in this report.</p>'
    tall=p['height']>p['width'] and len(brief['findings'])+len(brief['limitations'])+len(warnings)<1400
    methods=['Horizontal positions use the projected grid. Pixel spacing describes detail and cannot establish accuracy.']
    if 'usUnits' in packet:
        methods.append(e(packet['usUnits']))
    if any(row['kind'] in ('line','area','volume','stable','change') for row in rows):
        methods.append('Grid distances and plan areas can differ from measurements on the ground.')
    if any(row.get('surface') for row in rows) or (check and check['stats']['nVertical']):
        methods.append('Height readings use original cells. A DSM can include structures and vegetation. A DTM depends on ground classification.')
    if any('validCells' in row['result'] for row in rows):
        methods.append('Totals use valid cell centers inside the outline. Missing cells are excluded.')
    if any(row['kind'] in ('volume','change') for row in rows):
        methods.append('Signed volumes use surface minus base or later minus earlier elevation.')
    provenance=[]
    for product in packet['layers']:
        ref=product['frame']
        height=' · '.join(v for v in [ref['vertical'],ref['verticalName'],ref['geoid'],ref['zUnit']] if v)
        provenance.append(f"""<article><b>{e(product['name'])}</b> · {e(PRODUCTS[product['kind']])} · {e(product['date'] or 'Flight date unknown')}
        <p class="quiet">EPSG:{ref['epsg']} · {e(ref['unit'])} · {e(ref['realization'] or 'Realization unknown')} · Epoch {e(ref['epoch'] or 'unknown')}<br>
        Heights · {e(height)}. Source · {e(product['origin'])}. Control supplied · {e(product['control'])}.
        Camera input · {e(product.get('cameraInput','Unknown'))}.</p>
        <code>SHA-256 · {e(product['sha256'])}</code></article>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
    <title>{e(brief['title'])} | Map review</title><style>{STYLES}</style></head><body>
    <header><b>OpenDronePlanner &nbsp; / &nbsp; {tag}</b><span>Prepared {e(packet['prepared'][:10])} UTC</span></header>
    <h1>{e(brief['title'])}</h1><p>{client}</p>
    <p class="quiet">{e(p['name'])} · {e(PRODUCTS[p['kind']])} · {e(p['date'] or 'Flight date unknown')} · {p['width']:,} × {p['height']:,} cells</p>
    {summary}<section class="overview{' tall' if tall else ''}">{figure(p,path,rows,check)}
    <div><h2>Findings and intended use</h2><p class="text">{e(brief['findings'] or 'No reviewed findings supplied.')}</p>
    <p class="text">{e(brief['limitations'])}</p>{warnings}</div></section>
    {'<h2>Map observations</h2>'+cards if cards else ''}
    <section class="position-checks{' compact-checks' if check and len(check['rows'])<=10 else ''}{' detail-page' if check and not rows and tall else ''}">{checkpoint_section(check)}</section>
    <section class="methods"><h2>Method and source files</h2><p>{' '.join(methods)}</p>
    <p>These results describe the submitted samples and assumptions. They do not certify a boundary, a survey standard, a payment quantity or compliance with a contract.</p>
    {''.join(provenance)}</section>
    <footer><b>{tag}</b><span>ODP {e(packet.get('appVersion',''))} · EPSG:{f['epsg']} · Sources identified by SHA-256</span></footer></body></html>""".encode('utf8')
