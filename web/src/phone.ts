/** Private, stationary phone visits. No links to the control register or mission. */
import { $, count, download, esc, numberText, type Api } from './workspace';
import {icon} from './icons';
import logger from './phone-logger.html?raw';
import './phone.css';

type Timing={firstUtc:string;lastUtc:string;elapsedSeconds:number;longestGapSeconds:number};
type Session={
  count:number; distinct:number; target:string|null; timing:Timing|null; radius95:number;
  reference?:{distance:number;east:number;north:number}|null;
};
type Sample={count:number;elapsedSeconds:number|null;fromFirstM:number;distance?:number};
type Visit=Session&{
  latitude:number; longitude:number; maximum:number; drift:number;
  offsets:[number,number][]; warning:string; running:Sample[];
  repeat?:Session&{distance:number;gapSeconds:number|null};
};
const meters=(v:number)=>numberText(v)+' m';
function duration(seconds:number){
  const s=Math.round(seconds*1000)/1000;
  if(seconds>0&&s===0)return 'under 1 ms';
  const sec=Math.round((s%60)*1000)/1000;
  return [s>=3600?Math.floor(s/3600)+' h':'',s>=60?Math.floor(s/60)%60+' min':'',
    sec||s<60?sec.toLocaleString()+' s':''].filter(Boolean).join(' ');
}

// A deterministic illustration of common bias. These values never enter the input fields.
function syntheticVisit(day:number,north:number){
  const start=Date.UTC(2026,0,day,12);
  const rows=['latitude,longitude,time_utc,target,role'];
  for(let i=0;i<=600;i++){
    const lat=39+north+0.0000013*Math.cos(i/8)+0.000001*Math.sin(i/42);
    const lon=-121.000010+0.000002*Math.sin(i/6);
    rows.push([lat.toFixed(8),lon.toFixed(8),new Date(start+i*1000).toISOString(),'SYNTHETIC-01','scouting'].join(','));
  }
  return rows.join('\n');
}

function scatter(v:Visit){
  const k=62/(v.maximum||1);
  return `<div class="visit-plot">
    <svg viewBox="-76 -76 152 152" role="img" aria-label="Offsets east and north of the visit mean. The ring shows the 95th percentile of all radii.">
      <circle r="${k*v.radius95}" fill="#d6efe8" stroke="#00695e" stroke-dasharray="3 3"/>
      <path d="M-68,0H68M0,-68V68" stroke="#91a8ae"/>
      ${v.offsets.map(([x,y])=>`<circle cx="${k*x}" cy="${-k*y}" r="1.85" fill="#235db4" fill-opacity=".72"/>`).join('')}
      <text x="4" y="-63" font-size="10">N</text>
    </svg>
    <div><dl class="ledger">
      <dt>Fixes / distinct positions</dt><dd>${v.count.toLocaleString()} / ${v.distinct.toLocaleString()}</dd>
      <dt>95% scatter radius</dt><dd>${meters(v.radius95)}</dd>
      <dt>Farthest fix from mean</dt><dd>${meters(v.maximum)}</dd>
      <dt>First to last half</dt><dd>${meters(v.drift)}</dd>
      ${v.timing?`<dt>Longest recording gap</dt><dd>${duration(v.timing.longestGapSeconds)}</dd>`:''}
    </dl><small>${v.offsets.length} fixes plotted around the mean. All fixes count equally.</small></div>
  </div>`;
}

function runningPlot(v:Visit){
  const label=v.reference?'Distance from known point':'Distance from first fix';
  const rows=v.running, last=rows.length-1;
  const distances=rows.map(s=>s.distance??s.fromFirstM);
  const peak=Math.max(.1,...distances);
  const max=Math.ceil(peak*10)/10;
  const pts=rows.map((s,i)=>{
    const fraction=v.timing?s.elapsedSeconds!/v.timing.elapsedSeconds:(s.count-1)/(v.count-1);
    const x=6+348*fraction, y=78-70*distances[i]/max;
    return {x,y};
  });
  const axis=v.timing?['0 s','Elapsed time',duration(v.timing.elapsedSeconds)]:['1','Fixes',v.count.toLocaleString()];
  const html=`<section class="visit-curve">
    <h4>Running mean</h4><div class="visit-caption">${label}</div>
    <div class="visit-graph">
      <div><span>${numberText(max,1)} m</span><span>0 m</span></div>
      <svg viewBox="0 0 360 86" preserveAspectRatio="none" role="img" aria-label="${label}. First fix ${meters(distances[0])}. Full visit ${meters(distances[last])}.">
        <path d="M6 8H354 M6 43H354 M6 78H354" stroke="#b3cbd4" stroke-dasharray="3 3"/>
        ${pts.map(p=>`<circle cx="${p.x}" cy="${p.y}" r="2.2" fill="#00695e"/>`).join('')}
        <path id="visit-cursor" stroke="#b05912" stroke-width="1.5"/>
        <circle id="visit-point" r="4.5" fill="#b05912" stroke="white" stroke-width="1.5"/>
      </svg>
      <div class="visit-axis">${axis.map(v=>`<span>${esc(v)}</span>`).join('')}</div>
    </div>
    <div class="visit-picker">
      <button type="button" id="visit-back" aria-label="Earlier mean">${icon('arrow',15)}</button>
      <input id="visit-sample" type="range" min="0" max="${last}" value="${last}" aria-label="Inspect successive running means" step="1">
      <button type="button" id="visit-next" aria-label="Later mean">${icon('arrow',15)}</button>
    </div>
    <output id="visit-reading" for="visit-sample"></output>
    <small>Each dot uses all fixes up to that point. ${v.reference?'Compare the offset with the scatter radius. A stable average can still miss the known point.':'This shows movement of the average. Add a known point to measure an offset.'}</small>
  </section>`;
  const bind=()=>{
    const range=$<HTMLInputElement>('visit-sample');
    const back=$<HTMLButtonElement>('visit-back'),next=$<HTMLButtonElement>('visit-next');
    const select=(i:number)=>{
      const row=rows[i],p=pts[i];
      range.value=String(i);back.disabled=i===0;next.disabled=i===last;
      $('visit-cursor').setAttribute('d',`M${p.x} 5V81`);
      $('visit-point').setAttribute('cx',String(p.x));$('visit-point').setAttribute('cy',String(p.y));
      const name=[row.elapsedSeconds==null?'':duration(row.elapsedSeconds),count(row.count,'fix','fixes')].filter(Boolean).join(' · ');
      $('visit-reading').innerHTML=`<span>${esc(name)}</span><b>${meters(distances[i])}</b>`;
      range.setAttribute('aria-valuetext',name+' · '+label+' '+meters(distances[i]));
    };
    range.oninput=()=>select(range.valueAsNumber);
    back.onclick=()=>select(range.valueAsNumber-1);
    next.onclick=()=>select(range.valueAsNumber+1);
    select(last);
  };
  return {html,bind};
}

function visitLabel(s:Session){
  return [s.target?'Target '+esc(s.target):'No target ID',s.timing?duration(s.timing.elapsedSeconds):'Duration unknown'].join(' · ');
}

function returnVisit(v:Visit){
  const b=v.repeat;
  if(!b)return '';
  return `<section class="visit-return"><h4>Return visit</h4>
    <b>${meters(b.distance)} between the two means</b>
    <p>${visitLabel(b)} · ${count(b.count,'fix','fixes')} · ${count(b.distinct,'distinct position')}<br>95% scatter radius ${meters(b.radius95)}${b.reference?' · Offset from known point '+meters(b.reference.distance):''}</p>
    ${b.distinct===1?'<p class="caution">Every return fix has the same coordinates. The phone may be repeating a position.</p>':''}
    ${b.timing?`<p>Longest recording gap · ${duration(b.timing.longestGapSeconds)}</p>`:''}
    ${b.gapSeconds===null?'<p class="caution">Missing timestamps. Check that these are separate visits in order.</p>':`<p>${duration(b.gapSeconds)} between the end of the first visit and the start of the second.</p>`}
    ${!v.target||!b.target?'<p class="caution">Missing target ID. Check that both visits used the same mark.</p>':''}
    <small>Shared errors can affect both visits.</small>
  </section>`;
}

function showResult(out:HTMLElement,v:Visit,synthetic:boolean){
  const plot=runningPlot(v),a=v.reference;
  out.innerHTML=`<div class="visit-head">
    <h3>${synthetic?'Synthetic example':'Stationary visit'}</h3>
    <span>${visitLabel(v)}</span></div>
    ${synthetic?'<p class="caution">Two simulated visits to 39.000000, −121.000000. Your inputs are unchanged.</p>':''}
    ${a?`<div class="visit-offset"><b>${meters(a.distance)} from the known point</b>
      <span>East ${meters(a.east)} · North ${meters(a.north)}</span></div>`:''}
    ${scatter(v)}
    ${v.distinct===1?'<p class="caution">Every fix has the same coordinates. The phone may be repeating a position.</p>':''}
    ${plot.html}
    ${returnVisit(v)}
    <details><summary>Scouting coordinates and times</summary><div>
      <p>Visit mean · ${v.latitude.toFixed(6)}, ${v.longitude.toFixed(6)}<br>WGS 84 latitude, longitude</p>
      ${[v,...(v.repeat?[v.repeat]:[])].map((s,i)=>`<p>${i?'Return visit':'First visit'} · ${s.timing?
        esc(s.timing.firstUtc.replace('+00:00','Z')+' to '+s.timing.lastUtc.replace('+00:00','Z')):'No time_utc column'}</p>`).join('')}
    </div></details>
    <p><b>Absolute accuracy unknown.</b> ${esc(v.warning)}</p>`;
  plot.bind();
  out.scrollIntoView({block:'start'});
}

export function phoneDialog(open:(title:string,html:string)=>void, api:Api){
  open('Phone scouting',`<section class="phone-scout">
    <p><b>A long average can settle on the wrong spot.</b> Check one stationary visit at a time. Phone readings stay out of the control file.</p>
    <details><summary>Get the phone logger</summary><div>
      <button id="phone-logger">${icon('export',16)}Save phone logger · HTML</button>
      <p>Transfer the file to your phone. Set it over a single marked point, allow location access and keep the screen awake. Save a CSV before closing. Return later under different satellite geometry.</p>
      <small>Some browsers block location in a local file. You can also use a logger that exports latitude and longitude. Device locations can combine GPS, Wi-Fi and other signals.</small>
    </div></details>
    <label class="field">Stationary fixes · WGS 84 decimal degrees<input type="file" id="visit-file" accept=".csv,.txt"></label>
    <label class="field">Or paste CSV<textarea rows="3" id="visit-csv" placeholder="latitude,longitude"></textarea></label>
    <small>Use UTF-8 CSV with latitude and longitude in time order. Include target and time_utc to check visit identity and duration.</small>
    <details id="phone-compare"><summary>Compare a return visit or known position</summary><div>
      <label class="field">Second visit to this target · optional CSV<input id="visit-repeat" type="file" accept=".csv,.txt"></label>
      <div class="grid"><label class="field">Known latitude<input id="ref-lat" type="number" min="-90" max="90" step="any"></label>
      <label class="field">Known longitude<input id="ref-lon" type="number" min="-180" max="180" step="any"></label></div>
      <small>Use an independently known WGS 84 position in decimal degrees. Check datum, epoch and mark identity. Leave both blank if unavailable.</small>
      <label id="visit-review" hidden><input id="visit-verify" type="checkbox"> I checked that the comparison inputs apply to this first visit.</label>
      <button type="button" id="visit-reset">Clear comparison</button>
    </div></details>
    <div class="row"><button class="primary" id="visit-run">Measure scatter</button><button id="visit-example">Synthetic example</button></div>
    <div id="visit-result" aria-live="polite"></div>
    <small>Use a tape to check local scale. For precise ground control and independent checks, use a suitable corrected receiver and field procedure or work with a qualified surveyor.</small>
  </section>`);
  const input=$<HTMLTextAreaElement>('visit-csv'), out=$('visit-result');
  const primary=$<HTMLInputElement>('visit-file'),repeat=$<HTMLInputElement>('visit-repeat');
  const lat=$<HTMLInputElement>('ref-lat'),lon=$<HTMLInputElement>('ref-lon');
  const review=$('visit-review'),verify=$<HTMLInputElement>('visit-verify'),compare=$<HTMLDetailsElement>('phone-compare');
  $('phone-logger').onclick=()=>download('OpenDronePlanner-phone-logger.html',logger,'text/html;charset=utf-8');
  let sequence=0,pending:File|undefined;
  function invalidate(){
    sequence++;out.replaceChildren();
    if(pending&&primary.files?.[0]===pending)primary.value='';
    pending=undefined;
  }
  function active(id:number){return id===sequence&&out.isConnected&&!!out.closest('dialog[open]');}
  function hasComparison(){return !!(repeat.files?.length||lat.value||lon.value||lat.validity.badInput||lon.validity.badInput);}
  function requireReview(){
    review.hidden=false;verify.checked=false;compare.open=true;
    out.textContent='First visit changed. Check the known point and return file above or clear the comparison.';
  }
  async function read(file:File){
    if(file.size>4_000_000)throw Error('Limit each visit to a 4 MB CSV file.');
    const bytes=await file.arrayBuffer();
    try{return new TextDecoder('utf-8',{fatal:true}).decode(bytes);}
    catch{throw Error('Unreadable text. Export the original file as UTF-8 CSV and try again.');}
  }
  async function run(example=false,file?:File){
    invalidate();
    const id=sequence;pending=file;
    out.textContent='Reading fixes…';
    try{
      const other=repeat.files?.[0];
      if(!example&&(!lat.validity.valid||!lon.validity.valid||Boolean(lat.value)!==Boolean(lon.value)))
        throw Error('Enter a valid latitude and longitude for the known point or leave both blank.');
      const reference=example?{latitude:39,longitude:-121}:lat.value?{latitude:lat.value,longitude:lon.value}:undefined;
      const csv=example?syntheticVisit(1,.000020):file?await read(file):input.value;
      if(!active(id))return;
      if(!csv.trim())throw Error('Choose a CSV file or paste the first visit.');
      // Check the new file by itself before replacing a pasted visit or using old comparison inputs.
      if(file&&hasComparison()&&(!review.hidden||(input.value&&csv.replace(/\r\n?/g,'\n')!==input.value))){
        await api<Visit>('phone',{csv});
        if(!active(id))return;
        pending=undefined;input.value=csv;requireReview();
        review.scrollIntoView({block:'nearest'});return;
      }
      if(!example&&!review.hidden&&!verify.checked){
        requireReview();review.scrollIntoView({block:'nearest'});return;
      }
      const second=example?syntheticVisit(2,.000021):other?await read(other):undefined;
      if(!active(id))return;
      const visit=await api<Visit>('phone',{csv,repeat:second,reference});
      if(!active(id))return;
      if(file){pending=undefined;input.value=csv;}
      if(!example){review.hidden=true;verify.checked=false;}
      showResult(out,visit,example);
    }catch(e){
      if(!active(id))return;
      if(file){pending=undefined;primary.value='';}
      out.textContent=e instanceof Error?e.message:String(e);
      out.scrollIntoView({block:'nearest'});
    }
  }
  input.oninput=()=>{primary.value='';invalidate();if(hasComparison())requireReview();};
  for(const el of [repeat,lat,lon])el.oninput=()=>{
    invalidate();verify.checked=false;
    if(!hasComparison())review.hidden=true;
  };
  verify.onchange=invalidate;
  $('visit-reset').onclick=()=>{
    repeat.value=lat.value=lon.value='';review.hidden=true;verify.checked=false;invalidate();
  };
  primary.onchange=()=>{const file=primary.files?.[0];if(file)void run(false,file);};
  $('visit-run').onclick=()=>void run();
  $('visit-example').onclick=()=>void run(true);
}
