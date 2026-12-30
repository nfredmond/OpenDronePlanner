/** Compare two read-only models on one metric grid. Never edit the mission or capture. */
import { icon } from './icons';
import { $,count,download,esc,numberText as num,type Api,type XY } from './workspace';
import { camerasByDistance,CoverageMap,type Cell,type Layer,type Review } from './coverage_map';
import './coverage_review.css';

type Scene = {
  title:string;
  practice?:boolean;
  load:(n:number)=>Promise<Review>;
  locate?:(point:XY)=>void;
  inspect?:(name:string)=>void;
};

const pct=(n:number,total:number)=>{
  if(n===0||n===total)return n?'100%':'0%';
  const p=n/total*100;
  return p<.1?'<0.1%':p>99.9?'>99.9%':num(p,1)+'%';
};
function slider(id:string,label:string,value:number,unit:string,min:number,max:number){
  return `<label class="cv-slider">${label}<output for="${id}">${value}${unit}</output>
    <input id="${id}" type="range" min="${min}" max="${max}" value="${value}" data-unit="${unit}"></label>`;
}
const inputs=`<section class="cv-settings">
  <label>Camera<select id="cv-camera">
    <option value="mini12">DJI Mini 4 Pro · 12 MP</option>
    <option value="mini48">DJI Mini 4 Pro · 48 MP</option>
    <option value="m4e">DJI Matrice 4E · wide</option>
  </select></label>
  ${slider('cv-height','Height above ground',32,' m',15,100)}
  ${slider('cv-front','Front overlap',78,'%',50,90)}
  ${slider('cv-side','Side overlap',68,'%',45,90)}
  <fieldset class="cv-missed"><legend>Missed passes</legend>
    ${[0,1,2].map(n=>`<label><input name="cv-skip" type="radio" value="${n}" ${n===2?'checked':''}>
      <span>${n||'None'}</span></label>`).join('')}</fieldset>
  <label class="cv-extra"><input id="cv-cross" type="checkbox"> Add a perpendicular grid</label>
</section>`;
function practiceSettings(dialog:HTMLDialogElement){
  return {camera:$<HTMLSelectElement>('cv-camera').value,height:$<HTMLInputElement>('cv-height').valueAsNumber,
    side:$<HTMLInputElement>('cv-side').valueAsNumber,front:$<HTMLInputElement>('cv-front').valueAsNumber,
    missed:Number(dialog.querySelector<HTMLInputElement>('[name=cv-skip]:checked')!.value),
    crosshatch:$<HTMLInputElement>('cv-cross').checked};
}

export function flightPractice(api:Api){
  let image:string|undefined;
  return openCoverage({
    title:'Flight rehearsal',practice:true,
    async load(minimum){
      const settings=practiceSettings($<HTMLDialogElement>('coverage-dialog'));
      const data=await api<Review>('coverage/practice',{...settings,minimum,image:!image});
      if(data.practice?.image)image=data.practice.image;
      if(!image||!data.practice)throw Error('The practice illustration is unavailable.');
      data.practice.image=image;
      return data;
    }
  });
}

export function flightCoverage(api:Api,mission:unknown,locate:(point:XY)=>void){
  return openCoverage({title:'Planned coverage',locate,load:minimum=>api<Review>('coverage',{mission,minimum})});
}

export function photoCoverage(api:Api,request:object,outline:XY[]|undefined,
                              locate:(point:XY)=>void,inspect:(name:string)=>void){
  return openCoverage({title:'Photo coverage',locate,inspect,
    async load(minimum){
      const result=await api<{site:Review}>('processing/spacing',{...request,site:{minimum,outline}});
      return result.site;
    }
  });
}

function saveSpots(review:Review,layer:Layer,planned:boolean){
  // Private WGS 84 locations only. Do not include missions, file names or control IDs.
  const mode=planned?'plan':review.model;
  const features=layer.spots.map((s,i)=>{
    if(!s.location)throw Error('Missing inspection point.');
    return {type:'Feature',geometry:{type:'Point',coordinates:s.location},properties:{
      area_number:i+1,source:mode,boundary:review.outline||'plan',
      central_views:s.views,minimum_views:review.minimum,grid_spacing_m:review.grid.cellM,
      weak_samples:s.samples,zero_samples:s.empty,site_samples:review.grid.samples,
      camera_positions:layer.views.length,areas_total:layer.regions,areas_in_file:layer.spots.length,
      height_agl_m:mode==='photos'?review.agl:undefined,
      diagonal_degrees:mode==='photos'?review.diagonal:undefined,
      note:'Approximate location for private inspection. Inscribed circles cannot confirm visibility. Never use for navigation or control.'
    }};
  });
  download('coverage-'+mode+'-review.geojson',JSON.stringify({type:'FeatureCollection',features},null,2),'application/geo+json');
}

function modelNotes(r:Review){
  const yard=r.practice;
  const assumptions=r.terrain?'Planned heights use terrain at camera positions. Slopes between samples can change coverage.':
    'Planned heights assume level ground at the takeoff elevation.';
  return `<details class="cv-method"><summary>How to read this map</summary>
    <p>The map tests ${r.grid.samples.toLocaleString()} locations on a ${num(r.grid.cellM,3)} m grid inside the boundary.
    Holes and exclusions are outside the test. Thin features and small gaps can fall between samples.</p>
    <p>Each view uses a circle inside the downward camera frame, so the corners do not count.
    Centers within ${num(r.mergeM*100,0)} cm count once, using the largest circle. Nearby positions may still tell you very little about depth.</p>
    ${yard?'<p>This fictional yard uses a flat ground model. Pass spacing rounds down to fit the site. The example does not change your plan or produce a flight file.</p>':
        r.model==='plan'||r.baseline?`<p>${assumptions} Only listed downward photo waypoints count.
          ${count(r.omitted||0,'photo waypoint')} omitted for camera actions, angle or unresolved height.</p>`:''}
    ${r.model==='photos'?`<p>Recorded positions use a single assumed height of ${num(r.agl,1)} m and a ${num(r.diagonal,1)}° diagonal view.
      Only upright near-nadir photos in the selected camera group count. ${count(r.ineligible??0,'photo')} outside this model.
      To allow for tilt, the model subtracts pitch and roll deviations from the smaller half-angle.
      ${count(r.reduced??0,'circle')} reduced. ${count(r.tiltExcluded??0,'frame')} with no central circle.
      ${r.decoded} of ${r.current.views.length+r.current.repeated} eligible frames fully decoded.
      Camera GPS may be displaced. Inspect the originals.</p>`:''}
    <p>A view count is a screening aid. It cannot confirm sharpness, visibility, matching, safe clearance or map accuracy. Choose a minimum for your own review.</p>
  </details>`;
}

function openCoverage(scene:Scene){
  const dialog=document.createElement('dialog');
  dialog.id='coverage-dialog';
  dialog.className='cv';
  dialog.setAttribute('aria-labelledby','cv-title');
  dialog.innerHTML=`<header class="cv-header">
      ${icon('process',23)}<h2 id="cv-title">${scene.title}</h2>
      <span id="cv-source">${scene.practice?'Synthetic yard':'Local estimate'}</span>
      <button id="cv-close" aria-label="Close coverage review" autofocus>${icon('close',19)}</button>
    </header>
    <div class="cv-layout">
      <section class="cv-figure" aria-label="Coverage comparison">
        <div class="cv-toolbar">
          <div id="cv-modes" role="group" aria-label="Coverage layer"></div>
          <div class="cv-layers">
            <label><input id="cv-centers" type="checkbox" checked> Cameras</label>
            <label><input id="cv-shade" type="checkbox" checked> Shading</label>
          </div>
        </div>
        <div class="cv-stage">
          <div id="cv-map"></div>
          <div class="cv-north" aria-hidden="true">N<svg width="16" height="23" viewBox="0 0 16 23"><path fill="white" d="M8 0 0 22 8 17 16 22Z"/><path fill="#72d3c7" d="M8 0v17l8 5Z"/></svg></div>
          <span id="cv-hint"></span>
          <div id="cv-loading" role="status">Drawing the survey area…</div>
        </div>
        <div id="cv-legend"></div>
        <div class="cv-footer"><span id="cv-summary"></span><span id="cv-compare"></span></div>
      </section>
      <aside class="cv-pane">
        <form id="cv-form">
          <div class="cv-line"><h3>${scene.practice?'Try a flight':'Review settings'}</h3>
          ${scene.practice?'<button id="cv-reset" type="button">Reset</button>':''}</div>
          ${scene.practice?inputs:''}
          <label class="cv-min">Minimum views per location<select id="cv-minimum">
            ${Array.from({length:20},(_,i)=>`<option ${i===2?'selected':''}>${i+1}</option>`).join('')}
          </select></label>
        </form>
        <div id="cv-results">
          <div id="cv-guidance" role="status"></div>
          <div id="cv-sample" hidden></div>
          <div id="cv-sites"></div>
          <div id="cv-model"></div>
        </div>
      </aside>
    </div>`;
  document.body.append(dialog);
  const get=<T extends HTMLElement=HTMLElement>(id:string)=>dialog.querySelector<T>('#cv-'+id)!;
  let map:CoverageMap|undefined,data:Review|undefined;
  let background:HTMLImageElement|undefined,version=0,delay:ReturnType<typeof setTimeout>|undefined;
  let chosen:Cell|null=null,shownBefore=false,presenting=false;
  const active=()=>shownBefore?data!.baseline!:data!.current;
  const currentName=()=>data?.model==='practice'?'Simulated flight':data?.model==='photos'?'Photo GPS':'Photo waypoints';
  const beforeName=()=>data?.model==='practice'?'Full grid':'Linked plan';
  function leave(){
    version++;clearTimeout(delay);
    map?.destroy();map=undefined;
    if(dialog.open)dialog.close();
    dialog.remove();
  }
  dialog.onclose=()=>{if(dialog.isConnected)leave();};
  // Keep a dropped file out of the mission editor while a review is open.
  for(const name of ['dragenter','dragleave','dragover','drop']){
    dialog.addEventListener(name,e=>{e.stopPropagation();e.preventDefault();});
  }
  dialog.oncancel=e=>{e.preventDefault();leave();};
  get('close').onclick=leave;
  function sample(at:Cell|null){
    const panel=get('sample');
    panel.hidden=!at;chosen=at;
    if(!at||!data||!map)return;
    const layer=active();
    const sorted=camerasByDistance(data.grid,at,layer);
    const hits=sorted.filter(({view,dist})=>dist<=view[2]);
    const photo=data.model==='photos'&&!shownBefore;
    const named=hits.length?hits.slice(0,24):sorted.slice(0,4);
    panel.innerHTML=`<div class="cv-line"><strong>${map.description(at)}</strong>
      <button aria-label="Clear map selection" id="cv-clear">${icon('close',15)}</button></div>
      <p>${hits.length?(photo?'Open an original photo to check this location.':'Select a position to see its central footprint.'):
        named.length?'No central circle reaches this sample. The nearest positions are listed for context.':'No camera positions remain. Include another pass.'}</p>
      <div class="cv-links">${named.map(({view},i)=>`<button data-view="${i}">${photo?'':data!.practice?'Shot ':'Waypoint '}${esc(view[3])}</button>`).join('')}</div>
      ${hits.length>named.length?'<small>Showing the 24 nearest centers.</small>':''}`;
    get('clear').onclick=()=>map?.choose(null);
    panel.querySelectorAll<HTMLButtonElement>('[data-view]').forEach((button,i)=>{
      const view=named[i].view;
      button.onfocus=button.onpointerenter=()=>map?.highlight(view);
      button.onpointerleave=button.onblur=()=>map?.highlight();
      button.onclick=()=>{
        if(photo&&scene.inspect){leave();scene.inspect(String(view[3]));}
        else map?.highlight(view);
      };
    });
    if(!presenting)panel.scrollIntoView({block:'nearest'});
  }
  function present(){
    if(!data||!map)return;
    const d=data,layer=active(),min=d.minimum,n=d.grid.samples,yard=d.practice;
    map.before=shownBefore;
    presenting=true;
    map.choose(chosen);
    presenting=false;
    get('hint').textContent='';
    get('modes').innerHTML=d.baseline?
      `<button id="cv-before" aria-pressed="${shownBefore}">${beforeName()}</button>
       <button id="cv-current" aria-pressed="${!shownBefore}">${currentName()}</button>`:
      `<b>${currentName()}</b>`;
    if(d.baseline){
      get('before').onclick=()=>{shownBefore=true;present();get('before').focus({preventScroll:true});};
      get('current').onclick=()=>{shownBefore=false;present();get('current').focus({preventScroll:true});};
    }
    get('legend').innerHTML=`<span><i></i>0 views</span>
      ${min>1?`<span><i class="cv-low"></i>${min===2?'1':'1–'+(min-1)}</span>`:''}
      <span><i class="cv-mid"></i>${min===1?'1':min+'–'+(2*min-1)}</span>
      <span><i class="cv-high"></i>${2*min}+</span>
      <small>${count(layer.views.length,'position')}${layer.repeated?' · '+layer.repeated+' repeats merged':''}</small>`;
    get('summary').innerHTML=`<strong>${esc(pct(layer.below,n))}</strong> below ${count(min,'view')}
      <small>${esc(pct(layer.empty,n))} with no central view</small>`;
    get('compare').innerHTML=d.baseline?
      `<b>${beforeName()} · ${esc(pct(d.baseline.below,n))} below</b>
       <small>${currentName()} · ${esc(pct(d.current.below,n))} below</small>`:
      `<b>${num(d.grid.cellM,2)} m sample spacing</b><small>${n.toLocaleString()} locations</small>`;
    get('guidance').innerHTML=yard?
      `<b>${num(yard.gsd)} cm/px</b> · ${num(yard.width,1)} × ${num(yard.depth,1)} m frame
       <p>The shortest step is ${num(yard.shortestStepM,2)} m. At ${num(yard.interval,1)} s between shots, that works out to ${num(yard.speedLimit,2)} m/s on level ground.</p>
       <p>${yard.skipped===0?'All passes are included. Try skipping two through the middle.':
         `${count(yard.skipped,'central pass','central passes')} missing from the simulation. ${shownBefore?'Switch to Simulated flight to see the effect.':layer.below?'Compare with the full grid. Try more overlap or a perpendicular grid.':'The remaining views meet the minimum here. Check obstacles and image quality separately.'}`}</p>`:
      `<p>${d.model==='photos'?`${d.outline==='linked'?'Linked flight boundary':'Temporary review area'} · ${num(d.agl,1)} m assumed height · ${num(d.diagonal,1)}° view. `:
        'Uses the current photo waypoints and camera geometry. Regenerate your route after changing overlap. '}
        ${d.omitted?count(d.omitted,'planned shot')+' omitted. ':''}Inspect actual images for visibility.</p>
        ${d.model==='photos'&&d.reduced?`<p>Camera tilt reduced ${count(d.reduced,'central circle')}.</p>`:''}
        ${d.model==='photos'&&d.outline==='linked'&&!d.baseline?'<p>The linked plan has no eligible downward photo positions to compare.</p>':''}
        ${d.baseline?`<p>Compared with the linked plan, ${count(d.lost!,'location')} fell below the minimum and ${count(d.gained!,'location')} reached it. The two models can use different heights and lenses.</p>`:''}`;
    get('sites').innerHTML=`<h3>${layer.regions?count(layer.regions,'area')+' to inspect':'No samples below the minimum'}</h3>
      <p>${layer.regions?`Largest connected groups first. Each pin marks a sample with the fewest views in that group.${layer.regions>layer.spots.length?' Showing the largest '+layer.spots.length+'.':''}`:
      'This is a model of camera positions. It cannot confirm usable photographs or matching features.'}</p>
      <div class="cv-places">${layer.spots.map((spot,i)=>`<div><button data-spot="${i}">
      <span>${i+1}</span><b>${count(spot.samples,'sample')}</b><small>${count(spot.views,'view')} at pin</small></button>
      ${scene.locate&&spot.location?`<button data-locate="${i}" aria-label="Find area ${i+1} on the map">${icon('pin',14)} Locate</button>`:''}</div>`).join('')}</div>
      ${!yard&&layer.spots.length?`<button id="cv-geojson">${icon('export',15)} Save inspection points</button>
        <small>Private GeoJSON with ${count(layer.spots.length,'approximate location')}. Keep these points out of flight and control files.</small>`:''}`;
    get('sites').querySelectorAll<HTMLButtonElement>('[data-spot]').forEach((btn,i)=>{
      btn.onclick=()=>map?.choose(layer.spots[i],true);
    });
    get('sites').querySelectorAll<HTMLButtonElement>('[data-locate]').forEach((btn,i)=>{
      btn.onclick=()=>{leave();scene.locate!(layer.spots[i].location!);};
    });
    const save=get('geojson');
    if(save)save.onclick=()=>saveSpots(d,layer,shownBefore);
    const expanded=get('model').querySelector('details')?.open;
    get('model').innerHTML=modelNotes(d);
    if(expanded)get('model').querySelector('details')!.open=true;
    toggle();
  }
  function queue(now=false){
    const id=++version;
    clearTimeout(delay);
    const minimum=Number(get<HTMLSelectElement>('minimum').value);
    dialog.setAttribute('aria-busy','true');
    for(const name of ['modes','map','results'])get(name).inert=true;
    for(const name of ['modes','legend','summary','compare','results'])get(name).style.visibility='hidden';
    get('loading').textContent='Checking modeled coverage…';
    get('loading').hidden=false;
    get('hint').textContent='';
    const refresh=async()=>{
      try{
        const next=await scene.load(minimum);
        if(id!==version||!dialog.open)return;
        if(next.practice?.image&&!background){
          const img=new Image();
          img.src='data:image/jpeg;base64,'+next.practice.image;
          await img.decode();
          if(id!==version||!dialog.open)return;
          background=img;
        }
        data=next;
        shownBefore=false;chosen=null;
        if(map)map.update(next);
        else map=new CoverageMap(get('map'),next,background,sample,text=>get('hint').textContent=text);
        present();
        get('loading').hidden=true;
        for(const name of ['modes','map','results'])get(name).inert=false;
        for(const name of ['modes','legend','summary','compare','results'])get(name).style.visibility='';
        dialog.setAttribute('aria-busy','false');
      }catch(e){
        if(id!==version||!dialog.open)return;
        map?.destroy();map=undefined;data=undefined;
        get('map').replaceChildren();
        for(const name of ['modes','legend','summary','compare','sites','model','guidance','sample'])get(name).replaceChildren();
        get('loading').textContent=e instanceof Error?e.message:'Coverage is unavailable.';
        dialog.setAttribute('aria-busy','false');
      }
    };
    if(now)void refresh();else delay=setTimeout(()=>void refresh(),110);
  }
  const form=get<HTMLFormElement>('form');
  form.onsubmit=e=>e.preventDefault();
  function change(){
    for(const el of form.querySelectorAll<HTMLInputElement>('input[type=range]')){
      el.parentElement!.querySelector('output')!.textContent=el.value+el.dataset.unit;
    }
    queue();
  }
  form.oninput=change;
  if(scene.practice)get('reset').onclick=()=>{
    form.reset();
    get<HTMLInputElement>('centers').checked=get<HTMLInputElement>('shade').checked=true;
    map?.fit();
    change();
  };
  function toggle(){
    if(!map)return;
    map.shading=get<HTMLInputElement>('shade').checked;
    map.centers=get<HTMLInputElement>('centers').checked;
    get('legend').classList.toggle('cv-no-shading',!map.shading);
    map.paint();
  }
  get('centers').onchange=get('shade').onchange=toggle;
  dialog.showModal();
  queue(true);
  return leave;
}
