import L from 'leaflet';
import {binary,esc,type Api} from './workspace';
import {icon} from './icons';
import './background_maps.css';

type Provider='local'|'street'|'satellite'|'topo';
export type MapSetting={provider:Provider;locked:boolean};
type SavedMap={id:string;product:string;name:string;client:string;capture:string;date:string;kind:'ortho'|'plan';epsg:number;sha256:string};
type Bounds=[number,number,number,number];
const choices:Record<Provider,string>={local:'Local maps',street:'Street map',satellite:'Satellite',topo:'USGS topo'};
let setting:MapSetting={provider:'local',locked:true};
const providers={
  street:()=>L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:22,maxNativeZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}),
  satellite:()=>L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:22,maxNativeZoom:19,attribution:'Imagery © Esri, Maxar, Earthstar Geographics, GIS User Community'}),
  topo:()=>L.tileLayer('https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}',{maxZoom:22,maxNativeZoom:16,attribution:'USGS The National Map'}),
};
export const localMaps=()=>setting.provider==='local';

export function captureBackground(map:L.Map){
 const provider=setting.provider;
 if(provider!=='local')providers[provider]().addTo(map);
 else{
   map.getContainer().classList.add('local-grid');
   map.attributionControl.addAttribution('Local maps · Photo positions only');
 }
}

function box([a,b,c,d]:Bounds){return L.latLngBounds([b,a],[d,c]);}

export function planningBackground(map:L.Map,api:Api,notify:(s:string,bad?:boolean)=>void){
 const pane='odp-local-map';
 map.createPane(pane).style.zIndex='250';
 const toggle=document.createElement('button');
 toggle.id='background-toggle';toggle.type='button';toggle.disabled=true;
 toggle.className='leaflet-control';
 toggle.setAttribute('aria-label','Map background and privacy');
 toggle.setAttribute('aria-haspopup','dialog');
 const tool=new L.Control({position:'topright'});
 tool.onAdd=()=>toggle;
 tool.addTo(map);
 L.DomEvent.disableClickPropagation(toggle);
 const dialog=document.createElement('dialog');
 dialog.id='background-dialog';dialog.setAttribute('aria-labelledby','background-title');
 document.body.append(dialog);
 let online:L.TileLayer|undefined,image:L.ImageOverlay|undefined,imageUrl='';
 let selection:{map:SavedMap;bounds:Bounds}|undefined,request:AbortController|undefined;
 let timer:ReturnType<typeof setTimeout>|undefined;
 let version=0,openCount=0;
 let opacity=1;
 const search=document.getElementById('search') as HTMLInputElement;
 function clearImage(){
   image?.remove(); image=undefined;
   if(imageUrl)URL.revokeObjectURL(imageUrl);
   imageUrl='';
 }
 function cancel(){
   version++;request?.abort();clearTimeout(timer);
   toggle.removeAttribute('aria-busy');
 }
 function updateToggle(){
   const label=selection?'Site map':localMaps()?'Local':'Map';
   toggle.innerHTML=icon('process',17)+'<span>'+label+'</span>';
   toggle.classList.toggle('using-local',localMaps());
   toggle.title=selection?selection.map.name+' · visual reference only':choices[setting.provider]+' · Change map background';
   toggle.disabled=false;
   map.getContainer().classList.toggle('local-grid',localMaps());
   search.placeholder=localMaps()?'Latitude, longitude':'Find a place or enter latitude, longitude';
   document.getElementById('search-results')?.replaceChildren();
   const terrain=document.getElementById('terrain-usgs') as HTMLButtonElement|null;
   if(terrain)terrain.disabled=localMaps();
 }
 function apply(next:MapSetting){
   cancel();clearImage();selection=undefined;
   online?.remove();online=undefined;
   setting=next;
   if(next.provider!=='local'){
     online=providers[next.provider]().addTo(map);
     online.on('tileerror',()=>{document.getElementById('profile-source')!.title='Some map tiles could not load. Planning geometry remains available.';});
   }
   map.attributionControl.removeAttribution('Site image · visual reference only');
   updateToggle();
 }
 async function draw(serial:number){
   if(!selection||!localMaps()||serial!==version)return;
   const [a,b,c,d]=selection.bounds,view=map.getBounds();
   const west=Math.max(a,view.getWest()),south=Math.max(b,view.getSouth());
   const east=Math.min(c,view.getEast()),north=Math.min(d,view.getNorth());
   if(west>=east||south>=north){clearImage();return;}
   const bounds:Bounds=[west,south,east,north];
   const size=map.project([south,east]).subtract(map.project([north,west]));
   const factor=Math.min(2,window.devicePixelRatio||1,2048/Math.max(1,size.x,size.y));
   const width=Math.max(1,Math.round(size.x*factor)),height=Math.max(1,Math.round(size.y*factor));
   const {id,product,sha256}=selection.map;
   const ctl=request=new AbortController();
   toggle.setAttribute('aria-busy','true');
   try{
     const data=await binary('maps/background',{id,product,sha256,bounds,width,height},ctl.signal);
     if(serial!==version)return;
     const url=URL.createObjectURL(data);
     try{
       const next=new Image();next.src=url;await next.decode();
       if(serial!==version)return;
       clearImage();
       image=L.imageOverlay(url,box(bounds),{pane,opacity,interactive:false,alt:'Saved local site map for visual planning'}).addTo(map);
       imageUrl=url;
     }finally{if(imageUrl!==url)URL.revokeObjectURL(url);}
   }catch(e){
     if(serial===version&&!ctl.signal.aborted){
       clearImage();
       notify(e instanceof Error?e.message:'The local map could not be drawn.',true);
     }
   }finally{if(serial===version)toggle.removeAttribute('aria-busy');}
 }
 function refresh(){
   cancel();const serial=version;
   if(selection)timer=setTimeout(()=>void draw(serial),120);
 }
 map.on('moveend resize',refresh);
 function fit(){
   if(selection){
     const full=map.getSize().x>700&&map.getSize().y>410;
     map.fitBounds(box(selection.bounds),{paddingTopLeft:full?[65,148]:[21,78],paddingBottomRight:full?[75,70]:[24,65],maxZoom:22,animate:false});
     refresh();
   }
 }
 const close=()=>dialog.close();
 async function open(){
   const seq=++openCount;
   const locked=setting.locked;
   dialog.innerHTML=`<div class="bg-heading"><h2 id="background-title">Map background</h2>
     <button id="bg-close" aria-label="Close map settings">${icon('close')}</button></div>
     <p>${locked?'Local maps are locked for this session.':'Your selection is saved on this computer for Plan and photo locations in Process.'}</p>
     <div class="bg-provider">${(Object.keys(choices) as Provider[]).map(k=>`<button data-provider="${k}" ${locked&&k!=='local'?'disabled':''}
        aria-pressed="${setting.provider===k}">${esc(choices[k])}</button>`).join('')}</div>
     <p class="bg-note">Local maps stop online basemaps, place search and USGS terrain requests. Enter coordinates or load a local elevation file. WebODM and Docker have separate network access.</p>
     <h3>Plan over a saved site</h3><p>Open an orthomosaic or drawing from Analyze. The location stays in Local maps. This session’s background is a visual reference only. Your mission and terrain stay unchanged.</p>
     ${selection?`<section class="bg-current"><b>${esc(selection.map.name)}</b>
        <label>Opacity<input type="range" id="bg-opacity" min="15" max="100" value="${Math.round(opacity*100)}"></label>
        <button id="bg-fit">Fit site</button><button id="bg-clear">Remove</button></section>`:''}
     <div id="bg-list"><p>Looking for saved maps…</p></div><div id="bg-message" role="status"></div>`;
   dialog.showModal();
   const message=dialog.querySelector<HTMLElement>('#bg-message')!;
   const on=(id:string,fn:()=>void)=>{const el=dialog.querySelector<HTMLButtonElement>('#'+id);if(el)el.onclick=fn;};
   on('bg-close',close);on('bg-fit',()=>{close();fit();});
   on('bg-clear',()=>{apply(setting);close();});
   const slider=dialog.querySelector<HTMLInputElement>('#bg-opacity');
   if(slider)slider.oninput=()=>{opacity=Number(slider.value)/100;image?.setOpacity(opacity);};
   let working=false;
   async function choose(provider:Provider,item?:SavedMap){
     if(working||seq!==openCount||!dialog.open)return;
     if(provider!=='local'&&localMaps()&&!window.confirm('Enable online maps? The provider will receive requests for the current view and future photo locations. Online place search and USGS terrain will also be available.'))return;
     working=true;message.textContent=item?'Verifying the saved image…':'Changing map…';
     try{
       if(provider!==setting.provider){
         const next=await api<MapSetting>('map-provider',{provider});
         apply(next);
       }else if(!item)apply(setting);
       if(item){
         const {id,product,sha256}=item;
         const info=await api<{bounds:Bounds}>('processing/maps/background-info',{id,product,sha256});
         if(!dialog.open||seq!==openCount||!localMaps())return;
         apply(setting);selection={map:item,bounds:info.bounds};opacity=1;
         map.attributionControl.addAttribution('Site image · visual reference only');
         updateToggle();close();fit();
         notify('Local site image loaded. Check alignment and current conditions before flying.');
       }else close();
     }catch(e){
       message.textContent=e instanceof Error?e.message:'Could not change the map background.';
       dialog.querySelectorAll<HTMLElement>('[data-provider]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.provider===setting.provider)));
     }finally{working=false;}
   }
   dialog.querySelectorAll<HTMLButtonElement>('[data-provider]').forEach(b=>b.onclick=()=>void choose(b.dataset.provider as Provider));
   try{
     const {items,hidden}=await api<{items:SavedMap[];hidden:number}>('processing/maps/backgrounds',{});
     if(seq!==openCount||!dialog.open)return;
     const list=dialog.querySelector<HTMLElement>('#bg-list')!;
     list.innerHTML=items.map((p,i)=>`<button data-site="${i}">${icon('map',21)}<span><b>${esc(p.name)}</b>
       <small>${esc([p.client,p.capture,p.date||'Date unknown',p.kind==='plan'?'Drawing':'Orthomosaic','EPSG:'+p.epsg].filter(Boolean).join(' · '))}</small></span>${icon('arrow',17)}</button>`).join('')||
       '<p>Import a projected orthomosaic or plan in Analyze. Practice maps and comparison copies are excluded.</p>';
     if(hidden)message.textContent=hidden+' capture catalogs could not be read.';
     list.querySelectorAll<HTMLButtonElement>('[data-site]').forEach(b=>b.onclick=()=>void choose('local',items[Number(b.dataset.site)]));
   }catch(e){message.textContent=e instanceof Error?e.message:String(e);}
 }
 toggle.onclick=()=>void open();
 return apply;
}
