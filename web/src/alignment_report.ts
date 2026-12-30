/** Private map-to-map observations stay separate from survey checks and client reports. */
import {esc,numberText as n,count} from './workspace';
import {dateText,type Alignment,type ProductRef} from './map_types';
import {icon} from './icons';

function signed(v:number){
 return (v>=.0005?'+':'')+n(v,3);
}

export function layerTitle(letter:string,layer:ProductRef){
 return `<div class="align-layer"><span class="align-letter">${letter}</span>
 <div><b>${esc(layer.name)}</b><small>${dateText(layer)} · EPSG:${layer.frame.epsg} · ${esc(layer.sha256.slice(0,8))}</small></div></div>`;
}

export function alignmentLinks(list:Alignment[]){
 if(!list.length)return '';
 return `<h3 class="small-head">Private alignments</h3><div class="observations">
   ${list.slice().reverse().map(r=>`<button data-alignment="${esc(r.id)}">${icon('compare')}
     <span>${esc(r.title)}<small>${count(r.summary.count,'feature')} · ${n(r.summary.rmsM,3)} m RMS</small>
     <small>A · ${esc(r.product.name)}<br>B · ${esc(r.comparison.name)}</small></span>${icon('arrow',16)}</button>`).join('')}</div>`;
}

/** All vectors start at B. Isotropic scale keeps the direction of each grid offset. */
function diagram(row:Alignment){
 const {summary:s}=row;
 const scale=s.maxM?85/s.maxM:0;
 const x=(d:number)=>113+scale*d,y=(d:number)=>106-scale*d;
 return `<figure class="align-plot">
  <svg viewBox="0 0 226 212" role="img" aria-label="Offsets from B toward A, grid north up. Values in the table.">
    <g fill="none" stroke="#c1d6dc"><circle cx="113" cy="106" r="85"/><circle cx="113" cy="106" r="42.5"/>
      <path d="M113 19v174 M26 106h174" stroke-dasharray="3 3"/></g>
    <g fill="#3a5965" text-anchor="middle" font-size="11" font-weight="600">
      <text x="113" y="14">N</text><text x="113" y="206">S</text><text x="15" y="110">W</text><text x="211" y="110">E</text></g>
    ${row.pairs.map((p,i)=>`<g data-vector="${i}"><title>${esc(p.label)} · ${n(p.distanceM,3)} m</title>
      <path d="M113 106L${x(p.eastM)} ${y(p.northM)}" stroke="currentColor" opacity=".52"/>
      <circle cx="${x(p.eastM)}" cy="${y(p.northM)}" fill="currentColor" stroke="white" r="4"/></g>`).join('')}
    <circle cx="113" cy="106" r="3" fill="#f8bf44" stroke="#684909"/>
  </svg><figcaption>${s.maxM?'Outer ring · '+n(s.maxM,3)+' m':'All marked positions coincide'}<br>Each line starts at B.</figcaption></figure>`;
}

export function report(row:Alignment){
 const {summary:s,spans}=row,longest=spans[0];
 return `<div class="align-sources">${layerTitle('A',row.product)}${layerTitle('B',row.comparison)}</div>
 <div class="align-stats">
  <div><span>Horizontal RMS</span><b>${n(s.rmsM,3)} m</b><small>${count(s.count,'shared feature')}</small></div>
  <div><span>Largest offset</span><b>${n(s.maxM,3)} m</b><small>${esc(row.pairs.find(p=>p.distanceM===s.maxM)?.label)}</small></div>
  <div><span>Median span change</span><b>${s.medianPct==null?'Unavailable':signed(s.medianPct)+'%'}</b>
    <small>${s.spanCount?count(s.spanCount,'span')+' relative to B':'Needs two features'}</small></div>
 </div>
 <div class="align-section">
   <h3>Position differences</h3><small>Map A minus map B, in meters. Select a feature to inspect the two marks.</small>
 </div>
 <div class="align-offsets">${diagram(row)}
 <div class="align-table">
  <table aria-label="Signed position differences in meters"><thead><tr><th>Feature</th><th>East</th><th>North</th><th>Offset</th></tr></thead><tbody>
   ${row.pairs.map((p,i)=>`<tr><th scope="row"><button data-inspect="${i}">${esc(p.label)}${icon('arrow',14)}</button></th>
    <td>${signed(p.eastM)}</td><td>${signed(p.northM)}</td><td>${n(p.distanceM,3)}</td></tr>`).join('')}
  </tbody><tfoot><tr><th scope="row">Mean</th><td>${signed(s.meanEastM)}</td><td>${signed(s.meanNorthM)}</td><td></td></tr></tfoot></table>
 </div></div>
 ${longest?`<div class="align-section"><h3>Distance between features</h3>
 <p>Span changes range from ${signed(s.minPct!)}% to ${signed(s.maxPct!)}%. Positive values mean the distance is longer on A.</p></div>
 <div class="align-longest"><div><small>Longest span on B</small><b>${esc(longest.start)} to ${esc(longest.end)}</b></div>
  <div><small>A</small><b>${n(longest.aM,3)} m</b></div><div><small>B</small><b>${n(longest.bM,3)} m</b></div>
  <div><small>Difference</small><b>${signed(longest.differenceM)} m</b></div></div>
 <details><summary>All ${count(s.spanCount,'span')}</summary>
 <div class="align-table"><table aria-label="Pairwise spans, longest on map B first"><thead><tr>
  <th>Features</th><th>A (m)</th><th>B (m)</th><th>A − B (m)</th><th>Change</th></tr></thead><tbody>
 ${spans.map(p=>`<tr><th scope="row">${esc(p.start)} to ${esc(p.end)}</th><td>${n(p.aM,3)}</td><td>${n(p.bM,3)}</td>
    <td>${signed(p.differenceM)}</td><td>${signed(p.differencePct)}%</td></tr>`).join('')}</tbody></table></div></details>`:''}
 <aside class="align-scope"><b>How to read this comparison</b><p>${esc(row.scope)}</p>
 ${row.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}</aside>`;
}
