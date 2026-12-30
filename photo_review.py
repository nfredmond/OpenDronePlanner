"""Review originals in place and explicitly withhold individual photos from future runs."""
import hashlib
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

import survey
import photo_bytes


def texture(im):
    """Describe five native-resolution patches, without grading the camera or the scene."""
    size=min(256,im.width//4,im.height//4)
    if size<8 or im.mode not in ('RGB','L','RGBA'):
        return {}
    patches=[]
    for u,v in ((.5,.5),(.25,.25),(.75,.25),(.25,.75),(.75,.75)):
        x,y=int(im.width*u)-size//2,int(im.height*v)-size//2
        patches.append(np.asarray(im.crop((x,y,x+size,y+size)).convert('L'),dtype='int16'))
    a=np.stack(patches)
    edge=(np.abs(np.diff(a,axis=1)).mean()+np.abs(np.diff(a,axis=2)).mean())/2
    return dict(detail=round(float(edge),3),darkPct=round(float((a<=5).mean()*100),2),
                lightPct=round(float((a>=250).mean()*100),2),patchSize=size)


def decode(path,record):
    """Hash the stored bytes, then ask the local decoder to read every pixel."""
    try:
        if path.suffix.lower() not in ('.jpg','.jpeg','.png','.tiff','.tif'):
            with path.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=record['sha256']:
                    return dict(state='changed')
            return dict(state='unsupported')
        with photo_bytes.verified(path,record) as stream:
            with Image.open(stream) as im:
                # Autel MPO JPEGs can also carry a smaller preview. Inspect the
                # full-resolution primary frame used in marking and reconstruction.
                if im.width*im.height>100_000_000 or (im.format!='MPO' and getattr(im,'n_frames',1)!=1):
                    return dict(state='unsupported')
                im.load()
                return dict(state='decoded',frames=getattr(im,'n_frames',1),**texture(im))
    except FileNotFoundError:
        return dict(state='missing')
    except photo_bytes.ChangedPhoto:
        return dict(state='changed')
    except photo_bytes.TemporaryPhotoError:
        # A temporary storage failure says nothing about the original.
        raise
    except Image.DecompressionBombError:
        return dict(state='unsupported')
    except (OSError,ValueError,SyntaxError,OverflowError):
        return dict(state='unreadable')


def scan(owner,body):
    """One file per request so closing the gallery stops after the current photo."""
    if not owner.scan_lock.acquire(False):
        raise ValueError('A photo check is already running. Wait for it to finish.')
    try:
        with owner.lock:
            c,f=original(owner,body['id'],body.get('name'))
            if f['sha256']!=body.get('sha256'):
                raise ValueError('Refresh the photo list before checking this file.')
            path=owner.capture_path(c['id'])/'media'/f['name']
        result=dict(**decode(path,f),checked=survey.timestamp(),sha256=f['sha256'])
        with owner.lock:
            latest,entry=original(owner,c['id'],f['name'])
            if entry['sha256']!=f['sha256']:
                raise ValueError('The original record changed during inspection.')
            entry['inspection']=result
            owner.write(latest)
        return result
    finally:
        owner.scan_lock.release()


def submission_warnings(media,body):
    warnings=[]
    for f in media:
        if f['kind']!='photo':
            continue
        check=f.get('inspection',{})
        state=check.get('state')
        if state in ('changed','missing'):
            raise ValueError('Restore the exact original and recheck it, or exclude this photo: '+f['name'])
        if state=='unreadable' or (f.get('checkEnding') and state!='decoded'):
            warnings.append(dict(name=f['name'],sha256=f['sha256'],reason=state or 'jpeg-ending'))
    if warnings and body.get('acceptReadWarnings') is not True:
        raise ValueError('Some selected photos may be incomplete. Inspect them in Media before processing.')
    return warnings


def guard_tiff(path):
    """Camera TIFFs are supported. Grid products belong in the map workspace."""
    import rasterio
    from rasters import open_grid
    try:
        with open_grid(path) as ds:
            # GPS in EXIF is normal for a camera. An actual grid mapping is different.
            mapped = bool(ds.crs or ds.gcps[0] or ds.rpcs or not ds.transform.is_identity)
    except (rasterio.errors.RasterioError, ValueError):
        raise ValueError('Unreadable TIFF. Use an original camera image, or open a finished GeoTIFF in Analyze.') from None
    if mapped:
        raise ValueError('This TIFF has a map grid. Add it in Analyze. Camera photos stay in Media.')


def original(owner,cid,name):
    c=owner.read(cid)
    f=survey.lookup(c['files'],name,'name')
    if f['kind']!='photo':
        raise ValueError('Select an original photograph.')
    return c,f


def change(owner,body):
    """A new decision affects the next submission only. The source bytes never change."""
    with owner.lock:
        c,f=original(owner,body['id'],body.get('name'))
        if f['sha256']!=body.get('sha256') or c.get('reviewRevision')!=body.get('reviewRevision'):
            raise ValueError('Photo selection changed. Refresh the capture before reviewing more photos.')
        choices={item['name']:item for item in c.get('excludedPhotos',[])}
        if body.get('action')=='include':
            choices.pop(f['name'],None)
        elif body.get('action')=='exclude':
            reason=survey.clean(body.get('reason'),'an exclusion reason',180,True)
            book=owner.field.read(c)
            if book and any(m['photo']==f['name'] and not m['excluded'] for m in book['marks']):
                raise ValueError('This photo has a control mark. Review that mark in Ground control before excluding the photo.')
            choices[f['name']]=dict(name=f['name'],sha256=f['sha256'],reason=reason,reviewed=survey.timestamp())
        else:
            raise ValueError('Choose include or exclude.')
        c['excludedPhotos']=list(choices.values())
        c['reviewRevision']=survey.digest(c['excludedPhotos'])
        owner.write(c)
        return c


def omissions(c,body,paired):
    decisions=c.get('excludedPhotos',[])
    if c.get('reviewRevision')!=body.get('reviewRevision') or (
            decisions and c.get('reviewRevision')!=survey.digest(decisions)):
        raise ValueError('Photo selection changed. Refresh the capture before reconstructing.')
    omitted={d['name']:d for d in decisions}
    for d in decisions:
        f=survey.lookup(c['files'],d['name'],'name')
        if f['kind']!='photo' or d['sha256']!=f['sha256']:
            raise ValueError('An excluded photo no longer matches its original record.')
    if body.get('pairedRaw')=='jpeg':
        for f in c['files']:
            if f['name'] in paired and f['name'] not in omitted:
                omitted[f['name']]=dict(name=f['name'],sha256=f['sha256'],reason='Matched RAW omitted by JPEG selection')
    return omitted


def check_sidecar(path,omitted):
    """Stop when an uploaded ground-control record references an omitted image."""
    if not omitted or not path.is_file():
        return
    names={name.casefold() for name in omitted}
    with path.open('rb') as stream:
        for line in stream:
            fields=line.decode('utf-8',errors='replace').split()
            if len(fields)>=6 and fields[5].replace('%20',' ').casefold() in names:
                raise ValueError('The uploaded gcp_list.txt references a photo omitted from this run. Review the selection.')


def inspect(owner,body,thumbnail=False):
    """Bounded display, orientation corrected here only. No image marks use these pixels."""
    with owner.lock:
        c,f=original(owner,body['id'],body.get('name'))
        path=owner.capture_path(c['id'])/'media'/f['name']
    if Path(f['name']).suffix.lower() not in ('.jpg','.jpeg','.png','.tif','.tiff'):
        raise ValueError('Inspect RAW originals in a compatible photo viewer.')
    with photo_bytes.verified(path,f) as stream:
        with Image.open(stream) as im:
            if im.width*im.height>100_000_000:
                raise ValueError('Choose a photo under 100 megapixels for local review.')
            limit=360 if thumbnail else 2000
            if thumbnail or not body.get('window'):
                im.draft('RGB',(limit,limit))
            im=ImageOps.exif_transpose(im)
            if not thumbnail and body.get('window'):
                im=im.crop(survey.window_bounds(body,im.width,im.height))
            im.thumbnail((limit,limit),Image.Resampling.LANCZOS)
            result=io.BytesIO()
            im.convert('RGB').save(result,'JPEG',quality=86 if thumbnail else 94)
            return result.getvalue()
