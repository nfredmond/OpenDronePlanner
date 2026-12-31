/** No requests to a tile provider before the visitor explicitly enables a basemap. */
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { $ } from '../../web/src/workspace';
import { metricBoundary, type Pair } from './survey.ts';
import { ask, sheet, message } from './ui.ts';

const latlng=([x,y]:Pair):L.LatLngTuple=>[y,x];
export function drawOutline(boundary:Pair[],accept:(coords:Pair[])=>void){
  const dialog=sheet('Survey boundary',`<p>Enter WGS 84 coordinates or click on the map. Add corners in order around one area. The last corner connects to the first.</p>
    <form id="map-find">
      <label>Latitude<input type="number" min="-85" max="85" step="any" placeholder="39.00000" required id="draw-lat"></label>
      <label>Longitude<input type="number" min="-180" max="180" step="any" placeholder="-121.00000" required id="draw-lng"></label>
      <button type="submit" value="locate">Center here</button><button type="submit" value="add">Add corner</button>
    </form>
    <div class="map-choice"><button type="button" id="tiles">Load street map</button>
    <span id="map-note">Optional. OpenStreetMap receives your IP address and the viewed area.</span></div>
    <div id="draw-map" aria-label="Map for choosing corners"></div>
    <div class="row"><button id="undo-corner">Undo</button><button id="reset-corners">Clear</button>
    <button id="fit-corners">Fit</button><span id="map-count" role="status"></span></div>
    <p class="error" id="map-error" role="alert"></p>
    <div class="actions"><button id="cancel-drawing">Cancel</button>
    <button class="primary" id="accept-outline">Use boundary</button></div>`,'map-sheet');
  const map=L.map('draw-map',{zoomControl:true,doubleClickZoom:false,maxZoom:21,minZoom:2,worldCopyJump:false,
    maxBounds:[[-85,-180],[85,180]],maxBoundsViscosity:1}).setView([15,0],2);
  map.attributionControl.setPrefix(false);
  L.control.scale({imperial:false}).addTo(map);
  const group=L.layerGroup().addTo(map);
  let coords=structuredClone(boundary),history:Pair[][]=[];
  const error=(msg:string)=>$('map-error').textContent=msg;
  const field=(name:string)=>$<HTMLInputElement>('draw-'+name);
  function position([lng,lat]:Pair){
    field('lat').value=lat.toFixed(8);field('lng').value=lng.toFixed(8);
  }
  function fit(){
    if(coords.length>1)map.fitBounds(L.latLngBounds(coords.map(latlng)),{maxZoom:20,padding:[34,34],animate:false});
    else if(coords.length)map.setView(latlng(coords[0]),18);
  }
  function redraw(){
    group.clearLayers();error('');
    if(coords.length>=2) {
      const points=coords.map(latlng);
      const style={fillColor:'#37d9af',weight:2.5,fillOpacity:.22,color:'#005b51',interactive:false};
      (coords.length>2?L.polygon(points,style):L.polyline(points,style)).addTo(group);
    }
    coords.forEach((p,i)=>{
      const marker=L.marker(latlng(p),{
        draggable:true,title:`Move corner ${i+1}`,alt:`Corner ${i+1}`,
        icon:L.divIcon({className:'web-corner',html:String(i+1),iconSize:[24,24]}),
      }).addTo(group);
      marker.on('dragend',()=>{
        const {lat,lng}=marker.getLatLng();
        const next=[...coords];next[i]=[lng,lat];position(next[i]);change(next);
      });
    });
    $('map-count').textContent=coords.length+(coords.length===1?' corner':' corners')+' · 200 max';
    $<HTMLButtonElement>('undo-corner').disabled=!history.length;
    $<HTMLButtonElement>('reset-corners').disabled=$<HTMLButtonElement>('fit-corners').disabled=!coords.length;
    $<HTMLButtonElement>('accept-outline').disabled=coords.length<3;
    if(coords.length>=3)try{metricBoundary(coords);}catch(e){error(message(e));}
  }
  function change(next:Pair[]){
    history.push(coords);if(history.length>200)history.shift();
    coords=next;redraw();
  }
  function add(p:Pair){
    if(coords.length>=200){error('Use at most 200 corners.');return;}
    if(Math.abs(p[0])>180||Math.abs(p[1])>85){error('Choose a point within the map.');return;}
    position(p);change([...coords,p]);
  }
  $('map-find').onsubmit=e=>{
    e.preventDefault();
    const p:Pair=[field('lng').valueAsNumber,field('lat').valueAsNumber];
    if(e.submitter?.getAttribute('value')==='add'){add(p);fit();}
    else map.setView(latlng(p),18);
  };
  $('tiles').onclick=()=>{
    const tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
      maxZoom:21,maxNativeZoom:19,noWrap:true,referrerPolicy:'strict-origin-when-cross-origin',
      attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>'
    });
    tiles.on('tileerror',()=>{if(dialog.open)$('map-note').textContent='Some street tiles could not load. Check your connection or enter coordinates.';});
    tiles.addTo(map);
    $('tiles').hidden=true;$('map-note').textContent='Street map on. Zoom in to place corners. Drag a numbered corner to adjust it.';
  };
  map.on('click',({latlng})=>{if(map.getZoom()<13){error('Zoom in before placing a corner, or enter its coordinates above.');return;}add([latlng.lng,latlng.lat]);});
  $('undo-corner').onclick=()=>{if(history.length)coords=history.pop()!;redraw();};
  $('reset-corners').onclick=()=>change([]);
  $('fit-corners').onclick=fit;
  $('accept-outline').onclick=()=>{
    try{metricBoundary(coords);accept(coords);dialog.close();}catch(e){error(message(e));}
  };
  async function cancel(){
    if(!history.length||await ask('Discard these changes?','Your previous boundary will stay in the draft.','Discard changes',true))dialog.close();
  }
  $('cancel-drawing').onclick=()=>void cancel();
  dialog.querySelector<HTMLButtonElement>('.x')!.onclick=()=>void cancel();
  dialog.oncancel=e=>{e.preventDefault();void cancel();};
  const resize=new ResizeObserver(()=>map.invalidateSize({pan:false}));
  resize.observe($('draw-map'));
  dialog.addEventListener('close',()=>{resize.disconnect();map.remove();},{once:true});
  if(coords.length)position(coords[0]);redraw();fit();
}
