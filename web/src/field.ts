/// <reference types="vite/client" />
import './field.css';
import {esc} from './workspace';

export type Camera = {name:string; diagonal:number; imageWidth:number; imageHeight:number; interval:number; sensorWidth:number; sensorHeight:number; focalLength:number};
export type Target = {id?:string;lon:number; lat:number; role:'control'|'check'|'scale'};
export type Estimate = {
  camera:string; interval:number; speedLimit:number; secondsBetween:number; motionPixels:number|null;
  timed:boolean; targetPixels:number; targetViews:(number|null)[]; routeGsd:number[]|null;
  excludedPhotos:number; nadirPhotos:number; differentRoute:boolean; coverage:[number,number,number][];
};
type FieldReport = {acquisition:Estimate; footprint:{width:number;height:number;spacing:number;photoSpacing:number;gsd:number}};
const fmt=(n:number,d=2)=>n.toLocaleString(undefined,{maximumFractionDigits:d,minimumFractionDigits:d});

const roleNames={control:'Ground control',check:'Withheld check',scale:'Scale mark'};
export function targetName(t:Target,i:number){
  return t.id||({control:'G',check:'C',scale:'S'})[t.role]+String(i+1).padStart(2,'0');
}

export function flightEstimate(r:FieldReport|null,unit:string){
  if (!r) return 'Check the camera and flight settings.';
  const a=r.acquisition, fp=r.footprint, f=unit==='ft'?3.280839895:1;
  const distance=(v:number)=>fmt(v*f,1)+' '+unit;
  return `<div class="estimate-header"><b>${fmt(fp.gsd)} cm/px</b><span>Nominal detail</span></div>
    <dl class="ledger"><dt>Frame on ground</dt><dd>${fmt(fp.width*f,1)} × ${distance(fp.height)}</dd>
    <dt>Leg / photo spacing</dt><dd>${fmt(fp.spacing*f,1)} / ${distance(fp.photoSpacing)}</dd>
    <dt>Target across</dt><dd>≈ ${fmt(a.targetPixels,1)} px</dd>
    <dt>Timed speed limit</dt><dd>${distance(a.speedLimit)}/s</dd>
    <dt>At cruise speed</dt><dd>${fmt(a.secondsBetween)} s / shot</dd>
    ${a.motionPixels==null?'':`<dt>Motion at cruise</dt><dd>${fmt(a.motionPixels)} px</dd>`}
    ${a.routeGsd?`<dt>Route · ${a.nadirPhotos} nadir shots</dt><dd>${fmt(a.routeGsd[0])}–${fmt(a.routeGsd[1])} cm/px</dd>`:''}</dl>
    ${a.secondsBetween<a.interval?`<p class="caution">For timed shots, allow ${a.interval} s between frames. Slow down to ${distance(a.speedLimit)}/s or adjust coverage.</p>`:''}
    ${a.excludedPhotos?`<p class="caution">${a.excludedPhotos} oblique or unresolved shots omitted from route detail.</p>`:''}
    ${a.differentRoute?'<p class="caution">Current route differs from the inputs. Regenerate to apply new spacing or height.</p>':''}
    <small>Nominal values assume level ground and a downward camera. GSD describes pixel size. ${a.timed?'Motion excludes vibration and rolling shutter.':'Stops are planned. Timed estimates apply only while moving.'} This calculator does not set shutter or timed capture on the camera.</small>`;
}

export function targetRows(targets:Target[],r:FieldReport|null,print=false){
  if (!targets.length) return '<p>No proposed targets yet.</p>';
  return `<table class="target-table"><thead><tr><th>Mark</th><th>Intended use</th><th>Views*</th><th>${print?'Record':''}</th></tr></thead>
    <tbody>${targets.map((t,i)=>{
      const count=r?.acquisition.targetViews[i];
      const id=esc(targetName(t,i));
      return `<tr><td>${print?id:`<button data-name-target="${i}" title="Rename target" aria-label="Rename target ${id}">${id}</button>`}</td><td>${roleNames[t.role]}<small>${t.lat.toFixed(6)}, ${t.lon.toFixed(6)}</small></td>
       <td class="${count==null||count<3?'caution':''}">${count??'Unknown'}</td><td>${print?'☐ ______':`<button data-remove-target="${i}" aria-label="Remove target ${i+1}">×</button>`}</td></tr>`;
    }).join('')}</tbody></table>
    <small>* Distinct downward camera positions whose central circle reaches the target on level ground. Centers within 1 cm count once. Inspect the actual images for visibility. Pins are approximate and stay out of flight files and surveyed control.</small>`;
}

export function fieldBrief(r:FieldReport|null,targets:Target[]){
  return `<h2>Photo coverage</h2><b>${r?.acquisition.camera??'Camera unspecified'}</b>${flightEstimate(r,'m')}
    <h2>Proposed field targets</h2>${targetRows(targets,r,true)}
    <p>☐ Verify permission and safely distribute high-contrast targets around the site and interior. Photograph each center and ID. Reserve checks before fitting.</p>
    <p>☐ Record CRS, realization, epoch, height reference, geoid, units and pole height. Verify a known mark before and after observations. Reoccupy independently.</p>
    <p>☐ Without a rover, tape several horizontal distances between marks. These test local scale only. Keep phone positions for scouting.</p>
    <p>☐ Check focus, shutter, image dimensions, missed frames and coverage before leaving. Copy the originals twice.</p>`;
}
