import {icon} from './icons';
import {type Api,type PixelView,type XY} from './workspace';
import './target_search.css';

type Source={id:string;photo:string}|{id:string;product:string;revision:string};
type Candidate={center:XY;jpeg:string};
type Result={candidates:Candidate[];clearerCount:number;limited:boolean};
export type SearchPreferences={width:number;open?:boolean};

/** Search is a navigation aid. It cannot select a field ID, modify a draft or accept a mark. */
export function targetSearch(host:HTMLElement,api:Api,source:Source,view:PixelView,settings:SearchPreferences,cellM?:number){
 const unit=cellM?'cm':'px';
 host.innerHTML=`<details class="target-search" ${settings.open?'open':''}>
   <summary>${icon('search',15)}Find checkerboards</summary>
   <p>Find square or round patterns with four contrasting sectors. Check the ID against your field notes.</p>
   <div class="find-controls">
    <label>Pattern width · ${unit}<input type="number" value="${settings.width}" inputmode="decimal" min="0" step="any"></label>
    <label>Search in<select><option value="all">Full image</option><option value="window">Visible area</option></select></label>
    <button type="button">Search</button>
   </div><small role="status"></small><div class="find-groups"></div>
 </details>`;
 const details=host.querySelector('details')!;
 const width=host.querySelector('input')!,scope=host.querySelector('select')!;
 const button=host.querySelector('button')!,status=host.querySelector('small')!;
 const list=host.querySelector<HTMLElement>('.find-groups')!;
 details.ontoggle=()=>{if(details.isConnected)settings.open=details.open;};
 const pixels=()=>width.valueAsNumber/(cellM?100*cellM:1);
 const update=()=>{
   const px=pixels();
   list.replaceChildren();
   if(!Number.isFinite(px)||px<10||px>500){
     status.textContent=cellM?'Search needs a pattern spanning 10 to 500 pixels. Check the width or locate it manually.':
       'Estimate the whole pattern width in the original image, from 10 to 500 pixels.';
     button.disabled=true;return;
   }
   settings.width=width.valueAsNumber;
   status.textContent=cellM?`About ${px.toFixed(1)} pixels across on this map.`:'Estimate the full width of the pattern in the original photo.';
   button.disabled=false;
 };
 width.oninput=scope.onchange=update;update();
 button.onclick=async()=>{
   const targetPx=pixels();
   list.replaceChildren();
   status.textContent='Checking the image locally…';
   button.disabled=scope.disabled=width.disabled=true;
   try{
     const window=scope.value==='window'?view.window():undefined;
     const result=await api<Result>('processing/find-targets',{...source,targetPx,window});
     if(!details.isConnected||!view.element.isConnected)return;
     const count=result.candidates.length;
     const clear=result.clearerCount;
     status.textContent=count?
       `${result.limited?'Showing the first ':''}${count} possible ${count===1?'target':'targets'}. ${clear?'':'All are indistinct. '}Choose a view, then mark the center yourself.`:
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
   }finally{button.disabled=scope.disabled=width.disabled=false;}
 };
}
