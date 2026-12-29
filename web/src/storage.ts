import {count,esc} from './workspace';
import './storage.css';

export type Place={id:string;path:string;state:'ready'|'missing'|'different';free:number|null;active:boolean};
export type ImportCheck={accepted:string[];repairs:string[];present:string[];unsupported:string[];problems:{name:string;reason:string}[];
 required:number;free:number;folder:string;short:number;message:string};
export type EngineSpace={path:string;free:number}|null;
/** Same rule as the service: two stored copies plus 5 GB. Unknown stays unknown. */
export function engineShortage(space:EngineSpace|undefined,size:number){
 if(!space||space.free>=2*size+5*1024**3)return '';
 return `Docker's data folder ${space.path} is on a drive with ${gb(space.free)} free. This run stores two copies of the selected files there (${need(2*size)}) before working files.`;
}
export type Deleted={id:string;name:string;created?:string;files:number|null;engineRuns:number|null;folder:string;size:number|null;entry:string;place:string;deleted:string|null;legacy:boolean;erasing:boolean};
type Api=<T>(path:string,body?:unknown)=>Promise<T>;
type Job=<T>(path:string,body:unknown)=>Promise<T>;

const gb=(n:number)=>(n/1024**3).toFixed(n<10*1024**3?1:0)+' GB';
const need=(n:number)=>n<1024**3/10?Math.ceil(n/1024**2)+' MB':(Math.ceil(n/1024**3*10)/10).toFixed(1)+' GB';
const states={ready:'',missing:'Not connected',different:'Another folder is at this path'};
let open=false,typed='';

export function openStorage(){open=true;}
export function storagePanel(places:Place[]){
 const active=places.find(p=>p.active);
 if(!active)return '';
 const away=places.filter(p=>p.state!=='ready');
 const low=active.free!==null&&active.free<10*1024**3;
 return `${away.length?`<p class="capture-warning">${away.length===1?'A storage folder is':away.length+' storage folders are'} not connected. Captures saved there are hidden until you reconnect.</p>`:''}<details class="capture-storage" id="capture-storage" ${open?'open':''}>
  <summary><b>New captures save to</b><span title="${esc(active.path)}">${esc(active.path)}</span>
  <small class="${low||active.state!=='ready'?'issue':''}">${active.free===null?states[active.state]:gb(active.free)+' free'+(low?'. Large flights may not fit.':'')}</small></summary>
  <ul>${places.map(p=>`<li><label><input type="radio" name="storage-place" value="${p.id}" ${p.active?'checked':''} ${p.state==='ready'?'':'disabled'}>
   <span>${esc(p.path)}<small>${p.free===null?states[p.state]:gb(p.free)+' free'}</small></span></label>
   ${p.id==='default'?'':`<button data-forget="${p.id}">Remove from list</button>`}</li>`).join('')}</ul>
  <label class="storage-path">Add a folder or drive<input id="storage-path" value="${esc(typed)}" placeholder="E:\\Drone work" spellcheck="false"></label>
  <div class="storage-actions"><button id="storage-browse">Browse…</button><button id="storage-add">Use this folder</button></div>
  <small>Existing captures stay where they are. To reopen a library after a drive letter changes, add its folder again. Reconstruction needs separate free space on the drive that holds Docker's data.</small>
 </details>`;
}
export function bindStorage(api:Api,job:Job,perform:(fn:()=>Promise<void>)=>void,change:(fn:()=>Promise<void>)=>boolean,done:(text:string)=>Promise<void>){
 const panel=document.querySelector<HTMLDetailsElement>('#capture-storage');
 if(!panel)return;
 const input=panel.querySelector<HTMLInputElement>('#storage-path')!;
 panel.ontoggle=()=>{open=panel.open;};
 input.oninput=()=>{typed=input.value;};
 const reset=()=>panel.querySelectorAll<HTMLInputElement>('[name=storage-place]').forEach(r=>{r.checked=r.defaultChecked;});
 const send=(body:unknown,text:string)=>{
   if(!change(async()=>{
     try{await api('processing/storage',body);typed='';open=false;}
     catch(error){reset();throw error;}
     await done(text);
   }))reset();
 };
 const add=()=>{const path=input.value;send({op:'add',path},'New captures will save to the added folder.');};
 panel.querySelector<HTMLButtonElement>('#storage-add')!.onclick=add;
 input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();add();}};
 panel.querySelector<HTMLButtonElement>('#storage-browse')!.onclick=()=>perform(async()=>{
   const {path}=await job<{path:string}>('storage',{op:'browse'});
   if(path){input.value=typed=path;input.focus();}
 });
 panel.querySelectorAll<HTMLInputElement>('[name=storage-place]').forEach(r=>r.onchange=()=>send({op:'choose',place:r.value},'New captures will save to the selected folder.'));
 panel.querySelectorAll<HTMLButtonElement>('[data-forget]').forEach(b=>b.onclick=()=>send({op:'forget',place:b.dataset.forget},'Folder removed from the list. Its files were not changed.'));
}
export function moveForm(places:Place[],current:string){
 const others=places.filter(p=>p.state==='ready'&&p.path!==current);
 return others.length?`<div class="capture-move"><label>Move this capture to<select id="move-place">${others.map(p=>`<option value="${p.id}">${esc(p.path)}${p.free===null?'':' · '+gb(p.free)+' free'}</option>`).join('')}</select></label>
  <button id="move-capture">Move capture</button></div>`:'';
}
/** Deleting only sets the capture aside. Erasing is a second, separate decision. */
export function deleteForm(){
 return `<div class="capture-delete"><button id="delete-capture">Delete capture</button><small>You can restore it later from Deleted captures.</small></div>`;
}
export function bindDelete(capture:{id:string;name:string;created:string},folder:string,job:Job,perform:(fn:()=>Promise<void>)=>void,done:(text:string)=>Promise<void>){
 const button=document.querySelector<HTMLButtonElement>('#delete-capture');
 if(!button)return;
 button.onclick=()=>{
   if(!window.confirm(`Delete “${capture.name}”?\n${folder}\nCreated ${date(capture.created)} · ${capture.id.slice(0,8)}\n\nIts photos, maps and records move to Deleted captures. You can restore them until you erase the capture there.`))return;
   perform(async()=>{
     button.disabled=true;
     try{
       await job<Deleted[]>('storage',{op:'discard',id:capture.id});
       await done(`“${capture.name}” moved to Deleted captures. It still uses disk space until you erase it.`);
     }finally{button.disabled=false;}
   });
 };
}
const date=(value?:string|null)=>value&&Number.isFinite(Date.parse(value))?new Date(value).toLocaleString():'unknown';
function identity(row:Deleted){
 return [row.folder,'Created '+date(row.created),'Deleted '+date(row.deleted),'ID '+row.id.slice(0,8)+' · '+(row.legacy?'older folder':row.entry.split('.')[1].slice(-8))];
}
const sizeLabel=(size:number|null)=>size===null?'Size unknown':size<1024**2?'Under 1 MB':need(size);
let binOpen=false;
export function deletedPanel(count:number){
 if(!count){binOpen=false;return '';}
 return `<details class="capture-storage" id="capture-deleted" ${binOpen?'open':''}><summary><b>Deleted captures</b><small>${count} in this list</small></summary><ul id="deleted-list" aria-live="polite"><li><small>Measuring…</small></li></ul></details>`;
}
export function bindDeleted(api:Api,job:Job,engineReady:boolean,perform:(fn:()=>Promise<void>)=>void,done:(text:string)=>Promise<void>){
 const panel=document.querySelector<HTMLDetailsElement>('#capture-deleted');
 if(!panel)return;
 const list=panel.querySelector<HTMLUListElement>('#deleted-list')!;
 const show=async()=>{
   const rows=await api<Deleted[]>('processing/storage',{op:'deleted'}).catch(e=>e instanceof Error?e:Error(String(e)));
   if(!list.isConnected)return;
   if(rows instanceof Error){list.innerHTML=`<li><small class="issue">${esc(rows.message)}</small></li>`;return;}
   list.innerHTML=rows.map((r,i)=>`<li><b>${esc(r.name)}</b>
     ${identity(r).map(line=>`<small>${esc(line)}</small>`).join('')}
     <small>${r.files===null?'Original count unknown':count(r.files,'original')} · ${sizeLabel(r.size)}</small>
     ${r.engineRuns===null?'<small class="issue">Docker copies unknown</small>':''}
     ${r.legacy?`<button data-upgrade="${i}">Identify older folder</button>`:`${r.erasing?'<small class="issue">Erase not finished</small>':`<button data-restore="${i}">Restore</button>`}
     <button data-erase="${i}" class="danger">${r.erasing?'Retry erase':'Erase'}…</button>`}</li>`).join('')||'<li><small>Nothing to restore.</small></li>';
   list.querySelectorAll<HTMLButtonElement>('[data-upgrade]').forEach(b=>b.onclick=()=>{
     const row=rows[Number(b.dataset.upgrade)];
     if(!window.confirm(`Identify “${row.name}”?\n${identity(row).join('\n')}\n\nThis renames the older folder so the app can track this copy. It does not erase any files.`))return;
     perform(async()=>{await job('storage',{op:'upgrade',place:row.place,entry:row.entry});await done('Folder identified. Check the entry before continuing.');});
   });
   list.querySelectorAll<HTMLButtonElement>('[data-restore]').forEach(b=>b.onclick=()=>{
     const row=rows[Number(b.dataset.restore)];
     perform(async()=>{await job('storage',{op:'restore',place:row.place,entry:row.entry});await done(`“${row.name}” is back in the library.`);});
   });
   list.querySelectorAll<HTMLButtonElement>('[data-erase]').forEach(b=>b.onclick=()=>{
     const row=rows[Number(b.dataset.erase)],copies=row.engineRuns;
     const runs=copies===null?'':count(copies,'run');
     const engine=copies===null?' The capture record could not be checked. Any Docker copies will stay in place.':copies===0?'':engineReady?` Its ${runs} inside Docker will be removed too.`
       :` The engine is stopped, so its copy of ${runs} will stay inside Docker. To remove that as well, cancel and start the engine first.`;
     if(!window.confirm(`Permanently erase “${row.name}”?\n${identity(row).join('\n')}\n\nThis deletes ${row.files===null?'its files':count(row.files,'original')}, saved maps and records (${sizeLabel(row.size)}). It cannot be undone.${engine}`))return;
     perform(async()=>{
       b.disabled=true;
       try{await job('storage',{op:'erase',place:row.place,entry:row.entry,leaveEngineCopies:copies===null||(copies>0&&!engineReady)});await done(`“${row.name}” was erased.`);}
       catch(error){await show();throw error;}
       finally{b.disabled=false;}
     });
   });
 };
 panel.ontoggle=()=>{binOpen=panel.open;if(panel.open)void show();};
 if(panel.open)void show();
}
export function bindMove(id:string,job:Job,perform:(fn:()=>Promise<void>)=>void,done:(text:string,warning?:boolean)=>Promise<void>){
 const button=document.querySelector<HTMLButtonElement>('#move-capture'),place=document.querySelector<HTMLSelectElement>('#move-place');
 if(!button||!place)return;
 button.onclick=()=>{
   if(!window.confirm('Move this capture to '+place.selectedOptions[0].text+'? Between drives, every file is copied and compared before the earlier copy is removed.'))return;
   perform(async()=>{
     button.disabled=true;
     try{
       const moved=await job<{folder:string;copied:boolean;warning?:string}>('storage',{op:'move',id,place:place.value});
       const detail=moved.warning || (moved.copied?'Every file matched before the earlier copy was removed.':'');
       await done(('Capture moved to '+moved.folder+'. '+detail).trim(),!!moved.warning);
     }finally{button.disabled=false;}
   });
 };
}
/** Read dropped folders too. The browser lists a folder as one file with no content. */
export async function droppedFiles(data:DataTransfer){
 const entries=Array.from(data.items).map(i=>i.webkitGetAsEntry?.()).filter((e):e is FileSystemEntry=>!!e);
 if(!entries.some(e=>e.isDirectory))return Array.from(data.files);
 const files:File[]=[];
 const walk=async(entry:FileSystemEntry):Promise<void>=>{
   if(entry.isFile){files.push(await new Promise<File>((ok,fail)=>(entry as FileSystemFileEntry).file(ok,fail)));return;}
   const reader=(entry as FileSystemDirectoryEntry).createReader();
   for(;;){
     // Each call returns a limited batch. An empty one marks the end.
     const batch=await new Promise<FileSystemEntry[]>((ok,fail)=>reader.readEntries(ok,fail));
     if(!batch.length)return;
     for(const child of batch)await walk(child);
   }
 };
 for(const entry of entries)await walk(entry);
 return files;
}
/** Stop before the first byte if anything in the selection needs a decision. */
export function reviewImport(check:ImportCheck){
 if(check.problems.length){
   const shown=check.problems.slice(0,3).map(p=>p.name+': '+p.reason).join(' ');
   const more=check.problems.length-3;
   throw Error(`Nothing was imported. ${shown}${more>0?` ${more} more file${more===1?' has a problem.':'s have problems.'}`:''}`);
 }
 if(!check.accepted.length){
   if(check.present.length)throw Error(`All ${check.present.length} supported files are already in this capture, matched by name and size.`);
   throw Error('No supported photos, video or field files selected.');
 }
 if(check.short){openStorage();throw Error(`Nothing was imported. ${check.message} Free at least ${need(check.short)} more, or start a new capture in another storage folder.`);}
}
