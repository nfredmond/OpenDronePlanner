/** A private comparison of two sets of field observations. It never edits the register. */
import {$,download,esc,numberText,type Frame} from './workspace';

type Pair={id:string;role:string|null;first:{solution:string;method:string}|null;second:{solution:string;method:string}|null;
 dx:number|null;dy:number|null;dz:number|null;distance:number|null;overH:boolean|null;overV:boolean|null;issue:string};
type Source={sourceHash:string;frame:Frame};
export type Revisit={examples:boolean;rows:Pair[];scope:string;warnings:string[];original:Source;revisit:Source;
 nHorizontal:number;nVertical:number;maximumH:number|null;maximumV:number|null;common:number;exceeded:number;
 horizontalM:number|null;verticalM:number|null};

const decimals=(n:number)=>n!==0&&Math.abs(n)<.0001?6:4;
const measurement=(n:number|null)=>n==null?'Not set':numberText(n,decimals(n))+' m';
const signed=(n:number|null)=>n==null?'—':(n>0?'+':'')+numberText(n,decimals(n));
function summary(row:Pair){
 const issues=[row.overH?'Horizontal over limit':'',row.overV?'Height over limit':'',row.issue].filter(Boolean);
 return issues.join(' · ')||((row.overH!=null||row.overV!=null)?'No exceedance observed':'Compared');
}
function method(p:Pair['first']){
 return p?[p.method,p.solution].filter(Boolean).join(' '):'—';
}

export function showRevisit(host:HTMLElement,r:Revisit){
 const threshold=r.horizontalM!=null||r.verticalM!=null;
 host.innerHTML=`<div class="section-line"><div><h2>Return visit ${r.examples?'· Training data':''}</h2>
     <p>${esc(r.scope)}</p></div>
     <div class="studio-actions"><button id="revisit-csv">Save differences · CSV</button>
      <button id="revisit-record">Private record · JSON</button></div></div>
     <div class="visit-stats"><div><b>${r.common} / ${r.rows.length}</b>IDs at both visits</div>
       <div><b>${r.maximumH==null?'Unknown':measurement(r.maximumH)}</b>Largest horizontal gap · n = ${r.nHorizontal}</div>
       <div><b>${r.maximumV==null?'Unknown':measurement(r.maximumV)}</b>Largest absolute height gap · n = ${r.nVertical}</div>
       <div><b>${threshold?r.exceeded:'No limits'}</b>${threshold?'Points over a limit':'Differences only'}</div></div>
     ${threshold?`<p>Limits entered · horizontal ${measurement(r.horizontalM)} · absolute height ${measurement(r.verticalM)}. Missing values are untested.</p>`:''}
     ${r.warnings.length?`<ul>${r.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`:''}
     <div class="data-scroll"><table class="data-grid visit-table"><thead><tr>
       <th>Point</th><th>Review</th><th>Δ East (m)</th><th>Δ North (m)</th><th>Horizontal (m)</th><th>Δ Height (m)</th>
       <th>Role</th><th>First</th><th>Return</th></tr></thead>
       <tbody>${r.rows.map(row=>`<tr class="${row.overH||row.overV?'visit-flag':''}">
        <th>${esc(row.id)}</th><td>${esc(summary(row))}</td>
        <td>${signed(row.dx)}</td><td>${signed(row.dy)}</td><td>${row.distance==null?'—':numberText(row.distance,decimals(row.distance))}</td>
        <td>${signed(row.dz)}</td><td>${esc(row.role||'—')}</td>
        <td>${esc(method(row.first))}</td><td>${esc(method(row.second))}</td></tr>`).join('')}</tbody></table></div>
     <p>Keep both records private. The JSON contains original and return coordinates, field notes and source hashes.
     Save the source files separately. No differences are added to the map accuracy report.</p>
     <button id="return-finished">Return to register</button>`;
 $('revisit-record').onclick=()=>download('private-field-revisit.json',JSON.stringify(r,null,2),'application/json');
 $('revisit-csv').onclick=()=>{
   // Point IDs start with an alphanumeric character. Only app labels and numbers follow.
   const value=(n:number|null)=>n==null?'':n.toFixed(8);
   const lines=['record,point,role,return_minus_first_e_m,return_minus_first_n_m,horizontal_m,return_minus_first_z_m,h_limit_m,v_limit_m,over_h,over_v,review'];
   for(const p of r.rows)lines.push([r.examples?'training-revisit':'field-revisit',p.id,p.role,value(p.dx),value(p.dy),value(p.distance),value(p.dz),
     r.horizontalM,r.verticalM,p.overH,p.overV,summary(p)].join(','));
   download('private-field-revisit.csv',lines.join('\r\n')+'\r\n','text/csv;charset=utf-8');
 };
 $('return-finished').onclick=()=>$('back-book').click();
 host.scrollIntoView({block:'start'});
}
