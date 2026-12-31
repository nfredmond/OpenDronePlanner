/** Survey sketches contain a boundary and settings, never an aircraft route or home point. */
import { cameras } from './rehearsal.ts';
import { inverse } from './visits.ts';

export type Pair = [number, number];
export const limits = {
  height:[5,500],front:[10,95],side:[10,95],speed:[0.1,20],interval:[0.5,60],
  shutter:[1,64000],target:[1,1000],angle:[0,180],width:[5,5000],depth:[5,5000],
  sensorWidth:[1,60],sensorHeight:[1,60],focalLength:[1,200],imageWidth:[100,30000],
} as const;
export type Setting = keyof typeof limits;
export type Plan = Record<Setting,number> & {
  name:string; camera:'mini12'|'mini48'|'m4e'|'custom'; crosshatch:boolean; boundary:Pair[];
};
export const blank = ():Plan=>({
  name:'First survey',camera:'mini12',height:60,front:80,side:75,speed:3.5,
  interval:2,shutter:1000,target:50,angle:0,crosshatch:false,width:120,depth:74,
  sensorWidth:9.6,sensorHeight:7.2,focalLength:6.7,imageWidth:4032,boundary:[],
});
export type Leg = {start:Pair;end:Pair;steps:number};
type Bounds = {left:number;bottom:number;right:number;top:number};
function bounds(points:Pair[]):Bounds {
  const x=points.map(p=>p[0]), y=points.map(p=>p[1]);
  return {left:Math.min(...x),right:Math.max(...x),bottom:Math.min(...y),top:Math.max(...y)};
}
const dist=([x,y]:Pair,[u,v]:Pair)=>Math.hypot(x-u,y-v);
const cross=([x,y]:Pair,[u,v]:Pair,[a,b]:Pair)=>(u-x)*(b-y)-(v-y)*(a-x);
function intersects(a:Pair,b:Pair,c:Pair,d:Pair) {
  for (const k of [0,1]) {
    if(Math.max(a[k],b[k]) < Math.min(c[k],d[k]) || Math.max(c[k],d[k]) < Math.min(a[k],b[k]))return false;
  }
  return cross(a,b,c)*cross(a,b,d)<=0 && cross(c,d,a)*cross(c,d,b)<=0;
}
export function metricBoundary(boundary:Pair[]):Pair[] {
  if(!Array.isArray(boundary)||boundary.length<3||boundary.length>200) throw Error('Use 3 to 200 corners for one area.');
  for(const p of boundary) {
    if(!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite)||Math.abs(p[0])>180||Math.abs(p[1])>85)
      throw Error('Use WGS 84 longitude and latitude pairs within 85° of the equator.');
  }
  const origin={longitude:boundary[0][0],latitude:boundary[0][1]};
  const pts:Pair[]=boundary.map(([longitude,latitude])=>{
    if(Math.abs(origin.longitude-longitude)>180)throw Error('Plan an area across the date line in the desktop app.');
    let offset;
    try { offset=inverse(origin,{longitude,latitude}); }catch { throw Error('Use the desktop app for larger surveys. Keep each corner within 5 km of the first.'); }
    if(offset.distance>5000)throw Error('Each corner must be within 5 km of the first.');
    return [offset.east,offset.north];
  });
  for(let i=0;i<pts.length;i++){
    const a=pts[i], b=pts[(i+1)%pts.length];
    if(dist(a,b)<.05)throw Error('Two adjacent corners are the same or less than 5 cm apart.');
    for(let j=i+2;j<pts.length;j++){
      if(i===0 && j===pts.length-1)continue;
      if(intersects(a,b,pts[j],pts[(j+1)%pts.length]))throw Error('The outline crosses or touches itself. Redraw that part of the boundary.');
    }
  }
  if(area(pts)<1)throw Error('Draw a boundary covering at least 1 m².');
  return pts;
}
function area(poly:Pair[]){
  return Math.abs(poly.reduce((total,[x,y],k)=>{
    const [u,v]=poly[(k+1)%poly.length];return total+x*v-y*u;
  },0)/2);
}
export function checkPlan(value:unknown):Plan {
  const p=value as Plan;
  const model=blank();
  if(!p || typeof p!=='object'||Array.isArray(p)||Object.keys(p).length!==Object.keys(model).length||
     !Object.keys(model).every(k=>Object.hasOwn(p,k))||typeof p.camera!=='string'||
     !(Object.hasOwn(cameras,p.camera)||p.camera==='custom')||
     typeof p.crosshatch!=='boolean'||!Array.isArray(p.boundary))
    throw Error('This is not a supported OpenDronePlanner web draft.');
  if(typeof p.name!=='string'||!p.name.trim()||p.name.length>80||/[\p{Cc}]/u.test(p.name))
    throw Error('Give this draft a name of 1 to 80 visible characters.');
  for(const k of Object.keys(limits) as Setting[]) {
    const [min,max]=limits[k];
    if(typeof p[k]!=='number'||!Number.isFinite(p[k])||p[k]<min||p[k]>max)
      throw Error(`Check the value for ${k}. Use ${min} to ${max}.`);
  }
  if(!Number.isInteger(p.imageWidth))throw Error('Enter an integer image width.');
  if(p.boundary.length)metricBoundary(p.boundary);
  return {...p,name:p.name.trim(),boundary:p.boundary.map(([x,y])=>[x,y])};
}
function optics(p:Plan) {
  const raw={sensorWidth:p.sensorWidth,sensorHeight:p.sensorHeight,focalLength:p.focalLength,imageWidth:p.imageWidth};
  if(p.camera==='custom')return raw;
  const {diagonal,imageWidth,imageHeight}=cameras[p.camera];
  const pixels=Math.hypot(imageWidth,imageHeight);
  // As in acquisition.py, only the ratio of sensor dimensions to focal length is known.
  return {sensorWidth:12*imageWidth/pixels,sensorHeight:12*imageHeight/pixels,
    focalLength:6/Math.tan(diagonal*Math.PI/360),imageWidth};
}
function rotate([x,y]:Pair,degrees:number):Pair {
  // Exact quarter turns keep an integer strip count stable when reversed.
  if(degrees%90===0){
    switch((degrees/90%4+4)%4){
      case 0:return [x,y];
      case 1:return [-y,x];
      case 2:return [-x,-y];
      case 3:return [y,-x];
    }
  }
  const a=Math.cos(degrees*Math.PI/180),b=Math.sin(degrees*Math.PI/180);
  return [x*a-y*b,x*b+y*a];
}
function subdivisions(length:number,spacing:number){
  const ideal=length/spacing;
  return Math.max(1,Math.ceil(ideal-32*Number.EPSILON*Math.max(1,ideal)));
}
// Like planner.generate, center each strip, clip at the outline, and space
// exposures evenly down the resulting leg. No travel or turns between legs.
function strips(poly:Pair[],angle:number,lineSpacing:number,photoSpacing:number,legs:Leg[]){
  const pts=poly.map(p=>rotate(p,-angle));
  const {bottom,top}=bounds(pts);
  const rows=subdivisions(top-bottom,lineSpacing);
  if(rows>1000)throw Error('Over 1,000 passes. Reduce the area or increase pass spacing.');
  const delta=(top-bottom)/rows;
  let count=0;
  for(let k=0;k<rows;k++){
    const y=bottom+(k+.5)*delta, xs:number[]=[];
    for(let j=0;j<pts.length;j++){
      const [x1,y1]=pts[j], [x2,y2]=pts[(j+1)%pts.length];
      if((y1>y)!==(y2>y))xs.push(x1+(x2-x1)*(y-y1)/(y2-y1));
    }
    xs.sort((a,b)=>a-b);
    for(let i=0;i+1<xs.length;i+=2){
      const lo=xs[i],hi=xs[i+1];
      if(hi-lo<=.01)continue;
      const steps=subdivisions(hi-lo,photoSpacing);
      count+=steps+1;
      if(count>10000)throw Error('Over 10,000 exposures. Split the site or increase spacing.');
      legs.push({start:rotate([lo,y],angle),end:rotate([hi,y],angle),steps});
    }
  }
  return delta;
}
export function estimate(input:Plan){
  const p=checkPlan(input), lens=optics(p);
  const poly:Pair[]=p.boundary.length?metricBoundary(p.boundary):[[0,0],[p.width,0],[p.width,p.depth],[0,p.depth]];
  const width=p.height*lens.sensorWidth/lens.focalLength, depth=p.height*lens.sensorHeight/lens.focalLength;
  const gsd=width*100/lens.imageWidth, maxStep=depth*(1-p.front/100), maxSpacing=width*(1-p.side/100);
  const interval=Math.max(p.interval,cameras[p.camera]?.interval??0);
  const legs:Leg[]=[];
  const gaps=(p.crosshatch?[p.angle,p.angle+90]:[p.angle]).map(a=>strips(poly,a,maxSpacing,maxStep,legs));
  if(!legs.length)throw Error('No usable strips. Check the area or change the grid angle.');
  const shots=legs.reduce((sum,leg)=>sum+leg.steps+1,0);
  if(shots>10000)throw Error('Over 10,000 exposures. Split the site or increase spacing.');
  const lengths=legs.map(leg=>dist(leg.start,leg.end));
  const length=lengths.reduce((sum,n)=>sum+n,0);
  const minStep=Math.min(...lengths.map((n,i)=>n/legs[i].steps));
  // Timed capture can meet front overlap without triggering at each modeled
  // waypoint. The desktop planner also adds transit points around concavities.
  const timedOverlapMet=p.speed*interval<=maxStep+1e-9;
  const nearLimit=shots+legs.length>=10000||shots>=9000;
  return {poly,area:area(poly),bounds:bounds(poly),gsd,width,depth,interval,maxStep,maxSpacing,legs,gaps,
    shots,minStep,length,timedOverlapMet,nearLimit,seconds:length/p.speed,step:p.speed*interval,limit:maxStep/interval,
    targetPx:p.target/gsd,blur:p.speed*100/p.shutter/gsd};
}
export type Estimate=ReturnType<typeof estimate>;

export function desktopDraft(input:Plan){
  const p=checkPlan(input);
  if(!p.boundary.length)throw Error('Draw or import a geographic boundary first.');
  estimate(p);
  return {
    version:1,name:p.name,mode:'survey',profile:null,home:null,heightMode:'relativeToStartPoint',
    shapes:[{kind:'area',coords:p.boundary}],points:[],
    settings:{...optics(p),cameraModel:p.camera,altitude:p.height,frontOverlap:p.front,sideOverlap:p.side,
      angle:p.angle,autoAngle:false,crosshatch:p.crosshatch,speed:p.speed,interval:Math.max(p.interval,cameras[p.camera]?.interval??0),
      shutterDenominator:p.shutter,targetWidthCm:p.target,terrain:false,spacing:0,gimbal:-90},
    importNotes:['Browser sketch only. Check height relative to takeoff, terrain, camera timing and obstacles. Set takeoff and generate the route here. Connecting turns may require splitting the area.'],
  };
}
export function readOutline(input:unknown):Pair[] {
  const help='Choose one GeoJSON Polygon in WGS 84 with a single closed outer ring. Use desktop for holes, lines or multiple areas.';
  const j=input as Record<string,unknown>;
  if(!j||typeof j!=='object'||j.crs)throw Error(help);
  const rows=j.type==='FeatureCollection'?j.features:[j];
  if(!Array.isArray(rows)||rows.length!==1||!rows[0]||rows[0]?.crs||rows[0]?.properties?.role==='exclusion')throw Error(help);
  const g=rows[0].type==='Feature'?rows[0].geometry:rows[0];
  if(!g||g.crs||g.type!=='Polygon'||!Array.isArray(g.coordinates)||g.coordinates.length!==1)throw Error(help);
  const ring=g.coordinates[0];
  if(!Array.isArray(ring)||ring.length<4||ring.length>201||!Array.isArray(ring[0])||!Array.isArray(ring.at(-1))||
     ring[0].length!==2||ring.at(-1).length!==2||ring[0][0]!==ring.at(-1)[0]||ring[0][1]!==ring.at(-1)[1])throw Error(help);
  const outline=ring.slice(0,-1);
  metricBoundary(outline);
  return outline;
}
export const format='opendroneplanner-web-1';
export function fromFile(raw:string):Plan {
  let value;
  try{value=JSON.parse(raw);}catch{throw Error('This file could not be read as JSON.');}
  if(value?.format!==format)throw Error('Open an ODP web draft here. For a GeoJSON boundary, use Import outline. Open full flight projects in the desktop app.');
  return checkPlan(value.plan);
}
export const backup=(p:Plan)=>JSON.stringify({format,plan:checkPlan(p)},null,2);
