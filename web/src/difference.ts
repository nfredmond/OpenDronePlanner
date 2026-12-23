import {$,binary,numberText as n,PixelView,val,type Rect} from './workspace';
import {toPixel,type Catalog,type Product,type Observation} from './map_types';

/** Read an observation's own elevation footprint and place it in the active map's grid. */
export class DifferenceLayer{
 private tile?:ImageBitmap;
 private extent?:Rect;
 private request=new AbortController();
 constructor(private doc:Catalog,private p:Product,private row:Observation,private view:PixelView){
   const host=$('difference-layer');
   host.innerHTML=`<label class="check"><input type="checkbox" id="difference-show" checked>
     ${row.kind==='change'?'Later minus earlier':'Surface minus base'}</label>
     <div id="difference-info" role="status">Verifying elevation sources…</div>`;
   $('difference-show').onchange=()=>{this.view.paint();$('difference-info').hidden=!$<HTMLInputElement>('difference-show').checked;};
   void this.load();
 }
 async load(){
   const signal=this.request.signal;
   const info=$('difference-info');
   try{
     const payload=await binary('maps/difference',{id:this.doc.id,revision:this.doc.revision,
       product:this.p.id,observation:this.row.id},signal);
     const header=new DataView(await payload.slice(0,40).arrayBuffer());
     const grid=Array.from({length:5},(_,i)=>header.getFloat64(i*8,true));
     const [x,y]=toPixel(this.p,[grid[0],grid[1]]),[r,b]=toPixel(this.p,[grid[2],grid[3]]);
     const bitmap=await createImageBitmap(payload.slice(40,payload.size,'image/png'));
     if(signal.aborted){bitmap.close();return;}
     this.extent=[x,y,r,b];this.tile=bitmap;
     const span=n(grid[4],3),change=this.row.kind==='change';
     info.innerHTML=`<div class="delta-labels"><b>${change?'Loss':'Below'} · −${span} m</b><b>${change?'Gain':'Above'} · +${span} m</b></div>
       <div class="delta-ramp"></div>
       <small>Gray covers ±${n(this.row.result.thresholdM as number,4)} m. Gaps have no value. Colors clip at the ends.</small>
       <label>Overlay opacity<input id="difference-opacity" type="range" value="84" min="0" max="100"></label>
       <small>Display samples only. Open Deliver to export the original cell differences.</small>`;
     $('difference-opacity').oninput=()=>this.view.paint();
     this.view.paint();
   }catch(e){
     if(!signal.aborted){info.classList.add('map-warning');info.textContent=e instanceof Error?e.message:String(e);}
   }
 }
 draw(ctx:CanvasRenderingContext2D){
   if(!this.tile||!this.extent||!$<HTMLInputElement>('difference-show')?.checked)return;
   const [x,y,r,b]=this.extent;
   const [left,top]=this.view.screen([x,y]),[right,bottom]=this.view.screen([r,b]);
   ctx.save();ctx.globalAlpha=Number(val('difference-opacity'))/100;ctx.imageSmoothingEnabled=false;
   ctx.drawImage(this.tile,left,top,right-left,bottom-top);ctx.restore();
 }
 close(){this.request.abort();this.tile?.close();}
}
