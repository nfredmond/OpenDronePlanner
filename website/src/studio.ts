import './studio.css';
import { icon } from '../../web/src/icons';
import { $, esc, numberText } from '../../web/src/workspace';
import { cameras } from './rehearsal.ts';
import { blank, checkPlan, estimate, limits, readOutline, type Pair, type Plan, type Setting } from './survey.ts';
import { diagram } from './diagram.ts';
import { exportDialog, libraryDialog, readFile, saveDialog, type Editor } from './drafts.ts';
import { ask, message, notice } from './ui.ts';
import { username, type Origin, type Store } from './library.ts';

// A legitimate small distance or GSD should never be presented as zero.
const num=(value:number,places:number)=>value>0&&value<10**-places?
  value.toLocaleString(undefined,{maximumSignificantDigits:2}):numberText(value,places);

const labels:Record<Setting,[string,string]>={
  width:['Width','m'],depth:['Depth','m'],height:['Above ground','m'],
  front:['Front overlap','%'],side:['Side overlap','%'],speed:['Ground speed','m/s'],
  interval:['Photo interval','s'],angle:['Grid angle','°'],shutter:['Shutter · 1 /','s'],
  target:['Target width','cm'],sensorWidth:['Sensor width','mm'],sensorHeight:['Sensor height','mm'],
  focalLength:['Focal length','mm'],imageWidth:['Image width','px']
};
function control(key:Setting){
  const [label,unit]=labels[key],[min,max]=limits[key];
  return `<label>${label}<span class="numeric"><input type="number" data-field="${key}" id="p-${key}" required
    step="${key==='imageWidth'?1:'any'}" min="${min}" max="${max}" aria-label="${label} (${unit})"><span>${unit}</span></span></label>`;
}
const row=(a:Setting,b:Setting)=>`<div class="paired">${control(a)}${control(b)}</div>`;
const template=`
  <h1 class="screen-reader">Survey planner</h1>
  <div class="survey-head">
    <div class="project-title"><div>
      <input id="project-name" maxlength="80" aria-label="Draft name" autocomplete="off" required>
      ${icon('edit',16)}</div><small id="save-state"></small>
    </div>
    <div class="survey-actions">
      <button id="new-plan">${icon('plus')}New</button>
      <button id="saved">${icon('open')}Saved drafts</button>
      <button id="export-plan">${icon('export')}Export</button>
      <button id="save-plan" class="primary">${icon('send')}Save</button>
    </div>
  </div>
  <div id="quick-look"><button id="jump-results">See results ↓</button><span id="snapshot"></span></div>
  <div class="survey-work">
    <form class="setup" id="settings">
      <section>
        <h2>Survey area</h2>
        <div id="dimensions">${row('width','depth')}</div>
        <div id="has-outline" hidden><b id="corners"></b><button id="remove-boundary" type="button" class="inline">Use dimensions</button></div>
        <div class="boundary-actions"><button type="button" id="draw">${icon('polygon')}<span>Draw on map</span></button>
        <button type="button" id="import-boundary">${icon('open')} Import outline</button></div>
        <input type="file" hidden id="geo-input" accept=".json,.geojson,application/geo+json">
        <p>Start with dimensions or use one WGS 84 GeoJSON polygon. A map is optional.</p>
      </section>
      <section>
        <h2>Camera and flight</h2>
        <label>Camera<select id="camera">
          ${Object.entries(cameras).map(([key,c])=>`<option value="${key}">${esc(c.name)}</option>`).join('')}
          <option value="custom">Custom camera</option>
        </select></label>
        <div id="custom-lens" hidden>${row('sensorWidth','sensorHeight')}${row('focalLength','imageWidth')}
        <p>Use the actual focal length and active sensor size for the chosen photo mode.</p></div>
        ${row('height','speed')}${row('front','side')}${row('interval','angle')}
        <p>Angle is counterclockwise from east, from 0° to 180°.</p>
        <label class="cross"><input id="crosshatch" type="checkbox">Add a perpendicular grid</label>
        <details id="target-fields"><summary>Shutter and ground targets</summary>${row('shutter','target')}</details>
      </section>
      <p class="setup-note">Planning estimates only. Confirm the actual camera mode, terrain, obstacles, flight limits and site permissions before flying.</p>
    </form>
    <section class="drawing" aria-label="Survey estimates" tabindex="-1">
      <button id="jump-settings">↑ Edit survey</button>
      <div id="bad-plan" class="notice" role="alert" hidden></div>
      <div id="report">
        <div id="figures"></div>
        <div class="paper">
          <div class="drawing-heading"><h2>Photo positions</h2><span id="diagram-note"></span></div>
          <div id="sketch"></div>
          <div class="frame-switch">
            <label for="frame-slider">Inspect frame</label>
            <input id="frame-slider" type="range" min="1" step="1">
            <output id="frame-id" for="frame-slider"></output>
          </div>
          <div class="frame-note"><label><input type="checkbox" id="fit-frame" checked>Show frame</label>
          <p>Choose a waypoint or move the slider. Gold shows the frame. Its circle fits at any yaw. Lines show passes only.</p></div>
        </div>
        <div class="flight-check" id="checks"></div>
        <div id="facts"></div>
      </div>
      <details class="method"><summary>Assumptions and limits</summary>
        <p>The model uses a downward camera over level ground, with image width across the pass. Camera presets approximate the listed field of view. Digital cropping, lens correction, blur, changing elevation and obstructions can alter what you capture.</p>
        <p>Each pass starts and ends with a modeled waypoint exposure. Steps contract to fit a whole number of intervals. A continuously moving camera can meet the overlap target without triggering at those exact dots. Desktop defaults to stopping at each photo waypoint.</p>
        <p>Time and length include straight passes only. The diagram omits connections, turns, hovering, takeoff and return. Connecting points count toward the desktop limit of 10,000 waypoints. Concave sites may need to be split. Regenerate the route on desktop for the final count.</p>
        <p>Map coordinates use a local azimuthal equidistant projection on WGS 84, centered on the first corner. The browser accepts a single outline without holes. Keep each corner within 5 km of the first. Use the desktop app for more complex areas, terrain checks and route generation.</p>
        <p>Small ground pixels describe detail. Surveyed checkpoints are needed to assess position. See <a href="/guide.html" target="_blank" rel="noopener">Field guide</a>.</p>
      </details>
      <div class="practice-link"><button data-action="practice">${icon('play')} Flight rehearsal</button>Try missing passes on a separate synthetic site.</div>
    </section>
  </div><section id="print-sheet"></section>`;

let source:Origin|null=null,boundary:Pair[]=[],dirty=false,loaded=false;
const input=(id:string)=>$<HTMLInputElement>(id);
const parameters=Object.keys(limits) as Setting[];
function restoreHiddenValues(){
  const fallback=blank();
  const inactive:Setting[]=boundary.length?['width','depth']:[];
  if(input('camera').value!=='custom')inactive.push('sensorWidth','sensorHeight','focalLength','imageWidth');
  for(const k of inactive){
    const field=input('p-'+k);
    if(!field.validity.valid)field.value=String(fallback[k]);
  }
}
function read(){
  const v=blank();
  v.name=input('project-name').value;
  v.camera=input('camera').value as Plan['camera'];
  v.crosshatch=input('crosshatch').checked;
  v.boundary=boundary;
  for(const key of parameters){
    v[key]=input('p-'+key).valueAsNumber;
    const [lo,hi]=limits[key];
    if(!Number.isFinite(v[key])||v[key]<lo||v[key]>hi)throw Error(`${labels[key][0]} needs a value from ${lo} to ${hi} ${labels[key][1]}.`);
  }
  return checkPlan(v);
}
function state(){
  const from=source?.store==='account'?'Account draft':source?'Saved on this device':'New draft';
  $('save-state').textContent=from+(dirty?' · Unsaved changes':source?' · Saved':' · Browser planner');
}
function update(changed=true){
  if(changed)dirty=true;
  state();
  $('dimensions').hidden=!!boundary.length;$('has-outline').hidden=!boundary.length;
  $('corners').textContent=boundary.length+' corners';
  $('draw').querySelector('span')!.textContent=boundary.length?'Edit outline':'Draw on map';
  $('custom-lens').hidden=input('camera').value!=='custom';
  restoreHiddenValues();
  try{
    const p=read(), m=estimate(p);
    $('snapshot').textContent=`${m.shots.toLocaleString()} shots · ${num(m.gsd,2)} cm/px`;
    $('bad-plan').hidden=true;$('report').hidden=false;
    const area=m.area>=10000?num(m.area/10000,2)+' ha':num(m.area,0)+' m²';
    $('figures').innerHTML=[
      ['Site area',area],['Ground sample',num(m.gsd,2)+' cm/px'],
      ['Waypoint photos',m.shots.toLocaleString()],['Pass length',m.length>=1000?num(m.length/1000,2)+' km':num(m.length,0)+' m']
    ].map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('');
    diagram(p,m);
    const fast=!m.timedOverlapMet;
    const floor=m.interval>p.interval?`The preset uses at least ${num(m.interval,1)} s between shots. `:'';
    const limit=m.limit<.01?'less than 0.01':num(Math.floor(m.limit*100)/100,2);
    const nearLimit=m.nearLimit;
    $('checks').classList.toggle('attention',fast||!!floor||p.height>120||m.blur>1||nearLimit);
    $('checks').innerHTML=`<div>${icon('checks',22)}<strong>${fast?'Check the trigger interval':'Timed spacing estimate'}</strong></div>
      <p>${floor}At ${num(p.speed,2)} m/s the camera travels <b>${num(m.step,2)} m</b> in ${num(m.interval,2)} s.
      For ${num(p.front,1)}% front overlap, allow up to <b>${num(m.maxStep,2)} m</b> between timed shots. ${fast?`Slow down or change camera mode. The overlap limit is ${limit} m/s before any margin.`:'The estimated spacing meets that target. Confirm with saved photos.'}</p>
      <p>Desktop starts with stop-and-shoot waypoints. The shortest step is ${num(m.minStep,2)} m. Timed photos can fall between the dots.</p>
      ${nearLimit?'<p><b>Check the route on desktop.</b> Connecting turns can put this site over the 10,000 waypoint limit. You may need to split the area.</p>':''}
      ${p.height>120?'<p><b>Height exceeds 120 m.</b> Check actual restrictions and terrain. The desktop planner starts with a 120 m takeoff-relative ceiling.</p>':''}
      ${m.blur>1?'<p>Estimated motion exceeds one pixel during the exposure. Check your speed, shutter and image sharpness.</p>':''}`;
    const metrics=[
      ['Image footprint',num(m.width,1)+' × '+num(m.depth,1)+' m'],
      ['Pass spacing',m.gaps.map(v=>num(v,1)).join(' / ')+' m'],
      ['Maximum photo spacing',num(m.maxStep,2)+' m'],
      ['Passes',String(m.legs.length)],
      ['Time on passes only',num(m.seconds/60,1)+' min'],
      ['Motion in exposure',num(m.blur,2)+' px'],
      [num(p.target,1)+' cm target',num(m.targetPx,1)+' px'],
      ['Modeled interval',num(m.interval,2)+' s']
    ];
    $('facts').innerHTML=metrics.map(([k,v])=>`<div><span>${k}</span><b>${v}</b></div>`).join('');
  }catch(e){
    $('snapshot').textContent='Check settings';
    $('report').hidden=true;$('bad-plan').hidden=false;$('bad-plan').textContent=message(e);
    $('sketch').replaceChildren();$('diagram-note').textContent='';
  }
}
function load(p:Plan,origin:Origin|null,changed=false){
  source=origin;boundary=structuredClone(p.boundary);dirty=changed;
  input('project-name').value=p.name;
  input('camera').value=p.camera;
  input('crosshatch').checked=p.crosshatch;
  for(const k of parameters)input('p-'+k).value=String(p[k]);
  update(false);
}
const editor:Editor={
  read, origin:()=>source,
  saved:(p,origin)=>{source=origin;input('project-name').value=p.name;dirty=false;state();},
  deleted:old=>{if(source?.id===old.id&&old.store===source.store){source=null;dirty=true;state();}},
  replace:async(p,origin)=>{
    if(dirty&&!await ask('Replace the open sketch?','Unsaved changes in this tab will be lost.','Replace sketch',true))return false;
    load(p,origin,!origin);window.scrollTo(0,0);return true;
  }
};
function printSheet(){
  const p=read();
  if($('report').hidden){notice('Fix the highlighted fields before printing.',true);return;}
  const page=$('print-sheet');
  const camera=cameras[p.camera]?.name??`Custom · ${p.sensorWidth} × ${p.sensorHeight} mm, ${p.focalLength} mm, ${p.imageWidth} px`;
  page.innerHTML=`<p>OpenDronePlanner · Planning sketch · ${esc(new Date().toLocaleDateString())}</p><h1>${esc(p.name)}</h1>
    <p>${esc(camera)} · ${p.height} m above level ground · ${p.speed} m/s · 1/${p.shutter} s</p>
    <p>${p.front}% front · ${p.side}% side · ${p.angle}° counterclockwise from east · ${p.crosshatch?'Perpendicular grids':'Single grid'}</p>
    <p>${esc($('diagram-note').textContent)}</p>
    <div class="print-data">${$('figures').innerHTML}</div><div class="print-plot">${$('sketch').innerHTML}</div>
    <div class="print-metrics">${$('facts').innerHTML}</div><section>${$('checks').innerHTML}</section>
    <p>Gold marks one photo position. Length and time exclude turns, connections, photo stops, takeoff and return. Confirm terrain, site permissions, aircraft settings and obstacles independently. The sketch does not establish safe flight or map accuracy.</p>`;
  window.print();
  page.replaceChildren();
}
export function openLibrary(where?:Store){libraryDialog(editor,where);}
export function mount(){
  if(loaded)return;
  const node=$('studio');
  node.innerHTML=template;
  $('settings').onsubmit=e=>e.preventDefault();
  $('settings').oninput=e=>{
    const field=e.target as HTMLInputElement;
    if(field.id==='camera'&&field.value!=='custom')input('p-interval').value=String(cameras[field.value].interval);
    if(field.id!=='geo-input')update();
  };
  $('project-name').oninput=()=>update();
  $('fit-frame').onchange=()=>{input('frame-slider').dataset.keep=input('frame-slider').value;update(false);};
  $('jump-results').onclick=()=>{
    const results=node.querySelector<HTMLElement>('.drawing')!;
    results.focus({preventScroll:true});results.scrollIntoView();
  };
  $('jump-settings').onclick=()=>{window.scrollTo(0,0);$('new-plan').focus({preventScroll:true});};
  $('new-plan').onclick=async()=>{
    if(dirty&&!await ask('Start a new sketch?','Save a copy first if you need the changes in this tab.','Start new',true))return;
    load(blank(),null);
    input('project-name').select();
  };
  $('saved').onclick=()=>openLibrary();
  $('save-plan').onclick=()=>saveDialog(editor);
  $('export-plan').onclick=()=>exportDialog(editor,printSheet);
  $('draw').onclick=async()=>{
    try{(await import('./outline')).drawOutline(boundary,next=>{boundary=next;update();});}
    catch(e){notice(message(e),true);}
  };
  $('remove-boundary').onclick=async()=>{
    if(await ask('Remove this outline?','The sketch will use rectangular dimensions. Save a copy first if you need the outline.','Use dimensions',true)){
      boundary=[];update();
    }
  };
  const file=input('geo-input');
  $('import-boundary').onclick=()=>file.click();
  file.onchange=async()=>{
    const selected=file.files?.[0];file.value='';
    if(!selected)return;
    try{
      const next=readOutline(JSON.parse(await readFile(selected)));
      if(boundary.length&&!await ask('Replace this outline?',`Use the new polygon with ${next.length} corners? Your settings will stay the same.`,'Use outline'))return;
      boundary=next;update();notice('Loaded a boundary with '+next.length+' corners. Check its location before use.');
    }catch(e){notice(e instanceof SyntaxError?'Choose a valid GeoJSON file.':message(e),true);}
  };
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
  window.addEventListener('odp-discard',e=>{
    if(source?.store==='account'&&dirty&&!confirm('Signing out clears your open account draft. Discard the unsaved changes?'))e.preventDefault();
  });
  window.addEventListener('odp-account',event=>{
    if(username()||source?.store!=='account')return;
    // An expired login must not discard an edit or make a later account the
    // automatic destination. Explicit sign-out has a separate discard prompt.
    if((event as CustomEvent).detail?.expired){source=null;dirty=true;state();}
    else load(blank(),null);
  });
  load(blank(),null);
  loaded=true;
}
