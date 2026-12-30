import {count,esc,numberText as n,options,type XY} from './workspace';
import {describe,humanSize,item,kindNames,projectUnit,tools,warning,
 type Check,type MeasureKind,type Observation,type Product} from './map_types';
import {icon} from './icons';
import {checkCell,diagnostic} from './residuals';
import {quantityChoice,usDetail} from './quantities';
import type {QuantitySchema} from './map_types';

export function productInfo(p:Product){
 const f=p.frame;
 const cameras:Record<string,string>={embedded:'Image metadata',uploaded:'Original geo.txt',mixed:'Partial geo.txt + metadata',
   csv:'RTK / PPK camera CSV',autel:'XT705 · experimental weights'};
 return `<details class="product-info"><summary>Product details</summary>
 <dl class="metric-rows">${item('Product',kindNames[p.kind])}${item('Source',p.source.copyOf?'Comparison copy':p.source.type==='run'?'WebODM snapshot':p.source.type==='file'?'Local GeoTIFF':'Synthetic')}
 ${item('Flight date',p.date||'Unknown')}${item('CRS',p.crsName)}${item('Grid unit',projectUnit(p))}${item('Realization',f.realization||'Unknown')}
 ${item('Epoch',String(f.epoch??'Unknown'))}${item('Height type',f.vertical)}${item('Height datum',f.verticalName||'Unknown')}
 ${item('Geoid or method',f.geoid||'Unknown')}${item('Height unit',f.zUnit)}
 ${item('Dimensions',n(p.width,0)+' × '+n(p.height,0))}${item('Storage',humanSize(p.size))}
 ${item('Control input',p.source.control||'Unknown')}${item('Camera input',cameras[p.source.camera||'']||'Unknown')}</dl>
 <small>Snapshot SHA-256</small><code>${esc(p.sha256)}</code>
 <button id="map-verify">${icon('checks')}Verify saved copy</button></details>`;
}

export function draftInfo(kind:MeasureKind,points:XY[],p:Product,us?:QuantitySchema){
 if(!points.length)return kind==='point'?'Click the map to place a note.':kind==='line'?'Click both ends of a span. Add vertices for a longer path.':
 'Click around the outline. The last vertex connects to the first.';
 if(kind==='point'){
   const [x,y]=points[0];
   return 'E '+n(p.left+x*p.dx,3)+' · N '+n(p.top-y*p.dy,3)+' '+projectUnit(p);
 }
 const polygon=kind!=='line';
 let length=0,twice=0;
 for(let i=0;i<points.length;i++){
   const [x,y]=points[i],[a,b]=points[(i+1)%points.length];
   if(i<points.length-1||polygon)length+=Math.hypot(x-a,(y-b)*p.dy/p.dx);
   twice+=x*b-a*y;
 }
 const area=Math.abs(twice)*p.resolution**2*p.dy/p.dx/2,distance=length*p.resolution;
 const summary=polygon?n(area)+' m² · '+n(distance)+' m perimeter':n(distance)+' m';
 const equivalent=us&&points.length>1?(polygon?' · '+n(area/us.fields.areaAcres[1],4)+' ac':'')+
   ' · '+n(distance/us.fields.lengthFt[1])+' ft'+(polygon?' perimeter':''):'';
 return points.length+' vertices · '+summary+equivalent;
}

export function measureForm(kind:MeasureKind,count:number,surfaces:Product[],surface:string,canImport=true){
 const needed=['volume','stable','change'].includes(kind);
 const hints:Record<MeasureKind,string>={
  point:'Locate an issue, add a description and choose a priority.',
  line:'Trace a path. Add a surface for a profile, or measure two targets to check scale.',
  area:'Trace the perimeter. An elevation surface adds height statistics.',
  volume:'Trace the toe of a pile or the boundary of a cut. Choose how to model its base.',
  stable:'Outline unchanged ground covered by both surveys. Keep the change area outside this patch.',
  change:'Compare two dates. Start with a patch of unchanged ground to check alignment.'
 };
 const has=!needed||surfaces.length>0;
 const compare=kind==='change'||kind==='stable';
 const needs=kind==='line'?2:kind==='point'?1:3;
 const picks=surfaces.map(p=>[p.id,describe(p)] as [string,string]);
 if(!needed)picks.unshift(['','No elevation sampling']);
 const callout=!has?warning('Add an overlapping DSM or DTM with a known height reference. Match the grid, realization and epoch.'):'';
 return `<h2>${kind==='line'?'Line & profile':kind==='point'?'Field note':tools[kind]}</h2>
 <p>${hints[kind]}</p>${callout}
 ${!has&&canImport?'<button id="need-layer">Add an elevation surface</button>':''}
 ${compare?`<div class="mode-toggle"><button data-measure-mode="stable" class="${kind==='stable'?'active':''}">1 · Stable area</button><button data-measure-mode="change" class="${kind==='change'?'active':''}">2 · Change</button></div>`:''}
 <div class="draft-box"><div id="draft-info"></div><div id="shape-editor"></div></div>
 <label>Name<input id="obs-name" maxlength="120" value="${esc(tools[kind])} ${count+1}"></label>
 ${surfaces.length?`<label>${compare?'Later surface':'Elevation surface'}<select id="obs-surface">${options(picks,surface)}</select></label>`:''}
 ${!surfaces.length&&!needed?(canImport?'<small>Horizontal only. Add a matching, referenced surface to read heights.</small>':
   '<small>Horizontal only. This example has no surface with a confirmed height reference.</small>'):''}
 ${['line','volume','change'].includes(kind)?quantityChoice():''}
 ${kind==='line'?`<label><span>Measured horizontal span · <span data-unit>m</span></span><input type="number" min="0" step="any" id="obs-tape" placeholder="Optional, two targets only"></label>
 <small>Compare a level taped distance with grid distance. Scale can differ between ground and grid. This cannot establish position or height.</small>`:''}
 ${kind==='volume'?`<label>Base<select id="obs-base"><option value="boundary">Plane fitted to the boundary</option><option value="constant">Horizontal elevation</option></select></label>
 <div id="obs-base-option"></div>`:''}
 ${compare?'<div id="obs-comparison"></div>':''}
 ${kind==='volume'||kind==='change'?`
 <label><span>Height error to test · <span data-unit>m</span></span><input type="number" min="0" step="any" id="obs-bias" placeholder="Optional"></label>
 <small>Shows how much the volume would shift if every height were off by this amount. It does not measure the actual error.</small>
 <details><summary>Material, weight and cost</summary>
 <label>Material<input id="obs-material" maxlength="80" placeholder="Optional"></label>
 <label><span>Bulk density · <span data-unit>kg/m³</span></span><input type="number" min="0" step="any" id="obs-density"></label>
 <label><span>Price · <span data-unit>USD/m³</span></span><input type="number" min="0" step="any" id="obs-cost"></label>
 <small>Applied to volume above the base or to positive change only.</small></details>`:''}
 ${kind==='point'?'<label>Priority<select id="obs-priority"><option value="note">Note</option><option value="review">Needs review</option><option value="urgent">Urgent</option></select></label>':''}
 <label>Description<textarea rows="2" id="obs-notes" maxlength="800" placeholder="Optional field context"></textarea></label>
 <div class="save-bar"><button class="primary wide" id="obs-save" data-minimum="${needs}" disabled>Save ${tools[kind].toLowerCase()}</button></div>`;
}

export function profileChart(row:Observation){
 const points=row.result.profile;
 if(!points)return '';
 const h=points.flatMap(([,z])=>z==null?[]:[z]);
 if(!h.length)return warning('The profile falls outside valid surface coverage.');
 const low=Math.min(...h),high=Math.max(...h),length=points.at(-1)![0];
 let d='',fill='',start=true,previous=0;
 for(const [distance,z] of points){
   if(z==null){if(!start)fill+='L'+previous+',93Z';start=true;continue;}
   const x=+(distance/length*300).toFixed(2),y=+(high===low?45:87-78*(z-low)/(high-low)).toFixed(2);
   d+=(start?'M':'L')+x+','+y;
   fill+=(start?'M'+x+',93':'')+'L'+x+','+y;previous=x;start=false;
 }
 if(!start)fill+='L'+previous+',93Z';
 return `<figure class="elev-chart"><figcaption>Elevation profile · m</figcaption><div class="range"><span>${n(low)} low</span><span>${n(high)} high</span></div>
 <svg viewBox="0 0 300 96" preserveAspectRatio="none" role="img" aria-label="Elevation by distance. Low ${n(low)} m, high ${n(high)} m.">
 <path d="M0 9H300 M0 48H300 M0 87H300" stroke="#b7c7d1" stroke-dasharray="3 4"/>
 <path d="${fill}" fill="#c5e8df" opacity=".8"/><path d="${d}" stroke="#007067" stroke-width="2" vector-effect="non-scaling-stroke" fill="none"/>
 <line id="elev-marker" y1="0" y2="93" stroke="#163c4a" visibility="hidden"/></svg>
 <div class="range"><span>0 m</span><span>${n(length)} m</span></div>
 <output id="elev-read">Move over the chart to locate a sample.</output></figure>`;
}
export function chartPosition(row:Observation,index:number):XY{
 const points=row.coordinates;
 const d=points.slice(1).map(([x,y],i)=>Math.hypot(x-points[i][0],y-points[i][1]));
 let target=d.reduce((s,v)=>s+v,0)*index/(row.result.profile!.length-1);
 for(let i=0;i<d.length;i++){
  if(target<=d[i]){
    const [x,y]=points[i],[a,b]=points[i+1];
    return [x+(a-x)*target/d[i],y+(b-y)*target/d[i]];
  }
  target-=d[i];
 }
 return points.at(-1)!;
}

/** The figure someone opened this record for. The full list follows below. */
export function headline(row:Observation){
 const r=row.result as Record<string,number|undefined>;
 const m3=(v:number)=>n(v,1)+' m³';
 if(row.kind==='volume'&&r.aboveM3!==undefined&&r.belowM3!==undefined)
   return r.aboveM3>=r.belowM3?[m3(r.aboveM3),'above the base']:[m3(r.belowM3),'below the base'];
 if(row.kind==='change'&&r.netM3!==undefined)return [(r.netM3>0?'+':'')+m3(r.netM3),`net · ${m3(r.aboveM3||0)} gained, ${m3(r.belowM3||0)} lost`];
 if(row.kind==='area'&&r.areaM2!==undefined)return [n(r.areaM2)+' m²','plan area'];
 if(row.kind==='line'&&r.lengthM!==undefined)return [n(r.lengthM)+' m','along the grid'];
 return null;
}
/** A pile or a pit sits on one side of its base. A large share on both sides usually means a poor outline. */
export function mixedBase(row:Observation){
 const {aboveM3:up,belowM3:down}=row.result as Record<string,number|undefined>;
 return row.kind==='volume'&&up!==undefined&&down!==undefined&&Math.min(up,down)>.2*Math.max(up,down);
}
export function observationDetail(row:Observation,schema:QuantitySchema,us:boolean){
 const r=row.result,change=row.kind==='change',answer=headline(row);
 const fields:[string,string,string,number?][]=[
  ['easting','Grid E',projectUnit(row.product),3],['northing','Grid N',projectUnit(row.product),3],['elevationM','Elevation','m',3],
  ['lengthM','Grid distance','m'],['azimuthDeg','End-to-end azimuth','°'],['riseM','Rise','m'],['slopePct','Average grade','%'],
  ['validSamples','Valid samples','',0],['sampleCount','Requested samples','',0],['tapeM','Taped span','m',3],
  ['scaleDifferenceM','Grid minus tape','m',3],['scaleDifferencePct','Scale difference','%',3],
  ['areaM2','Plan area','m²'],['perimeterM','Perimeter','m'],['aboveM3',change?'Gain':'Above base','m³'],
  ['belowM3',change?'Loss':'Below base','m³'],['netM3','Signed net','m³'],['sampledAreaM2','Sampled area','m²'],
  ['coveragePct','Valid coverage','%',1],['validCells','Valid cells','',0],['missingCells','Missing cells','',0],
  ['minM','Lowest cell','m'],['maxM','Highest cell','m'],['meanM','Mean elevation','m'],
  ['deltaMeanM',row.kind==='volume'?'Mean above base (signed)':'Mean difference','m',3],
  ['deltaRmsM',row.kind==='volume'?'RMS height from base':'RMS difference','m',3],['biasM','Tested height error','m',3],
  ['sensitivityM3','Volume shift','m³'],['densityKgM3','Assumed density','kg/m³'],['aboveMassTonnes','Mass above','t'],
  ['usdPerM3','Assumed price','USD/m³'],['aboveValueUSD','Value above','USD']
 ];
 return `<div class="map-result">
 <small>${esc(tools[row.kind])} · ${esc(row.severity)} · ${new Date(row.created).toLocaleDateString()}</small>
 <h2>${esc(row.title)}</h2>${answer?`<p class="map-answer"><b>${esc(answer[0])}</b> ${esc(answer[1])}</p>`:''}<p>${esc(row.description)}</p>
 ${mixedBase(row)?warning('Much of this area lies on both sides of the base. Check that the outline follows the toe on sound ground and leaves out other features.'):''}
 <div class="studio-actions"><button id="map-locate">${icon('expand')}Locate</button><button id="map-repeat">Use shape</button><button id="map-archive">Archive</button></div>
 ${row.shapeOrigin?'<p>Saved shape · '+(row.shapeOrigin.method==='unchanged'?'original vertices':'vertices edited')+'</p>':''}
 ${usDetail(row,schema,us)}
 ${profileChart(row)}
 ${change||row.kind==='volume'?'<div id="difference-layer"></div>':''}
 ${r.missingCells?warning('Partial coverage. Calculations exclude missing cells.'):''}
 <dl class="metric-rows">${fields.filter(([k])=>k in r).map(([k,label,unit,digits])=>item(label,r[k]==null?'Unknown':n(r[k] as number,digits??2)+' '+unit)).join('')}</dl>
 ${row.base?`<p>Base · ${row.base.method==='constant'?n(row.base.zM,3)+' m horizontal':'Plane fitted to '+row.base.samples+' boundary cells. RMS '+n(row.base.fitRmseM,3)+' m.'}</p>`:''}
 ${row.material?`<p>Material · ${esc(row.material)}</p>`:''}
 ${row.surface?`<small>Surface · ${esc(describe(row.surface))}</small>`:''}
 ${row.baseline?`<small>Minus · ${esc(describe(row.baseline))}</small>`:''}
 ${change?`<p>Stable area RMS ${n(row.stableRmsM,3)} m. Ignored ${n(r.ignoredCells as number,0)} cells at or below ${n(r.thresholdM as number,4)} m absolute change.</p>`:''}
 ${r.sensitivityM3!==undefined?'<small>The volume shift is a scenario before thresholding. Review terrain, vegetation, surface classification and the chosen base.</small>':
   change||row.kind==='volume'?'<small>No height error was tested. Reuse this shape and enter one to see how much the volume would shift.</small>':''}
 </div>`;
}
export function checkDetail(check:Check){
 const s=check.stats,privateOnly=check.kind==='reference';
 const refinements=['checkerboard','ring'].map(pattern=>{
   const total=check.rows.filter(r=>r.pickMethod===pattern+'-assisted').length;
   return total?count(total,pattern+' refinement'):'';
 }).filter(Boolean);
 return `<div class="map-result"><small>Recorded by ${esc(check.reviewer)} · ${new Date(check.created).toLocaleDateString()}</small>
 <h2>${privateOnly?'Private reference differences':'Checkpoint differences'}</h2>
 ${privateOnly?'<button id="reference-record">Save private record · JSON</button><small>Includes point locations, map identity and omissions.</small>':''}
 <p>${s.nHorizontal} horizontal · ${s.nVertical} vertical · ${s.total} registered</p>
 ${refinements.length?`<small>Operator-reported methods · ${refinements.join(' · ')}. Pixel shifts are listed in the ${privateOnly?'private record':'exported checkpoint table'}.</small>`:''}
 ${warning(check.warnings.join(' '))}
 <dl class="metric-rows">${([['rmseH','Sample RMSE · horizontal'],['maxH','Worst horizontal'],['rmseZ','Sample RMSE · vertical'],
 ['maxZ','Largest vertical offset'],['biasX','Mean east'],['biasY','Mean north'],['biasZ','Mean height']]).map(([k,l])=>item(l,s[k]==null?'Unknown':n(s[k],3)+' m')).join('')}</dl>
 ${diagnostic(check)}
 <div class="data-scroll"><table class="data-grid"><thead><tr><th>Point</th><th>ΔE</th><th>ΔN</th><th>ΔZ</th></tr></thead>
 <tbody>${check.rows.map((r,i)=>`${checkCell(r,i)}
 ${r.omitted||r.noHeight?`<tr><td colspan="4"><small>${esc([r.omitted,r.noHeight].filter(Boolean).join(' · '))}</small></td></tr>`:''}`).join('')}</tbody></table></div>
 <small>Differences in meters. A centered dot indicates no reading. ${esc(check.scope)}</small></div>`;
}
