import {esc} from './workspace';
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
export function bindStorage(api:Api,job:Job,perform:(fn:()=>Promise<void>)=>void,done:(text:string)=>Promise<void>){
 const panel=document.querySelector<HTMLDetailsElement>('#capture-storage');
 if(!panel)return;
 const input=panel.querySelector<HTMLInputElement>('#storage-path')!;
 panel.ontoggle=()=>{open=panel.open;};
 input.oninput=()=>{typed=input.value;};
 const send=(body:unknown,text:string)=>perform(async()=>{
   try{await api('processing/storage',body);typed='';open=false;}
   catch(error){
     // Put the radio back on the folder that is still in use.
     panel.querySelectorAll<HTMLInputElement>('[name=storage-place]').forEach(r=>{r.checked=r.defaultChecked;});
     throw error;
   }
   await done(text);
 });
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
export function bindMove(id:string,job:Job,perform:(fn:()=>Promise<void>)=>void,done:(text:string)=>Promise<void>){
 const button=document.querySelector<HTMLButtonElement>('#move-capture'),place=document.querySelector<HTMLSelectElement>('#move-place');
 if(!button||!place)return;
 button.onclick=()=>{
   if(!window.confirm('Move this capture to '+place.selectedOptions[0].text+'? Between drives, every file is copied and compared before the earlier copy is removed.'))return;
   perform(async()=>{
     button.disabled=true;
     try{
       const moved=await job<{folder:string;copied:boolean}>('storage',{op:'move',id,place:place.value});
       await done('Capture moved to '+moved.folder+'.'+(moved.copied?' Every file matched before the earlier copy was removed.':''));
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
