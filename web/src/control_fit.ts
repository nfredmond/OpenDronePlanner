import {count,esc,numberText} from './workspace';
import {icon} from './icons';
import './control_fit.css';

type PointFit={point:string;marks:number;horizontalM:number;upM:number;maxPx:number;photo:string};
type Totals={points:number;reported:number;marks:number;matched:number;extra:number};
export type ControlFit=
 | {state:'notReported'|'inputUnavailable'|'unavailable'}
 | (Totals&{state:'mismatch';affected:string[]})
 | (Totals&{state:'matched';inspection?:string;metrics:{horizontalM:number;verticalM:number;reprojectionPx:number};rows:PointFit[]});

function display(value:number,unit:string){
 if(!Number.isFinite(value))return 'Unknown';
 if(value!==0&&Math.abs(value)<.01)return value.toPrecision(2)+' '+unit;
 return numberText(value,2)+' '+unit;
}
const mm=(m:number)=>display(m*1000,'mm');
const px=(n:number)=>display(n,'px');
const cell=(label:string,value:string)=>`<td data-label="${label}">${value}</td>`;
function pointRow(row:PointFit,inspect:boolean){
 const photo=`<div class="fit-photo">${esc(row.photo)}${inspect?`<button type="button" data-control-photos="${esc(row.point)}"
   aria-label="Inspect photos for ${esc(row.point)}" aria-haspopup="dialog">${icon('photo',14)}Inspect photos</button>`:''}</div>`;
 return `<tr><th scope="row">${esc(row.point)}</th>
   ${cell('Marks',esc(row.marks))}${cell('Horizontal',mm(row.horizontalM))}${cell('Up',mm(row.upM))}
   ${cell('Largest gap',row.maxPx<.01?px(row.maxPx):numberText(row.maxPx,3)+' px')}${cell('Photo',photo)}</tr>`;
}

function content(fit:ControlFit|undefined){
 if(!fit)return '<p>No saved fit review. Connect to the engine and refresh this run to check the submitted marks.</p>';
 switch(fit.state){
   case 'notReported':return '<p>The engine returned no control file. Check the processing log for omitted targets or alignment warnings.</p>';
   case 'inputUnavailable':return '<p>The original submission or its photo records could not be verified. Check the saved capture before using the results.</p>';
   case 'unavailable':return '<p>The control result could not be read. Reconnect and review the original ground control GeoJSON.</p>';
   case 'mismatch':return `<p>The result lists ${esc(fit.reported)} of ${esc(fit.points)} submitted controls.
     ${esc(fit.matched)} of ${esc(fit.marks)} image marks matched.${fit.extra?' The result also contains '+esc(count(fit.extra,'unexpected or duplicate entry','unexpected or duplicate entries'))+'.':''}</p>
     ${fit.affected.length?`<p>Check <b>${fit.affected.map(esc).join(', ')}</b> in the original photos and processing log.</p>`:''}
     <p>Fit statistics are withheld until the records agree.</p>`;
   case 'matched':{
     const m=fit.metrics;
     return `<p>${esc(count(fit.points,'control'))} and ${esc(count(fit.marks,'reported image mark'))} matched the submission.</p>
       <dl><div><dt>Horizontal RMSE</dt><dd>${mm(m.horizontalM)}</dd></div>
         <div><dt>Vertical RMSE</dt><dd>${mm(m.verticalM)}</dd></div>
         <div><dt>Reprojection RMS</dt><dd>${px(m.reprojectionPx)}</dd></div></dl>
       <details><summary>Review each control and its largest image gap</summary>
         <p>Horizontal is the distance in the local east and north plane. Up is the signed height difference. The gap is the distance between a mark and its projection back onto the photo.</p>
         <div class="fit-rows" tabindex="0" role="region" aria-label="Control differences">
           <table aria-label="Reported ground control fit"><thead><tr><th>Point</th><th>Marks</th><th>Horizontal</th>
           <th>Up</th><th>Largest gap</th><th>Photo</th></tr></thead>
           <tbody>${fit.rows.map(r=>pointRow(r,!!fit.inspection)).join('')}</tbody></table>
         </div>
         ${fit.inspection?'':'<p>To inspect the photos, check free disk space, connect to the engine and refresh this run.</p>'}
         <p>The check compares point IDs, photo names and marked pixels. The engine lists observations without identifying which ones it kept in the fit.</p>
       </details>`;
   }
 }
}

export function controlFit(run:{id:string;control?:{source:string};status:string;controlFit?:ControlFit},study=false){
 if(run.status!=='Completed')return '';
 if(run.control?.source==='uploaded')return '<p>Check the external control file and quality report together. The app cannot confirm point roles from the upload.</p>';
 if(run.control?.source!=='register')return '';
 const inspection=run.controlFit?.state==='matched'?run.controlFit.inspection:'';
 return `<section class="control-fit" data-fit="${esc(run.id)}" data-inspection="${esc(inspection)}" aria-label="Control fit">
   <h3>Control fit</h3>
   <p>Control points help position the model. ${study?'These numbers describe the fit to the controls. Choose a point below to inspect its original photos, then compare separate targets on the finished map.':'Measure accuracy on the finished map using separate targets in <b>Analyze → Checks</b>.'}</p>
   ${content(run.controlFit)}
 </section>`;
}
