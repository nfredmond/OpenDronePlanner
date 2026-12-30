"""Reproducible map observations in a projected grid. Lengths and reported values are metric."""
import math
from contextlib import ExitStack
import uuid

import numpy as np
from rasterio.windows import Window
from shapely import contains_xy
from shapely.geometry import LineString, Polygon

import rasters as maps
import checkerboard
from survey import clean, finite, lookup, timestamp, UNITS, same_frame, frame_details, stats

KINDS = ('point','line','area','volume','change','stable')
BASES = ('constant','boundary')
MAX_CELLS=30_000_000


def grid_input(p,positions):
    if not isinstance(positions,list) or not 1<=len(positions)<=500:
        raise ValueError('Use between 1 and 500 vertices.')
    result=[]
    for pos in positions:
        if not isinstance(pos,list) or len(pos)!=2:
            raise ValueError('Each vertex needs two pixel coordinates.')
        x,y=[finite(value,'Image coordinate',0,limit) for value,limit in zip(pos,[p['width'],p['height']])]
        result.append(maps.to_grid(p,(x,y)))
    return result


def trace(path,step):
    count=max(1,min(1000,math.ceil(path.length/step)))
    distances=np.linspace(0,path.length,count+1)
    points=[list(path.interpolate(d).coords[0]) for d in distances]
    return distances,points


def line_measurement(coords,factor,surface,ds,body):
    line=LineString(coords)
    if line.length<=0 or any(a==b for a,b in zip(coords,coords[1:])):
        raise ValueError('Use distinct line vertices.')
    a,b=coords[0],coords[-1]
    distance=line.length*factor
    azimuth=math.degrees(math.atan2(b[0]-a[0],b[1]-a[1]))%360 if a!=b else None
    result=dict(lengthM=distance,azimuthDeg=azimuth)
    if body.get('tapeM') not in (None,''):
        tape=finite(body['tapeM'],'Measured distance in meters',.001,1e6)
        if len(coords)!=2:
            raise ValueError('Use exactly two targets to compare a taped span.')
        result.update(tapeM=tape,scaleDifferenceM=distance-tape,scaleDifferencePct=(distance-tape)*100/tape)
    if surface:
        d,points=trace(line,surface['dx'])
        z=maps.samples(ds,surface,points)
        result['profile']=[[float(x)*factor,h] for x,h in zip(d,z)]
        result['validSamples']=sum(h is not None for h in z)
        result['sampleCount']=len(z)
        if z[0] is not None and z[-1] is not None:
            result.update(riseM=z[-1]-z[0],slopePct=(z[-1]-z[0])*100/distance)
        else:
            result.update(riseM=None,slopePct=None)
    return result


def base_plane(poly,p,ds,body):
    mode=body.get('baseMode')
    if mode not in BASES:
        raise ValueError('Choose a horizontal elevation or a plane fitted to the boundary.')
    origin=poly.centroid
    if mode=='constant':
        z=finite(body.get('baseM'),'Base elevation in meters',-13000,20000)
        return dict(method=mode,zM=z,x=origin.x,y=origin.y,slopeE=0.,slopeN=0.)
    _,coords=trace(poly.exterior,max(p['dx'],poly.length/250))
    # Sample along the boundary, ignoring the closing duplicate and any repeated cell.
    unique={}
    for xy in coords[:-1]:
        pixel=maps.to_pixel(p,xy)
        col,row=map(math.floor,pixel)
        unique[col,row]=maps.to_grid(p,(col+.5,row+.5))
    coords=list(unique.values())
    heights=maps.samples(ds,p,coords)
    if len(coords)<3 or any(z is None for z in heights):
        raise ValueError('Boundary plane needs at least three distinct cells and complete elevations around the toe.')
    factor=UNITS[p['frame']['unit']]
    A=np.array([[(x-origin.x)*factor,(y-origin.y)*factor,1.] for x,y in coords])
    params,_,rank,_=np.linalg.lstsq(A,heights,rcond=None)
    if rank<3:
        raise ValueError('Boundary samples cannot define a plane.')
    return dict(method=mode,x=origin.x,y=origin.y,zM=float(params[2]),slopeE=float(params[0]),
                slopeN=float(params[1]),samples=len(heights),fitRmseM=float(np.sqrt(np.mean((A@params-heights)**2))))


def sample_block(ds,p,x,y):
    """Nearest cell containing each requested center. Exclude outside, masks and nonfinite cells."""
    cols=np.floor((x-p['left'])/p['dx']).astype('int64')
    rows=np.floor((p['top']-y)/p['dy']).astype('int64')
    inside=(rows[:,None]>=0)&(rows[:,None]<p['height'])&(cols[None,:]>=0)&(cols[None,:]<p['width'])
    if not inside.any():
        return np.full(inside.shape,np.nan)
    col=np.clip(cols,0,p['width']-1)
    row=np.clip(rows,0,p['height']-1)
    left,top=int(col.min()),int(row.min())
    w,h=int(col.max()-left+1),int(row.max()-top+1)
    if w*h>5_000_000:
        raise ValueError('Surface resolution differs too much. Align grids in GIS first.')
    block=ds.read(1,window=Window(left,top,w,h),masked=True)
    data=physical_block(block,p)
    return np.where(inside,data[np.ix_(row-top,col-left)],np.nan)


def physical_block(block,p):
    return np.where(np.ma.getmaskarray(block),np.nan,maps.physical(block.data,p))


def outline_window(poly,p):
    left,bottom,right,top=poly.bounds
    col0,row0=map(math.floor,maps.to_pixel(p,[left,top]))
    col1,row1=map(math.ceil,maps.to_pixel(p,[right,bottom]))
    if (col1-col0)*(row1-row0)>MAX_CELLS:
        raise ValueError('The outline spans over 30 million cells. Divide it into smaller areas.')
    return col0,row0,col1,row1


def surface_tiles(poly,p,ds,q,other,base):
    """Use the same cell centers and validity rules for totals, maps and exported grids."""
    factor=UNITS[p['frame']['unit']]
    col0,row0,col1,row1=outline_window(poly,p)
    for row in range(row0,row1,384):
        y=p['top']-(np.arange(row,min(row+384,row1))+.5)*p['dy']
        for col in range(col0,col1,384):
            x=p['left']+(np.arange(col,min(col+384,col1))+.5)*p['dx']
            mask=contains_xy(poly,x[None,:],y[:,None])
            inside=int(mask.sum())
            if not inside:
                yield col-col0,row-row0,0,mask,None,None
                continue
            current=sample_block(ds,p,x,y)
            mask&=np.isfinite(current)
            if q:
                previous=sample_block(other,q,x,y)
                mask&=np.isfinite(previous)
            elif base:
                previous=(base['zM']+base['slopeE']*(x[None,:]-base['x'])*factor
                          +base['slopeN']*(y[:,None]-base['y'])*factor)
            z=current[mask]
            delta=z-previous[mask] if q or base else None
            yield col-col0,row-row0,inside,mask,z,delta


def surface_summary(poly,p,ds,q,other,base,limit):
    factor=UNITS[p['frame']['unit']]
    cell=p['dx']*p['dy']*factor**2
    total=valid=above_count=below_count=0
    low=math.inf
    high=-math.inf
    elev_sum=delta_sum=delta_sq=positive=negative=0.
    for _,_,inside,_,z,differences in surface_tiles(poly,p,ds,q,other,base):
        total+=inside
        if z is None or not z.size:
            continue
        valid+=z.size
        low=min(low,float(z.min()))
        high=max(high,float(z.max()))
        elev_sum+=float(z.sum())
        if differences is not None:
            delta_sum+=float(differences.sum())
            delta_sq+=float(differences@differences)
            pos=differences[differences>limit]
            neg=differences[differences< -limit]
            positive+=float(pos.sum())
            negative-=float(neg.sum())
            above_count+=pos.size
            below_count+=neg.size
    if not valid:
        raise ValueError('No valid cell centers in the outline. Check coverage, scale and nodata.')
    result=dict(validCells=valid,totalCells=total,sampledAreaM2=cell*valid,
                coveragePct=100*valid/total,missingCells=total-valid,
                minM=low,maxM=high,meanM=elev_sum/valid)
    if q or base:
        result.update(deltaMeanM=delta_sum/valid,deltaRmsM=math.sqrt(delta_sq/valid),
                      aboveM3=positive*cell,belowM3=negative*cell,netM3=(positive-negative)*cell,
                      ignoredCells=valid-above_count-below_count,thresholdM=limit)
    return result


def identity(p):
    return {k:p[k] for k in ('id','sha256','kind','name','date','frame')}


def shape_family(kind):
    return kind if kind in ('line','point') else 'outline'


def shape_origin(doc,product,body):
    """Reuse only the geometry, never a previous sample, price, base, or control decision."""
    source=lookup(doc['measurements'],body['shapeSource'])
    if source.get('archived'):
        raise ValueError('Restore the archived observation before using its shape.')
    if shape_family(source['kind'])!=shape_family(body.get('kind')):
        raise ValueError('Choose a matching point, line or outline.')
    original=lookup(doc['products'],source['product']['id'])
    if identity(original)!=source['product']:
        raise ValueError('The original map identity changed. Recheck the observation.')
    if (original['source']['type']=='example')!=(product['source']['type']=='example'):
        raise ValueError('Keep practice shapes separate from project maps.')
    maps.check_grid(original,product)
    if original['id']!=product['id'] and not product['frame']['realization']:
        raise ValueError('Declare the same grid realization on both maps before reusing a shape.')
    for coord in source['coordinates']:
        u,v=maps.to_pixel(product,coord)
        if not (-1e-7<=u<=product['width']+1e-7 and -1e-7<=v<=product['height']+1e-7):
            raise ValueError('The entire source shape must fit on the active map.')
    return source,original


def evaluate(body,p,surface,baseline,path,observations,origin=None):
    kind=body.get('kind')
    if kind not in KINDS:
        raise ValueError('Choose a measurement tool.')
    if p['kind']=='plan':
        raise ValueError('Measure on the captured product. Plans are visual references only.')
    coords=grid_input(p,body.get('pixels'))
    factor=UNITS[p['frame']['unit']]
    severity=body.get('severity','note')
    if severity not in ('note','review','urgent'):
        raise ValueError('Choose a field priority.')
    record=dict(id=uuid.uuid4().hex,created=timestamp(),kind=kind,product=identity(p),
                title=clean(body.get('title'),'a title',120,True),description=clean(body.get('description'),'Description',800),
                severity=severity,coordinates=coords)
    if origin:
        # Avoid floating-point drift across repeated grid -> pixel -> grid conversions.
        prior=origin['coordinates']
        same=(len(prior)==len(coords) and
              all(math.dist(a,b)<=1e-7*max(p['dx'],p['dy']) for a,b in zip(prior,coords)))
        if same:
            coords=record['coordinates']=prior
        record['shapeOrigin']=dict(observation=origin['id'],mapSHA256=origin['product']['sha256'],
                                   method='unchanged' if same else 'edited')
    if kind=='point' and (len(coords)!=1 or not maps.contains(p,coords[0])):
        raise ValueError('Choose one location inside the product.')
    if kind=='line' and len(coords)<2:
        raise ValueError('Add at least two points for a line.')
    if kind not in ('point','line') and len(coords)<3:
        raise ValueError('Draw a polygon with at least three vertices.')
    if kind in ('volume','change','stable') and not surface:
        raise ValueError('Select an elevation surface.')
    if baseline and kind not in ('change','stable'):
        raise ValueError('A comparison surface is only used for repeat surveys.')
    if p['kind'] in maps.SURFACES and surface and p['id']!=surface['id']:
        raise ValueError('Use the active elevation grid or open an orthomosaic to sample another surface.')
    with ExitStack() as stack:
        ds=other=None
        if surface:
            maps.check_grid(p,surface)
            maps.require_heights(surface)
            ds=stack.enter_context(maps.open_grid(path(surface)))
            record['surface']=identity(surface)
        if kind=='point':
            result=dict(easting=coords[0][0],northing=coords[0][1])
            if ds:
                result['elevationM']=maps.samples(ds,surface,coords)[0]
        elif kind=='line':
            result=line_measurement(coords,factor,surface,ds,body)
        else:
            polygon=Polygon(coords)
            if not polygon.is_valid or polygon.area==0:
                raise ValueError('The polygon crosses itself or has no area.')
            result=dict(areaM2=polygon.area*factor**2,perimeterM=polygon.length*factor)
            base=None
            limit=0.
            if kind=='volume':
                base=base_plane(polygon,surface,ds,body)
                record['base']=base
            if kind in ('change','stable'):
                if not baseline or surface['sha256']==baseline['sha256'] or surface['kind']!=baseline['kind']:
                    raise ValueError('Choose two distinct surfaces of the same type.')
                maps.check_grid(surface,baseline,True)
                if not surface['date'] or not baseline['date'] or surface['date']<=baseline['date']:
                    raise ValueError('Set flight dates. The reference must be earlier than the current surface.')
                if not surface['frame']['realization']:
                    raise ValueError('Repeat surveys require a declared datum realization.')
                other=stack.enter_context(maps.open_grid(path(baseline)))
                record['baseline']=identity(baseline)
                if kind=='change':
                    stable=lookup(observations,body.get('stable'))
                    if (stable['kind']!='stable' or stable.get('product')!=record['product']
                            or stable.get('surface')!=record['surface']
                            or stable.get('baseline')!=record['baseline'] or stable.get('archived')):
                        raise ValueError('Check unchanged ground for this pair first.')
                    stable_poly=Polygon(stable['coordinates'])
                    if stable_poly.intersection(polygon).area>0:
                        raise ValueError('Draw the change area outside the stable-ground check.')
                    limit=finite(body.get('thresholdM'),'Detection threshold in meters',.0001,100)
                    if stable['result']['deltaRmsM']>limit:
                        raise ValueError('Stable-ground RMS exceeds the detection threshold. Investigate alignment and uncertainty before comparing.')
                    record.update(stableId=stable['id'],stableRmsM=stable['result']['deltaRmsM'],
                                  stableMeanM=stable['result']['deltaMeanM'])
            if surface:
                result.update(surface_summary(polygon,surface,ds,baseline,other,base,limit))
                if kind=='stable':
                    if result['validCells']<4 or result['missingCells']:
                        raise ValueError('Use a stable patch with four or more fully covered cells.')
                    for k in ('aboveM3','belowM3','netM3','thresholdM','ignoredCells'):
                        result.pop(k,None)
            if kind in ('change','volume'):
                if body.get('biasM') not in (None,''):
                    bias=finite(body['biasM'],'Height error to test in meters',0,100)
                    result.update(biasM=bias,sensitivityM3=bias*result['sampledAreaM2'])
                material=clean(body.get('material'),'Material',80)
                if material:
                    record['material']=material
                if body.get('density') not in (None,''):
                    density=finite(body['density'],'Bulk density kg/m³',.001,100000)
                    result.update(densityKgM3=density,aboveMassTonnes=density*result['aboveM3']/1000)
                if body.get('cost') not in (None,''):
                    price=finite(body['cost'],'Unit price USD/m³',0,10000000)
                    result.update(usdPerM3=price,aboveValueUSD=price*result['aboveM3'])
        record['result']=result
        return record


def check_observations(body,product,surface,book,path,history):
    """Direct map readings only. No adjustment, transformation or use of controls in the sample."""
    if body.get('withheld') is not True:
        raise ValueError('Confirm the selected checkpoints were withheld from all fitting and tuning.')
    checks={p['id']:p for p in book['points'] if p['role']=='check'}
    if not checks or body.get('register')!=book['id']:
        raise ValueError('Review the current checkpoint register first.')
    return _differences(body,product,surface,book,path,history,checks)


def reference_observations(body,product,surface,book,path):
    """Explore offsets from third-party or uncertain reference points without asserting independence."""
    if body.get('withheld') is not None or body.get('limits') is not None:
        raise ValueError('A private reference comparison does not assess checkpoint limits or independence.')
    if not book or body.get('register')!=book['id']:
        raise ValueError('Review the current survey register first.')
    if any(p['source'].get('copyOf') for p in (product,surface) if p):
        raise ValueError('Compare reference points in the original capture.')
    refs={p['id']:p for p in book['points'] if p['role']=='reference'}
    if not refs:
        raise ValueError('Use only points assigned the Reference role in Ground control.')
    warnings=['Private reference comparison only. The points may have influenced processing. '
              'Independence and reference accuracy are unverified.']
    result=_differences(body,product,surface,book,path,warnings,refs)
    result.update(kind='reference',sourceHash=book['sourceHash'],scope=(
        'Exploratory map minus reference differences only. Heights use the cell containing the supplied XY. '
        'No independent accuracy assessment. Keep this record out of client reports.'))
    return result


def _differences(body,product,surface,book,path,history,checks):
    if not same_frame(product['frame'],book['frame']):
        details=frame_details(product['frame'],book['frame'])
        raise ValueError(f'Map and survey register disagree on {details}. Check the source records. '
                         'No coordinate conversion was applied.')
    if product['kind']=='plan':
        raise ValueError('Use a measured map or surface to check positions.')
    if product['kind'] in maps.SURFACES and surface and product['id']!=surface['id']:
        raise ValueError('Select the active elevation grid for height-only checks.')
    rows=body.get('picks',[])
    if not isinstance(rows,list) or len(rows)!=len(checks) or set(r.get('id') for r in rows)!=checks.keys():
        raise ValueError('Account for each selected target once. Mark it or give a reason for omission.')
    if surface:
        maps.check_grid(product,surface)
        maps.require_heights(surface)
        if not same_frame(surface['frame'],book['frame'],True):
            details=frame_details(surface['frame'],book['frame'],True)
            raise ValueError(f'Vertical comparison unavailable. Surface and register differ or lack {details}. '
                             'Use the orthomosaic for horizontal checks.')
    elif product['kind']!='ortho':
        raise ValueError('Select a surface for height checks.')
    output=[]
    with ExitStack() as stack:
        image=stack.enter_context(maps.open_grid(path(product))) if product['kind']=='ortho' else None
        heights=stack.enter_context(maps.open_grid(path(surface))) if surface else None
        for obs in rows:
            p=checks[obs['id']]
            coord=[p['x'],p['y']]
            row=dict(id=p['id'],refE=p['x'],refN=p['y'],refZ=p['z'],horizontal=p['horizontal'],vertical=p['vertSigma'])
            if obs.get('pixel') is not None:
                if image is None:
                    raise ValueError('Use the orthomosaic to identify horizontal target centers.')
                x,y=grid_input(product,[obs['pixel']])[0]
                if not maps.contains(product,[x,y]):
                    raise ValueError('Choose a visible target inside the orthomosaic.')
                col,r=map(math.floor,obs['pixel'])
                if not image.dataset_mask(window=((r,r+1),(col,col+1)))[0,0]:
                    raise ValueError(f"{p['id']} lies in an empty pixel. Mark a visible target or omit it.")
                f=UNITS[product['frame']['unit']]
                row.update(pixel=obs['pixel'],observedE=x,observedN=y,dx=(x-p['x'])*f,dy=(y-p['y'])*f)
                row.update(checkerboard.method(obs,list(map(float,obs['pixel'])),.5,product))
                row['horizontalError']=math.hypot(row['dx'],row['dy'])
            elif image:
                row['omitted']=clean(obs.get('reason'),f"why {p['id']} could not be located",160,True)
            if heights and p['z'] is not None:
                height=maps.samples(heights,surface,[coord])[0]
                if height is None:
                    row['noHeight']='No valid surface cell at surveyed location'
                else:
                    row.update(observedZM=height, dz=height-p['z']*UNITS[book['frame']['zUnit']])
            elif heights:
                row['noHeight']='Reference height missing'
            output.append(row)
    from residuals import assess
    limits=assess(body.get('limits'),output,image is not None,heights is not None)
    scores=stats(output)
    if not (scores['nHorizontal'] or scores['nVertical']):
        raise ValueError('No valid observations. Resolve coverage or references before recording a check.')
    return dict(id=uuid.uuid4().hex,created=timestamp(),product=identity(product),
                surface=identity(surface) if surface else None,register=book['id'],reference=book['frame'],
                reviewer=clean(body.get('reviewer'),'reviewer',80,True),rows=output,stats=scores,limits=limits,
                warnings=list(dict.fromkeys([*history,*book['warnings']])),
                scope='Sample differences only. Positive values are map minus reference. '
                      'Elevations use the cell containing surveyed XY. Reference uncertainty is not subtracted. '
                      'Limited or clustered checkpoints cannot verify the full map.')
