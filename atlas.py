"""Private, versioned map snapshots and measurements stored separately from flight media."""
from contextlib import contextmanager
from datetime import date
import hashlib
import json
import os
import re
import shutil
import threading
import uuid
import engine_review

import imagery
import measurements
import map_alignment
import raster_bytes
from difference import Difference
import checkerboard
import ring_target
import rasters
import survey
import client_export
import map_report
import quantities
from transfer import save_json, read_json

MAX_BYTES = 64 * 1024**3
FREE_MARGIN = 1024**3
BLOCK = 1024**2


def key():
    return uuid.uuid4().hex


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{32}', value):
        raise ValueError('Invalid item identifier.')
    return value


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stream_copy(source, target, limit, count=None):
    remaining = count
    written = 0
    while remaining is None or remaining:
        block = source.read(min(BLOCK, remaining) if remaining is not None else BLOCK)
        if not block:
            if remaining:
                raise ValueError('Transfer was interrupted. Retry the import.')
            break
        written += len(block)
        if written > limit:
            raise ValueError('Product exceeds the 64 GB limit.')
        target.write(block)
        if remaining is not None:
            remaining -= len(block)
    target.flush()
    os.fsync(target.fileno())
    return written


def acquisition_date(raw):
    if not raw:
        return ''
    try:
        if not re.fullmatch(r'\d{4}-\d\d-\d\d', raw):
            raise ValueError()
        return date.fromisoformat(raw).isoformat()
    except (TypeError, ValueError):
        raise ValueError('Use a calendar date in YYYY-MM-DD format or leave it blank.') from None


def stamp(doc):
    return survey.digest({k:v for k,v in doc.items() if k!='revision'})


def product_label(body):
    return dict(name=survey.clean(body.get('name'), 'map name', 120, True),
                date=acquisition_date(body.get('date')))


def matching_products(doc, body):
    return [survey.lookup(doc['products'], body[k]) if body.get(k) else None
            for k in ('product','surface','baseline')]


class Atlas:
    """One catalog per capture. Only committed files are available to analysis and delivery."""
    def __init__(self, owner):
        from capture_index import CaptureIndex
        self.owner = owner
        self.lock = threading.RLock()
        self.index = CaptureIndex()

    @contextmanager
    def custody(self):
        """Hold every map and capture record still while a capture changes folders."""
        with self.lock, self.owner.lock:
            yield

    def folder(self, cid):
        root=self.owner.capture_path(cid)
        if not (root/'capture.json').is_file():
            raise ValueError('Select an existing capture first.')
        return root / 'atlas'

    def read(self, cid, revision=None):
        path = self.folder(cid) / 'catalog.json'
        if path.exists():
            doc = read_json(path)
            if doc['id'] != cid or doc.get('revision') != stamp(doc):
                raise ValueError('The map catalog has changed on disk. Restore its saved copy before continuing.')
        else:
            doc = dict(id=cid, products=[], measurements=[], checks=[])
            doc['revision'] = stamp(doc)
        if revision is not None and revision != doc['revision']:
            raise ValueError('The map workspace changed. Reopen it before saving this edit.')
        return doc

    def save(self, doc):
        doc['revision'] = stamp(doc)
        save_json(self.folder(doc['id'])/'catalog.json', doc)
        return doc

    def path(self, cid, p, verify=True):
        file = self.folder(cid)/(safe_id(p['id'])+'.tif')
        if (not file.is_file() or file.stat().st_size != p['size']
                or (verify and file_hash(file) != p['sha256'])):
            raise ValueError('The saved map is missing or has changed. Its measurements are unavailable. Restore the exact file or import a new product.')
        return file

    def status(self, cid):
        with self.lock, self.owner.lock:
            doc = self.read(cid)
            capture = self.owner.read(cid)
            book = self.owner.field.read(capture)
            # Hide supplied coordinates in the checkpoint picker. Report residuals only after locking.
            controls = None if not book else dict(
                id=book['id'], frame=book['frame'], crsName=book.get('crsName',''), warnings=book['warnings'],
                frameIssues={},
                points=[dict(id=p['id'], description=p['description'], height=p['z'] is not None)
                        for p in book['points'] if p['role']=='check'],
                references=[dict(id=p['id'], description=p['description'], height=p['z'] is not None)
                            for p in book['points'] if p['role']=='reference'])
            warnings = {}
            for p in doc['products']:
                if controls and p['kind']!='plan' and not p['source'].get('copyOf'):
                    issues = survey.frame_conflicts(p['frame'],book['frame'],p['kind'] in rasters.SURFACES)
                    if issues:
                        controls['frameIssues'][p['id']] = issues
                reasons = engine_review.messages(p['source'].get('engineFindings'))
                camera = p['source'].get('camera')
                if camera == 'autel':
                    reasons.append('Experimental camera weights were submitted. Reported uncertainties cannot verify fix status or map accuracy.')
                elif camera == 'mixed':
                    reasons.append('A camera override matched only part of the image set. Other photos kept their embedded metadata.')
                try:
                    file = self.path(cid,p,False)
                    if file.stat().st_mtime_ns != p['modified']:
                        self.path(cid,p)
                except ValueError as error:
                    reasons.append(str(error))
                if p['source']['type']=='run':
                    run = survey.lookup(capture['runs'],p['source']['run'])
                    if (run.get('restarts') or run.get('upstreamChanged')
                            or run.get('status')!='Completed'
                            or run.get('processingTime')!=p['source']['time']):
                        reasons.append('The upstream task has changed. This snapshot describes the archived bytes only.')
                if reasons:
                    warnings[p['id']] = reasons
            return {**doc, 'register':controls, 'alerts':warnings, 'quantities':quantities.schema()}

    def start_upload(self, body):
        with self.custody():
            return self.begin_locked(body)

    def begin_locked(self, body):
        cid = body['id']
        self.require_project(cid)
        size = body.get('size')
        if type(size) is not int or not 0 < size <= MAX_BYTES:
            raise ValueError('Choose a nonempty GeoTIFF of at most 64 GB.')
        if shutil.disk_usage(self.folder(cid).parent).free < size+FREE_MARGIN:
            raise ValueError('Keep at least 1 GB free after import.')
        if body.get('kind') not in rasters.KINDS:
            raise ValueError('Choose the product type.')
        token = key()
        directory = self.folder(cid)/'incoming'
        directory.mkdir(exist_ok=True, parents=True)
        meta = dict(**product_label(body), kind=body['kind'], frame=body.get('frame',{}), size=size)
        save_json(directory/(token+'.json'),meta)
        (directory/(token+'.part')).touch(exist_ok=False)
        self.owner.track_import(cid,token)
        return dict(upload=token)

    def chunk(self,cid,token,offset,stream,length):
        with self.custody():
            root = self.folder(cid)/'incoming'/safe_id(token)
            meta = json.loads(root.with_suffix('.json').read_text(encoding='utf8'))
            partial = root.with_suffix('.part')
            if not 0 < length <= 8*BLOCK or offset+length > meta['size'] or partial.stat().st_size != offset:
                raise ValueError('Invalid map chunk size or offset. Restart this import.')
            if shutil.disk_usage(root.parent).free < length+FREE_MARGIN:
                raise ValueError('Keep at least 1 GB free during import.')
            with partial.open('ab') as target:
                stream_copy(stream,target,length,length)
            self.owner.track_import(cid,token)
            return dict(received=offset+length)

    def finish(self,body,cancel=False):
        cid = body['id']
        with self.custody():
            root = self.folder(cid)/'incoming'/safe_id(body['upload'])
            meta,partial = root.with_suffix('.json'),root.with_suffix('.part')
            if cancel:
                meta.unlink(missing_ok=True)
                partial.unlink(missing_ok=True)
                self.owner.track_import(cid,body['upload'],done=True)
                return dict(canceled=True)
            info = json.loads(meta.read_text(encoding='utf8'))
            if info['size'] != partial.stat().st_size:
                raise ValueError('The map upload is incomplete.')
            work = root.with_suffix('.reading')
            partial.replace(work)
            meta.unlink()
            try:
                return self.add(cid,work,info,dict(type='file'))
            finally:
                self.owner.track_import(cid,body['upload'],done=True)
                work.unlink(missing_ok=True)

    def require_project(self,cid):
        with self.lock:
            if self.owner.read(cid).get('practice') or any(p['source']['type']=='example' for p in self.read(cid)['products']):
                raise ValueError('Use another capture for project maps. Keep the synthetic practice site separate.')

    def add(self,cid,file,info,source):
        product = rasters.inspect(file,info['kind'],info.get('frame',{}))
        ident = key()
        product.update(**product_label(info), id=ident, created=survey.timestamp(), source=source,
                       size=file.stat().st_size, sha256=file_hash(file), modified=file.stat().st_mtime_ns)
        with self.lock:
            doc = self.read(cid)
            if any((p['source']['type']=='example') != (source['type']=='example') for p in doc['products']):
                raise ValueError('Keep project and synthetic practice products in different captures.')
            target = self.folder(cid)/(ident+'.tif')
            target.parent.mkdir(parents=True,exist_ok=True)
            file.replace(target)
            try:
                doc['products'].append(product)
                self.save(doc)
            except Exception:
                target.unlink(missing_ok=True)
                raise
        return product

    def from_run(self,body):
        cid,rid,asset = body['id'],body.get('run'),body.get('asset')
        self.require_project(cid)
        if asset not in rasters.ASSETS:
            raise ValueError('Choose a finished orthomosaic, DSM or DTM.')
        info = dict(**product_label(body),kind=rasters.ASSETS[asset],frame=body.get('frame',{}))
        def run_info():
            run = survey.lookup(self.owner.refresh(cid,delivery_run=rid)['runs'],rid)
            if run['status']!='Completed' or asset not in run.get('assets',[]):
                raise ValueError('This output is unavailable or still processing.')
            return dict(type='run', run=rid, asset=asset, time=run.get('processingTime'),
                        restarts=len(run.get('restarts',[])), changed=bool(run.get('upstreamChanged')),
                        control=run.get('control',{}).get('source','unknown'),
                        camera=imagery.position_source(run),
                        engineFindings=engine_review.codes((run.get('engineReview') or {}).get('codes')),
                        engineImage=run.get('engineImage')),engine_review.output_revision(run)
        with self.owner.delivery():
            source,revision = run_info()
            directory = self.folder(cid)/'incoming'
            directory.mkdir(parents=True,exist_ok=True)
            temp = directory/(key()+'.part')
            try:
                with self.owner.asset_response(cid,rid,asset) as response, temp.open('xb') as target:
                    header = response.headers.get('Content-Length')
                    size = int(header) if header else None
                    limit = min(MAX_BYTES,shutil.disk_usage(directory).free-FREE_MARGIN)
                    if size is not None and not 0<size<=limit:
                        raise ValueError('Insufficient disk space or unsupported product size.')
                    stream_copy(response,target,limit,size)
                if (source,revision) != run_info():
                    raise ValueError('The engine task changed during download. Try again after it finishes.')
                return self.add(cid,temp,info,source)
            finally:
                temp.unlink(missing_ok=True)

    def evidence(self,doc,product,surface,book,capture):
        if not book:
            raise ValueError('Import a survey register with withheld checkpoints first.')
        warnings = []
        for layer in (product,surface):
            if layer:
                warnings.extend(self.owner.field.history(capture,book,layer))
        if any(obs['product']['sha256']==product['sha256'] for obs in doc['checks']):
            warnings.append('These map bytes were previously assessed. Repeated observations are exploratory.')
        if any(obs['register']==book['id'] for obs in doc['checks']):
            warnings.append('These checkpoints were previously opened. Check for reuse in fitting or tuning.')
        if any(obs['product']['sha256']==product['sha256'] for obs in doc.get('references',[])):
            warnings.append('Reference differences were explored on this map. Confirm checks were kept independent of any adjustments.')
        return warnings

    def record(self, action, body):
        cid = body['id']
        if not body.get('revision'):
            raise ValueError('Refresh the map workspace before making changes.')
        with self.lock:
            doc = self.read(cid,body['revision'])
            if action in ('archive','restore'):
                obs = survey.lookup(doc['measurements'],body.get('observation'))
                if action=='restore':
                    if not obs.get('archived'):
                        raise ValueError('This observation is already active.')
                    if obs.get('stableId') and survey.lookup(doc['measurements'],obs['stableId']).get('archived'):
                        raise ValueError('Restore the linked unchanged-ground check first.')
                    for role in ('product','surface','baseline'):
                        if ref:=obs.get(role):
                            layer=survey.lookup(doc['products'],ref['id'])
                            if measurements.identity(layer)!=ref:
                                raise ValueError('The map identity changed. Recheck the observation.')
                            self.path(cid,layer)
                    obs.setdefault('archiveHistory',[]).append(dict(archived=obs.pop('archived'),restored=survey.timestamp()))
                    return self.save(doc)
                if any(r.get('stableId')==obs['id'] and not r.get('archived') for r in doc['measurements']):
                    raise ValueError('Archive linked change estimates first.')
                if obs.get('archived'):
                    raise ValueError('This observation is already archived.')
                obs['archived'] = survey.timestamp()
                return self.save(doc)
            if action=='alignment':
                request_id = safe_id(body['requestId']) if 'requestId' in body else None
                if request_id and any(r.get('requestId') == request_id for r in doc.get('alignments',[])):
                    raise ValueError('This comparison was already saved. Reopen the private record.')
                a,b=(survey.lookup(doc['products'],body.get(k)) for k in ('product','comparison'))
                obs=map_alignment.compare(body,a,b,lambda p:self.path(cid,p,False))
                # Reads used verified blocks. Also reject a replaced or truncated
                # file even if the changed bytes were outside the selected cells.
                for layer in (a,b):
                    self.path(cid,layer)
                if request_id:
                    obs['requestId'] = request_id
                doc.setdefault('alignments',[]).append(obs)
                self.save(doc)
                return dict(observation=obs,revision=doc['revision'])
            product,surface,baseline = matching_products(doc,body)
            if not product:
                raise ValueError('Open a map first.')
            files = {p['id']:self.path(cid,p) for p in (product,surface,baseline) if p}
            def file(p):
                return files[p['id']]
            if action=='measure':
                origin=None
                if body.get('shapeSource'):
                    origin,original=measurements.shape_origin(doc,product,body)
                    if original['id'] not in files:
                        self.path(cid,original)
                obs = measurements.evaluate(body,product,surface,baseline,file,doc['measurements'],origin)
                doc['measurements'].append(obs)
            elif action=='check':
                with self.owner.lock:
                    capture = self.owner.read(cid)
                    book = self.owner.field.read(capture)
                    warnings = self.evidence(doc,product,surface,book,capture)
                    obs = measurements.check_observations(body,product,surface,book,file,warnings)
                    doc['checks'].append(obs)
            elif action=='references':
                with self.owner.lock:
                    book = self.owner.field.read(self.owner.read(cid))
                    obs = measurements.reference_observations(body,product,surface,book,file)
                    doc.setdefault('references',[]).append(obs)
            else:
                raise ValueError('Unknown map edit.')
            self.save(doc)
            return dict(observation=obs,revision=doc['revision'])

    def handoff(self,cid,delivery):
        result = self.folder(cid)/'handoffs'/(safe_id(delivery)+'.zip')
        if not result.is_file():
            raise ValueError('Client handoff unavailable in this capture.')
        return result

    def command(self, action, body):
        if action in ('related','copy'):
            from repeat_maps import candidates,copy_maps
            return (candidates if action=='related' else copy_maps)(self,body)
        if action in ('contents','report'):
            with self.lock, self.owner.lock:
                packet,main=(client_export.reviewed if action=='report' else client_export.assemble)(self,body)
            if action=='report':
                return map_report.render(packet,self.path(body['id'],main,False),
                                         client_export.differences(self,body))
            return {k:packet[k] for k in ('files','review','warnings','training')}
        if action=='client':
            return client_export.build(self,body)
        if action=='viewer':
            return client_export.viewer(self,body)
        if action=='example':
            import training
            return training.make(self)
        if action=='read':
            return self.status(body['id'])
        if action in ('residuals','reference-residuals'):
            from residuals import diagram
            with self.lock:
                doc=self.read(body['id'],body.get('revision'))
                check=(survey.lookup(doc['checks'],body.get('checks')) if action=='residuals'
                       else survey.lookup(doc.get('references',[]),body.get('reference')))
                if check['product']['id']!=body.get('product'):
                    raise ValueError('Open this record on its original product.')
            return diagram(check)
        if action=='begin':
            return self.start_upload(body)
        if action in ('finish','cancel'):
            return self.finish(body,action=='cancel')
        if action=='cache':
            return self.from_run(body)
        if action=='refine':
            cid=body['id']
            with self.lock:
                doc=self.read(cid,body.get('revision'))
                p=survey.lookup(doc['products'],body.get('product'))
                path=self.path(cid,p)
            return checkerboard.orthomosaic(p,path,body.get('pixel'),ring_target.selected(body))
        if action=='difference':
            cid=body['id']
            with self.lock:
                doc=self.read(cid,body.get('revision'))
                row=survey.lookup(doc['measurements'],body.get('observation'))
                p=survey.lookup(doc['products'],body.get('product'))
                if row['product']!=measurements.identity(p):
                    raise ValueError('Open this observation on its original map.')
                self.path(cid,p)
                surface=Difference(self,cid,doc,row,verify=True)
            return surface.overlay()
        if action=='probe':
            cid = body['id']
            with self.lock:
                doc = self.read(cid)
                p,surface,_ = matching_products(doc,body)
                if not p or not surface or len(body.get('pixels',[]))!=1:
                    raise ValueError('Pick one location and a matching surface.')
                rasters.check_grid(p,surface)
                path = self.path(cid,surface,False)
                if path.stat().st_mtime_ns != surface['modified']:
                    self.path(cid,surface)
            with rasters.open_grid(path) as ds:
                coords = measurements.grid_input(p,body['pixels'])
                return dict(height=rasters.samples(ds,surface,coords)[0])
        if action in ('preview','relief'):
            cid = body['id']
            with self.lock:
                doc = self.read(cid)
                p = survey.lookup(doc['products'],body.get('product'))
                if 'sha256' in body and body['sha256'] != p['sha256']:
                    raise ValueError('The source map changed. Reopen the workspace to review the current layers.')
                path = self.path(cid,p,False)
                if path.stat().st_mtime_ns != p['modified']:
                    self.path(cid,p)
            return rasters.relief(path,p,body) if action=='relief' else rasters.preview(path,p,body)
        if action=='verify':
            doc = self.read(body['id'])
            p = survey.lookup(doc['products'],body.get('product'))
            raster_bytes.index(self.path(body['id'],p,False),p,refresh=True)
            return dict(sha256=p['sha256'],size=p['size'])
        return self.record(action,body)
