import type {Rect,XY} from './workspace';
import {toGrid,toPixel,type Product} from './map_types';

/** The mesh uses local east, north and up in meters. Subtract grid origins in
 * double precision before sending anything to the GPU. No analysis reads it. */
export type Terrain = {
  cols:number;rows:number;positions:Float32Array;indices:Uint32Array;
  width:number;height:number;mid:number;low:number;high:number;
};
export type Orbit={heading:number;elevation:number;zoom:number;pan:XY;exaggeration:number;contour:number;mode:number};
export const camera=():Orbit=>({heading:23,elevation:39,zoom:1,pan:[0,0],exaggeration:1,contour:0,mode:0});

export function terrain(data:ArrayBuffer,p:Product,box:Rect):Terrain{
 const header=new DataView(data);
 const cols=header.getUint32(0,true),rows=header.getUint32(4,true);
 if(cols<2||rows<2||cols>480||rows>480||data.byteLength!==8+4*cols*rows)throw Error('Invalid elevation preview.');
 const z=new Float32Array(data,8),width=(box[2]-box[0])*p.resolution,height=(box[3]-box[1])*p.resolution*p.dy/p.dx;
 let low=Infinity,high=-Infinity;
 for(const v of z)if(Number.isFinite(v)){low=Math.min(low,v);high=Math.max(high,v);}
 const mid=(low+high)/2;
 const positions=new Float32Array(cols*rows*3),triangles=new Uint32Array((cols-1)*(rows-1)*6);
 let index=0;
 for(let j=0;j<rows;j++)for(let i=0;i<cols;i++){
   const a=i+j*cols;
   if(!Number.isFinite(z[a]))continue;
   positions[a*3]=((i+.5)/cols-.5)*width;
   positions[a*3+1]=(.5-(j+.5)/rows)*height;
   positions[a*3+2]=z[a]-mid;
   if(i+1>=cols||j+1>=rows)continue;
   const b=a+1,c=a+cols,d=c+1;
   if(!Number.isFinite(z[b])||!Number.isFinite(z[c])||!Number.isFinite(z[d]))continue;
   // Use the less abrupt diagonal. Drop the entire quad at a sampled hole.
   if(Math.abs(z[b]-z[c])<Math.abs(z[a]-z[d])){
     triangles[index++]=a;triangles[index++]=c;triangles[index++]=b;
     triangles[index++]=b;triangles[index++]=c;triangles[index++]=d;
   }else{
     triangles[index++]=a;triangles[index++]=c;triangles[index++]=d;
     triangles[index++]=a;triangles[index++]=d;triangles[index++]=b;
   }
 }
 if(!index)throw Error('No connected surface samples in this view. Try the entire surface.');
 return {positions,indices:triangles.subarray(0,index),cols,rows,width,height,low,high,mid};
}

export function extent(from:Product,box:Rect,to:Product):Rect{
 const [l,t]=toPixel(to,toGrid(from,[box[0],box[1]]));
 const [r,b]=toPixel(to,toGrid(from,[box[2],box[3]]));
 const clip:Rect=[Math.max(0,Math.floor(l)),Math.max(0,Math.floor(t)),Math.min(to.width,Math.ceil(r)),Math.min(to.height,Math.ceil(b))];
 if(clip[2]<=clip[0]||clip[3]<=clip[1])throw Error('No overlap with this part of the map. Choose another extent.');
 return clip;
}

/** Texture coordinates are derived from the two grid transforms, including
 * differences in origin, cell size and crop. Outside the drape use relief. */
export function drape(s:Product,box:Rect,p:Product,tile:Rect):Rect{
 const [a,b]=toPixel(p,toGrid(s,[box[0],box[1]])),[x,y]=toPixel(p,toGrid(s,[box[2],box[3]]));
 const w=tile[2]-tile[0],h=tile[3]-tile[1];
 return [(a-tile[0])/w,(b-tile[1])/h,(x-a)/w,(y-b)/h];
}

const vertex=`#version 300 es
in vec3 position;
uniform vec4 axis;
uniform vec3 scale;
uniform vec2 offset;
uniform float boost;
uniform vec2 dimensions;
uniform vec4 drape;
out vec3 local;
out vec2 uv;
void main() {
  vec2 xy=position.xy;
  float right=dot(xy,vec2(axis.x,-axis.y));
  float along=dot(xy,axis.yx);
  float up=position.z*boost;
  vec3 view=vec3(right,along*axis.w+up*axis.z,along*axis.z-up*axis.w);
  gl_Position=vec4(view*scale+vec3(offset,0.),1.);
  local=vec3(xy,up);
  uv=drape.xy+(vec2(.5)+xy*vec2(1.,-1.)/dimensions)*drape.zw;
}`;
const fragment=`#version 300 es
precision highp float;
in vec3 local;
in vec2 uv;
uniform sampler2D image;
uniform float boost;
uniform float interval;
uniform float origin;
uniform vec2 stretch;
uniform int mode;
out vec4 result;
vec3 colorRamp(float h) {
  float q=clamp(h,0.,1.)*6.;
  vec3 colors[7]=vec3[7](vec3(28,53,88),vec3(27,105,136),vec3(41,147,141),
     vec3(122,184,126),vec3(214,211,116),vec3(254,219,147),vec3(255,250,230));
  int k=min(5,int(q));
  return mix(colors[k],colors[k+1],q-float(k))/255.;
}
void main() {
  vec3 normal=normalize(cross(dFdx(local),dFdy(local)));
  if(normal.z<0.)normal=-normal;
  float z=local.z/boost;
  float light=max(0.,dot(normal,normalize(vec3(-.66,.48,.64))));
  float shade=.53+.62*light+.10*normal.z;
  vec3 tint=colorRamp((z-stretch.x)/max(.0001,stretch.y-stretch.x));
  vec4 photo=texture(image,uv);
  if(mode==1 && all(greaterThanEqual(uv,vec2(0.))) && all(lessThanEqual(uv,vec2(1.)))) {
     tint=mix(tint,photo.rgb,photo.a);
     shade=mix(shade,1.,.24*photo.a);
  } else if(mode==2) {
     tint=vec3(.80,.83,.81);
  }
  vec3 color=tint*shade;
  if(interval>0.) {
    float t=(z+origin)/interval;
    float width=fwidth(t);
    float edge=abs(fract(t+.5)-.5);
    float ink=(1.-smoothstep(.2,1.1,edge/max(width,.00001)))*(1.-smoothstep(.25,.65,width))*step(.00001,width);
    color=mix(color,vec3(.023,.12,.16),ink*.64);
  }
  result=vec4(color,1.);
}`;

export function scene(canvas:HTMLCanvasElement){
 const context=canvas.getContext('webgl2',{alpha:true,antialias:true,premultipliedAlpha:true});
 if(!context)throw Error('3D needs WebGL 2. Continue in the 2D map or enable graphics acceleration on this device.');
 const gl=context;
 const prog=gl.createProgram()!;
 for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]] as const){
   const shader=gl.createShader(type)!;
   gl.shaderSource(shader,source);gl.compileShader(shader);
   if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader)||'3D shader unavailable.');
   gl.attachShader(prog,shader);gl.deleteShader(shader);
 }
 gl.linkProgram(prog);
 if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error('Unable to prepare the 3D view.');
 gl.useProgram(prog);gl.enable(gl.DEPTH_TEST);
 const attributes=gl.getAttribLocation(prog,'position');
 const vb=gl.createBuffer(),ib=gl.createBuffer(),texture=gl.createTexture();
 gl.bindBuffer(gl.ARRAY_BUFFER,vb);gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,ib);
 gl.enableVertexAttribArray(attributes);gl.vertexAttribPointer(attributes,3,gl.FLOAT,false,0,0);
 gl.bindTexture(gl.TEXTURE_2D,texture);
 for(const key of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,key,gl.CLAMP_TO_EDGE);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
 const loc=(name:string)=>gl.getUniformLocation(prog,name);
 let grid:Terrain|undefined;
 function clear(){
   grid=undefined;
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
 }
 function bind(data:Terrain,tex:ImageBitmap|undefined,rect:Rect){
   grid=data;
   gl.bufferData(gl.ARRAY_BUFFER,data.positions,gl.STATIC_DRAW);
   gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,data.indices,gl.STATIC_DRAW);
   if(tex)gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,tex);
   else gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(4));
   gl.generateMipmap(gl.TEXTURE_2D);
   gl.uniform4f(loc('drape'),...rect);
   gl.uniform2f(loc('dimensions'),data.width,data.height);
   gl.uniform2f(loc('stretch'),data.low-data.mid,data.high-data.mid);
 }
 function draw(o:Orbit){
   if(!grid||!canvas.clientWidth||!canvas.clientHeight)return;
   const w=canvas.clientWidth,h=canvas.clientHeight;
   const density=Math.min(2,devicePixelRatio,3840/Math.max(w,h));
   const W=Math.round(w*density),H=Math.round(h*density);
   if(canvas.width!==W||canvas.height!==H){canvas.width=W;canvas.height=H;}
   gl.viewport(0,0,W,H);
   const a=o.heading*Math.PI/180,e=o.elevation*Math.PI/180;
   const {width,height,low,high,mid}=grid;
   const size=Math.hypot(width,height,(high-low)*o.exaggeration);
   const fit=Math.min(w*.92/(width*.921+height*.391),h*.89/(height*.80+width*.26+(high-low)*.78));
   const k=2*fit*o.zoom;
   gl.uniform4f(loc('axis'),Math.cos(a),Math.sin(a),Math.cos(e),Math.sin(e));
   gl.uniform3f(loc('scale'),k/w,k/h,1.95/size);
   gl.uniform2f(loc('offset'),o.pan[0]*2/w,-o.pan[1]*2/h);
   gl.uniform1f(loc('boost'),o.exaggeration);
   gl.uniform1f(loc('interval'),o.contour);
   gl.uniform1f(loc('origin'),o.contour?mid%o.contour:0);
   gl.uniform1i(loc('mode'),o.mode);
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.drawElements(gl.TRIANGLES,grid.indices.length,gl.UNSIGNED_INT,0);
 }
 function destroy(){
   grid=undefined;gl.deleteTexture(texture);gl.deleteBuffer(vb);gl.deleteBuffer(ib);gl.deleteProgram(prog);
   gl.getExtension('WEBGL_lose_context')?.loseContext();
 }
 return {bind,clear,draw,destroy};
}
