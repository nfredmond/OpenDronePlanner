import {$,binary,download,esc,numberText as n,options,val,type Api} from './workspace';
import './camera_positions.css';

type Selection={id:string;reviewRevision?:string;files:{name:string;kind:string;camera?:string}[]};
export type CameraDraft={mode:string;heightNote:string;file:string};
type Snapshot={source:string;total:number;matched?:number;sha256?:string;basis?:string};
type Receipt=Snapshot&{review:string;crs:string;height?:number[];horizontal?:number[];vertical?:number[];
 warnings:string[];missing:number;extra:number;missingExamples:string[];extraExamples:string[];
 offset?:{count:number;medianM:number;worstM:number;worstPhoto:string}};
const names:Record<string,string>={
 embedded:'Embedded image positions',uploaded:'Original geo.txt',csv:'Fixed RTK / PPK camera CSV',autel:'Autel XT705 · experimental weights'
};

export function cameraSummary(record?:Snapshot){
 if(!record)return '';
 return `<small>Camera input · ${esc(names[record.source]||record.source)}${record.matched!=null?' · '+record.matched+' / '+record.total+' images matched':''}
  ${record.sha256?' · SHA-256 '+esc(record.sha256):''}</small>`;
}

export function cameraForm(c:Selection,prior?:CameraDraft){
 const geo=c.files.some(f=>f.name.toLowerCase()==='geo.txt');
 const xt=c.files.some(f=>f.camera==='XT705');
 const csv=c.files.filter(f=>/\.csv$/i.test(f.name)).map(f=>[f.name,f.name] as [string,string]);
 const modes=['embedded',...(geo?['uploaded']:[]),...(csv.length?['csv']:[]),...(xt?['autel']:[])];
 const choice=prior&&modes.includes(prior.mode)?prior.mode:geo?'':'embedded';
 return `<details class="camera-source" ${geo||choice!=='embedded'?'open':''}>
  <summary>Camera positions <span id="camera-caption"></span></summary>
  <label>Position source<select id="camera-mode">
    ${geo?'<option value="">Choose the source for this run</option>':''}${options(modes.map(v=>[v,names[v]]),choice)}</select></label>
  <div id="camera-hint"></div>
  <div id="camera-overrides" hidden>
   <label id="camera-csv-row">Camera file<select id="camera-csv">${options(csv,prior?.file)}</select></label>
   <label>Source and height reference<input id="camera-height" maxlength="200" value="${esc(prior?.heightNote)}" placeholder="Receiver record, datum and height type"></label>
   <small>Use camera centers at exposure time. Verify antenna offsets, clock alignment, coordinate order and units. Leave ground control in the separate register.</small>
   <button id="camera-preview">Review camera file</button>
   <div id="camera-review" role="status"></div>
  </div>
  <div class="camera-template"><button id="camera-template">Camera CSV template</button>
    <small>Add the completed file under Media. WGS 84 longitude and latitude in degrees. Height and both uncertainty fields in meters.</small></div>
 </details>`;
}

export const cameraDraft=():CameraDraft=>({mode:val('camera-mode'),heightNote:val('camera-height'),file:val('camera-csv')});
function positionBody(){
 const d=cameraDraft();
 return {source:d.mode,heightNote:d.heightNote,file:d.file};
}
export function cameraInput(){
 const mode=val('camera-mode');
 if(!mode)throw Error('Choose a camera position source. A geo.txt file is present.');
 if(mode==='embedded')return {source:mode};
 const check=$<HTMLInputElement>('camera-confirm');
 if(!check?.checked)throw Error('Review the camera file and confirm its source, reference and units first.');
 return {...positionBody(),confirmed:true,review:check.dataset.review};
}

function result(r:Receipt){
 const range=(name:string,span:number[]|undefined,digits:number)=>span?
   `<div><dt>${name}</dt><dd>${n(span[0],digits)} to ${n(span[1],digits)} m · ${span[2]} rows</dd></div>`:'';
 const deltas=r.offset;
 return `<div class="camera-proof">
   <b>${r.matched} of ${r.total} selected photos matched</b>
   <small>${esc(r.crs)} · ${r.missing} missing · ${r.extra} other rows</small>
   ${r.basis?`<small>${esc(r.basis)}</small>`:''}
   <dl>${range('Height',r.height,3)}${range('Horizontal input',r.horizontal,5)}${range('Vertical input',r.vertical,5)}</dl>
   ${deltas?`<p>Compared with ${deltas.count} embedded positions. Median displacement ${n(deltas.medianM,3)} m, largest ${n(deltas.worstM,3)} m${deltas.worstM>.001?' at '+esc(deltas.worstPhoto):''}.</p>`:''}
   ${r.missing?`<p>Missing · ${esc(r.missingExamples.join(', '))}</p>`:''}
   ${r.extra?`<p>Other rows · ${esc(r.extraExamples.join(', '))}</p>`:''}
   ${r.warnings.map(w=>`<p class="caution">${esc(w)}</p>`).join('')}
   <label class="camera-confirm"><input id="camera-confirm" type="checkbox" data-review="${esc(r.review)}">
    I reviewed the filenames, source, reference, units and limitations.</label>
   <button id="camera-export" disabled>Save private geo.txt</button>
   <small>Includes image names and coordinates. The engine decides how camera inputs and ground control are used.</small>
 </div>`;
}

export function bindCamera(c:Selection,api:Api){
 const target=$('camera-review'),preview=$<HTMLButtonElement>('camera-preview');
 let sequence=0;
 const reset=()=>{
   sequence++;target.innerHTML='';preview.disabled=false;
   const mode=val('camera-mode');
   $('camera-caption').textContent=names[mode]||'Review required';
   $('camera-overrides').hidden=!mode||mode==='embedded';
   $('camera-csv-row').hidden=mode!=='csv';
   const hints:Record<string,string>={
     '':'A geo.txt file was found. Choose whether to use it. The original remains in this capture.',
     embedded:'Use the original photo metadata. No camera override file will be sent.',
     uploaded:'This file can replace the embedded coordinates and heights of matching images. Check its reference with the supplier.',
     csv:'Each selected photo needs one fixed solution. Enter final camera uncertainties in the template. Angles are left unchanged.',
     autel:'Experimental. Keep the original EXIF coordinates. Use twice the reported standard deviations as weights, following the engine’s DJI convention. Verify the flight record, including units and fix status.'
   };
   $('camera-hint').textContent=hints[mode];
 };
 const body=()=>({id:c.id,reviewRevision:c.reviewRevision,pairedRaw:val('paired-raw')||undefined});
 for(const id of ['camera-mode','camera-height','camera-csv','paired-raw'])$(id)?.addEventListener('input',reset);
 $('camera-template').onclick=()=>download('camera_positions.csv',
   '\ufefffilename,longitude,latitude,altitude_m,horizontal_m,vertical_m,solution\r\n','text/csv;charset=utf-8');
 preview.onclick=async()=>{
   const seq=++sequence;
   preview.disabled=true;target.textContent='Checking names and camera positions…';
   try{
     const record=await api<Receipt>('processing/camera-preview',{...body(),cameraInput:positionBody()});
     if(sequence!==seq||!target.isConnected)return;
     target.innerHTML=result(record);
     const confirm=$<HTMLInputElement>('camera-confirm'),save=$<HTMLButtonElement>('camera-export');
     confirm.onchange=()=>{save.disabled=!confirm.checked;};
     save.onclick=async()=>{
       save.disabled=true;
       try{
         const data=await binary('camera-export',{...body(),cameraInput:cameraInput()});
         if(sequence===seq&&target.isConnected&&confirm.checked)download('geo.txt',data);
       }catch(error){if(sequence===seq)target.textContent=error instanceof Error?error.message:String(error);}
       finally{save.disabled=!confirm.checked;}
     };
   }catch(error){if(sequence===seq)target.textContent=error instanceof Error?error.message:String(error);}
   finally{if(sequence===seq)preview.disabled=false;}
 };
 reset();
}
