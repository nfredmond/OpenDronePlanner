import {icon} from './icons';
import {mountSpacing} from './capture_spacing';
import {targetSearch} from './target_search';
import {mountCheck,photoEvidence,problem,warningSummary,type Scannable} from './photo_check';
import {$,binary,count,esc,options,PixelView,val,type Api} from './workspace';

type FileRecord=Scannable&{width?:number;height?:number;camera?:string;captured?:string;product?:string;shutter?:string;altitudeType?:string;
 orientation?:number;exposure?:number;gps?:number[];metadataWarning?:string;telemetry?:Record<string,number>};
export type Omitted={name:string;sha256:string;reason:string;reviewed?:string};
export type Reviewed={excludedPhotos?:Omitted[];reviewRevision?:string};
type Capture=Reviewed&{id:string;files:FileRecord[]};
const exposure=(n?:number)=>n?n>=1?n+' s':'1/'+Math.round(1/n)+' s':'Exposure unknown';
const PHOTOS_PER_PAGE=12;

export function reviewSelection(c:Capture){
 const left=c.files.filter(f=>f.kind==='photo').length-(c.excludedPhotos?.length||0);
 const omitted=c.excludedPhotos||[];
 return `<div class="review-summary"><b>${count(left,'photo')} selected</b>${omitted.length?' · '+omitted.length+' excluded':''}
   <small>RAW pairing is applied separately. Review the inputs and sidecars before starting.</small>
   ${warningSummary(c)}
   ${omitted.length?`<details><summary>Excluded originals</summary>${omitted.map(v=>`<p>${esc(v.name)} · ${esc(v.reason)}</p>`).join('')}</details>`:''}</div>`;
}

/** Page through photos without generating thumbnails for an entire survey at once. */
export function mountPhotos(c:Capture,api:Api,updated?: (v:Reviewed)=>void){
 const photos=c.files.filter(f=>f.kind==='photo');
 const host=document.createElement('section');host.className='photo-browser';
 document.querySelector('.capture-main .capture-metrics')!.after(host);
 const tallies=new Map<string,number>();
 photos.forEach(f=>tallies.set(f.sha256,1+(tallies.get(f.sha256)||0)));
 const omitted=(name:string)=>c.excludedPhotos?.find(f=>f.name===name);
 let page=0,active=0,rows:FileRecord[]=[],live=true,locked=false,dirty=false;
 let batch:AbortController|undefined,detail:PixelView|undefined,modal:HTMLDialogElement|undefined;
 const finder={width:32,inspectOnly:true};
 let urls:string[]=[];
 const filter:[string,string][]=[['','All photos'],['in','Included'],['out','Excluded'],['gps','No GPS'],['duplicates','Matching bytes'],['meta','Metadata issues']];
 if(updated||photos.some(f=>f.inspection))filter.push(['warning','File warnings'],['unknown','Other viewer needed'],['texture','Lowest detail first']);
 host.innerHTML=`<div class="photo-heading"><div><h2>Inspect originals</h2><small id="photo-count"></small></div>
   <div class="studio-actions"><button id="spacing-jump">${icon('map',15)}Photo spacing</button><input type="search" id="photo-query" placeholder="Filename or camera" aria-label="Search photos">
   <select id="photo-filter" aria-label="Filter photos">${options(filter)}</select></div></div>
   <div id="scan-box"></div><div class="camera-strip" id="photo-strip"></div>
   <div class="page-controls"><small id="photo-pages"></small><button id="photo-prev">Previous</button><button id="photo-next">Next</button></div>`;
 const issue=(f:FileRecord)=>f.metadataWarning||!f.width||f.orientation!==1;
 const matches=(f:FileRecord,filter:string)=>{
   switch(filter){
     case 'in':return !omitted(f.name);
     case 'out':return !!omitted(f.name);
     case 'gps':return !f.gps;
     case 'duplicates':return tallies.get(f.sha256)!>1;
     case 'meta':return !!issue(f);
     case 'warning':return !!problem(f);
     case 'unknown':return f.inspection?.state==='unsupported';
     case 'texture':return f.inspection?.detail!=null;
     default:return true;
   }
 };
 function clear(){
   batch?.abort();urls.forEach(x=>URL.revokeObjectURL(x));urls=[];
 }
 function selection(){
   $('photo-count').textContent=count(photos.length,'original')+' · '+(c.excludedPhotos?.length||0)+
     (updated?' excluded from the next run':' excluded from the reconstruction');
 }
 function render(){
   clear();selection();
   const q=val('photo-query').trim().toLowerCase();
   rows=photos.filter(f=>(f.name+' '+(f.camera||'')+' '+(f.product||'')).toLowerCase().includes(q)&&matches(f,val('photo-filter')));
   if(val('photo-filter')==='texture')rows.sort((a,b)=>a.inspection!.detail!-b.inspection!.detail!);
   const pages=Math.max(1,Math.ceil(rows.length/PHOTOS_PER_PAGE));
   page=Math.min(pages-1,Math.max(page,0));
   const first=page*PHOTOS_PER_PAGE,list=rows.slice(first,first+PHOTOS_PER_PAGE);
   $('photo-pages').textContent=rows.length?`${first+1}–${first+list.length} of ${rows.length}`:
     val('photo-filter')==='texture'?'Run a photo check to compare detail in supported images.':'No matching photos';
   $<HTMLButtonElement>('photo-prev').disabled=page===0;
   $<HTMLButtonElement>('photo-next').disabled=page+1===pages;
   $('photo-strip').innerHTML=list.map((f,i)=>{
     const flag=omitted(f.name)?'Excluded':problem(f)?'Check file':val('photo-filter')==='texture'?'Detail '+f.inspection!.detail!.toFixed(1):
       tallies.get(f.sha256)!>1?'Matching bytes':!f.gps?'No GPS':issue(f)?'Review':'';
     return `<button data-inspect="${first+i}" class="photo-tile ${omitted(f.name)?'omitted':''} ${problem(f)?'file-issue':''}">
       <span class="thumb"><span>${icon('photo',22)}</span><img alt="" hidden>${flag?`<em>${flag}</em>`:''}</span>
       <span class="thumb-name" title="${esc(f.name)}">${esc(f.name)}</span></button>`;
   }).join('');
   const {signal}=batch=new AbortController();
   const cards=Array.from(host.querySelectorAll<HTMLButtonElement>('[data-inspect]'));
   cards.forEach(b=>b.onclick=()=>inspect(Number(b.dataset.inspect)));
   let next=0;
   const worker=async()=>{
     while(next<cards.length&&!signal.aborted){
       const i=next++,el=cards[i],file=list[i];
       if(!file.width||!/\.(?:jpe?g|png|tiff?)$/i.test(file.name)||failed(file))continue;
       try{
         const blob=await binary('thumbnail',{id:c.id,name:file.name},signal);
         if(signal.aborted)return;
         const image=el.querySelector('img')!,url=URL.createObjectURL(blob);
         urls.push(url);image.src=url;image.hidden=false;
       }catch(e){if(!signal.aborted)el.title=String(e);}
     }
   };
   void worker();void worker();
 }
 const leave=()=>!locked&&(!dirty||window.confirm('Discard the unsaved photo review?'));
 const failed=(file:FileRecord)=>['missing','unreadable','changed'].includes(file.inspection?.state||'');
 function inspect(index:number){
   if(!leave())return;
   dirty=false;active=index;const f=rows[index];
   detail?.destroy();detail=undefined;
   if(!modal){
     modal=document.createElement('dialog');modal.className='studio inspect-modal';
     modal.setAttribute('aria-label','Inspect original photo');document.body.append(modal);
     modal.oncancel=e=>{if(!leave())e.preventDefault();};
     modal.onclose=()=>{
       detail?.destroy();detail=undefined;modal?.remove();modal=undefined;dirty=false;
       if(live)render();
     };
     modal.showModal();
   }
   const excluded=omitted(f.name);
   modal.innerHTML=`<div class="section-line"><div><small>PHOTO ${index+1} / ${rows.length}</small><h2>${esc(f.name)}</h2></div>
     <div class="studio-actions"><button id="inspect-prev" ${index===0?'disabled':''}>Previous</button>
     <button id="inspect-next" ${index+1===rows.length?'disabled':''}>Next</button>
     <button id="inspect-close" aria-label="Close photo">${icon('close')}</button></div></div>
     <div class="inspect-body"><div class="pixel-view" id="inspect-view"></div>
     <aside><h3>${esc([f.product,f.camera].filter(Boolean).join(' · ')||'Camera unknown')}</h3><p>${esc(f.captured||'Date unknown')}<br>
     ${f.width?f.width+' × '+f.height:'Unknown dimensions'} · ${exposure(f.exposure)}</p>
     <p>${f.gps?'EXIF position · '+f.gps[1].toFixed(6)+', '+f.gps[0].toFixed(6):'No readable position'}</p>
     <div id="inspect-targets"></div>
     ${tallies.get(f.sha256)!>1?'<p class="map-warning">Another photo has identical bytes. Check the filenames before excluding a copy.</p>':''}
     ${f.orientation!==1?'<p>Display uses the camera orientation. Ground control marking requires an unrotated original.</p>':''}
     ${f.metadataWarning?`<p class="map-warning">${esc(f.metadataWarning)}</p>`:''}
     ${photoEvidence(f)}
     ${updated?`<button id="inspect-check" class="wide">${f.inspection?'Recheck this photo':'Check this photo'}</button>`:''}
     <details><summary>Camera tags and checksum</summary>
       ${f.shutter?`<p>Shutter · ${esc(f.shutter)}</p>`:''}${f.altitudeType?`<p>Height source · ${esc(f.altitudeType)}</p>`:''}
       ${Object.entries(f.telemetry||{}).map(([k,v])=>`<p>${esc(k)} · ${esc(v)}</p>`).join('')}
       <small>SHA-256</small><code>${esc(f.sha256)}</code></details>
     ${updated?`<h3>${excluded?'Excluded from next run':'Included in photo selection'}</h3>
     ${excluded?`<p>${esc(excluded.reason)}</p>`:'<label>Reason for exclusion<input id="inspect-reason" maxlength="180" placeholder="Motion blur, duplicate, obstruction"></label>'}
     <button id="inspect-choice" class="wide ${excluded?'primary':''}">${excluded?'Restore to selection':'Exclude from next run'}</button>`:
       `<h3>${excluded?'Excluded from the reconstruction':'Included in the reconstruction'}</h3>${excluded?`<p>${esc(excluded.reason)}</p>`:''}`}
     <div id="inspect-info" role="status"></div>
     <small>Inspect sharpness at 1:1. ${updated?'Review nearby coverage before excluding a frame. Originals and earlier runs stay unchanged.':'Use Page Up and Page Down to compare neighboring frames.'}</small></aside></div>`;
   const previous=()=>$('inspect-prev').click(),next=()=>$('inspect-next').click();
   modal.onkeydown=e=>{
     if((e.target as HTMLElement).matches('input,textarea'))return;
     if(e.key==='PageDown'){e.preventDefault();next();}
     if(e.key==='PageUp'){e.preventDefault();previous();}
   };
   $('inspect-prev').onclick=()=>inspect(index-1);$('inspect-next').onclick=()=>inspect(index+1);
   $('inspect-close').onclick=()=>{if(leave())modal?.close();};
   if($('inspect-reason'))$('inspect-reason').oninput=()=>{dirty=!!val('inspect-reason');};
   const notes=$('inspect-info');
   if(updated)$('inspect-check').onclick=async()=>{
     if(locked||!leave())return;
     locked=true;notes.textContent='Checking original…';
     const finishCheck=spacing.beginCheck();
     try{
       f.inspection=await api<NonNullable<Scannable['inspection']>>('processing/scan-photo',{id:c.id,name:f.name,sha256:f.sha256});
       if(!live)return;
       scanner?.update();dirty=false;locked=false;inspect(active);
     }catch(e){notes.textContent=e instanceof Error?e.message:String(e);notes.className='map-warning';}
     finally{locked=false;finishCheck();}
   };
   if(updated)$('inspect-choice').onclick=async()=>{
     if(locked)return;locked=true;
     try{
       const answer=await api<Reviewed>('processing/photo-review',{id:c.id,name:f.name,sha256:f.sha256,
         action:excluded?'include':'exclude',reason:val('inspect-reason'),reviewRevision:c.reviewRevision});
       if(!live)return;
       c.excludedPhotos=answer.excludedPhotos;c.reviewRevision=answer.reviewRevision;updated(answer);
       selection();spacing.refresh();dirty=false;locked=false;inspect(active);
     }catch(e){notes.textContent=e instanceof Error?e.message:String(e);notes.className='map-warning';}
     finally{locked=false;}
   };
   const width=f.width,height=f.height;
   if(failed(f)){
     $('inspect-view').innerHTML=`<div class="photo-unavailable">${icon('photo',40)}
      <b>Full image unavailable</b><span>${esc(problem(f))}</span>
      <small>Location and camera details are from the original import.</small></div>`;
   }else if(width&&height&&/\.(?:jpe?g|png|tiff?)$/i.test(f.name)){
     const rotate=(f.orientation||1)>4;
     detail=new PixelView($('inspect-view'),rotate?height:width,rotate?width:height,
       (window,signal)=>binary('inspect-photo',{id:c.id,name:f.name,window},signal),f.name);
     detail.onerror=e=>{notes.textContent=String(e);notes.className='map-warning';};
     if(f.orientation===1&&width*height<=100_000_000){
       targetSearch($('inspect-targets'),api,{id:c.id,photo:f.name},detail,finder);
     }
   }else $('inspect-view').textContent='Preview unavailable. Use a compatible viewer for the original.';
 }
 $('photo-query').oninput=$('photo-filter').onchange=()=>{page=0;render();};
 $('photo-prev').onclick=()=>{page--;render();};$('photo-next').onclick=()=>{page++;render();};
 const spacing=mountSpacing(c,api,name=>{
   if(!rows.some(f=>f.name===name)){
     $<HTMLInputElement>('photo-query').value='';
     $<HTMLSelectElement>('photo-filter').value='';page=0;render();
   }
   const index=rows.findIndex(f=>f.name===name);
   if(index>=0)inspect(index);
 },!!updated);
 const scanner=updated&&mountCheck($('scan-box'),c.id,photos,api,spacing.beginCheck,issues=>{
   if(issues){
     $<HTMLInputElement>('photo-query').value='';
     $<HTMLSelectElement>('photo-filter').value='warning';page=0;
   }
   if(!modal)render();
 });
 render();
 return ()=>{live=false;scanner?.close();spacing.close();clear();detail?.destroy();modal?.remove();};
}
