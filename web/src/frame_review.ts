/** Show the exact differences returned by the same checks that gate residuals. */
import {esc,fmtUnit,heightTypes,type Frame} from './workspace';
import {compatible,describe,isSurface,overlap,type Product,type Register} from './map_types';
import './frame_review.css';

const labels:Record<keyof Frame,string>={
 epsg:'Projected grid',unit:'Grid units',realization:'Datum realization',epoch:'Coordinate epoch',
 vertical:'Height type',zUnit:'Height units',verticalName:'Height datum or benchmark',geoid:'Geoid or leveling method'
};
function display(key:keyof Frame,record:{frame:Frame;crsName?:string}){
 const v=record.frame[key];
 if(v==null||v===''||v==='unknown')return 'Unknown';
 if(key==='epsg')return 'EPSG:'+v+(record.crsName?' · '+record.crsName:'');
 if(key==='unit'||key==='zUnit')return fmtUnit(String(v));
 if(key==='vertical')return heightTypes.find(([k])=>k===v)?.[1]||String(v);
 return String(v);
}

export function frameReview(p:Product,reg?:Register|null,expanded=false){
 const issues=reg?.frameIssues?.[p.id];
 if(!reg||!issues?.length||p.source.copyOf)return '';
 const horizontal=!compatible(p.frame,reg.frame);
 const headline=horizontal?'Map and survey references differ':'Height comparison unavailable';
 const row=(key:keyof Frame)=>`<div><dt>${labels[key]}</dt>
   <dd><span>Map</span>${esc(display(key,p))}</dd>
   <dd><span>Register</span>${esc(display(key,reg))}</dd></div>`;
 return `<details class="frame-review" ${expanded?'open':''}>
   <summary>${headline}</summary>
   <dl>${issues.map(row).join('')}</dl>
   <small>${horizontal?'Check the source records. If the grids differ, transform a copy in GIS with the correct datum and epoch. Changing a label cannot move the data.':
     'Verify the height reference and units. Use an orthomosaic to check horizontal positions separately.'}</small>
   </details>`;
}

export function unavailableSurfaces(p:Product,reg:Register,products:Product[]){
 const candidates=products.filter(q=>isSurface(q)&&!q.source.copyOf);
 if(!candidates.length)return '';
 return `<details class="frame-alternatives"><summary>Why surfaces are unavailable</summary>
   ${candidates.map(q=>`<div><strong>${esc(describe(q))}</strong>
     ${frameReview(q,reg,true)||(!overlap(p,q)?'<small>No overlap with this map.</small>':'')}</div>`).join('')}
   </details>`;
}
