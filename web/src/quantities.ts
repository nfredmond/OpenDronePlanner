import {$,esc,numberText as n} from './workspace';
import {item,type Observation,type QuantitySchema} from './map_types';

const fields:Record<string,[key:string,metric:string]>={
 'obs-z':['elevationFt','m'],'obs-tape':['tapeFt','m'],'obs-threshold':['thresholdFt','m'],
 'obs-bias':['biasFt','m'],'obs-density':['densityShortTonsPerYd3','kg/m³'],'obs-cost':['usdPerYd3','USD/m³']
};

export function quantityChoice(){
 return `<label>Entry units<select id="quantity-choice"><option value="metric">Metric</option>
  <option value="us">US · ft, yd³ and short tons</option></select></label>
  <small id="quantity-note" hidden>International feet. Values are converted to metric for analysis. Grid coordinates stay in their original units.</small>`;
}

// The server supplies all factors. Keep the original value through repeated unit switches,
// including the cases where we have to redraw a base or a detection threshold field.
export function quantityInputs(schema:QuantitySchema,initial:boolean,changed:(us:boolean)=>void){
 const choice=$<HTMLSelectElement>('quantity-choice');
 let customary=initial;
 const entered=new WeakMap<HTMLInputElement,{metric:number;value:string;us:boolean}>();
 const factor=(id:string)=>schema.fields[fields[id][0]][1];
 function read(id:string){
   const field=$<HTMLInputElement>(id);
   if(!field||field.value==='')return '';
   const prior=entered.get(field);
   if(prior)return prior.metric;
   return field.valueAsNumber*(customary?factor(id):1);
 }
 function update(){
   const next=choice?.value==='us';
   for(const [id,[key,metric]] of Object.entries(fields)){
     const field=$<HTMLInputElement>(id);
     if(!field)continue;
     const unit=field.closest('label')!.querySelector<HTMLElement>('[data-unit]')!;
     unit.textContent=next?schema.fields[key][3]:metric;
     const value=read(id);
     if(value!==''&&next!==customary){
       const original=entered.get(field)||{metric:value,value:field.value,us:customary};
       entered.set(field,original);
       field.value=original.us===next?original.value:String(+(value/(next?factor(id):1)).toPrecision(12));
     }
     field.oninput=()=>{entered.delete(field);};
   }
   customary=next;
   if(choice)$('quantity-note').hidden=!next;
 }
 if(choice){
   choice.value=initial?'us':'metric';
   choice.onchange=()=>{update();changed(customary);};
 }
 update();
 return {read,update};
}

export function usDetail(row:Observation,schema:QuantitySchema,expanded:boolean){
 const result:Observation['result']=row.base?.method==='constant'?{...row.result,baseM:row.base.zM}:row.result;
 const entries=Object.entries(schema.fields).filter(([key,[source]])=>source in result&&
   !(row.kind==='volume'&&['thresholdFt','deltaRmsFt'].includes(key)));
 if(!entries.length)return '';
 const table=entries.map(([key,[source,scale,label,unit,precision]])=>{
   const v=result[source];
   if(row.kind==='change')label=({aboveYd3:'Gain',belowYd3:'Loss',aboveShortTons:'Mass gained'} as Record<string,string>)[key]||label;
   return item(esc(label),typeof v==='number'?n(v/scale,precision)+' '+esc(unit):'Unknown');
 }).join('');
 return `<details class="customary" ${expanded?'open':''}><summary>US equivalents</summary>
  <dl class="metric-rows">${table}</dl><small>${esc(schema.note)}</small></details>`;
}
