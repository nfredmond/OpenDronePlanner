"""Local GeoTIFFs. Image coordinates refer to pixel edges, grid coordinates to the native CRS."""
from contextlib import contextmanager, nullcontext
import io
import math
import struct
import warnings

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import ColorInterp, Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.windows import Window
from pyproj import CRS

import raster_bytes
from survey import grid, reference, same_frame, frame_details, UNITS, window_bounds

KINDS = ('ortho','dsm','dtm','plan')
SURFACES = ('dsm','dtm')
ASSETS = {'orthophoto.tif':'ortho','dsm.tif':'dsm','dtm.tif':'dtm'}
MAX_VIEW = 2000
# Low to high, chosen to keep elevation readable with and without hue.
PALETTE = [(28,53,88),(27,105,136),(41,147,141),(122,184,126),(214,211,116),(254,219,147),(255,250,230)]


@contextmanager
def open_grid(path, product=None):
    with path.open('rb') as stream:
        if stream.read(4) not in (b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+'):
            raise ValueError('Choose a self-contained GeoTIFF. Sidecars and virtual datasets are not supported.')
    verified = raster_bytes.verified(path,product) if product is not None else nullcontext()
    with verified as source, rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_PAM_ENABLED='NO',
                      GDAL_NUM_THREADS='1', GDAL_CACHEMAX=96*1024**2), warnings.catch_warnings():
        warnings.filterwarnings('ignore',category=NotGeoreferencedWarning)
        try:
            ds=rasterio.open(source.name if source else path,driver='GTiff',sharing=False,opener=source)
        except rasterio.errors.RasterioIOError:
            raise ValueError('Unable to read this GeoTIFF. Check for truncation or unsupported compression.') from None
        with ds:
            if ds.count>16 or ds.width>1_000_000 or ds.height>1_000_000 or ds.width*ds.height>20_000_000_000:
                raise ValueError('Crop the map or export fewer bands before importing.')
            if any(w*h>64_000_000 for h,w in ds.block_shapes):
                raise ValueError('Export a tiled GeoTIFF to reduce the size of individual blocks.')
            if any(np.dtype(d).kind not in 'iuf' for d in ds.dtypes):
                raise ValueError('Use numeric intensity or elevation bands.')
            yield ds


def to_grid(product,pixel):
    return [product['left'] + pixel[0]*product['dx'], product['top'] - pixel[1]*product['dy']]


def to_pixel(product,grid_point):
    return [(grid_point[0]-product['left'])/product['dx'],(product['top']-grid_point[1])/product['dy']]


def contains(p,xy):
    col,row=to_pixel(p,xy)
    return 0<=col<p['width'] and 0<=row<p['height']


def check_grid(p,q,height=False):
    if not same_frame(p['frame'],q['frame'],height):
        details=frame_details(p['frame'],q['frame'],height)
        raise ValueError(f'The two products differ or lack reference details for {details}. '
                         'Resolve them outside this app. No datum shift was applied.')
    a,b=p['bounds'],q['bounds']
    if max(a[0],b[0])>=min(a[2],b[2]) or max(a[1],b[1])>=min(a[3],b[3]):
        raise ValueError('These products do not overlap.')


def inspect(path,kind,frame):
    if kind not in KINDS:
        raise ValueError('Choose an orthomosaic, DSM, DTM or georeferenced plan.')
    with open_grid(path) as ds:
        t=ds.transform
        if (not all(math.isfinite(x) for x in (*ds.bounds,*t[:6])) or not ds.crs or t.a<=0 or t.e>=0
                or t.b or t.d or not math.isclose(t.a,-t.e,rel_tol=.001)):
            raise ValueError('Use a north-up projected GeoTIFF with square cells. Warp rotated or rectangular grids in GIS first.')
        source=CRS.from_wkt(ds.crs.to_wkt())
        code=source.to_epsg()
        if not code:
            raise ValueError('Use a projected EPSG grid with an identified datum.')
        crs,unit=grid(code)
        if not source.equals(crs,ignore_axis_order=True):
            raise ValueError('The embedded CRS differs from its EPSG definition. Resolve the grid before import.')
        if frame.get('epsg') not in (None,'') and str(frame['epsg'])!=str(code):
            expected=grid(frame['epsg'])[0]
            raise ValueError(f"The GeoTIFF uses EPSG:{code} ({crs.name}). The selected reference uses "
                             f"EPSG:{frame['epsg']} ({expected.name}). Clear the copied details and verify "
                             "the map's own reference. No coordinates were changed.")
        ref=reference(frame,code,unit)
        if kind in SURFACES:
            if ds.count!=1:
                raise ValueError('Use a single-band elevation grid for DSM or DTM.')
            known=(ds.units[0] or '').casefold()
            units={'m':'m','metre':'m','meter':'m','meters':'m','metres':'m','ft':'ft','foot':'ft',
                   'us survey foot':'us-ft','us-ft':'us-ft','ftus':'us-ft'}
            if known and ref['zUnit']!='unknown' and units.get(known)!=ref['zUnit']:
                raise ValueError('Band elevation units conflict with the declared units or are ambiguous.')
        if not all(math.isfinite(x) for x in (*ds.scales,*ds.offsets)):
            raise ValueError('Invalid GeoTIFF scale or offset.')
        if kind not in SURFACES and ds.count>=3:
            channels=[ColorInterp.red,ColorInterp.green,ColorInterp.blue]
            if all(k in ds.colorinterp for k in channels):
                bands=[ds.colorinterp.index(k)+1 for k in channels]
            else:
                raise ValueError('Export an RGB orthomosaic for display. Raw multispectral bands need a selected composition.')
        else:
            bands=[1]
        if ColorInterp.palette in ds.colorinterp:
            raise ValueError('Expand indexed colors to RGB in GIS before import.')
        product=dict(width=ds.width,height=ds.height,dx=t.a,dy=-t.e,left=t.c,top=t.f,
                     resolution=t.a*UNITS[unit],bounds=list(ds.bounds),frame=ref,kind=kind,
                     crsName=crs.name,bands=bands,dtype=ds.dtypes[0],scale=ds.scales[0],offset=ds.offsets[0])
        # Estimate a single, consistent display stretch across all windows.
        rw,rh=preview_size(ds.width,ds.height,700)
        ranges=[]
        for band in bands:
            values=ds.read(band,out_shape=(rh,rw),masked=True,resampling=Resampling.nearest).compressed()
            values=values[np.isfinite(values)]
            if not values.size:
                raise ValueError('No valid data in the preview. Check nodata, masks and coverage.')
            if kind in SURFACES:
                values=physical(values,product)
            if kind not in SURFACES and ds.dtypes[band-1]=='uint8':
                low,high=0.,255.
            else:
                low,high=map(float,np.percentile(values,[1,99]))
                if low==high:
                    low,high=float(values.min()),float(values.max())
            ranges.append([low,high])
        product['stretch']=ranges
        return product


def physical(values,p):
    factor=UNITS.get(p['frame']['zUnit'],1.)
    return (values.astype('float64')*p['scale']+p['offset'])*factor


def preview_size(w,h,limit=MAX_VIEW):
    scale=min(1.,limit/max(w,h))
    return max(1,round(w*scale)),max(1,round(h*scale))


def image_pixels(ds,p,window,w,h,resampling=Resampling.nearest):
    """Use the same band, finite value and alpha masks for display and point selection."""
    result=ds.read(p['bands'],window=window,out_shape=(len(p['bands']),h,w),
                   masked=True,resampling=resampling)
    valid=~np.ma.getmaskarray(result).any(axis=0)&np.isfinite(result.data).all(axis=0)
    if ColorInterp.alpha in ds.colorinterp:
        alpha=ds.read(ds.colorinterp.index(ColorInterp.alpha)+1,window=window,
                      out_shape=(h,w),resampling=Resampling.nearest)
        valid&=np.isfinite(alpha)&(alpha>0)
    return result.data,valid


def visible_mark(ds,product,pixel,method):
    """Both the manual mark and any assisted center must be visible in the stored map."""
    cells = {tuple(map(math.floor,p)) for p in (pixel,method.get('initialPixel',pixel))}
    return all(image_pixels(ds,product,Window(x,y,1,1),1,1)[1][0,0] for x,y in cells)


def preview_image(path,p,window=None,limit=MAX_VIEW):
    x,y,r,b=window if window else (0,0,p['width'],p['height'])
    w,h=preview_size(r-x,b-y,limit)
    with open_grid(path,p) as ds:
        data,valid=image_pixels(ds,p,Window(x,y,r-x,b-y),w,h)
    return colorize(data,valid,p)


def colorize(data,valid,p):
    rgba=np.zeros((*valid.shape,4),dtype=np.uint8)
    rgba[:,:,3]=valid.astype('uint8')*255
    for i,(low,high) in enumerate(p['stretch']):
        a=data[i]
        if p['kind'] in SURFACES:
            a=physical(a,p)
        channel=np.where(valid,a,low).astype('float64')
        if high==low:
            channel.fill(.5)
        else:
            channel=np.clip((channel-low)/(high-low),0.,1.)
        if p['kind'] in SURFACES:
            for j in range(3):
                rgba[:,:,j]=np.interp(channel*(len(PALETTE)-1),range(len(PALETTE)),[c[j] for c in PALETTE])
        elif len(p['bands'])==1:
            rgba[:,:,:3]=(channel*255).round().astype('uint8')[:,:,None]
        else:
            rgba[:,:,i]=(channel*255).round().astype('uint8')
    return Image.fromarray(rgba)


def preview(path,product,body):
    window=window_bounds(body,product['width'],product['height'])
    result=preview_image(path,product,window)
    out=io.BytesIO()
    result.save(out,format='PNG',compress_level=3)
    return out.getvalue()


def relief(path, product, body):
    """A bounded visual mesh only. No analytical operation consumes this resampling."""
    if product['kind'] not in SURFACES or product['frame']['zUnit'] not in UNITS:
        raise ValueError('Select a surface with known elevation units for a scaled 3D view.')
    x,y,r,b = window_bounds(body,product['width'],product['height']) or (0,0,product['width'],product['height'])
    w,h = preview_size(r-x,b-y,480)
    if min(w,h)<2:
        raise ValueError('Choose a wider surface area for 3D inspection.')
    # Use a bounded set of sub-samples around each vertex. A missing sampled
    # cell removes its vertex, never a zero elevation or an invented bridge.
    nx,ny = min(4,(r-x)//w),min(4,(b-y)//h)
    with open_grid(path) as ds:
        cells = ds.read(1,window=Window(x,y,r-x,b-y),out_shape=(h*ny,w*nx),
                        masked=True,resampling=Resampling.nearest)
    raw = physical(cells.data,product)
    raw[np.ma.getmaskarray(cells) | ~np.isfinite(raw)] = np.nan
    values = raw.reshape(h,ny,w,nx).mean(axis=(1,3))
    if not np.any(np.isfinite(values)) or np.any(np.abs(values[np.isfinite(values)])>1e7):
        raise ValueError('Check surface coverage, missing data and elevation units before opening 3D.')
    # NaNs carry the valid-data mask. Pixel centers are at half-cell offsets.
    return struct.pack('<II',w,h) + values.astype('<f4').tobytes()


def require_heights(p):
    if p['kind'] not in SURFACES:
        raise ValueError('Choose a DSM or DTM for elevation work.')
    if p['frame']['zUnit']=='unknown' or p['frame']['vertical']=='unknown':
        raise ValueError('Height reference and elevation units are required. This surface is for visual review only.')


def samples(ds,product,coords):
    """Sample original cells containing the supplied E/N positions. No interpolation or nodata fill."""
    require_heights(product)
    valid=[(i,xy) for i,xy in enumerate(coords) if contains(product,xy)]
    out=[None]*len(coords)
    values=ds.sample([xy for _,xy in valid],indexes=1,masked=True)
    for (i,_),value in zip(valid,values):
        if not np.ma.is_masked(value) and np.isfinite(value[0]):
            z=float(physical(value.data if isinstance(value,np.ma.MaskedArray) else value,product)[0])
            if math.isfinite(z):
                out[i]=z
    return out
