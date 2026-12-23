import {$,esc,options,val,type Api} from './workspace';
import {humanSize,kindNames,warning,type Product,type ProductRef} from './map_types';
import {mapJob} from './map_import';
import {icon} from './icons';

type Candidate={capture:string;name:string;client:string;sameClient:boolean;review:string;
  product:ProductRef&{resolution:number;size:number}};
type Matching={client:string;name:string;hidden:number;maps:Candidate[]};

export function repeatDialog(api:Api,id:string,revision:string,anchor:Product,done:(layers:Product[])=>void){
 const request={id,revision,product:anchor.id};
 const dialog=document.createElement('dialog');
 dialog.className='studio map-dialog saved-flight';
 dialog.setAttribute('aria-label','Compare a saved flight');
 document.body.append(dialog);
 const check=(key:string)=>$<HTMLInputElement>(key).checked;
 let pending=false;
 dialog.innerHTML=`<div class="section-line"><div><small class="eyebrow">REPEAT SURVEY</small>
   <h2>Compare a saved flight</h2></div><button id="repeat-close" aria-label="Close saved flights">${icon('close')}</button></div>
   <div id="repeat-list">Checking map coverage…</div>
   <div role="status" id="repeat-message"></div>
   <div class="studio-actions"><button id="repeat-save" class="primary" disabled>Copy layers</button><button id="repeat-cancel">Cancel</button></div>`;
 const status=$('repeat-message'),list=$('repeat-list'),save=$<HTMLButtonElement>('repeat-save');
 const fail=(e:unknown)=>{status.textContent=e instanceof Error?e.message:String(e);status.classList.add('caution');};
 $('repeat-close').onclick=$('repeat-cancel').onclick=()=>dialog.close();
 dialog.oncancel=e=>{if(pending)e.preventDefault();};
 dialog.onclose=()=>dialog.remove();
 dialog.showModal();
 void api<Matching>('processing/maps/related',request).then(result=>{
   if(!dialog.open)return;
   const maps=result.maps,group=new Map(maps.map(row=>[row.capture,row]));
   const destination=esc(result.name)+' · '+esc(result.client||'No client recorded');
   list.innerHTML=`<p>Copy to <b>${destination}</b><br>${esc(anchor.name)} · EPSG:${anchor.frame.epsg}</p>
    <small>Only overlapping originals with the same horizontal grid, realization and epoch appear. Check the site, alignment and height reference before measuring change.</small>
    ${result.hidden?warning('Some local map records could not be read. Check the originals in their own captures.'):''}
    ${maps.some(m=>!m.sameClient)?'<label class="check"><input type="checkbox" id="repeat-other">Show other clients</label>':''}
    <div id="repeat-captures"></div><div id="repeat-rows"></div>`;
   let shown:Candidate[]=[];
   const rows=$('repeat-rows');
   const selected=()=>shown.filter((_,i)=>check('repeat-select-'+i));
   const refresh=()=>{
     const chosen=selected(),size=chosen.reduce((total,v)=>total+v.product.size,0);
     save.disabled=!size||chosen.length>16||!!$('repeat-ack')&&!check('repeat-ack');
     save.textContent=!size?'Copy layers':`Copy ${chosen.length} ${chosen.length===1?'layer':'layers'} · ${humanSize(size)}`;
   };
   function show(){
     const source=group.get(val('repeat-id'));
     shown=maps.filter(v=>v.capture===source?.capture);
     save.disabled=true;save.textContent='Copy layers';status.textContent='';status.classList.remove('caution');
     if(!source){rows.replaceChildren();return;}
     rows.innerHTML=`${!source.sameClient?warning('The two client names differ. Copied maps can appear in deliveries from this capture.')+
       '<label class="check"><input type="checkbox" id="repeat-ack">I verified that these layers belong together.</label>':''}
       <div class="repeat-layers">${shown.map(({product:p},i)=>`<section>
        <label class="check"><input type="checkbox" id="repeat-select-${i}"><span><b>${esc(p.name)}</b>
          <small>${esc(p.date||'Undated')} · ${kindNames[p.kind]} · ${humanSize(p.size)}</small></span></label>
        <div id="repeat-info-${i}" hidden>
         <small>${(p.resolution*100).toFixed(2)} cm/cell · ${esc(p.frame.verticalName||'Height reference unknown')}</small>
         <label>Layer name in reports<input id="repeat-name-${i}" maxlength="120" value="${esc(p.name)}"></label>
         <details><summary>Original checksum</summary><code>${esc(p.sha256)}</code></details>
        </div></section>`).join('')}</div>
       <small>Each copy keeps the map pixels and embedded metadata. Photos, control points and observations stay in their original capture. Verify layer names for sharing.</small>`;
     for(let i=0;i<shown.length;i++){
       $('repeat-select-'+i).onchange=()=>{$('repeat-info-'+i).hidden=!check('repeat-select-'+i);refresh();};
     }
     if($('repeat-ack'))$('repeat-ack').onchange=refresh;
   }
   function groups(){
     const sources=Array.from(group.values()).filter(r=>r.sameClient||check('repeat-other'));
     $('repeat-captures').innerHTML=sources.length?`<label>Copy from<select id="repeat-id">
       ${options(sources.map(r=>[r.capture,r.name+' · '+(r.client||'No client recorded')]))}</select></label>`:
       `<p class="hint">No additional matching maps. Save another flight’s outputs in Analyze or add an overlapping GeoTIFF.</p>`;
     if($('repeat-id'))$('repeat-id').onchange=show;
     show();
   }
   if($('repeat-other'))$('repeat-other').onchange=groups;
   groups();
   save.onclick=async()=>{
     if(pending||save.disabled)return;
     const layers=shown.flatMap((row,i)=>check('repeat-select-'+i)?[{review:row.review,name:val('repeat-name-'+i)}]:[]);
     const otherClient=!!$('repeat-ack')&&check('repeat-ack');
     const setBusy=(v:boolean)=>{
       pending=v;
       dialog.querySelectorAll<HTMLInputElement>('button,input,select').forEach(el=>el.disabled=v);
       if(!v)refresh();
     };
     status.textContent='Copying original grids and checking file hashes…';status.classList.remove('caution');setBusy(true);
     try{
       const r=await mapJob<{products:Product[]}>(api,'copy',{...request,layers,otherClient});
       dialog.close();done(r.products);
     }catch(e){setBusy(false);fail(e);}
   };
 }).catch(fail);
}
