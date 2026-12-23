"""Signed difference maps share exactly the sampling and masks used for volumes."""
from contextlib import ExitStack
import io
import math
import struct

import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window
from shapely.geometry import Polygon

import measurements
import rasters
import survey


class Difference:
    def __init__(self,atlas,cid,doc,row,verify):
        if row['kind'] not in ('volume','change') or row.get('archived'):
            raise ValueError('Select an active volume or repeat-survey observation.')
        self.row=row
        self.poly=Polygon(row['coordinates'])
        self.limit=row['result']['thresholdM']
        self.span=max(.001,self.limit*2,row['result']['deltaRmsM']*2)
        self.base=row.get('base')

        def source(key):
            ref=row[key]
            p=survey.lookup(doc['products'],ref['id'])
            if ref!=measurements.identity(p):
                raise ValueError('Observation no longer matches its original elevation surface.')
            return p,atlas.path(cid,p,verify)

        self.p,self.path=source('surface')
        self.q,self.previous=source('baseline') if row.get('baseline') else (None,None)
        l,t,r,b=measurements.outline_window(self.poly,self.p)
        self.width,self.height=r-l,b-t
        self.bounds=(*rasters.to_grid(self.p,(l,t)),*rasters.to_grid(self.p,(r,b)))

    def tiles(self):
        count=0
        with ExitStack() as stack:
            ds=stack.enter_context(rasters.open_grid(self.path))
            other=stack.enter_context(rasters.open_grid(self.previous)) if self.q else None
            for x,y,_,mask,_,diff in measurements.surface_tiles(self.poly,self.p,ds,self.q,other,self.base):
                block=np.full(mask.shape,np.nan,dtype='float64')
                if diff is not None:
                    block[mask]=diff
                    count+=diff.size
                yield x,y,block
        if count!=self.row['result']['validCells']:
            raise ValueError('Surface coverage has changed. Review the measurement before sharing.')

    def preview(self,limit=1000):
        """A display image of selected cell centers. Never interpolate between gain and loss."""
        w,h=rasters.preview_size(self.width,self.height,limit)
        grid=np.full((h,w),np.nan)
        xs=np.floor((np.arange(w)+.5)*self.width/w).astype(int)
        ys=np.floor((np.arange(h)+.5)*self.height/h).astype(int)
        for x,y,block in self.tiles():
            i,j=np.searchsorted(xs,[x,x+block.shape[1]])
            k,l=np.searchsorted(ys,[y,y+block.shape[0]])
            grid[k:l,i:j]=block[np.ix_(ys[k:l]-y,xs[i:j]-x)]
        valid=np.isfinite(grid)
        amount=np.clip(np.where(valid,grid,0.)/self.span,-1.,1.)
        rgba=np.zeros((h,w,4),dtype='uint8')
        # Diverging blue/orange with gray reserved for the suppressed interval.
        for i,(loss,gain) in enumerate(zip((190,63,16),(18,92,179))):
            channel=np.where(amount<0,loss,gain)
            mix=np.abs(amount)**.62
            rgba[:,:,i]=np.where(np.abs(grid)<=self.limit,171+i*7,247*(1.-mix)+channel*mix)
        rgba[:,:,3]=np.where(valid,255,0)
        file=io.BytesIO()
        Image.fromarray(rgba).save(file,format='PNG',compress_level=4)
        return file.getvalue()

    def overlay(self):
        return struct.pack('<5d',*self.bounds,self.span)+self.preview()

    def write(self,path):
        """Export trimmed native cells before thresholding. Invalid or exterior cells remain NaN."""
        p=self.p
        transform=from_origin(*self.bounds[:2],p['dx'],p['dy'])
        with rasterio.open(path,'w',driver='GTiff',crs=f"EPSG:{p['frame']['epsg']}",transform=transform,
                           width=self.width,height=self.height,dtype='float64',count=1,nodata=math.nan,
                           tiled=True,blockxsize=384,blockysize=384,compress='deflate',predictor=3) as dst:
            dst.set_band_description(1,'Surface minus earlier surface (m)' if self.q else 'Surface minus base (m)')
            dst.set_band_unit(1,'m')
            dst.update_tags(ODP_CONTENT='Raw signed height differences before thresholding',
                            ODP_THRESHOLD_M=str(self.limit),ODP_SURFACE_SHA256=p['sha256'],
                            ODP_REFERENCE_SHA256=self.q['sha256'] if self.q else 'base specified in map-record.json')
            for x,y,block in self.tiles():
                dst.write(block,1,window=Window(x,y,block.shape[1],block.shape[0]))
