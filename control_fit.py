"""Compare the engine's reported control observations with the submitted image marks."""
from collections import defaultdict
from html import escape
import hashlib
import http.client
import json
import math
import re
import time
from engine_review import TaskChanged
import survey


ASSET = 'ground_control_points.geojson'
MAX_BYTES = 16 * 1024**2
MAX_SUBMISSION = 16 * 1024**2
MAX_REGISTER = 32 * 1024**2
PIXEL_TOLERANCE = .01
POLL_CACHE_SECONDS = 60
POLL_READS = 4


def submitted(path, files, run):
    """The generated control file records the marks that actually went into this run."""
    control = run['control']
    with path.open('rb') as source:
        data = source.read(MAX_BYTES+1)
    digest = hashlib.sha256(data).hexdigest()
    inputs = run['inputs']
    if (len(data)>MAX_BYTES or digest!=control['hash'] or
            [(f['kind'],f['sha256'],f['size']) for f in inputs if f['name']=='gcp_list.txt']!=
            [('generated',digest,len(data))]):
        raise ValueError('Cannot verify submitted control file.')
    with path.with_name('submission.json').open('rb') as source:
        record = source.read(MAX_SUBMISSION+1)
    if len(record)>MAX_SUBMISSION:
        raise ValueError('Oversized submission record.')
    saved = json.loads(record,object_pairs_hook=unique_fields)
    if any(saved[k]!=run[k] for k in ('id','inputs','control')):
        raise ValueError('The saved submission and run disagree.')
    images = {f['name']:f for f in files if f['kind']=='photo'}
    selected = {f['name']:f['sha256'] for f in inputs if f['kind']=='photo'}
    if (len(images)!=sum(f['kind']=='photo' for f in files) or
            len(selected)!=sum(f['kind']=='photo' for f in inputs)):
        raise ValueError('Ambiguous photo records.')
    # The submitted control text has filenames but no image hashes. The frozen
    # marks supply the independent link to the photos used when picking them.
    with path.with_name('register.json').open('rb') as source:
        record = source.read(MAX_REGISTER+1)
    if len(record)>MAX_REGISTER:
        raise ValueError('Oversized submitted register.')
    frozen = json.loads(record,object_pairs_hook=unique_fields)
    if not survey.matches_register(frozen,control['register'],control['revision']):
        raise ValueError('The submitted register or marks changed.')
    if survey.control_bytes(frozen,images.values())!=data:
        raise ValueError('The submitted register and control file disagree.')
    marks = defaultdict(dict)
    header, *rows = data.decode('utf8').splitlines()
    if not re.fullmatch(r'EPSG:[0-9]+',header):
        raise ValueError('Unknown control file layout.')
    for row in rows:
        _,_,_,x,y,photo,point = row.split()
        image = images[photo]
        width,height = image['width'],image['height']
        u,v = float(x),float(y)
        if (selected[photo]!=image['sha256'] or type(image.get('orientation')) is not int or image['orientation']!=1 or
                type(width) is not int or type(height) is not int or
                not 0<=u<=width-1 or not 0<=v<=height-1 or photo in marks[point]):
            raise ValueError('Cannot verify submitted image marks.')
        marks[point][photo] = (u,v,width,height)
    if len(marks)<5 or len(marks)!=control['supplied'] or any(len(row)<3 for row in marks.values()):
        raise ValueError('Unexpected control count.')
    return marks


def vector(values,n):
    if (not isinstance(values,list) or len(values)!=n or
            any(type(x) not in (int,float) or not math.isfinite(x) for x in values)):
        raise ValueError('Missing or invalid engine residual.')
    return values


def rms(values):
    return math.sqrt(math.fsum(x*x for x in values)/len(values))


def unique_fields(items):
    obj = dict(items)
    if len(obj)!=len(items):
        raise ValueError('Ambiguous fields in the engine report.')
    return obj


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).digest()


def summarize(data,marks,*,detail_point=None):
    """The engine exports ENU errors in meters and per-image fractions of width and height."""
    obj = json.loads(data,object_pairs_hook=unique_fields)
    features = obj['features']
    if obj['type']!='FeatureCollection' or not isinstance(features,list):
        raise ValueError('Missing control features.')
    matched = set()
    reported = set()
    wrong = set()
    extra = 0
    rows = []
    views = []
    errors = []
    for feature in features:
        info = feature['properties']
        point = info['id']
        if not isinstance(point,str) or not point:
            raise ValueError('Missing control ID.')
        if point not in marks or point in reported:
            extra += 1
            if point in marks:
                wrong.add(point)
            continue
        reported.add(point)
        if feature['type']!='Feature' or feature['geometry']['type']!='Point':
            raise ValueError('Invalid control feature.')
        coordinates = feature['geometry']['coordinates']
        vector(coordinates,2 if len(coordinates)==2 else 3)
        east,north,up = vector(info['error'],3)
        observations = info['observations']
        if not isinstance(observations,list):
            raise ValueError('Missing observation list.')
        gaps = []
        for obs in observations:
            photo = obs['shot_id']
            if photo not in marks[point] or (point,photo) in matched:
                wrong.add(point)
                extra += 1
                continue
            u,v,w,h = marks[point][photo]
            x,y = vector(obs['annotated'],2)
            if math.hypot(x*w-u,y*h-v)>PIXEL_TOLERANCE:
                wrong.add(point)
                continue
            matched.add((point,photo))
            a,b = vector(obs['reprojected'],2)
            gap = math.hypot((a-x)*w,(b-y)*h)
            gaps.append((gap,photo))
            errors.append(gap)
            if point==detail_point:
                views.append(dict(photo=photo,width=w,height=h,submitted=[u,v],annotated=[x*w,y*h],
                                  projected=[a*w,b*h],gapPx=gap))
        if len(gaps)!=len(marks[point]):
            wrong.add(point)
        elif gaps:
            gap,photo = max(gaps)
            rows.append(dict(point=point,marks=len(gaps),horizontalM=math.hypot(east,north),
                             upM=up,maxPx=gap,photo=photo))
    wrong.update(set(marks)-reported)
    result = dict(points=len(marks),reported=len(reported),marks=sum(map(len,marks.values())),
                  matched=len(matched),extra=extra)
    if wrong or extra:
        return dict(result,state='mismatch',affected=sorted(wrong))
    # Never publish a partial average for a subset of the submitted controls.
    metrics = dict(horizontalM=rms([r['horizontalM'] for r in rows]),
                   verticalM=rms([r['upM'] for r in rows]),reprojectionPx=rms(errors))
    if not all(map(math.isfinite,metrics.values())):
        raise ValueError('Non-finite control fit.')
    rows.sort(key=lambda row:(-row['maxPx'],row['point']))
    if detail_point is not None:
        # Use the same tie break as max(gaps) for the first photo.
        result['views']=sorted(views,key=lambda v:(v['gapPx'],v['photo']),reverse=True)
    return dict(result,state='matched',metrics=metrics,rows=rows)


def review(run,files,path,open_asset,*,recent=None,poll=False,save_review=None):
    """Keep only private diagnostics and digests. Uploaded control can mix point roles."""
    control = run.get('control') or {}
    if run.get('status')!='Completed' or control.get('source')!='register':
        return None
    if ASSET not in (run.get('assets') or []):
        return dict(state='notReported')
    invalid = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError,
               RecursionError, http.client.HTTPException)
    try:
        marks = submitted(path,files,run)
    except invalid:
        return dict(state='inputUnavailable')
    # Only automatic status polls can reuse this session's read. An explicit
    # refresh or a new map snapshot must notice replacements with the same duration.
    stamp = (run.get('project'),run.get('task'),run.get('processingTime'),control['hash'],
             fingerprint([marks,run['inputs'],run.get('restarts')]))
    if poll and recent is not None and path in recent:
        expires,identity,prior = recent[path]
        if time.monotonic()<expires and stamp==identity and fingerprint(run.get('controlFit'))==prior:
            return run['controlFit']
    try:
        with open_asset(ASSET) as source:
            length = source.headers.get('Content-Length')
            if length is not None and not 0<int(length)<=MAX_BYTES:
                raise ValueError('Unexpected control result length.')
            data = source.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES or (length is not None and int(length)!=len(data)):
            raise ValueError('Incomplete or oversized control result.')
        result = dict(summarize(data,marks),sha256=hashlib.sha256(data).hexdigest())
    except TaskChanged:
        raise
    except invalid:
        result = dict(state='unavailable')
    else:
        if result['state']=='matched' and save_review is not None:
            revision=save_review(data,result,marks)
            if revision:result['inspection']=revision
    if recent is not None:
        # Bound even failed reads so an unavailable 16 MiB output is not
        # downloaded again on every five-second status poll.
        recent[path] = (time.monotonic()+POLL_CACHE_SECONDS,stamp,fingerprint(result))
    return result


def report(run):
    """Private flight record only. Avoid implying that a fitted point is a map check."""
    content = report_content(run)
    return '<section aria-label="Ground control review">'+content+'</section>' if content else ''


def report_content(run):
    if run.get('status')!='Completed':
        return ''
    source = (run.get('control') or {}).get('source')
    if source=='uploaded':
        return '<p>Check the external control file and quality report together. Point roles are unverified.</p>'
    if source!='register':
        return ''
    fit = run.get('controlFit') or {}
    title = ('<h3>Control fit</h3><p>Control points help position the model. '
             'Measure accuracy on the finished map using separate checkpoints.</p>')
    if fit.get('state')=='mismatch':
        affected = ', '.join(escape(p) for p in fit['affected'])
        return title+('<p>Reported control differs from the submission. '
                      f"{fit['matched']:,} of {fit['marks']:,} image marks matched. "
                      f"The report contains {fit['extra']:,} additional or duplicate entries.</p>"+
                      (f'<p>Review {affected} in the original photos and processing log.</p>' if affected else ''))
    if fit.get('state')!='matched':
        return title+'<p>No verified control fit is available for this run.</p>'
    m = fit['metrics']
    def number(n):
        return f'{n:.2g}' if 0<abs(n)<.01 else f'{n:.2f}'
    rows = ''.join(f"<tr><td>{escape(r['point'])}</td><td>{r['marks']:,}</td>"
                   f"<td>{number(r['horizontalM']*1000)}</td><td>{number(r['upM']*1000)}</td>"
                   f"<td>{number(r['maxPx'])}</td><td>{escape(r['photo'])}</td></tr>"
                   for r in fit['rows'])
    return title+(f"<p>{fit['points']:,} controls and {fit['matched']:,} reported image marks matched the submission. "
                  f"Horizontal RMSE {number(m['horizontalM']*1000)} mm. Vertical RMSE {number(m['verticalM']*1000)} mm. "
                  f"Reprojection RMS {number(m['reprojectionPx'])} px.</p>"
                  '<p>The engine reports local horizontal and signed up differences. The largest image gap '
                  'for each control compares the image mark with the projected point. The observation list '
                  'does not identify which marks the solver kept.</p>'
                  '<table><thead><tr><th>Point</th><th>Marks</th><th>Horizontal (mm)</th><th>Up (mm)</th>'
                  f'<th>Largest gap (px)</th><th>Photo</th></tr></thead><tbody>{rows}</tbody></table>'
                  f"<p>Engine control GeoJSON SHA-256 · <code>{escape(fit['sha256'])}</code></p>")
