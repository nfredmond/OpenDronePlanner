/** Explore recorded camera centers. Only explicit assumptions produce a footprint. */
import L from 'leaflet';
import {captureBackground} from './background_maps';
import {icon} from './icons';
import {$,esc,numberText,options,val,type Api,type XY} from './workspace';
import './capture_spacing.css';

type Photo={name:string;kind:string;gps?:number[];captured?:string};
type Plan={shapes?:{kind:string;coords:XY[]}[];targets?:{id:string;lon:number;lat:number}[]};
type Capture={id:string;files:Photo[];mission?:Plan;reviewRevision?:string;excludedPhotos?:{name:string}[]};
type Counts=Record<string,number>;
type Group={key:string;name:string;count:number;diagonal:number|null};
type Gap={first:string;second:string;seconds:number;meters:number|null;timeGap:boolean;distanceGap:boolean};
type Model={bounds:[number,number,number,number];width:number;depth:number;cmPerPixel:number;agl:number;
 diagonal:number;png:string;footprints:{name:string;corners:XY[]}[]};
type Review={choices:Group[];skipped:Counts;group:string;names:string[];relative:[number,number,number]|null;
 eligible:number;decoded:number;unusable:Counts;tied:number;unknownTime:number;sessions:number;timed:number;
 located:number;seconds:number|null;meters:number|null;flagged:number;gaps:Gap[];model?:Model};
const reasons:Record<string,string>={duplicate:'byte duplicates',warnings:'file warnings',pairedRaw:'paired RAW files',
 excluded:'manually excluded',angles:'unknown camera angles',position:'no mapped position',
 orientation:'unknown size or rotated',oblique:'tilted'};
const describe=(t:Counts)=>Object.entries(t).map(([key,count])=>count+' '+reasons[key]).join(' · ');
const ll=([lon,lat]:number[])=>L.latLng(lat,lon);
const locatable=(gps?:number[]):gps is XY=>!!gps&&Number.isFinite(gps[0])&&Number.isFinite(gps[1])&&Math.abs(gps[1])<=85&&Math.abs(gps[0])<=180;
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

export function mountSpacing(c:Capture,api:Api,inspect:(name:string)=>void){
 const host=$('spacing-review'),jump=$('spacing-jump');
 const records=new Map(c.files.filter(f=>f.kind==='photo').map(f=>[f.name,f]));
 let map:L.Map|undefined,seq=0,live=true,current:Review|undefined;
 let selected='',estimate:{agl:number;diagonal:number}|undefined;
 let marks:L.LayerGroup|undefined,footprint:L.Layer|undefined,pin:L.Layer|undefined;
 let extent:L.LatLngBounds|undefined;
 let rings:{name:string;points:L.Point[]}[]=[];
 const fits=(g:L.LatLngBounds)=>map?.fitBounds(g,{padding:[26,26],maxZoom:21,animate:false});
 const inspectButton=(name:string)=>`<button type="button" data-pick-photo="${esc(name)}">${icon('photo',14)}${esc(name)}</button>`;
 jump.onclick=()=>{host.scrollIntoView({block:'start'});host.focus({preventScroll:true});};
 function clean(){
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
   $('spacing-pick').innerHTML=`<div class="spacing-tools"><b>${hits.length} estimated ${hits.length===1?'view':'views'} at this spot</b>
    <button id="clear-spacing-pick" aria-label="Clear selection">${icon('close',16)}</button></div>
    <p>${hits.length?'Check the originals for actual visibility.':'No eligible frame covers this spot in the model. Review nearby photos and the height assumption.'}</p>
    <div class="spacing-hits">${hits.slice(0,100).map(h=>inspectButton(h.name)).join('')}</div>
    ${hits.length>100?'<small>Showing the first 100 photos.</small>':''}`;
   $('clear-spacing-pick').onclick=clearPoint;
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
   for(const t of Array.isArray(plan.targets)?plan.targets:[]){
     if(!t||!locatable([t.lon,t.lat]))continue;
     L.circleMarker([t.lat,t.lon],{radius:5,weight:2,color:'#293d5c',fillColor:'white',fillOpacity:1,interactive:false})
       .bindTooltip(esc(t.id||'Target'),{permanent:true,direction:'top',className:'spacing-label'}).addTo(map);drawn++;
   }
   if(drawn)$('spacing-plan').textContent='Dashed outlines and labeled targets are from the linked plan.';
 }
 function drawPositions(review:Review){
   const points=review.names.map(n=>records.get(n)!).filter(f=>locatable(f.gps));
   if(!points.length)return;
   map=L.map('capture-map',{scrollWheelZoom:false,maxZoom:22,preferCanvas:true});
   captureBackground(map);
   extent=L.latLngBounds(points.map(p=>ll(p.gps!)));
   fits(extent);
   L.control.scale({imperial:false,maxWidth:110}).addTo(map);
   map.on('click',e=>pointReview(e.latlng));
   const flagged=new Set(review.gaps.flatMap(pair=>[pair.first,pair.second]));
   const renderer=L.layerGroup().addTo(map);marks=renderer;
   for(const f of points){
     const alert=flagged.has(f.name),position=ll(f.gps!);
     L.circleMarker(position,{radius:alert?5.5:4.5,color:'#fff',weight:1.4,fillColor:alert?'#b94d16':'#006c63',fillOpacity:.97,
       bubblingMouseEvents:false}).bindTooltip(esc(f.name)).on('click',()=>{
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
   seq++;estimate=undefined;rings=[];
   if(!live||!$('spacing-result'))return;
   footprint?.remove();footprint=undefined;clearPoint();
   $('spacing-result').replaceChildren();$('spacing-error').textContent='';
   $('spacing-build')?.removeAttribute('disabled');
   if(marks&&map){marks.addTo(map);$<HTMLInputElement>('spacing-centers').checked=true;}
 }
 function drawModel(model:Model){
   if(!map)return;
   footprint?.remove();clearPoint();
   const [w,s,e,n]=model.bounds;
   extent=L.latLngBounds([s,w],[n,e]);
   footprint=L.imageOverlay('data:image/png;base64,'+model.png,extent,{interactive:false,
     alt:'Estimated near-nadir footprint counts'}).addTo(map);
   rings=model.footprints.map(f=>({name:f.name,points:f.corners.map(p=>map!.project(ll(p),18))}));
   marks?.remove();
   $<HTMLInputElement>('spacing-centers').checked=false;
   $('spacing-result').innerHTML=`<div class="spacing-legend"><b>Estimated views</b>
     ${legend.map(([color,label])=>`<span><i style="background:${color}"></i>${label}</span>`).join('')}
     <button id="spacing-clear">Show positions only</button></div>
     <p>${model.footprints.length} modeled frames · ${numberText(model.width,1)} × ${numberText(model.depth,1)} m each ·
       ${numberText(model.cmPerPixel)} cm/px at ${model.agl} m. Select a spot to find possible views.</p>`;
   $('spacing-clear').onclick=hideModel;
   fits(extent);
 }
 function body(){
   return {id:c.id,reviewRevision:c.reviewRevision,files:c.files.length,group:selected||undefined};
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
   const h=review.relative,missing=describe(review.unusable);
   host.innerHTML=`<div class="spacing-tools"><div><h2>Photo spacing</h2><p>Compare consecutive exposures and inspect possible gaps.</p></div>
      <select id="spacing-group" aria-label="Camera and image size">${options(review.choices.map((g,i)=>
       [g.key,(review.choices.length>1?i+1+'. ':'')+g.name+' ('+g.count+')']),selected)}</select></div>
     <div class="spacing-stats">
      ${metric(fmt(review.seconds,'s'),'Median interval · '+review.timed+' pairs')}
      ${metric(fmt(review.meters,'m'),'Median spacing · '+review.located+' pairs')}
      ${metric(String(review.flagged),'Pairs to inspect')}
      ${metric(positions+' / '+choice.count,'Camera positions')}</div>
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
       <p>${choice.count} distinct files in this camera group · ${review.decoded} fully decoded. Run the photo check before relying on the selection.</p>
       <p>${omissions?'Omitted across this capture · '+omissions+'. ':''}Matching JPEGs take priority over RAW pairs for this review. Processing choices stay separate.</p>
       <p>Compare camera times within the same date and time offset. Different cameras of the same model can share a group.
       ${review.unknownTime} invalid or missing times · ${review.tied} tied times. Ties break the sequence. Missing positions prevent distance comparisons.
       Each flag requires four comparable pairs and a gap at least 1.8 times the positive median.</p>
       <p>Coverage uses upright frames with a mapped position, camera yaw and gimbal pitch and roll within 2° of level nadir.
       ${missing?'Outside the model · '+missing+'. ':''}Untagged and tilted frames may still be useful for reconstruction.</p>
     </details>`;
   $('spacing-group').onchange=()=>{estimate=undefined;selected=val('spacing-group');void refresh();};
   if(positions)drawPositions(review);
   if(review.eligible){
     $('spacing-height').oninput=$('spacing-angle').oninput=hideModel;
     $('spacing-build').onclick=()=>void build().then(()=>{if(live&&rings.length)$('spacing-result').scrollIntoView({block:'nearest'});});
     if(review.model)drawModel(review.model);
   }
 }
 host.onclick=e=>{
   const btn=(e.target as Element).closest('button');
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
   clean();host.innerHTML='<p>Reading camera positions…</p>';
   try{
     const result=await api<Review>('processing/spacing',{...body(),model:estimate});
     if(live&&n===seq)render(result);
   }catch(e){
     if(!live||n!==seq)return;
     if(estimate||selected){estimate=undefined;selected='';void refresh();return;}
     clean();host.textContent=e instanceof Error?e.message:'Could not load photo spacing.';
   }
 }
 void refresh();
 return {refresh:()=>{void refresh();},close:()=>{live=false;seq++;clean();}};
}
