"""Find possible target patches from image contrast. Never assign IDs or save a measurement."""
import base64
import hashlib
import io
import threading
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter
from rasterio.enums import ColorInterp, Resampling
from rasterio.windows import Window

from acquisition import finite
import rasters
import ring_target
import survey

BUSY = threading.Lock()
MAX_HITS = 24
MAX_CELLS = 20_000_000
MAX_SIDE = 32_000
HALO = 7


def layout(body, width, height):
    # Normalize the requested target width to about twelve pixels in a
    # bounded overview. All returned locations use native pixel-edge coordinates.
    size = finite(body.get('targetPx'), 'Approximate pattern width in pixels', 10, 500)
    area = survey.window_bounds(body, width, height) or (0, 0, width, height)
    x, y, r, b = area
    scale = min(1, 12 / size)
    w, h = round((r-x)*scale), round((b-y)*scale)
    if w*h > MAX_CELLS or max(w, h) > MAX_SIDE or (r-x)*(b-y) > 400_000_000:
        raise ValueError('Search a smaller area. Zoom in and choose Visible area.')
    if min(w, h) < 2*HALO+1:
        raise ValueError('Zoom out to show more of the target and its surroundings.')
    return size, area, (w, h)


def coarse(gray):
    """Contrast between opposing sectors, with a second test rotated by 45 degrees."""
    a = gray.astype(np.int16)
    def sample(x, y):
        return a[4+y:a.shape[0]-4+y, 4+x:a.shape[1]-4+x]

    def alternating(a, b, c, d):
        return np.maximum(np.minimum(a, b)-np.maximum(c, d), np.minimum(c, d)-np.maximum(a, b))

    axial = alternating(sample(0, -3), sample(0, 3), sample(-3, 0), sample(3, 0))
    diagonal = alternating(sample(-2, -2), sample(2, 2), sample(2, -2), sample(-2, 2))
    response = np.maximum(axial, diagonal).clip(0, 255).astype('uint8')
    best = np.asarray(Image.fromarray(response).filter(ImageFilter.MaxFilter(3)))
    y, x = np.where((response >= 29) & (response == best))
    if x.size > 19000:
        top = np.argpartition(response[y, x], -19000)[-19000:]
        y, x = y[top], x[top]
    return x+4, y+4


def rank(gray, x, y):
    """Test nearby centers at several scales. Favor symmetry over absolute brightness."""
    best = np.zeros(x.size, dtype='float32')
    for radius in (3.7, 4.6, 5.2):
        dy, dx = np.mgrid[-5:6, -5:6]
        ring = (np.hypot(dy, dx) >= 1.5) & (np.hypot(dy, dx) <= radius)
        dy, dx = dy[ring], dx[ring]
        t = 2*np.arctan2(dy, dx)
        waves = np.array([np.cos(t),np.sin(t)],dtype='float32')
        factors = waves/(waves**2).sum(axis=1,keepdims=True)
        for i in (-1,0,1):
            for j in (-1,0,1):
                data = gray[y[:,None]+dy+i,x[:,None]+dx+j].astype('float32')
                data -= data.mean(axis=1,keepdims=True)
                coeff = data @ factors.T
                model = coeff @ waves
                std = data.std(axis=1)
                fit = (model*model).sum(axis=1)/np.maximum(1,(data*data).sum(axis=1))
                strong = np.abs(model)>.5*np.linalg.norm(coeff,axis=1)[:,None]
                noise = (np.abs(data-model)*strong).sum(axis=1)/np.maximum(strong.sum(axis=1),1)
                asymmetry = np.abs(data-data[:,::-1]).mean(axis=1)
                score = fit - (.18*noise+.1*asymmetry)/np.maximum(1,std)
                best = np.maximum(best,np.where(std<15,0,score))
    return best


def distinct(patches, limit):
    output = []
    for weight, x, y in sorted(patches,reverse=True):
        if all((x-u)**2 + (y-v)**2 >= 9**2 for _,u,v in output):
            output.append((weight,x,y))
            if len(output) == limit:
                break
    return output



def matches(gray, valid):
    """Check a ring around each crossing, including oblique rotations, in bounded strips."""
    yy, xx = np.mgrid[-5:6, -5:6]
    r = np.hypot(yy, xx)
    ring_mask = (r >= 1.6) & (r <= 3.8)
    yy, xx = yy[ring_mask], xx[ring_mask]
    theta = 2*np.arctan2(yy, xx)
    c, s = np.cos(theta).astype('float32'), np.sin(theta).astype('float32')
    hits = []
    height, width = gray.shape
    for top in range(HALO, height-HALO, 768):
        for left in range(HALO, width-HALO, 768):
            limit_x, limit_y = min(left+768, width-HALO), min(top+768, height-HALO)
            start_x, start_y = left-HALO, top-HALO
            x, y = coarse(gray[start_y:limit_y+HALO, start_x:limit_x+HALO])
            x, y = x+start_x, y+start_y
            ok = (x >= left) & (x < limit_x) & (y >= top) & (y < limit_y)
            x, y = x[ok], y[ok]
            if valid is not None:
                good = valid[y, x] & valid[y[:, None]+yy, x[:, None]+xx].all(axis=1)
                x, y = x[good], y[good]
            if not x.size:
                continue
            ring = gray[y[:, None]+yy, x[:, None]+xx].astype('float32')
            # The second angular harmonic separates a checkerboard from a
            # single corner, an edge, or a circular dot of uniform brightness.
            ring -= ring.mean(axis=1, keepdims=True)
            a = (ring*c).sum(axis=1, keepdims=True)/(c*c).sum()
            b = (ring*s).sum(axis=1, keepdims=True)/(s*s).sum()
            model = a*c + b*s
            score = (model*model).sum(axis=1)/np.maximum(1, (ring*ring).sum(axis=1))
            strong = np.abs(model) > .42*np.sqrt(a*a+b*b)
            errors = ((ring*model <= 0) & strong).sum(axis=1)
            keep = (score >= .40) & (errors <= 7) & (ring.std(axis=1) >= 15)
            ranks = np.flatnonzero(keep)
            if ranks.size:
                strength = score * np.minimum(1, ring.std(axis=1)/24)
                # Leaves and stone often have a good sinusoidal response at one
                # scale. Check several scales before shortening the list.
                for k in ranks[np.argsort(-strength[ranks])[:768]]:
                    hits.append((float(strength[k]), int(x[k]), int(y[k])))
    if not hits:
        return []
    _, x, y = np.array(hits).T
    x, y = x.astype(int), y.astype(int)
    weights = rank(gray, x, y)
    return distinct([(float(w),int(u),int(v)) for w,u,v in zip(weights,x,y) if w>=.62],96)


@lru_cache(maxsize=3)
def sector_ring(radius):
    yy, xx = np.mgrid[-radius:radius+1, -radius:radius+1]
    r = np.hypot(yy, xx)
    mask = (r >= 2.7) & (r <= radius)
    yy, xx = yy[mask], xx[mask]
    theta = 2*np.arctan2(yy, xx)
    waves = np.array([np.cos(theta), np.sin(theta)], dtype='float32')
    return yy, xx, waves, (waves / (waves**2).sum(axis=1,keepdims=True)).T


def native_rank(patch, half, size):
    """Recheck several radii and the consistency of opposing sector interiors."""
    center = round(24*half/size)
    sample = patch.convert('RGB').resize((center*2, center*2), Image.Resampling.BILINEAR)
    tile = np.asarray(sample.convert('L'))
    y, x = np.mgrid[-4:4,-4:4].reshape(2,-1) + center
    values, rings = [], []
    for radius in (6, 8, 10):
        yy, xx, waves, factors = sector_ring(radius)
        data = tile[y[:,None]+yy, x[:,None]+xx].astype('float32')
        data -= data.mean(axis=1,keepdims=True)
        coeff = data @ factors
        model = coeff @ waves
        fit = (model*model).sum(axis=1)/np.maximum(1,(data*data).sum(axis=1))
        delta = np.abs(data-data[:,::-1]).mean(axis=1)
        std = data.std(axis=1)
        values.append(np.where(std>=13,fit-.2*delta/np.maximum(std,1),0))
        rings.append((yy, xx, model, coeff))
    scores = np.median(values,axis=0)
    i = int(scores.argmax())
    if scores[i] < .62:
        return None
    # Ignore the transitions. Compare the texture *within* light and dark
    # sectors to the contrast *between* them, without assuming white ink or
    # ruling out colored targets. One outer ring can extend past a round board.
    rgb = np.asarray(sample, dtype='float32')
    consistent = clear = 0
    for yy, xx, model, coeff in rings:
        colors = rgb[y[i]+yy, x[i]+xx]
        threshold = .67*np.linalg.norm(coeff[i])
        if threshold <= 0:
            continue
        light = colors[model[i] > threshold]
        dark = colors[model[i] < -threshold]
        contrast = max(1, (light.mean(axis=0)-dark.mean(axis=0)).mean())
        a, b = light.var(axis=0).mean(), dark.var(axis=0).mean()
        if np.sqrt((a+b)/2) <= .16*contrast:
            consistent += 1
            # A uniform opposing pair gives a cleaner inspection shortlist.
            # Retain noisier crossings separately for manual review.
            if np.sqrt(min(a,b)) <= .075*contrast:
                clear += 1
    if consistent < 2:
        return None
    scale = half/center
    shift = ((x[i]+.5-center)*scale, (y[i]+.5-center)*scale)
    return clear >= 2, float(scores[i]), shift


def result(plan, gray, valid, preview, rings=False):
    size, (left, top, right, bottom), (width, height) = plan
    chips = []
    peaks = distinct(ring_target.peaks(gray,valid),96) if rings else matches(gray,valid)
    for weight,u,v in peaks:
        x, y = left+(u+.5)*(right-left)/width, top+(v+.5)*(bottom-top)/height
        half = min(round(1.25*size),round(x)-left,right-round(x),round(y)-top,bottom-round(y))
        if half < .65*size:
            continue
        box = (round(x)-half,round(y)-half,round(x)+half,round(y)+half)
        patch = preview(box)
        if patch.mode == 'RGBA' and patch.getchannel('A').getextrema()[0] == 0:
            continue
        candidate = ring_target.rank(patch,half,size) if rings else native_rank(patch,half,size)
        if candidate is None:
            continue
        clear, score, (dx, dy) = candidate
        x, y = round(x)+float(dx), round(y)+float(dy)
        buf = io.BytesIO()
        patch.thumbnail((128,128),Image.Resampling.LANCZOS)
        patch.convert('RGB').save(buf,format='JPEG',quality=92)
        chips.append((clear,score+.25*weight,dict(center=[x,y],jpeg=base64.b64encode(buf.getvalue()).decode('ascii'))))
    limited = len(chips) > MAX_HITS
    chips = sorted(chips, key=lambda item: item[:2], reverse=True)[:MAX_HITS]
    # Spatial order within each group. Never use a field ID or residual.
    chips.sort(key=lambda v: (not v[0],v[2]['center'][1],v[2]['center'][0]))
    return dict(candidates=[chip for _,_,chip in chips],
                clearerCount=sum(clear for clear,_,_ in chips), limited=limited)


def photo(owner, body):
    rings = ring_target.selected(body)
    with owner.lock:
        c = owner.read(body['id'])
        f = survey.lookup(c['files'], body['photo'], 'name')
        survey.usable_photo(f, for_odm=False)
        path = owner.capture_path(c['id'])/'media'/f['name']
    plan = layout(body, f['width'], f['height'])
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != f['sha256']:
            raise ValueError('The original photo changed. Review the capture before searching.')
        stream.seek(0)
        with Image.open(stream) as image:
            if image.size != (f['width'], f['height']) or image.getexif().get(274,1) != 1:
                raise ValueError('Check the original dimensions and orientation before searching.')
            if image.width*image.height > 100_000_000:
                raise ValueError('Use original photos of 100 megapixels or less.')
            _, area, dims = plan
            gray = image.resize(dims,Image.Resampling.BOX,box=area).convert('L')
            return result(plan,np.asarray(gray),None,image.crop,rings)


def orthomosaic(atlas, body):
    rings = ring_target.selected(body)
    with atlas.lock:
        doc = atlas.read(body['id'],body.get('revision'))
        p = survey.lookup(doc['products'],body['product'])
        if p['kind']!='ortho':
            raise ValueError('Open an orthomosaic to search for targets.')
        plan = layout(body,p['width'],p['height'])
        path = atlas.path(body['id'],p)
    _, (x,y,r,b), (w,h) = plan
    gray, valid = np.empty((h,w),'uint8'), np.empty((h,w),bool)
    with rasters.open_grid(path) as ds:
        # Limit peak memory even for multiband float rasters.
        block = max(1,512_000//w)
        for row in range(0,h,block):
            n = min(h-row,block)
            window = Window(x,y+(b-y)*row/h,r-x,(b-y)*n/h)
            part = ds.read(p['bands'],window=window,out_shape=(len(p['bands']),n,w),
                           masked=True,resampling=Resampling.bilinear)
            rendered = ~np.ma.getmaskarray(part).any(axis=0) & np.isfinite(part.data).all(axis=0)
            if ColorInterp.alpha in ds.colorinterp:
                rendered &= ds.read(ds.colorinterp.index(ColorInterp.alpha)+1,window=window,
                                    out_shape=(n,w),resampling=Resampling.nearest)>0
            valid[row:row+n] = rendered
            gray[row:row+n] = np.asarray(rasters.colorize(part.data,rendered,p).convert('L'))
    return result(plan,gray,valid,lambda box:rasters.preview_image(path,p,box,128),rings)


def search(owner, atlas, body):
    if ('photo' in body) == ('product' in body):
        raise ValueError('Choose one photo or map to inspect.')
    if not BUSY.acquire(False):
        raise ValueError('A target search is already running. Wait for it to finish.')
    try:
        return photo(owner,body) if 'photo' in body else orthomosaic(atlas,body)
    finally:
        BUSY.release()
