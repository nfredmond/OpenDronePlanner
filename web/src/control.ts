import { $, binary, cross, download, esc, frameFields, numberText, options, PixelView, readFrame, val,
  type Api, type Frame, type XY } from './workspace';
import './survey.css';
import {targetSearch} from './target_search';
import {showRevisit,type Revisit} from './occupations';

export type Summary={id:string;revision:string;error:string;control:number;check:number;reference:number;examples:boolean};
type Point={id:string;x:number;y:number;z:number|null;method:string;solution:string;role:string;horizontal:number|null;vertSigma:number|null};
type Pattern='checkerboard'|'ring';
type Mark={photo:string;point:string;x:number;y:number;excluded:boolean;initialPixel?:XY;pickMethod?:string};
export type Book={id:string;revision:string;sourceHash:string;frame:Frame;crsName:string;warnings:string[];points:Point[];marks:Mark[];setup:Record<string,string>};
type Candidate={name:string;distance:number|null;problem:string};
type Capture={id:string;files:{name:string;width?:number;height?:number}[];register?:Summary};
type Info={book:Book|null;summary:Summary|null};
type Columns={header:string[];sample:Record<string,string>[];mapping:Record<string,string>;count:number};
const labels:Record<string,string>={
 id:'Point ID',x:'Easting (X)',y:'Northing (Y)',z:'Elevation (Z)',role:'Role',method:'Method',solution:'Solution',
 horizontal:'Horizontal uncertainty',vertSigma:'Vertical uncertainty',pole:'Pole height',
 occupation:'Occupation',correction:'Correction',description:'Description'
};
const roles:[string,string][]=[['control','Control'],['check','Check'],['reference','Reference']];
const template='id,easting,northing,elevation,role,method,solution,horizontal,vertical,pole,occupation,correction,description\n';
const example=template+[
 ['A',10,15,'control'],['B',85,8,'control'],['C',92,65,'control'],['D',14,70,'control'],
 ['E',48,44,'control'],['K1',30,28,'check'],['K2',71,55,'check']
].map(([id,x,y,r])=>[id,600000+Number(x),4300000+Number(y),100,r,'example','','','','','','','Synthetic training only'].join(',')).join('\n');
const methods:[string,string][]=[['','Choose field method'],['rtk','RTK rover'],['ppk','PPK solution'],['static','Static GNSS'],
 ['total-station','Total station'],['survey-record','Survey record'],['example','Training / public example']];

function diagram(points:Point[]){
 const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
 const x=Math.min(...xs),y=Math.min(...ys),dx=Math.max(...xs)-x,dy=Math.max(...ys)-y;
 const scale=Math.min(392/(dx||1),202/(dy||1));
 return `<figure class="target-plot"><svg viewBox="0 0 460 260" role="img" aria-label="Grid north is up. Squares are controls, diamonds are checks and circles are references.">
   <defs><pattern id="survey-grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#c8d6dd"/></pattern></defs>
   <rect width="460" height="260" fill="url(#survey-grid)"/>
   <path d="M20 40V12l-5 14 5-3 5 3Z" fill="#163749"/><text x="15" y="54" font-size="12">N</text>
   ${points.map(p=>`<g transform="translate(${230+(p.x-x-dx/2)*scale} ${130-(p.y-y-dy/2)*scale})">
     <title>${esc(p.id)} · ${p.role}</title>
     ${p.role==='reference'?'<circle r="5" fill="#7c8990"/>':p.role==='control'?'<rect x="-6" y="-6" width="12" height="12" fill="#00695e"/>':'<path d="M0 -8L8 0 0 8 -8 0Z" fill="#235db4"/>'}
     ${points.length<=36?`<text text-anchor="middle" y="-11" fill="#112f40" font-size="12" paint-order="stroke" stroke="white" stroke-width="3">${esc(p.id)}</text>`:''}</g>`).join('')}
   </svg><figcaption>■ Control　<span>◆ Withheld check</span>　● Reference · Grid north up</figcaption></figure>`;
}
function gridTable(book:Book,edit=false){
 return `<div class="data-scroll"><table class="data-grid"><thead><tr><th>ID</th><th>Role</th><th>Easting</th><th>Northing</th><th>Height</th><th>Method</th>
 <th>H / V uncertainty</th><th>Views</th></tr></thead><tbody>${book.points.map((p,i)=>`<tr>
 <th>${esc(p.id)}</th><td>${edit?`<select data-point-role="${i}" aria-label="Role of ${esc(p.id)}">${options(roles,p.role)}</select>`:`<span class="field-role ${p.role}">${p.role}</span>`}</td>
 <td>${p.x}</td><td>${p.y}</td><td>${p.z??'Unknown'}</td><td>${esc(p.method)} ${esc(p.solution)}</td>
 <td>${p.horizontal??'Unknown'} / ${p.vertSigma??'Unknown'}</td>
 <td>${p.role==='control'?book.marks.filter(m=>m.point===p.id&&!m.excluded).length:'Excluded'}</td></tr>`).join('')}</tbody></table></div>`;
}

export function mountControl(root:HTMLElement, c:Capture, api:Api){
 let controller:PixelView|undefined, disposed=false, book:Book|null=null, summary:Summary|null=null;
 const field=<T>(op:string,body:object={})=>api<T>('processing/field/'+op,{id:c.id,...body});
 const showError=(e:unknown)=>{
   if(disposed)return;
   const msg=$('control-notice');msg.textContent=e instanceof Error?e.message:String(e);msg.hidden=false;
   msg.scrollIntoView({block:'nearest'});
 };
 const act=(id:string,fn:()=>void|Promise<void>)=>{
   const button=$<HTMLButtonElement>(id);
   if(!button)return;
   button.onclick=async()=>{
     if(disposed)return;
     button.disabled=true;$('control-notice').hidden=true;
     try{await fn();}catch(e){showError(e);}finally{if(button.isConnected&&id!=='tag-save')button.disabled=false;}
   };
 };
 function panel(html:string){
   controller?.destroy();controller=undefined;
   root.innerHTML=`<div id="control-notice" class="notice caution" role="alert" hidden></div>${html}`;
 }
 function show(info:Info){
   if(disposed)return;
   root.dispatchEvent(new Event('field-clean'));
   book=info.book;summary=info.summary;c.register=summary??undefined;
   if(!book||!summary){importForm();return;}
   const b=book;
   root.closest('.capture-main')?.scrollTo(0,0);
   panel(`<div class="section-line"><div><h2>Control register</h2>
     <p>${esc(b.crsName)} · EPSG:${b.frame.epsg} · ${b.frame.unit} grid · ${esc(b.frame.verticalName||'Height unknown')} (${b.frame.zUnit})</p></div>
     <div class="studio-actions"><button id="compare-visit">Check a return visit</button><button id="replace-register">Import revision</button>
     <button id="save-gcp" ${summary.error?'disabled':''}>Export gcp_list.txt</button><button class="primary" id="tag-control" ${summary.control?'':'disabled'}>Mark photos</button></div></div>
     <div class="register-head">${diagram(b.points)}<section>
     <h3>${summary.control} control${summary.control===1?'':'s'} · ${summary.check} check${summary.check===1?'':'s'} · ${summary.reference} reference${summary.reference===1?'':'s'}</h3>
     <p>${esc(summary.error||'Marks meet the guided file checks. Verify placement and frame before processing.')}</p>
     <ul>${b.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>
     <p>Only control marks go into the guided engine file. Use Analyze to measure withheld checks on a finished map.</p>
     <details><summary>Field record</summary><dl class="ledger">${Object.entries({...b.setup,realization:b.frame.realization,epoch:b.frame.epoch,geoid:b.frame.geoid}).map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v||'Unknown')}</dd>`).join('')}</dl>
     <small>CSV SHA-256 · ${b.sourceHash}</small></details></section></div>
     ${gridTable(b)}<p class="studio-help">Views count accepted photo marks. Each control needs three distinct files. Marking checks for fitting is disabled. Control processing remains experimental.</p>`);
   act('replace-register',()=>importForm());
   act('compare-visit',()=>importForm(true));
   act('save-gcp',async()=>download('gcp_list.txt',await binary('field/export',{id:c.id,revision:b.revision})));
   act('tag-control',()=>tagger(b));
 }
 function importForm(revisit=false){
   let csv='',raw='',seq=0,formVersion=0,training=false,mapping:Record<string,string>={},assigned:Record<string,string>={},review:Book|null=null;
   panel(`<div class="section-line"><div><h2>${revisit?'Check a return visit':'Bring in surveyed targets'}</h2>
     <p>${revisit?'Match a second observation file by exact point ID. Use one record per point per visit. No coordinates are averaged or replaced.':
       'Use grid coordinates from a field controller, survey CSV or post-processed receiver. Preserve the originals.'}</p></div>
     <div class="studio-actions">${book?'<button id="back-book">Keep current register</button>':''}<button id="download-schema">CSV template</button>${revisit?'':'<button id="field-demo">Synthetic example</button>'}</div></div>
     <div class="import-grid"><section>
     <label>Source columns<select id="field-layout">
       <option value="header">First row contains headers</option>
       <option value="en">No header · Name, East, North, Elevation, Code</option>
       <option value="ne">No header · Name, North, East, Elevation, Code</option>
       <option value="manual">No header · Match columns manually</option>
     </select></label>
     <label class="file-zone">Choose a survey CSV<input id="control-file" type="file" accept=".csv,.txt,.tsv">
     <small>UTF-8 with comma, semicolon or tab separators. Use decimal points. Code is optional in the two grid layouts.</small></label>
     <div id="field-columns" hidden></div>
     <label>Missing elevation value (optional)<input id="field-nullHeight" maxlength="40" placeholder="e.g. -9999 if specified by the controller">
       <small>Blank elevations stay unknown. Only declare a value reserved for missing heights in this file.</small></label>
     <h3>Project frame</h3><p>Use the project grid. Localized ground coordinates need conversion by the survey team. Enter reduced elevations. No pole correction is applied here.</p>
     ${frameFields('field',book?.frame)}
     </section><section><h3>Field evidence</h3>
     <p>Column values take precedence over defaults. Confirm the fix at each point. Keep phone fixes in Plan.</p>
     <div class="form-pair"><label>Method if blank<select id="field-method">${options(methods)}</select></label>
     <label>Solution if blank<select id="field-solution"><option value="">Unknown</option><option value="fixed">Confirmed fixed</option></select></label></div>
     ${[['source','Survey file or record','Crew, date and source'],['receiver','Receiver or instrument','Model and setup'],['antenna','Antenna reference and height','Reference point, height and units'],['correction','Corrections','Network or base station'],['occupation','Occupation','Elapsed time and sample settings'],['revisit','Independent revisit','Known mark and repeat observation']].map(([k,n,placeholder])=>`<label>${n}<input id="field-${k}" maxlength="250" placeholder="${placeholder}"></label>`).join('')}
     ${revisit?`<h3>Optional repeat limits</h3><p>Use the limits agreed with the survey lead. Match the grid and coordinate epoch. Check the height reference on both visits.</p>
       <div class="form-pair"><label>Horizontal (m)<input id="field-horizontalM" type="number" min="0" step="any"></label>
       <label>Absolute height (m)<input id="field-verticalM" type="number" min="0" step="any"></label></div>`:
       '<p>Withhold checks before processing. Choose Reference for uncertain points. A fixed solution alone cannot verify the datum, pole or accuracy.</p>'}
     <button class="primary" id="field-preview">${revisit?'Compare observations':'Review coordinates'}</button></section></div>
     <div id="field-review"></div>`);
   const clear=()=>{formVersion++;$('field-review').replaceChildren();review=null;$('control-notice').hidden=true;};
   root.querySelectorAll('input,select').forEach(el=>el.addEventListener('input',clear));
   async function load(text:string){
     const ticket=++seq,box=$('field-columns');
     clear();csv='';raw=text;assigned={};box.hidden=true;
     const result=await field<Columns>('columns',{csv:text,layout:val('field-layout')});
     if(disposed||ticket!==seq||!box.isConnected)return;
     csv=text;mapping=result.mapping;
     if(revisit)delete mapping.role;
     box.hidden=false;
     box.innerHTML=`<h3>${result.count} points · match columns</h3>
      <p>${revisit?'Roles come from the current register. Review the new coordinates and solution fields.':'Unassigned roles start as references. Use the review table to assign each target.'}</p>
      <details ${val('field-layout')!=='header'?'open':''}><summary>First three source rows</summary><div class="data-scroll"><table class="data-grid"><tr>${result.header.map(k=>`<th>${esc(k)}</th>`).join('')}</tr>${result.sample.map(r=>`<tr>${result.header.map(k=>`<td>${esc(r[k])}</td>`).join('')}</tr>`).join('')}</table></div></details>
      <div class="form-pair">
       ${Object.entries(labels).filter(([k])=>!revisit||k!=='role').map(([k,n])=>`<label>${n}<select data-col="${k}">${options([['','Unmapped'],...result.header.map((h):[string,string]=>[h,h])],mapping[k])}</select></label>`).join('')}</div>`;
     box.querySelectorAll<HTMLSelectElement>('[data-col]').forEach(el=>el.onchange=()=>{
       if(el.value)mapping[el.dataset.col!]=el.value;else delete mapping[el.dataset.col!];
       assigned={};clear();
     });
   }
   $<HTMLSelectElement>('field-layout').onchange=()=>{if(raw)void load(raw).catch(showError);};
   $<HTMLInputElement>('control-file').onchange=async e=>{
     const f=(e.target as HTMLInputElement).files?.[0];if(!f)return;
     const ticket=++seq,box=$('field-columns');
     csv='';raw='';clear();box.hidden=true;
     if(training){
       for(const k of ['epsg','verticalName','method','source','epoch','realization'])$<HTMLInputElement>('field-'+k).value='';
       for(const k of ['vertical','zUnit'])$<HTMLInputElement>('field-'+k).value='unknown';
       training=false;
     }
     try{
       if(f.size>4_000_000)throw Error('Choose a CSV up to 4 MB.');
       const data=await f.arrayBuffer();
       if(!disposed&&ticket===seq&&box.isConnected)await load(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(data));
     }
     catch(err){showError(err);}
   };
   act('back-book',()=>show({book,summary}));
   act('download-schema',()=>download('control-template.csv',template,'text/csv'));
   act('field-demo',async()=>{
     root.dispatchEvent(new Event('field-edited'));
     training=true;
     $<HTMLSelectElement>('field-layout').value='header';
     $<HTMLInputElement>('field-nullHeight').value='';
     const values:Record<string,string>={epsg:'32610',unit:'m',vertical:'local',verticalName:'Synthetic benchmark',zUnit:'m',method:'example',source:'Synthetic training only',epoch:'2026',realization:'Synthetic grid'};
     for(const [k,v] of Object.entries(values))$<HTMLInputElement>('field-'+k).value=v;
     $<HTMLInputElement>('control-file').value='';
     await load(example);await preview();
   });
   const input=()=>({csv,mapping,roles:assigned,frame:readFrame('field'),layout:val('field-layout'),nullHeight:val('field-nullHeight'),
      ...Object.fromEntries(['method','solution','source','receiver','antenna','correction','occupation','revisit'].map(k=>[k,val('field-'+k)]))});
   async function preview(){
     if(!csv)throw Error('Choose a survey CSV first.');
     const version=formVersion,box=$('field-review');
     if(revisit){
       const result=await field<Revisit>('revisit',{...input(),revision:book?.revision,horizontalM:val('field-horizontalM'),verticalM:val('field-verticalM')});
       if(!disposed&&box.isConnected&&formVersion===version)showRevisit(box,result);
       return;
     }
     const candidate=await field<Book>('preview',input());
     if(disposed||!box.isConnected||formVersion!==version)return;
     review=candidate;
     box.innerHTML=`<h3>Confirm axes, units and point roles</h3><p>${esc(candidate.crsName)} · ${candidate.frame.unit} grid · heights in ${candidate.frame.zUnit}</p>
       ${diagram(candidate.points)}${gridTable(candidate,true)}
       <ul>${candidate.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>
       <p>${book?'A revised register starts its own observations. Existing run snapshots remain unchanged. ':''}Verify against your survey record. Use a separate capture for a different site.</p>
       <div class="studio-actions"><button id="field-recheck">Update preview</button><button id="field-import" class="primary">Save register</button></div>`;
     box.querySelectorAll<HTMLSelectElement>('[data-point-role]').forEach(el=>el.onchange=()=>{
       assigned[candidate.points[Number(el.dataset.pointRole)].id]=el.value;
       review=null;$<HTMLButtonElement>('field-import').disabled=true;
       $('field-recheck').textContent='Review changed roles';
     });
     act('field-recheck',preview);
     act('field-import',async()=>{
       if(!review)return;
       const result=await field<Info>('import',{...input(),revision:book?.revision,preview:review.id});
       if(!disposed)root.dispatchEvent(new Event('field-saved'));
       show(result);
     });
     box.scrollIntoView({block:'start'});
   }
   act('field-preview',preview);
 }
 function tagger(initial:Book){
   const searchPreferences={width:32};
   let b=initial,photos:Candidate[]=[],index=0,draft:XY|null=null,seq=0,locked=false,dirty=false;
   let initialPixel:XY|undefined,pattern:Pattern|undefined,pending:XY|undefined;
   const hint='Use four contrasting sectors or a bright ring with a dark center. Inspect before saving.';
   const change=(v:boolean)=>{dirty=v;root.dispatchEvent(new Event(v?'field-edited':'field-clean'));};
   const discard=()=>!dirty||window.confirm('Discard this unsaved photo mark?');
   const controls=b.points.filter(p=>p.role==='control');
   panel(`<div class="section-line"><div><h2>Mark the target center</h2><p>Wheel to zoom, drag to pan and click the center. Use the arrow keys for fine adjustments. Exclude hidden or blurry targets.</p></div>
     <button id="tag-done">Back to register</button></div>
     <div class="tag-grid"><section><label>Ground control<select id="tag-id">${options(controls.map(p=>[p.id,p.id]))}</select></label>
       <p id="tag-count"></p><label>Find original<input type="search" id="tag-query" placeholder="Filename"></label>
       <small>Nearest camera first when available. Distance does not prove visibility.</small><div class="tag-list" id="tag-list"></div>
     </section><div><div id="photo-view" class="pixel-view"></div><p class="photo-caption" id="photo-caption"></p>
       <div class="studio-actions refine-tools"><button id="tag-refine" disabled>Refine checkerboard</button>
       <button id="tag-ring" disabled>Refine ring</button>
       <small id="tag-suggestion" role="status">${hint}</small></div>
       <div class="studio-actions"><button id="tag-prev">Previous</button><button id="tag-next">Next</button>
       <button id="tag-remove">Clear</button><button id="tag-exclude">Exclude view</button>
       <button id="tag-save" class="primary">Save mark & next</button></div><div id="tag-search"></div></div></div>`);
   let activePoint=val('tag-id');
   const point=()=>activePoint;
   function list(){
     const used=new Map(b.marks.filter(m=>m.point===point()).map(m=>[m.photo,m]));
     $('tag-count').textContent=Array.from(used.values()).filter(m=>!m.excluded).length+' marked · '+Array.from(used.values()).filter(m=>m.excluded).length+' excluded';
     const q=val('tag-query').toLowerCase();
     $('tag-list').innerHTML=photos.map((f,i)=>{
       if(!f.name.toLowerCase().includes(q))return '';
       const m=used.get(f.name);
       return `<button data-img="${i}" class="${i===index?'active':''}" ${locked?'disabled':''}>${esc(f.name)}
         <small>${m?(m.excluded?'Excluded':'Marked'):f.problem?'Review EXIF':f.distance==null?'No position':numberText(f.distance,0)+' m'}</small></button>`;
     }).join('')||'<p>No matching photos.</p>';
     $('tag-list').querySelectorAll<HTMLButtonElement>('button').forEach(el=>el.onclick=()=>open(Number(el.dataset.img)));
     const active=$<HTMLElement>('tag-list').querySelector<HTMLElement>('.active');
     if(active){const el=$('tag-list');el.scrollTop=active.offsetTop-el.offsetTop-el.clientHeight/2;el.scrollLeft=active.offsetLeft-el.offsetLeft-el.clientWidth/2;}
   }
   function caption(){
     if(!photos[index])return;
     $('photo-caption').textContent=photos[index].name+' · '+(draft?'X '+draft[0].toFixed(2)+' / Y '+draft[1].toFixed(2)+' px':'Select a point in the original image');
     const blocked=locked||!draft||!!pending;
     $<HTMLButtonElement>('tag-save').disabled=blocked;
     $<HTMLButtonElement>('tag-refine').disabled=blocked;
     $<HTMLButtonElement>('tag-ring').disabled=blocked||!!initialPixel;
     $('tag-ring').hidden=!!initialPixel;
     $('tag-refine').textContent=initialPixel?'Restore manual pick':'Refine checkerboard';
     $('tag-suggestion').textContent=pending?'Checking the image around your pick…':draft&&initialPixel?
       (pattern==='ring'?'Ring':'Checkerboard')+' shift · '+numberText(Math.hypot(draft[0]-initialPixel[0],draft[1]-initialPixel[1]))+
         ' px. Verify the center before saving.':hint;
   }
   function open(i:number){
     if(locked||disposed||!discard())return;
     $('tag-search').replaceChildren();
     change(false);
     controller?.destroy();controller=undefined;draft=null;initialPixel=pending=pattern=undefined;index=i;list();
     $('control-notice').hidden=true;
     $<HTMLButtonElement>('tag-refine').disabled=$<HTMLButtonElement>('tag-ring').disabled=true;
     $('tag-ring').hidden=false;$('tag-refine').textContent='Refine checkerboard';$('tag-suggestion').textContent=hint;
     const photo=photos[index],host=$('photo-view');
     for(const k of ['prev','next','remove','save','exclude'])$<HTMLButtonElement>('tag-'+k).disabled=!photo;
     if(!photo){host.textContent='Add original photos under Media before marking.';$('photo-caption').textContent='';return;}
     const f=c.files.find(f=>f.name===photo.name)!;
     if(photo.problem){host.textContent=photo.problem;caption();return;}
     const mark=b.marks.find(m=>m.point===point()&&m.photo===photo.name&&!m.excluded);
     if(mark){
       draft=[mark.x,mark.y];initialPixel=mark.initialPixel;
       if(initialPixel)pattern=mark.pickMethod==='ring-assisted'?'ring':'checkerboard';
     }
     const view=controller=new PixelView(host,f.width!,f.height!,
       (window,signal)=>binary('field/photo',{id:c.id,photo:f.name,window},signal),'Original image '+f.name);
     view.onerror=showError;
     targetSearch($('tag-search'),api,{id:c.id,photo:photo.name},view,searchPreferences);
     view.draw=(ctx,v)=>{if(draft)cross(ctx,...v.screen([draft[0]+.5,draft[1]+.5]),point(),'#fdda58');};
     view.pick=([x,y])=>{
       if(locked)return;
       initialPixel=pending=pattern=undefined;
       $('control-notice').hidden=true;
       draft=[Math.max(0,Math.min(f.width!-1,x-.5)),Math.max(0,Math.min(f.height!-1,y-.5))];
       change(true);
       caption();view.paint();
     };
     if(draft)view.focus([draft[0]+.5,draft[1]+.5],2);
     caption();
   }
   async function select(){
     if(locked)return;
     if(!discard()){$<HTMLSelectElement>('tag-id').value=activePoint;return;}
     change(false);activePoint=val('tag-id');
     const n=++seq;
     controller?.destroy();controller=undefined;photos=[];open(0);
     const result=await field<Candidate[]>('photos',{point:point(),revision:b.revision});
     if(n===seq&&!disposed&&$('tag-id')){photos=result;open(0);}
   }
   function next(step:number){
     if(!photos.length)return;
     for(let k=1;k<=photos.length;k++){
       const i=(index+step*k+photos.length)%photos.length;
       if(photos[i].name.toLowerCase().includes(val('tag-query').toLowerCase())){open(i);break;}
     }
   }
   async function save(action:string){
     if(locked||!photos[index]||(action==='place'&&(!draft||pending)))return;
     locked=true;pending=undefined;caption();
     $<HTMLSelectElement>('tag-id').disabled=true;
     try{
       const result=await field<Info>('mark',{point:point(),photo:photos[index].name,action,x:draft?.[0],y:draft?.[1],initialPixel,pattern,revision:b.revision});
       if(disposed)return;
       b=book=result.book!;summary=result.summary;c.register=summary!;
       change(false);root.dispatchEvent(new Event('field-saved'));
     }finally{locked=false;if(!disposed&&$('tag-id')){$<HTMLSelectElement>('tag-id').disabled=false;caption();}}
     if(action==='remove')open(index);else next(1);
   }
   act('tag-done',()=>{if(!locked&&discard()){seq++;show({book,summary});}});
   async function refine(kind:Pattern){
     if(disposed||!draft||locked||pending||!controller)return;
     $('control-notice').hidden=true;
     if(initialPixel){draft=initialPixel;initialPixel=pattern=undefined;}
     else{
       const pick=pending=draft,view=controller;
       const current=()=>!disposed&&!locked&&pending===pick&&draft===pick&&controller===view;
       caption();
       try{
         const r=await field<{pixel:XY}>('refine',{photo:photos[index].name,pixel:pick,pattern:kind});
         if(!current())return;
         pending=undefined;initialPixel=pick;draft=r.pixel;pattern=kind;
       }catch(e){
         if(current()){pending=undefined;caption();showError(e);}
         return;
       }
     }
     change(true);controller.focus([draft[0]+.5,draft[1]+.5],Math.max(controller.zoom,10));caption();
   }
   $('tag-refine').onclick=()=>refine('checkerboard');
   $('tag-ring').onclick=()=>refine('ring');
   act('tag-prev',()=>next(-1));act('tag-next',()=>next(1));
   act('tag-save',()=>save('place'));act('tag-remove',()=>save('remove'));act('tag-exclude',()=>save('exclude'));
   $('tag-query').oninput=list;
   $('tag-id').onchange=()=>void select().catch(showError);
   void select().catch(showError);
 }
 panel('<p>Opening control…</p>');
 void field<Info>('read').then(show).catch(showError);
 return ()=>{disposed=true;controller?.destroy();};
}
