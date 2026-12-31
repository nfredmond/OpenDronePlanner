import { $, numberText as num } from '../../web/src/workspace';
import { type Estimate, type Pair, type Plan } from './survey.ts';

export function diagram(plan:Plan,m:Estimate){
  const {left,right,top,bottom}=m.bounds;
  const fit=$<HTMLInputElement>('fit-frame').checked;
  const radians=plan.angle*Math.PI/180,c=Math.abs(Math.cos(radians)),s=Math.abs(Math.sin(radians));
  const cross=plan.crosshatch;
  const frameX=Math.max(m.depth*c+m.width*s,cross?m.depth*s+m.width*c:0);
  const frameY=Math.max(m.depth*s+m.width*c,cross?m.depth*c+m.width*s:0);
  // The frame can extend beyond a boundary even with all centers inside.
  // Fit the union of the site and any one frame at a stable inspection scale.
  const span=(size:number,frame:number)=>fit?Math.max(frame,size+frame/2):size;
  // Reserve the bottom strip for the scale bar, even at either frame extreme.
  const scale=Math.min(628/span(right-left,frameX),346/span(top-bottom,frameY));
  const map=([x,y]:Pair):Pair=>[380+(x-(left+right)/2)*scale,202-(y-(bottom+top)/2)*scale];
  const point=(v:Pair)=>map(v).map(x=>x.toFixed(2)).join(',');
  const photos:{x:number;y:number;angle:number}[]=[];
  for(const {start,end,steps} of m.legs){
    const [u,v]=map(start),[a,b]=map(end);
    const angle=Math.atan2(b-v,a-u)*180/Math.PI;
    for(let i=0;i<=steps;i++)photos.push({x:u+(a-u)*i/steps,y:v+(b-v)*i/steps,angle});
  }
  const r=photos.length>2000?1.1:photos.length>500?1.8:photos.length>160?2.6:4;
  const step=Math.pow(10,Math.floor(Math.log10(110/scale)));
  const unit=[5,2,1].find(k=>step*k*scale<=110)!*step;
  const grid=Math.max(12,scale*unit/2);
  const strokes=m.legs.map(l=>'M'+point(l.start)+'L'+point(l.end)).join('');
  $('sketch').innerHTML=`<svg viewBox="0 0 760 440" role="img" aria-label="Survey outline with ${m.legs.length} clipped passes and ${m.shots} modeled exposures. North is at the top." id="plot">
    <defs><pattern id="paper-grid" width="${grid}" height="${grid}" x="380" y="213" patternUnits="userSpaceOnUse">
      <path d="M0 ${grid}V0H${grid}" stroke="#9ab8ad" opacity=".42" fill="none"/></pattern></defs>
    <rect width="760" height="440" fill="#eef4ed"/>
    <rect width="760" height="440" fill="url(#paper-grid)"/>
    <g id="plan-geometry">
    <polygon points="${m.poly.map(point).join(' ')}" fill="#bcded2" fill-opacity=".55" stroke="#164c49" stroke-linejoin="round" stroke-width="2.3"/>
    <path d="${strokes}" stroke="#007967" stroke-width="${photos.length>2000?1:2}" fill="none" opacity=".86"/>
    <path d="${photos.map(({x,y})=>`M${x.toFixed(2)} ${y.toFixed(2)}h.01`).join('')}" stroke="#0c554b" stroke-width="${r*2}" stroke-linecap="round" fill="none"/>
    ${r>=2.6?`<path d="${photos.map(({x,y})=>`M${x.toFixed(2)} ${y.toFixed(2)}h.01`).join('')}" stroke="white" stroke-width="${r*1.15}" stroke-linecap="round" fill="none"/>`:''}
    <g id="frame">
      <g visibility="${fit?'visible':'hidden'}">
      <rect fill="#ffca5d" fill-opacity=".22" stroke="#a65808" stroke-width="2.2" x="${-m.depth*scale/2}" y="${-m.width*scale/2}" width="${m.depth*scale}" height="${m.width*scale}"/>
      <circle stroke="#994708" stroke-dasharray="5 5" stroke-width="1.5" fill="#ffbb4524" r="${Math.min(m.width,m.depth)*scale/2}"/>
      </g><circle r="7" fill="#ffb93f" stroke="#13382f" stroke-width="2.4"/>
    </g></g>
    <g font-family="system-ui,sans-serif" font-size="15" font-weight="650" fill="#143e39">
      <path d="M720 37 711 63 720 58 729 63Z" fill="#173f38"/><text x="720" y="30" text-anchor="middle">N</text>
      <path d="M27 407v7h${unit*scale}v-7" fill="none" stroke="#254e45" stroke-width="2.5"/>
      <text x="27" y="401">${unit} m</text>
    </g>
  </svg>`;
  const plot=document.querySelector<SVGSVGElement>('#plot')!;
  const geometry=plot.querySelector<SVGGElement>('#plan-geometry')!;
  const slider=$<HTMLInputElement>('frame-slider');
  slider.max=String(photos.length);
  function show(index:number){
    const {x,y,angle}=photos[index];
    const pan=(center:number,value:number,span:number,halfExtent:number)=>{
      const shift=Math.max(0,Math.abs(value-center)+span*scale/2-halfExtent);
      return fit?Math.sign(center-value)*shift:0;
    };
    const dx=pan(380,x,frameX,314),dy=pan(202,y,frameY,173);
    geometry.setAttribute('transform',`translate(${dx} ${dy})`);
    plot.querySelector('pattern')!.setAttribute('patternTransform',`translate(${dx} ${dy})`);
    $('frame').setAttribute('transform',`translate(${x} ${y}) rotate(${angle})`);
    slider.value=String(index+1);
    $('frame-id').textContent=`${(index+1).toLocaleString()} / ${m.shots.toLocaleString()}`;
    slider.setAttribute('aria-valuetext',`Photo position ${index+1} of ${m.shots}`);
  }
  slider.oninput=()=>show(slider.valueAsNumber-1);
  function nearest(x:number,y:number){
    let best=0,d=Infinity;
    photos.forEach((p,i)=>{const delta=(p.x-x)**2+(p.y-y)**2;if(delta<d){best=i;d=delta;}});
    show(best);
  }
  plot.onclick=e=>{
    const transform=geometry.getScreenCTM();if(!transform)return;
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(transform.inverse());nearest(p.x,p.y);
  };
  const keep=slider.dataset.keep;
  if(keep&&Number(keep)<=photos.length)show(Number(keep)-1);
  else nearest(380,202);
  delete slider.dataset.keep;
  $('diagram-note').textContent=plan.boundary.length?`${plan.boundary.length} corners · WGS 84`:`${num(plan.width,1)} × ${num(plan.depth,1)} m · Dimensions only`;
}
