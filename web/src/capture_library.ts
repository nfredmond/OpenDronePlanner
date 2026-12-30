import {icon} from './icons';
import {progressText} from './run_progress';
import {$,count,esc,options,val} from './workspace';
import './capture_library.css';

import {deletedPanel,storagePanel,type Place} from './storage';
import {captureLabels,dateLabel,type CaptureEntry as Entry} from './capture_index';
type State={query:string;client:string;place:number};
type Engine={ready:boolean;message:string;mode:string;threads:number;freeGB:number};

export function library(entries:Entry[],current:string,state:State,places:Place[]=[],unavailable=0,deleted=0){
 const clients=Array.from(new Set(entries.map(c=>c.client).filter(Boolean))).sort((a,b)=>a.localeCompare(b));
 const labels=captureLabels(entries);
 if(!clients.includes(state.client))state.client='';
 return `<aside class="capture-sidebar"><div class="capture-heading">
   <div><h2>Capture library</h2><small>${entries.length} saved</small></div>
   <p>One capture per flight or photo set.</p></div>
   ${unavailable?`<p class="capture-warning">${count(unavailable,'unreadable capture record')}. Check the backup before restoring.</p>`:''}
   <div class="capture-create"><button id="capture-new" class="primary">${icon('plus')}From current plan</button>
   <button id="capture-unlinked">${icon('photo')}Without a plan</button></div>
   ${entries.length?`<div class="capture-filter">
     <div>${icon('search',15)}<input type="search" id="capture-finder" placeholder="Site, client or operator" aria-label="Search captures" value="${esc(state.query)}"></div>
     ${clients.length?`<select id="client-filter" aria-label="Filter by client or project">${options([['','All clients and projects'],...clients.map(c=>[c,c] as [string,string])],state.client)}</select>`:''}
     </div>`:''}
   <div class="capture-list">
   ${entries.map((c,i)=>{
     const run=c.runs.find(r=>r.status==='Processing')||c.runs.find(r=>r.status==='Uploading')||
       c.runs.find(r=>r.status==='Queued')||c.runs.at(-1);
     const phase=c.mapCount===null?'Check map record':run?.status||(c.mapCount?'Ready to analyze':c.fileCount?'Media imported':'No originals');
     const percent=phase==='Processing'?progressText(run?.progress):'';
     const status=phase==='Processing'||phase==='Uploading'?'live':phase==='Completed'||phase==='Ready to analyze'?'complete':phase.includes('ailed')||c.mapCount===null?'issue':'idle';
     const selected=c.id===current;
     return `<button class="capture-card ${selected?'active':''}" data-capture="${c.id}" aria-pressed="${selected}">
       <b>${esc(c.name+labels[i].suffix)}</b>${c.client?`<small class="card-client">${esc(c.client)}</small>`:''}
       <small>${esc(dateLabel(c))} · ${c.photoCount?count(c.photoCount,'photo'):count(c.fileCount,'file')}${c.mapCount?' · '+count(c.mapCount,'map'):''}</small>
       <span class="${status}">${esc(phase)}${percent?' · '+esc(percent):''}</span></button>`;
   }).join('')||'<p class="capture-empty">New captures will appear here. Your originals stay on this computer.</p>'}
   <p class="capture-empty" id="capture-no-results" hidden>No matches. <button id="clear-filters">Clear filters</button></p>
   </div>${storagePanel(places)}${deletedPanel(deleted)}</aside>`;
}
export function bindLibrary(entries:Entry[],state:State){
 const list=document.querySelector<HTMLElement>('.capture-list')!;
 const cards=Array.from(list.querySelectorAll<HTMLElement>('[data-capture]'));
 const update=()=>{
   state.query=val('capture-finder');state.client=val('client-filter');
   const text=state.query.trim().toLowerCase();
   cards.forEach((card,i)=>{
     const c=entries[i];
     card.hidden=!!(state.client&&state.client!==c.client)||![c.name,c.client,c.operator,c.missionName,c.id.slice(0,8),...c.cameraDates,...c.mapDates].join(' ').toLowerCase().includes(text);
   });
   $('capture-no-results').hidden=!cards.length||cards.some(c=>!c.hidden);
 };
 if($('capture-finder'))$('capture-finder').oninput=update;
 if($('client-filter'))$('client-filter').onchange=update;
 $('clear-filters').onclick=()=>{
   $<HTMLInputElement>('capture-finder').value='';
   if($('client-filter'))$<HTMLSelectElement>('client-filter').value='';
   update();
 };
 update();list.scrollTop=state.place;
 list.onscroll=()=>{state.place=list.scrollTop;};
}

export function engineBar(engine:Engine|null,expand:boolean){
 const online=engine?.ready;
 return `<section class="processing-engine" aria-label="Local processing engine">
   <div class="engine-indicator ${online?'online':''}"><i></i>Local engine</div>
   <p id="engine-status">${esc(engine?.message||'Checking engine…')}</p>
   <button aria-expanded="${expand}" id="engine-settings">${icon('controls',15)}${online&&engine?.mode!=='cpu'?'CUDA':'CPU'} · ${engine?.threads||8} threads</button>
   ${online?'<button id="engine-stop">Stop</button><button id="webodm-open" class="primary">Full WebODM ↗</button>':'<button id="engine-start">Start engine</button>'}
   <div class="engine-actions" ${expand?'':'hidden'}>
    <label>Acceleration<select id="engine-mode" ${online?'disabled':''}><option value="cpu">CPU · all computers</option>
     <option value="cuda" ${engine?.mode!=='cpu'&&online?'selected':''}>NVIDIA CUDA · optional</option></select></label>
    <label>CPU threads<input id="engine-threads" type="number" min="1" max="128" value="${engine?.threads||8}" ${online?'disabled':''}></label>
    <small>${online?'Finish active runs and stop the engine before changing hardware.':'Reconstruction uses the local Docker engine. The first start downloads processing images.'}</small>
   </div></section>`;
}

export function welcome(hasCaptures:boolean){
 return `<div class="capture-welcome"><section class="capture-intro">
   <div><span class="eyebrow">LOCAL PHOTOGRAMMETRY</span>
   <h1>${hasCaptures?'Open a capture to continue.':'Start with your flight photos.'}</h1>
   <p>${hasCaptures?'Choose a saved flight from the library, or collect a new set of images.':'Create a capture, review your photos and mark surveyed targets before you reconstruct a map.'}</p>
   <div class="studio-actions"><button class="primary" id="new-photo-set">${icon('plus')}New photo set</button>
     <button id="go-analyze">${icon('analyze')}Open a finished map</button></div></div>
   <svg viewBox="0 0 380 292" aria-hidden="true" class="survey-illustration">
    <defs><pattern id="iso" width="48" height="24" patternUnits="userSpaceOnUse"><path d="M24 0L48 12 24 24 0 12Z" fill="none" stroke="#acd0cf" opacity=".55"/></pattern></defs>
    <rect width="380" height="292" fill="url(#iso)"/>
    <path d="M38 183 194 102 347 181 190 263Z" fill="#103848"/>
    <path d="M38 174 194 93 347 172 190 254Z" fill="#178478"/>
    <g fill="none" stroke="#a3e6c6" stroke-width="1.3">
    ${Array.from({length:8},(_,i)=>`<path transform="translate(152 ${169-4*i}) scale(${1-i*.10})" d="M-72 -4Q-82 -13 -37 -28T42 -22T66 5T-7 31T-72 -4Z"/>`).join('')}
    </g>
    <path d="M201 106 302 159 231 195 265 212" stroke="white" stroke-width="11" fill="none" opacity=".85"/>
    <path d="M38 174V88M194 93V16M347 172V88M190 254V170" fill="none" stroke="#1c6971" stroke-dasharray="4 4"/>
    <path d="M38 88 194 9 347 88 190 169Z" fill="#eafff6" fill-opacity=".7" stroke="#08675e" stroke-width="1.6"/>
    <path d="M72 88 193 27 216 39 96 100 119 112 239 51 262 63 142 124 165 136 285 75 308 87 188 148" stroke="#1e62a2" stroke-width="2.5" fill="none"/>
    <g fill="white" stroke="#1e62a2" stroke-width="2">${[[72,88],[193,27],[216,39],[96,100],[119,112],[239,51],[262,63],[142,124],[165,136],[285,75],[308,87],[188,148]].map(([x,y])=>`<circle cx="${x}" cy="${y}" r="4"/>`).join('')}</g>
   </svg></section>
   <div class="welcome-features">
     <article>${icon('photo',23)}<b>Review the flight</b><p>Check detail at full resolution. Keep blurry and duplicate photos out of a run without deleting originals.</p></article>
     <article>${icon('checks',23)}<b>Separate control and checks</b><p>Mark control in the photos. Reserve independent targets to evaluate the finished map.</p></article>
     <article>${icon('process',23)}<b>Build maps and surfaces</b><p>Reconstruct in WebODM. Save local layers to inspect terrain, compare flights and deliver reports.</p></article>
   </div>
   <p class="subtle">Only reconstruction requires Docker. You can import and analyze existing maps without starting the engine.</p>
   <p class="capture-links"><a href="https://docs.docker.com/get-started/get-docker/" target="_blank" rel="noreferrer">Install Docker ↗</a>
   <a href="https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html" target="_blank" rel="noreferrer">Optional NVIDIA setup ↗</a></p></div>`;
}

export function practiceSite(entry:Entry,actions=''){
 return `<div class="capture-welcome practice-intro">
   <small class="eyebrow">SYNTHETIC PRACTICE SITE</small>
   <h1>Explore the stockpile yard.</h1>
   <p>Two survey dates, four maps and a set of fictional targets are ready in Analyze.
   Explore the example without running the processing engine.</p>
   <div class="studio-actions">
     <button class="primary" id="open-capture-map">${icon('analyze')}Open practice maps</button>
     <button id="new-photo-set">${icon('plus')}Start a real photo set</button>
   </div>
   <div class="welcome-features">
     <article>${icon('volume',23)}<b>Measure the west pile</b><p>Inspect its outline and see how the fitted base affects the reported volume.</p></article>
     <article>${icon('compare',23)}<b>Compare March and April</b><p>Swipe between the two dates and inspect the change in the east pile.</p></article>
     <article>${icon('checks',23)}<b>Check the map</b><p>Find the four orange rings. Mark the checkerboard centers and review the offsets.</p></article>
   </div>
   <p class="subtle">${count(entry.observationCount??0,'saved observation')} · Keep real flight photos and field records in a separate capture.</p>
   ${actions}
 </div>`;
}
