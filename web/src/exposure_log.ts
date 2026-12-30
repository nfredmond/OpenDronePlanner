/** Compare the two clocks for the same exposures. This never replaces camera inputs. */
import {$,count,esc,numberText,options,type Api} from './workspace';

type Timing={
 file:string;events:number;photos:number;matched:number;pairs:number;
 seconds:number|null;cameraSeconds:number|null;speedMps:number|null;
 flags:Record<string,number>;withoutPhoto:number;withoutEvent:number;
 absent:number;wholeSeconds:number;
 missingPhotos:string[];missingEvents:string[];alertCount:number;
 alerts:{first:string;second:string;seconds:number}[];
};

export function timingPanel(files:string[]){
 if(!files.length)return '';
 return `<details id="exposure-timing"><summary>Check exposure timing · ${count(files.length,'MRK log')}</summary>
   <p>Compare the Phantom 4 RTK log with the photo clock. Choose the log whose prefix matches the JPEG filenames.</p>
   <div class="spacing-tools"><select id="exposure-file" aria-label="Exposure log">${options(files.map(f=>[f,f]))}</select>
    <button type="button" id="exposure-read">Check timing</button></div>
   <div id="exposure-result" aria-live="polite"></div>
 </details>`;
}

function results(r:Timing,inspectButton:(name:string)=>string){
 const metric=(label:string,value:string)=>`<div><b>${value}</b><span>${label}</span></div>`;
 const flags=Object.entries(r.flags).map(([k,n])=>esc(k)+' × '+n).join(' · ');
 const examples=(rows:string[])=>rows.map(esc).join(', ');
 const photoPrecision=r.wholeSeconds===r.matched&&r.cameraSeconds!=null?(Number.isInteger(r.cameraSeconds)?0:1):3;
 return `<p><strong>Selected log · ${r.matched} of ${r.events} events matched</strong> · ${count(r.photos,'selected JPEG')} with this prefix.</p>
    ${r.pairs?`<div class="spacing-stats">
      ${metric('Log median',numberText(r.seconds,3)+' s')}
      ${metric('Photo clock median',numberText(r.cameraSeconds,photoPrecision)+' s')}
      ${metric('Median horizontal speed',numberText(r.speedMps)+' m/s')}
      ${metric('Adjacent pairs',r.pairs.toLocaleString())}
    </div>`:'<p>No adjacent matches. Check omitted photos and the log sequence.</p>'}
    ${r.absent?`<p class="event-note">${count(r.absent,'exposure number')} missing from both the log and the selected photos within this sequence.</p>`:''}
    ${r.withoutPhoto?`<p class="event-note">${count(r.withoutPhoto,'event')} without a selected photo. Check omissions and files such as ${examples(r.missingPhotos)}.</p>`:''}
    ${r.withoutEvent?`<p class="event-note">${count(r.withoutEvent,'selected photo')} without a log entry. Check ${examples(r.missingEvents)}.</p>`:''}
    ${r.alertCount?`<p class="event-note">${count(r.alertCount,'long log interval')} at least 1.8 times the median. ${r.alertCount>100?'Showing the longest 100.':''}</p>
    <div class="spacing-pairs">${r.alerts.map(row=>`<div><b>${numberText(row.seconds,3)} s</b>
      ${inspectButton(row.first)}${inspectButton(row.second)}</div>`).join('')}</div>`:''}
    <p>Only consecutive matches count. Speed uses straight-line GPS distance between photos and log time.
    Raw RTK flags · ${flags}. The two records can share errors. This check leaves processing inputs unchanged.</p>`;
}

export function bindTiming(api:Api,body:object,inspectButton:(name:string)=>string){
 const button=$<HTMLButtonElement>('exposure-read');
 if(!button)return;
 const file=$<HTMLSelectElement>('exposure-file'),panel=$('exposure-result');
 file.onchange=()=>panel.replaceChildren();
 button.onclick=async()=>{
   const name=file.value;
   button.disabled=file.disabled=true;
   panel.textContent='Checking filenames, positions and clocks…';
   try{
     const r=await api<Timing>('processing/exposure-log',{...body,file:name});
     if(panel.isConnected&&file.value===name&&r.file===name)panel.innerHTML=results(r,inspectButton);
   }catch(error){
     panel.innerHTML=`<p class="event-note" role="alert">${esc(error instanceof Error?error.message:'Could not read this log.')}</p>`;
   }finally{
     button.disabled=file.disabled=false;
     if(panel.isConnected&&panel.closest('details')?.open&&panel.getBoundingClientRect().bottom>window.innerHeight){
       panel.scrollIntoView({block:'nearest'});
     }
   }
 };
}
