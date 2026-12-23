"""Local repeat surveys. Make independent, verified copies without sharing field records."""
import os
import shutil
from pathlib import Path
import tempfile
import engine_review

from atlas import FREE_MARGIN, MAX_BYTES, file_hash, key, stream_copy
import rasters
import survey


def client(c):
    return c.get('client','').strip()


def candidates(atlas,body):
    """List only intersecting products. Return no mark, mission or client notes."""
    cid=body['id']
    if not body.get('revision'):
        raise ValueError('Reopen the active map to see saved layers.')
    with atlas.lock, atlas.owner.lock:
        doc=atlas.read(cid,body['revision'])
        current=survey.lookup(doc['products'],body.get('product'))
        dest=atlas.owner.read(cid)
        existing={p['sha256'] for p in doc['products']}
        result=[]
        hidden=0
        index=atlas.index.library(atlas)
        hidden+=index['unavailable']
        for entry in index['entries']:
            if entry['id']==cid or entry['mapCount']==0:
                continue
            try:
                # Only the original records, including both full client names, authorize a copy.
                other=atlas.owner.read(entry['id'])
                catalog=atlas.read(entry['id'])
            except (OSError,ValueError,KeyError):
                hidden+=1
                continue
            for p in catalog['products']:
                if p['source'].get('copyOf') or p['sha256'] in existing:
                    continue
                if (p['source']['type']=='example')!=(current['source']['type']=='example'):
                    continue
                try:
                    rasters.check_grid(current,p)
                except ValueError:
                    continue
                try:
                    atlas.path(other['id'],p,verify=False)
                except ValueError:
                    hidden+=1
                    continue
                match=client(dest).casefold()==client(other).casefold()
                row=dict(capture=other['id'],name=other['name'],client=client(other),sameClient=match,
                         product={k:p[k] for k in ('id','kind','name','sha256','size','date','resolution','frame')})
                row['review']=survey.digest([row,cid,current['id'],doc['revision'],catalog['revision'],
                                             client(dest),dest['name']])
                result.append(row)
        result.sort(key=lambda row:row['product']['date'],reverse=True)
        return dict(maps=result,hidden=hidden,client=client(dest),name=dest['name'])


def selection(atlas,body):
    requested=body.get('layers')
    if not isinstance(requested,list) or not 1<=len(requested)<=16:
        raise ValueError('Choose one to sixteen maps for a single copy.')
    chosen=[]
    seen=set()
    source_id=None
    available={v['review']:v for v in candidates(atlas,body)['maps']}
    for item in requested:
        row=available.get(item.get('review')) if isinstance(item,dict) and isinstance(item.get('review'),str) else None
        if not row:
            raise ValueError('The source or destination changed. Review saved layers again.')
        if not row['sameClient'] and body.get('otherClient') is not True:
            raise ValueError('Review both client names before copying a map between captures.')
        if source_id and row['capture']!=source_id:
            raise ValueError('Copy from one capture at a time.')
        source_id=row['capture']
        pid=row['product']['id']
        p=survey.lookup(atlas.read(source_id)['products'],pid)
        if p['sha256'] in seen:
            raise ValueError('The selection contains the same map bytes twice.')
        seen.add(p['sha256'])
        name=survey.clean(item.get('name'),'a layer name',120,True)
        chosen.append((source_id,p,name))
    return chosen


def copy_maps(atlas,body):
    """Check each original against its stored digest before adding the whole selection."""
    if not atlas.owner.delivery_lock.acquire(False):
        raise ValueError('Another map copy, download or delivery is active.')
    try:
        cid=body['id']
        with atlas.lock, atlas.owner.lock:
            selected=selection(atlas,body)
        folder=atlas.folder(cid)
        size=sum(p['size'] for _,p,_ in selected)
        if size>shutil.disk_usage(folder).free-FREE_MARGIN:
            raise ValueError('Keep at least 1 GB free after copying these layers.')
        output=[]
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            for source_id,p,name in selected:
                ident=key()
                temp=Path(tmp)/(ident+'.tif')
                original=atlas.path(source_id,p,verify=False)
                with original.open('rb') as src,temp.open('xb') as dest:
                    stream_copy(src,dest,MAX_BYTES,p['size'])
                    if src.read(1):
                        raise ValueError('Source size changed during copying.')
                if file_hash(temp)!=p['sha256']:
                    raise ValueError('Map bytes differ from the original snapshot. No products were added.')
                inspected=rasters.inspect(temp,p['kind'],p['frame'])
                for field in ('frame','width','height','dx','dy','left','top','bands'):
                    if inspected[field]!=p[field]:
                        raise ValueError('The grid or reference changed. Review this map in its original capture.')
                origin=dict(type='example' if p['source']['type']=='example' else 'file',
                            copyOf=dict(capture=source_id,product=p['id'],origin=p['source']['type']),
                            camera=p['source'].get('camera','unknown'),
                            engineFindings=engine_review.codes(p['source'].get('engineFindings')),
                            control=p['source'].get('control','unknown'))
                output.append(dict(**inspected,id=ident,created=survey.timestamp(),name=name,date=p['date'],
                                   source=origin,size=p['size'],sha256=p['sha256'],modified=temp.stat().st_mtime_ns))
            with atlas.lock, atlas.owner.lock:
                if selected!=selection(atlas,body):
                    raise ValueError('The saved selection changed during copying.')
                doc=atlas.read(cid,body['revision'])
                committed=[]
                try:
                    for p in output:
                        name=p['id']+'.tif'
                        target=folder/name
                        os.replace(Path(tmp)/name,target)
                        committed.append(target)
                    doc['products'].extend(output)
                    atlas.save(doc)
                except Exception:
                    for path in committed:path.unlink(missing_ok=True)
                    raise
        return dict(products=output,revision=doc['revision'])
    finally:
        atlas.owner.delivery_lock.release()
