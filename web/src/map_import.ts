import {$,esc,frameFields,options,readFrame,val,type Api,type Frame} from './workspace';
import {humanSize,kindNames,type Product,type Project,type Cache} from './map_types';
import {icon} from './icons';
import {captureOptions} from './capture_index';

export async function mapJob<T>(api:Api,action:string,body:unknown){
 const ticket=await api<{job:string}>('processing/maps/'+action,body);
 for(;;){
   const r=await api<{done:boolean;result:T}>('job/'+ticket.job);
   if(r.done)return r.result;
   await new Promise(resolve=>setTimeout(resolve,550));
 }
}

export function importDialog(api:Api,projects:Project[],cid:string,done:(id:string,product:string)=>void,
                             frame?:Frame,cache?:Cache,provided?:File,sourceMap?:string){
 const dialog=document.createElement('dialog');
 dialog.className='studio map-dialog';dialog.setAttribute('aria-label','Open a map product');
 document.body.append(dialog);
 const fromRun=cache!==undefined;
 const asset=cache?.asset||'',kind=asset==='dsm.tif'?'dsm':asset==='dtm.tif'?'dtm':'ortho';
 const practice=projects.some(p=>p.id===cid&&p.practice);
 const available=projects.filter(p=>!p.practice);
 const destination=cache?.id||cid;
 if(fromRun&&!available.some(p=>p.id===destination)){
   dialog.remove();throw Error('Choose a project capture for an engine product. Keep practice data separate.');
 }
 if(!available.some(p=>p.id===cid))frame=undefined;
 const select:[string,string][]=[['','Create a new capture'],...captureOptions(available)];
 dialog.innerHTML=`<div class="section-line"><div><small class="eyebrow">${fromRun?'RECONSTRUCTION OUTPUT':'LOCAL FILE'}</small>
 <h2>${fromRun?'Save a map for analysis':'Open a GeoTIFF'}</h2></div>
 <button id="mi-close" aria-label="Close map import">${icon('close')}</button></div>
 ${fromRun?`<p><b>${esc(asset)}</b> will be saved as a dated snapshot on this computer. The original stays in WebODM.</p>`:
 `<label class="file-zone" id="mi-drop">Drop a projected GeoTIFF here or choose a file
 <input type="file" accept=".tif,.tiff" id="mi-file"><small id="mi-filename">Use a north-up, square-cell map with an embedded EPSG code.</small></label>`}
 <label>Capture<select id="mi-capture" ${fromRun?'disabled':''}>${options(select,cache?.id||cid)}</select>
 ${practice?'<small>Practice data stay separate. Create a new capture or choose an existing project.</small>':''}</label>
 <label>Map name<input id="mi-name" maxlength="120" placeholder="Site and survey date" value="${fromRun?esc(kindNames[kind]):''}"></label>
 <div class="form-pair"><label>Product<select id="mi-kind" ${fromRun?'disabled':''}>${options(Object.entries(kindNames),kind)}</select></label>
 <label>Flight date<input type="date" id="mi-date"></label></div>
 <p id="mi-hint" class="hint"></p>
 <details id="mi-frame"><summary>Datum, epoch and elevation units</summary>
 <small>Grid and horizontal units come from the GeoTIFF. Enter only details verified for this map. Leave unknown heights unresolved.</small>
 ${frame?`<div id="mi-reuse"><button id="mi-match">Copy reference details · EPSG:${esc(frame.epsg)}</button>
 <small>From ${sourceMap?'the map “'+esc(sourceMap)+'”':'the survey register'}. Verify the datum, epoch and heights before reusing them.</small></div>`:''}
 <div id="mi-fields">${frameFields('mi',undefined,true)}</div>
 ${frame?'<button id="mi-clear" hidden>Clear copied details</button>':''}</details>
 <p id="mi-message" role="status"></p><progress hidden id="mi-progress" value="0" max="1"></progress>
 <div class="studio-actions"><button id="mi-import" class="primary">${icon('open')}${fromRun?'Save and open':'Open in Analyze'}</button>
 <button id="mi-cancel">Cancel</button></div>`;
 let file=provided,pending=false,cancel=false,expected:number|undefined;
 const say=(text:string,error=false)=>{
   $('mi-message').textContent=text;$('mi-message').classList.toggle('caution',error);
 };
 const update=()=>{
   const type=val('mi-kind');
   const surface=type==='dsm'||type==='dtm';
   $('mi-hint').textContent=surface?'Elevations require a known height reference and units. An unknown reference allows visual review only.':
   type==='plan'?'Use a georeferenced design as a visual overlay. No manual scale or alignment is applied.':
   'RGB or grayscale map. For elevations, add a DSM or DTM to the same capture.';
   if(surface)$<HTMLDetailsElement>('mi-frame').open=true;
 };
 function clearDetails(){
   expected=undefined;
   $('mi-fields').innerHTML=frameFields('mi',undefined,true);
   if($('mi-clear'))$('mi-clear').hidden=true;
 }
 function selectFile(f?:File){
   if(!f||pending)return;
   if(file&&f!==file){
     clearDetails();
     say('File changed. Confirm this map’s own reference details.');
   }
   file=f;$('mi-filename').textContent=f.name+' · '+humanSize(f.size);
   $<HTMLInputElement>('mi-name').value=f.name.replace(/\.tiff?$/i,'').slice(0,120);
   const match=/(?:^|[_ -])(dtm|dsm|plan)(?:\.|[_ -])/i.exec(f.name);
   $<HTMLSelectElement>('mi-kind').value=match?match[1].toLowerCase():'ortho';update();
 }
 $('mi-kind').onchange=update;
 if(!fromRun){
   $<HTMLInputElement>('mi-file').onchange=e=>selectFile((e.target as HTMLInputElement).files?.[0]);
   $('mi-drop').ondragover=e=>e.preventDefault();
   $('mi-drop').ondrop=e=>{e.preventDefault();e.stopPropagation();selectFile(e.dataTransfer?.files[0]);};
 }
 if(frame){
   $('mi-match').onclick=()=>{
     expected=frame.epsg;
     $('mi-fields').innerHTML=frameFields('mi',frame,true);
     $('mi-clear').hidden=false;
     say('The embedded grid must match EPSG:'+expected+'. No coordinate conversion is applied.');
   };
   $('mi-clear').onclick=()=>{
     clearDetails();say('Copied details cleared. Enter the map’s own reference or leave it unknown.');
   };
 }
 $('mi-capture').onchange=()=>{
   if($('mi-reuse'))$('mi-reuse').hidden=val('mi-capture')!==cid;
   clearDetails();
   say('Capture changed. Confirm this product’s own reference details.');
 };
 $('mi-close').onclick=$('mi-cancel').onclick=()=>{if(pending){cancel=true;say('Stopping after this chunk…');}else dialog.close();};
 dialog.oncancel=e=>{if(pending){e.preventDefault();$('mi-cancel').click();}};
 dialog.onclose=()=>dialog.remove();
 const submit=$<HTMLButtonElement>('mi-import');
 submit.onclick=async()=>{
   if(pending)return;
   if(!file&&!fromRun)return say('Choose a GeoTIFF first.',true);
   if(!val('mi-name').trim())return say('Enter a name to identify this map.',true);
   if(file&&(!/\.tiff?$/i.test(file.name)||!file.size))return say('Choose a nonempty .tif or .tiff file.',true);
   const progress=$<HTMLProgressElement>('mi-progress');
   const lock=(busy:boolean)=>{
     pending=busy;progress.hidden=!busy;
     dialog.querySelectorAll<HTMLInputElement>('button,input,select').forEach(el=>el.disabled=busy||
       (fromRun&&['mi-kind','mi-capture'].includes(el.id)));
     if(busy&&file)$<HTMLButtonElement>('mi-cancel').disabled=false;
   };
   let id=val('mi-capture'),upload='';
   const body={name:val('mi-name'),kind:val('mi-kind'),date:val('mi-date'),frame:{...readFrame('mi',true),epsg:expected}};
   try{
     cancel=false;lock(true);
     if(!id){
       id=(await api<{id:string}>('processing/create',{name:body.name})).id;
       const option=new Option(body.name,id,true,true);$<HTMLSelectElement>('mi-capture').add(option);
     }
     let p:Product;
     if(cache){
       say('Saving the original output, checking its grid and calculating the checksum…');
       progress.removeAttribute('value');
       p=await mapJob<Product>(api,'cache',{...body,...cache});
     }else if(file){
       const started=await api<{upload:string}>('processing/maps/begin',{...body,id,size:file.size});
       upload=started.upload;
       const chunk=4*1024**2;
       for(let offset=0;offset<file.size;offset+=chunk){
         if(cancel)throw Error('Import canceled. The source file is unchanged.');
         say('Copying '+humanSize(offset)+' / '+humanSize(file.size)+' to this capture…');
         const q=new URLSearchParams({id,upload,offset:String(offset)});
         const r=await fetch('/api/processing/maps/chunk?'+q,{method:'POST',headers:{'X-ODP-Token':window.ODP_TOKEN},body:file.slice(offset,offset+chunk)});
         const answer=await r.json();
         if(!r.ok)throw Error(answer.error);
         progress.value=answer.received/file.size;
       }
       if(cancel)throw Error('Import canceled.');
       $<HTMLButtonElement>('mi-cancel').disabled=true;
       say('Checking grid, bands and data coverage…');
       p=await api<Product>('processing/maps/finish',{id,upload});
       upload='';
     }else throw Error('Select a file.');
     dialog.close();done(id,p.id);
   }catch(e){
     if(upload)await api('processing/maps/cancel',{id,upload}).catch(()=>{});
     if(expected)$<HTMLDetailsElement>('mi-frame').open=true;
     say(e instanceof Error?e.message:String(e),true);
     $('mi-message').scrollIntoView({block:'nearest'});
   }finally{lock(false);}
 };
 update();selectFile(provided);dialog.showModal();
}
