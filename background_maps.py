"""Private backgrounds for return flights. Only display pixels use Web Mercator."""
import io
import json
import math
import os
import threading

import numpy as np
from pyproj import Transformer
from rasterio.enums import ColorInterp, Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT

import rasters
import survey
from transfer import save_json

PROVIDERS = ('local', 'street', 'satellite', 'topo')
MAX_DIMENSION = 2048


class BackgroundMaps:
    def __init__(self, root, *, local_only=False):
        self.path = root / 'map-provider.json'
        self.locked = local_only or os.environ.get('ODP_LOCAL_MAPS') == '1'
        self.lock = threading.Lock()
        self.render_lock = threading.Lock()
        choice = 'street'
        if self.path.exists():
            try:
                choice = json.loads(self.path.read_text('utf8'))
            except (ValueError, OSError):
                choice = 'local'
        self.provider = 'local' if self.locked or choice not in PROVIDERS else choice

    def status(self):
        return dict(provider=self.provider, locked=self.locked)

    def choose(self, body):
        provider = body.get('provider')
        if provider not in PROVIDERS:
            raise ValueError('Choose a supported map background.')
        with self.lock:
            if self.locked:
                if provider != 'local':
                    raise ValueError('Local maps are locked for this session.')
            else:
                save_json(self.path, provider)
                self.provider = provider
            return self.status()

    def require_online(self):
        if self.provider == 'local':
            raise ValueError('Local maps are on. Use decimal coordinates or a local terrain file, or select an online background.')

    def command(self, atlas, action, body):
        if action == 'backgrounds':
            return available(atlas)
        self.require_local()
        cid = body['id']
        with atlas.lock:
            product = survey.lookup(atlas.read(cid)['products'], body.get('product'))
            if not eligible(product) or product['sha256'] != body.get('sha256'):
                raise ValueError('Select an original orthomosaic or plan from the local map list.')
        path = atlas.path(cid, product, verify=action == 'background-info')
        if path.stat().st_mtime_ns != product['modified']:
            raise ValueError('This map file changed. Verify it in Analyze and import a new copy.')
        bounds = geographic_bounds(product)
        if action == 'background-info':
            return dict(bounds=bounds)
        if action != 'background':
            raise ValueError('Unknown background map action.')
        # Limit simultaneous redraws. An interrupted pan can leave a request in flight.
        with self.render_lock:
            self.require_local()
            return render(path, product, bounds, body)

    def require_local(self):
        if self.provider != 'local':
            raise ValueError('Choose Local maps before opening a private planning image.')


def eligible(p):
    return (p['kind'] in ('ortho','plan') and p['source']['type'] != 'example'
            and not p['source'].get('copyOf'))


def available(atlas):
    items=[]
    hidden=0
    with atlas.lock, atlas.owner.lock:
        index=atlas.index.library(atlas)
        hidden+=index['unavailable']
        for capture in index['entries']:
            if capture['mapCount']==0:
                continue
            try:
                catalog=atlas.read(capture['id'])
                for p in catalog['products']:
                    if eligible(p):
                        items.append(dict(id=capture['id'],capture=capture['name'],client=capture.get('client',''),
                                          product=p['id'],sha256=p['sha256'],name=p['name'],date=p['date'],
                                          epsg=p['frame']['epsg'],kind=p['kind']))
            except (KeyError, OSError, ValueError):
                hidden+=1
    items.sort(key=lambda x:x['date'],reverse=True)
    return dict(items=items,hidden=hidden)


def geographic_bounds(product):
    try:
        proj=Transformer.from_crs(product['frame']['epsg'],4326,always_xy=True,allow_ballpark=False)
        west,south,east,north=proj.transform_bounds(*product['bounds'],densify_pts=41,errcheck=True)
        if not (-180<=west<east<=180 and -85<=south<north<=85 and east-west<180):
            raise ValueError()
        return [west,south,east,north]
    except Exception:
        raise ValueError('Cannot show this grid in the planner. Check the datum, map extent and antimeridian.') from None


def render(path,product,bounds,body):
    box=body.get('bounds')
    w,h=body.get('width'),body.get('height')
    if (not isinstance(box,list) or len(box)!=4
            or not all(type(v) in (int,float) and -180<=v<=180 for v in box)
            or not all(type(v) is int and 1<=v<=MAX_DIMENSION for v in (w,h))):
        raise ValueError('Invalid planning preview dimensions.')
    west,south,east,north=box
    a,b,c,d=bounds
    if not (a-1e-9<=west<east<=c+1e-9 and b-1e-9<=south<north<=d+1e-9):
        raise ValueError('Choose a window inside the saved map.')
    proj=Transformer.from_crs(4326,3857,always_xy=True)
    xy=(*proj.transform(west,south),*proj.transform(east,north))
    if xy[2]-xy[0]<.0001 or xy[3]-xy[1]<.0001 or not all(map(math.isfinite,xy)):
        raise ValueError('Choose a larger map window.')
    with rasters.open_grid(path) as ds:
        alpha=ColorInterp.alpha in ds.colorinterp
        with WarpedVRT(ds,crs='EPSG:3857',width=w,height=h,transform=from_bounds(*xy,w,h),
                       resampling=Resampling.nearest,add_alpha=not alpha,warp_mem_limit=48) as vrt:
            data=vrt.read(product['bands'],masked=True)
            valid=~np.ma.getmaskarray(data).any(axis=0)&np.isfinite(data.data).all(axis=0)
            valid&=vrt.read(vrt.colorinterp.index(ColorInterp.alpha)+1)>0
    image=rasters.colorize(data.data,valid,product)
    out=io.BytesIO()
    image.save(out,format='PNG',compress_level=2)
    return out.getvalue()
