/** Temporary activity observations for the open Results tab. */
import {count,esc,type Api} from './workspace';
import './run_progress.css';

type Run={id:string;status:string;task?:string;progress?:number;restarts?:string[];engineRemoved?:string};
type Activity={lines:number|null;stage:string|null;depthMaps?:number};
type Sample={at:number;since:number;activity:Activity;increase:number|null};
type RecordState={last?:Sample;pending?:boolean;paint?:()=>void};
const clock=(ms:number)=>new Date(ms).toLocaleTimeString();

export function progressText(value?:number|null){
 if(typeof value!=='number'||!Number.isFinite(value)||value<0||value>1)return '';
 const pct=value*100;
 return pct>0&&pct<.1?'<0.1%':pct>99.9&&pct<100?'>99.9%':
   pct.toLocaleString(undefined,{maximumFractionDigits:1})+'%';
}

export function runProgress(r:Run){
 if(r.status==='Updating')return '<p role="status">Waiting for the engine to confirm the task state. Outputs are unavailable until it finishes.</p>';
 const active=r.status==='Processing'&&r.task&&!r.engineRemoved;
 const pct=r.status==='Completed'?100:
   typeof r.progress==='number'&&r.progress>=0&&r.progress<=1?r.progress*100:null;
 const display=esc(progressText(r.progress)||'Unknown');
 const bar=`<progress aria-label="Engine progress" max="100" ${pct==null?(active?'':'value="0"'):'value="'+pct+'"'}></progress>`;
 if(!active)return bar;
 return `<section class="run-activity" data-activity="${esc(r.id)}" data-attempt="${esc(r.task)}-${r.restarts?.length||0}">
   <div><strong class="activity-step" aria-live="polite">Checking the latest step…</strong><b>${display}</b></div>
   ${bar}
   <small class="activity-time"></small>
   <small>The engine percentage can stay still during a long step. Some steps write few log lines.</small>
 </section>`;
}

export function activityMonitor(api:Api){
 const records=new Map<string,RecordState>();
 function update(root:HTMLElement,capture:string,ready:boolean){
   const cards=root.querySelectorAll<HTMLElement>('[data-activity]');
   const current=new Set<string>();
   for(const card of cards){
     const run=card.dataset.activity!;
     const key=JSON.stringify([capture,run,card.dataset.attempt]);
     const step=card.querySelector<HTMLElement>('.activity-step')!;
     const when=card.querySelector<HTMLElement>('.activity-time')!;
     if(!ready){
       step.textContent='Engine connection unavailable';
       when.textContent='Showing the last saved percentage. Reconnect to check this run.';
       continue;
     }
     current.add(key);
     const state:RecordState=records.get(key)||{};
     records.set(key,state);
     function paint(){
       const sample=state.last;
       if(!sample)return;
       const {at,since,activity:{stage,lines},increase}=sample;
       const label=stage?'Latest step · '+stage:lines==null?'Log unavailable':lines===0?'Waiting for log output':'Step unknown';
       if(step.textContent!==label)step.textContent=label;
       const details=['Checked '+clock(at)];
       if(sample.activity.depthMaps!=null)details.unshift(count(sample.activity.depthMaps,'depth map')+' this pass');
       if(lines!=null){
         details.push(count(lines,'log line'));
         if(increase!=null&&increase>0)details.push('+'+increase.toLocaleString()+' since last check');
         if(increase===0)details.push('Count unchanged since '+clock(since));
       }
       when.textContent=details.join(' · ');
     }
     state.paint=()=>{if(card.isConnected)paint();};
     paint();
     if(state.pending||state.last&&Date.now()-state.last.at<15000)continue;
     state.pending=true;
     const query=new URLSearchParams({id:capture,run});
     void api<Activity>('processing/activity?'+query).catch(()=>({stage:null,lines:null})).then(activity=>{
       if(records.get(key)!==state)return;
       const at=Date.now(),prev=state.last;
       const increase=activity.lines!=null&&prev?.activity.lines!=null?activity.lines-prev.activity.lines:null;
       state.last={at,activity,increase,since:increase===0&&prev?prev.since:at};
       state.pending=false;
       state.paint?.();
     });
   }
   for(const key of records.keys())if(!current.has(key))records.delete(key);
 }
 return {update,clear:()=>records.clear()};
}

export function runControls(r:Run,ready:boolean){
 const id=esc(r.id);
 const available=!!r.task&&!r.engineRemoved;
 const disabled=!ready||!available||r.status==='Updating';
 const active=r.status==='Processing'||r.status==='Queued';
 const canRestart=['Failed','Canceled','Completed'].includes(r.status);
 const canRemove=canRestart||r.status==='Upload failed';
 return `<div class="run-actions">
   <button data-log="${id}" ${disabled?'disabled':''}>Processing log</button>
   <button data-control="cancel" data-run="${id}" ${disabled||!active?'disabled':''}>Cancel run</button>
   <button data-control="restart" data-run="${id}" ${disabled||!canRestart?'disabled':''}>Restart run</button>
   ${available?`<button data-control="remove" data-run="${id}" ${disabled||!canRemove?'disabled':''}>Remove engine copy</button>`:''}
 </div>${disabled?'':logPanel(r)}${r.engineRemoved?'<p class="notice">The engine copy of this run was removed. Originals, settings and maps saved in Analyze are still here.</p>':''}`;
}

/** Keep private snapshots inside the run that supplied them. */
function logPanel(r:Run){
 return `<div class="log-panel hidden" data-log-panel="${esc(r.id)}" data-attempt="${esc(r.task)}-${r.restarts?.length||0}">
  <div class="log-heading"><small></small><button type="button" data-hide-log>Hide log</button></div>
  <pre tabindex="0" aria-label="Private processing log" class="run-log"></pre></div>`;
}

export function keepLogs(root:HTMLElement){
 const open=new Map<string,HTMLElement>();
 for(const panel of root.querySelectorAll<HTMLElement>('[data-log-panel]:not(.hidden)')){
   panel.dataset.scrollTop=String(panel.querySelector('pre')!.scrollTop);
   open.set(panel.dataset.logPanel!,panel);
 }
 return open;
}

export function bindLogs(root:HTMLElement,api:Api,capture:string,open?:Map<string,HTMLElement>){
 for(const placeholder of root.querySelectorAll<HTMLElement>('[data-log-panel]')){
   const run=placeholder.dataset.logPanel!;
   const prior=open?.get(run);
   const panel=prior&&prior.dataset.attempt===placeholder.dataset.attempt?prior:placeholder;
   if(panel!==placeholder)placeholder.replaceWith(panel);
   const btn=panel.closest('.run-card')!.querySelector<HTMLButtonElement>('[data-log]')!;
   const log=panel.querySelector('pre')!;
   const note=panel.querySelector('small')!;
   if(panel===prior)log.scrollTop=Number(panel.dataset.scrollTop);
   btn.disabled=!!panel.dataset.reading;
   if(!panel.classList.contains('hidden'))btn.textContent='Refresh log';
   panel.querySelector<HTMLButtonElement>('[data-hide-log]')!.onclick=()=>{
     panel.classList.add('hidden');
     log.textContent='';
     btn.textContent='Processing log';
     btn.focus();
   };
   btn.onclick=async()=>{
     if(panel.dataset.reading)return;
     panel.dataset.reading='true';
     btn.disabled=true;
     note.textContent='Reading private log…';
     panel.classList.remove('hidden');
     try{
       const value=await api<unknown>('processing/log?'+new URLSearchParams({id:capture,run}));
       if(!panel.isConnected||panel.classList.contains('hidden'))return;
       const text=Array.isArray(value)?value.join('\n'):typeof value==='string'?value:'';
       log.textContent=text.replace(/\x1b\[[0-9;]*[mK]/g,'')||'No log entries yet.';
       note.textContent='Private log · Snapshot at '+clock(Date.now());
       log.scrollTop=log.scrollHeight;
       panel.scrollIntoView({block:'nearest'});
     }catch{
       log.textContent='';
       note.textContent='Log unavailable. Check the engine connection and try again.';
     }finally{
       delete panel.dataset.reading;
       const current=panel.closest('.run-card')?.querySelector<HTMLButtonElement>('[data-log]');
       if(current){
         current.disabled=false;
         if(!panel.classList.contains('hidden'))current.textContent='Refresh log';
       }
     }
   };
 }
}
