"""Generate the fictional, local practice yard. Never submit this illustration for reconstruction."""
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import rasterio
from rasterio.transform import from_origin

FRAME = dict(realization='Synthetic WGS 84 test grid',epoch=2026.0,vertical='local',zUnit='m',
             verticalName='Fictional yard benchmark')
WIDTH, HEIGHT = 1536, 1024
LEFT, TOP, DX = 500000, 4250100, .1
TARGETS = [('A1',226,181,'Northwest entrance'),('A2',1288,184,'Northeast corner'),
           ('B1',308,836,'Southwest pad'),('B2',1262,828,'Southeast exit')]


def surfaces():
    y,x=np.mgrid[0:HEIGHT,0:WIDTH].astype('float32')
    slab = 101.25 + .0004*x - .0006*y
    def heap(cx,cy,rx,ry,height):
        a=(x-cx)/rx
        b=(y-cy)/ry
        angle=np.arctan2(b,a)
        r=np.hypot(a,b)*(1+.067*np.sin(3*angle)+.025*np.cos(7*angle))
        return np.maximum(0, (1-r))*height
    first=heap(515,428,204,172,10.5)
    second=heap(1022,444,168,132,6.3)
    third=heap(940,739,115,80,3.6)
    current=slab+first+second+third
    prior=slab+first*.69+second*1.34+third*.32
    return prior,current,first,second,third


def illustration(arrays, earlier=False):
    _,z,a,b,c=arrays
    if earlier:
        z=arrays[0]
    rng=np.random.default_rng(127)
    size=WIDTH,HEIGHT
    def texture(scale):
        noise=rng.normal(128,26,(HEIGHT//scale,WIDTH//scale)).clip(0,255).astype('uint8')
        return np.asarray(Image.fromarray(noise).resize(size,Image.Resampling.BILINEAR)).astype('float32')-128
    img=Image.new('RGB',size,(82,113,78))
    draw=ImageDraw.Draw(img)
    draw.polygon([(0,47),(1322,75),(1470,78),(1448,958),(1240,982),(86,935),(0,809)],fill=(128,130,116))
    draw.polygon([(102,100),(1358,114),(1342,906),(147,875)], fill=(174,167,145))
    for i in range(20):
        x=int(rng.integers(0,WIDTH))
        draw.line([(x,112),(x-12,903)],(165,154,137),width=2)
    # Service lane, striped centerline and barrier.
    for path in [[(-25,515),(133,514),(161,779),(243,920),(1210,955),(1452,854),(1458,-2)]]:
        draw.line(path,(112,110,101),width=122,joint='curve')
        draw.line(path,(80,87,86),width=95,joint='curve')
    for y in range(12,860,66):
        draw.line([(1458,y),(1458,y+31)],(204,185,126),width=3)
    for i in range(55):
        x=int(rng.integers(100,1300))
        y=int(rng.integers(104,870))
        rad=int(rng.integers(48,302))
        start=int(rng.integers(360))
        for shift in (0,18):
            r=rad+shift
            draw.arc((x-r,y-r,x+r,y+r),start,start+36,(158,148,131),width=3)
    # A screened stockpile yard as seen from above.
    for x0,y0,x1,y1 in ((284,212,753,664),(810,254,1238,623),(797,624,1111,846)):
        wall=[(x0,y1),(x0,y0),(x1,y0),(x1,y1)]
        draw.line([(x+5,y+7) for x,y in wall],(115,109,96),width=11)
        draw.line(wall,(215,210,194),width=8)
        for x in range(x0,x1,31):
            draw.line([(x,y0-4),(x,y0+4)],(103,105,107),width=1)
    trucks=((1154,727),(1307,431),(253,715)) if earlier else ((1131,699),(1182,706),(1307,376),(253,576),(253,426))
    for x,y in trucks:
        draw.rectangle((x-19,y-54,x+23,y+57),fill=(90,86,76))
        draw.rectangle((x-18,y-56,x+17,y+49),fill=(214,166,71),outline=(66,76,73),width=3)
        draw.rectangle((x-14,y-51,x+12,y-29),fill=(233,232,218))
        draw.rectangle((x-13,y-27,x+12,y-21),fill=(39,64,73))
        draw.rectangle((x-12,y-14,x+12,y+42),fill=(125,112,94))
    for i in range(410):
        x=int(rng.integers(WIDTH));y=int(rng.integers(HEIGHT))
        if (139<x<1510 and 49<y<973) or (437<y<585):
            continue
        r=int(rng.integers(7,32))
        draw.ellipse((x-r+10,y-r+8,x+r+12,y+r+14),(55,65,55))
        color=rng.integers(70,121)
        draw.ellipse((x-r,y-r,x+r,y+r),(int(color)-9,int(color)+19,int(color)-21))
        draw.arc((x-r,y-r,x+r,y+r),195,300,(134,153,103),width=4)
    img=np.array(img,dtype='float32')
    gy,gx=np.gradient(z)
    shade=(gx*.95+gy*.8)*760
    surface=texture(1)*.57+texture(7)*.33+texture(61)*.18
    for pile,tone in [(a,[157,148,131]),(b,[171,141,103]),(c,[133,135,134])]:
        mask=pile>0
        img[mask]=tone+shade[mask,None]+surface[mask,None]*.4
    img+=surface[:,:,None]*.64
    image=Image.fromarray(np.clip(img,0,255).astype('uint8')).filter(ImageFilter.GaussianBlur(.44))
    draw=ImageDraw.Draw(image)
    for _,x,y,_ in TARGETS:
        draw.ellipse((x-25,y-25,x+25,y+25),outline='#ffa83a',width=4)
        draw.rectangle((x-15,y-15,x+14,y+14),'#fff')
        draw.rectangle((x-15,y-15,x-1,y-1),'#112535')
        draw.rectangle((x,y,x+14,y+14),'#112535')
    return image


def write(path,array):
    with rasterio.open(path,'w',driver='GTiff',crs='EPSG:32610',transform=from_origin(LEFT,TOP,DX,DX),
                       height=HEIGHT,width=WIDTH,count=len(array),dtype=array.dtype,
                       compress='deflate',predictor=3 if array.dtype.kind=='f' else 2,tiled=True) as ds:
        ds.write(array)
        ds.update_tags(description='SYNTHETIC practice illustration. No aircraft, field or survey observations.')


def make(atlas):
    """Make an isolated synthetic capture. No media, flight plan, engine task or hardware."""
    c=atlas.owner.create(dict(name='Practice yard · Synthetic'),practice=True)
    cid=c['id']
    arrays=surfaces()
    rows='id,easting,northing,elevation,role,method,description\n'
    for i,(name,x,y,description) in enumerate(TARGETS):
        e=LEFT+DX*x+[.04,-.03,.01,.06][i]
        n=TOP-DX*y+[-.02,.03,.02,-.04][i]
        z=float(arrays[1][y,x])+[.02,-.04,.05,.08][i]
        rows+=f'{name},{e:.3f},{n:.3f},{z:.3f},check,example,{description}\n'
    form=dict(id=cid,csv=rows,frame=dict(**FRAME,epsg=32610,unit='m'),method='example',
              source='Synthetic practice yard. These intentional offsets are fictional.')
    book=atlas.owner.field.command('preview',form)
    atlas.owner.field.command('import',dict(**form,preview=book['id']))
    with tempfile.TemporaryDirectory(dir=atlas.folder(cid).parent) as staging:
        def add(name,kind,arr,day='2026-04-18'):
            path=Path(staging)/'synthetic.tif'
            write(path,arr)
            product=atlas.add(cid,path,dict(kind=kind,frame=FRAME,name=name,date=day),dict(type='example'))
            return product['id']
        base=add('Practice yard · Illustrated map','ortho',np.moveaxis(np.array(illustration(arrays)),2,0))
        surface=add('April · Synthetic surface','dsm',arrays[1][None,:,:])
        earlier=add('March · Synthetic surface','dsm',arrays[0][None,:,:],'2026-03-16')
        add('March · Illustrated map','ortho',np.moveaxis(np.array(illustration(arrays,True)),2,0),'2026-03-16')
    def record(kind,title,pixels,**args):
        return atlas.record('measure',dict(id=cid,revision=atlas.read(cid)['revision'],product=base,
                            surface=surface,kind=kind,title=title,pixels=pixels,**args))['observation']['id']
    record('line','Profile across both piles',[[245,457],[1222,456]])
    record('volume','West pile',[[299,238],[738,238],[738,648],[299,648]],
           baseMode='boundary',biasM=.05,material='Synthetic aggregate')
    stable=record('stable','Unchanged pad',[[349,714],[612,714],[612,815],[349,815]],baseline=earlier)
    record('change','East pile · March to April',[[826,280],[1210,280],[1210,590],[826,590]],
           baseline=earlier,stable=stable,thresholdM=.12,biasM=.04)
    return dict(id=cid,product=base)
