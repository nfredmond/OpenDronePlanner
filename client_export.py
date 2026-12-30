"""Allowlisted, product-specific handoffs. The operator's capture and field book stay private."""
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import uuid
import zipfile

import imagery
from app_version import VERSION
import map_report
import client_viewer
import map_vectors
from difference import Difference
import measurements
import quantities
import survey

PUBLIC_RESULTS = (
    'easting','northing','elevationM','lengthM','azimuthDeg','riseM','slopePct','sampleCount',
    'validSamples','tapeM','scaleDifferenceM','scaleDifferencePct','areaM2','perimeterM','validCells',
    'totalCells','sampledAreaM2','coveragePct','missingCells','minM','maxM','meanM','deltaMeanM','deltaRmsM',
    'aboveM3','belowM3','netM3','ignoredCells','thresholdM','biasM','sensitivityM3','densityKgM3',
    'aboveMassTonnes','usdPerM3','aboveValueUSD')
PUBLIC_CHECKS = ('id','refE','refN','refZ','horizontal','vertical','observedE','observedN','observedZM',
                 'dx','dy','horizontalError','dz','omitted','noHeight','pickMethod','shiftPx')


def allowed(obj,keys):
    return {k:obj[k] for k in keys if k in obj}


def text(value,title):
    if not isinstance(value,str) or len(value)>4000:
        raise ValueError(f'Enter up to 4,000 characters for {title}.')
    return '\n'.join(survey.clean(line,title,4000) for line in value.splitlines()).strip()


def public_product(p):
    source=p['source']
    result=allowed(p,('name','date','kind','sha256','frame','crsName','width','height','resolution',
                      'left','top','dx','dy','stretch','bands','dtype','scale','offset','bounds'))
    result['origin']={'file':'External GeoTIFF','run':'Cached WebODM output',
                      'example':'Synthetic training example'}[source['type']]
    control=source.get('control')
    result['control']=control if control in ('none','register','uploaded') else 'unknown'
    result['cameraInput']=imagery.CAMERA_SOURCES.get(source.get('camera'),'Unknown')
    if source.get('copyOf') and source['type']!='example':
        result['origin']='Local comparison copy'
    return result


def public_observation(row,number):
    item=allowed(row,('title','description','kind','severity','created','coordinates',
                      'material','base','stableRmsM','stableMeanM'))
    for role in ('product','surface','baseline'):
        if row.get(role):
            item[role]=allowed(row[role],('name','date','sha256','kind','frame'))
    item['number']=number
    if row.get('shapeOrigin'):
        item['shapeMethod']=row['shapeOrigin']['method']
    item['result']=allowed(row['result'],(*PUBLIC_RESULTS,'profile'))
    return item


def assemble(atlas,body,verify=False):
    cid=body['id']
    doc=atlas.status(cid)
    if doc['revision']!=body.get('revision'):
        raise ValueError('The map workspace changed. Review it before export.')
    main=survey.lookup(doc['products'],body.get('product'))
    if main['kind']=='plan':
        raise ValueError('Select a mapped product for the report.')
    ids=body.get('measurements',[])
    if not isinstance(ids,list) or len(ids)>500 or len(ids)!=len(set(ids)):
        raise ValueError('Use up to 500 distinct observations per report.')
    measurements_selected=[]
    layers={main['id']:main}
    def include(item):
        if item.get('product')!=measurements.identity(main):
            raise ValueError('Selected evidence belongs to another product.')
        for role in ('surface','baseline'):
            if item.get(role):
                layer=survey.lookup(doc['products'],item[role]['id'])
                if measurements.identity(layer)!=item[role]:
                    raise ValueError('Source identity mismatch. Recheck this observation.')
                layers[layer['id']]=layer
    for index,ident in enumerate(ids,1):
        row=survey.lookup(doc['measurements'],ident)
        if row.get('kind') in ('alignment','reference'):
            raise ValueError('Private comparisons cannot enter client measurements.')
        if row.get('archived'):
            raise ValueError('An archived measurement is unavailable for delivery.')
        if row.get('stableId') and row['stableId'] not in ids:
            raise ValueError('Include the supporting unchanged-ground check with this change estimate.')
        include(row)
        public=public_observation(row,index)
        if body.get('includeUS') is True:
            metrics=public['result']
            if public.get('base',{}).get('method')=='constant':
                metrics=metrics|dict(baseM=public['base']['zM'])
            public['us']=quantities.equivalents(metrics)
        if row.get('stableId'):
            public['stableNumber']=ids.index(row['stableId'])+1
        measurements_selected.append(public)
    warnings=[]
    check=None
    check_id=body.get('checks')
    if check_id:
        record=survey.lookup(doc['checks'],check_id)
        if record.get('kind')=='reference':
            raise ValueError('Private reference comparisons cannot enter client checkpoint reports.')
        if record.get('kind')=='alignment':
            raise ValueError('Private alignment comparisons cannot enter client checkpoint reports.')
        include(record)
        capture=atlas.owner.read(cid)
        book=atlas.owner.field.read(capture)
        if not book or record['register']!=book['id']:
            raise ValueError('The survey register changed. Review the checks against the current field record.')
        for p in (main,layers[record['surface']['id']] if record['surface'] else None):
            if p:
                warnings.extend(atlas.owner.field.history(capture,book,p))
        warnings.extend(record['warnings'])
        check=allowed(record,('created','reference','reviewer','stats','scope','limits'))
        check['rows']=[allowed(r,PUBLIC_CHECKS) for r in record['rows']]
        for row,source in zip(check['rows'],record['rows']):
            for component,values in check.get('limits',{}).items():
                row[component+'LimitM']=values['maxM']
                row[component+'Review']=source[component+'Review']
        if record['surface']:
            check['surfaceHash']=record['surface']['sha256']
    brief=body.get('brief',{})
    summary=dict(title=survey.clean(brief.get('title'),'report title',150,True),
                 author=survey.clean(brief.get('author'),'author',120),
                 client=survey.clean(brief.get('client'),'client',120),
                 findings=text(brief.get('findings',''),'findings'),
                 limitations=text(brief.get('limitations',''),'limitations'))
    if not summary['limitations']:
        raise ValueError('Explain how the client may use these results and what remains unverified.')
    if any(row['result'].get('missingCells',0) for row in measurements_selected):
        warnings.append('Some outlines have missing elevation cells. Totals describe the sampled area only.')
    viewer = None
    if body.get('includeViewer') is True:
        viewer = {'version':1}
        if body.get('comparison'):
            prior=survey.lookup(doc['products'],body['comparison'])
            client_viewer.comparison_window(main,prior)
            if (prior['source']['type']=='example') != (main['source']['type']=='example'):
                raise ValueError('Keep practice imagery separate from project maps.')
            if body.get('comparisonReviewed') is not True:
                raise ValueError('Review the earlier image and its site details before sharing it.')
            layers[prior['id']]=prior
            viewer['comparison']=public_product(prior)
            warnings.append('The interactive viewer includes an earlier image for visual comparison. Verify alignment before interpreting changes.')
    elif body.get('comparison'):
        raise ValueError('Select the interactive map to include an earlier view.')
    training=any(p['source']['type']=='example' for p in layers.values())
    if training:
        if any(p['source']['type']!='example' for p in layers.values()):
            raise ValueError('Keep practice data and project layers in separate deliveries.')
        warnings=[w for w in warnings if w not in ('Training data only. No verified reference accuracy.',
                  'Training or public example. No verified field accuracy.','External processing history is unverified.')]
        warnings.append('Synthetic practice data. Do not use these values for field work.')
    for layer in layers.values():
        if layer['source'].get('copyOf'):
            warnings.append('A comparison layer was copied from another capture. Verify alignment and the dates before interpreting differences.')
        warnings.extend(doc['alerts'].get(layer['id'],[]))
        if verify:
            atlas.path(cid,layer)
    files=['report.html','map-record.json']
    if measurements_selected:
        files+=['measurements.csv','observations.gpkg']
    if any('profile' in row['result'] for row in measurements_selected):
        files.append('profiles.csv')
    if check:
        files.append('checkpoints.csv')
    if viewer:
        files.append(client_viewer.FILENAME)
    if body.get('includeDifferences') is True:
        for row in measurements_selected:
            if row['kind'] in ('volume','change'):
                row['differenceFile']=f"difference-{row['number']:03d}.tif"
                files.append(row['differenceFile'])
    if body.get('includeMap') is True:
        files.append('source-map.tif')
        if verify and body.get('metadataReviewed') is not True:
            raise ValueError('Confirm review of the original GeoTIFF and its embedded metadata before sharing it.')
    files.append('SHA256SUMS.txt')
    packet=dict(format='OpenDronePlanner map report 1',appVersion=VERSION,brief=summary,product=public_product(main),
                layers=[public_product(p) for p in layers.values()],measurements=measurements_selected,
                checks=check,warnings=list(dict.fromkeys(warnings)),training=training,files=files)
    if viewer:
        packet['viewer']=viewer
    if body.get('includeUS') is True:
        packet['usUnits']=quantities.NOTE
    packet['review']=survey.digest(packet)
    packet['prepared']=survey.timestamp()
    return packet,main


def csv_bytes(columns,records):
    def safe(value):
        # Preserve negative numbers and guard text cells against spreadsheet formulas.
        return "'"+value if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')) else value
    buffer=io.StringIO(newline='')
    writer=csv.writer(buffer)
    writer.writerow(columns)
    for record in records:
        writer.writerow([safe(record.get(k)) for k in columns])
    return buffer.getvalue().encode('utf-8-sig')


def differences(atlas,body):
    """Resolve only the selected observations, in report order, after source verification."""
    with atlas.lock:
        doc=atlas.read(body['id'],body['revision'])
        result={}
        for i,rid in enumerate(body.get('measurements',[]),1):
            row=survey.lookup(doc['measurements'],rid)
            if row['kind'] in ('volume','change'):
                result[i]=Difference(atlas,body['id'],doc,row,verify=False)
        return result


def comparison_path(atlas,body,packet):
    if not (prior:=packet.get('viewer',{}).get('comparison')):
        return None
    doc=atlas.read(body['id'],body['revision'])
    item=survey.lookup(doc['products'],body.get('comparison'))
    if public_product(item)!=prior:
        raise ValueError('The comparison map changed. Review the handoff again.')
    return atlas.path(body['id'],item)


def reviewed(atlas,body):
    """Called under the workspace and capture locks for every client-facing output."""
    packet,main=assemble(atlas,body,verify=True)
    if packet['review']!=body.get('review'):
        raise ValueError('The export contents changed. Review the report again before saving.')
    return packet,main


def viewer(atlas,body):
    with atlas.lock,atlas.owner.lock:
        packet,main=reviewed(atlas,body)
        prior=comparison_path(atlas,body,packet)
    return client_viewer.render(packet,atlas.path(body['id'],main,False),prior,differences(atlas,body))


def records(packet,source,staging,grids,prior=None):
    rows=packet['measurements']
    yield 'report.html',map_report.render(packet,source,grids)
    yield 'map-record.json',json.dumps(packet,indent=2,allow_nan=False).encode('utf8')
    if rows:
        columns=['number','title','description','kind','severity','material','shapeMethod','baseMethod','baseM',
                 'stableNumber','epsg','gridUnit',*PUBLIC_RESULTS,'mapSHA256','surfaceSHA256','baselineSHA256']
        if 'usUnits' in packet:
            columns.extend(quantities.FIELDS)
        grid=packet['product']['frame']
        yield 'measurements.csv',csv_bytes(columns,(
            {**row,**row['result'],**row.get('us',{}),'baseMethod':row.get('base',{}).get('method'),'baseM':row.get('base',{}).get('zM'),
             'epsg':grid['epsg'],'gridUnit':grid['unit'],'mapSHA256':row['product']['sha256'],
             'surfaceSHA256':row.get('surface',{}).get('sha256'),'baselineSHA256':row.get('baseline',{}).get('sha256')}
            for row in rows))
        yield 'observations.gpkg',map_vectors.package(staging/'observations.gpkg',grid['epsg'],rows)
    if 'profiles.csv' in packet['files']:
        yield 'profiles.csv',csv_bytes(['number','distanceM','elevationM'],(
            dict(number=row['number'],distanceM=d,elevationM=z)
            for row in rows for d,z in row['result'].get('profile',[])))
    if check:=packet['checks']:
        frame=check['reference']
        yield 'checkpoints.csv',csv_bytes(
            ['epsg','gridUnit','referenceZUnit',*PUBLIC_CHECKS,
             *(axis+field for axis in check.get('limits',{}) for field in ('LimitM','Review'))],
            (dict(**row,epsg=frame['epsg'],gridUnit=frame['unit'],referenceZUnit=frame['zUnit']) for row in check['rows']))
    if 'viewer' in packet:
        yield client_viewer.FILENAME,client_viewer.render(packet,source,prior,grids)


def build(atlas,body):
    if not atlas.owner.delivery_lock.acquire(False):
        raise ValueError('Another delivery or map download is active.')
    try:
        with atlas.lock, atlas.owner.lock:
            packet,main=reviewed(atlas,body)
        cid=body['id']
        path=atlas.path(cid,main,False)
        grids=differences(atlas,body)
        folder=atlas.folder(cid)/'handoffs'
        folder.mkdir(exist_ok=True,parents=True)
        delivery=uuid.uuid4().hex
        target=folder/(delivery+'.zip')
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staging=Path(tmp)
            required=main['size'] if 'source-map.tif' in packet['files'] else 0
            for row in packet['measurements']:
                if row.get('differenceFile'):
                    diff=grids[row['number']]
                    required+=diff.width*diff.height*8
            if shutil.disk_usage(folder).free<required+1024**3:
                raise ValueError('Keep at least 1 GB free after building a handoff.')
            archive=staging/'client.zip'
            checksum={}
            with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as z:
                for name,data in records(packet,path,staging,grids,comparison_path(atlas,body,packet)):
                    checksum[name]=hashlib.sha256(data).hexdigest()
                    z.writestr(name,data)
                for row in packet['measurements']:
                    if name:=row.get('differenceFile'):
                        output=staging/name
                        grids[row['number']].write(output)
                        with output.open('rb') as stream:
                            checksum[name]=hashlib.file_digest(stream,'sha256').hexdigest()
                        z.write(output,name,compress_type=zipfile.ZIP_STORED)
                        output.unlink()
                if 'source-map.tif' in packet['files']:
                    digest=hashlib.sha256()
                    with z.open(zipfile.ZipInfo('source-map.tif'),'w',force_zip64=True) as out, path.open('rb') as src:
                        while block:=src.read(1024**2):
                            out.write(block)
                            digest.update(block)
                    if digest.hexdigest()!=main['sha256']:
                        raise ValueError('Source changed during export. Review the map copy before continuing.')
                    checksum['source-map.tif']=digest.hexdigest()
                z.writestr('SHA256SUMS.txt',''.join(f'{v}  {k}\n' for k,v in checksum.items()))
                if z.namelist()!=packet['files']:
                    raise ValueError('Delivery differs from the reviewed contents.')
            archive.replace(target)
        return dict(id=delivery,files=packet['files'],size=target.stat().st_size)
    finally:
        atlas.owner.delivery_lock.release()
