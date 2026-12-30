/** A north-up sample grid. Only camera positions with a known model are shown. */
import { PixelView, type XY } from './workspace';

export type View = [number, number, number, number|string];
export type Cell = { row:number; column:number };
export type Spot = Cell & { views:number; samples:number; empty:number; location?:XY };
export type Layer = {
  views:View[]; repeated:number; regions:number; spots:Spot[];
  empty:number; below:number; peak:number; counts:string;
};
type Grid = {
  left:number; top:number; columns:number; rows:number; cellM:number;
  areaM2:number; samples:number; outlines:XY[][];
};
type Yard = {
  extent:[number,number,number,number]; image?:string;
  passes:{ start:XY; end:XY; missing:boolean }[]; skipped:number;
  gsd:number; speedLimit:number; shortestStepM:number; interval:number; width:number; depth:number;
};
export type Review = {
  model:'practice'|'photos'|'plan'; minimum:number; grid:Grid; current:Layer; mergeM:number;
  baseline?:Layer; lost?:number; gained?:number; practice?:Yard;
  omitted?:number; terrain?:boolean; outline?:'temporary'|'linked';
  agl?:number; diagonal?:number; cmPerPixel?:number; decoded?:number; ineligible?:number;
  reduced?:number; tiltExcluded?:number;
};

const outside=65535;
const colors=[[201,60,38],[255,188,64],[33,172,161],[17,104,135]];

function surface(grid:Grid,layer:Layer,min:number,practice:boolean){
  const raw=atob(layer.counts);
  if(raw.length!==2*grid.columns*grid.rows)throw Error('The coverage grid is incomplete. Try again.');
  const counts=new Uint16Array(raw.length/2);
  const bitmap=document.createElement('canvas');
  bitmap.width=grid.columns;
  bitmap.height=grid.rows;
  const ctx=bitmap.getContext('2d')!;
  const image=ctx.createImageData(grid.columns,grid.rows);
  for(let i=0;i<counts.length;i++){
    const n=counts[i]=raw.charCodeAt(2*i)+256*raw.charCodeAt(2*i+1);
    if(n===outside)continue;
    const color=colors[n===0?0:n<min?1:n<2*min?2:3];
    image.data.set(color,i*4);
    image.data[i*4+3]=practice?(n<min?208:111):226;
  }
  ctx.putImageData(image,0,0);
  return {bitmap,counts};
}

export function camerasByDistance(grid:Grid,at:Cell,layer:Layer){
  const x=grid.left+(at.column+.5)*grid.cellM,y=grid.top-(at.row+.5)*grid.cellM;
  return layer.views.map(view=>({view,dist:Math.hypot(view[0]-x,view[1]-y)}))
    .sort((a,b)=>a.dist-b.dist);
}

function label(ctx:CanvasRenderingContext2D,x:number,y:number,value:string){
  ctx.font='600 12px system-ui';
  const w=ctx.measureText(value).width+16;
  ctx.fillStyle='#09293fee';ctx.beginPath();ctx.roundRect(x-w/2,y-12,w,24,5);ctx.fill();
  ctx.fillStyle='#fff';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(value,x,y);
}

/** Use the map workspace's pan, zoom, high-DPI and keyboard controls.
 * The logical image is one pixel per sample. The illustration sits behind it. */
export class CoverageMap {
  private view:PixelView;
  private pad:number;
  private grid:Grid;
  private data:Review;
  private selected:Cell|null=null;
  private camera?:View;
  private current:ReturnType<typeof surface>;
  private baseline?:ReturnType<typeof surface>;
  private yard?:HTMLImageElement;
  before=false;
  centers=true;
  shading=true;
  constructor(host:HTMLElement,data:Review,background:HTMLImageElement|undefined,
              private select:(at:Cell|null)=>void,private hint:(value:string)=>void){
    this.data=data;
    this.grid=data.grid;
    this.pad=data.practice?45:15;
    this.current=surface(this.grid,data.current,data.minimum,!!data.practice);
    if(data.baseline)this.baseline=surface(this.grid,data.baseline,data.minimum,!!data.practice);
    this.yard=background;
    // A transparent base keeps all sampling in the original grid even as the overlay changes.
    const clear=new Promise<Blob>((resolve,reject)=>{
      const c=document.createElement('canvas');
      c.width=1;c.height=1;
      c.toBlob(b=>b?resolve(b):reject(Error('Map unavailable.')));
    });
    this.view=new PixelView(host,this.grid.columns+this.pad*2,this.grid.rows+this.pad*2,
      ()=>clear,'Estimated views in the survey area');
    this.view.draw=ctx=>this.draw(ctx);
    this.view.pick=pos=>this.choose(this.cell(pos));
    this.view.move=pos=>{
      const hit=pos&&this.cell(pos);
      this.hint(hit?this.description(hit):'');
    };
    this.view.onerror=()=>this.hint('Unable to draw the map.');
    this.view.paint();
  }
  update(data:Review){
    this.data=data;
    this.grid=data.grid;
    this.current=surface(this.grid,data.current,data.minimum,!!data.practice);
    this.baseline=data.baseline?surface(this.grid,data.baseline,data.minimum,!!data.practice):undefined;
    if(!this.baseline)this.before=false;
    this.selected=null;this.camera=undefined;
    this.paint();
  }
  private point([x,y]:XY):XY{
    return this.view.screen([this.pad+(x-this.grid.left)/this.grid.cellM,
                             this.pad+(this.grid.top-y)/this.grid.cellM]);
  }
  private center(at:Cell):XY{
    return [this.pad+at.column+.5,this.pad+at.row+.5];
  }
  private cell([x,y]:XY){
    const column=Math.floor(x)-this.pad,row=Math.floor(y)-this.pad;
    if(column<0||row<0||column>=this.grid.columns||row>=this.grid.rows||
      this.current.counts[row*this.grid.columns+column]===outside)return null;
    return {column,row};
  }
  description(at:Cell){
    const i=at.row*this.grid.columns+at.column;
    const n=(this.before?this.baseline!:this.current).counts[i];
    return n.toLocaleString()+' central '+(n===1?'view':'views');
  }
  choose(at:Cell|null,focus=false){
    this.selected=at;
    this.camera=undefined;
    if(at&&focus){
      const p=this.center(at);
      const [x,y]=this.view.screen(p);
      const [w,h]=this.view.size;
      if(x<40||x>w-40||y<40||y>h-40)this.view.focus(p,this.view.zoom);
    }
    this.paint();
    this.select(at);
  }
  highlight(camera?:View){this.camera=camera;this.paint();}
  paint(){this.view.paint();}
  fit(){this.view.fit();}
  destroy(){this.view.destroy();}
  private draw(ctx:CanvasRenderingContext2D){
    const {view,grid,pad,data}=this;
    const layer=this.before?data.baseline!:data.current;
    const raster=this.before?this.baseline!:this.current;
    const [left,top]=view.screen([pad,pad]);
    const [w,h]=view.size;
    const pixels=view.zoom/grid.cellM;
    if(data.practice&&this.yard){
      const [a,b,c,d]=data.practice.extent;
      const [x,y]=this.point([a,d]);
      ctx.drawImage(this.yard,x,y,(c-a)*pixels,(d-b)*pixels);
    }
    if(this.shading){
      ctx.save();
      ctx.imageSmoothingEnabled=false;
      ctx.drawImage(raster.bitmap,left,top,grid.columns*view.zoom,grid.rows*view.zoom);
      ctx.restore();
    }
    ctx.beginPath();
    for(const ring of grid.outlines){
      ring.forEach((p,i)=>i?ctx.lineTo(...this.point(p)):ctx.moveTo(...this.point(p)));
      ctx.closePath();
    }
    ctx.strokeStyle='#0b3249';ctx.lineWidth=4;ctx.stroke();
    ctx.strokeStyle='#f3fcfe';ctx.lineWidth=1.7;ctx.stroke();
    if(this.centers){
      if(data.practice)for(const line of data.practice.passes){
        const missing=!this.before&&line.missing;
        ctx.strokeStyle=missing?'#fff3c6':'#f5ffffa6';
        ctx.setLineDash(missing?[7,6]:[]);ctx.lineWidth=missing?2:1;
        ctx.beginPath();ctx.moveTo(...this.point(line.start));ctx.lineTo(...this.point(line.end));ctx.stroke();
      }
      ctx.setLineDash([]);
      const dot=Math.max(1.2,Math.min(3.4,Math.sqrt(w*h/Math.max(1,layer.views.length))*.073));
      ctx.fillStyle='#0a3043';ctx.strokeStyle='#efffff';ctx.lineWidth=dot>2?1.2:.8;
      ctx.beginPath();
      for(const [e,n] of layer.views){
        const [x,y]=this.point([e,n]);
        if(x< -5||y< -5||x>w+5||y>h+5)continue;
        ctx.moveTo(x+dot,y);ctx.arc(x,y,dot,0,Math.PI*2);
      }
      ctx.fill();ctx.stroke();
    }
    if(this.camera){
      const [x,y]=this.point([this.camera[0],this.camera[1]]);
      ctx.beginPath();ctx.arc(x,y,this.camera[2]*pixels,0,2*Math.PI);
      ctx.fillStyle='#ffffff26';ctx.fill();ctx.lineWidth=3;ctx.strokeStyle='#0e2e44';ctx.stroke();
      ctx.lineWidth=1.4;ctx.strokeStyle='#fff';ctx.stroke();
      ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(x,y,5,0,2*Math.PI);ctx.fill();
    }
    const labels:XY[]=[];
    layer.spots.slice(0,10).forEach((spot,i)=>{
      if(this.selected&&spot.row===this.selected.row&&spot.column===this.selected.column)return;
      const [x,y]=view.screen(this.center(spot));
      if(x<15||x>w-15||y<15||y>h-15||labels.some(([u,v])=>Math.hypot(x-u,y-v)<36))return;
      labels.push([x,y]);
      ctx.beginPath();ctx.arc(x,y,11,0,Math.PI*2);ctx.fillStyle='#13394e';ctx.fill();
      ctx.strokeStyle='white';ctx.lineWidth=1.75;ctx.stroke();
      ctx.fillStyle='white';ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 12px system-ui';
      ctx.fillText(String(i+1),x,y);
    });
    if(this.selected){
      const [x,y]=view.screen(this.center(this.selected));
      ctx.beginPath();ctx.arc(x,y,8,0,Math.PI*2);
      ctx.lineWidth=5;ctx.strokeStyle='#112f40';ctx.stroke();
      ctx.lineWidth=2.5;ctx.strokeStyle='white';ctx.stroke();
      if(x>0&&x<w&&y>0&&y<h)
        label(ctx,Math.max(78,Math.min(w-78,x)),y<45?y+29:y-29,this.description(this.selected));
    }
    // Physical length follows the view scale, never the browser zoom percentage.
    const unit=10**Math.floor(Math.log10(86/pixels));
    const length=[5,2,1].find(f=>f*unit*pixels<=86)!*unit;
    const dx=length*pixels;
    const barX=15,barY=h-16;
    ctx.beginPath();ctx.moveTo(barX,barY-5);ctx.lineTo(barX,barY);ctx.lineTo(barX+dx,barY);ctx.lineTo(barX+dx,barY-5);
    ctx.lineWidth=4;ctx.strokeStyle='#112f40';ctx.stroke();ctx.lineWidth=1.6;ctx.strokeStyle='white';ctx.stroke();
    label(ctx,barX+dx/2+8,barY-18,Number(length.toPrecision(3))+' m');
  }
}
