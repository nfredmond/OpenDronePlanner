import {$,binary,count,download,esc,numberText as n,options,PixelView,val,type Api,type XY} from './workspace';
import {describe,equalZ,heights,humanSize,isSurface,item,kindNames,labelOutcome,overlap,projectUnit,
        compatible,toGrid,toPixel,tools,warning,type Cache,type Catalog,type Check,type MeasureKind,
        type Observation,type Pick,type Product,type Project,type Tool} from './map_types';
import {hitTest,plot,CompareLayer} from './map_canvas';
import {chartPosition,checkDetail,draftInfo,measureForm,observationDetail,productInfo} from './map_panels';
import {importDialog} from './map_import';
import {frameReview,unavailableSurfaces} from './frame_review';
import {repeatDialog} from './repeat_maps';
import {delivery} from './map_delivery';
import {mountRelief} from './relief';
import {DifferenceLayer} from './difference';
import {bindLimits,inspectCheck,limits,reviewFields} from './residuals';
import {icon} from './icons';
import './analysis.css';
import {targetSearch} from './target_search';
import {quantityInputs} from './quantities';
import {ShapeEditor} from './shape_editor';
import {captureOptions,type CaptureIndex} from './capture_index';
import {alignmentDialog} from './map_alignment';
import {alignmentLinks} from './alignment_report';
import type {Study,StudyStep} from './study';

const mainTools:Tool[]=['records','point','line','area','volume','change','compare','checks','send'];
const allProducts=(layers:Product[])=>layers.map(p=>[p.id,kindNames[p.kind]+' · '+describe(p)] as [string,string]);
const viewFrame=(p:Product)=>`EPSG:${p.frame.epsg} · ${projectUnit(p)}`;

/** Independent of the engine poller. All durable edits carry the catalog revision. */
export function mountAnalysis(api:Api,openControl:(cid:string)=>void,onCapture:(cid:string,layer?:string)=>void,study?:Study){
 const root=document.createElement('section');root.id='analysis';root.className='studio analysis hidden';
 root.setAttribute('aria-label','Local map analysis');$('app').append(root);
 let projects:Project[]=[],doc:Catalog|undefined,cid='',current:Product|undefined;
 let view:PixelView|undefined,overlay:CompareLayer|undefined,tool:Tool='records',surfaceId='',earlierId='';
 let focused='',highlight:XY|undefined,picks:Pick[]=[],vertices:XY[]=[],activeCheck=0;
 let epoch=0,working=false,dirty=false,showMarks=true,probeTimer:ReturnType<typeof setTimeout>|undefined;
 let probing=0;
 let us=false;
 let editor:ShapeEditor|undefined;
 let closeRelief:(()=>void)|undefined;
 let difference:DifferenceLayer|undefined;
 const product=(id:string)=>doc?.products.find(p=>p.id===id);
 const site=()=>study?.sites.find(s=>s.id===cid);
 const measures=()=>doc?.measurements.filter(r=>!r.archived&&r.product.id===current?.id)||[];
 const checks=()=>doc?.checks.filter(c=>c.product.id===current?.id)||[];
 const references=()=>doc?.references?.filter(c=>c.product.id===current?.id)||[];
 const alignments=()=>doc?.alignments?.filter(r=>r.product.id===current?.id||r.comparison.id===current?.id)||[];
 const targetList=()=>focused==='references'?doc?.register?.references:doc?.register?.points;
 const surfaces=()=>doc?.products.filter(p=>heights(p)&&current&&overlap(current,p))||[];
 const post=<T>(action:string,params:Record<string,unknown>={})=>api<T>('processing/maps/'+action,{id:cid,...params});
 function say(text:string,error=false){
   if(!$('analysis-message'))return;
   $('analysis-message').textContent=text;$('analysis-message').classList.toggle('caution',error);
 }
 const fail=(e:unknown)=>say(e instanceof Error?e.message:String(e),true);
 const run=async(fn:()=>Promise<void>)=>{
   if(working)return;
   working=true;root.setAttribute('aria-busy','true');
   try{await fn();}catch(e){fail(e);}finally{working=false;root.removeAttribute('aria-busy');}
 };
 const act=(id:string,fn:()=>void|Promise<void>)=>{
   if($(id))$(id).onclick=()=>{if(!working)void Promise.resolve().then(fn).catch(fail);};
 };
 function canLeave(){
   if(working)return false;
   if(!dirty)return true;
   if(tool==='send')return window.confirm('Leave Deliver? The form will reset. Downloaded files and saved observations will stay on this computer.');
   return window.confirm('Leave this tool and discard the unsaved changes? Saved observations will remain.');
 }
 function reset(){
   editor=undefined;
   difference?.close();difference=undefined;
   closeRelief?.();closeRelief=undefined;
   overlay?.clear();overlay=undefined;view?.destroy();view=undefined;
   clearTimeout(probeTimer);probing++;
   tool='records';focused='';highlight=undefined;picks=[];vertices=[];showMarks=true;dirty=false;surfaceId='';earlierId='';
 }
 function header(){
   const projectOptions=captureOptions(projects);
   if(!cid&&projectOptions.length)projectOptions.unshift(['','Choose a capture']);
   const list=doc?.products.filter(p=>p.kind!=='plan')||[];
   return `<header class="analysis-bar">
   <div class="analysis-select">${icon('open',19)}<label>Capture<select id="map-project" aria-label="Capture">${options(projectOptions.length?projectOptions:[['','No captures']],cid)}</select></label></div>
   ${list.length?`<div class="analysis-select">${icon('process',19)}<label>Active map<select id="map-product" aria-label="Active map">${options(allProducts(list),current?.id)}</select></label></div>`:''}
   <div class="map-state">${current?(current.source.type==='example'?'<span class="training-flag">Synthetic practice</span>':`<span>${esc(viewFrame(current))}</span>`):'Saved locally'}</div>
   ${study?'':`<button id="map-open">${icon('plus')}<span>Add GeoTIFF</span></button>`}
   ${current&&!study?`<button class="primary" id="map-deliver">${icon('send')}<span>Deliver</span></button>`:''}</header>
   <div role="status" id="analysis-message"></div>`;
 }
 function welcome(){
   if(study)return '<main class="map-start"><p>This study map could not be opened. Return to the study guide or restore the complete library.</p></main>';
   const completed=projects.find(x=>x.id===cid)?.runs.filter(r=>r.status==='Completed'&&r.assets?.includes('orthophoto.tif'))||[];
   return `<main class="map-start"><div class="map-start-intro">
   <small class="eyebrow">ANALYZE ON THIS COMPUTER</small><h1>Open a map to measure it.</h1>
   <p>Start with a finished orthomosaic or surface. You can add a second flight, check field targets and prepare a client report without starting Docker.</p>
   <div id="map-drop" class="map-drop">${icon('map',42)}
   <div><b>Drop a GeoTIFF here</b><small>Projected orthomosaic, DSM, DTM or design overlay</small></div>
   <button class="primary" id="map-browse">Choose file</button></div>
   ${completed.length?`<h3>Completed runs in this capture</h3>${completed.map(r=>`<button data-cache-run="${r.id}">${icon('process')}Save orthomosaic · ${esc(r.id.slice(0,8))}</button>`).join('')}`:''}
   ${doc?.products.some(p=>p.kind==='plan')?'<p>Add a map of the site to view your georeferenced plan as an overlay.</p>':''}
   <p class="subtle">Import a map into the selected capture or create a new one in the import window. Only self-contained, north-up projected grids are supported.</p>
   </div><article class="practice-banner"><div class="practice-art" aria-hidden="true">
   <svg viewBox="0 0 400 250"><path stroke="#d9daca" stroke-width="32" fill="none" d="M-12 180H62L140 276M376 -6V214L320 260"/>
   ${[0,1,2].map((i)=>`<g transform="translate(${[125,269,245][i]},${[99,94,192][i]}) scale(${[1,.79,.48][i]})">
   ${Array.from({length:8},(_,k)=>`<path d="M-70 3 Q-65 -64 -11 -57 T68 -8 Q77 43 22 51 T-70 3Z" transform="translate(${k*1.4} ${k*-1}) scale(${1-k*.113})" stroke="#f9ebcb" stroke-width="1.5" vector-effect="non-scaling-stroke" fill="rgba(251,204,121,.075)"/>`).join('')}</g>`).join('')}
   <path d="M49 29H202V171H49Z" stroke="#93ffeb" fill="#7cedce22" stroke-width="2.5"/>
   <path d="M33 100 360 122" stroke="white" stroke-width="2" stroke-dasharray="6 4"/>
   <circle cx="49" cy="29" r="6" fill="#0a655f" stroke="white" stroke-width="2"/><circle cx="202" cy="171" r="6" fill="#0a655f" stroke="white" stroke-width="2"/></svg></div>
   <div><small class="eyebrow">SYNTHETIC PRACTICE SITE</small><h2>Measure a stockpile yard</h2>
   <p>Explore two dates, an elevation profile, a fitted base and four checkerboard targets.</p>
   <button id="map-example">${icon('play')}Open practice site</button></div></article></main>`;
 }
 function workspace(p:Product){
   const available=mainTools.filter(k=>k!=='send'&&(!study||(k!=='change'&&(k!=='volume'||surfaces().length))));
   return `<main class="analysis-layout"><div class="map-stage">
    <nav aria-label="Map tools" class="map-toolstrip">${available.map(k=>`<button data-map-tool="${k}">${icon(k,18)}${tools[k]}</button>`).join('')}</nav>
    <div class="map-wrap"><div class="pixel-view" id="map-viewport"></div>
    <div class="map-topleft"><span class="north" title="Grid north is up">N ↑</span>
    <button id="map-marks" aria-pressed="true" title="Show or hide saved shapes">${icon('hide',15)}<span>Shapes</span></button>
    <button id="map-3d" title="Inspect the surface in 3D">${icon('volume',15)}3D</button></div>
    <div id="map-ramp"></div><div id="map-swipe"></div><div id="relief" hidden></div></div>
    <div class="map-status"><span>${esc(viewFrame(p))} · ${n(p.resolution*100,2)} cm/cell</span>
    <span id="map-location">Drag to pan · Scroll to zoom</span></div>
   </div><aside class="map-inspector" aria-label="Active tool"><section id="map-panel"></section><div id="map-product-info">${productInfo(p)}</div></aside></main>`;
 }
 function add(cache?:Cache,file?:File){
   if(!canLeave())return;
   const frame=current?.frame||doc?.register?.frame;
   importDialog(api,projects,cid,(id,product)=>void open(id,undefined,product),frame,cache,file,current?.name);
 }
 function offerRepeat(panel:HTMLElement){
   if(study||projects.length<2||!doc||!current)return;
   const button=document.createElement('button');
   button.className='wide';button.id='map-repeat';button.innerHTML=icon('compare')+'Use another flight';
   panel.append(button);
   const p=current,state=doc,mode=tool;
   button.onclick=()=>{
     if(!canLeave())return;
     repeatDialog(api,cid,state.revision,p,layers=>void run(async()=>{
       const target=layers.find(q=>q.kind===p.kind)||layers[0];
       const prior=layers.find(q=>heights(q));
       await open(cid,undefined,p.id);
       if(current?.id!==p.id||!product(target.id))return;
       if(prior&&(mode==='stable'||mode==='change')){
         earlierId=prior.id;switchTool(mode);
       }else{
         switchTool('compare');
         $<HTMLSelectElement>('compare-layer').value=target.id;
         $('compare-layer').dispatchEvent(new Event('change'));
       }
       say(layers.length===1?'Saved a verified comparison copy.':`Saved ${layers.length} verified comparison copies.`);
     }));
   };
 }
 function render(){
   const p=current;
   if(study&&p)onCapture(cid,p.id);
   root.innerHTML=header()+(p?workspace(p):welcome());
   root.scrollTop=0;
   $('map-project').onchange=()=>{
     if(!canLeave()){$<HTMLSelectElement>('map-project').value=cid;return;}
     void open(val('map-project'));
   };
   act('map-open',()=>add());
   if(!p){
     if(study)return;
     act('map-browse',()=>add());
     act('map-example',()=>run(async()=>{
       say('Building local practice surfaces…');
       const result=await post<{id:string;product:string}>('example');
       await open(result.id,undefined,result.product);
     }));
     const drop=$('map-drop');
     drop.ondragover=e=>{e.preventDefault();drop.classList.add('over');};
     drop.ondragleave=()=>drop.classList.remove('over');
     drop.ondrop=e=>{e.stopPropagation();e.preventDefault();drop.classList.remove('over');add(undefined,e.dataTransfer?.files[0]);};
     root.querySelectorAll<HTMLButtonElement>('[data-cache-run]').forEach(b=>b.onclick=()=>add({id:cid,run:b.dataset.cacheRun!,asset:'orthophoto.tif'}));
     return;
   }
   $('map-product').onchange=()=>{
     if(!canLeave()){$<HTMLSelectElement>('map-product').value=p.id;return;}
     current=product(val('map-product'));reset();render();
   };
   act('map-deliver',()=>choose('send'));
   act('map-3d',()=>choose('relief'));
   act('map-verify',()=>run(async()=>{
     say('Rechecking the saved bytes…');await post('verify',{product:p.id});say('Saved bytes match the original SHA-256. This verifies file identity only.');
   }));
   act('map-marks',()=>{
     showMarks=!showMarks;$('map-marks').setAttribute('aria-pressed',String(showMarks));
     $('map-marks').querySelector('span')!.textContent=showMarks?'Shapes':'Hidden';view?.paint();
   });
   root.querySelectorAll<HTMLButtonElement>('[data-map-tool]').forEach(b=>b.onclick=()=>choose(b.dataset.mapTool as Tool));
   const capture=cid;
   view=new PixelView($('map-viewport'),p.width,p.height,
     (window,signal)=>binary('maps/preview',{id:capture,product:p.id,window},signal),p.name);
   view.onerror=fail;
   view.draw=(ctx,v)=>{
     overlay?.draw(ctx);difference?.draw(ctx);plot(ctx,v,p,showMarks?measures():[],focused,vertices,tool,picks,highlight);
   };
   view.change=()=>overlay?.changed();
   view.pick=pos=>handlePick(pos);
   view.move=pos=>readLocation(pos);
   surfaceId=heights(p)?p.id:surfaces().find(s=>
    s.date===p.date&&((s.source.run&&s.source.run===p.source.run)||s.source.type==='example'&&p.source.type==='example'))?.id||'';
   if(isSurface(p)){
     const [lo,hi]=p.stretch[0];
     $('map-ramp').innerHTML=`<span>${n(lo)}</span><i></i><span>${n(hi)} ${p.frame.zUnit==='unknown'?'raw':'m'}</span>`;
   }
   switchTool('records');
   if(doc?.alerts[p.id]?.length)say(doc.alerts[p.id].join(' '),true);
 }
 async function open(id?:string,cache?:Cache,productId?:string,destination?:StudyStep){
   const ticket=++epoch;
   const preserve=cid===id?current?.id:undefined;
   reset();root.innerHTML='<div id="analysis-message" role="status">Opening map workspace…</div>';
   try{
     const index=await api<CaptureIndex>('processing/library');
     if(ticket!==epoch)return;
     projects=index.entries.filter(c=>c.mapCount!==null);
     const unavailable=index.unavailable+index.entries.length-projects.length;
     const request=cache?.id||id;
     cid=(request?projects.find(p=>p.id===request):projects[0])?.id||'';
     const next=cid?await post<Catalog>('read'):undefined;
     if(ticket!==epoch)return;
     doc=next;
     const layers=doc?.products.filter(p=>p.kind!=='plan')||[];
     current=study?layers.find(p=>p.id===(productId||site()?.product)):
       layers.find(p=>p.id===(productId||preserve))||layers.find(p=>p.kind==='ortho')||layers[0];
     if(!study)onCapture(cid);
     render();
     if(unavailable)say(count(unavailable,'unreadable capture or map record')+'. Check the original data before restoring.',true);
     if(request&&cid!==request){say('This capture is unavailable. Check its saved records or choose another capture.',true);return;}
     if(study&&destination&&current){
       if(destination.view==='relief')switchTool('relief');
       if(destination.view==='reference'){
         const row=references().find(r=>r.id===destination.record);
         if(row&&row.product.sha256===current.sha256)switchTool('records',row.id);
         else say('The saved comparison is unavailable for this map.',true);
       }
       if(destination.view==='alignment'){
         const button=Array.from(root.querySelectorAll<HTMLButtonElement>('[data-alignment]')).find(b=>b.dataset.alignment===destination.record);
         if(button)button.click();
         else say('The saved alignment is unavailable for this map.',true);
       }
     }
     if(cache)importDialog(api,projects,cid,(id,product)=>void open(id,undefined,product),doc?.register?.frame,cache);
   }catch(e){if(ticket===epoch)fail(e);}
 }
 function readLocation(pos:XY|null){
   if(!current)return;
   const p=current,box=$('map-location');
   clearTimeout(probeTimer);const ticket=++probing;
   if(!pos){box.textContent='Drag to pan · Scroll to zoom';return;}
   const [e,north]=toGrid(p,pos);
   box.textContent='E '+n(e,3)+' · N '+n(north,3);
   if(surfaceId&&tool!=='checks'){
     probeTimer=setTimeout(async()=>{
       try{
         const r=await post<{height:number|null}>('probe',{product:p.id,surface:surfaceId,pixels:[pos]});
         if(ticket===probing)box.textContent+=' · Z '+(r.height==null?'no data':n(r.height,3)+' m');
       }catch(e){if(ticket===probing)fail(e);}
     },150);
   }
 }

 function choose(k:Tool,select=''){
   if(working||!canLeave())return;
   switchTool(k,select);
 }
 function switchTool(k:Tool,select=''){
   editor=undefined;
   difference?.close();difference=undefined;
   closeRelief?.();closeRelief=undefined;
   clearTimeout(probeTimer);probing++;
   overlay?.clear();overlay=undefined;highlight=undefined;
   $('map-swipe').replaceChildren();
   tool=k;focused=select;vertices=[];picks=[];dirty=false;activeCheck=0;say('');
   root.querySelectorAll<HTMLButtonElement>('[data-map-tool]').forEach(b=>{
     const on=b.dataset.mapTool===(tool==='stable'?'change':tool);
     b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));
   });
   $('map-deliver')?.setAttribute('aria-pressed',String(k==='send'));
   const panel=$('map-panel');
   panel.oninput=null;
   panel.parentElement!.scrollTop=0;
   if(k==='records')records(panel);
   else if(k==='relief')closeRelief=mountRelief(panel,cid,current!,doc!.products,view!,()=>choose('records'),study?undefined:()=>add());
   else if(k==='compare')compare(panel);
   else if(k==='checks')assess(panel);
   else if(k==='send')delivery(panel,api,doc!,current!,measures(),checks(),say,()=>{dirty=true;});
   else form(panel,k);
   view?.paint();
 }
 function locate(row:Observation){
   const positions=row.coordinates.map(point=>toPixel(current!,point));
   const xs=positions.map(x=>x[0]),ys=positions.map(x=>x[1]);
   const x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)-x,h=Math.max(...ys)-y;
   if(view)view.focus([x+w/2,y+h/2],Math.min(10,.72*view.size[0]/(w||1),.72*view.size[1]/(h||1)));
 }
 function bindAlignments(panel:HTMLElement){
   panel.querySelectorAll<HTMLButtonElement>('[data-alignment]').forEach(b=>b.onclick=()=>{
     const row=alignments().find(r=>r.id===b.dataset.alignment);
     if(!row||!doc||working)return;
     const left=product(row.product.id),right=product(row.comparison.id);
     if(!left||!right||left.sha256!==row.product.sha256||right.sha256!==row.comparison.sha256){
       say('The source layers changed. Restore the original maps before inspecting this record.',true);return;
     }
     alignmentDialog(api,doc,left,right,b,()=>{},row);
   });
 }
 function records(panel:HTMLElement){
   const rows=measures(),scores=checks(),refs=references(),p=current!;
   const entry=rows.find(r=>r.id===focused),check=[...scores,...refs].find(c=>c.id===focused);
   const back=`<button class="back-list" id="back-list">← All observations</button>`;
   if(entry){
     panel.innerHTML=back+observationDetail(entry,doc!.quantities,us);
     if($('difference-layer')&&view)difference=new DifferenceLayer(doc!,p,entry,view);
     act('map-locate',()=>locate(entry));
     act('map-repeat',()=>{switchTool(entry.kind);editor?.use(entry.id);});
     act('map-archive',async()=>{
       if(!window.confirm('Archive this observation? It will be removed from the active map and future handoffs.'))return;
       await run(async()=>{
         await post('archive',{observation:entry.id,revision:doc!.revision});
         doc=await post<Catalog>('read');switchTool('records');say('Observation archived. The original record is retained locally.');
       });
     });
     const chart=panel.querySelector<SVGSVGElement>('.elev-chart svg');
     if(chart){
       const points=entry.result.profile!;
       chart.onpointermove=e=>{
         const rect=chart.getBoundingClientRect();
         const i=Math.max(0,Math.min(points.length-1,Math.round((e.clientX-rect.left)/rect.width*(points.length-1))));
         const [d,height]=points[i];
         $('elev-read').textContent=n(d)+' m along · '+(height==null?'No height':n(height,3)+' m elevation');
         const l=$('elev-marker');l.setAttribute('visibility','visible');
         for(const name of ['x1','x2'])l.setAttribute(name,String(i/(points.length-1)*300));
         highlight=toPixel(p,chartPosition(entry,i));view?.paint();
       };
       chart.onpointerleave=()=>{highlight=undefined;$('elev-marker').setAttribute('visibility','hidden');view?.paint();};
     }
   }else if(check){
     panel.innerHTML=back+(study?warning(site()?.note||'Exploratory study only.'):'')+checkDetail(check);
     picks=check.rows.filter(r=>r.pixel);
     const exploratory=check.kind==='reference';
     act('reference-record',()=>download('private-map-comparison.json',JSON.stringify(check,null,2),'application/json'));
     void inspectCheck(panel,check,()=>post(exploratory?'reference-residuals':'residuals',
       {...(exploratory?{reference:check.id}:{checks:check.id}),product:p.id,revision:doc!.revision}),pixel=>{
       highlight=pixel;view?.focus(pixel,Math.max(view.zoom,4));
       $('map-viewport').scrollIntoView({block:'nearest'});
     });
   }else{
     const latest=scores.at(-1),archived=doc!.measurements.filter(r=>r.archived&&r.product.id===p.id);
     const currentChecks=latest&&latest.register===doc?.register?.id;
     const total=rows.length+scores.length+refs.length+alignments().length;
     panel.innerHTML=`<div class="section-line"><h2>Observations</h2><span class="map-count">${total}</span></div>
     <div class="evidence-line">${icon('checks',19)}<div><b>${currentChecks?latest!.stats.nHorizontal+' horizontal · '+latest!.stats.nVertical+' vertical':latest?'Register changed':'Position unverified'}</b>
     <small>${currentChecks?'Recorded differences apply to the sampled targets.':latest?'Review the current check record.':'No withheld checkpoint results on this map.'}</small></div></div>
     ${frameReview(p,doc!.register)}
     ${p.source.type==='example'?'<p>Choose a measurement to inspect its method. For practice, use Checks to mark the four orange-ringed targets.</p>':''}
     <div class="observations">${rows.map((r,i)=>`<button data-observation="${r.id}"><span class="row-index">${i+1}</span>
       <span>${esc(r.title)}<small>${esc(tools[r.kind])} · ${esc(labelOutcome(r))}</small></span>${icon('arrow',16)}</button>`).join('')||(total?'':
       `<p>Select a map tool, then click on the image to draw. Use the arrow keys and Enter for precise placement.</p>
       <button id="start-line">${icon('line')}Measure a span</button>`)}
     ${scores.slice().reverse().map(c=>`<button data-observation="${c.id}">${icon('checks')}<span>Checkpoint differences<small>${esc(c.reviewer)} · ${new Date(c.created).toLocaleDateString()}</small></span>${icon('arrow',16)}</button>`).join('')}
     ${refs.slice().reverse().map(c=>`<button data-observation="${c.id}" data-reference>${icon('point')}<span>${esc(site()?.steps.find(s=>s.record===c.id)?.title||'Private reference differences')}<small>${esc(c.reviewer)} · ${new Date(c.created).toLocaleDateString()}</small></span>${icon('arrow',16)}</button>`).join('')}</div>
     ${alignmentLinks(alignments())}
     ${archived.length?`<details class="archive-list"><summary>Archived observations · ${archived.length}</summary>
     ${archived.map(r=>`<div class="section-line"><span>${esc(r.title)}<small>${esc(labelOutcome(r))}</small></span>
     <button data-restore="${r.id}">Restore</button></div>`).join('')}</details>`:''}
     <h3 class="small-head">Related layers</h3>
     <div class="layer-list">${doc!.products.filter(q=>q.id!==p.id).map(q=>`<button data-layer="${q.id}">${icon(q.kind==='plan'?'map':'process')}
      <span>${esc(q.name)}<small>${esc(kindNames[q.kind])} · ${esc(q.date||'Date unknown')}</small></span>${icon('arrow',15)}</button>`).join('')||
      '<small>Add a surface to sample heights, or another flight for a side-by-side review.</small>'}</div>
     ${study?'':`<button id="map-add-layer" class="wide">${icon('plus')}Add layer</button>`}`;
     act('map-add-layer',()=>add());act('start-line',()=>choose('line'));
     bindAlignments(panel);
     offerRepeat(panel);
     panel.querySelectorAll<HTMLButtonElement>('[data-observation]').forEach(b=>b.onclick=()=>choose('records',b.dataset.observation));
     panel.querySelectorAll<HTMLButtonElement>('[data-restore]').forEach(b=>b.onclick=()=>run(async()=>{
       await post('restore',{observation:b.dataset.restore,revision:doc!.revision});
       doc=await post<Catalog>('read');switchTool('records',b.dataset.restore);say('Observation restored and source files verified.');
     }));
     panel.querySelectorAll<HTMLButtonElement>('[data-layer]').forEach(b=>b.onclick=()=>{
       const q=product(b.dataset.layer!)!;
       if(overlap(p,q)){
         choose('compare');$<HTMLSelectElement>('compare-layer').value=q.id;
         $('compare-layer').dispatchEvent(new Event('change'));
       }else if(q.kind!=='plan'){current=q;reset();render();}
       else say('Design and map grids must match and overlap. Check the datum, epoch and bounds.',true);
     });
   }
   act('back-list',()=>choose('records'));
 }
 function handlePick(pos:XY){
   if(working||!view)return;
   if(tool==='checks'){
     if(!targetList()?.length||current?.kind!=='ortho'||!picks[activeCheck])return;
     if(!view.nativeAt(pos)){
       view.focus(pos,Math.max(view.zoom,1.5,Math.max(...view.size)/1800));say('Zoomed in. Once the image is sharp, click the center of the target to mark it.');return;
     }
     picks[activeCheck]={id:picks[activeCheck].id,pixel:pos};dirty=true;showPick();say('');view.paint();
   }else if(tool==='records'){
     const id=showMarks&&hitTest(view,current!,measures(),pos);
     if(id)choose('records',id);
   }else editor?.pick(pos);
 }
 function updateVertices(){
   if(!$('draft-info'))return;
   const button=$<HTMLButtonElement>('obs-save');
   const necessary=tool==='volume'||tool==='change'||tool==='stable';
   button.disabled=!!editor?.pending||vertices.length<Number(button.dataset.minimum)||(necessary&&!surfaceId)||
     ((tool==='change'||tool==='stable')&&!earlierId)||(tool==='change'&&!val('obs-stable'));
   $('draft-info').textContent=draftInfo(tool as MeasureKind,vertices,current!,us?doc!.quantities:undefined);
   view?.paint();
 }
 function needValue(field:HTMLInputElement,text:string){
   field.setAttribute('aria-invalid','true');
   field.addEventListener('input',()=>field.removeAttribute('aria-invalid'),{once:true});
   field.scrollIntoView({block:'center'});field.focus({preventScroll:true});say(text,true);
 }
 function form(panel:HTMLElement,kind:MeasureKind){
   const list=surfaces().filter(p=>!isSurface(current!)||p.id===current!.id),needs=['volume','stable','change'].includes(kind);
   if(!list.some(s=>s.id===surfaceId))surfaceId=needs?list.slice().sort((a,b)=>b.date.localeCompare(a.date))[0]?.id||'':'';
   panel.innerHTML=measureForm(kind,measures().filter(r=>r.kind===kind).length,list,surfaceId,!study);
   const units=quantityInputs(doc!.quantities,us,customary=>{us=customary;updateVertices();});
   act('need-layer',()=>add());
   editor=new ShapeEditor($('shape-editor'),doc!,current!,kind,view!,(points,active,edited)=>{
     vertices=points;highlight=active;dirty||=edited;updateVertices();
   },say,()=>working);
   const base=()=>{
     if($('obs-base-option'))$('obs-base-option').innerHTML=val('obs-base')==='constant'?
      '<label><span>Base elevation · <span data-unit>m</span></span><input id="obs-z" type="number" step="any" placeholder="In the surface height datum"></label>':
      '<small>Use a complete toe around the pile. Elevations along the outline define the plane.</small>';
     units.update();
   };
   if($('obs-base'))$('obs-base').onchange=base;
   const comparison=()=>{
     if(!$('obs-comparison'))return;
     const later=product(surfaceId);
     const prior=later?surfaces().filter(q=>q.kind===later.kind&&q.sha256!==later.sha256&&q.date&&q.date<later.date&&
       q.frame.realization&&equalZ(later.frame,q.frame)&&overlap(q,later)):[];
     if(!prior.some(q=>q.id===earlierId))earlierId=prior[0]?.id||'';
     const patch=measures().filter(r=>r.kind==='stable'&&r.surface?.id===surfaceId&&r.baseline?.id===earlierId);
     $('obs-comparison').innerHTML=prior.length?`
       <label>Earlier surface<select id="obs-prior">${options(allProducts(prior),earlierId)}</select></label>
       <p>Later minus earlier. Positive means gain, negative means loss. Only common valid coverage is sampled.</p>
       ${kind==='change'?patch.length?`<label>Unchanged-ground test<select id="obs-stable">${options(patch.map(r=>[r.id,r.title+' · '+labelOutcome(r)]))}</select></label>
       <label><span>Detection threshold · <span data-unit>m</span></span><input id="obs-threshold" type="number" min="0" step="any" placeholder="Based on project uncertainty"></label>
       <small>Include uncertainty from both dates. The threshold must cover the unchanged-ground RMS. Differences at or below it do not count toward volume.</small>
       ${current?.source.type==='example'?'<p class="draft-box">For this synthetic yard, try 0.12 m (about 0.39 ft). Choose a threshold from your own survey evidence on a real site.</p>':''}`:
        warning('Save a stable area for this pair first.'):''}`:
       warning('Use two dates of the same surface type with matching, declared grid, realization, height datum and geoid. Choose the later surface above.');
     if($('obs-prior'))$('obs-prior').onchange=()=>{earlierId=val('obs-prior');comparison();};
     units.update();
     updateVertices();
   };
   if($('obs-surface'))$('obs-surface').onchange=()=>{surfaceId=val('obs-surface');comparison();updateVertices();};
   panel.querySelectorAll<HTMLButtonElement>('[data-measure-mode]').forEach(b=>b.onclick=()=>choose(b.dataset.measureMode as MeasureKind));
   panel.oninput=()=>{dirty=true;};
   base();comparison();updateVertices();
   if(kind==='stable'||kind==='change')offerRepeat(panel);
   act('obs-save',()=>run(async()=>{
     const change=kind==='change'||kind==='stable';
     for(const [id,text] of [['obs-z','Enter the base elevation.'],
       ['obs-threshold','Enter a detection threshold. It must cover the unchanged-ground RMS and the uncertainty from both dates.']]){
       const field=$<HTMLInputElement>(id);
       if(field?.value==='')return needValue(field,text);
     }
     say('Verifying source maps and measuring in the original grid…');
     const saved=await post<{observation:Observation}>('measure',{product:current!.id,revision:doc!.revision,
       kind,title:val('obs-name'),description:val('obs-notes').trim().replace(/\r?\n/g,' '),severity:val('obs-priority')||'note',
       surface:surfaceId||null,baseline:change?earlierId:null,pixels:vertices,shapeSource:editor?.source,tapeM:units.read('obs-tape'),
       biasM:units.read('obs-bias'),baseMode:val('obs-base'),baseM:units.read('obs-z'),stable:val('obs-stable'),
       thresholdM:units.read('obs-threshold'),material:val('obs-material'),density:units.read('obs-density'),cost:units.read('obs-cost')});
     doc=await post<Catalog>('read');
     if(kind==='stable'){
       switchTool('change');say('Stable patch saved. Draw a separate area to measure change.');
     }else switchTool('records',saved.observation.id);
   }));
 }

 function compare(panel:HTMLElement){
   const p=current!,layers=doc!.products.filter(q=>q.id!==p.id&&overlap(p,q));
   // Another date of the same kind of map is the usual comparison. Prefer the latest earlier one.
   const dated=layers.filter(q=>q.kind===p.kind&&q.date&&q.date!==p.date).sort((a,b)=>Number(b.date<p.date)-Number(a.date<p.date)||b.date.localeCompare(a.date));
   const preferred=dated[0]||layers.find(q=>q.kind===p.kind);
   panel.innerHTML=`<h2>Compare layers</h2><p>Swipe between flights or blend a plan over the active map. The display uses the saved grid coordinates.</p>
    ${layers.length?`<label>Overlay<select id="compare-layer">${options(allProducts(layers),preferred?.id)}</select></label>
    <div class="mode-toggle"><button class="active" id="compare-swipe">Swipe</button><button id="compare-blend">Blend</button></div>
    <label><span id="compare-caption">Divider position</span><input type="range" id="compare-amount" min="0" max="100" value="50"></label>
    <div id="compare-detail"></div><p>Only overlapping layers in the same grid, realization and epoch are shown. Different color stretches may exaggerate apparent changes.</p>`:
    warning('No other compatible layer. Import an overlapping GeoTIFF with matching grid, realization and epoch.')}
    ${study?'':`<button class="wide" id="compare-add">${icon('plus')}Add layer</button>`}
    <small>Swipe and blend are visual tools. ${study?'These layers represent one flight. A difference between maps does not show a change over time.':'Use Change with two referenced elevation surfaces to calculate quantities.'}</small>`;
   act('compare-add',()=>add());
   offerRepeat(panel);
   if(!layers.length)return;
   const slider=$<HTMLInputElement>('compare-amount');
   const resize=()=>{
     if(!overlay)return;
     overlay.value=Number(slider.value);view?.paint();
     if($('drag-divider'))$('drag-divider').style.left=overlay.value+'%';
     $('compare-caption').textContent=(overlay.swipe?'Divider position':'Overlay opacity')+' · '+slider.value+'%';
   };
   slider.oninput=resize;
   function mode(swipe:boolean){
     if(!overlay)return;
     overlay.swipe=swipe;
     $('compare-swipe').classList.toggle('active',swipe);$('compare-blend').classList.toggle('active',!swipe);
     $('map-swipe').innerHTML=swipe?'<div id="drag-divider" aria-hidden="true"></div>':'';
     const drag=$('drag-divider');
     if(drag){
       drag.onpointerdown=e=>{drag.setPointerCapture(e.pointerId);};
       drag.onpointermove=e=>{
         if(!drag.hasPointerCapture(e.pointerId))return;
         const box=$('map-viewport').getBoundingClientRect();slider.value=String(100*(e.clientX-box.left)/box.width);resize();
       };
     }
     resize();
   }
   const set=()=>{
     const q=product(val('compare-layer'))!,swipe=overlay?.swipe??true;
     overlay?.clear();overlay=new CompareLayer(cid,p,q,view!,fail);
     const orthos=p.kind==='ortho'&&q.kind==='ortho';
     const matches=()=>alignments().filter(r=>r.product.id===q.id||r.comparison.id===q.id);
     $('compare-detail').innerHTML=`<dl class="metric-rows">${item('Overlay · left',describe(q))}${item('Active map · right',describe(p))}</dl>
     ${q.kind!=='plan'?'<button id="layer-swap">Make overlay active</button>':''}
     ${isSurface(q)?`<small>Overlay display · ${n(q.stretch[0][0])} to ${n(q.stretch[0][1])} ${q.frame.zUnit==='unknown'?'raw':'m'}</small>`:''}
     ${orthos?p.sha256===q.sha256?warning('These files have identical bytes. Choose a different orthomosaic.'):
       `<div class="align-start"><button id="compare-align" class="wide primary">${icon('compare')}Check alignment</button>
       <small>Mark the same features on both maps. Compare offsets and distances privately, without moving either map.</small></div>`:
       p.kind==='ortho'?'<p>Choose a second orthomosaic to check alignment.</p>':''}
     <div id="alignment-links">${alignmentLinks(matches())}</div>`;
     bindAlignments(panel);
     act('compare-align',()=>{
       const state=doc!,button=$<HTMLButtonElement>('compare-align');
       alignmentDialog(api,state,p,q,button,({observation,revision,catalog})=>{
         if(doc!==state)return;
         if(catalog&&catalog!==state)Object.assign(state,catalog);
         if(!state.alignments?.some(r=>r.id===observation.id))(state.alignments??=[]).push(observation);
         state.revision=revision;
         if(tool==='compare'&&button.isConnected){
           $('alignment-links').innerHTML=alignmentLinks(matches());
           bindAlignments(panel);
         }
       });
     });
     act('layer-swap',()=>{current=q;reset();render();switchTool('compare');$<HTMLSelectElement>('compare-layer').value=p.id;
       $('compare-layer').dispatchEvent(new Event('change'));});
     mode(swipe);
   };
   $('compare-layer').onchange=set;act('compare-swipe',()=>mode(true));act('compare-blend',()=>mode(false));set();
 }
 function showPick(){
   const record=doc?.register,observation=picks[activeCheck];
   if(!record||!observation||!$('check-draft'))return;
   const point=targetList()![activeCheck];
   const amount=picks.filter(p=>p.pixel||p.reason?.trim()).length;
   const status=(i:number)=>picks[i].pixel?' · marked':picks[i].reason?' · omitted':'';
   $('check-draft').innerHTML=`<label>Target · ${amount} / ${picks.length} accounted for<select id="check-point">
     ${options(picks.map((x,i)=>[String(i),x.id+status(i)]),String(activeCheck))}</select></label>
     <p>${esc(point.description||'Identify the target in the map.')}</p>
     ${observation.pixel?`<p>Marked at pixel ${n(observation.pixel[0],2)}, ${n(observation.pixel[1],2)}</p>
     <div class="studio-actions"><button id="check-refine">${observation.initialPixel?'Restore manual pick':'Refine checkerboard'}</button>
     ${observation.initialPixel?'':'<button id="check-ring">Refine ring</button>'}</div>
     <small>${observation.initialPixel?(observation.pattern==='ring'?'Ring':'Checkerboard')+' shift · '+n(observation.shiftPx)+' px. Verify before locking.':
       'Optional for four contrasting sectors or a bright ring with a dark center.'}</small>`:
     '<small>Zoom to the target center, then click to mark it. If it cannot be identified, explain why below.</small>'}
     <label>Reason for omission<input id="check-omit" maxlength="160" value="${esc(observation.reason)}" placeholder="Obstructed or outside coverage"></label>
     <div class="studio-actions"><button id="check-prev" ${activeCheck===0?'disabled':''}>Previous</button><button id="check-clear">Clear</button>
     <button id="check-next" ${activeCheck===picks.length-1?'disabled':''}>Next ${icon('arrow',15)}</button></div>`;
   const next=(i:number)=>{
     activeCheck=i;showPick();say('');
     const point=picks[i].pixel;
     if(point)view?.focus(point);
     else if(current?.source.type==='example')view?.fit();
   };
   $('check-point').onchange=()=>next(Number(val('check-point')));
   $('check-omit').oninput=()=>{
     const prev=!!picks[activeCheck].pixel;
     picks[activeCheck]={id:point.id,reason:val('check-omit')};dirty=true;view?.paint();
     if(prev){showPick();$('check-omit').focus();}
   };
   $('check-omit').onchange=()=>{
      const sel=$<HTMLSelectElement>('check-point');sel.options[activeCheck].textContent=point.id+status(activeCheck);
   };
   act('check-prev',()=>next(activeCheck-1));act('check-next',()=>next(activeCheck+1));
   act('check-clear',()=>{picks[activeCheck]={id:point.id};dirty=true;showPick();view?.paint();});
   const refine=(pattern:'checkerboard'|'ring')=>run(async()=>{
     const pick=observation.pixel,i=activeCheck;
     if(!pick)return;
     if(observation.initialPixel)picks[i]={id:point.id,pixel:observation.initialPixel};
     else{
       const samePick=()=>i===activeCheck&&picks[i]===observation;
       const refined=await post<{pixel:XY;shiftPx:number}>('refine',{product:current!.id,revision:doc!.revision,pixel:pick,pattern})
         .catch(error=>{if(samePick())throw error;});
       if(!refined||!samePick())return;
       picks[i]={id:point.id,pixel:refined.pixel,shiftPx:refined.shiftPx,initialPixel:pick,pattern};
     }
     dirty=true;showPick();view?.focus(picks[i].pixel!,Math.max(10,view.zoom));say('');
   });
   act('check-refine',()=>refine('checkerboard'));
   act('check-ring',()=>refine('ring'));
 }
 function assess(panel:HTMLElement){
   const reg=doc!.register,p=current!,ortho=p.kind==='ortho';
   if(p.source.copyOf){
     const original=p.source.copyOf;
     panel.innerHTML=`<h2>Check positions</h2><p>This is a comparison copy. Open the original capture to use its control and check history.</p>
       <button id="check-original">Open original capture</button>`;
     act('check-original',()=>open(original.capture,undefined,original.product));
     return;
   }
   const eligible=reg&&compatible(p.frame,reg.frame);
   if(reg&&!reg.points.length&&reg.references.length)focused='references';
   const exploratory=focused==='references',targets=targetList()||[];
   const grids=surfaces().filter(q=>!q.source.copyOf&&reg&&equalZ(q.frame,reg.frame)&&(ortho||q.id===p.id));
   const need=targets.length?(!eligible?'The reference grid, realization or epoch differs from this map. Reconcile it before checking.':
      !ortho&&!grids.length?'Height checks need matching vertical references and declared units. Use an orthomosaic to check horizontal positions.':''):
      'Import a survey register with withheld checkpoints or references. Phone fixes and fitted points cannot verify accuracy.';
   const conflicts=frameReview(p,reg,true);
   panel.innerHTML=`<h2>Check positions</h2>
     ${conflicts}
     ${reg?.references.length&&reg.points.length?`<label>Use these points<select id="check-mode">
       ${options([['','Withheld checkpoints · '+reg.points.length],['references','Private references · '+reg.references.length]],focused)}
       </select></label>`:''}
     ${need?(conflicts&&targets.length?'':warning(need))+(study?'':'<button id="check-register">Open ground control</button>'):
     `${exploratory?warning('Private comparison of reference points. These results cannot verify accuracy and stay out of client reports.'):''}
      <p>${!ortho?'Height-only assessment at the registered locations.':p.source.type==='example'?
        'Find the orange ring described below. Click to zoom in, then click the checkerboard center. Choose Next for the next target.':
        'Mark each visible target before viewing differences. Use the full-resolution image.'}</p>
      ${reg!.warnings.length?warning(reg!.warnings.join(' ')):''}
      ${ortho?'<div class="draft-box" id="check-draft"></div>':`<p>${targets.length} selected points. Missing heights and invalid cells are counted separately.</p>`}
      ${grids.length?`<label>Height comparison<select id="check-surface">${options([...(ortho?[['','Horizontal only'] as [string,string]]:[]),...allProducts(grids)])}</select></label>
       <small>Sample the cell containing surveyed XY, even if a target cannot be marked visually. Confirm that the point represents the measured surface.</small>`:
        '<small>No eligible surface in this height reference. Only horizontal differences will be assessed.</small>'+unavailableSurfaces(p,reg!,doc!.products)}
      ${exploratory?'':reviewFields(ortho,grids.length>0)}
      <label>Reviewer<input id="check-reviewer" maxlength="80" autocomplete="off"></label>
      ${exploratory?'<button class="primary wide" id="check-save">Save private comparison</button><small>No independence claim. Only withheld checkpoints can appear as evidence in Deliver.</small>':
      `<label class="check"><input type="checkbox" id="check-declare">I withheld these points from all fitting, calibration and tuning.</label>
       <button class="primary wide" id="check-save">Lock observations & calculate</button>
       <small>Repeated checks are recorded separately. A small or clustered sample cannot verify a whole map.</small>`}`}`;
   const mode=$<HTMLSelectElement>('check-mode');
   if(mode)mode.onchange=()=>{const next=mode.value;mode.value=focused;choose('checks',next);};
   act('check-register',()=>openControl(cid));
   if(ortho&&view){
     const finder=document.createElement('div');
     if(need)panel.append(finder);else $('check-draft').before(finder);
     targetSearch(finder,api,{id:cid,product:p.id,revision:doc!.revision},view,
       {width:p.source.type==='example'?300:50,cellM:p.resolution,inspectOnly:!!need});
   }
   if(need||!reg)return;
   picks=targets.map(t=>({id:t.id}));
   if(ortho)showPick();
   bindLimits(()=>{dirty=true;});
   for(const id of ['check-reviewer','check-declare','check-surface'])if($(id))$(id).oninput=()=>{dirty=true;};
   act('check-save',()=>run(async()=>{
     const missing=ortho?picks.findIndex(p=>!p.pixel&&!p.reason?.trim()):-1;
     if(missing>=0){
       activeCheck=missing;showPick();
       if(p.source.type==='example')view?.fit();
       $('check-point').focus();say('Mark '+picks[missing].id+' or give a reason for leaving it out.',true);return;
     }
     const reviewer=$<HTMLInputElement>('check-reviewer');
     if(!reviewer.value.trim())return needValue(reviewer,'Enter a reviewer name for this record.');
     const declaration=$<HTMLInputElement>('check-declare');
     if(declaration&&!declaration.checked){
       declaration.focus();say('Only continue if these points were left out of fitting, calibration and tuning.',true);return;
     }
     say(exploratory?'Verifying map and comparing references…':'Checking source identity, holdouts and coverage…');
     const result=await post<{observation:Check}>(exploratory?'references':'check',{product:p.id,revision:doc!.revision,register:reg.id,
       reviewer:val('check-reviewer'),surface:val('check-surface')||null,picks,
       ...(exploratory?{}:{limits:limits(),withheld:$<HTMLInputElement>('check-declare').checked})});
     doc=await post<Catalog>('read');switchTool('records',result.observation.id);
   }));
 }
 root.addEventListener('keydown',e=>{
   if((e.target as HTMLElement).matches('input,select,textarea')||working)return;
   editor?.key(e);
 });
 return {root,open,canLeave,hide:()=>{epoch++;reset();root.classList.add('hidden');}};
}
