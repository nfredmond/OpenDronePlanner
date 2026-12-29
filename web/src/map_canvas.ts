import {binary,cross,PixelView,type Rect,type XY} from './workspace';
import {toGrid,toPixel,type Product,type Observation,type Pick} from './map_types';

type Badge={id:string;x:number;y:number;width:number};
const painted=new WeakMap<PixelView,Badge[]>();

function drawGeometry(ctx:CanvasRenderingContext2D,view:PixelView,xy:XY[],polygon:boolean,color:string,
                             label:string,selected:boolean,badges:Badge[],id=''){
 if(!xy.length)return;
 const trace=xy.map(p=>view.screen(p));
 ctx.save();ctx.lineJoin='round';ctx.lineCap='round';
 ctx.beginPath();trace.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
 if(polygon&&trace.length>2){ctx.closePath();ctx.fillStyle=color+(selected?'3a':'19');ctx.fill();}
 const width=selected?3:2;
 ctx.strokeStyle='#112535cf';ctx.lineWidth=width+2.5;ctx.stroke();
 ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
 if(selected)for(const [x,y] of trace){
    ctx.beginPath();ctx.arc(x,y,4,0,2*Math.PI);ctx.fillStyle='#fff';ctx.fill();ctx.lineWidth=2;ctx.strokeStyle='#143346';ctx.stroke();
 }
 const [x,y]=trace[0];
 if(label){
   ctx.font='600 12px system-ui';const w=ctx.measureText(label).width+17;
   const [width,height]=view.size;
   if(x<0||x>width||y<0||y>height){ctx.restore();return;}
   const shifts=[0,-26,30,-52,56,-78,82];
   const dy=shifts.find(d=>y+d>=26&&y+d<=height&&
      !badges.some(b=>Math.abs(b.x-x)<(b.width+w)/2+3&&Math.abs(b.y-(y+d-15))<25))??0;
   badges.push({id,x,y:y+dy-15,width:w});
   if(dy){
     ctx.strokeStyle='#112f40';ctx.lineWidth=1;
     ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y+dy-15);ctx.stroke();
     ctx.translate(0,dy);
   }
   ctx.fillStyle=selected?'#00695e':'#112f40';ctx.strokeStyle='white';ctx.lineWidth=1;
   ctx.beginPath();ctx.roundRect(x-w/2,y-26,w,22,5);ctx.fill();ctx.stroke();ctx.fillStyle='white';ctx.textAlign='center';ctx.fillText(label,x,y-11);
 }
 ctx.restore();
}

export function drawScale(ctx:CanvasRenderingContext2D,v:PixelView,p:Product){
 const mPerPixel=p.resolution/v.zoom;
 if(!Number.isFinite(mPerPixel)||mPerPixel<=0)return;
 const max=mPerPixel*Math.min(128,v.size[0]*.26);
 const base=10**Math.floor(Math.log10(max));
 const length=[5,2,1].map(f=>base*f).find(f=>f<=max)??base;
 const w=length/mPerPixel;
 const label=length<1?+(length*100).toPrecision(3)+' cm':length>=1000?+(length/1000).toPrecision(3)+' km':+length.toPrecision(3)+' m';
 ctx.save();ctx.translate(v.size[0]-w-27,v.size[1]-18);ctx.fillStyle='#102b3dea';
 ctx.beginPath();ctx.roundRect(-10,-25,w+20,34,5);ctx.fill();
 ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(0,-4);ctx.lineTo(0,0);ctx.lineTo(w,0);ctx.lineTo(w,-4);ctx.stroke();
 ctx.font='600 12px system-ui';ctx.fillStyle='white';ctx.textAlign='center';ctx.fillText(label,w/2,-8);ctx.restore();
}

/** Prefer a number, then the closest edge, then the smallest enclosed observation. */
export function hitTest(v:PixelView,p:Product,rows:Observation[],pos:XY){
 const [x,y]=v.screen(pos);
 const badges=painted.get(v)||[];
 for(let i=badges.length-1;i>=0;i--){
   const b=badges[i];
   if(Math.abs(b.x-x)<=b.width/2+2&&Math.abs(b.y-y)<=12)return b.id;
 }
 let edge='',inside='',best=8,area=Infinity;
 for(const row of rows){
   const poly=row.kind!=='line'&&row.kind!=='point';
   const vertices=row.coordinates.map(q=>v.screen(toPixel(p,q)));
   let enclosed=false;
   for(let i=0;i<vertices.length;i++){
     const [a,b]=vertices[i],[c,d]=vertices[poly?(i+1)%vertices.length:Math.min(i+1,vertices.length-1)];
     const dx=c-a,dy=d-b;
     const u=Math.max(0,Math.min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy||1)));
     const distance=Math.hypot(x-a-u*dx,y-b-u*dy);
     if(distance<=best){best=distance;edge=row.id;}
     if(poly&&(b>y)!==(d>y)&&x<a+dx*(y-b)/dy)enclosed=!enclosed;
   }
   const size=row.result.areaM2;
   if(enclosed&&typeof size==='number'&&size<=area){area=size;inside=row.id;}
 }
 return edge||inside;
}

export function plot(ctx:CanvasRenderingContext2D,v:PixelView,p:Product,rows:Observation[],selected:string,points:XY[],type:string,picks:Pick[],highlight?:XY){
 const badges:Badge[]=[];
 painted.set(v,badges);
 rows.forEach((r,i)=>drawGeometry(ctx,v,r.coordinates.map(xy=>toPixel(p,xy)),!['point','line'].includes(r.kind),
                 r.id===selected?'#ffda72':r.severity==='urgent'?'#ff9971':'#72f4da',
                 (i+1)+(r.id===selected?' · '+r.title.slice(0,32):''),r.id===selected,badges,r.id));
 drawGeometry(ctx,v,points,!['point','line'].includes(type),'#ffdc70','',true,badges);
 if(points.length===1&&type==='point')cross(ctx,...v.screen(points[0]),'','#ffda72');
 for(const pick of picks)if(pick.pixel)cross(ctx,...v.screen(pick.pixel),pick.id,'#9dd3ff');
 if(highlight)cross(ctx,...v.screen(highlight),'','#ffe28a');
 drawScale(ctx,v,p);
}

type Tile={rect:Rect;bitmap:ImageBitmap};
/** Draw the overlay in the main product's grid. Never stretch one survey to another's footprint. */
export class CompareLayer{
 private request=new AbortController();
 private tile?:Tile;
 private timer?:ReturnType<typeof setTimeout>;
 private refinement?:AbortController;
 private detail?:Tile;
 swipe=true;
 value=50;
 constructor(private cid:string,private p:Product,public other:Product,private view:PixelView,
     private error:(e:unknown)=>void){void this.load();}
 private async load(rect?:Rect,signal=this.request.signal){
   const q=this.other;
   try{
    const bitmap=await createImageBitmap(await binary('maps/preview',{id:this.cid,product:q.id,window:rect},signal));
    if(signal.aborted){bitmap.close();return;}
    if(!rect){this.tile={bitmap,rect:[0,0,q.width,q.height]};this.changed();}
    else {this.detail?.bitmap.close();this.detail={rect,bitmap};}
    this.view.paint();
   }catch(e){if(!signal.aborted)this.error(e);}
 }
 changed(){
   clearTimeout(this.timer);this.refinement?.abort();
   const q=this.other;
   if(!this.tile||Math.max(q.width,q.height)<=1900)return;
   const [a,b,c,d]=this.view.window();
   const [x,y]=toPixel(q,toGrid(this.p,[a,b])),[r,s]=toPixel(q,toGrid(this.p,[c,d]));
   const rect:Rect=[Math.max(0,Math.floor(x)),Math.max(0,Math.floor(y)),Math.min(q.width,Math.ceil(r)),Math.min(q.height,Math.ceil(s))];
   if(rect[2]<=rect[0]||rect[3]<=rect[1])return;
   this.timer=setTimeout(()=>{this.refinement=new AbortController();void this.load(rect,this.refinement.signal);},180);
 }
 draw(ctx:CanvasRenderingContext2D){
   if(!this.tile)return;
   const v=this.view,q=this.other,[w,h]=v.size,x=w*this.value/100;
   const convert=(xy:XY)=>v.screen(toPixel(this.p,toGrid(q,xy)));
   ctx.save();
   if(this.swipe){ctx.beginPath();ctx.rect(0,0,x,h);ctx.clip();}else ctx.globalAlpha=this.value/100;
   for(const tile of [this.tile,this.detail]){
     if(!tile)continue;
     const [a,b,c,d]=tile.rect;
     const [l,t]=convert([a,b]),[r,s]=convert([c,d]);
     ctx.save();
     if(tile===this.tile&&this.detail){
       const [cx,cy,cr,cb]=this.detail.rect,[dl,dt]=convert([cx,cy]),[dr,db]=convert([cr,cb]);
       ctx.beginPath();ctx.rect(0,0,w,h);ctx.rect(dl,dt,dr-dl,db-dt);ctx.clip('evenodd');
     }
     ctx.drawImage(tile.bitmap,l,t,r-l,s-t);ctx.restore();
   }
   ctx.restore();
   if(this.swipe){
     ctx.save();ctx.strokeStyle='#fff';ctx.lineWidth=2;
     ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,h);ctx.stroke();
     ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(x,h/2,15,0,Math.PI*2);ctx.fill();
     ctx.font='bold 17px system-ui';ctx.textAlign='center';ctx.fillStyle='#112f40';ctx.fillText('↔',x,h/2+5);ctx.restore();
   }
 }
 clear(){this.request.abort();this.refinement?.abort();clearTimeout(this.timer);this.tile?.bitmap.close();this.detail?.bitmap.close();}
}
