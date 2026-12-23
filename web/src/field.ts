/// <reference types="vite/client" />
import './field.css';
import logger from './phone-logger.html?raw';
import {download,esc,val} from './workspace';

export type Camera = {name:string; diagonal:number; imageWidth:number; imageHeight:number; interval:number; sensorWidth:number; sensorHeight:number; focalLength:number};
export type Target = {id?:string;lon:number; lat:number; role:'control'|'check'|'scale'};
export type Estimate = {
  camera:string; interval:number; speedLimit:number; secondsBetween:number; motionPixels:number|null;
  timed:boolean; targetPixels:number; targetViews:(number|null)[]; routeGsd:number[]|null;
  excludedPhotos:number; nadirPhotos:number; differentRoute:boolean; coverage:[number,number,number][];
};
type FieldReport = {acquisition:Estimate; footprint:{width:number;height:number;spacing:number;photoSpacing:number;gsd:number}};
type Visit = {
  count:number; distinct:number; latitude:number; longitude:number; radius95:number; maximum:number; drift:number;
  offsets:[number,number][]; warning:string;
  reference?:{distance:number;east:number;north:number};
  repeat?:{count:number;radius95:number;distance:number;reference?:{distance:number}};
  running:{count:number;distance?:number}[];
};
const fmt=(n:number,d=2)=>n.toLocaleString(undefined,{maximumFractionDigits:d,minimumFractionDigits:d});
const $=<T extends HTMLElement=HTMLElement>(id:string)=>document.getElementById(id) as T;
const roleNames={control:'Ground control',check:'Withheld check',scale:'Scale mark'};
export function targetName(t:Target,i:number){
  return t.id||({control:'G',check:'C',scale:'S'})[t.role]+String(i+1).padStart(2,'0');
}

export function flightEstimate(r:FieldReport|null,unit:string){
  if (!r) return 'Check the camera and flight settings.';
  const a=r.acquisition, fp=r.footprint, f=unit==='ft'?3.280839895:1;
  const distance=(v:number)=>fmt(v*f,1)+' '+unit;
  return `<div class="estimate-header"><b>${fmt(fp.gsd)} cm/px</b><span>Nominal detail</span></div>
    <dl class="ledger"><dt>Frame on ground</dt><dd>${fmt(fp.width*f,1)} × ${distance(fp.height)}</dd>
    <dt>Leg / photo spacing</dt><dd>${fmt(fp.spacing*f,1)} / ${distance(fp.photoSpacing)}</dd>
    <dt>Target across</dt><dd>≈ ${fmt(a.targetPixels,1)} px</dd>
    <dt>Timed speed limit</dt><dd>${distance(a.speedLimit)}/s</dd>
    <dt>At cruise speed</dt><dd>${fmt(a.secondsBetween)} s / shot</dd>
    ${a.motionPixels==null?'':`<dt>Motion at cruise</dt><dd>${fmt(a.motionPixels)} px</dd>`}
    ${a.routeGsd?`<dt>Route · ${a.nadirPhotos} nadir shots</dt><dd>${fmt(a.routeGsd[0])}–${fmt(a.routeGsd[1])} cm/px</dd>`:''}</dl>
    ${a.secondsBetween<a.interval?`<p class="caution">For timed shots, allow ${a.interval} s between frames. Slow down to ${distance(a.speedLimit)}/s or adjust coverage.</p>`:''}
    ${a.excludedPhotos?`<p class="caution">${a.excludedPhotos} oblique or unresolved shots omitted from route detail.</p>`:''}
    ${a.differentRoute?'<p class="caution">Current route differs from the inputs. Regenerate to apply new spacing or height.</p>':''}
    <small>Nominal values assume level ground and a downward camera. GSD describes pixel size. ${a.timed?'Motion excludes vibration and rolling shutter.':'Stops are planned. Timed estimates apply only while moving.'} This calculator does not set shutter or timed capture on the camera.</small>`;
}

export function targetRows(targets:Target[],r:FieldReport|null,print=false){
  if (!targets.length) return '<p>No proposed targets yet.</p>';
  return `<table class="target-table"><thead><tr><th>Mark</th><th>Intended use</th><th>Views*</th><th>${print?'Record':''}</th></tr></thead>
    <tbody>${targets.map((t,i)=>{
      const count=r?.acquisition.targetViews[i];
      const id=esc(targetName(t,i));
      return `<tr><td>${print?id:`<button data-name-target="${i}" title="Rename target" aria-label="Rename target ${id}">${id}</button>`}</td><td>${roleNames[t.role]}<small>${t.lat.toFixed(6)}, ${t.lon.toFixed(6)}</small></td>
       <td class="${count==null||count<3?'caution':''}">${count??'Unknown'}</td><td>${print?'☐ ______':`<button data-remove-target="${i}" aria-label="Remove target ${i+1}">×</button>`}</td></tr>`;
    }).join('')}</tbody></table>
    <small>* Planned nadir shots within the inscribed circle of the frame, assuming flat terrain near the target. Inspect the actual images for visibility. Pins are approximate and stay out of flight files and surveyed control.</small>`;
}

export function fieldBrief(r:FieldReport|null,targets:Target[]){
  return `<h2>Photo coverage</h2><b>${r?.acquisition.camera??'Camera unspecified'}</b>${flightEstimate(r,'m')}
    <h2>Proposed field targets</h2>${targetRows(targets,r,true)}
    <p>☐ Verify permission and safely distribute high-contrast targets around the site and interior. Photograph each center and ID. Reserve checks before fitting.</p>
    <p>☐ Record CRS, realization, epoch, height reference, geoid, units and pole height. Verify a known mark before and after observations. Reoccupy independently.</p>
    <p>☐ Without a rover, tape several horizontal distances between marks. These test local scale only. Keep phone positions for scouting.</p>
    <p>☐ Check focus, shutter, image dimensions, missed frames and coverage before leaving. Copy the originals twice.</p>`;
}

const example=`latitude,longitude
39.000020,-121.000010
39.000019,-121.000011
39.000021,-121.000009
39.000020,-121.000012
39.000021,-121.000010
39.000018,-121.000010`;
export function phoneDialog(open:(title:string,html:string)=>void, api:<T>(path:string,body?:unknown)=>Promise<T>){
  open('Phone scouting',`<p><b>A longer average may settle on the wrong spot.</b> Reflected signals and shared errors can shift every reading together. A phone attached to a survey rover displays the receiver’s solution.</p>
    <p>Set your phone down over a single target. Import one visit in time order from a GPS logger. Repeat later under different satellite geometry. Use an independently known point to test offsets.</p>
    <details><summary>Get the phone logger</summary><div><button id="phone-logger">Save phone logger · HTML</button>
      <p>Transfer the file to your phone and open it in a browser. Logging starts only after you request it and allow location. Keep the screen awake. Save the CSV before closing the page.</p>
      <small>Some mobile browsers block location or scripts in local files. In that case use a GPS logger that exports latitude and longitude. The browser may blend GPS, Wi-Fi and other sensors.</small></div></details>
    <label class="field">Stationary fixes · WGS 84 decimal degrees<input type="file" id="visit-file" accept=".csv,.txt"></label>
    <label class="field">Or paste CSV<textarea rows="4" id="visit-csv" placeholder="latitude,longitude"></textarea></label>
    <details id="phone-compare"><summary>Compare a return visit or known position</summary><div>
    <label class="field">Second visit to this target · optional CSV<input id="visit-repeat" type="file" accept=".csv,.txt"></label>
    <div class="grid"><label class="field">Known latitude<input id="ref-lat" type="number" min="-90" max="90" step="any"></label>
    <label class="field">Known longitude<input id="ref-lon" type="number" min="-180" max="180" step="any"></label></div>
    <small>Use an independently known WGS 84 position in decimal degrees. Leave both blank if unavailable. Check datum, epoch and mark identity first.</small></div></details>
    <div class="row"><button class="primary" id="visit-run">Measure scatter</button><button id="visit-example">Synthetic example</button></div>
    <div id="visit-result" aria-live="polite"></div>
    <p>Use a tape for scale checks. For absolute control, rent a corrected receiver or ask a qualified surveyor for control and separate checks. Phone fixes never enter the control file.</p>`);
  const input=$<HTMLTextAreaElement>('visit-csv'), out=$('visit-result');
  $('phone-logger').onclick=()=>download('OpenDronePlanner-phone-logger.html',logger,'text/html;charset=utf-8');
  const repeat=$<HTMLInputElement>('visit-repeat');
  let sequence=0,synthetic=false;
  const run=async()=>{
    const csv=input.value,id=++sequence;
    out.textContent='Reading fixes…';
    try {
      const file=repeat.files?.[0];
      if(file&&file.size>4_000_000)throw Error('Limit the second visit to 4 MB.');
      const latitude=val('ref-lat'),longitude=val('ref-lon');
      if(Boolean(latitude)!==Boolean(longitude))throw Error('Enter both known coordinates, or leave both blank.');
      const visit=await api<Visit>('phone',{csv,repeat:file?await file.text():undefined,
        reference:latitude&&longitude?{latitude,longitude}:undefined});
      if(csv!==input.value||id!==sequence)return;
      const k=62/(visit.maximum||1);
      const a=visit.reference,b=visit.repeat;
      const ceiling=Math.max(.1,...visit.running.map(v=>v.distance||0));
      const line=visit.running.map((v,i)=>[6+306*i/Math.max(1,visit.running.length-1),80-72*(v.distance||0)/ceiling].join(',')).join(' ');
      out.innerHTML=`<div class="visit-plot">
        <svg viewBox="-76 -76 152 152" role="img" aria-label="Offsets east and north from visit mean. Ring covers 95 percent of fixes.">
         <circle r="${k*visit.radius95}" fill="#d6efe8" stroke="#00695e" stroke-dasharray="3 3"/>
         <path d="M-68,0H68M0,-68V68" stroke="#91a8ae"/>
         ${visit.offsets.map(([x,y])=>`<circle cx="${k*x}" cy="${-k*y}" r="2" fill="#235db4"/>`).join('')}
         <text x="4" y="-63" font-size="10">N</text></svg>
        <dl class="ledger"><dt>Fixes / distinct</dt><dd>${visit.count} / ${visit.distinct}</dd><dt>95% scatter radius</dt><dd>${fmt(visit.radius95)} m</dd><dt>Farthest fix</dt><dd>${fmt(visit.maximum)} m</dd><dt>First to last half</dt><dd>${fmt(visit.drift)} m</dd></dl></div>
        <p>Scouting center · ${visit.latitude.toFixed(6)}, ${visit.longitude.toFixed(6)}<br><small>${visit.offsets.length} fixes plotted. Statistics include all fixes.</small></p>
        ${csv===example?'<p class="caution">Synthetic example. The known point is 39.000000, −121.000000. Compare the offset with the 95% scatter radius.</p>':''}
        ${a?`<div class="visit-compare"><b>Mean offset from the stated reference · ${fmt(a.distance)} m</b>
          <p>East ${fmt(a.east)} m · North ${fmt(a.north)} m</p>
          <svg viewBox="0 0 320 92" role="img" aria-label="Distance from the reference after successive groups of readings">
          <path d="M6 8H312 M6 44H312 M6 80H312" stroke="#b3cbd4" stroke-dasharray="3 3"/>
          <polyline points="${line}" fill="none" stroke="#00695e" stroke-width="2.5"/>
          ${line.split(' ').map(pair=>`<circle cx="${pair.split(',')[0]}" cy="${pair.split(',')[1]}" r="3" fill="#00695e"/>`).join('')}</svg>
          <small>Distance from known point, 0 to ${fmt(ceiling)} m. Cumulative samples from 1 to ${visit.count}, doubling until the final group. First fix ${fmt(visit.running[0].distance!)} m away. This test applies only to this visit and reference.</small></div>`:''}
        ${b?`<p><b>Return visit · ${fmt(b.distance)} m between centers</b><br>${b.count} readings · 95% scatter ${fmt(b.radius95)} m${b.reference?' · Reference offset '+fmt(b.reference.distance)+' m':''}. Common biases can affect both visits.</p>`:''}
        <b>Absolute accuracy unknown</b><p>${visit.warning}</p>`;
    } catch(e){if(id===sequence)out.textContent=String(e);}
  };
  const invalidate=()=>{sequence++;out.replaceChildren();};
  for(const el of [input,repeat,$('ref-lat'),$('ref-lon')])el.oninput=invalidate;
  const clearExample=()=>{
    if(synthetic){$<HTMLInputElement>('ref-lat').value='';$<HTMLInputElement>('ref-lon').value='';synthetic=false;}
  };
  input.oninput=()=>{clearExample();invalidate();};
  for(const id of ['ref-lat','ref-lon'])$(id).oninput=()=>{synthetic=false;invalidate();};
  $('visit-run').onclick=run;
  $('visit-example').onclick=()=>{
    input.value=example;repeat.value='';synthetic=true;
    $<HTMLInputElement>('visit-file').value='';
    $<HTMLInputElement>('ref-lat').value='39';$<HTMLInputElement>('ref-lon').value='-121';void run();
  };
  $<HTMLInputElement>('visit-file').onchange=async e=>{
    const file=(e.target as HTMLInputElement).files?.[0];
    if(!file)return;
    if(file.size>4_000_000){out.textContent='Use a CSV up to 4 MB.';return;}
    clearExample();
    input.value=await file.text();await run();
  };
}
