/** Explore recorded camera centers. Only explicit assumptions produce a footprint. */
import L from 'leaflet';
import {captureBackground} from './background_maps';
import {photoCoverage} from './coverage_review';
import {bindTiming,timingPanel} from './exposure_log';
import {icon} from './icons';
import {$,count,esc,numberText,options,val,type Api,type XY} from './workspace';
import './capture_spacing.css';

type Photo={name:string;kind:string;gps?:number[];captured?:string};
type Plan={shapes?:{kind:string;coords:XY[]}[];targets?:{id?:string;role:string;lon:number;lat:number}[];
 points?:{action:string}[]};
type Nearest={waypoint:number;position:XY;name:string;meters:number;uses:number};
type Comparison={rows:Nearest[];medianM:number;spacingM:number|null;pairs:number;positioned:number;positions:number;distinct:number};
type Capture={id:string;files:Photo[];mission?:Plan;reviewRevision?:string;excludedPhotos?:{name:string}[];studyProduct?:string};
type Counts=Record<string,number>;
type Group={key:string;name:string;count:number;diagonal:number|null};
type Gap={first:string;second:string;seconds:number;meters:number|null;timeGap:boolean;distanceGap:boolean};
type Model={bounds:[number,number,number,number];width:number;depth:number;cmPerPixel:number;agl:number;
 diagonal:number;png:string;footprints:{name:string;corners:XY[]}[]};
type Review={choices:Group[];skipped:Counts;group:string;names:string[];relative:[number,number,number]|null;
 eligible:number;decoded:number;unusable:Counts;tied:number;unknownTime:number;sessions:number;timed:number;
 located:number;seconds:number|null;wholeSeconds:number;meanSeconds:number|null;
 meters:number|null;flagged:number;gaps:Gap[];model?:Model;comparison?:Comparison};
const reasons:Record<string,string>={duplicate:'byte duplicates',warnings:'file warnings',pairedRaw:'paired RAW files',
 excluded:'manually excluded',angles:'unknown camera angles',position:'no mapped position',
 orientation:'unknown size or rotated',oblique:'tilted'};
const describe=(t:Counts)=>Object.entries(t).map(([key,count])=>count+' '+reasons[key]).join(' · ');
const ll=([lon,lat]:number[])=>L.latLng(lat,lon);
const locatable=(gps?:number[]):gps is XY=>Array.isArray(gps)&&gps.length===2&&Number.isFinite(gps[0])&&Number.isFinite(gps[1])&&Math.abs(gps[1])<=85&&Math.abs(gps[0])<=180;
const fmt=(n:number|null,u:string)=>n==null?'Unknown':numberText(n)+' '+u;
const metric=(value:string,label:string)=>`<div><b>${value}</b><span>${label}</span></div>`;
const legend=[['#e18621','1'],['#f7cb65','2'],['#2ba69c','3–4'],['#146482','5–9'],['#2d396b','10+']];

// The displayed raster and the picker share the same straight edges in the map projection.
function inside(point:L.Point,ring:L.Point[]){
 let inRing=false;
 for(let i=0,j=ring.length-1;i<ring.length;j=i++){
   const a=ring[i],b=ring[j];
   if((a.y>point.y)!==(b.y>point.y)&&point.x<(b.x-a.x)*(point.y-a.y)/(b.y-a.y)+a.x)inRing=!inRing;
 }
 return inRing;
}

export function mountSpacing(c:Capture,api:Api,inspect:(name:string)=>void,canScan=true){
 const host=$('spacing-review'),jump=$('spacing-jump');
 const records=new Map(c.files.filter(f=>f.kind==='photo').map(f=>[f.name,f]));
 const logs=c.files.filter(f=>f.kind==='sidecar'&&/\.mrk$/i.test(f.name)).map(f=>f.name).sort();
 const points=c.mission?.points;
 const planned=Array.isArray(points)?points.filter(p=>p?.action==='takePhoto').length:0;
 const targets=(Array.isArray(c.mission?.targets)?c.mission.targets:[]).map((t,i)=>({
   id:t?.id||({control:'G',check:'C',scale:'S'}[t?.role]||'Target ')+String(i+1).padStart(2,'0'),
   xy:[t?.lon,t?.lat] as XY
 })).filter(t=>locatable(t.xy));
 let map:L.Map|undefined,seq=0,live=true,current:Review|undefined,checking=0;
 let selected='',estimate:{agl:number;diagonal:number}|undefined;
 let marks:L.LayerGroup|undefined,footprint:L.Layer|undefined,pin:L.Layer|undefined;
 let area:L.LayerGroup|undefined,outline:XY[]=[],drawing=false,closeCoverage:(()=>void)|undefined;
 let extent:L.LatLngBounds|undefined;
 let rings:{name:string;points:L.Point[]}[]=[];
 const fits=(g:L.LatLngBounds)=>map?.fitBounds(g,{padding:[26,26],maxZoom:21,animate:false});
 const inspectButton=(name:string)=>`<button type="button" data-pick-photo="${esc(name)}">${icon('photo',14)}${esc(name)}</button>`;
 jump.onclick=()=>{host.scrollIntoView({block:'start'});host.focus({preventScroll:true});};
 function clean(){
   endArea();
   current=undefined;
   map?.remove();map=undefined;marks=undefined;pin=undefined;footprint=undefined;rings=[];extent=undefined;
 }
 function clearPoint(){
   pin?.remove();pin=undefined;
   $('spacing-pick').replaceChildren();
 }
 function pointReview(pos:L.LatLng){
   if(!map||!rings.length)return;
   clearPoint();
   const tap=map.project(pos,18);
   const hits=rings.filter(r=>inside(tap,r.points));
   pin=L.circleMarker(pos,{radius:6,weight:3,color:'#fff',fillColor:'#192e42',fillOpacity:1,interactive:false}).addTo(map);
   $('spacing-pick').innerHTML=`<div class="spacing-tools"><b>${count(hits.length,'full frame')} at this spot</b>
    <button id="clear-spacing-pick" aria-label="Clear selection">${icon('close',16)}</button></div>
    <p>${hits.length?'These rectangles include corners and repeated shots. Inspect the originals for actual visibility.':'No eligible frame covers this spot in the model. Review nearby photos and the height assumption.'}</p>
    <div class="spacing-hits">${hits.slice(0,100).map(h=>inspectButton(h.name)).join('')}</div>
    ${hits.length>100?'<small>Showing the first 100 photos.</small>':''}`;
   $('clear-spacing-pick').onclick=clearPoint;
 }
 function endArea(){
   closeCoverage?.();closeCoverage=undefined;
   area?.remove();area=undefined;
   drawing=false;outline=[];
   map?.doubleClickZoom.enable();
   map?.getContainer().classList.remove('spacing-drawing');
 }
 function checkArea(custom=false){
   if(!live||!map||!estimate||!current||custom&&outline.length<3)return;
   closeCoverage?.();
   closeCoverage=photoCoverage(api,{...body(),model:estimate},custom?outline.slice():undefined,xy=>{
     if(!map||!live)return;
     drawing=false;
     map.doubleClickZoom.enable();
     areaControls();
     map.setView(ll(xy),Math.max(18,map.getZoom()),{animate:false});
     pointReview(ll(xy));
     $('capture-map').scrollIntoView({block:'nearest'});
   },name=>{if(live)inspect(name);});
 }
 function addCorner(p:L.LatLng){
   const lon=p.wrap().lng;
   if(!drawing||!map||!locatable([lon,p.lat]))return;
   if(outline.length&&ll(outline.at(-1)!).distanceTo(p)<.05)return;
   if(outline.length>=10000){$('spacing-area-status').textContent='Use at most 10,000 corners.';return;}
   outline.push([lon,p.lat]);
   areaControls();
 }
 function areaControls(){
   if(!map||!estimate)return;
   const bar=$('spacing-area');
   map.getContainer().classList.toggle('spacing-drawing',drawing);
   const linked=Array.isArray(c.mission?.shapes)&&c.mission.shapes.some(s=>s?.kind==='area'||s?.kind==='corridor');
   const has=outline.length>0;
   const enough=outline.length>=3;
   bar.innerHTML=`<div class="spacing-tools">
     ${!drawing&&linked?'<button id="spacing-linked">Check linked area</button>':''}
     ${!drawing?`<button id="spacing-draw">${icon('polygon',15)}${has?'Edit review area':'Draw review area'}</button>`:
       `<button id="spacing-undo" ${has?'':'disabled'}>${icon('undo',15)}Undo corner</button>`}
     ${drawing||has?`<button id="spacing-check" class="primary" ${enough?'':'disabled'}>Check drawing</button>
       <button id="spacing-cancel">${has?'Clear drawing':'Cancel'}</button>`:''}
     </div>
     <p id="spacing-area-status" role="status">${drawing?`${count(outline.length,'corner')}. Click at least three corners, or pan with arrow keys and press Enter at the center. The outline stays temporary.`:
       'Check distinct camera positions using the central portion of each frame. This leaves the saved plan and photos unchanged.'}</p>`;
   if($('spacing-linked'))$('spacing-linked').onclick=()=>checkArea();
   if($('spacing-draw'))$('spacing-draw').onclick=()=>{
     drawing=true;clearPoint();map?.doubleClickZoom.disable();areaControls();
     bar.scrollIntoView({block:'start'});
   };
   if($('spacing-undo'))$('spacing-undo').onclick=()=>{
     outline.pop();areaControls();
     bar.scrollIntoView({block:'start'});
     $('capture-map').focus({preventScroll:true});
   };
   if($('spacing-check'))$('spacing-check').onclick=()=>checkArea(true);
   if($('spacing-cancel'))$('spacing-cancel').onclick=()=>{endArea();clearPoint();areaControls();};
   area?.remove();area=L.layerGroup().addTo(map);
   const vertices=outline.map(ll);
   const style={color:'#102d44',weight:3,fillColor:'#efffff',fillOpacity:.16,interactive:false};
   if(enough)L.polygon(vertices,style).addTo(area);
   else if(has)L.polyline(vertices,style).addTo(area);
   for(const p of vertices)L.circleMarker(p,{color:'white',fillColor:'#102d44',fillOpacity:1,radius:5,weight:2,interactive:false}).addTo(area);
 }
 function drawPlan(){
   const plan=c.mission;
   if(!map||!plan)return;
   let drawn=0;
   for(const shape of Array.isArray(plan.shapes)?plan.shapes:[]){
     if(!shape||!['area','exclusion','corridor'].includes(shape.kind)||!Array.isArray(shape.coords)||
        shape.coords.length<2||!shape.coords.every(locatable))continue;
     const style={color:shape.kind==='exclusion'?'#ad3e38':'#203a59',weight:2,fill:false,dashArray:'6 4',interactive:false};
     const line=shape.coords.map(ll);
     (shape.kind==='corridor'?L.polyline(line,style):L.polygon(line,style)).addTo(map);drawn++;
   }
   for(const t of targets){
     L.circleMarker(ll(t.xy),{radius:5,weight:2,color:'#293d5c',fillColor:'white',fillOpacity:1,interactive:false})
       .bindTooltip(esc(t.id),{permanent:true,direction:'top',className:'spacing-label'}).addTo(map);drawn++;
   }
   if(drawn)$('spacing-plan').textContent='Dashed outlines and labeled targets are from the linked plan.';
 }
 function showNearest(row:Nearest){
   const gps=records.get(row.name)?.gps;
   if(!map||!locatable(gps))return;
   clearPoint();
   const a=ll(row.position),b=ll(gps);
   // Show the short link even if its endpoints straddle the date line.
   a.lng+=360*Math.round((b.lng-a.lng)/360);
   pin=L.layerGroup([
     L.polyline([a,b],{color:'#173c55',weight:3,dashArray:'5 5',interactive:false}),
     L.circleMarker(a,{radius:9,weight:3,color:'#244c97',fillOpacity:0,interactive:false}),
     L.circleMarker(b,{radius:5,weight:1,color:'white',fillColor:'#007466',fillOpacity:1,interactive:false})
   ]).addTo(map);
   fits(L.latLngBounds(a,b));
   $('spacing-pick').innerHTML=`<div class="spacing-tools"><b>Waypoint ${row.waypoint} · ${fmt(row.meters,'m')} to nearest photo</b>
     <button id="spacing-clear-nearest" aria-label="Clear selection">${icon('close',16)}</button></div>
     <p>Blue ring = planned position. Green dot = photo GPS.${row.uses>1?' This photo is nearest to '+row.uses+' waypoints.':''}</p>
     ${inspectButton(row.name)}`;
   $('spacing-clear-nearest').onclick=()=>{clearPoint();if(extent)fits(extent);};
   $('capture-map').scrollIntoView({block:'start'});
 }
 function renderComparison(plan:Comparison,review:Review){
   const box=$('spacing-comparison');
   const shared=plan.rows.filter(r=>r.uses>1).length;
   box.innerHTML=`<summary>Planned photo positions · ${count(plan.rows.length,'waypoint')}</summary>
     <p>Median spacing between adjacent photo waypoints <b>${fmt(plan.spacingM,'m')}</b> (${count(plan.pairs,'pair')}).
       Between recorded photos <b>${fmt(review.meters,'m')}</b> (${count(review.located,'pair')}). Turns and pauses can affect these figures.</p>
     <p>${count(plan.positioned,'geotagged photo')} · ${count(plan.positions,'GPS position')} · ${count(plan.distinct,'distinct photo')} in the list.
       ${shared?shared+' waypoints share a nearest photo.':''} GPS alone cannot confirm a shot. For ties, one filename is shown.</p>
     <div class="spacing-summary">
       <span>Median <b>${fmt(plan.medianM,'m')}</b></span><span>Farthest <b>${fmt(plan.rows[0].meters,'m')}</b></span>
       <label>Show distances over <input id="spacing-limit" type="number" step="any" min="0" placeholder="All"> m</label>
     </div>
     <p id="spacing-found" aria-live="polite"></p>
     <div class="spacing-pairs" id="spacing-nearest"></div>
     <div class="spacing-pages"><button id="spacing-prev">Previous</button><button id="spacing-next">Next</button></div>`;
   let start=0;
   const limit=$<HTMLInputElement>('spacing-limit'),prev=$<HTMLButtonElement>('spacing-prev'),next=$<HTMLButtonElement>('spacing-next');
   function page(){
     const valid=limit.validity.valid;
     const rows=!valid?[]:limit.value===''?plan.rows:plan.rows.filter(r=>r.meters>limit.valueAsNumber);
     const stop=Math.min(rows.length,start+50);
     $('spacing-found').textContent=!valid?'Enter zero or a positive distance.':!rows.length?'No distances above this value.':
       `${start+1}–${stop} of ${rows.length} · Farthest first. Select a waypoint to see both positions.`;
     prev.disabled=!start;next.disabled=stop>=rows.length;
     prev.parentElement!.hidden=rows.length<=50;
     const list=$('spacing-nearest');
     list.innerHTML=rows.slice(start,stop).map((r,i)=>`<div>
       <button data-nearest="${i}">Waypoint ${r.waypoint} · ${fmt(r.meters,'m')}</button>
       ${inspectButton(r.name)}${r.uses>1?`<small>Nearest to ${r.uses} waypoints</small>`:''}</div>`).join('');
     list.scrollTop=0;
     list.querySelectorAll<HTMLButtonElement>('[data-nearest]').forEach((btn,i)=>btn.onclick=()=>showNearest(rows[start+i]));
   }
   prev.onclick=()=>{start-=50;page();};next.onclick=()=>{start+=50;page();};
   limit.oninput=()=>{start=0;page();};
   page();
 }
 async function compare(){
   const initial=current,btn=$<HTMLButtonElement>('compare-positions');
   btn.disabled=true;btn.textContent='Comparing…';
   try{
     const result=await api<Review>('processing/spacing',{...body(),comparePlan:true});
     if(!live||current!==initial)return;
     if(!result.comparison||result.group!==selected)throw Error('Refresh the capture to compare these positions.');
     renderComparison(result.comparison,result);
   }catch(e){
     if(!live||current!==initial)return;
     $('spacing-comparison-error').textContent=e instanceof Error?e.message:'Comparison unavailable.';
     btn.disabled=false;btn.textContent='Compare positions';
   }
 }
 function drawPositions(review:Review){
   const points=review.names.map(n=>records.get(n)!).filter(f=>locatable(f.gps));
   if(!points.length)return;
   map=L.map('capture-map',{scrollWheelZoom:false,maxZoom:22,preferCanvas:true});
   captureBackground(map);
   extent=L.latLngBounds(points.map(p=>ll(p.gps!)));
   fits(extent);
   L.control.scale({imperial:false,maxWidth:110}).addTo(map);
   map.on('click',e=>drawing?addCorner(e.latlng):pointReview(e.latlng));
   map.getContainer().onkeydown=e=>{
     if(!drawing||!map||e.target!==map.getContainer())return;
     if(e.key==='Enter'){e.preventDefault();addCorner(map.getCenter());}
     if(e.key==='Escape'){endArea();areaControls();$('spacing-draw').focus({preventScroll:true});}
   };
   const flagged=new Set(review.gaps.flatMap(pair=>[pair.first,pair.second]));
   const renderer=L.layerGroup().addTo(map);marks=renderer;
   for(const f of points){
     const alert=flagged.has(f.name),position=ll(f.gps!);
     L.circleMarker(position,{radius:alert?5.5:4.5,color:'#fff',weight:1.4,fillColor:alert?'#b94d16':'#006c63',fillOpacity:.97,
       bubblingMouseEvents:false}).bindTooltip(esc(f.name)).on('click',e=>{
        if(drawing){addCorner((e as L.LeafletMouseEvent).latlng);return;}
        clearPoint();
        $('spacing-pick').innerHTML=`<b>${esc(f.captured||'Time unknown')}</b> ${inspectButton(f.name)}
           ${rings.length?'<button id="spacing-near">Find nearby views</button>':''}`;
        if($('spacing-near'))$('spacing-near').onclick=()=>pointReview(position);
     }).addTo(renderer);
   }
   drawPlan();
   $('spacing-fit').onclick=()=>{if(extent)fits(extent);};
   $<HTMLInputElement>('spacing-centers').onchange=()=>{
     if(!map||!marks)return;
     if($<HTMLInputElement>('spacing-centers').checked)marks.addTo(map);else marks.remove();
   };
 }
 function hideModel(){
   endArea();
   seq++;estimate=undefined;rings=[];
   if(!live||!$('spacing-result'))return;
   footprint?.remove();footprint=undefined;clearPoint();
   $('spacing-result').replaceChildren();$('spacing-error').textContent='';
   $('spacing-build')?.removeAttribute('disabled');
   if(marks&&map){marks.addTo(map);$<HTMLInputElement>('spacing-centers').checked=true;}
 }
 function drawModel(model:Model){
   if(!map)return;
   endArea();
   footprint?.remove();clearPoint();
   const [w,s,e,n]=model.bounds;
   extent=L.latLngBounds([s,w],[n,e]);
   footprint=L.imageOverlay('data:image/png;base64,'+model.png,extent,{interactive:false,
     alt:'Estimated near-nadir footprint counts'}).addTo(map);
   rings=model.footprints.map(f=>({name:f.name,points:f.corners.map(p=>map!.project(ll(p),18))}));
   marks?.remove();
   $<HTMLInputElement>('spacing-centers').checked=false;
   const counts=targets.map((t,i)=>{
     const at=map!.project(ll(t.xy),18);
     return {i,id:t.id,count:rings.filter(r=>inside(at,r.points)).length};
   }).sort((a,b)=>a.count-b.count);
   $('spacing-result').innerHTML=`<div class="spacing-legend"><b>Full frames</b>
     ${legend.map(([color,label])=>`<span><i style="background:${color}"></i>${label}</span>`).join('')}
     <button id="spacing-clear">Show positions only</button></div>
     <p>${model.footprints.length} modeled frames · ${numberText(model.width,1)} × ${numberText(model.depth,1)} m each ·
       ${numberText(model.cmPerPixel)} cm/px at ${numberText(model.agl,1)} m. These rectangles assume straight down and include repeat shots.</p>
     ${counts.length?`<div class="spacing-targets"><b>Planned targets</b>${counts.map(t=>`<button data-view-target="${t.i}" class="${t.count?'':'spacing-zero'}">
       ${esc(t.id)} · ${count(t.count,'view')}</button>`).join('')}</div>
       <p>Fewest full frames first. Pins are approximate. Inspect the originals for visibility.</p>`:''}
     <div id="spacing-area"></div>`;
   areaControls();
   $('spacing-clear').onclick=hideModel;
   fits(extent);
 }
 function body(){
   return {id:c.id,reviewRevision:c.reviewRevision,files:c.files.length,group:selected||undefined,studyProduct:c.studyProduct};
 }
 async function build(){
   const params={agl:Number(val('spacing-height')),diagonal:Number(val('spacing-angle'))};
   const n=++seq;
   $('spacing-error').textContent='';$('spacing-build').setAttribute('disabled','');
   try{
     const result=await api<Review>('processing/spacing',{...body(),model:params});
     if(!live||n!==seq)return;
     if(!result.model||result.group!==selected)throw Error('The camera group changed. Refresh the capture.');
     estimate=params;drawModel(result.model);
   }catch(e){
     if(live&&n===seq)$('spacing-error').textContent=e instanceof Error?e.message:'Could not draw the preview.';
   }finally{if(live&&n===seq)$('spacing-build')?.removeAttribute('disabled');}
 }
 function render(review:Review){
   clean();current=review;
   const choice=review.choices.find(g=>g.key===review.group);
   const omissions=describe(review.skipped);
   jump.textContent=review.flagged?'Review '+review.flagged+' spacing alerts':'Photo spacing';
   if(!choice){
     host.innerHTML=`<h2>Photo spacing</h2><p>No photos available for this review. ${esc(omissions)}</p>`;
     return;
   }
   selected=choice.key;
   const positions=review.names.filter(n=>locatable(records.get(n)?.gps)).length;
   const onlyWhole=review.wholeSeconds===choice.count&&review.seconds!=null;
   const interval=onlyWhole?numberText(review.seconds,Number.isInteger(review.seconds)?0:1)+' s':fmt(review.seconds,'s');
   const h=review.relative,missing=describe(review.unusable);
   host.innerHTML=`<div class="spacing-tools"><div><h2>Photo spacing</h2><p>Compare consecutive exposures and inspect possible gaps.</p></div>
      <select id="spacing-group" aria-label="Camera and image size">${options(review.choices.map((g,i)=>
       [g.key,(review.choices.length>1?i+1+'. ':'')+g.name+' ('+g.count+')']),selected)}</select></div>
     <div class="spacing-stats">
      ${metric(interval,'Photo clock median · '+count(review.timed,'pair'))}
      ${metric(fmt(review.meters,'m'),'Median spacing · '+review.located+' pairs')}
      ${metric(String(review.flagged),'Pairs to inspect')}
      ${metric(positions+' / '+choice.count,'Camera positions')}</div>
     ${review.wholeSeconds?`<p>${count(review.wholeSeconds,'timestamp')} at whole seconds only. Rounding can shift the median.
       ${review.meanSeconds!=null?'Mean interval including pauses · '+fmt(review.meanSeconds,'s')+'.':''}</p>`:''}
     ${canScan?timingPanel(logs):''}
     ${c.mission?planned&&positions?`<details id="spacing-comparison"><summary>Compare ${planned} planned photo ${planned===1?'position':'positions'}</summary>
       <p>Find the nearest photo GPS position in this group for each photo waypoint. The same photo can appear more than once.
       This cannot confirm which shots fired.</p>
       <button id="compare-positions">Compare positions</button><span id="spacing-comparison-error" role="alert"></span></details>`:
       `<p>${planned?'No GPS positions in this group to compare with the plan.':'The linked plan has no explicit photo waypoints to compare.'}</p>`:''}
     ${positions?`<div class="spacing-tools map-key">
       <label><input type="checkbox" id="spacing-centers" checked> Camera centers</label>
       ${review.flagged?'<span>Orange marks pairs to inspect</span>':''}
       <button id="spacing-fit">${icon('expand',14)}Fit map</button></div>`:''}
     <div id="spacing-result" aria-live="polite"></div>
     <div id="capture-map" ${positions?'':'hidden'} aria-label="Recorded photo positions"></div>
     <div id="spacing-pick" aria-live="polite"></div>
     <p>${positions?'EXIF positions can be displaced. Check the photos for actual overlap and obstructions.':'No readable positions to map in this camera group.'}
       <span id="spacing-plan"></span></p>
     ${review.flagged?`<details class="spacing-alerts"><summary>Inspect ${review.flagged} unusually long intervals or distances</summary>
       <p>Turns, breaks and separate flights can also cause these. ${review.flagged>100?'Showing the largest 100 ratios.':''}</p>
       <div class="spacing-pairs">${review.gaps.map((g,i)=>`<div>
         <button data-gap="${i}" ${!locatable(records.get(g.first)?.gps)||!locatable(records.get(g.second)?.gps)?'disabled':''}>
          ${icon('map',14)}${fmt(g.seconds,'s')} · ${fmt(g.meters,'m')}</button>
         ${inspectButton(g.first)}${inspectButton(g.second)}</div>`).join('')}</div></details>`:''}
     ${review.eligible?`<details class="spacing-assumptions" ${estimate?'open':''}><summary>Estimate coverage on level ground · ${review.eligible} eligible photos</summary>
       <p>Use one height above the ground for these frames. Terrain, tilt, distortion, camera bias and obstacles can shift or hide features.
       Use this model to find areas to inspect. It cannot establish survey coverage.</p>
       <div class="spacing-form">
        <label>Assumed height above ground (m)<input id="spacing-height" type="number" min="0.5" max="1500" step="any" placeholder="Enter AGL" value="${estimate?.agl??''}"></label>
        <label>Diagonal field of view (°)<input id="spacing-angle" type="number" min="5" max="150" step="any" placeholder="Camera specs" value="${estimate?.diagonal??choice.diagonal??''}"></label>
        <button class="primary" id="spacing-build">Estimate views</button></div>
       <div id="spacing-error" role="alert"></div>
       <p>${choice.diagonal!=null?'Mini 4 Pro default from DJI’s lens specification. Confirm the crop and lens mode. ':''}
       ${h?`Reported relative heights range from ${numberText(h[0],1)} to ${numberText(h[1],1)} m in ${h[2]} photos. The camera’s reference may differ from the ground here.`:''}</p>
       </details>`:''}
     <details class="spacing-method"><summary>Which photos count?</summary>
       <p>${choice.count} distinct files in this camera group · ${review.decoded} fully decoded. ${canScan?'Run the photo check before relying on the selection.':'The selection was saved with this study.'}</p>
       <p>${omissions?'Omitted across this capture · '+omissions+'. ':''}Matching JPEGs take priority over RAW pairs for this review. Processing choices stay separate.</p>
       <p>Compare camera times within the same date and time offset. Different cameras of the same model can share a group.
       ${review.unknownTime} invalid or missing times · ${review.tied} tied times. Ties break the sequence. Missing positions prevent distance comparisons.
       Each flag requires four comparable pairs and a gap at least 1.8 times the positive median.</p>
       <p>Coverage uses upright frames with a mapped position, camera yaw and gimbal pitch and roll within 2° of level nadir.
       ${missing?'Outside the model · '+missing+'. ':''}Untagged and tilted frames may still be useful for reconstruction.</p>
     </details>`;
   $('spacing-group').onchange=()=>{estimate=undefined;selected=val('spacing-group');void refresh();};
   if(canScan)bindTiming(api,body(),inspectButton);
   if(positions)drawPositions(review);
   if($('compare-positions'))$('compare-positions').onclick=()=>void compare();
   if(review.eligible){
     $('spacing-height').oninput=$('spacing-angle').oninput=hideModel;
     $('spacing-build').onclick=()=>void build().then(()=>{if(live&&rings.length)$('spacing-result').scrollIntoView({block:'nearest'});});
     if(review.model)drawModel(review.model);
   }
 }
 host.onclick=e=>{
   const btn=(e.target as Element).closest('button');
   if(btn?.dataset.viewTarget!=null&&map&&rings.length){
     const pos=ll(targets[Number(btn.dataset.viewTarget)].xy);
     map.panTo(pos,{animate:false});pointReview(pos);
     $('capture-map').scrollIntoView({block:'start'});
   }
   if(btn?.dataset.pickPhoto)inspect(btn.dataset.pickPhoto);
   if(btn?.dataset.gap!=null&&map&&current){
     const g=current.gaps[Number(btn.dataset.gap)];
     const a=ll(records.get(g.first)!.gps!),b=ll(records.get(g.second)!.gps!);
     clearPoint();
     pin=L.polyline([a,b],{color:'#ad4a18',weight:3,dashArray:'6 5',interactive:false}).addTo(map);
     fits(L.latLngBounds([a,b]));
     $('spacing-pick').innerHTML=`<b>${fmt(g.seconds,'s')} · ${fmt(g.meters,'m')} between positions</b>
       <div class="spacing-hits">${inspectButton(g.first)}${inspectButton(g.second)}</div>
       <p>The dashed line joins two camera positions. The route between them is unknown.</p>`;
     $('capture-map').scrollIntoView({block:'nearest'});
   }
 };
 async function refresh(){
   const n=++seq;
   clean();
   if(checking){
     jump.textContent='Photo spacing';
     host.innerHTML='<p role="status">Checking originals. Photo spacing and estimated views will refresh when the check pauses or finishes.</p>';
     return;
   }
   host.innerHTML='<p>Reading camera positions…</p>';
   try{
     const result=await api<Review>('processing/spacing',{...body(),model:estimate});
     if(live&&n===seq)render(result);
   }catch(e){
     if(!live||n!==seq)return;
     if(estimate||selected){estimate=undefined;selected='';void refresh();return;}
     clean();host.textContent=e instanceof Error?e.message:'Could not load photo spacing.';
   }
 }
 // Each inspection can change which photos belong in the map. Invalidate
 // pending responses too, including when a single check overlaps a batch.
 function beginCheck(){
   checking++;
   void refresh();
   return ()=>{checking--;if(live&&!checking)void refresh();};
 }
 void refresh();
 return {beginCheck,refresh:()=>{void refresh();},close:()=>{live=false;seq++;clean();}};
}
