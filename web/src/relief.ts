import {$,binary,numberText as n,options,PixelView,val,type Rect,type XY} from './workspace';
import {describe,item,isSurface,kindNames,overlap,warning,type Product} from './map_types';
import {camera,drape,extent,scene,terrain} from './relief_renderer';
import {icon} from './icons';
import './relief.css';

const full=(p:Product):Rect=>[0,0,p.width,p.height];
const selected=(items:Product[],id:string)=>items.map(p=>[p.id,kindNames[p.kind]+' · '+describe(p)] as [string,string]).sort((a,b)=>Number(b[0]===id)-Number(a[0]===id));
const clamp=(v:number,min:number,max:number)=>Math.max(min,Math.min(max,v));

/** Temporary visual layer. Unmounting reveals the same 2D extent and cancels pending reads. */
export function mountRelief(panel:HTMLElement,cid:string,p:Product,products:Product[],view:PixelView,
    close:()=>void,add?:()=>void){
 const surfaces=products.filter(q=>isSurface(q)&&q.frame.zUnit!=='unknown'&&overlap(p,q));
 const visible=view.window();
 const preferred=surfaces.find(q=>q.id===p.id)||surfaces.find(q=>q.date===p.date&&q.source.run===p.source.run)||surfaces[0];
 const host=$('relief');
 const before=$('map-location').textContent;
 const back='<button class="back-list" id="relief-back">← Back to map</button>';
 const photos=products.filter(q=>q.kind==='ortho');
 if(!preferred){
   panel.innerHTML=back+'<h2>3D terrain</h2>';
   $('relief-back').onclick=close;
   if(!add){
     panel.insertAdjacentHTML('beforeend',warning('No compatible elevation surface is available for this study.'));
     return ()=>{};
   }
   panel.insertAdjacentHTML('beforeend',warning('Add an overlapping DSM or DTM with the same grid, realization and epoch. Declare its elevation units for a scaled view.')+
   '<button id="relief-import" class="primary">Add GeoTIFF</button><p>Use a surface model for buildings, trees and piles. Use bare earth to inspect the ground.</p>');
   $('relief-import').onclick=add;
   return ()=>{};
 }
 panel.innerHTML=back+`<h2>3D terrain</h2>
   <label>Elevation surface<select id="relief-layer">${options(selected(surfaces,preferred.id))}</select></label>
   <div class="mode-toggle"><button class="active" id="relief-entire" aria-pressed="true">Entire surface</button>
   <button id="relief-crop" aria-pressed="false">Map extent</button></div>
   <label>Appearance<select id="relief-style"></select></label>
   <div id="relief-limits"></div>
   <label>Vertical scale <output id="relief-factor">1×</output><input id="relief-scale" type="range" min="1" max="6" step=".25" value="1"></label>
   <label>Contour interval<select id="relief-lines">
   ${options([['0','Off'], ...[.1,.25,.5,1,2,5,10,20,50,100].map(i=>[String(i),i+' m'] as [string,string])])}</select></label>
   <div id="relief-detail"></div>
   <p>Drag to orbit. Shift-drag or right-drag to pan. Scroll to zoom. Arrow keys rotate, Home resets the view.</p>
   <small>Sampled surface for visual review. Contours are approximate. Small gaps and features can disappear. Return to the 2D map for measurements.</small>`;
 $('relief-back').onclick=close;
 host.innerHTML=`<canvas tabindex="0" aria-label="3D terrain. Arrow keys orbit, shift and arrows pan, plus and minus zoom. Home resets."></canvas>
   <div class="relief-tools"><button id="relief-flat">2D</button>
   <button id="relief-reset" title="Reset view" aria-label="Reset view">${icon('restore')}</button>
   <button id="relief-top">Top</button><button id="relief-out" aria-label="Zoom out">−</button>
   <button id="relief-in" aria-label="Zoom in">+</button></div>
   <div class="relief-compass" title="Grid north"><span>N</span><i></i></div>
   <div class="relief-caption"></div><div id="relief-state" role="status"></div>`;
 const canvas=host.querySelector('canvas')!;
 host.hidden=false;
 $('map-viewport').setAttribute('inert','');
 $('relief-flat').onclick=close;
 const compass=host.querySelector<HTMLElement>('.relief-compass')!;
 const caption=host.querySelector<HTMLElement>('.relief-caption')!;
 const state=$('relief-state');
 let viewer:ReturnType<typeof scene>|undefined,frame=0,cropped=false,ready=false,disposed=false;
 let request:AbortController|undefined,orbit=camera();
 const status=(message:string)=>{state.textContent=message;};
 function paint(){
   if(disposed||frame||!ready)return;
   frame=requestAnimationFrame(()=>{
     frame=0;
     viewer?.draw(orbit);
     compass.style.transform='rotate('+(-orbit.heading)+'deg)';
     const heading=((Math.round(orbit.heading)%360)+360)%360;
     caption.textContent='Vertical ×'+orbit.exaggeration+(orbit.contour?' · '+orbit.contour+' m contours':'');
     $('map-location').textContent='Heading '+heading+'° · Tilt above horizon '+Math.round(orbit.elevation)+'°';
   });
 }
 function reset(top=false){
   orbit={...camera(),contour:orbit.contour,mode:orbit.mode,exaggeration:orbit.exaggeration};
   if(top){orbit.heading=0;orbit.elevation=90;}
   paint();
 }
 function zoom(r:number){
   const old=orbit.zoom;
   orbit.zoom=clamp(old*r,.28,24);orbit.pan=orbit.pan.map(x=>x*orbit.zoom/old) as XY;paint();
 }
 const layer=()=>surfaces.find(q=>q.id===val('relief-layer'))!;
 const style=$<HTMLSelectElement>('relief-style');
 const variant=()=>photos.find(t=>t.id===style.value);
 const styles=()=>{
   const q=layer(),list=photos.filter(v=>overlap(q,v));
   const paired=list.find(v=>q.date===v.date&&((q.source.run&&q.source.run===v.source.run)||
     (q.source.type==='example'&&v.source.type==='example')));
   style.innerHTML=options([['color','Elevation colors'],['shade','Shaded relief'],...selected(list,p.id)],paired?.id||'color');
 };
 async function load(){
   request?.abort();const {signal}=request=new AbortController();
   ready=false;viewer?.clear();status('Reading elevation samples…');
   $('relief-detail').replaceChildren();caption.textContent='';
   const s=layer(),t=variant();
   const notes=[
     s.frame.vertical==='unknown'?'Unknown height reference. Visual inspection only.':'',
     t&&(!t.date||!s.date||t.date!==s.date)?'Photo and surface dates differ or are unknown. Check alignment and site changes.':'',
     t&&t.source.run!==s.source.run?'The photo and surface come from different sources.':'',
     s.kind==='dtm'&&t?'Objects in the photo may lie above the bare ground shown here.':''
   ];
   $('relief-limits').innerHTML=notes.map(warning).join('');
   try{
     viewer??=scene(canvas);
     const box=cropped?extent(p,visible,s):full(s);
     const tile:Rect=t?extent(s,box,t):[0,0,1,1];
     const read=(product:Product,window:Rect,op:string)=>binary('maps/'+op,{id:cid,product:product.id,window},signal);
     const [data,rgb]=await Promise.all([
       read(s,box,'relief').then(b=>b.arrayBuffer()),
       t?read(t,tile,'preview'):undefined
     ]);
     if(signal.aborted)return;
     const mesh=terrain(data,s,box);
     const bitmap=rgb?await createImageBitmap(rgb):undefined;
     try{
       if(signal.aborted)return;
       viewer.bind(mesh,bitmap,t?drape(s,box,t,tile):[0,0,1,1]);
     }finally{bitmap?.close();}
     const {width,height,cols,rows,high,low}=mesh;
     orbit.mode=t?1:style.value==='shade'?2:0;
     $('relief-detail').innerHTML=`<dl class="metric-rows">
       ${item('Preview grid',cols+' × '+rows)}
       ${item('Extent',n(width,1)+' × '+n(height,1)+' m')}
       ${item('Height reference',s.frame.verticalName||'Unknown')}
       </dl>${orbit.mode===0?`<div class="relief-ramp"><span>${n(low,1)} m</span><i></i><span>${n(high,1)} m</span></div>`:''}
       ${t?'<small>Outside photo coverage, elevation colors show the surface.</small>':''}`;
     ready=true;status('');paint();
   }catch(e){
     if(!signal.aborted)status(e instanceof Error?e.message:String(e));
   }
 }
 const observer=new ResizeObserver(paint);observer.observe(canvas);
 canvas.addEventListener('webglcontextlost',()=>{if(!disposed){ready=false;status('Graphics context lost. Reopen 3D to try again.');}});
 $('relief-layer').onchange=()=>{styles();reset();void load();};
 style.onchange=()=>void load();
 for(const id of ['relief-entire','relief-crop']){
    $(id).onclick=()=>{
      cropped=id==='relief-crop';
      for(const n of ['relief-entire','relief-crop']){
        $(n).classList.toggle('active',id===n);$(n).setAttribute('aria-pressed',String(n===id));
      }
      reset();void load();
    };
 }
 $('relief-scale').oninput=()=>{
   orbit.exaggeration=Number(val('relief-scale'));$('relief-factor').textContent=orbit.exaggeration+'×';paint();
 };
 $('relief-lines').onchange=()=>{orbit.contour=Number(val('relief-lines'));paint();};
 $('relief-reset').onclick=()=>reset();$('relief-top').onclick=()=>reset(true);
 $('relief-in').onclick=()=>zoom(1.3);$('relief-out').onclick=()=>zoom(1/1.3);
 let drag:{x:number;y:number;id:number;pan:boolean}|undefined;
 canvas.oncontextmenu=e=>e.preventDefault();
 canvas.onpointerdown=e=>{
   if(!e.isPrimary)return;
   canvas.focus({preventScroll:true});canvas.setPointerCapture(e.pointerId);
   drag={x:e.clientX,y:e.clientY,id:e.pointerId,pan:e.shiftKey||e.button!==0};
 };
 function move(dx:number,dy:number,pan:boolean){
   if(pan){orbit.pan[0]+=dx;orbit.pan[1]+=dy;}
   else{orbit.heading+=dx*.32;orbit.elevation=clamp(orbit.elevation+dy*.32,3,90);}
   paint();
 }
 canvas.onpointermove=e=>{
   if(drag?.id!==e.pointerId)return;
   move(e.clientX-drag.x,e.clientY-drag.y,drag.pan);
   drag.x=e.clientX;drag.y=e.clientY;
 };
 canvas.onlostpointercapture=()=>{drag=undefined;};
 canvas.onwheel=e=>{e.preventDefault();zoom(Math.exp(-Math.sign(e.deltaY)*.18));};
 canvas.onkeydown=e=>{
   const keys:Record<string,XY>={ArrowLeft:[-20,0],ArrowRight:[20,0],ArrowUp:[0,-20],ArrowDown:[0,20]};
   if(e.key==='Home')reset();
   else if(e.key==='+'||e.key==='=')zoom(1.25);
   else if(e.key==='-')zoom(.8);
   else if(e.key==='Escape')close();
   else if(keys[e.key])move(...keys[e.key],e.shiftKey);
   else return;
   e.preventDefault();
 };
 styles();void load();
 return ()=>{
   disposed=true;observer.disconnect();request?.abort();cancelAnimationFrame(frame);viewer?.destroy();
   host.replaceChildren();host.hidden=true;$('map-viewport').removeAttribute('inert');$('map-location').textContent=before;
 };
}
