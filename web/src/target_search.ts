import {icon} from './icons';
import {type Api,type PixelView,type XY} from './workspace';
import './target_search.css';

type Source={id:string;photo:string}|{id:string;product:string;revision:string};
type Candidate={center:XY;jpeg:string};
type Result={candidates:Candidate[];clearerCount:number;limited:boolean};
export type SearchPreferences={width:number;open?:boolean;cellM?:number;inspectOnly?:boolean;pattern?:'checkerboard'|'ring'};

/** Search is a navigation aid. It cannot select a field ID, modify a draft or accept a mark. */
export function targetSearch(host:HTMLElement,api:Api,source:Source,view:PixelView,settings:SearchPreferences){
 const {cellM,inspectOnly}=settings;
 const unit=cellM?'cm':'px';
 host.innerHTML=`<details class="target-search" ${settings.open?'open':''}>
   <summary>${icon('search',15)}Find targets</summary>
   <label>Target pattern<select class="find-pattern"><option value="checkerboard">Checkerboard</option>
   <option value="ring">Bright ring</option></select></label><p class="pattern-help"></p>
   <div class="find-controls">
    <label>Pattern width · ${unit}<input type="number" value="${settings.width}" inputmode="decimal" min="0" step="any"></label>
    <label>Search in<select><option value="all">Full image</option><option value="window">Visible area</option></select></label>
    <button type="button">Search</button>
   </div><small role="status"></small><div class="find-groups"></div>
 </details>`;
 const details=host.querySelector('details')!;
 const width=host.querySelector('input')!,scope=host.querySelector<HTMLSelectElement>('.find-controls select')!;
 const pattern=host.querySelector<HTMLSelectElement>('.find-pattern')!;
 pattern.value=settings.pattern||'checkerboard';
 const button=host.querySelector('button')!,status=host.querySelector('small')!;
 const list=host.querySelector<HTMLElement>('.find-groups')!;
 details.ontoggle=()=>{if(details.isConnected)settings.open=details.open;};
 const pixels=()=>width.valueAsNumber/(cellM?100*cellM:1);
 const update=()=>{
   const px=pixels();
   list.replaceChildren();
   settings.pattern=pattern.value==='ring'?'ring':'checkerboard';
   host.querySelector('.pattern-help')!.textContent=settings.pattern==='ring'?
     'Use the outside diameter of a bright ring with a dark center. Check each ID against your field notes.':
     'Look for four contrasting sectors on a square or round target. Check each ID against your field notes.';
   if(!Number.isFinite(px)||px<10||px>500){
     status.textContent=cellM?'Search needs a pattern spanning 10 to 500 pixels. Check the width or locate it manually.':
       'Estimate the whole pattern width in the original image, from 10 to 500 pixels.';
     button.disabled=true;return;
   }
   settings.width=width.valueAsNumber;
   status.textContent=cellM?`About ${px.toFixed(1)} pixels across on this map.`:'Estimate the full width of the pattern in the original photo.';
   if(settings.pattern==='ring'&&px>90)status.textContent+=' Search can find large rings. Mark their centers manually above 90 pixels.';
   button.disabled=false;
 };
 width.oninput=scope.onchange=pattern.onchange=update;update();
 const measure=inspectOnly&&'photo' in source?widthRuler(details,view,width,button,scope,pattern,update):undefined;
 button.onclick=async()=>{
   const targetPx=pixels();
   list.replaceChildren();
   status.textContent='Checking the image locally…';
   button.disabled=scope.disabled=pattern.disabled=width.disabled=true;
   if(measure)measure.disabled=true;
   try{
     const window=scope.value==='window'?view.window():undefined;
     const result=await api<Result>('processing/find-targets',{...source,targetPx,window,pattern:settings.pattern});
     if(!details.isConnected||!view.element.isConnected)return;
     const count=result.candidates.length;
     const clear=result.clearerCount;
     const hint=inspectOnly?'Choose a view to zoom in. No marks are saved.':'Choose a view, then mark the center yourself.';
     status.textContent=count?
       `${result.limited?'Showing the first ':''}${count} possible ${count===1?'target':'targets'}. ${clear?'':'All are indistinct. '}${hint}`:
       'No clear matches. Check the width or search visually. A missed target can still be usable.';
     if(!count)return;
     const first=document.createElement('div'),more=document.createElement('div');
     first.className=more.className='find-results';
     list.append(first);
     if(clear && clear<count){
       const extra=document.createElement('details'),label=document.createElement('summary');
       label.textContent=`Less distinct patterns (${count-clear})`;
       extra.append(label,more);
       list.append(extra);
     }
     for(const [i,c] of result.candidates.entries()){
       const chip=document.createElement('button');
       chip.type='button';
       chip.title=`Inspect possible target ${i+1} near ${c.center.map(Math.round).join(', ')} px`;
       chip.setAttribute('aria-label',chip.title);
       chip.setAttribute('aria-pressed','false');
       const img=document.createElement('img');img.alt='';img.src='data:image/jpeg;base64,'+c.jpeg;
       chip.append(img);
       chip.onclick=()=>{
         for(const b of list.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b===chip));
         const span=Math.min(...view.size);
         view.focus(c.center,Math.min(14,Math.max(1,span/(targetPx*3.5))));
         view.element.scrollIntoView({block:'nearest'});
         view.element.focus({preventScroll:true});
       };
       (i<clear||!clear?first:more).append(chip);
     }
   }catch(e){
     if(details.isConnected)status.textContent=e instanceof Error?e.message:String(e);
   }finally{
     button.disabled=scope.disabled=pattern.disabled=width.disabled=false;
     if(measure)measure.disabled=false;
   }
 };
}

/** Only attached to the original-photo inspector. A ruler cannot edit control or checks. */
function widthRuler(details:HTMLDetailsElement,view:PixelView,width:HTMLInputElement,
                    search:HTMLButtonElement,scope:HTMLSelectElement,pattern:HTMLSelectElement,update:()=>void){
 const measure=document.createElement('button');
 measure.type='button';measure.className='find-ruler';
 const normal=icon('line',15)+'Measure width on photo';
 measure.innerHTML=normal;
 search.parentElement!.after(measure);
 const message=document.createElement('div');
 message.className='ruler-hint';
 const prompt=document.createElement('span'),cancel=document.createElement('button');
 prompt.setAttribute('role','status');
 cancel.type='button';cancel.textContent='Cancel';
 message.append(prompt,cancel);
 const length=(a:XY,b:XY)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
 let start:XY|undefined,hover:XY|undefined;
 function stop(){
   if(!message.isConnected)return;
   message.remove();start=hover=undefined;
   view.pick=view.draw=view.move=undefined;
   measure.innerHTML=normal;
   scope.disabled=pattern.disabled=width.disabled=false;
   update();view.paint();
 }
 function begin(){
   if(message.isConnected){stop();return;}
   update();search.disabled=width.disabled=scope.disabled=pattern.disabled=true;
   measure.textContent='Cancel measurement';
   prompt.textContent=pattern.value==='ring'?'Select the outside edge of the bright ring.':
     'Select one outer edge of the pattern. Exclude the white margin.';
   view.element.parentElement!.append(message);
   view.element.scrollIntoView({block:'nearest'});view.element.focus({preventScroll:true});
   view.move=p=>{hover=p||undefined;if(start)view.paint();};
   view.draw=ctx=>{
     if(!start)return;
     const [x,y]=view.screen(start),[u,v]=view.screen(hover||start);
     ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);
     ctx.strokeStyle='#102432';ctx.lineWidth=5;ctx.stroke();
     ctx.strokeStyle='#ffdb62';ctx.lineWidth=2;ctx.stroke();
     ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);
     ctx.fillStyle='#ffdb62';ctx.fill();ctx.strokeStyle='#102432';ctx.stroke();
     if(!hover)return;
     const label=length(start,hover).toFixed(1)+' px';
     ctx.font='600 13px system-ui';
     const w=ctx.measureText(label).width+18,left=Math.min(u+14,view.size[0]-w-5),top=Math.max(6,v-36);
     ctx.fillStyle='#102432';ctx.fillRect(left,top,w,24);
     ctx.fillStyle='#fff';ctx.fillText(label,left+9,top+16);
   };
   view.pick=p=>{
     if(!view.nativeAt(p)){
       view.focus(p,Math.max(2,Math.max(...view.size)/1750));
       prompt.textContent='Zoomed in. Wait for detail, then select the edge again.';
       return;
     }
     if(!start){
       start=p;hover=undefined;
       prompt.textContent='Select the opposite edge, straight across the pattern.';
       return;
     }
     const px=length(start,p);
     if(px<10||px>500){
       prompt.textContent=`${px.toFixed(1)} px is outside 10–500 px. Select the first edge again.`;
       start=undefined;return;
     }
     width.value=px.toFixed(1);stop();
     details.querySelector('small')!.textContent=`Measured ${width.value} px. Search this photo or inspect another.`;
     search.focus();
   };
 }
 const escape=(e:KeyboardEvent)=>{if(message.isConnected&&e.key==='Escape'){e.preventDefault();stop();}};
 view.element.parentElement!.addEventListener('keydown',escape);
 details.addEventListener('keydown',escape);
 details.addEventListener('toggle',()=>{if(!details.open)stop();});
 measure.onclick=begin;cancel.onclick=stop;
 return measure;
}
