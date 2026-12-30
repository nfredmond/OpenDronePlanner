/** Shared controls for the local, authenticated imagery and analysis workspaces. */
export type Api=<T>(path:string,body?:unknown)=>Promise<T>;
export type XY=[number,number];
export type Rect=[number,number,number,number];
export type Frame={epsg:number;unit:string;vertical:string;verticalName:string;geoid:string;zUnit:string;realization:string;epoch:number|null};
export const $=<T extends HTMLElement=HTMLElement>(id:string)=>document.getElementById(id) as T;
export const esc=(value:unknown)=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
export const val=(id:string)=>$<HTMLInputElement>(id)?.value??'';
/** "1 photo", "2 photos". Pass the plural when it is not a plain s. */
export const count=(n:number,one:string,many=one+'s')=>n.toLocaleString()+' '+(n===1?one:many);
export const numberText=(v:number|null|undefined,d=2)=>v==null?'Unknown':
 (Math.abs(v)<.5*10**(-d)?0:v).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
export const options=(items:[string,string][],selected='')=>items.map(([k,name])=>`<option value="${esc(k)}" ${k===selected?'selected':''}>${esc(name)}</option>`).join('');
export const fmtUnit=(unit:string)=>({'m':'m','ft':'ft','us-ft':'US ft'}[unit]||'unknown');
export const units:[string,string][]=[['m','Meters'],['ft','International feet'],['us-ft','US survey feet']];
export const heightTypes:[string,string][]=[['unknown','Unknown · no vertical comparison'],['orthometric','Orthometric'],['ellipsoid','Ellipsoidal'],['local','Local benchmark']];
export function frameFields(prefix:string,f?:Partial<Frame>,raster=false){
 return `<div class="form-pair">
 ${raster?'':`<label>Projected EPSG<input id="${prefix}-epsg" inputmode="numeric" value="${esc(f?.epsg)}" placeholder="e.g. 32610"></label>
 <label>Grid units<select id="${prefix}-unit">${options(units,f?.unit)}</select></label>`}
 <label>Datum realization<input id="${prefix}-realization" value="${esc(f?.realization)}" placeholder="As surveyed"></label>
 <label>Coordinate epoch<input id="${prefix}-epoch" type="number" step="any" value="${esc(f?.epoch)}" placeholder="Decimal year"></label>
 <label>Height type<select id="${prefix}-vertical">${options(heightTypes,f?.vertical)}</select></label>
 <label>Elevation units<select id="${prefix}-zUnit">${options([['unknown','Unknown'],...units],f?.zUnit)}</select></label>
 <label>Height datum or benchmark<input id="${prefix}-verticalName" value="${esc(f?.verticalName)}" placeholder="e.g. NAVD88"></label>
 <label>Geoid or leveling method<input id="${prefix}-geoid" value="${esc(f?.geoid)}" placeholder="e.g. GEOID18"></label></div>`;
}
export function readFrame(prefix:string,raster=false){
 const keys=['realization','epoch','vertical','zUnit','verticalName','geoid',...(raster?[]:['epsg','unit'])];
 return Object.fromEntries(keys.map(k=>[k,val(prefix+'-'+k)]));
}
export function download(name:string,data:Blob|string,type='text/plain'){
 const link=document.createElement('a');
 link.download=name;
 link.href=URL.createObjectURL(data instanceof Blob?data:new Blob([data],{type}));
 link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
export async function binary(path:string,body:unknown,signal?:AbortSignal){
 const response=await fetch('/api/processing/'+path,{method:'POST',headers:{'X-ODP-Token':window.ODP_TOKEN,
   'Content-Type':'application/json'},body:JSON.stringify(body),signal});
 if(!response.ok)throw Error((await response.json()).error||'The file could not be opened.');
 return response.blob();
}
export function issue(where:HTMLElement,e:unknown){
 where.textContent=e instanceof Error?e.message:String(e);
 where.classList.add('caution');
}
export function cross(ctx:CanvasRenderingContext2D,x:number,y:number,label:string,color:string){
 ctx.save();ctx.translate(x,y);ctx.lineWidth=2;
 ctx.beginPath();ctx.arc(0,0,10,0,Math.PI*2);
 for(const sign of [-1,1]){
  ctx.moveTo(0,sign*3);ctx.lineTo(0,sign*16);ctx.moveTo(sign*3,0);ctx.lineTo(sign*16,0);
 }
 ctx.strokeStyle='#102432';ctx.lineWidth=4;ctx.stroke();
 ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();
 if(label){
  ctx.font='600 12px system-ui';ctx.fillStyle='#102432';
  ctx.fillRect(14,-26,ctx.measureText(label).width+14,21);
  ctx.fillStyle='#fff';ctx.fillText(label,21,-11);
 }
 ctx.restore();
}

type Tile={bitmap:ImageBitmap;rect:Rect};
type Layer=(window:Rect|null,signal:AbortSignal)=>Promise<Blob>;

/** Image-space viewport. The upper left corner is (0,0), pixel centers are half integers.
 * Only display is downsampled. Pan and zoom request a fresh window in native pixels. */
export class PixelView {
 private canvas:HTMLCanvasElement;
 private observer:ResizeObserver;
 private scale=0;
 private offset:XY=[0,0];
 private lastSize:XY=[0,0];
 private drag?:{id:number;start:XY;offset:XY};
 private overview?:Tile;
 private detail?:Tile;
 private abort=new AbortController();
 private detailRequest?:AbortController;
 private timer?:ReturnType<typeof setTimeout>;
 private hover?:XY;
 public loaded=false;
 public draw?:(ctx:CanvasRenderingContext2D,view:PixelView)=>void;
 public pick?:(p:XY)=>void;
 public move?:(p:XY|null)=>void;
 public change?:()=>void;
 public onerror?:(e:unknown)=>void;
 get zoom(){return this.scale;}
 get size(){return this.lastSize;}
 get element(){return this.canvas;}
 nativeAt(p:XY){
   if(this.scale<1)return false;
   const tile=this.detail||this.overview;
   if(!tile)return false;
   const [x,y,r,b]=tile.rect;
   return tile.bitmap.width===r-x&&tile.bitmap.height===b-y&&p[0]>=x&&p[0]<r&&p[1]>=y&&p[1]<b;
 }
 constructor(private host:HTMLElement, public width:number, public height:number, private layer:Layer, label:string,navigateOnly=false){
   const hint=navigateOnly?'Arrow keys pan. Plus and minus zoom.':'Arrow keys move the pointer. Enter selects.';
   host.innerHTML=`<canvas tabindex="0" aria-label="${esc(label)}. Drag to pan. Scroll to zoom. ${hint}"></canvas>
     <div class="pixel-controls"><button type="button" aria-label="Zoom out">−</button><button type="button" aria-label="Zoom in">+</button>
     <button type="button">Fit</button><button type="button">1:1</button></div><span class="pixel-status" role="status">Loading image…</span>`;
   const canvas=this.canvas=host.querySelector('canvas')!;
   const [out,inside,fit,native]=host.querySelectorAll('button');
   out.onclick=()=>this.zoomBy(.65);inside.onclick=()=>this.zoomBy(1.55);fit.onclick=()=>this.fit();
   native.onclick=()=>this.zoomBy(1/this.scale);
   const local=(e:MouseEvent):XY=>{const r=canvas.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];};
   canvas.addEventListener('wheel',e=>{
     e.preventDefault();this.zoomBy(Math.exp(-Math.sign(e.deltaY)*.24),local(e));
   },{passive:false});
   canvas.onpointerdown=e=>{
     if(e.button!==0||!e.isPrimary)return;
     canvas.focus({preventScroll:true});canvas.setPointerCapture(e.pointerId);
     this.drag={id:e.pointerId,start:local(e),offset:this.offset};
   };
   canvas.onpointermove=e=>{
     const p=local(e),d=this.drag;
     if(d&&d.id===e.pointerId){
       this.offset=[d.offset[0]+p[0]-d.start[0],d.offset[1]+p[1]-d.start[1]];
       this.changed();
     } else {
       this.hover=undefined;
       const pos=this.point(p);
       this.move?.(this.inside(pos)?pos:null);
     }
   };
   canvas.onpointerleave=()=>this.move?.(null);
   canvas.onpointerup=e=>{
     const d=this.drag;if(d?.id!==e.pointerId)return;
     this.drag=undefined;const p=local(e);
     if(Math.hypot(p[0]-d.start[0],p[1]-d.start[1])<4){
       this.offset=d.offset;
       const xy=this.point(p);
       if(this.loaded&&this.inside(xy))this.pick?.(xy);
       this.paint();
     }
   };
   canvas.onpointercancel=()=>{this.drag=undefined;};
   canvas.onkeydown=e=>{
     const step=e.shiftKey?10:1;
     const key=e.key;
     if(key==='+'||key==='-')this.zoomBy(key==='+'?1.5:.67);
     else if(navigateOnly&&key.startsWith('Arrow')){
       const amount=e.shiftKey?120:32;
       if(key==='ArrowUp')this.offset[1]+=amount;
       if(key==='ArrowDown')this.offset[1]-=amount;
       if(key==='ArrowLeft')this.offset[0]+=amount;
       if(key==='ArrowRight')this.offset[0]-=amount;
       this.changed();
     }else if(key.startsWith('Arrow')){
       // A previous Enter may have saved this position as a measurement or
       // checkpoint. Moving the cursor must never edit the accepted geometry.
       const p:XY=this.hover?[...this.hover]:this.point([this.size[0]/2,this.size[1]/2]);
       if(key==='ArrowUp')p[1]-=step;if(key==='ArrowDown')p[1]+=step;
       if(key==='ArrowLeft')p[0]-=step;if(key==='ArrowRight')p[0]+=step;
       this.hover=[Math.max(.5,Math.min(width-.5,Math.floor(p[0])+.5)),Math.max(.5,Math.min(height-.5,Math.floor(p[1])+.5))];
       const cursor=this.screen(this.hover);
       const delta=cursor.map((v,i)=>Math.max(28,Math.min(this.size[i]-28,v))-v);
       if(delta[0]||delta[1]){
         this.offset=[this.offset[0]+delta[0],this.offset[1]+delta[1]];this.changed();
       }else this.paint();
       this.move?.([...this.hover]);
     }else if(key==='Enter'&&this.hover&&this.loaded)this.pick?.([...this.hover]);
     else return;
     e.preventDefault();
   };
   this.observer=new ResizeObserver(()=>this.resize());
   this.observer.observe(host);
   this.resize();
   void this.load();
 }
 private async load(){
   try{
     const bitmap=await createImageBitmap(await this.layer(null,this.abort.signal));
     if(this.abort.signal.aborted){bitmap.close();return;}
     this.overview={bitmap,rect:[0,0,this.width,this.height]};this.loaded=true;this.changed();
   }catch(e){if(!this.abort.signal.aborted){this.status('Unable to open image');this.onerror?.(e);}}
 }
 private status(message:string){const el=this.host.querySelector('.pixel-status');if(el)el.textContent=message;}
 private resize(){
   const w=this.host.clientWidth,h=this.host.clientHeight;
   if(!w||!h)return;
   const fitted=this.scale>0&&Math.abs(this.scale-this.fitScale())<1e-7;
   const density=Math.min(2,devicePixelRatio);
   this.canvas.width=Math.round(w*density);
   this.canvas.height=Math.round(h*density);
   this.offset=[this.offset[0]+(w-this.size[0])/2,this.offset[1]+(h-this.size[1])/2];
   this.lastSize=[w,h];
   if(!this.scale||fitted)this.fit();else this.changed();
 }
 private fitScale(){return Math.min(this.size[0]/this.width,this.size[1]/this.height)*.962;}
 fit(){this.focus([this.width/2,this.height/2],this.fitScale());}
 cursorAt(pos:XY){
   const [x,y]=this.screen(pos);
   if(x<16||y<16||x>this.size[0]-16||y>this.size[1]-16)this.focus(pos,this.scale);
   this.hover=[...pos];
   this.canvas.focus({preventScroll:true});this.paint();
 }
 focus(p:XY,scale=Math.max(1,this.scale)){
   // Jumping to a new view invalidates a previous keyboard pick. Enter
   // must never place an off-screen point from the last inspection.
   this.hover=undefined;
   this.scale=scale;
   this.offset=[this.size[0]/2-p[0]*scale,this.size[1]/2-p[1]*scale];
   this.changed();
 }
 zoomBy(ratio:number,anchor:XY=[this.size[0]/2,this.size[1]/2]){
   if(!this.scale)return;
   const p=this.point(anchor);
    // The 1:1 control must still reach one CSS pixel per image pixel when
    // a small crop already fits at several times its original size.
    this.scale=Math.max(Math.min(1,this.fitScale()*.75),Math.min(40,this.scale*ratio));
   this.offset=[anchor[0]-p[0]*this.scale,anchor[1]-p[1]*this.scale];this.changed();
 }
 screen(p:XY):XY{return [this.offset[0]+p[0]*this.scale,this.offset[1]+p[1]*this.scale];}
 point(p:XY):XY{return [(p[0]-this.offset[0])/this.scale,(p[1]-this.offset[1])/this.scale];}
 inside(p:XY){return p[0]>=0&&p[0]<this.width&&p[1]>=0&&p[1]<this.height;}
 window():Rect{
   const [x,y]=this.point([0,0]),[r,b]=this.point(this.size);
   return [Math.max(0,Math.floor(x)),Math.max(0,Math.floor(y)),Math.min(this.width,Math.ceil(r)),Math.min(this.height,Math.ceil(b))];
 }
 private changed(){
   if(!this.scale)return;
   this.offset=this.offset.map((v,i)=>Math.min(this.size[i]-20,Math.max(v,20-this.scale*(i?this.height:this.width)))) as XY;
   this.paint();this.change?.();
   clearTimeout(this.timer);this.detailRequest?.abort();
   if(this.loaded){
     const w=this.window();
     const need=this.scale>this.fitScale()*1.05 && Math.max(this.width,this.height)>1900;
     this.status(Math.round(this.scale*100)+'%'+(need?' · Refining…':''));
     if(need)this.timer=setTimeout(()=>void this.refine(w),190);
   }
 }
 private async refine(window:Rect){
   const request=this.detailRequest=new AbortController();
   try{
     const bitmap=await createImageBitmap(await this.layer(window,request.signal));
     if(request.signal.aborted){bitmap.close();return;}
     this.detail?.bitmap.close();this.detail={bitmap,rect:window};this.paint();
     this.status(Math.round(this.scale*100)+'%'+(bitmap.width===window[2]-window[0]?' · Native pixels':' · Preview'));
   }catch(e){if(!request.signal.aborted){this.status('Detail unavailable');this.onerror?.(e);}}
 }
 paint(){
   const ctx=this.canvas.getContext('2d')!;
   if(!this.size[0])return;
   ctx.setTransform(this.canvas.width/this.size[0],0,0,this.canvas.height/this.size[1],0,0);
   ctx.clearRect(0,0,...this.size);
   ctx.imageSmoothingEnabled=this.scale<3;
   for(const tile of [this.overview,this.detail]){
     if(!tile)continue;
     const [x,y,r,b]=tile.rect;
     const [left,top]=this.screen([x,y]);
     if(tile===this.detail)ctx.clearRect(left,top,(r-x)*this.scale,(b-y)*this.scale);
     ctx.drawImage(tile.bitmap,left,top,(r-x)*this.scale,(b-y)*this.scale);
   }
   ctx.save();this.draw?.(ctx,this);ctx.restore();
   if(this.hover)cross(ctx,...this.screen(this.hover),'','#ffda63');
 }
 destroy(){
   this.observer.disconnect();this.abort.abort();this.detailRequest?.abort();clearTimeout(this.timer);
   this.overview?.bitmap.close();this.detail?.bitmap.close();this.loaded=false;
 }
}
