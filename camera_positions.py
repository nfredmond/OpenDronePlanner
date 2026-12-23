"""Review camera position overrides separately from ground control and independent checks."""
import csv
import hashlib
import io
import math
from pathlib import Path
import re
from statistics import median

from PIL import Image
from pyproj import CRS, Transformer

from acquisition import GEOD, finite
from imagery import audit, coordinate
import photo_review
import survey

TEMPLATE = ('filename', 'longitude', 'latitude', 'altitude_m', 'horizontal_m', 'vertical_m', 'solution')
MODES = ('embedded', 'uploaded', 'csv', 'autel')
MAX_BYTES = 16 * 1024**2


def primary_jpeg(image):
    """XT705 originals can wrap one camera frame and its preview in an MP index."""
    if image.format == 'JPEG':
        return True
    if image.format != 'MPO' or image.tell() != 0 or image.n_frames != 2:
        return False
    entries = getattr(image, 'mpinfo', {}).get(0xB002, [])
    types = [item['Attribute']['MPType'] for item in entries]
    return (types == ['Baseline MP Primary Image', 'Large Thumbnail (VGA Equivalent)']
            and entries[0]['DataOffset'] == 0 and entries[0]['Size'] > entries[1]['Size'] > 0)


def geotagged_camera(path, expected=None):
    """Read EXIF again. Only the tested Autel schema may use this experimental adapter."""
    with path.open('rb') as stream:
        if expected is not None:
            if hashlib.file_digest(stream,'sha256').hexdigest()!=expected:
                raise ValueError('The original camera image changed on disk.')
            stream.seek(0)
        data = stream.read(256 * 1024)
        stream.seek(0)
        with Image.open(stream) as im:
            exif = im.getexif()
            make, model = (str(exif.get(k, '')).strip(' \x00') for k in (271, 272))
            if (not primary_jpeg(im) or make.casefold() != 'autel robotics' or model != 'XT705' or
                    b'xmlns:drone="http://www.dji.com/drone-dji/1.0/"' not in data):
                raise ValueError('The experimental camera adapter requires original Autel XT705 JPEGs.')
            gps = exif.get_ifd(34853)
            if not all(k in gps for k in (1,2,3,4,5,6)) or gps[5] not in (b'\x00',b'\x01',0,1):
                raise ValueError('The camera GPS record is incomplete.')
            x = coordinate(gps[4], gps[3], ('E','W'))
            y = coordinate(gps[2], gps[1], ('N','S'))
            z = finite(gps[6], 'Camera altitude magnitude', 0, 50000)
            if gps[5] in (b'\x01',1):
                z = -z

    def tag(key, low, high):
        matches = re.findall(rb'(?<![\w-])drone:'+key.encode()+rb'\s*=\s*["\x27]([+\-0-9.]{1,24})["\x27]', data)
        if len(matches) != 1:
            raise ValueError(f'Expected exactly one {key} tag.')
        return finite(matches[0], key, low, high)

    if tag('RtkFlag',0,255) != 50:
        raise ValueError('Only the tested raw flag value 50 is supported. Confirm the solution independently.')
    x2, y2, z2 = (tag('GpsLongtitude',-180,180), tag('GpsLatitude',-90,90), tag('AbsoluteAltitude',-50000,50000))
    if (abs(x)>180 or abs(y)>90 or GEOD.inv(x,y,x2,y2)[2]>.05 or abs(z-z2)>.05):
        raise ValueError('EXIF and camera XMP positions disagree. Resolve the record before weighting it.')
    # Match the pinned ODX 3.8.3 DJI XMP convention in opendm/photo.py. GeoEntry
    # accepts the final values directly. These are weights, not observed map errors.
    h = 2 * max(tag('RtkStdLon',.0001,100), tag('RtkStdLat',.0001,100))
    v = 2 * tag('RtkStdHgt',.0001,100)
    return x,y,z,h,v


def geo_bytes(rows):
    lines = ['EPSG:4326']
    for name,(x,y,z,h,v) in rows.items():
        if re.search(r'\s|%20', name) or name.startswith('#'):
            raise ValueError('Use simple image filenames without spaces, %20 or a leading #.')
        # NaN in these three fields is the engine convention for no angle override.
        lines.append(f'{name} {x:.12f} {y:.12f} {z:.8f} nan nan nan {h:.8f} {v:.8f}')
    return ('\n'.join(lines)+'\n').encode('utf8')


def csv_positions(text):
    stream = io.StringIO(text)
    first = stream.readline().strip()
    candidates = [sep for sep in (',',';','\t') if len(first.split(sep))==len(TEMPLATE)]
    if len(candidates)!=1:
        raise ValueError('Use the camera CSV template with one comma, semicolon or tab delimiter.')
    stream.seek(0)
    reader = csv.reader(stream, delimiter=candidates[0], strict=True)
    try:
        header = [k.strip().lower() for k in next(reader)]
        if sorted(header)!=sorted(TEMPLATE):
            raise ValueError('Camera CSV fields must match the template. Use camera centers in WGS 84, with heights and uncertainties in meters.')
        result = {}
        for row in reader:
            if not row:
                continue
            if len(row)!=len(header):
                raise ValueError(f'Check the column count on camera row {reader.line_num}.')
            record = dict(zip(header, (x.strip() for x in row)))
            name = record['filename']
            if not name or name in result:
                raise ValueError(f'Camera row {reader.line_num} needs a unique image filename.')
            if record['solution'].casefold() not in ('fixed','rtk fixed','ppk fixed'):
                raise ValueError(f'Camera row {reader.line_num} needs a verified fixed solution. Do not substitute phone positions.')
            result[name] = tuple(finite(record[key],f'{name} {key}',lo,hi) for key,lo,hi in (
                ('longitude',-180,180), ('latitude',-90,90), ('altitude_m',-50000,50000),
                ('horizontal_m',.0001,10000), ('vertical_m',.0001,10000)))
        return result
    except csv.Error as exc:
        raise ValueError(f'Check quoting on camera row {reader.line_num}.') from exc


def parse_geo(text):
    """Use ODX filename and axis order. Keep original geo.txt bytes for upload."""
    lines = text.strip().splitlines()
    if not lines:
        raise ValueError('The camera file is empty.')
    header = survey.clean(lines[0], 'Coordinate header', 512, True)
    try:
        zone = re.fullmatch(r'WGS84 UTM ([1-9]|[1-5]\d|60)([NS])',header)
        if zone:
            crs = CRS.from_epsg((32600 if zone[2]=='N' else 32700)+int(zone[1]))
        elif re.fullmatch('(?i)epsg:[0-9]{3,6}',header):
            crs = CRS.from_epsg(int(header[5:]))
        elif header.strip("'").startswith('+proj='):
            crs = CRS.from_proj4(header.strip("'"))
        else:
            raise ValueError()
        if not (crs.is_projected or crs.is_geographic) or crs.is_compound:
            raise ValueError()
        to_ll = Transformer.from_crs(crs,4326,always_xy=True,allow_ballpark=False)
    except Exception:
        raise ValueError('Check the geo.txt horizontal CRS. Use an EPSG code, WGS84 UTM zone or a supported PROJ definition.') from None
    rows = {}
    oriented = set()
    for i,line in enumerate(lines[1:],2):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        fields = line.split()
        if len(fields) not in (3,4,7) and len(fields)<9:
            raise ValueError(f'Check geo.txt row {i}. Provide complete coordinate, angle and uncertainty fields.')
        name = fields[0]
        if name in rows:
            raise ValueError(f'Duplicate image at geo.txt row {i}.')
        try:
            x,y = map(float,fields[1:3])
            if crs.is_geographic and (abs(x)>180 or abs(y)>90):
                raise ValueError()
            lon,lat = to_ll.transform(x,y,errcheck=True)
            if not (math.isfinite(lon) and math.isfinite(lat) and abs(lon)<=180 and abs(lat)<=90):
                raise ValueError()
            z = finite(fields[3], 'Height', -50000, 50000) if len(fields)>3 else None
            if len(fields)>=7:
                angles = list(map(float,fields[4:7]))
                if not (all(map(math.isnan,angles)) or all(map(math.isfinite,angles))):
                    raise ValueError()
                if all(map(math.isfinite,angles)):
                    oriented.add(name)
            h,v = (finite(t,'Camera uncertainty',.0001,10000) for t in fields[7:9]) if len(fields)>=9 else (None,None)
        except Exception:
            raise ValueError(f'Check coordinates, angles and uncertainties at geo.txt row {i}.') from None
        rows[name] = lon,lat,z,h,v
    return header,rows,oriented


def details(rows, selected):
    included = {f['name']:f for f in selected}
    missing = sorted(included.keys()-rows.keys())
    extra = sorted(rows.keys()-included.keys())
    matched = sorted(included.keys()&rows.keys())
    if not matched:
        raise ValueError('No selected image filename matches the camera positions. Match spelling and case exactly.')
    offsets = []
    for name in matched:
        f = included[name]
        if f.get('gps'):
            dist = GEOD.inv(*rows[name][:2], *f['gps'])[2]
            if math.isfinite(dist):
                offsets.append((dist,name))
    def span(i):
        values = [rows[k][i] for k in matched if rows[k][i] is not None]
        return [min(values),max(values),len(values)] if values else None
    warnings = []
    if missing:
        warnings.append('Unmatched selected photos keep embedded positions. Verify this mixed source.')
    if extra:
        warnings.append('Some rows do not match a selected photo. The engine receives the original file.')
    if offsets and max(offsets)[0]>100:
        warnings.append('A position moved over 100 m from its EXIF tag. Check the grid, axes, filenames and antenna offsets.')
    if not span(2) or span(2)[2]<len(matched):
        warnings.append('Missing altitude entries can remove existing EXIF heights.')
    if not span(3) or span(3)[2]<len(matched):
        warnings.append('Rows without camera uncertainties can replace reported precision with engine defaults.')
    return dict(matched=len(matched),total=len(selected),missing=len(missing),extra=len(extra),
                missingExamples=missing[:5],extraExamples=extra[:5],warnings=warnings,
                height=span(2),horizontal=span(3),vertical=span(4),
                offset=dict(count=len(offsets),medianM=median(d for d,_ in offsets),
                            worstM=max(offsets)[0],worstPhoto=max(offsets)[1]) if offsets else None)


def resolve(owner, capture, body, photos, preview=False):
    """Return immutable engine input and an audit of the active images and source bytes."""
    selection = body.get('cameraInput', {})
    if not isinstance(selection,dict):
        raise ValueError('Choose the camera position source again.')
    files = capture['files']
    original = next((f for f in files if f['name'].casefold()=='geo.txt'),None)
    source = selection.get('source', None if original else 'embedded')
    if source not in MODES:
        raise ValueError('Choose embedded image positions or explicitly review the camera override before processing.')
    if source=='embedded':
        return dict(source=source,total=len(photos)),None
    if not photos or any(f['kind']=='video' for f in files):
        raise ValueError('Use a still-image capture for camera overrides. Video frame names are not available before extraction.')
    folder = owner.capture_path(capture['id'])/'media'
    crs = 'EPSG:4326'
    note = survey.clean(selection.get('heightNote'), 'camera height reference and source',200,True)
    record = dict(source=source,heightNote=note)
    if source=='autel':
        rows = {}
        for f in photos:
            name = f['name']
            if Path(name).suffix.casefold() not in ('.jpeg','.jpg'):
                raise ValueError('Select only original XT705 JPEGs for the experimental adapter.')
            try:
                rows[name] = geotagged_camera(folder/name,f['sha256'])
            except (ValueError, TypeError, OSError, ArithmeticError) as exc:
                raise ValueError(f'{name} could not be verified. {exc}') from None
        data = geo_bytes(rows)
        record['basis']='Experimental XT705 weights. H = 2 × max(RtkStdLon, RtkStdLat). V = 2 × RtkStdHgt. Raw flag 50.'
    else:
        f = original if source=='uploaded' else survey.lookup(files,selection.get('file'),'name')
        if not f or (source=='csv' and not f['name'].lower().endswith('.csv')):
            raise ValueError('Choose a camera CSV or the original geo.txt from this capture.')
        with (folder/f['name']).open('rb') as stream:
            raw = stream.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError('Use a camera record of up to 16 MiB.')
        if hashlib.sha256(raw).hexdigest()!=f['sha256']:
            raise ValueError('The original camera record changed on disk.')
        record.update(file=f['name'],fileHash=f['sha256'])
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError('Save the camera record as UTF-8.') from None
        if source=='uploaded':
            crs,rows,oriented = parse_geo(text)
            record['angleOverrides'] = len(oriented & {f['name'] for f in photos})
            data = raw
        else:
            rows = csv_positions(text)
            if set(rows)!={p['name'] for p in photos}:
                raise ValueError('The camera CSV must match every selected photo exactly once. Check exclusions, case and RAW pairs.')
            data = geo_bytes(rows)
    record.update(details(rows,photos),crs=crs,sha256=hashlib.sha256(data).hexdigest(),size=len(data))
    if record.get('angleOverrides'):
        record['warnings'].append(f"{record['angleOverrides']} matched rows also replace camera yaw, pitch and roll. Verify the angle convention.")
    if source=='autel':
        record['warnings'].append('Camera-reported precision and raw flag 50 do not establish a fixed solution or map accuracy. Verify the flight record.')
    record['review']=survey.digest([capture['id'],record,[(p['name'],p['sha256']) for p in photos]])
    if not preview and (selection.get('review')!=record['review'] or selection.get('confirmed') is not True):
        raise ValueError('Review the camera override for the current photo selection, then confirm its reference and units.')
    return record,data


def preview(owner, body, export=False):
    capture = owner.read(body['id'])
    pairs = audit(capture['files'])['pairedRaw']
    if pairs and body.get('pairedRaw') not in ('both','jpeg'):
        raise ValueError('Choose how to handle matched RAW and JPEG pairs first.')
    omit = photo_review.omissions(capture,body,pairs)
    photos = [f for f in capture['files'] if f['kind']=='photo' and f['name'] not in omit]
    result,data=resolve(owner,capture,body,photos,preview=not export)
    if export and data is None:
        raise ValueError('No camera override to export.')
    return data if export else result
