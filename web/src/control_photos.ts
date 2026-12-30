/** Private comparison of the frozen marks with the projection onto each original. */
import {binary,esc,numberText,PixelView,type Api,type XY} from './workspace';
import {icon} from './icons';
import './control_photos.css';

type Request={id:string;run:string;point:string;inspection:string};
type Observation={photo:string;width:number;height:number;submitted:XY;annotated:XY;projected:XY;gapPx:number};
type Review=Request&{views:Observation[]};
const center=([x,y]:XY):XY=>[x+.5,y+.5]; // Only the canvas uses corner-based coordinates.
const places=(value:number)=>value!==0&&Math.abs(value)<.0005?value.toPrecision(2):numberText(value,3);
const pixel=(v:number)=>v.toLocaleString(undefined,{useGrouping:false,minimumFractionDigits:3,maximumFractionDigits:3});
const pair=([x,y]:XY)=>`<span>X ${pixel(x)}</span><span>Y ${pixel(y)}</span>`;

function marks(ctx:CanvasRenderingContext2D,view:PixelView,submitted:XY,projected:XY){
 const [x,y]=view.screen(submitted),[u,v]=view.screen(projected);
 ctx.save();
 ctx.lineCap='round';
 function outline(color:string){
   ctx.lineWidth=4;ctx.strokeStyle='#071c2e';ctx.stroke();
   ctx.lineWidth=2;ctx.strokeStyle=color;ctx.stroke();
 }
 if(view.inside(projected)){
   if(Math.hypot(x-u,y-v)>16){
     ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);outline('#ffca57');
   }
   ctx.beginPath();ctx.arc(u,v,5,0,Math.PI*2);outline('#ffca57');
 }
 ctx.beginPath();
 for(const sign of [-1,1]){
   ctx.moveTo(x+3*sign,y);ctx.lineTo(x+14*sign,y);
   ctx.moveTo(x,y+3*sign);ctx.lineTo(x,y+14*sign);
 }
 outline('#55f5ec');
 ctx.restore();
}

function inspector(api:Api,request:Request,button:HTMLButtonElement,done:()=>void){
 const dialog=document.createElement('dialog');
 dialog.className='studio control-photos';
 dialog.setAttribute('aria-labelledby','control-photos-title');
 dialog.innerHTML=`<header>
   <div><small>CONTROL FIT · READ ONLY</small><h2 id="control-photos-title">Control ${esc(request.point)}</h2></div>
   <button type="button" data-close aria-label="Close photo review" autofocus>${icon('close',18)}</button>
 </header>
 <p class="review-message" role="status">Checking the saved control file and run…</p>
 <div class="review-body" hidden>
   <div class="review-select">
     <label>Original photo · largest gap first<select aria-label="Original photo"></select></label>
     <div><button type="button" data-prev>Previous</button><button type="button" data-next>Next</button></div>
   </div>
   <div class="review-image">
     <div class="pixel-view"></div>
     <div class="review-tools"><button type="button" data-target>Target</button>
       <button type="button" data-detail>Pixel zoom</button>
       <label class="check"><input type="checkbox" checked> Show marks</label>
     </div>
   </div>
   <aside><div class="review-info" aria-live="polite"></div>
     <p>Coordinates start at the upper left pixel center. X increases right and Y increases down.</p>
     <p>Check the target in several photos. A large gap alone cannot tell you which mark is wrong.</p>
   </aside>
 </div>`;
 const find=<T extends HTMLElement=HTMLElement>(selector:string)=>dialog.querySelector<T>(selector)!;
 const body=find('.review-body'),note=find('.review-message');
 const host=find('.pixel-view'),info=find('.review-info');
 const select=find<HTMLSelectElement>('select'),toggle=find<HTMLInputElement>('input');
 const prev=find<HTMLButtonElement>('[data-prev]'),next=find<HTMLButtonElement>('[data-next]');
 const target=find<HTMLButtonElement>('[data-target]'),detail=find<HTMLButtonElement>('[data-detail]');
 let view:PixelView|undefined,active=true;
 function clear(){
   view?.destroy();view=undefined;host.replaceChildren();
 }
 function unavailable(message:string){
   active=false;clear();body.hidden=true;
   note.textContent=message;note.hidden=false;
   find('button').focus();
 }
 function show(views:Observation[],index:number){
   clear();
   const obs=views[index],{photo,width,height,submitted,annotated,projected}=obs;
   const a=center(submitted),b=center(projected);
   select.selectedIndex=index;
   prev.disabled=index===0;next.disabled=index===views.length-1;
   target.disabled=detail.disabled=toggle.disabled=false;
   note.hidden=true;body.hidden=false;
   const photoView=view=new PixelView(host,width,height,
     (window,signal)=>binary('control-photo',{...request,photo,window},signal),
     `Control ${request.point} on ${photo}`,true);
   const inside=photoView.inside(b);
   const variation=Math.hypot(annotated[0]-submitted[0],annotated[1]-submitted[1]);
   info.innerHTML=`<small>Photo ${index+1} of ${views.length} · ${width} × ${height}</small>
     <h3>${esc(photo)}</h3>
     <div class="gap-reading"><span>Image gap</span><b>${places(obs.gapPx)} px</b></div>
     <dl><dt><i class="photo-cross" aria-hidden="true"></i>Submitted mark</dt><dd>${pair(submitted)}</dd>
     <dt><i class="photo-ring" aria-hidden="true"></i>Projection</dt><dd>${pair(projected)}</dd></dl>
     ${inside?'':'<p class="caution">The projected point is outside the photo.</p>'}
     ${variation>=.0005?`<p>The gap uses the engine’s recorded mark at X ${pixel(annotated[0])}, Y ${pixel(annotated[1])}, within 0.01 px of the submitted mark.</p>`:''}`;
   function focus(zoom:boolean){
     const [w,h]=photoView.size;
     const midpoint:XY=inside?[(a[0]+b[0])/2,(a[1]+b[1])/2]:a;
     const limit=inside?Math.min(w*.7/Math.max(1,Math.abs(a[0]-b[0])),h*.7/Math.max(1,Math.abs(a[1]-b[1]))):40;
     photoView.focus(midpoint,Math.min(limit,zoom?40:Math.min(12,w/76,h/64)));
   }
   target.onclick=()=>focus(false);detail.onclick=()=>focus(true);
   toggle.onchange=()=>photoView.paint();
   photoView.draw=ctx=>{
     if(photoView.loaded&&toggle.checked)marks(ctx,photoView,a,b);
   };
   photoView.onerror=e=>{
     if(view!==photoView)return;
     clear();target.disabled=detail.disabled=toggle.disabled=true;
     const error=document.createElement('p');
     error.setAttribute('role','alert');
     error.textContent=e instanceof Error?e.message:'This photo could not be opened.';
     host.append(error);
   };
   focus(false);
 }
 async function load(){
   try{
     const result=await api<Review>('processing/control-views',request);
     if(!active||!dialog.open)return;
     if(result.id!==request.id||result.run!==request.run||result.inspection!==request.inspection||
         result.point!==request.point||!result.views.length)throw Error('The control review changed. Reopen Results.');
     const views=result.views;
     views.forEach((v,i)=>select.add(new Option(`${i+1}. ${v.photo} · ${places(v.gapPx)} px`)));
     select.onchange=()=>show(views,select.selectedIndex);
     prev.onclick=()=>show(views,select.selectedIndex-1);
     next.onclick=()=>show(views,select.selectedIndex+1);
     show(views,0);
   }catch(e){
     if(active&&dialog.open)unavailable(e instanceof Error?e.message:'The control review could not be opened.');
   }
 }
 find('[data-close]').onclick=()=>dialog.close();
 dialog.onclose=()=>{
   active=false;clear();dialog.remove();done();
   if(button.isConnected)button.focus({preventScroll:true});
 };
 document.body.append(dialog);dialog.showModal();void load();
 return {
   request,
   close:()=>dialog.close(),
   restore:(current?:HTMLButtonElement)=>{
     if(!active)return;
     if(current)button=current;
     else unavailable('The run or its control review changed. Close this window and check Results again.');
   }
 };
}

/** A poll can replace the Results cards. Preserve a viewer only for the same review. */
export function controlPhotos(api:Api){
 let opened:ReturnType<typeof inspector>|undefined;
 function bind(root:HTMLElement,id:string){
   let origin:HTMLButtonElement|undefined;
   for(const button of root.querySelectorAll<HTMLButtonElement>('[data-control-photos]')){
     const section=button.closest<HTMLElement>('[data-fit]')!;
     const request={id,run:section.dataset.fit!,inspection:section.dataset.inspection!,point:button.dataset.controlPhotos!};
     const prior=opened?.request;
     if(prior&&prior.id===id&&prior.run===request.run&&prior.inspection===request.inspection&&prior.point===request.point)origin=button;
     button.onclick=()=>{
       if(!opened)opened=inspector(api,request,button,()=>{opened=undefined;});
     };
   }
   opened?.restore(origin);
 }
 return {bind,close:()=>opened?.close()};
}
