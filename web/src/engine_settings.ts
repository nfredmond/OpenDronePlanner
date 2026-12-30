import {icon} from './icons';
import {$,count,esc,val} from './workspace';

type Memory={totalMiB:number|null;requestedGiB:number|null;limitMiB:number|null;swapMiB:number|null};
export type EngineStatus={ready:boolean;message:string;mode:string;threads:number;memory?:Memory;preview?:boolean};
type Draft={mode:string;threads:string;memory:string};

function gib(mib:number){
 return (mib/1024).toLocaleString(undefined,{maximumFractionDigits:2})+' GiB';
}

function summary(draft:Draft,online:boolean,budget?:Memory){
 const {mode,threads,memory}=draft;
 const limit=online?(budget?.limitMiB?gib(budget.limitMiB):'RAM unknown'):(memory?memory+' GiB':'Auto RAM');
 return icon('controls',15)+esc([mode==='cpu'?'CPU':'CUDA',threads?count(Number(threads),'thread'):'Set threads',limit].join(' · '));
}

function hint(online:boolean,budget?:Memory){
 if(!online)return 'Leave RAM blank to use half of Docker’s memory, up to 16 GiB. For a manual limit, enter whole GiB and leave room for other services. The first start downloads the engine.';
 const limit=budget?.limitMiB?'Worker limit '+budget.limitMiB.toLocaleString()+' MiB.':'Worker limit unknown.';
 const total=budget?.totalMiB?' Docker reported '+gib(budget.totalMiB)+' total.':'';
 return limit+total+' Finish active runs and stop the engine to change settings.';
}

/** Keep unsaved startup settings when the user changes tabs or opens a different capture. */
export function engineSettings(){
 let expanded=false,draft:Draft|undefined;
 function bar(engine:EngineStatus|null){
   if(engine?.preview)return `<section class="processing-engine" aria-label="Local preview">
     <div class="engine-indicator">${icon('records',15)} Preview data</div>
     <p id="engine-status">${esc(engine.message)}</p></section>`;
   const online=!!engine?.ready,budget=engine?.memory;
   if(online)draft=undefined;
   const values=draft??{mode:online&&engine?.mode!=='cpu'?'cuda':'cpu',threads:String(engine?.threads||8),
     memory:String(budget?.requestedGiB??'')};
   const disabled=online?'disabled':'';
   return `<section class="processing-engine" aria-label="Local processing engine">
     <div class="engine-indicator ${online?'online':''}"><i></i>Local engine</div>
     <p id="engine-status">${esc(engine?.message||'Checking engine…')}</p>
     <button aria-expanded="${expanded}" aria-controls="engine-actions" id="engine-settings" title="Engine settings">${summary(values,online,budget)}</button>
     ${online?'<button id="engine-stop">Stop</button><button id="webodm-open" class="primary">Full WebODM ↗</button>':'<button id="engine-start">Start engine</button>'}
     <div id="engine-actions" class="engine-actions" ${expanded?'':'hidden'}>
      <label>Acceleration<select id="engine-mode" ${disabled}><option value="cpu">CPU · all computers</option>
       <option value="cuda" ${values.mode==='cuda'?'selected':''}>NVIDIA CUDA · optional</option></select></label>
      <label>CPU threads<input id="engine-threads" type="number" required min="1" step="1" value="${esc(values.threads)}" ${disabled}></label>
      <label>Worker RAM · GiB
       ${online?`<output>${budget?.limitMiB?gib(budget.limitMiB):'Unknown'}</output>`:
        `<input id="engine-memory" type="number" min="1" step="1" inputmode="numeric" placeholder="Auto" value="${esc(values.memory)}" aria-describedby="engine-help">`}</label>
      <small id="engine-help">${esc(hint(online,budget))}</small>
     </div></section>`;
 }
 function reveal(field:string){
   if(!expanded)$('engine-settings').click();
   $(field).scrollIntoView({block:'center'});
   $(field).focus({preventScroll:true});
 }
 function bind(){
   const toggle=$('engine-settings');
   if(!toggle)return;
   toggle.onclick=()=>{
     expanded=!expanded;
     toggle.setAttribute('aria-expanded',String(expanded));
     $('engine-actions').hidden=!expanded;
   };
   if($('engine-memory')){
     const edit=()=>{
       draft={mode:val('engine-mode'),threads:val('engine-threads'),memory:val('engine-memory')};
       toggle.innerHTML=summary(draft,false);
     };
     $('engine-mode').onchange=edit;
     $('engine-threads').oninput=edit;
     $('engine-memory').oninput=edit;
   }
   if($('engine-jump'))$('engine-jump').onclick=()=>reveal('engine-mode');
   document.querySelectorAll<HTMLButtonElement>('[data-review-memory]').forEach(button=>{
     button.onclick=()=>reveal($('engine-memory')?'engine-memory':'engine-settings');
   });
 }
 function request(){
   for(const id of ['engine-threads','engine-memory']){
     const field=$<HTMLInputElement>(id);
     if(!field.checkValidity()){
       reveal(id);
       field.reportValidity();
       throw Error(id==='engine-memory'?'Enter whole GiB above zero or leave RAM blank for automatic sizing.':'Enter a whole number of CPU threads above zero.');
     }
   }
   return {mode:val('engine-mode'),threads:Number(val('engine-threads')),workerMemoryGiB:val('engine-memory')?Number(val('engine-memory')):null};
 }
 return {bar,bind,request};
}

export function workerRecord(run:{workerLimitMiB?:number;status:string;error?:string}){
 const saved=run.workerLimitMiB?`<small>Worker limit at submission · ${gib(run.workerLimitMiB)}</small>`:'';
 if(run.status!=='Failed'||!/^not enough memory[.!]?$/i.test(run.error?.trim()||''))return saved;
 return saved+`<section class="notice memory-advice"><b>Recovery options</b>
  <p>If the engine ran out of memory, check the worker limit and Docker’s available memory. Try fewer CPU threads. For a coarser map, increase the cm/px value in Reconstruction and submit a new run. Restart keeps the existing task settings.</p>
  <button data-review-memory>Review memory settings</button></section>`;
}
