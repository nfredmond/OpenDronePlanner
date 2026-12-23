import {$,esc,options,val} from './workspace';
import './reconstruction.css';

export type Recipe={name:string;options:Record<string,unknown>};
type Recipes=Record<string,Recipe>;

const controls=[
 {key:'orthophoto-resolution',label:'Map · cm/px'},
 {key:'dem-resolution',label:'Elevation · cm/px'},
 {key:'pc-quality',label:'Dense cloud',domain:['lowest','low','medium','high','ultra']},
 {key:'rolling-shutter',label:'Rolling shutter',domain:['true','false']},
];
const descriptions:Record<string,string>={
 survey:'Build an orthomosaic, surface model and classified terrain model.',
 preview:'Check approximate landscape coverage quickly. The fast map can have relief distortion.',
 model:'Prioritize the textured model and a detailed point cloud. Allow more working space.',
 vegetation:'Prepare vegetation products. Confirm band calibration and camera support in the engine.',
 custom:'Start with engine defaults and choose only the settings you need.'
};
export function recipeForm(){
 return `<p id="recipe-summary"></p><div class="recipe-controls">
  ${controls.map(({key,label,domain})=>`<label>${esc(label)}
    ${domain?`<select data-recipe="${key}">${options([['','Use preset'],...domain.map(v=>[v,({true:'Correct',false:'Off'} as Record<string,string>)[v]||v[0].toUpperCase()+v.slice(1)] as [string,string])])}</select>`:
      `<input data-recipe="${key}" type="number" min="0" step="any" inputmode="decimal" placeholder="Use preset">`}</label>`).join('')}
 </div>
 <small id="recipe-readout" role="status"></small>
 <small>Grid sizes are targets. A smaller cell cannot recover detail or improve geolocation on its own. Only request rolling shutter correction for a compatible moving camera.</small>`;
}
export function bindRecipe(presets:Recipes,remember:()=>void){
 const editor=$<HTMLTextAreaElement>('custom-options'),status=$('recipe-readout');
 const selectors=Array.from(document.querySelectorAll<HTMLInputElement|HTMLSelectElement>('[data-recipe]'));
 const read=()=>{
   try{
     const values=JSON.parse(editor.value||'{}');
     if(values&&typeof values==='object'&&!Array.isArray(values))return values;
   }catch{/* Keep the text available for correction. */}
   return null;
 };
 const refresh=()=>{
   const preset=val('processing-preset');
   const custom=read(),base=presets[preset]?.options||{};
   $('recipe-summary').textContent=descriptions[preset]||'';
   for(const el of selectors){
     const key=el.dataset.recipe!;
     el.disabled=!custom;
     if(document.activeElement!==el)el.value=String(custom?.[key]??'');
     const hint=key in base?'Preset · '+String(base[key]):'Engine default';
     if(el instanceof HTMLSelectElement)el.options[0].text=hint;
     else el.placeholder=hint;
   }
   const r={...base,...custom};
   const products=[r.dsm?'DSM':'',r.dtm?'DTM':'',r['fast-orthophoto']?'Fast map':''].filter(Boolean);
   const size=(key:string)=>r[key]==null?'engine default':String(r[key])+' cm/px';
   const output=[r['skip-orthophoto']?'Map skipped':'Map '+size('orthophoto-resolution'),
      r.dsm||r.dtm?'Elevation '+size('dem-resolution'):'',...products].filter(Boolean);
   status.textContent=custom?output.join(' · '):'Correct the advanced options JSON to use the controls.';
   status.classList.toggle('caution',!custom);
 };
 for(const el of selectors)el.addEventListener('input',()=>{
   const custom=read(),key=el.dataset.recipe!;
   if(!custom)return;
   if(el.value==='')delete custom[key];
   else custom[key]=el instanceof HTMLInputElement?Number(el.value):key==='rolling-shutter'?el.value==='true':el.value;
   editor.value=JSON.stringify(custom,null,2);refresh();remember();
 });
 editor.addEventListener('input',refresh);
 $('processing-preset').addEventListener('change',refresh);
 refresh();
}

export function engineOptions():Record<string,unknown>{
 let value;
 try{value=JSON.parse(val('custom-options')||'{}');}catch{throw Error('Check the advanced options JSON, or clear it to use the preset.');}
 if(!value||Array.isArray(value)||typeof value!=='object')throw Error('Options must be a JSON object.');
 for(const key of ['orthophoto-resolution','dem-resolution']){
   if(key in value&&(!Number.isFinite(value[key])||value[key]<=0))throw Error('Enter a positive grid size in centimeters per pixel, or clear the override.');
 }
 return value;
}
