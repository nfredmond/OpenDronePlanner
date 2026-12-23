import { $,download,esc,options,val,type Api } from './workspace';
import {targetName,type Target} from './field';

type Mission={targets?:Target[];nextTarget?:number};
type Open=(title:string,html:string)=>void;
type Sheet={columns:number;rows:number;board:number;side:number;pages:number;paper:string};

export function preserveNames(m:Mission){
 const targets=m.targets||[];
 for(const [i,t] of targets.entries())t.id=targetName(t,i);
 const next=m.nextTarget??1;
 m.nextTarget=Math.max(Number.isSafeInteger(next)&&next<=999999?next:1,targets.length+1);
}
export function addTarget(m:Mission,t:Target){
 preserveNames(m);
 const targets=m.targets??=[];
 const used=new Set(targets.map((point,i)=>targetName(point,i).toLowerCase()));
 let next=m.nextTarget!,name:string;
 do{name=targetName({...t,id:undefined},next-1);next++;}while(used.has(name.toLowerCase()));
 m.nextTarget=next;
 targets.push({...t,id:name});
}

export function renameTarget(open:Open,targets:Target[],index:number,save:(name:string)=>void){
 open('Target ID',`<p>Use the ID printed on the target and recorded in the field. Editing this planning pin leaves any saved survey observations unchanged.</p>
  <label class="field">Target ID<input id="target-id" maxlength="24" value="${esc(targetName(targets[index],index))}"></label>
  <p role="alert" id="target-error" class="caution"></p><button class="primary" id="target-save-id">Save ID</button>`);
 const input=$<HTMLInputElement>('target-id');
 input.focus();input.select();
 $('target-save-id').onclick=()=>{
   const name=input.value.trim();
   if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,23}$/.test(name)||/^chk-/i.test(name)){
     $('target-error').textContent='Start with a letter or number. Only dots, underscores and hyphens are allowed as separators. CHK- is reserved.';return;
   }
   if(targets.some((t,i)=>i!==index&&targetName(t,i).toLowerCase()===name.toLowerCase())){
     $('target-error').textContent='That ID already belongs to another target.';return;
   }
   $<HTMLDialogElement>('dialog').close();save(name);
 };
 input.onkeydown=e=>{if(e.key==='Enter')$('target-save-id').click();};
}

function blankRegister(targets:Target[]){
 const header='id,easting,northing,elevation,role,method,solution,horizontal,vertical,pole,occupation,correction,description';
 const rows=targets.map((t,i)=>[targetName(t,i),'','','',t.role==='scale'?'reference':t.role,
   '','','','','','','',t.role==='scale'?'Scale mark':''].join(','));
 return '\ufeff'+[header,...rows].join('\r\n')+'\r\n';
}

export function kit(open:Open,api:Api,targets:Target[],width:number,gsd?:number){
 const names=targets.length?targets.map(targetName):['T01'];
 open('Field target kit',`<div class="target-maker">
  <div class="kit-preview"><svg viewBox="0 0 120 120" aria-label="A square checkerboard with a central crossing">
    <rect width="120" height="120" fill="white"/><path d="M10 10h50v50H10zM60 60h50v50H60z"/>
    <path d="M10 10h100v100H10z" stroke="#415969" stroke-width=".5" fill="none"/>
    <circle cx="60" cy="60" r="7" stroke="#ec9c29" stroke-width="2" fill="none"/></svg>
    <div><b>Measure the crossing</b><p>Keep the surface flat, matte and secured. The orange ring is only a guide here. Confirm the same center is visible in several originals.</p></div></div>
  <label class="field">Target sheets<select id="kit-id">${options([...(names.length>1?[['','All '+names.length+' targets'] as [string,string]]:[]),...names.map((n,i)=>[n,n+(targets[i]?' · '+targets[i].role:' · practice target')] as [string,string])],names[0])}</select></label>
  <div class="grid"><label class="field">Pattern width · cm<input type="number" min="10" max="400" step="any" id="kit-width" value="${width}"></label>
  <label class="field">Paper<select id="kit-paper"><option value="letter">US Letter</option><option value="a4">A4</option><option value="shop">Full size</option></select></label></div>
  <label class="check"><input type="checkbox" id="kit-outline">Ink saver · fill marked squares with black tape or paint</label>
  <div id="kit-plan" role="status"></div>
  <p>Print at actual size. Disable fit to page. Check the printed size with a ruler and align trim marks before joining sheets. Mount on a white backing.</p>
  <button class="primary wide" id="kit-pdf">Save target PDF</button>
  ${targets.length?`<h3>Field register</h3>
   <p>Includes every planned ID and role. Coordinates stay blank. Scale marks become reference points. Enter measured values and confirm the frame before importing under Ground control.</p>
   <button id="kit-csv" class="wide">Save blank survey CSV</button>`:'<small>Add planning pins to prepare a matching field register.</small>'}</div>`);
 const info=$('kit-plan'),save=$<HTMLButtonElement>('kit-pdf');
 const fields=()=>({marks:val('kit-id')?[val('kit-id')]:names,paper:val('kit-paper'),widthCm:val('kit-width'),
   outline:$<HTMLInputElement>('kit-outline').checked});
 let ticket=0;
 async function update(){
   const seq=++ticket;
   save.disabled=true;
   try{
     const s=await api<Sheet>('field-target',fields());
     if(seq!==ticket||!info.isConnected)return;
     const print=s.paper==='shop'?'One full-size page per target':s.columns+' across × '+s.rows+' down per target';
     info.innerHTML=`<b>${s.pages} ${s.pages===1?'page':'pages'} · ${print}</b>
       <small>${Number((s.side/10).toFixed(2))} cm pattern · ${Number((s.board/10).toFixed(2))} cm with border${gsd?' · ≈ '+(s.side/10/gsd).toFixed(1)+' px at nominal GSD':''}.</small>
       ${s.pages>250?'<p class="caution">Over 250 pages. Choose a single target or full-size printing.</p>':''}
       ${Math.abs(s.side/10-width)>1e-6?'<small>To use this size in coverage estimates, change the target width in Plan.</small>':''}`;
     save.disabled=s.pages>250;
   }catch(e){if(seq===ticket)info.textContent=e instanceof Error?e.message:String(e);}
 }
 for(const id of ['kit-width','kit-paper','kit-id','kit-outline'])$(id).oninput=()=>void update();
 if($('kit-csv'))$('kit-csv').onclick=()=>download('field-register.csv',blankRegister(targets),'text/csv;charset=utf-8');
 save.onclick=async()=>{
   const body=fields(),seq=++ticket;save.disabled=true;
   try{
     const response=await fetch('/api/field-target',{method:'POST',headers:{'X-ODP-Token':window.ODP_TOKEN,'Content-Type':'application/json'},
       body:JSON.stringify({...body,print:true})});
     if(!response.ok)throw Error((await response.json()).error);
     const data=await response.blob();
     if(seq===ticket&&info.isConnected)download('targets-'+(body.marks.length===1?body.marks[0]:'set')+'-'+body.paper+'.pdf',data);
   }catch(e){if(seq===ticket)info.textContent=e instanceof Error?e.message:String(e);}
   finally{if(seq===ticket)save.disabled=false;}
 };
 void update();
}
