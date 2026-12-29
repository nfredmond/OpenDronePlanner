import {$,esc,type Api} from './workspace';

type Inspection={
 state:'changed'|'missing'|'decoded'|'unsupported'|'unreadable';
 checked:string;sha256:string;detail?:number;frames?:number;patchSize?:number;darkPct?:number;lightPct?:number;
};
export type Scannable={name:string;kind:string;sha256:string;inspection?:Inspection;checkEnding?:boolean};
type SetOfPhotos={files:Scannable[];excludedPhotos?:{name:string}[]};
export function problem(f:Scannable){
 switch(f.inspection?.state){
   case 'changed':return 'Checksum mismatch. Restore the exact original and recheck, or exclude this photo.';
   case 'missing':return 'Original missing. Restore the exact file and recheck, or exclude this photo.';
   case 'unreadable':return 'Could not decode the image. Check the card or backup for a complete original.';
   case 'decoded':return '';
   default:return f.checkEnding?'JPEG ending could not be confirmed. Run the full check.':'';
 }
}

export function selectedWarnings(c:SetOfPhotos){
 const omitted=new Set(c.excludedPhotos?.map(o=>o.name));
 return c.files.filter(f=>f.kind==='photo'&&!omitted.has(f.name)&&problem(f));
}

export function warningSummary(c:SetOfPhotos){
 const issues=selectedWarnings(c);
 if(!issues.length)return '';
 return `<div class="map-warning"><b>Check ${issues.length} selected ${issues.length===1?'photo':'photos'} before starting.</b>
   <p>Review file warnings in Media. If an original is damaged, recover it from a backup in a new capture or exclude it after checking coverage.</p>
   <details><summary>Show files</summary>${issues.map(f=>`<p>${esc(f.name)} · ${esc(problem(f))}</p>`).join('')}</details></div>`;
}

export function photoEvidence(f:Scannable){
 const read=f.inspection,issue=problem(f);
 const info=issue?`<p class="map-warning">${esc(issue)}</p>`:'';
 if(!read)return info+'<small>Full image check pending.</small>';
 const text=read.state==='decoded'?'Primary image decoded':read.state==='unsupported'?'Use a compatible viewer to inspect this format or size':'Review original';
 return `${info}<p><b>${text}</b><small>${new Date(read.checked).toLocaleString()}${(read.frames||0)>1?' · Primary frame only':''}</small></p>
   ${read.detail!=null?`<details><summary>Image detail · ${read.detail.toFixed(1)}</summary>
    <p>${read.darkPct}% very dark · ${read.lightPct}% very bright</p>
    <small>Mean change between adjacent grayscale pixels (0–255) in five ${read.patchSize} × ${read.patchSize} patches. Dark is 5 or lower and bright is 250 or higher. Low detail can reflect a uniform scene. Check focus at 1:1.</small>
   </details>`:''}`;
}

/** Requests are deliberately serial. Store each result with its original, and resume an interrupted check. */
export function mountCheck(host:HTMLElement,cid:string,files:Scannable[],api:Api,beginCheck:()=>()=>void,refresh:(problemOnly?:boolean)=>void){
 let running=false,live=true,stop=false;
 host.innerHTML=`<div class="photo-scan">
   <div><b id="check-line"></b><small id="check-explain"></small>
   <progress id="scan-progress" aria-label="Original photo checks" hidden></progress></div>
   <div class="studio-actions"><button id="scan-issues" hidden>Review warnings</button>
   <button id="scan-files"></button></div>
   <small id="scan-error" role="alert" hidden></small></div>`;
 const label=$('check-line'),note=$('check-explain'),alert=$('scan-error');
 const bar=$<HTMLProgressElement>('scan-progress'),issues=$<HTMLButtonElement>('scan-issues'),button=$<HTMLButtonElement>('scan-files');
 function update(){
   const count=files.filter(f=>f.inspection).length;
   const bad=files.filter(problem).length,unsupported=files.filter(f=>f.inspection?.state==='unsupported').length;
   label.textContent=`${count} of ${files.length} checked`+(bad?` · ${bad} file ${bad===1?'warning':'warnings'}`:'')+
     (unsupported?' · '+unsupported+' need another viewer':'');
   note.textContent=running?'Checking original hashes and decoding primary images. Leaving Media pauses after this file.':
     count===files.length?'Inspect the lowest-detail photos at 1:1. No files were excluded automatically.':
     'Checks original hashes and reads full images. A readable thumbnail can hide an incomplete file.';
   button.textContent=running?stop?'Pausing…':'Pause':count===files.length?'Recheck photos':count?'Resume check':'Check all photos';
   button.disabled=running&&stop;
   issues.hidden=running||!bad;
   bar.hidden=!running;
 }
 issues.onclick=()=>refresh(true);
 button.onclick=async()=>{
   if(running){stop=true;update();return;}
   const pending=files.filter(f=>!f.inspection);
   const batch=pending.length?pending:files;
   running=true;stop=false;alert.hidden=true;
   bar.max=batch.length;bar.value=0;update();
   const finishCheck=beginCheck();
   try{
     for(const f of batch){
       if(!live||stop)break;
       f.inspection=await api<Inspection>('processing/scan-photo',{id:cid,name:f.name,sha256:f.sha256});
       if(!live)return;
       bar.value++;update();
     }
   }catch(error){
     alert.textContent=error instanceof Error?error.message:String(error);alert.hidden=false;
   }finally{
     running=false;
     finishCheck();
     if(live){update();refresh();}
   }
 };
 update();
 return {close:()=>{live=false;},update};
}
