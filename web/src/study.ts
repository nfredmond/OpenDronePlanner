/** An opt-in, offline workspace for examples with a separate data root. */
import {mountAnalysis} from './analysis';
import {controlFit} from './control_fit';
import {controlPhotos} from './control_photos';
import {mountPhotos} from './photo_review';
import {icon} from './icons';
import {$,binary,count,esc,options,type Api,type Rect} from './workspace';
import './study.css';

type Page='guide'|'map'|'photos'|'fit';
export type StudyStep={
 title:string;detail:string;view:Exclude<Page,'guide'>|'reference'|'alignment'|'relief';product:string;record?:string
};
type Site={
 id:string;product:string;surface?:string;title:string;camera:string;location:string;date:string;
 description:string;note:string;photos:number;crop:Rect;credit:string;doi:string;steps:StudyStep[]
};
export type Study={sites:Site[]};
type Capture=Parameters<typeof mountPhotos>[0]&{
 runs:Parameters<typeof controlFit>[0][];studyProduct:string;studyLayers:{id:string;name:string}[]
};
const pages:[Page,string,string][]=[
 ['guide','book','Study guide'],['map','analyze','Analyze'],['photos','photo','Photos'],['fit','checks','Control fit']
];

function card(site:Site,i:number){
 const date=new Date(site.date+'T00:00:00Z').toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
 return `<article data-site="${site.id}" aria-labelledby="study-title-${i}">
   <header class="study-cover">
    <img alt="" hidden>
    <span class="study-kind">${icon(site.surface?'volume':'map',15)}${site.surface?'Surface elevation':'Orthomosaic'}</span>
    <div><span>${esc(site.location)} · ${esc(date)}</span><h2 id="study-title-${i}">${esc(site.title)}</h2></div>
   </header>
   <div class="study-body">
     <div class="study-camera">${icon('photo',17)}${esc(site.camera)} <span>·</span> ${count(site.photos,'photo')}</div>
     <h3>${esc(site.description)}</h3>
     <div class="study-open">
       <button class="primary" data-open="map">${icon('map',17)}Open map</button>
       <button data-open="photos">Browse photos</button>
     </div>
     <ol>${site.steps.map((step,j)=>`<li><button data-step="${j}"><span>${j+1}</span>
       <span><b>${esc(step.title)}</b><small>${esc(step.detail)}</small></span>${icon('arrow',16)}</button></li>`).join('')}</ol>
     <p class="study-note">${esc(site.note)}</p>
     <footer>Source · ${esc(site.credit)} · CC BY 4.0<br><a href="https://doi.org/${esc(site.doi)}" rel="noreferrer" title="Open the dataset source online">${esc(site.doi)} ↗</a></footer>
   </div></article>`;
}

function loadCover(site:Site,cover:HTMLElement){
 const image=cover.querySelector('img')!;
 const kind=cover.querySelector('.study-kind')!;
 const label=kind.innerHTML;
 const read=async()=>{
   try{
     const blob=await binary('maps/preview',{id:site.id,product:site.surface||site.product,window:site.crop});
     const url=URL.createObjectURL(blob);
     try{image.src=url;await image.decode();image.hidden=false;kind.innerHTML=label;}
     finally{URL.revokeObjectURL(url);}
   }catch{
     kind.innerHTML='<button type="button">Retry preview</button>';
     kind.querySelector('button')!.onclick=()=>{kind.textContent='Loading…';void read();};
   }
 };
 void read();
}

export function mountStudy(api:Api,study:Study){
 const app=$('app'),top=app.querySelector<HTMLElement>('.topbar')!;
 document.title='OpenDronePlanner · Study library';
 app.dataset.study='true';
 top.querySelector('.title-input')?.remove();
 top.querySelector('.top-actions')?.remove();
 top.insertAdjacentHTML('beforeend',`<nav class="workflow-nav" aria-label="Study tools">
   ${pages.map(([page,key,label])=>`<button data-page="${page}">${icon(key,18)}${label}</button>`).join('')}
   </nav><span class="study-tag">Offline library</span>`);
 const guide=document.createElement('main'),detail=document.createElement('section');
 guide.className='study-guide studio';
 detail.className='study-detail studio hidden';
 guide.innerHTML=`<div class="study-inner">
  <div class="study-intro"><div><small>PHOTOGRAMMETRY</small><h1>Field studies</h1></div>
  <p>Explore a finished map, then trace the measurements back to the original photos. Your observations stay in this library.</p></div>
  <div class="study-sites">${study.sites.map(card).join('')}</div>
  <p class="study-source">The linked datasets are available online under
   <a href="https://creativecommons.org/licenses/by/4.0/" rel="noreferrer">Creative Commons Attribution 4.0</a>.
   These examples use selected photos, new reconstructions and exploratory comparisons.</p>
 </div>`;
 app.append(guide,detail);
 const controls=controlPhotos(api);
 let current=study.sites[0],currentLayer=current.product,page:Page='guide',generation=0;
 let closePhotos:(()=>void)|undefined;
 const analysis=mountAnalysis(api,()=>{},(id,layer)=>{
   const site=study.sites.find(s=>s.id===id);
   if(site){current=site;currentLayer=layer||site.product;}
 },study);
 const nav=Array.from(top.querySelectorAll<HTMLButtonElement>('[data-page]'));
 function highlight(){
   for(const button of nav){
     const active=button.dataset.page===page;
     button.classList.toggle('active',active);
     if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
   }
 }
 async function show(next:Page,site:Site,step?:StudyStep,layer=step?.product||site.product){
   if(page==='map'&&!analysis.canLeave())return;
   const ticket=++generation;
   page=next;current=site;
   closePhotos?.();closePhotos=undefined;controls.close();analysis.hide();
   guide.classList.toggle('hidden',page!=='guide');
   detail.classList.toggle('hidden',page==='guide'||page==='map');
   detail.replaceChildren();detail.scrollTop=0;
   app.dataset.workflow=page==='map'?'analyze':'process';
   highlight();
   if(page==='guide')return;
   currentLayer=layer;
   if(page==='map'){
     analysis.root.classList.remove('hidden');
     await analysis.open(site.id,undefined,layer,step);
     return;
   }
   detail.innerHTML=`<main class="capture-main">
     <header class="study-selector"><div><small>${esc(site.camera)} · ${esc(site.location)}</small>
     <h1>${esc(site.title)}</h1></div><label>Study site<select id="study-site">
       ${options(study.sites.map(s=>[s.id,s.title]),site.id)}</select></label></header>
     <div id="study-content" role="status">Opening saved records…</div></main>`;
   const select=$<HTMLSelectElement>('study-site'),content=$('study-content');
   select.onchange=()=>void show(next,study.sites[select.selectedIndex]);
   try{
     const capture=await api<Capture>('processing/capture?id='+site.id+'&product='+layer);
     if(ticket!==generation)return;
     if(capture.id!==site.id||capture.files.filter(f=>f.kind==='photo').length!==site.photos||
        capture.runs.length!==1||capture.studyProduct!==layer||!capture.studyLayers.some(p=>p.id===layer))
       throw Error('The original photo list differs from this study. Restore the complete library.');
     const run=capture.runs[0];
     content.insertAdjacentHTML('beforebegin',`<div class="study-run">
       <label>Map or surface<select id="study-layer">${options(capture.studyLayers.map(p=>[p.id,p.name]),layer)}</select></label>
       <span>Run ${esc(run.id.slice(0,8))} · ${count(site.photos-(capture.excludedPhotos?.length||0),'submitted photo')}</span>
     </div>`);
     const picker=$<HTMLSelectElement>('study-layer');
     picker.onchange=()=>void show(next,site,undefined,picker.value);
     content.removeAttribute('role');
     if(next==='photos'){
       content.innerHTML=`<div class="capture-metrics"></div>
         <section class="capture-map-section" id="spacing-review" tabindex="-1" aria-label="Photo spacing"></section>`;
       closePhotos=mountPhotos(capture,api);
     }else{
       const fit=run.controlFit?.state==='matched'&&run.controlFit.inspection?controlFit(run,true):'';
       const reason=run.control?.source==='none'?'No ground control was submitted for this map.':
         'This run has no verified control photo review.';
       content.innerHTML=`<p class="study-note">${esc(site.note)}</p>
        <article class="run-card">${fit||`<h3>${reason}</h3><p>Choose another map above to review a different run.</p>`}</article>
        <div class="study-open">${site.steps.map((s,i)=>(s.view==='reference'&&s.product===layer)||(s.view==='fit'&&s.product!==layer&&!fit)?
          `<button data-review="${i}">${icon(s.view==='fit'?'checks':'point',17)}${esc(s.title)}</button>`:'').join('')}</div>`;
       content.querySelectorAll('details').forEach(el=>el.open=true);
       controls.bind(content,site.id);
       content.querySelectorAll<HTMLButtonElement>('[data-review]').forEach(b=>{
         const target=site.steps[Number(b.dataset.review)];
         b.onclick=()=>void show(target.view==='fit'?'fit':'map',site,target);
       });
     }
   }catch(e){
     if(ticket!==generation)return;
     content.textContent=e instanceof Error?e.message:'This study could not be opened.';
     const retry=document.createElement('button');retry.textContent='Try again';
     retry.onclick=()=>void show(next,site,step,layer);content.append(' ',retry);
   }
 }
 nav.forEach(b=>b.onclick=()=>{
   const next=b.dataset.page as Page;
   if(next!==page)void show(next,current,undefined,currentLayer);
 });
 guide.querySelectorAll<HTMLElement>('[data-site]').forEach((el,i)=>{
   const site=study.sites[i];
   loadCover(site,el.querySelector('.study-cover')!);
   el.querySelectorAll<HTMLButtonElement>('[data-open]').forEach(b=>b.onclick=()=>void show(b.dataset.open as Page,site));
   el.querySelectorAll<HTMLButtonElement>('[data-step]').forEach(b=>b.onclick=()=>{
     const step=site.steps[Number(b.dataset.step)];
     void show(step.view==='photos'||step.view==='fit'?step.view:'map',site,step);
   });
 });
 void show('guide',current);
}
