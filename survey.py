"""Survey records, coordinate checks and ODM input. Grid coordinates retain native units."""
import csv
import hashlib
import io
import json
import math
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from pyproj import CRS, Transformer
from shapely.geometry import MultiPoint
from acquisition import finite, GEOD
import photo_bytes

UNITS = {'m': 1.0, 'ft': 0.3048, 'us-ft': 1200 / 3937}
VERTICALS = {'unknown', 'ellipsoid', 'orthometric', 'local'}
METHODS = {'rtk', 'ppk', 'total-station', 'survey-record', 'static', 'example'}
ROLES = ('control', 'check', 'reference')
HEADERS = {
    'id': ('id', 'name', 'point', 'point id', 'point name', 'gcp label', 'point number'),
    'x': ('easting', 'east', 'x', 'e'),
    'y': ('northing', 'north', 'y', 'n'),
    'z': ('height', 'elevation', 'z', 'elev'),
    'role': ('role', 'point role'),
    'method': ('method', 'survey method'),
    'solution': ('solution', 'solution status', 'fix status'),
    'horizontal': ('horizontal uncertainty', 'horizontal', 'h accuracy', 'hrms', 'horizontal rms'),
    'vertSigma': ('vertical uncertainty', 'vertical', 'v accuracy', 'vrms', 'vertical rms'),
    'occupation': ('occupation', 'duration', 'duration s'),
    'pole': ('antenna height', 'pole height', 'pole'),
    'correction': ('correction type', 'correction source', 'correction'),
    'description': ('description', 'notes', 'comment'),
}
ROLE_NAMES = {'gcp':'control', 'ground control':'control', 'checkpoint':'check',
              'check point':'check', 'cp':'check', 'ref':'reference'}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def matches_register(book, identity, revision):
    """Verify both the imported survey and its separate list of photo marks."""
    basis = {k:v for k,v in book.items() if k not in ('revision','id','marks')}
    return (book['id'] == identity == digest(basis)
            and book['revision'] == revision == digest([identity, book['marks']]))


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def clean(value, label, limit=160, required=False):
    if value is None:
        value = ''
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f'{label} must be plain text of at most {limit} characters.')
    result = value.strip()
    if required and (not result or result.lower() in ('unknown','unspecified','n/a','none','?')):
        raise ValueError(f'Enter {label}.')
    return result


def grid(code):
    if not re.fullmatch(r'[1-9]\d{2,5}', str(code)):
        raise ValueError('Enter the numeric EPSG code of the projected grid.')
    try:
        crs = CRS.from_epsg(int(code))
    except Exception:
        raise ValueError('Unrecognized EPSG code. Check the project survey record.') from None
    if (not crs.is_projected or crs.is_compound or crs.to_epsg() in (3857,3395)
            or len(crs.axis_info) != 2 or {a.direction for a in crs.axis_info} != {'east','north'}):
        raise ValueError('Use a two-dimensional projected local grid, such as UTM or State Plane. '
                         'Geographic degrees, Web Mercator and ground coordinates are unsupported.')
    for unit, factor in UNITS.items():
        if all(math.isclose(a.unit_conversion_factor, factor, rel_tol=1e-10) for a in crs.axis_info):
            return crs, unit
    raise ValueError('Unsupported grid units. Choose meters, international feet or US survey feet.')


def reference(values, code, unit):
    epsg = int(code)
    if values.get('unit', unit) != unit:
        raise ValueError(f'Horizontal units disagree with EPSG:{epsg}. Expected {unit}. Check grid versus ground.')
    epoch = values.get('epoch')
    vertical = values.get('vertical', 'unknown')
    zunit = values.get('zUnit', 'unknown')
    if vertical not in VERTICALS or zunit not in (*UNITS, 'unknown'):
        raise ValueError('Choose a supported height type and unit.')
    if vertical != 'unknown' and zunit not in UNITS:
        raise ValueError('Declare height units before using elevations.')
    realization=clean(values.get('realization'), 'datum realization')
    if realization.casefold() in ('unknown','unspecified','n/a','none','?'):
        realization=''
    return dict(epsg=epsg, unit=unit,
                epoch=finite(epoch,'Coordinate epoch',1800,2200) if epoch not in ('', None) else None,
                realization=realization,
                vertical=vertical, zUnit=zunit,
                verticalName=clean(values.get('verticalName'), 'height datum or local benchmark', required=vertical!='unknown'),
                geoid=clean(values.get('geoid'), 'geoid or leveling method', required=vertical=='orthometric'))


HORIZONTAL = ('epsg','unit','realization','epoch')
FRAME_LABELS = dict(epsg='EPSG',unit='grid units',realization='datum realization',epoch='epoch',
                    vertical='height type',verticalName='height datum',geoid='geoid or leveling method',
                    zUnit='height units')


def frame_conflicts(a, b, height=False):
    """Fields that prevent comparison. Known height units convert independently."""
    keys = HORIZONTAL + (('vertical','verticalName','geoid') if height else ())
    conflicts = [k for k in keys if k not in a or k not in b or a[k] != b[k]
                 or (k=='vertical' and a[k]=='unknown')]
    if height and (a.get('zUnit') not in UNITS or b.get('zUnit') not in UNITS):
        conflicts.append('zUnit')
    return conflicts


def same_frame(a, b, height=False):
    return not frame_conflicts(a,b,height)


def frame_details(a, b, height=False):
    def value(frame,key):
        v=frame.get(key)
        return 'unknown' if v is None or v=='' else str(v)
    return ', '.join(f'{FRAME_LABELS[k]} ({value(a,k)} vs {value(b,k)})'
                     for k in frame_conflicts(a,b,height))


def csv_rows(text, layout='header'):
    if not isinstance(text, str) or not text or len(text) > 4_000_000:
        raise ValueError('Choose a UTF-8 CSV of at most 4 million characters.')
    if layout not in ('header','en','ne','manual'):
        raise ValueError('Choose a supported column layout.')
    source=text.lstrip('\ufeff')
    # Inspect parsed headers so separators inside quoted labels do not choose the dialect.
    candidates=[]
    for separator in (',',';','\t'):
        try:
            row=next(csv.reader(io.StringIO(source),delimiter=separator,strict=True),[])
        except csv.Error:
            continue
        if len(row)>=3:
            candidates.append(separator)
    if len(candidates)!=1:
        raise ValueError('Use a single comma, semicolon or tab delimiter and at least three fields.')
    rows = csv.reader(io.StringIO(source), delimiter=candidates[0], strict=True)
    if layout == 'header':
        header = [clean(k,'Column name',100) for k in next(rows,[])]
        if sum(bool(re.fullmatch(r'[+\-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+\-]?\d+)?',k)) for k in header) >= 2:
            raise ValueError('The first row looks like data. Select a layout without a header to keep that point.')
    else:
        width = len(next(csv.reader(io.StringIO(source), delimiter=candidates[0], strict=True)))
        if layout=='manual':
            header = [f'Column {i+1}' for i in range(width)]
        else:
            if width not in (4,5):
                raise ValueError('Use point name, two grid coordinates, elevation and optional code. For other layouts, map columns manually.')
            axes = ['Easting','Northing'] if layout=='en' else ['Northing','Easting']
            header = ['Point name',*axes,'Elevation','Code'][:width]
    names = [k.casefold() for k in header]
    if not header or not all(header) or len(set(names)) != len(names) or len(header)>160:
        raise ValueError('Use a unique, nonempty header for each CSV column.')
    records = []
    for n, row in enumerate(rows,2 if layout=='header' else 1):
        if not row:
            continue
        if len(records) >= 2000 or len(row)!=len(header):
            raise ValueError(f'Check row {n}. Use up to 2,000 points with matching column counts.')
        records.append(dict(zip(header, (v.strip() for v in row))))
    if not records:
        raise ValueError('The CSV contains no points.')
    return header, records


def columns(text, layout='header'):
    header, rows = csv_rows(text,layout)
    normalized = [re.sub(r'\s*\((m|ft|us-ft)\)$','',k.lower().replace('_',' ')) for k in header]
    likely = {}
    for key, aliases in HEADERS.items():
        matches = [h for h,n in zip(header,normalized) if n in aliases]
        if len(matches)==1:
            likely[key]=matches[0]
    if layout in ('en','ne') and 'Code' in header:
        likely['description']='Code'
    return dict(header=header, count=len(rows), sample=rows[:3], mapping=likely)


def null_height(raw, marker):
    """Match a declared null value without treating ordinary zero as missing."""
    if not raw or not marker:
        return False
    if raw.casefold() == marker.casefold():
        return True
    try:
        value, sentinel = Decimal(raw), Decimal(marker)
        return value.is_finite() and sentinel.is_finite() and value == sentinel
    except InvalidOperation:
        return False


def check_grid_location(crs, points):
    # Invert the projection within its own datum, never change datum for checks.
    transform = Transformer.from_crs(crs,crs.geodetic_crs,always_xy=True,allow_ballpark=False)
    area = crs.area_of_use
    for point in points:
        lon, lat = transform.transform(point['x'],point['y'])
        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise ValueError(f"{point['id']} is outside the coordinate system.")
        if area:
            west,south,east,north=area.bounds
            if not south-.05 <= lat <= north+.05 or (west<east and not west-.05 <= lon <= east+.05):
                raise ValueError(f"{point['id']} falls outside the EPSG area of use. Check east/north order, zone and units.")


def import_book(body, files):
    text = body.get('csv')
    layout=body.get('layout','header')
    header, rows = csv_rows(text,layout)
    mapping = body['mapping'] if 'mapping' in body else columns(text,layout)['mapping']
    if not isinstance(mapping,dict) or not {'id','x','y'} <= mapping.keys():
        raise ValueError('Map the point ID, easting and northing columns.')
    if (set(mapping) - HEADERS.keys() or len(set(mapping.values())) != len(mapping)
            or set(mapping.values()) - set(header)):
        raise ValueError('Assign each field to a different source column.')
    source=body.get('frame',{})
    crs, unit=grid(source.get('epsg'))
    ref=reference(source,source['epsg'],unit)
    for key in ('x','y','z','horizontal','vertSigma','pole'):
        label=mapping.get(key,'')
        suf=re.search(r'\((m|ft|us-ft)\)$',label.lower())
        if suf and suf[1] != (ref['zUnit'] if key in ('z','vertSigma','pole') else unit):
            raise ValueError('Units in the CSV header disagree with the chosen units.')
    sentinel=clean(body.get('nullHeight'),'Null elevation marker',40)
    missing=0
    if 'z' in mapping:
        for row in rows:
            if null_height(row[mapping['z']], sentinel):
                row[mapping['z']]=''
                missing+=1
        if ref['zUnit']=='unknown' and any(r[mapping['z']] for r in rows):
            raise ValueError('Specify units for the elevation column or omit that column.')
    elif sentinel:
        raise ValueError('Map the elevation field or clear the null elevation marker.')
    setup = {k:clean(body.get(k),k,250) for k in ('receiver','antenna','correction','occupation','revisit','source')}
    point_roles=body.get('roles',{})
    points=[]
    seen=set()
    for n,row in enumerate(rows,2 if layout=='header' else 1):
        fields={key:row[col] for key,col in mapping.items()}
        point_id=fields['id']
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',point_id) or point_id.upper().startswith('CHK-'):
            raise ValueError(f'Row {n}. Use an alphanumeric ID with dots, underscores or hyphens, without the reserved CHK- prefix.')
        if point_id.casefold() in seen:
            raise ValueError(f'Duplicate point ID {point_id}. Resolve repeat occupations first.')
        seen.add(point_id.casefold())
        role=point_roles.get(point_id,fields.get('role','reference')).lower()
        role=ROLE_NAMES.get(role,role)
        if role not in ROLES:
            raise ValueError(f'{point_id}. Use control, check or reference for the role.')
        method=fields.get('method') or body.get('method','')
        method=method.lower().replace('_','-')
        solution=(fields.get('solution') or body.get('solution','')).lower().strip()
        if method not in METHODS or (role!='reference' and solution and solution not in ('fix','fixed','rtk fixed','ppk fixed','verified')):
            raise ValueError(f'{point_id}. Use verified observations. Float, autonomous and phone positions cannot serve as control or checks.')
        if role!='reference' and method in ('rtk','ppk') and solution not in ('fix','fixed','rtk fixed','ppk fixed'):
            raise ValueError(f'{point_id}. Confirm a fixed solution against the original field record.')
        values={}
        for key in ('x','y','z','horizontal','vertSigma','pole'):
            raw=fields.get(key)
            optional=key not in ('x','y')
            if key=='z' and (null_height(raw, '-9999') or null_height(raw, '-99999')):
                raise ValueError(f'{point_id}. Check the possible null elevation. Declare the missing value or verify the source.')
            low,high=(-1e8,1e8) if not optional else ((-50000,50000) if key=='z' else (0,10000))
            values[key]=None if optional and not raw else finite(raw, f'{point_id} {key}',low,high)
        if any(math.hypot(p['x']-values['x'],p['y']-values['y'])*UNITS[unit]<.001 for p in points):
            raise ValueError(f'{point_id}. Two points share a location. Check repeated occupations and roles.')
        points.append(dict(id=point_id,role=role,method=method,solution=solution,**values,
                           **{k:clean(fields.get(k),k,300) for k in ('description','correction','occupation')}))
    if set(point_roles)-{p['id'] for p in points}:
        raise ValueError('Role assignment uses a point absent from the file.')
    check_grid_location(crs,points)
    warnings=[]
    if missing:
        warnings.append(f'{missing} elevations matched the declared null value and remain unknown.')
    if any(p['method']=='example' for p in points):
        warnings.append('Training or public example. No verified field accuracy.')
    if not ref['realization'] or not ref['epoch']:
        warnings.append('Realization or coordinate epoch unspecified. Confirm reference compatibility before delivery.')
    if any(p['horizontal'] is None or (p['z'] is not None and p['vertSigma'] is None) for p in points if p['role']!='reference'):
        warnings.append('Some reference uncertainties are unknown. Check differences include reference error.')
    if not any(p['role']=='check' for p in points):
        warnings.append('No withheld checkpoints. Control fit cannot establish accuracy.')
    if not setup['source']:
        warnings.append('No survey record or field book reference supplied.')
    photos=[f for f in files if f.get('gps')]
    if photos:
        try:
            locate=Transformer.from_crs(crs,4326,always_xy=True,allow_ballpark=False)
            first=locate.transform(points[0]['x'],points[0]['y'],errcheck=True)
            if min(GEOD.inv(*first,*f['gps'])[2] for f in photos)>2000:
                warnings.append('First target is over 2 km from every geotagged image. Check axes, CRS and units.')
        except Exception:
            warnings.append('No datum transformation available for approximate camera search.')
    result=dict(frame=ref, crsName=crs.name, sourceHash=hashlib.sha256(text.encode()).hexdigest(),
                setup=setup, points=points, mapping=mapping, warnings=warnings)
    if layout!='header' or sentinel:
        result['format']=dict(layout=layout,nullHeight=sentinel)
    result['id']=digest(result)
    return dict(**result, marks=[], revision=digest([result['id'],[]]))


def lookup(items, id, key='id'):
    item=next((item for item in items if item[key]==id),None)
    if item is None:
        raise ValueError('That item does not belong to this capture. Refresh the workspace.')
    return item


def require_revision(book, revision):
    if not book or book['revision'] != revision:
        raise ValueError('The register changed. Reload control to avoid overwriting another edit.')


def usable_photo(f, *, for_odm=True):
    if (f['kind']!='photo' or not f.get('width') or not f.get('height')
            or Path(f['name']).suffix.lower() not in ('.jpg','.jpeg','.png','.tif','.tiff')):
        raise ValueError('Use an original with readable image dimensions.')
    if f.get('orientation')!=1:
        raise ValueError('Rotated or unverified EXIF orientation. Check the original before tagging.')
    if for_odm and re.search(r'\s|%20',f['name']):
        raise ValueError('Photo names with whitespace or %20 are ambiguous in ODM. Use a separate capture with simple filenames.')


def photo_preview(f, path, window, *, lossless=False):
    usable_photo(f)
    with photo_bytes.verified(path,f) as stream:
        with Image.open(stream) as image:
            if image.size!=(f['width'],f['height']) or image.getexif().get(274,1)!=1:
                raise ValueError('Image geometry changed. Check dimensions and EXIF orientation.')
            if image.width*image.height > 100_000_000:
                raise ValueError('Image exceeds the local marking limit of 100 megapixels.')
            part=image.crop(window) if window else image
            part.thumbnail((2000,2000),Image.Resampling.LANCZOS)
            data=io.BytesIO()
            if lossless:part.convert('RGB').save(data,format='PNG')
            else:part.convert('RGB').save(data,format='JPEG',quality=94)
            return data.getvalue()


def window_bounds(body, width, height):
    rect=body.get('window')
    if rect is None:
        return None
    if not isinstance(rect,list) or len(rect)!=4 or any(type(i) is not int for i in rect):
        raise ValueError('Expected a pixel window with four integer edges.')
    x,y,right,bottom=rect
    if not (0<=x<right<=width and 0<=y<bottom<=height):
        raise ValueError('Pixel window lies outside the image.')
    return tuple(rect)


def mark(book, files, body):
    target=lookup(book['points'],body['point'])
    if target['role']!='control':
        raise ValueError('Only ground control can be marked for engine submission. Keep checkpoints withheld.')
    f=lookup(files,body['photo'],'name')
    action=body.get('action','place')
    if action not in ('place','exclude','remove'):
        raise ValueError('Choose place, exclude or remove.')
    marks=[m for m in book['marks'] if (m['point'],m['photo'])!=(target['id'],f['name'])]
    if action!='remove':
        if f['kind']!='photo':
            raise ValueError('Choose a photo.')
        m=dict(point=target['id'],photo=f['name'],sha256=f['sha256'],excluded=action=='exclude')
        if not m['excluded']:
            usable_photo(f)
            for axis,size in [('x','width'),('y','height')]:
                # Integer indices represent pixel centers. Do not shift across the image boundary.
                m[axis]=finite(body.get(axis),axis,0,f[size]-1)
            from checkerboard import method
            m.update(method(body,[m['x'],m['y']],source=f))
            if any(k['photo']==m['photo'] and not k['excluded'] and math.hypot(
                    k['x']-m['x'],k['y']-m['y'])<1 for k in marks):
                raise ValueError('Another target is marked at the same pixel.')
        marks.append(m)
    if len(marks)>20000:
        raise ValueError('Split a register larger than 20,000 observations.')
    return {**book,'marks':marks,'revision':digest([book['id'],marks])}


def ranked_photos(book, files, point):
    target=lookup(book['points'],point)
    if target['role']!='control':
        raise ValueError('Choose a control point.')
    ref=book['frame']
    try:
        center=Transformer.from_crs(ref['epsg'],4326,always_xy=True,allow_ballpark=False).transform(
            target['x'],target['y'],errcheck=True)
    except Exception:
        center=None
    results=[]
    for f in files:
        if f['kind']!='photo':
            continue
        try:
            usable_photo(f)
            problem=''
        except ValueError as e:
            problem=str(e)
        d=GEOD.inv(*center,*f['gps'])[2] if center and f.get('gps') else None
        results.append(dict(name=f['name'],distance=d,problem=problem))
    return sorted(results,key=lambda x:(bool(x['problem']), x['distance'] is None, x['distance'],x['name']))


def control_bytes(book, files):
    """Stricter ODP preflight than the engine, which can proceed with sparse control."""
    controls=[p for p in book['points'] if p['role']=='control']
    frame=book['frame']
    if len(controls)<5:
        raise ValueError('Mark at least five distributed controls for the guided ODM export.')
    xy=MultiPoint([(p['x'],p['y']) for p in controls])
    if xy.convex_hull.area * UNITS[frame['unit']]**2 < .01:
        raise ValueError('Control geometry is collinear or too small to use.')
    if frame['vertical']=='unknown' or frame['zUnit']=='unknown':
        raise ValueError('Declare the height reference and units. Never substitute a missing elevation.')
    by_name={f['name']:f for f in files}
    lines=['EPSG:'+str(frame['epsg'])]
    observations={}
    for m in book['marks']:
        if not m['excluded']:
            observations.setdefault(m['point'],[]).append(m)
    for p in controls:
        if p['z'] is None:
            raise ValueError(f"{p['id']} needs a measured elevation.")
        items=observations.get(p['id'],[])
        if len({m['sha256'] for m in items})<3:
            raise ValueError(f"{p['id']} needs marks in at least three distinct images.")
        for m in sorted(items,key=lambda m:m['photo']):
            photo=by_name.get(m['photo'])
            if not photo or photo['sha256']!=m['sha256']:
                raise ValueError('A marked photo is missing or changed.')
            usable_photo(photo)
            if not (0<=m['x']<photo['width'] and 0<=m['y']<photo['height']):
                raise ValueError('A marked pixel is outside the original.')
            height=p['z']*UNITS[frame['zUnit']]
            lines.append(f"{p['x']:.9f} {p['y']:.9f} {height:.6f} {m['x']:.6f} {m['y']:.6f} {m['photo']} {p['id']}")
    return ('\n'.join(lines)+'\n').encode('utf8')


def book_summary(book, files):
    if not book:
        return None
    try:
        control_bytes(book,files)
        error=''
    except ValueError as exc:
        error=str(exc)
    return dict(id=book['id'],revision=book['revision'],error=error,
                **{role:sum(p['role']==role for p in book['points']) for role in ROLES},
                examples=any(p['method']=='example' for p in book['points']))


def stats(rows):
    """Signed map minus reference, in meters. No inferred missing component."""
    h=[r for r in rows if r.get('dx') is not None and r.get('dy') is not None]
    v=[r for r in rows if r.get('dz') is not None]
    out=dict(nHorizontal=len(h),nVertical=len(v),total=len(rows),rmseH=None,rmseZ=None,
             biasX=None,biasY=None,biasZ=None,maxH=None,maxZ=None,rmseX=None,rmseY=None)
    if h:
        for key,axis in [('X','dx'),('Y','dy')]:
            out['bias'+key]=math.fsum(r[axis] for r in h)/len(h)
            out['rmse'+key]=math.sqrt(math.fsum(r[axis]**2 for r in h)/len(h))
        out['rmseH']=math.sqrt(math.fsum(r['dx']**2+r['dy']**2 for r in h)/len(h))
        out['maxH']=max(math.hypot(r['dx'],r['dy']) for r in h)
    if v:
        out['biasZ']=math.fsum(r['dz'] for r in v)/len(v)
        out['rmseZ']=math.sqrt(math.fsum(r['dz']**2 for r in v)/len(v))
        out['maxZ']=max(abs(r['dz']) for r in v)
    return out
