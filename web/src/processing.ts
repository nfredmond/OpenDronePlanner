import {count} from './workspace';
import {controlFit,type ControlFit} from './control_fit';
import {activityMonitor,bindLogs,keepLogs,logPanel,runProgress} from './run_progress';
import {cameraForm,cameraDraft,cameraInput,cameraSummary,bindCamera,type CameraDraft} from './camera_positions';
import {bindRecipe,engineOptions,recipeForm,type Recipe} from './reconstruction';
import {mountAnalysis} from './analysis';
import {icon} from './icons';
import type {Cache} from './map_types';
import './processing.css';
import {bindDelete,bindDeleted,bindMove,bindStorage,deleteForm,droppedFiles,engineShortage,moveForm,reviewImport,type EngineSpace,type ImportCheck,type Place} from './storage';
import {engineSettings,workerRecord,type EngineStatus} from './engine_settings';
import {bindLibrary,library,practiceSite,welcome} from './capture_library';
import type {CaptureEntry,CaptureIndex} from './capture_index';
import {mountPhotos,reviewSelection,type Reviewed,type Omitted} from './photo_review';
import {selectedWarnings} from './photo_check';
import {mountControl,type Summary} from './control';
type FileRecord={name:string;size:number;sha256:string;kind:string;width?:number;height?:number;gps?:number[];camera?:string;metadataWarning?:string;orientation?:number;captured?:string;exposure?:number;focalLength?:number;telemetry?:Record<string,number>};
type Audit={pairedRaw:string[];duplicates:number;withoutGPS:number;withoutTime:number;rotated:number;cameras:string[];sizes:[number,number][];rtkFlags:Record<string,number>;reportedRanges?:Record<string,[number,number,number]>;hasGeo:boolean};
type Run={id:string;controlFit?:ControlFit;workerLimitMiB?:number;engineRemoved?:string;positions?:Parameters<typeof cameraSummary>[0];photoWarnings?:Omitted[];omittedPhotos?:Omitted[];inputs?:{kind:string}[];shotRecord?:{count:number};control?:{hash:string|null;source:string;supplied:number|null};upstreamChanged?:boolean;restarts?:string[];created:string;status:string;task?:string;project?:number;progress?:number;uploaded:number;total:number;mode:string;assets?:string[];error?:string;options:Record<string,unknown>;statistics?:{gsd?:number;area?:number;pointcloud?:{points?:number}};imagesCount?:number;processingTime?:number};
type Capture=Reviewed&{id:string;register?:Summary;audit?:Audit;name:string;created:string;files:FileRecord[];runs:(Run & {engineReview?:{messages:string[]}})[];mission?:{name:string;points:unknown[]};notes:string;client:string;operator:string;findings:string;limitations:string};
type Engine=EngineStatus&{busy:boolean;task?:string;freeGB:number;storage:Place[];engineSpace?:EngineSpace;presets:Record<string,Recipe>};
type Option={name:string;type:string;domain?:unknown[];help?:string;value?:unknown};
type Api=<T>(path:string,body?:unknown)=>Promise<T>;
const esc=(v:unknown)=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const bytes=(n:number)=>n>1024**3?(n/1024**3).toFixed(2)+' GB':(n/1024**2).toFixed(1)+' MB';
export function mountProcessing(api:Api,getMission:()=>unknown,onPlan:(review:boolean)=>void){
 let lastCapture='',active='plan',polling=false;
 const settings=engineSettings();
 const activity=activityMonitor(api);
 const filters={query:'',client:'',place:0};
 let edited=false;
 const drafts=new Map<string,{preset:string;options:string;choice:string;pair:string;camera:CameraDraft}>();
 function canSwitch(clear=true){
   if(busy){message('Wait for the current operation to finish.',true);return false;}
   if(edited&&!window.confirm('Discard the unsaved capture edits? Saved originals and runs will remain.'))return false;
   if(clear)edited=false;
   return true;
 }
 function remember(){
   if(!selected||!$('custom-options'))return;
   drafts.set(selected.id,{preset,options:$<HTMLTextAreaElement>('custom-options').value,
     camera:cameraDraft(),choice:$<HTMLSelectElement>('source-control').value,pair:$<HTMLSelectElement>('paired-raw')?.value||''});
 }
 function restore(){
   const prior=selected&&drafts.get(selected.id);
   preset=prior?.preset||'survey';advanced={};
   if(prior)try{const x=JSON.parse(prior.options);if(x&&!Array.isArray(x)&&typeof x==='object')advanced=x;}catch{/* Keep invalid text editable. */}
 }
 let cleanup:(()=>void)|undefined;
 let unavailable=0,deleted=0,openSequence=0;
 let captures:CaptureEntry[]=[],selected:Capture|null=null,engine:Engine|null=null,options:Option[]=[],busy=false,stage='media',advanced:Record<string,unknown>={},preset='survey',poll:ReturnType<typeof setInterval>|null=null;
 const nav=document.createElement('nav');nav.className='workflow-nav';nav.setAttribute('aria-label','Drone workflow');
 nav.innerHTML=[['plan','Plan','plan'],['fly','Export','export'],['process','Process','process'],['analyze','Analyze','analyze']]
   .map(([id,label,symbol])=>`<button data-workflow="${id}" class="${id==='plan'?'active':''}" aria-pressed="${id==='plan'}">${icon(symbol,17)}${label}</button>`).join('');
 document.querySelector('.topbar .brand')!.after(nav);
 document.getElementById('app')!.dataset.workflow='plan';
 const root=document.createElement('section');root.className='processing-workspace hidden';root.id='processing-workspace';root.setAttribute('aria-label','Capture processing and presentation');document.querySelector('.workspace')!.after(root);
 const $=<T extends HTMLElement=HTMLElement>(id:string)=>document.getElementById(id) as T;
 const p=<T>(path:string,body?:unknown)=>api<T>('processing/'+path,body);
 function message(text:string,error=false){$('processing-message').textContent=text;$('processing-message').className=error?'processing-message error':'processing-message';}
 async function perform(fn:()=>Promise<void>){if(busy)return;busy=true;try{await fn();}catch(e){message(e instanceof Error?e.message:String(e),true);}finally{busy=false;}}
 async function job<T>(path:string,body:unknown):Promise<T>{const {job}=await p<{job:string}>(path,body);for(;;){const r=await api<{done:boolean;result:T}>('job/'+job);if(r.done)return r.result;engine=await p<Engine>('status');if(engine.task)message(engine.task);$('engine-status').textContent=engine.message;await new Promise(r=>setTimeout(r,1000));}}
 async function refresh(){
   const sequence=++openSequence,target=selected?.id||lastCapture;
   const [status,index]=await Promise.all([p<Engine>('status'),p<CaptureIndex>('library')]);
   if(sequence!==openSequence||active!=='process')return;
   const capture=target&&index.entries.some(c=>c.id===target)?await p<Capture>('capture?id='+target):null;
   if(sequence!==openSequence||active!=='process')return;
   if(capture&&capture.id!==target)throw Error('The selected capture does not match its record.');
   engine=status;captures=index.entries;unavailable=index.unavailable;deleted=index.deleted;selected=capture;
   if(!selected)lastCapture='';
   render();
 }
 async function openWeb(){const r=await p<{native:boolean;url:string}>('open',{});if(!r.native)window.open(r.url,'odp-webodm');}
 function chooseCapture(id:string){
   if(selected?.id===id||!canSwitch())return;
   remember();
   void perform(async()=>{
     const sequence=++openSequence;
     message('Opening capture…');
     const capture=await p<Capture>('capture?id='+id);
     if(capture.id!==id)throw Error('Capture identity mismatch. Reopen the library.');
     if(sequence!==openSequence||active!=='process')return;
     selected=capture;stage='media';render();
   });
 }
 function bind(id:string,fn:()=>Promise<void>){$(id)?.addEventListener('click',()=>void perform(fn));}
 function render(preserve=false){
  if(selected)lastCapture=selected.id;
  const practice=selected&&!selected.files.length&&!selected.runs.length&&captures.find(c=>c.id===selected!.id&&c.practice);
  restore();
  const scroll=preserve?root.querySelector('.capture-main')?.scrollTop||0:0;
  const checks=new Map(preserve?Array.from(root.querySelectorAll<HTMLInputElement>('[data-delivery-asset]')).map(el=>[el.dataset.run+':'+el.dataset.deliveryAsset,el.checked]):[]);
  const fits=new Map(preserve?Array.from(root.querySelectorAll<HTMLElement>('[data-fit]')).map(el=>{
    const details=el.querySelector('details');
    return [el.dataset.fit,{open:details?.open,scroll:el.querySelector('.fit-rows')?.scrollTop||0}];
  }):[]);
  const logs=preserve?keepLogs(root):undefined;
  if(!preserve)activity.clear();
  cleanup?.();cleanup=undefined;
  root.innerHTML=`${library(captures,selected?.id||'',filters,engine?.storage,unavailable,deleted)}<main class="capture-main">
   ${settings.bar(engine)}<div id="processing-message" class="processing-message" role="status"></div>
   ${practice?practiceSite(practice,deleteForm()):selected?detail():welcome(!!captures.length)}</main>
   ${selected&&!practice&&stage==='media'?'<input id="capture-files" type="file" multiple class="hidden" accept=".jpg,.jpeg,.png,.tif,.tiff,.dng,.mp4,.mov,.lrv,.ts,.srt,.mrk,.txt,.csv,.json,.geojson,.kml,.kmz,.pdf"><input id="capture-folder" type="file" webkitdirectory multiple class="hidden">':''}`;
  root.querySelectorAll<HTMLInputElement>('[data-delivery-asset]').forEach(el=>{const value=checks.get(el.dataset.run+':'+el.dataset.deliveryAsset);if(value!==undefined)el.checked=value;});
  if(selected&&stage==='outputs'){
    root.querySelectorAll<HTMLElement>('[data-fit]').forEach(el=>{
      const saved=fits.get(el.dataset.fit),details=el.querySelector('details'),table=el.querySelector('.fit-rows');
      if(saved?.open&&details&&table){details.open=true;table.scrollTop=saved.scroll;}
    });
    if(engine?.ready)bindLogs(root,api,selected.id,logs);
    activity.update(root,selected.id,!!engine?.ready);
  }
  root.querySelector('.capture-main')!.scrollTop=scroll;
  bindLibrary(captures,filters);
  const changeStorage=(fn:()=>Promise<void>)=>{
    if(!canSwitch(false))return false;
    void perform(async()=>{
      const main=root.querySelector<HTMLElement>('.capture-main')!;
      main.inert=true;
      try{await fn();}finally{main.inert=false;}
    });
    return true;
  };
  const changed=async(text:string,warning=false)=>{remember();await refresh();edited=false;message(text,warning);};
  bindStorage(api,job,fn=>void perform(fn),changeStorage,changed);
  bindDeleted(api,job,!!engine?.ready,changeStorage,changed);
  settings.bind();
  if($('new-photo-set'))$('new-photo-set').onclick=()=>$('capture-unlinked').click();
  if($('custom-options')&&selected){
    const previous=drafts.get(selected.id);
    if(previous){
      $<HTMLTextAreaElement>('custom-options').value=previous.options;
      for(const [id,value] of [['source-control',previous.choice],['paired-raw',previous.pair]]){
        const field=$<HTMLSelectElement>(id);
        if(field&&[...field.options].some(o=>o.value===value&&!o.disabled))field.value=value;
      }
    }
    bindCamera(selected,api);
    bindRecipe(engine?.presets||{},remember);
    root.querySelector('.processing-form')?.addEventListener('input',remember);
  }
  const newCapture=(linked:boolean)=>{
    if(!canSwitch())return;
    remember();
    void perform(async()=>{
      const mission=linked?getMission() as {name:string}:null;
      selected=await p<Capture>('create',{name:mission?mission.name+' · capture':'Untitled capture',mission});
      filters.query=filters.client='';filters.place=0;stage='media';await refresh();
    });
  };
  $('capture-new').onclick=()=>newCapture(true);
  $('capture-unlinked').onclick=()=>newCapture(false);
  root.querySelectorAll<HTMLButtonElement>('[data-capture]').forEach(b=>b.onclick=()=>chooseCapture(b.dataset.capture!));
  root.querySelectorAll<HTMLButtonElement>('[data-stage]').forEach(b=>b.onclick=()=>{if(stage===b.dataset.stage||!canSwitch())return;remember();stage=b.dataset.stage!;render();});
  bind('engine-start',async()=>{if(edited)throw Error('Save this edit or change stages before starting the engine.');const request=settings.request();remember();message('Starting the engine. Downloads can take several minutes.');await job('start',request);await refresh();});
  bind('engine-stop',async()=>{if(edited)throw Error('Save this edit or change stages before stopping the engine.');remember();message('Stopping processing services…');await job('stop',{});await refresh();});bind('webodm-open',openWeb);
  $('go-analyze')?.addEventListener('click',()=>switchWorkflow('analyze'));
  root.querySelectorAll<HTMLButtonElement>('[data-cache]').forEach(b=>b.onclick=()=>switchWorkflow('analyze',{id:selected!.id,run:b.dataset.run!,asset:b.dataset.cache!}));
  if(!selected)return;
  if(stage==='report'){
    root.querySelector('.report-form')?.addEventListener('input',()=>{edited=true;});
  }
  if($('edit-capture'))$('edit-capture').onclick=()=>root.querySelector<HTMLButtonElement>('[data-stage=report]')?.click();
  if($('open-capture-map'))$('open-capture-map').onclick=()=>switchWorkflow('analyze');
  bindDelete(selected,folderOf(selected.id),job,changeStorage,async text=>{drafts.delete(selected!.id);selected=null;lastCapture='';await changed(text);});
  if(practice)return;
  if(stage==='media'&&selected.files.some(f=>f.kind==='photo')){
    cleanup=mountPhotos(selected,api,v=>{if(selected){selected.excludedPhotos=v.excludedPhotos;selected.reviewRevision=v.reviewRevision;}});
  }
  if(stage==='media')bindMove(selected.id,job,changeStorage,changed);
  if(stage==='control')cleanup=mountControl($('control-stage'),selected,api);
  if(stage==='control'){
    const node=$('control-stage');
    node.addEventListener('input',e=>{if((e.target as HTMLElement).closest('.import-grid,#field-review'))edited=true;});
    node.addEventListener('field-saved',()=>{edited=false;drafts.delete(selected!.id);});
    node.addEventListener('field-clean',()=>{edited=false;});
    node.addEventListener('field-edited',()=>{edited=true;});
  }
  bind('capture-add',async()=>$<HTMLInputElement>('capture-files').click());bind('capture-add-folder',async()=>$<HTMLInputElement>('capture-folder').click());
  const intake=(files:File[])=>{
    if(!files.length)return;
    if(busy){message('A task is in progress. Wait for it to finish, then select these files again.',true);return;}
    void perform(()=>upload(files));
  };
  for(const id of ['capture-files','capture-folder']){
    const input=$<HTMLInputElement>(id);
    if(input)input.onchange=()=>{const files=Array.from(input.files||[]);input.value='';intake(files);};
  }
  const drop=$('capture-drop');if(drop){drop.ondragover=e=>{e.preventDefault();e.stopPropagation();drop.classList.add('dragging');};drop.ondragleave=()=>drop.classList.remove('dragging');drop.ondrop=e=>{e.preventDefault();e.stopPropagation();drop.classList.remove('dragging');if(e.dataTransfer)void droppedFiles(e.dataTransfer).then(intake,()=>message('A dropped folder could not be read. Use Choose folder instead.',true));};}
  $('processing-preset')?.addEventListener('change',()=>{preset=$<HTMLSelectElement>('processing-preset').value;remember();});
  bind('processing-options',async()=>{remember();const result=await p<Option[]|{options:Option[]}>('options');advanced=engineOptions();options=Array.isArray(result)?result:result.options;render(true);});
  $('option-search')?.addEventListener('input',()=>{const q=$<HTMLInputElement>('option-search').value.toLowerCase();root.querySelectorAll<HTMLElement>('[data-option-row]').forEach(el=>el.hidden=!el.textContent?.toLowerCase().includes(q));});
  root.querySelectorAll<HTMLButtonElement>('[data-add-option]').forEach(b=>b.onclick=()=>{const name=b.dataset.addOption!,o=options.find(x=>x.name===name)!;const input=$<HTMLTextAreaElement>('custom-options');try{const value=engineOptions();value[name]=o.value??(o.type==='bool'?true:'');advanced=value;input.value=JSON.stringify(value,null,2);remember();render(true);}catch{message('Custom options must be a JSON object.',true);}});
  root.querySelectorAll<HTMLInputElement|HTMLSelectElement>('[data-option-value]').forEach(el=>el.onchange=()=>{const o=options.find(o=>o.name===el.dataset.optionValue)!;try{advanced=engineOptions();}catch{message('Correct the advanced options before editing their values.',true);return;}advanced[o.name]=o.type==='bool'?(el as HTMLInputElement).checked:['int','float'].includes(o.type)?Number(el.value):el.value;$<HTMLTextAreaElement>('custom-options').value=JSON.stringify(advanced,null,2);$('custom-options').dispatchEvent(new Event('input'));remember();});
  bind('capture-process',async()=>{
    const controlSource=$<HTMLSelectElement>('source-control').value;
    if(!controlSource)throw Error('Choose a ground control source before reconstruction.');
    const opts=engineOptions();
    const positions=cameraInput();
    const issues=selectedWarnings(selected!);
    if(issues.some(f=>['changed','missing'].includes(f.inspection?.state||'')))
      throw Error('A selected photo is missing or changed. Restore and recheck it, or exclude it in Media.');
    if(issues.length&&!window.confirm(`${count(issues.length,'selected photo')} ${issues.length===1?'has':'have'} file warnings. The engine may reject files or leave gaps. Continue with the selected files?`))return;
    const omitted=new Set((selected!.excludedPhotos||[]).map(f=>f.name));
    const low=engineShortage(engine?.engineSpace,selected!.files.filter(f=>!omitted.has(f.name)).reduce((n,f)=>n+f.size,0));
    if(low&&!window.confirm(low+' The run can fail or fill that drive. Continue anyway?'))return;
    message('Verifying originals and uploading to WebODM…');
    selected=await job<Capture>('submit',{id:selected!.id,reviewRevision:selected!.reviewRevision,
      preset:$<HTMLSelectElement>('processing-preset').value,options:opts,controlSource,cameraInput:positions,
      revision:selected!.register?.revision,pairedRaw:$<HTMLSelectElement>('paired-raw')?.value,
      acceptReadWarnings:issues.length>0,acceptLowSpace:!!low});
    stage='outputs';await refresh();
  });
  bind('capture-save-notes',async()=>{const body:Record<string,string>={id:selected!.id};for(const k of ['name','notes','operator','client','findings','limitations'])body[k]=$<HTMLInputElement>('capture-'+k).value;if(!body.name.trim())throw Error('Enter a capture name.');selected=await p<Capture>('notes',body);edited=false;await refresh();message('Capture record saved.');});
  bind('capture-refresh',async()=>{if(edited)throw Error('Save your edits before refreshing.');remember();selected=await p<Capture>('refresh',{id:selected!.id});await refresh();});
  bind('capture-report',()=>download('report','flight-report.html'));bind('capture-packet',()=>download('packet','private-flight-audit.zip'));
  root.querySelectorAll<HTMLButtonElement>('[data-asset]').forEach(b=>b.onclick=()=>void perform(()=>download('asset',b.dataset.asset!,b.dataset.run,b.dataset.asset)));
  root.querySelectorAll<HTMLButtonElement>('[data-delivery]').forEach(b=>b.onclick=()=>void perform(async()=>{const assets=Array.from(root.querySelectorAll<HTMLInputElement>('[data-delivery-asset]')).filter(x=>x.checked&&x.dataset.run===b.dataset.delivery).map(x=>x.dataset.deliveryAsset);message('Building the private archive. Large outputs stream to disk…');const result=await job<{id:string;size:number}>('delivery',{id:selected!.id,run:b.dataset.delivery,assets});const ticket=await p<{url:string}>('download-ticket',{id:selected!.id,kind:'prepared',delivery:result.id});const a=document.createElement('a');a.href=ticket.url;a.download='private-flight-record.zip';a.click();message('Delivery ready: '+bytes(result.size));}));
  root.querySelectorAll<HTMLButtonElement>('[data-control]').forEach(b=>b.onclick=()=>{if(b.dataset.control==='remove'&&!window.confirm("Remove the engine's copy of this run to free space inside Docker? Outputs you have not saved in Analyze or downloaded will be deleted. Originals stay in this capture."))return;
    if(b.dataset.control==='restart'&&selected?.runs.find(r=>r.id===b.dataset.run)?.status==='Completed'&&!window.confirm('Restart this completed task? WebODM may replace its outputs. Save any maps or files you need first.'))return;
    void perform(async()=>{selected=await p<Capture>('control',{id:selected!.id,run:b.dataset.run,action:b.dataset.control});await refresh();});});

 }
 function detail(){const c=selected!;return `<div class="capture-title"><div><small>${c.client?esc(c.client)+' · ':''}${esc(c.mission?.name?'LINKED TO '+c.mission.name:'INDEPENDENT CAPTURE')}</small><h1>${esc(c.name)}</h1></div><div class="studio-actions">
    ${stage!=='report'?'<button id="edit-capture">'+icon('edit',15)+'Edit details</button>':''}
    <button id="capture-refresh" aria-label="Refresh status" title="Refresh status">${icon('restore',15)}</button>
    <button id="open-capture-map">${icon('analyze',15)}Analyze</button></div></div><nav class="capture-tabs">${[['media','Media'],['control','Ground control'],['process','Reconstruction'],['outputs','Results'],['report','Private record']].map(([s,l])=>`<button data-stage="${s}" aria-pressed="${s===stage}" class="${s===stage?'active':''}">${l}</button>`).join('')}</nav>${stage==='media'?media(c):stage==='control'?'<div class="studio" id="control-stage"></div>':stage==='process'?processForm():stage==='outputs'?outputs(c):reportForm(c)}`;}
 function audit(c:Capture){
  const a=c.audit;if(!a)return '';
  const flags=Object.entries(a.rtkFlags).map(([flag,n])=>esc(flag)+' × '+n);
  const issues=[
   a.duplicates&&a.duplicates+' repeated photo files by checksum. Avoid duplicate views.',
   a.pairedRaw.length&&a.pairedRaw.length+' RAW and JPEG pairs. Select inputs in Reconstruction.',
   a.rotated&&a.rotated+' rotated images. Reconcile orientation before marking.',
   a.withoutTime&&count(a.withoutTime,'photo')+' without capture time.',
   a.sizes.length>1&&'Mixed image dimensions. Check crop and shooting modes.',
   a.cameras.length>1&&'Multiple cameras. Verify camera groups and calibration.'
  ].filter(Boolean);
  return `<section class="photo-audit"><h3>Capture review</h3>
  <p>${esc(a.cameras.slice(0,5).join(', ')||'Camera unknown')} · ${a.sizes.slice(0,5).map(v=>v.join(' × ')).join(', ')||'Image dimensions unknown'}</p>
  ${issues.length?`<ul>${issues.map(v=>`<li>${v}</li>`).join('')}</ul>`:''}
  <p>Camera RTK flags · ${flags.join(', ')||'None read'}. ${a.hasGeo?'geo.txt supplied. Review camera positions before reconstruction.':''} Camera positions cannot verify map accuracy.</p>
  ${Object.keys(a.reportedRanges||{}).length?`<details><summary>Reported camera uncertainty fields</summary>
  <dl class="metric-rows">${Object.entries(a.reportedRanges!).map(([k,[lo,hi,count]])=>`<div><dt>${esc(k)}</dt><dd>${lo} to ${hi} · ${count} photos</dd></div>`).join('')}</dl>
  <small>Raw XMP values. Confirm the units, solution codes, fix history and processing corrections in your receiver records.</small></details>`:''}</section>`;
 }
 function folderOf(id:string){return captures.find(x=>x.id===id)?.folder||engine?.storage?.[0]?.path||'';}
 function media(c:Capture){const photo=c.files.filter(f=>f.kind==='photo'),gps=photo.filter(f=>f.gps);return `<div class="capture-drop" id="capture-drop"><b>Drop your flight media here</b><p>Photos, videos, matching SRT files, Phantom 4 RTK exposure logs (.MRK), ground control and field records. Originals are copied and checksummed.</p><button id="capture-add" class="primary">Choose files</button> <button id="capture-add-folder">Choose folder</button><small>Large files stream in chunks. Source files stay unchanged. Match video.mp4 with video.srt. Use Analyze for finished GeoTIFF maps. Import surveyed targets under Ground control.</small></div><div class="capture-metrics"><article><b>${photo.length}</b>photos</article><article><b>${c.files.filter(f=>f.kind==='video').length}</b>videos</article><article><b>${gps.length} / ${photo.length}</b>photos with readable GPS</article><article><b>${bytes(c.files.reduce((n,f)=>n+f.size,0))}</b>original media</article></div><p class="capture-folder">Originals are in ${esc((folderOf(c.id))+' · '+c.id.slice(0,8))}</p>${moveForm(engine?.storage||[],folderOf(c.id))}${deleteForm()}${photo.length&&gps.length<photo.length?'<p class="notice">Some photos have no readable GPS. Georeferencing may require ground control or a geo.txt file. A successful reconstruction alone does not establish position or accuracy.</p>':''}${photo.length?audit(c):''}${photo.length?'<section class="capture-map-section" id="spacing-review" tabindex="-1" aria-label="Photo spacing"></section>':''}<div class="media-table"><table><thead><tr><th>Original file</th><th>Type / camera</th><th>Dimensions</th><th>Size</th><th>GPS</th><th>Time / exposure</th><th>Camera XMP tags</th></tr></thead><tbody>${c.files.map(f=>`<tr title="SHA-256: ${f.sha256}"><td>${esc(f.name)}${f.metadataWarning?`<small>${esc(f.metadataWarning)}</small>`:''}</td><td>${esc(f.camera||f.kind)}</td><td>${f.width?f.width+' × '+f.height:'—'}</td><td>${bytes(f.size)}</td><td>${f.gps?'Present':'Not read'}</td><td>${esc(f.captured||'Unknown')}<small>${f.exposure?'1/'+Math.round(1/f.exposure)+' s':''} ${f.focalLength?f.focalLength+' mm':''}</small></td><td>${Object.keys(f.telemetry||{}).length?'<details><summary>'+Object.keys(f.telemetry!).length+' tags</summary>'+Object.entries(f.telemetry!).map(([k,v])=>esc(k)+' '+esc(v)).join('<br>')+'</details>':'Unknown'}</td></tr>`).join('')}</tbody></table></div>`;}
 function processForm(){return `<div class="processing-form"><section><h2>Flight inputs</h2>${reviewSelection(selected!)}
   <label>Ground control source<select id="source-control">
   ${selected?.register||uploadedControl()?'<option value="">Select one source</option>':''}
   <option value="none">No ground control file</option>
   ${selected?.register?`<option value="register" ${selected.register.error?'disabled':''}>Guided register · ${count(selected.register.control||0,'control')}</option>`:''}
   ${uploadedControl()?`<option value="uploaded">Original ${esc(uploadedControl()!.name)} · unreviewed</option>`:''}
   </select></label>
   <small>${esc(selected?.register?.error||'Only accepted control marks enter the guided file.')} ${selected?.register?.examples?'Training data. ':''}${uploadedControl()?'Uploaded control is passed through as supplied. Verify all roles and references.':''}</small>
   ${selected?.audit?.pairedRaw.length?'<label>Matched RAW and JPEG files<select id="paired-raw"><option value="jpeg">Use JPEG only for matched pairs</option><option value="both">Submit both versions</option></select></label>':''}${cameraForm(selected!,drafts.get(selected!.id)?.camera)}
   </section>
   <section class="recipe-card"><h2>Reconstruction settings</h2><label>Processing preset<select id="processing-preset">${Object.entries(engine?.presets||{}).map(([k,v])=>`<option value="${k}" ${k===preset?'selected':''}>${esc(v.name)}</option>`).join('')}</select></label>
   ${recipeForm()}
   <details class="advanced-recipe" ${Object.keys(advanced).length||options.length||drafts.get(selected!.id)?.options?.trim()!=='{}'&&drafts.has(selected!.id)?'open':''}>
    <summary>Advanced engine options</summary>
    <label>Custom engine options · JSON<textarea id="custom-options" rows="7" spellcheck="false" placeholder='{"orthophoto-resolution": 3}'>${esc(JSON.stringify(advanced,null,2))}</textarea></label><small>Values override the preset. Resolution values are centimeters per pixel. Only options advertised by the running engine are accepted.</small>
    <button id="processing-options" ${!engine?.ready?'disabled':''}>Load all supported options</button><input id="option-search" placeholder="Search options" aria-label="Search engine options"><div class="engine-options">${options.map(o=>`<article data-option-row><button data-add-option="${esc(o.name)}">Add</button><b>${esc(o.name)}</b><small>${esc(o.type)} · default ${esc(o.value)}</small><p>${esc(o.help)}</p>${o.name in advanced?optionInput(o):''}${o.domain?`<small>${esc(JSON.stringify(o.domain))}</small>`:''}</article>`).join('')}</div>
   </details>
   ${engine?.ready?'':'<small>Reconstruction needs the local processing engine. Choose CPU or CUDA and start it when ready.</small><button class="engine-jump" id="engine-jump">Open engine settings</button>'}
   <button id="capture-process" class="primary" ${!engine?.ready?'disabled':''}>Reconstruct this capture</button>
   <small>Use full WebODM for masks, multispectral or thermal options and task alignment.</small></section></div>`;}
 function optionInput(o:Option){const value=advanced[o.name];if(Array.isArray(o.domain))return `<select aria-label="${esc(o.name)}" data-option-value="${esc(o.name)}">${o.domain.map(v=>`<option ${v===value?'selected':''}>${esc(v)}</option>`).join('')}</select>`;return `<input aria-label="${esc(o.name)}" data-option-value="${esc(o.name)}" type="${o.type==='bool'?'checkbox':['int','float'].includes(o.type)?'number':'text'}" ${o.type==='bool'&&value?'checked':''} value="${esc(value)}" step="any">`;}
 function outputs(c:Capture){const disabled=engine?.ready?'':'disabled';
   const instructions=engine?.ready
     ? '<p>Choose Analyze to save a local snapshot for measurements, checkpoint review and client delivery. Open WebODM for 3D, contours and specialist processing.</p>'
     : '<p>Start the engine to check runs, download outputs or save a new map. Maps already saved in Analyze are available offline.</p><button class="engine-jump" id="engine-jump">Open engine settings</button>';
   return `${instructions}${c.runs.map(r=>`<article class="run-card"><div class="run-heading"><h2>${esc(r.status)}</h2><small>${new Date(r.created).toLocaleString()} · ${r.mode==='cpu'?'CPU':'CUDA enabled'}</small></div>${runProgress(r)}<p>${r.status==='Uploading'?r.uploaded+' / '+r.total+' files uploaded':''}${esc(r.error||'')}</p>${workerRecord(r)}${r.statistics?`<div class="capture-metrics"><article><b>${r.shotRecord?.count??'Unknown'} / ${r.inputs?.filter(f=>f.kind==='photo').length??'?'}</b>camera records / input photos</article><article><b>${r.statistics.pointcloud?.points?.toLocaleString()??'—'}</b>dense points</article><article><b>${r.statistics.gsd?.toFixed(2)??'—'} cm</b>engine GSD</article><article><b>${r.statistics.area?.toFixed(0)??'—'} m²</b>engine coverage</article></div><small>Engine metrics. Pixel size and processing completion do not establish survey accuracy.</small>`:''}${cameraSummary(r.positions)}<p>Control input · ${esc(r.control?.source||'Not recorded')}${r.control?.supplied?' · '+count(r.control.supplied,'target'):''}${r.control?.hash?' · SHA-256 '+esc(r.control.hash):''}</p>
 ${r.engineReview?.messages?.length?`<section class="run-review"><b>Review before measuring</b><ul>${r.engineReview.messages.map(note=>`<li>${esc(note)}</li>`).join('')}</ul></section>`:''}
 ${controlFit(r)}
 ${r.omittedPhotos?.length?`<details><summary>${count(r.omittedPhotos.length,'original')} omitted from this run</summary>${r.omittedPhotos.map(f=>`<p>${esc(f.name)} · ${esc(f.reason)}</p>`).join('')}</details>`:''}
 ${r.photoWarnings?.length?`<details><summary>${r.photoWarnings.length} file warnings accepted for this run</summary>${r.photoWarnings.map(f=>`<p>${esc(f.name)} · ${esc(f.reason)}</p>`).join('')}</details>`:''}
 ${r.upstreamChanged||r.restarts?.length?'<p class="notice">Upstream task changed. Reopen each output as a new snapshot to review the current version.</p>':''}
 <div class="run-actions">${(r.assets||[]).filter(a=>['orthophoto.tif','dsm.tif','dtm.tif'].includes(a)).map(a=>`<button class="primary" ${disabled} data-cache="${esc(a)}" data-run="${r.id}">${icon('analyze')}Analyze ${a==='orthophoto.tif'?'map':a.split('.')[0].toUpperCase()}</button>`).join('')}</div>
 <div class="run-actions"><button data-log="${esc(r.id)}" ${!engine?.ready||r.engineRemoved||!r.task?'disabled':''}>Processing log</button><button data-control="cancel" data-run="${r.id}" ${!engine?.ready||!r.task||r.engineRemoved||!['Queued','Processing'].includes(r.status)?'disabled':''}>Cancel run</button><button data-control="restart" data-run="${r.id}" ${!engine?.ready||!r.task||r.engineRemoved||!['Failed','Canceled','Completed'].includes(r.status)?'disabled':''}>Restart run</button>${r.task&&!r.engineRemoved?`<button data-control="remove" data-run="${r.id}" ${!engine?.ready||!['Failed','Canceled','Completed','Upload failed'].includes(r.status)?'disabled':''}>Remove engine copy</button>`:''}</div>${logPanel(r)}${r.engineRemoved?'<p class="notice">The engine copy of this run was removed. Originals, settings and maps saved in Analyze are still here.</p>':''}
 <div class="asset-grid">${(r.assets||[]).map(a=>`<label class="asset-choice"><input type="checkbox" ${disabled} data-delivery-asset="${esc(a)}" data-run="${r.id}" ${['orthophoto.tif','dsm.tif','dtm.tif','report.pdf'].includes(a)?'checked':''}><button ${disabled} data-asset="${esc(a)}" data-run="${r.id}">↓ ${esc(a)}</button></label>`).join('')||(r.engineRemoved?'':'<p>No completed outputs recorded yet.</p>')}</div>
 ${r.status==='Completed'&&r.assets?.length?`<button class="primary" ${disabled} data-delivery="${r.id}">Build private archive with selected outputs</button>`:''}</article>`).join('')||'<div class="empty">No reconstruction runs yet. Add media and choose Reconstruction.</div>'}`;}
 function reportForm(c:Capture){const field=(key:keyof Capture,label:string,large=false)=>`<label>${label}${large?`<textarea id="capture-${key}" rows="4">${esc(c[key])}</textarea>`:`<input id="capture-${key}" value="${esc(c[key])}">`}</label>`;return `<div class="report-form"><section><h2>Field record</h2>${field('name','Capture name')}${field('client','Client / project')}${field('operator','Operator / reviewer')}${field('notes','Field notes, capture conditions and control',true)}${field('findings','Reviewed findings',true)}${field('limitations','Limitations, coordinate reference and accuracy evidence',true)}<button id="capture-save-notes" class="primary">Save report record</button></section><section class="delivery-card"><h2>Private flight archive</h2><button id="go-analyze">Open client workspace →</button><p>The report records the linked plan, imported media checksums, processing settings, output inventory, and your reviewed findings.</p><button id="capture-report">Download printable report</button><button id="capture-packet" class="primary">Download private audit packet</button><p>Open the HTML report in a browser and print to PDF. The ZIP also contains the capture manifest and linked ODP flight project. Save edits before downloading.</p><p>For a client report, open Analyze, choose the reviewed map and select Deliver.</p><small>Contains flight locations and media metadata. Review before sharing. No survey accuracy is inferred from processing completion.</small></section></div>`;}
 function uploadedControl(){return selected?.files.find(f=>f.name.toLowerCase()==='gcp_list.txt');}
 async function upload(files:File[]){
   if(!selected)throw Error('Create a capture first.');
   const id=selected.id;
   message('Checking the selection and free space…');
   const check=await p<ImportCheck>('import-check',{id,files:files.map(f=>({name:f.name,size:f.size}))});
   try{reviewImport(check);}
   catch(error){await refresh();throw error;}
   const wanted=new Set(check.accepted);
   const supported=files.filter(file=>wanted.has(file.name));
   let done=0;
   try{
     for(const file of supported){
       let stored=false;
       for(let offset=0;offset<file.size;offset+=4*1024**2){
         message(`Importing ${done+1} / ${supported.length} · ${file.name} · ${Math.round(offset/file.size*100)}%`);
         const q=new URLSearchParams({id,name:file.name,offset:String(offset),total:String(file.size)});
         const r=await fetch('/api/processing/upload?'+q,{method:'POST',headers:{'X-ODP-Token':window.ODP_TOKEN},body:file.slice(offset,offset+4*1024**2)});
         const answer=await r.json() as {error?:string;file?:unknown};
         if(!r.ok)throw Error(answer.error);
         stored=!!answer.file;
       }
       // The service names a file only after it has every byte and a checksum.
       if(!stored)throw Error(file.name+' changed or became unavailable while it was read.');
       done++;
     }
   }catch(e){
     if(done)drafts.delete(id);
     await refresh();
     const reason=e instanceof Error&&e.message!=='Failed to fetch'?e.message:'The connection to the local service was interrupted.';
     throw Error(`${done} / ${supported.length} imported. ${reason} Choose the same files again to continue. Finished files will be skipped.`);
   }
   drafts.delete(id);await refresh();
   const present=check.present.length,skipped=check.unsupported.length,repaired=check.repairs.length;
   message(`Imported ${count(done,'file')} to ${check.folder}. Source files are unchanged.`
     +(repaired?` ${repaired} damaged or missing original${repaired===1?'':'s'} restored and matched by checksum.`:'')
     +(present?` ${present} already in this capture, matched by name and size.`:'')+(skipped?` Skipped ${skipped} unsupported files.`:''));
 }
  async function download(kind:string,name:string,run?:string,asset?:string){if(edited)throw Error('Save this record before downloading.');const r=await p<{url:string}>('download-ticket',{id:selected!.id,kind,...(run?{run}:{}),...(asset?{asset}:{})});const a=document.createElement('a');a.href=r.url;a.download=name;a.click();message('Download started. Large outputs stream directly to disk.');}

 function followCapture(id:string){
   if(id!==lastCapture){
     stage='media';filters.query=filters.client='';filters.place=0;
   }
   lastCapture=id;selected=null;
 }
 const analysis=mountAnalysis(api,id=>{
   followCapture(id);stage='control';switchWorkflow('process');
 },followCapture);
 function switchWorkflow(name:string,cache?:Cache){
   if(active===name&&['analyze','process'].includes(name))return;
   if(active==='process'){
     if(!canSwitch())return;
     remember();openSequence++;activity.clear();cleanup?.();cleanup=undefined;
   }
   if(active==='analyze'&&!analysis.canLeave())return;
   if(active==='analyze')analysis.hide();
   const planning=name==='plan'||name==='fly';
   active=name;$('app').dataset.workflow=name;
   nav.querySelectorAll<HTMLButtonElement>('button').forEach(x=>{
     const selected=x.dataset.workflow===name;
     x.classList.toggle('active',selected);x.setAttribute('aria-pressed',String(selected));
   });
   document.querySelector('.workspace')!.classList.toggle('hidden',!planning);
   root.classList.toggle('hidden',name!=='process');
   if(poll)clearInterval(poll);poll=null;
   if(name==='analyze'){
     analysis.root.classList.remove('hidden');void analysis.open(lastCapture,cache);
   }else if(name==='process'){
     root.innerHTML='<main class="capture-main" role="status">Opening the local capture library…</main>';
     void refresh().catch(e=>{if(active==='process')root.textContent=String(e);});
     poll=setInterval(async()=>{
       if(busy||polling||active!=='process')return;
       polling=true;
       try{
         const previousReady=engine?.ready;
         engine=await p<Engine>('status');
         if(!busy&&active==='process'&&stage==='outputs'&&previousReady!==engine.ready)render(true);
         if($('engine-status'))$('engine-status').textContent=engine.message;
         if(selected&&stage==='outputs'&&active==='process'&&engine.ready){
           const refreshed=await p<Capture>('refresh',{id:selected.id,poll:true});
           if(!busy&&stage==='outputs'&&refreshed.id===selected?.id&&active==='process'&&JSON.stringify(refreshed.runs)!==JSON.stringify(selected.runs)){
             selected=refreshed;
             captures=captures.map(c=>c.id!==refreshed.id?c:{...c,runs:refreshed.runs.map(({id,status,progress,assets})=>({id,status,progress,assets}))});
             render(true);
           }
         }
         if(selected&&stage==='outputs'&&active==='process')activity.update(root,selected.id,engine.ready);
       }catch(e){
         if(selected&&stage==='outputs'&&active==='process')activity.update(root,selected.id,false);
         if($('processing-message'))message(String(e),true);
       }
       finally{polling=false;}
     },5000);
   }else onPlan(name==='fly');
 }
 nav.querySelectorAll<HTMLButtonElement>('button').forEach(b=>b.onclick=()=>switchWorkflow(b.dataset.workflow!));
}
