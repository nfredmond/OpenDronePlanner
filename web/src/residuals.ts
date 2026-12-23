import {$,esc,numberText as n,options,val,type XY} from './workspace';
import type {Check} from './map_types';
import './residuals.css';

type Component='horizontal'|'vertical';
type Score={maxM:number;within:number;over:number;missing:number};
type Review=Partial<Record<Component,Score>>;
type Diagram={svg:string;caption:string;positions:[number,number,number][]};
const labels={horizontal:'Horizontal distance',vertical:'Absolute height difference'};

export function reviewFields(ortho:boolean,heights:boolean){
 const field=(axis:Component)=>`<label id="review-${axis}-field">${labels[axis]} · m
   <input type="number" step=".001" min=".001" max="10000" id="review-${axis}" placeholder="No limit"></label>`;
 return `<details class="review-fields"><summary>Point limits · optional</summary>
   <p>Enter the maximum error for one point from the project brief. Every reading still counts toward sample RMSE.</p>
   ${ortho?field('horizontal'):''}${heights?field('vertical'):''}
   <small>Limits and counts appear in the client report. They cannot certify the map.</small></details>`;
}

export function bindLimits(dirty:()=>void){
 const select=$('check-surface'),vertical=$('review-vertical-field');
 const toggle=()=>{if(vertical)vertical.hidden=!val('check-surface');};
 select?.addEventListener('change',toggle);
 toggle();
 for(const axis of ['horizontal','vertical'])$('review-'+axis)?.addEventListener('input',dirty);
}

export const limits=()=>({horizontalM:val('review-horizontal'),verticalM:val('check-surface')?val('review-vertical'):''});

export function diagnostic(check:Check & {limits?:Review}){
 const scores=check.limits||{};
 const notes=(Object.keys(labels) as Component[]).map(axis=>{
   const r=scores[axis];
   return r?`<p class="point-limit"><b>${labels[axis]} · ${n(r.maxM,3)} m</b>
    <span>${r.within} within · <strong class="${r.over?'caution':''}">${r.over} over</strong> · ${r.missing} missing</span></p>`:'';
 }).join('');
 return `<section class="review-checks">${notes}${notes?'<small>Per-point review only. All observations count toward sample RMSE.</small>':''}
   ${check.stats.nHorizontal?'<div id="residual-diagram"><small>Drawing signed differences…</small></div>':''}</section>`;
}

export function checkCell(row:Check['rows'][number] & {horizontalReview?:string;verticalReview?:string},i:number){
 const label=esc((i+1)+' · '+row.id);
 const over=[row.horizontalReview==='over'?'horizontal':'',row.verticalReview==='over'?'vertical':''].filter(Boolean);
 return `<tr data-review-row="${i}"><th>${row.pixel?`<button class="review-locate" data-review-id="${i}" title="Show observed point on map">${label}</button>`:label}</th>
   ${[row.dx,row.dy,row.dz].map(x=>`<td>${x==null?'·':n(x,3)}</td>`).join('')}</tr>
   ${over.length?`<tr><td class="caution" colspan="4">Over limit · ${over.join(' and ')}</td></tr>`:''}`;
}

/** Link the same graphic used in the report to the locked, observed pixels only. */
export async function inspectCheck(panel:HTMLElement,check:Check,load:()=>Promise<Diagram>,locate:(pixel:XY)=>void){
 const el=$('residual-diagram');
 if(!el)return;
 const list=check.rows.map((r,i)=>({r,i})).filter(({r})=>r.pixel);
 const select=(i:number)=>{
   const row=check.rows[i];
   if(!row?.pixel||!el.isConnected)return;
   const select=$<HTMLSelectElement>('review-choice');
   if(select)select.value=String(i);
   panel.querySelectorAll<HTMLElement>('[data-review-row]').forEach(tr=>
     tr.classList.toggle('highlight-row',tr.dataset.reviewRow===String(i)));
   const read=$('review-reading');
   if(read)read.textContent=`${row.id} · ${n(row.horizontalError,3)} m horizontal · E ${n(row.dx,3)} · N ${n(row.dy,3)} m`;
   const halo=$('review-halo'),pos=positions.find(a=>a[0]===i);
   if(halo&&pos){
     halo.hidden=false;halo.style.left=pos[1]/2.52+'%';halo.style.top=pos[2]/2.52+'%';
   }
   locate(row.pixel);
 };
 let positions:Diagram['positions']=[];
 panel.querySelectorAll<HTMLButtonElement>('[data-review-id]').forEach(b=>b.onclick=()=>select(Number(b.dataset.reviewId)));
 let plot:Diagram;
 try{plot=await load();}catch(error){
   if(el.isConnected)el.textContent=error instanceof Error?error.message:'Unable to open the diagram.';
   return;
 }
 if(!el.isConnected||!plot.svg)return;
 positions=plot.positions;
 el.innerHTML=`<div class="residual-plot"><img alt="Horizontal differences, east right and north up" draggable="false">
   <i hidden id="review-halo"></i></div><small>${esc(plot.caption)}</small>
   <label>Inspect on map<select id="review-choice"><option value="">Choose a target</option>
    ${options(list.map(({r,i})=>[String(i),(i+1)+' · '+r.id+' · '+n(r.horizontalError,3)+' m']))}</select></label>
   <small id="review-reading" role="status">Choose a marked point on the plot or in the list.</small>`;
 const image=el.querySelector('img')!;
 image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(plot.svg);
 image.onclick=e=>{
   const box=image.getBoundingClientRect(),x=(e.clientX-box.left)*252/box.width,y=(e.clientY-box.top)*252/box.height;
   let nearest=-1,best=15;
   for(const [i,a,b] of positions){
     const d=Math.hypot(a-x,b-y);if(d<best){best=d;nearest=i;}
   }
   if(nearest>=0)select(nearest);
 };
 $('review-choice').onchange=()=>{if(val('review-choice')!=='')select(Number(val('review-choice')));};
}
