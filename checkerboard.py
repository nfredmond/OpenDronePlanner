"""Local target refinement. No receiver coordinates or fitted map transform."""
import hashlib
import math

import numpy as np
from PIL import Image
from rasterio.windows import Window

from acquisition import finite
import rasters
import ring_target
import survey

HALF=27


def coordinates(pixel,w,h,offset,half=HALF):
    if not isinstance(pixel,list) or len(pixel)!=2:
        raise ValueError('Pick a visible target center first.')
    x,y=[finite(v,'Image coordinate',offset,n-1+offset)-offset for v,n in zip(pixel,(w,h))]
    left=max(0,round(x)-half)
    top=max(0,round(y)-half)
    return x,y,(left,top,min(w,round(x)+half+1),min(h,round(y)+half+1))


def candidate(image,x,y,radius,grad):
    """Fit the intersection of local gradient constraints, then test the four quadrants."""
    gy,gx=grad
    yy,xx=np.indices(image.shape,dtype=float)
    u,v=x,y
    for _ in range(15):
        dx,dy=xx-u,yy-v
        dist=dx**2+dy**2
        weight=np.exp(-dist*2.0/radius**2)*(dist<=radius**2)
        # A gradient across a straight boundary is normal to that edge.
        g=np.stack([gx.ravel(),gy.ravel()])
        matrix=(g*weight.ravel())@g.T
        a,b=np.linalg.eigvalsh(matrix)
        if b<1 or a<.12*b:
            return None
        proj=weight*(gx*dx+gy*dy)
        shift=np.linalg.solve(matrix,g@proj.ravel())
        u+=shift[0]
        v+=shift[1]
        if math.hypot(u-x,v-y)>min(6,radius*.7):
            return None
        if np.linalg.norm(shift)<.01:
            break
    else:
        return None
    dx,dy=xx-u,yy-v
    dist=np.hypot(dx,dy)
    if min(u,v,image.shape[1]-1-u,image.shape[0]-1-v)<radius:
        return None
    ring=(dist>=.38*radius)&(dist<=radius)
    theta=np.arctan2(dy[ring],dx[ring])
    samples=image[ring]
    samples=samples-samples.mean()
    # Checkerboards have two light and two dark opposing sectors. Reject
    # weak contrast, a straight line, or a single ordinary L-shaped corner.
    if samples.std()<14:
        return None
    harmonic=np.column_stack((np.cos(2*theta),np.sin(2*theta)))
    model=harmonic@np.linalg.lstsq(harmonic,samples,rcond=None)[0]
    strength=float((model@model)/(samples@samples))
    if strength<.64:
        return None
    prescribed=np.abs(model)>.35*np.max(np.abs(model))
    agreement=np.mean(np.sign(model[prescribed])==np.sign(samples[prescribed]))
    if agreement<.91:
        return None
    return float(u),float(v),radius,strength


def refine(image,x,y):
    if min(image.shape)<11 or not np.isfinite(image).all():
        raise ValueError('Choose a target away from missing cells and image edges.')
    image=image.astype(float)
    grad=np.gradient(image)
    candidates=[v for r in (4,5,6,8,11,15,20) if (v:=candidate(image,x,y,r,grad))]
    if len(candidates)<2:
        raise ValueError('No clear checkerboard crossing nearby. Zoom in, check contrast or keep your manual mark.')
    candidates.sort(key=lambda v:v[3],reverse=True)
    a=candidates[0]
    group=[b for b in candidates if math.hypot(b[0]-a[0],b[1]-a[1])<=.6]
    if len(group)<2:
        raise ValueError('The crossing moved with the search radius. Inspect the target and mark it manually.')
    return [float(np.median([p[k] for p in group])) for k in (0,1)]


def result(data,x,y,box,offset,ring=False):
    locate=ring_target.refine if ring else refine
    u,v=locate(data,x-box[0],y-box[1])
    a,b=u+box[0],v+box[1]
    return dict(pixel=[a+offset,b+offset],shiftPx=math.hypot(a-x,b-y))


def photo(f,path,pixel,ring=False):
    survey.usable_photo(f)
    x,y,box=coordinates(pixel,f['width'],f['height'],0,ring_target.HALF if ring else HALF)
    with path.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=f['sha256']:
            raise ValueError('Original photo changed. Review the capture before marking.')
        stream.seek(0)
        with Image.open(stream) as im:
            if im.size!=(f['width'],f['height']) or im.getexif().get(274,1)!=1 or im.width*im.height>100_000_000:
                raise ValueError('Review original orientation and dimensions.')
            raw=np.asarray(im.crop(box).convert('L'))
    return result(raw,x,y,box,0,ring)


def orthomosaic(p,path,pixel,ring=False):
    if p['kind']!='ortho':
        raise ValueError('Open an orthomosaic to inspect a target.')
    x,y,box=coordinates(pixel,p['width'],p['height'],.5,ring_target.HALF if ring else HALF)
    with rasters.open_grid(path) as ds:
        window=Window(box[0],box[1],box[2]-box[0],box[3]-box[1])
        source=ds.read(p['bands'],window=window,masked=True)
        if (np.ma.getmaskarray(source).any() or not np.isfinite(source.data).all()
                or not ds.dataset_mask(window=window).all()):
            raise ValueError('Target is close to missing cells. Review manually.')
        # Match the displayed map and the search thumbnail, including the
        # luminance of colored targets after the product stretch.
        valid=np.ones(source.shape[1:],dtype=bool)
        gray=np.asarray(rasters.colorize(source.data,valid,p).convert('L'))
    return result(gray,x,y,box,.5,ring)


def method(body,pixel,offset=0,source=None):
    """The method is operator-reported and never certifies the pick."""
    start=body.get('initialPixel')
    if start is None:
        return dict(pickMethod='manual')
    if not isinstance(start,list) or len(start)!=2:
        raise ValueError('Invalid initial image mark.')
    limits=(source['width']-1+offset,source['height']-1+offset) if source else (1_000_000,1_000_000)
    xy=[finite(k,'Initial mark',offset,limit) for k,limit in zip(start,limits)]
    d=math.dist(xy,pixel)
    if not math.isfinite(d) or d>6.001:
        raise ValueError('Suggested center too far from the initial mark.')
    label='ring-assisted' if ring_target.selected(body) else 'checkerboard-assisted'
    return dict(pickMethod=label,initialPixel=xy,shiftPx=d)
