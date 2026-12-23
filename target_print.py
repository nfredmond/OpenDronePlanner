"""Vector checkerboards at physical size. Coordinates and observations never enter the file."""
import math

from acquisition import finite,valid_mark

PAPER={'letter':(215.9,279.4),'a4':(210.,297.)}
POINTS=72/25.4
BORDER=18.
BLEED=3.


def layout(body):
    size=finite(body.get('widthCm'),'Target width (cm)',10,400)*10
    ids=body.get('marks')
    if not isinstance(ids,list) or not 1<=len(ids)<=100:
        raise ValueError('Choose between 1 and 100 targets.')
    if len(set(valid_mark(v).casefold() for v in ids))!=len(ids):
        raise ValueError('Use unique target IDs.')
    board=size+2*BORDER
    paper=body.get('paper')
    if paper=='shop':
        width=height=board
        cols=rows=1
    elif isinstance(paper,str) and paper in PAPER:
        width,height=PAPER[paper]
        cols=math.ceil(board/(width-2*(10+BLEED)))
        rows=math.ceil(board/(height-2*(20+BLEED)))
    else:
        raise ValueError('Choose Letter, A4 or full size.')
    return dict(paper=paper,width=width,height=height,marks=ids,side=size,board=board,
                columns=cols,rows=rows,pages=cols*rows*len(ids),outline=body.get('outline') is True)


def number(value):
    return f'{value:.7f}'.rstrip('0').rstrip('.') or '0'


def page(plan,mark,row,col):
    w,h=plan['width'],plan['height']
    cw,ch=plan['board']/plan['columns'],plan['board']/plan['rows']
    ox,oy=(w-cw)/2,(h-ch)/2
    cmds=[f'q {number(POINTS)} 0 0 {number(POINTS)} 0 0 cm','0 g 0 G']
    def line(x,y,u,v,thick=.2):
        cmds.append(f'{number(thick)} w {number(x)} {number(y)} m {number(u)} {number(v)} l S')
    def label(x,y,value,size=3.15):
        cmds.append(f'BT /F1 {number(size)} Tf {number(x)} {number(y)} Td ({value}) Tj ET')
    def ruler(x,y,length=100):
        line(x,y,x+length,y,.32)
        for i in range(1+length//10):
            ticks=2 if i%5==0 else 1
            line(x+i*10,y-ticks,x+i*10,y+ticks)
    if plan['paper']!='shop':
        label(11,h-12.5,mark+'   /   '+number(plan['side'])+' mm',3.6)
        label(w-75,h-12.5,f"Row {row+1} of {plan['rows']}    Column {col+1} of {plan['columns']}")
        label(11,11,'Print at 100%  /  Trim at marks',3.1)
        ruler(w-112,12)
        label(w-72,15,'100 mm',2.8)
        # Each central rectangle is a disjoint part of the design. Extra bleed
        # gives room for an overlapping seam if the operator prefers one.
        for x,dx in ((ox,-1),(w-ox,1)):
            for y,dy in ((oy,-1),(h-oy,1)):
                line(x+dx*(BLEED+.3),y,x+dx*(BLEED+3),y)
                line(x,y+dy*(BLEED+.3),x,y+dy*(BLEED+3))
    cmds.append('q '+' '.join(number(v) for v in (ox-BLEED,oy-BLEED,cw+2*BLEED,ch+2*BLEED))+' re W n')
    bx,by=ox-col*cw,oy-(plan['rows']-row-1)*ch
    cmds.append(f'1 0 0 1 {number(bx)} {number(by)} cm')
    b,half=BORDER,plan['side']/2
    font=min(8.,plan['side']/len(mark))
    label(b,plan['board']-11,mark,font)
    label(b,7,number(plan['side'])+' mm square',3.5)
    if plan['paper']=='shop' and plan['side']<165:
        # Leave space for the width label on the smallest permitted page.
        ruler(plan['board']-b-50,8,50)
        label(plan['board']-b-32,11,'50 mm',2.7)
    elif plan['paper']=='shop':
        ruler(plan['board']-b-100,8)
        label(plan['board']-b-57,11,'100 mm',2.7)
    for x,y in ((b,b+half),(b+half,b)):
        op='S' if plan['outline'] else 'f'
        cmds.append('.23 w '+' '.join(number(v) for v in (x,y,half,half))+' re '+op)
        if plan['outline']:
            label(x+half/2-8,y+half/2,'FILL BLACK',2.6)
    cmds.append('Q Q')
    return '\n'.join(cmds).encode('ascii')


def render(plan):
    """Build a simple, uncompressed, script-free PDF with a shared standard font."""
    if plan['pages']>250:
        raise ValueError('Choose fewer targets per PDF, or use full-size sheets for a print shop.')
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'',
             b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>']
    refs=[]
    box=' '.join(number(v*POINTS) for v in (plan['width'],plan['height']))
    for mark in plan['marks']:
        for row in range(plan['rows']):
            for col in range(plan['columns']):
                data=page(plan,mark,row,col)
                objects.append(f'<< /Length {len(data)} >>\nstream\n'.encode()+data+b'\nendstream')
                refs.append(f'{len(objects)+1} 0 R')
                objects.append((f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {box}] '
                    f'/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>').encode())
    objects[1]=f"<< /Type /Pages /Count {len(refs)} /Kids [{' '.join(refs)}] >>".encode()
    pdf=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets=[]
    for i,obj in enumerate(objects,1):
        offsets.append(len(pdf))
        pdf.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
    start=len(pdf)
    count=len(objects)+1
    pdf.extend(f'xref\n0 {count}\n0000000000 65535 f \n'.encode())
    for offset in offsets:
        pdf.extend(f'{offset:010d} 00000 n \n'.encode())
    pdf.extend(f'trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return bytes(pdf)
