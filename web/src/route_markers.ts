import L from 'leaflet';

type Waypoint={lat:number;lon:number;alt:number;action:string};
type Edit={
 enabled:boolean;
 coverage:boolean;
 selected:Set<number>;
 height:(meters:number)=>string;
 select:(index:number,event:MouseEvent)=>void;
 beforeMove:()=>void;
 move:(index:number,coord:L.LatLng)=>void;
};

/** Reserve space in screen pixels. Never simplify the flight geometry or drop a waypoint. */
function layout(map:L.Map,points:Waypoint[],edit:Edit){
 const {x:w,y:h}=map.getSize();
 const visible=new Map<number,L.Point>();
 const crowded=new Set<number>();
 const grid=new Map<number,number[]>();
 const cell=38,stride=Math.ceil(w/cell)+12;
 for(let i=0;i<points.length;i++){
   const p=points[i];
   const xy=map.latLngToContainerPoint([p.lat,p.lon]);
   if(xy.x< -42||xy.y< -42||xy.x>w+42||xy.y>h+42)continue;
   visible.set(i,xy);
   const bucket=Math.floor(xy.y/cell)*stride+Math.floor(xy.x/cell);
   for(let v=-1;v<=1;v++)for(let u=-1;u<=1;u++){
     const nearby=grid.get(bucket+v*stride+u);
     if(!nearby)continue;
     for(const j of nearby){
       if(visible.get(j)!.distanceTo(xy)<cell){crowded.add(i);crowded.add(j);}
     }
   }
   // All points in the same small cell are near one of its four corners.
   // Bound work for stacks of repeated exposures at a single location.
   const bin=grid.get(bucket)||[];
   if(bin.length<16)bin.push(i);
   else crowded.add(i);
   grid.set(bucket,bin);
 }
 const pins=new Set<number>();
 const keyPoints:L.Point[]=[];
 const reserve=(i:number)=>{
   const xy=visible.get(i);
   if(!xy||keyPoints.some(p=>p.distanceTo(xy)<cell))return;
   pins.add(i);keyPoints.push(xy);
 };
 if(edit.selected.size<=16)for(const i of edit.selected)reserve(i);
 reserve(0);reserve(points.length-1);
 if(!edit.coverage)for(const i of visible.keys()){
   if(!crowded.has(i)&&pins.size<650)pins.add(i);
 }
 return {visible,pins};
}

export function drawWaypoints(map:L.Map,layer:L.LayerGroup,points:Waypoint[],edit:Edit){
 layer.clearLayers();
 if(!points.length||!map.getContainer().clientWidth)return;
 const {visible,pins}=layout(map,points,edit);
 for(const i of visible.keys()){
   const p=points[i],active=edit.selected.has(i),numbered=pins.has(i);
   const first=i===0,last=i===points.length-1;
   const label=`${first?'Start · ':last?'Finish · ':''}Waypoint ${i+1} · ${edit.height(p.alt)}${p.action==='takePhoto'?' · Photo':''}`;
   const size=numbered?(i>=999?32:27):active?12:9;
   const position:L.LatLngTuple=[p.lat,p.lon];
   // Small sets remain directly draggable. On a very large overview, click a dot
   // to promote it to an editable marker or zoom in for individual points.
   const marker=numbered||visible.size<=750?L.marker(position,{
     draggable:edit.enabled,interactive:edit.enabled,keyboard:edit.enabled&&numbered,
     autoPanOnFocus:false,zIndexOffset:active?900:numbered?300:0,
     icon:L.divIcon({className:`number-pin wp-pin${active?' selected':''}${numbered?'':' compact'}${first?' start':last?' finish':''}`,
                    html:numbered?String(i+1):'',iconSize:[size,size]})
   }):L.circleMarker(position,{interactive:edit.enabled,radius:active?4:3,weight:1,
        color:active?'#112f40':'white',fillOpacity:1,fillColor:active?'#f5bb52':'#00776b'});
   if(edit.enabled){
     marker.bindTooltip(label,{direction:'top',offset:[0,-size/2]});
     marker.on('click',e=>{
       const event=(e as L.LeafletMouseEvent).originalEvent;
       L.DomEvent.stopPropagation(event);
       edit.select(i,event);
     });
     marker.on('dragstart',edit.beforeMove).on('dragend',e=>edit.move(i,(e.target as L.Marker).getLatLng()));
   }
   marker.addTo(layer);
   if(marker instanceof L.Marker)marker.getElement()?.setAttribute('aria-label',label);
 }
}
