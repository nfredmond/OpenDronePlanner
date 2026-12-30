"""Image-only inspection of bright annular targets with a dark, circular center."""
import math
import numpy as np
from PIL import Image, ImageFilter

HALF = 72
HALO = 7
NEIGHBORS = ((1,0), (0,1), (-1,0), (0,-1), (1,1), (-1,1), (1,-1), (-1,-1))


def selected(body):
    pattern=body.get('pattern','checkerboard')
    if pattern not in ('checkerboard','ring'):
        raise ValueError('Choose a checkerboard or a bright ring with a dark center.')
    return pattern=='ring'


def peaks(gray, valid):
    """Find dark centers surrounded by bright samples in a 12 px overview."""
    h,w = gray.shape
    candidates = []
    for top in range(HALO,h-HALO,640):
        for left in range(HALO,w-HALO,640):
            right,bottom = min(left+640,w-HALO),min(top+640,h-HALO)
            def sample(dx,dy):
                return gray[top+dy:bottom+dy,left+dx:right+dx].astype('int16')
            center = sample(0,0)
            outer = np.zeros_like(center)
            rim = np.full_like(center,255)
            for dx,dy in NEIGHBORS:
                inside,beyond = (3,5) if dx and dy else (4,7)
                np.minimum(rim,sample(dx*inside,dy*inside),out=rim)
                outer += sample(dx*beyond,dy*beyond)
            score = np.minimum(rim-center,rim-outer//8).clip(0,255).astype('uint8')
            if valid is not None:
                score[~valid[top:bottom,left:right]]=0
            high = np.asarray(Image.fromarray(score).filter(ImageFilter.MaxFilter(3)))
            y,x = np.where((score>=25)&(score==high))
            for i in np.argsort(-score[y,x].astype(int))[:96]:
                candidates.append((int(score[y[i],x[i]])/255.,left+int(x[i]),top+int(y[i])))
    return candidates


def samples(gray,x,y):
    """Bilinear samples in pixel-center indices, after checking the entire window."""
    i,j = x.astype(int),y.astype(int)
    dx,dy = x-i,y-j
    return (1-dy)*((1-dx)*gray[j,i]+dx*gray[j,i+1])+dy*((1-dx)*gray[j+1,i]+dx*gray[j+1,i+1])


def search(gray,x,y,diameter=None):
    """Locate a complete annulus near the pick without any coordinate prior."""
    if gray.ndim!=2 or min(gray.shape)<13 or not np.isfinite(gray).all():
        return None
    high,wide = gray.shape
    # A suggestion must remain within six native pixels of the operator.
    # For overview ranking the supplied diameter is in thumbnail pixels.
    yy,xx = np.mgrid[-6:7,-6:7]
    near = np.hypot(xx,yy)<=6
    radii = np.geomspace(4.55,46,24) if diameter is None else diameter*np.linspace(.37,.63,11)
    u,v,r = (a.ravel() for a in np.broadcast_arrays(x+xx[near,None],y+yy[near,None],radii))
    room = np.minimum.reduce([u,v,wide-1-u,high-1-v])>1.29*r
    if not np.any(room):
        return None
    u,v,r = u[room],v[room],r[room]
    theta = np.arange(16)*(math.pi/8)
    def ring(scale):
        return samples(gray,u[:,None]+(r*scale)[:,None]*np.cos(theta),
                       v[:,None]+(r*scale)[:,None]*np.sin(theta))
    light = np.minimum(ring(.55),ring(.78))
    contrast = light - np.maximum(ring(.14),ring(1.24))
    # Penalize weak sectors so an arc, straight edge or label is a poor fit.
    scores = contrast.mean(axis=1) - .65*contrast.std(axis=1)
    best = int(scores.argmax())
    if scores[best]<26 or np.count_nonzero(contrast[best]>15)<14:
        return None
    radius = r[best]
    cx,cy = u[best],v[best]
    # Center on the dark disk, then cross-check against the annulus itself.
    # A partial ring or an off-center hole should be marked manually.
    rows,cols = np.indices(gray.shape)
    for _ in range(3):
        dist = np.hypot(cols-cx,rows-cy)/radius
        interior, rim, outside = dist<=.21, (dist>=.55)&(dist<=.78), (dist>=1.14)&(dist<=1.28)
        if not interior.any() or not rim.any() or not outside.any():
            return None
        white = float(np.median(gray[rim]))
        dark = float(np.median(gray[interior]))
        surround = float(np.median(gray[outside]))
        if white-max(dark,surround)<30:
            return None
        weights = np.clip((white-gray.astype(float))/(white-dark)-.08,0,1)*(dist<.54)
        mass = weights.sum()
        if not .025*math.pi*radius**2<=mass<=.215*math.pi*radius**2:
            return None
        cx,cy = (float((coord*weights).sum()/mass) for coord in (cols,rows))
    if math.hypot(x-cx,y-cy)>6 or min(cx,cy,wide-1-cx,high-1-cy)<=radius*1.28:
        return None
    theta = np.arange(48)*(math.pi/24)
    def circle(scale):
        return samples(gray,cx+radius*scale*np.cos(theta),cy+radius*scale*np.sin(theta))
    strength = np.minimum(circle(.56),circle(.76))-np.maximum(circle(.12),circle(1.24))
    if (strength>20).sum()<44 or strength.mean()<38:
        return None
    dist = np.hypot(cols-cx,rows-cy)/radius
    weights = np.clip((gray.astype(float)-surround)/(white-surround)-.15,0,1)*(dist<=1.14)
    if weights.sum()<=0:
        return None
    rx,ry = (float((coord*weights).sum()/weights.sum()) for coord in (cols,rows))
    # The dark disk and bright annulus must agree even on a large target.
    # Scaling this tolerance with radius accepts off-center holes.
    if math.hypot(rx-cx,ry-cy)>.75:
        return None
    return cx,cy,float(strength.mean()/255)


def refine(gray,x,y):
    match = search(gray,x,y)
    if match is None:
        raise ValueError('No clear bright ring with a dark center nearby. Check the pattern or keep your manual mark.')
    return list(match[:2])


def rank(patch,half,size):
    """Recheck individual candidate patches and return offsets in the original image."""
    center=round(24*half/size)
    tile=np.asarray(patch.convert('L').resize((center*2,center*2),Image.Resampling.BILINEAR))
    fit=search(tile,center-.5,center-.5,24)
    if fit is None:
        return None
    x,y,score=fit
    return score>=.38,score,((x+.5-center)*half/center,(y+.5-center)*half/center)
