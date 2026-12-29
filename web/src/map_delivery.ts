import {$,binary,download,esc,options,val,type Api} from './workspace';
import {describe,humanSize,overlap,warning,type Product,type Observation,type Check,type Catalog,labelOutcome} from './map_types';
import {mapJob} from './map_import';
import {icon} from './icons';

type Contents={review:string;files:string[];warnings:string[]};
export function delivery(host:HTMLElement,api:Api,doc:Catalog,p:Product,rows:Observation[],checks:Check[],
                         say:(text:string,error?:boolean)=>void,markDirty:()=>void){
 const previous=doc.products.filter(q=>p.kind==='ortho'&&q.kind==='ortho'&&q.sha256!==p.sha256&&q.date&&q.date<p.date&&
   (q.source.type==='example')===(p.source.type==='example')&&overlap(p,q)).sort((a,b)=>b.date.localeCompare(a.date));
 const choices:[string,string][]=[['','No checkpoint report']];
 for(const c of checks)if(c.register===doc.register?.id){
   choices.push([c.id,new Date(c.created).toLocaleString()+' · '+c.stats.nHorizontal+' H / '+c.stats.nVertical+' Z']);
 }
 host.innerHTML=`<h2>Client handoff</h2>
 <p>One reviewed map, selected observations and an optional checkpoint table. Flight records stay private.</p>
 <label>Report title<input id="ship-title" value="${esc(p.name)}" maxlength="150"></label>
 <label>Prepared for<input id="ship-client" maxlength="120" placeholder="Client or project"></label>
 <label>Prepared by<input id="ship-author" maxlength="120" placeholder="Reviewer or company"></label>
 <label>Findings<textarea id="ship-findings" rows="3" maxlength="4000" placeholder="What changed, where, and why it matters"></textarea></label>
 <label>Intended use and limitations<textarea id="ship-limits" rows="3" maxlength="4000" placeholder="State acceptable uses, gaps and review needs.">${p.source.type==='example'?'Synthetic training example only. No operational or billing use.':''}</textarea></label>
 ${rows.length?`<fieldset class="ship-rows"><legend>Include observations</legend>
 <label class="check"><input type="checkbox" id="ship-all">Select all ${rows.length}</label>
 ${rows.map((r,i)=>`<label class="check"><input type="checkbox" data-ship="${r.id}"><span>${i+1}. ${esc(r.title)}<small>${esc(labelOutcome(r))}</small></span></label>`).join('')}</fieldset>`:''}
 ${choices.length>1?`<label>Checkpoint assessment<select id="ship-checks">${options(choices)}</select></label>
 <small>Includes coordinates, reviewer, omissions and uncertainties for all registered checks in the selected assessment.</small>`:checks.length?warning('A newer register is active. Reassess before including checkpoint results.'):warning('No checkpoint assessment. The report will identify this limitation.')}
 ${rows.some(r=>r.kind==='change'||r.kind==='volume')?`<div id="ship-grid-choice" hidden>
 <label class="check"><input type="checkbox" id="ship-grids">Include signed difference GeoTIFFs</label>
 <small>One georeferenced grid per selected volume or change area. These include differences below the reporting threshold, in meters.</small></div>`:''}
 ${rows.length?`<label class="check"><input type="checkbox" id="ship-us">Add US equivalents to measurements</label>
 <small>Feet, acres, cubic yards and short tons alongside metric values in reports, the interactive map, CSV and JSON. Coordinates keep their grid units.</small>`:''}
 <label class="check"><input type="checkbox" id="ship-viewer">Include offline interactive map</label>
 <div id="ship-viewer-options" hidden><small>Includes a map preview and the selected findings. Open locally in a browser to pan, zoom and inspect. No installation or sign-in.</small>
   ${previous.length?`<label>Compare with an earlier map<select id="ship-earlier">${options([['','Current map only'],...previous.map(q=>[q.id,describe(q)] as [string,string])])}</select></label>
     <label class="check" id="ship-earlier-consent" hidden><input type="checkbox" id="ship-earlier-ack">I reviewed the earlier imagery and its site details for sharing within this map extent.</label>`:''}
 </div>
 <label class="check"><input type="checkbox" id="ship-map">Include original GeoTIFF · ${humanSize(p.size)}</label>
 <div id="ship-sensitive" hidden>${warning('The original file may contain embedded names or private location metadata.')}
 <label class="check"><input id="ship-ack" type="checkbox">I reviewed this file for sharing.</label></div>
 <p>Check site locations, layer names, text, and any client-sensitive quantities before sharing.</p>
 <button class="wide primary" id="ship-review">Review contents ${icon('arrow')}</button>
 <div id="ship-preview" aria-live="polite"></div>`;
 const selected=()=>Array.from(host.querySelectorAll<HTMLInputElement>('[data-ship]:checked')).map(el=>el.dataset.ship!);
 const checked=(id:string)=>!!$<HTMLInputElement>(id)?.checked;
 const body=()=>({id:doc.id,product:p.id,revision:doc.revision,measurements:selected(),checks:val('ship-checks'),
   includeUS:checked('ship-us'),includeViewer:checked('ship-viewer'),comparison:checked('ship-viewer')?val('ship-earlier'):'',comparisonReviewed:checked('ship-earlier-ack'),
   includeMap:checked('ship-map'),metadataReviewed:checked('ship-ack'),includeDifferences:checked('ship-grids'),
   brief:{title:val('ship-title'),author:val('ship-author'),client:val('ship-client'),findings:val('ship-findings'),limitations:val('ship-limits')}});
 let serial=0;
 const clear=()=>{serial++;$('ship-preview').replaceChildren();say('');markDirty();};
 host.querySelectorAll('input,textarea,select').forEach(el=>el.addEventListener('input',clear));
 const grids=()=>{
   if(!$('ship-grid-choice'))return;
   const ids=new Set(selected());
   const has=rows.some(r=>ids.has(r.id)&&(r.kind==='volume'||r.kind==='change'));
   $('ship-grid-choice').hidden=!has;
   if(!has)$<HTMLInputElement>('ship-grids').checked=false;
 };
 if($('ship-all'))$('ship-all').onchange=()=>{
   host.querySelectorAll<HTMLInputElement>('[data-ship]').forEach(el=>el.checked=checked('ship-all'));
   grids();
 };
 host.querySelectorAll<HTMLInputElement>('[data-ship]').forEach(el=>el.onchange=()=>{
   const item=rows.find(r=>r.id===el.dataset.ship);
   if(el.checked&&item?.stableId){
     const source=host.querySelector<HTMLInputElement>(`[data-ship="${item.stableId}"]`);
     if(source)source.checked=true;
   }
   if(!el.checked&&item?.kind==='stable'){
     for(const linked of rows.filter(r=>r.stableId===item.id)){
       host.querySelector<HTMLInputElement>(`[data-ship="${linked.id}"]`)!.checked=false;
     }
   }
   grids();
   $<HTMLInputElement>('ship-all').checked=selected().length===rows.length;
 });
 function updateComparison(){
   if(!$('ship-earlier'))return;
   $('ship-earlier-consent').hidden=!val('ship-earlier');
   $<HTMLInputElement>('ship-earlier-ack').checked=false;
 }
 $('ship-viewer').onchange=()=>{
   $('ship-viewer-options').hidden=!checked('ship-viewer');
   if($('ship-earlier'))$<HTMLSelectElement>('ship-earlier').value='';
   updateComparison();
 };
 if($('ship-earlier'))$('ship-earlier').onchange=updateComparison;
 $('ship-map').onchange=()=>{$('ship-sensitive').hidden=!checked('ship-map');$<HTMLInputElement>('ship-ack').checked=false;};
 const act=(id:string,fn:()=>Promise<void>)=>{
   const b=$<HTMLButtonElement>(id);
   b.onclick=async()=>{
     b.disabled=true;say('');
     try{await fn();}catch(e){say(e instanceof Error?e.message:String(e),true);}
     finally{b.disabled=false;}
   };
 };
 act('ship-review',async()=>{
   if(checked('ship-map')&&!checked('ship-ack'))throw Error('Review the GeoTIFF metadata before including the original.');
   const version=++serial,form=body();
   const summary=await api<Contents>('processing/maps/contents',form);
   if(version!==serial||!host.isConnected)return;
   const preview=$('ship-preview');
   preview.innerHTML=`<h3>${summary.files.length} files for the client</h3>
   <ul>${summary.files.map(f=>`<li>${esc(f)}</li>`).join('')}</ul>
   ${warning(summary.warnings.join(' '))}
   <p>No original photos, flight plan, field log, receiver setup or engine archives.</p>
   <div class="studio-actions"><button id="ship-view">Preview report</button><button id="ship-html">Save HTML</button>
   ${form.includeViewer?'<button id="ship-interactive" class="wide">Save interactive map · HTML</button>':''}
   <button id="ship-zip" class="primary wide">${icon('export')}Save client ZIP</button></div>`;
   preview.scrollIntoView({block:'nearest'});
   const report=async()=>binary('maps/report',{...form,review:summary.review});
   act('ship-view',async()=>{
     const html=await (await report()).text();
     if(version!==serial||!host.isConnected)return;
     const dialog=document.createElement('dialog');dialog.className='report-frame';
     dialog.innerHTML=`<div class="section-line"><b>Client report preview</b><button aria-label="Close report preview">${icon('close')}</button></div>
       <iframe sandbox title="Client report"></iframe>`;
     dialog.querySelector('iframe')!.srcdoc=html;
     dialog.querySelector('button')!.onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
     document.body.append(dialog);dialog.showModal();
   });
   act('ship-html',async()=>{
     const data=await report();
     if(version===serial)download('map-review.html',data);
   });
   if(form.includeViewer)act('ship-interactive',async()=>{
     say('Making a standalone map from reviewed imagery…');
     const data=await binary('maps/viewer',{...form,review:summary.review});
     if(version!==serial||!host.isConnected)return;
     download('interactive-map.html',data);
     say('Open the saved map in a browser. No network or account needed.');
   });
   act('ship-zip',async()=>{
     say('Verifying sources and preparing the handoff…');
     const result=await mapJob<{id:string;size:number}>(api,'client',{...form,review:summary.review});
     if(version!==serial||!host.isConnected)return;
     const ticket=await api<{url:string}>('processing/download-ticket',{id:doc.id,kind:'client',delivery:result.id});
     if(version!==serial||!host.isConnected)return;
     const a=document.createElement('a');a.href=ticket.url;a.download='client-map-review.zip';a.click();
     say('Client ZIP prepared · '+humanSize(result.size)+'. Open report.html to print or save a PDF.');
   });
 });
}
