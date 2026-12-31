/** A controller is read only until the pilot confirms a specific replacement or restore. */
import {$, count, esc, numberText, type Api} from './workspace';
import './controller.css';

export type Profile={aircraft:string;sub:string|null;name:string;namespace:string;config:string};
export type Support='windows'|'kde'|'missing'|'unsupported'|'offline';
type Job=<T>(path:string,body:unknown,label:string)=>Promise<T>;
type Confirm=(title:string,message:string,action:string)=>Promise<boolean>;
type Slot={id:string;device:string;storage:string;folder:string;added:boolean};
type Sketch={eastNorthM:[number,number][];lengthM:number};
type Detail={id:string;review:string;name:string;first:[number,number];waypoints:number;aircraft:string;sub:string|null;finish:string;sketch:Sketch|null};
type Backup={id:string;device:string;storage:string;folder:string;pending:boolean};
const emptyScan={
 'no-device':'Windows found no supported DJI USB device. Connect one unlocked controller with a USB data cable and select File transfer.',
 'no-storage':'DJI device detected. Windows cannot see its storage. Unlock the controller, select File transfer and check again.',
 'no-folder':'Storage detected. Windows cannot see the DJI Fly waypoint folder. Save a waypoint flight on the controller, close the route and check again. Some controllers hide this folder.',
 'no-flight':'DJI Fly folder found. No matching KMZ was visible. Save a dedicated waypoint flight in DJI Fly, close the route and check again.',
};
type Result={state:'choose'|'review'|'ready'|'changed'|'missing'|'recovery';slots:Slot[];detail?:Detail;backup?:Backup|null;emptyReason?:keyof typeof emptyScan};
type Mission={name:string;profile:Profile|null;points:unknown[];sourceOriginal?:string};
type Context={
  api:Api; job:Job; confirm:Confirm;
  mission:()=>Mission; load:(profile:Profile)=>Promise<void>;
  blocked:()=>boolean; notify:(message:string,error?:boolean)=>void;
};

const short=(folder:string)=>folder.slice(0,8)+'…'+folder.slice(-6);
const disabled=(condition:boolean)=>condition?'disabled':'';

function sketch(detail:Detail){
 const route=detail.sketch;
 if(!route)return '<small>No route sketch for this file. Check the saved flight in DJI Fly.</small>';
 const east=route.eastNorthM.map(p=>p[0]), north=route.eastNorthM.map(p=>p[1]);
 const left=Math.min(...east), right=Math.max(...east), top=Math.max(...north), bottom=Math.min(...north);
 const scale=Math.min(208/(right-left),88/(top-bottom));
 const points=route.eastNorthM.map(([x,y])=>[
   (114+(x-(left+right)/2)*scale).toFixed(2),(56-(y-(top+bottom)/2)*scale).toFixed(2)
 ]);
 const [x,y]=points[0], [lastX,lastY]=points[points.length-1];
 const length=route.lengthM>=1000?numberText(route.lengthM/1000,2)+' km':numberText(route.lengthM,1)+' m';
 return `<figure class="usb-sketch">
   <svg viewBox="0 0 254 112" role="img" aria-label="Saved flight, north up. Circle at the first waypoint, square at the last.">
     <path d="M0 28H254M0 56H254M0 84H254M57 0V112M114 0V112M171 0V112M228 0V112" stroke="#dce9ea"/>
     <text x="240" y="15" text-anchor="middle" font-size="11" font-weight="700" fill="#18394a">N</text>
     <path d="M240 19l5 14-5-3-5 3z" fill="#18394a"/>
     <polyline points="${points.map(p=>p.join(',')).join(' ')}" fill="none" stroke="#00695e" stroke-width="2" stroke-linejoin="round"/>
     <rect x="${Number(lastX)-5.5}" y="${Number(lastY)-5.5}" width="11" height="11" fill="#163b50" stroke="white"/>
     <circle cx="${x}" cy="${y}" r="4" fill="#cf5b15" stroke="white" stroke-width="1.5"/>
   </svg>
   <figcaption><span>● Start</span><span>■ End</span><span>Path · ${length}</span></figcaption>
 </figure>`;
}

export function controllerPanel(ctx:Context){
 let support:Support='offline';
 let result:Result|undefined;
 let busy='', message='', error='';
 const selected=()=>result?.slots.find(s=>s.id===result?.detail?.id);
 const available=()=>support==='windows'||support==='kde';

 function intro(){
   if(support==='offline')return 'Controller access is off in this session.';
   if(support==='unsupported')return 'This platform supports KMZ export. Direct USB transfer needs Windows or Linux with KDE.';
   if(support==='missing')return 'The Windows USB helper is missing. You can still export a KMZ.';
   if(result?.state==='recovery')return 'An earlier transfer is unfinished. Keep this flight unused until its original is verified.';
   if(result?.state==='ready')return 'Close the route in DJI Fly. Keep USB connected until the copy is verified.';
   if(result?.emptyReason&&!result.slots.length)
     return emptyScan[result.emptyReason]+(result.state==='missing'?' Your saved choice is unchanged. No other flight will be used.':'');
   if(result?.state==='missing')return 'The remembered flight was not found. Reconnect the same controller and storage. No other flight will be used.';
   if(result?.state==='changed')return 'This flight changed outside the planner. Review it in DJI Fly. To use it again, forget the choice and confirm it again.';
   if(result&&!result.slots.length)return 'No saved flight found. Use a USB data cable, unlock the controller and select File transfer. Save a waypoint flight in DJI Fly, close the route and check again.';
   if(result)return 'Need a new placeholder? Save one waypoint flight in DJI Fly, close the route and check again. Look for “New since last check”.';
   return 'Connect one unlocked controller and choose USB file transfer. Set aside a waypoint flight in DJI Fly that you can replace. Checking the controller only reads files.';
 }

 function choices(){
   if(!result?.slots.length||!['choose','review'].includes(result.state))return '';
   const rows=[...result.slots].sort((a,b)=>Number(b.added)-Number(a.added));
   return `<h3>${esc(rows[0].device)} · ${count(rows.length,'saved flight')}</h3>
     <div class="usb-choices" aria-label="Saved flights">${rows.map(s=>`
       <button data-usb-slot="${esc(s.id)}" aria-pressed="${s.id===result?.detail?.id}">
         ${s.added?'<strong>New since last check</strong>':''}
         <span>Inspect · ${esc(s.storage)}</span><small>${esc(s.folder)}</small>
       </button>`).join('')}</div>`;
 }

 function summary(){
   const slot=selected(), d=result?.detail;
   if(!slot||!d)return '';
   const ready=result!.state==='ready';
   return `<section class="usb-summary" aria-label="Selected flight">
     <b>${ready?'Remembered flight':'Saved flight'} · ${esc(d.name||'Untitled')}</b>
     <span>${esc(slot.device)} · ${esc(slot.storage)}</span>
     <span>${count(d.waypoints,'waypoint')} · Aircraft ${esc(d.aircraft)}${d.sub===null?'':' / '+esc(d.sub)}</span>
     ${sketch(d)}
     <span>First point · Lat ${d.first[0].toFixed(6)}, Lon ${d.first[1].toFixed(6)}</span>
     <small>${esc(slot.folder)}.kmz</small>
    </section>
    ${result!.state==='review'?`<p>Match the waypoint count and first point to the flight you set aside. Remembering it saves the choice on this computer.</p>
      <button class="primary wide" id="remember-slot">Remember this flight</button>`:''}`;
 }

 function body(){
   const ready=result?.state==='ready';
   const m=ctx.mission(), backup=result?.backup;
   const different=ready&&!!m.profile&&!!result?.detail&&(m.profile.aircraft!==result.detail.aircraft||
     (m.profile.sub??null)!==result.detail.sub);
   return `<fieldset class="usb-body" ${disabled(!!busy||!available())}>
    ${support==='windows'?'<span class="usb-experimental">Windows USB · Experimental</span>':''}
    <p id="usb-guidance" aria-live="polite">${intro()}</p>
    <button id="controller" class="wide" ${disabled(!available())}>${result?'Check again':'Check connected controller'}</button>
    <div id="controller-status" role="status" class="${error?'hint error':busy||message?'hint':''}">${esc(busy||error||message)}</div>
    ${choices()}${summary()}
    ${ready?`<button id="controller-profile" class="wide">${m.profile?'Reload':'Use'} aircraft profile from this flight</button>
      <p>${different?'The current profile is for a different aircraft. Check which aircraft saved this flight before changing the profile.':!m.profile?'Load the profile to export your route. Your planned waypoints stay in place.':ctx.blocked()?'Resolve the route checks above before sending a plan.':'Confirm which flight to replace before sending. Inspect the result in DJI Fly before takeoff.'}</p>`:''}
    <button id="send-plan" class="primary wide" ${disabled(!ready||different||ctx.blocked())}>Send this planned mission</button>
    ${m.sourceOriginal?`<button id="send-original" class="wide" ${disabled(!ready)}>Send original imported KMZ unchanged</button>`:''}
    ${backup?`<div class="subtle">Backup for ${esc(backup.device)} · ${esc(short(backup.folder))}</div>`:''}
    <button id="restore" class="wide" ${disabled(!backup)}>Restore previous flight</button>
    <button id="reset-slot" class="wide" ${disabled(!result||result.state==='recovery'||result.state==='choose')}>Forget saved flight choice</button>
    ${support==='windows'?'<small>Tested with simulated storage. Some controllers restrict file access. A verified copy cannot confirm aircraft acceptance.</small>':''}
    </fieldset>`;
 }

 function paint(){
   const host=$('usb-content');
   if(host){
     host.innerHTML=body();
     bind();
   }
 }
 async function run(label:string,task:()=>Promise<void>){
   if(busy)return;
   busy=label;message=error='';paint();
   try{await task();}
   catch(e){
     error=e instanceof Error?e.message:String(e);
     result=undefined;
     ctx.notify(error,true);
   }finally{
     busy='';paint();
     if(error)$('controller-status')?.scrollIntoView({block:'nearest'});
   }
 }
 async function scan(){
   result=await ctx.job<Result>('controller',{},'Looking for DJI Fly waypoint flights…');
 }
 async function refreshAfterCopy(){
   ctx.notify(message);
   result=undefined;
   try{await scan();}
   catch{
     // The copy already passed readback. A later discovery failure cannot undo it.
     throw Error(message+' The follow-up scan failed. Check the controller again before another transfer.');
   }
 }
 async function inspect(slot:string){
   const details=await ctx.job<Omit<Result,'slots'>>('controller',{slot},'Reading the selected flight…');
   result={...result!,...details};
 }
 async function pair(){
   const target=selected()!, detail=result!.detail!;
   const text=`Remember ${detail.name||'the selected flight'} (${target.folder}.kmz) on ${target.device} · ${target.storage}? Only this flight can be replaced on future sends. Nothing will be copied now.`;
   if(!await ctx.confirm('Remember this saved flight?',text,'Remember flight'))return;
   await run('Verifying your choice…',async()=>{
     const update=await ctx.job<Pick<Result,'state'|'backup'>>('remember-slot',{review:detail.review},'Verifying the saved flight…');
     result={...result!,...update};
     message='Flight remembered on this computer. No file was replaced.';
   });
 }
 async function profile(){
   const review=result!.detail!.review;
   const initial=ctx.mission();
   if(initial.profile&&!await ctx.confirm('Change aircraft profile?','Use the profile from the remembered DJI Fly flight. Your waypoints stay in place.','Use profile'))return;
   await run('Reading the aircraft profile…',async()=>{
     const loaded=await ctx.job<Profile>('controller-profile',{review},'Reading the DJI aircraft profile…');
     if(initial!==ctx.mission())throw Error('You opened another mission. Check the controller again for that route.');
     await ctx.load(loaded);
     message='Aircraft profile loaded. Your route is unchanged.';
     ctx.notify(message);
   });
 }
 async function send(original:boolean){
   const slot=selected()!, detail=result!.detail!, mission=structuredClone(ctx.mission());
   const source=original?'the original imported KMZ, without any planner edits':`“${mission.name}” (${count(mission.points.length,'waypoint')})`;
   const text=`Replace “${detail.name||'Untitled'}” (${slot.folder}.kmz) on ${slot.device} · ${slot.storage} with ${source}? The original will be backed up first. Keep USB connected and leave DJI Fly closed until verification finishes.`;
   if(!await ctx.confirm('Replace this saved flight?',text,'Back up & send'))return;
   await run('Backing up and checking the copy…',async()=>{
     const response=await ctx.job<{status:string;waypoints:number;warning?:string}>('transfer',
       {review:detail.review,mission,original},'Keep USB connected. Backing up and verifying the controller file…');
     message=response.status==='unchanged'?'The exact KMZ is already on the controller.':
       `KMZ copy verified · ${count(response.waypoints,'waypoint')}. Check the flight in DJI Fly before takeoff.`;
     if(response.warning)message+=' '+response.warning;
     await refreshAfterCopy();
   });
 }
 async function restore(){
   const backup=result!.backup!;
   const text=`Restore the backed-up contents of ${backup.folder}.kmz on ${backup.device} · ${backup.storage}? Keep USB connected. Check this flight again in DJI Fly before use.`;
   if(!await ctx.confirm('Restore this saved flight?',text,'Restore backup'))return;
   await run('Restoring the verified backup…',async()=>{
     const outcome=await ctx.job<{warning?:string}>('restore',{backup:backup.id},'Restoring and verifying the previous flight…');
     message='Previous flight restored and verified.'+(outcome.warning?' '+outcome.warning:'');
     await refreshAfterCopy();
   });
 }
 async function reset(){
   if(!await ctx.confirm('Forget this saved flight?','Your backups and controller files will stay in place. Choose and confirm a flight again before sending.','Forget choice'))return;
   await run('Forgetting the local choice…',async()=>{
     await ctx.api('reset-slot',{});
     result=undefined;
     message='Choice forgotten. Check the controller to select another flight.';
   });
 }
 function bind(){
   if(!$('usb-content'))return;
   const button=(id:string,fn:()=>Promise<void>)=>{
     const el=$(id);
     if(el)el.onclick=()=>{if(!busy)void fn().catch(e=>ctx.notify(String(e),true));};
   };
   button('controller',()=>run('Looking for saved flights…',scan));
   $('usb-content').querySelectorAll<HTMLButtonElement>('[data-usb-slot]').forEach(el=>{
     el.onclick=()=>void run('Reading the saved flight…',()=>inspect(el.dataset.usbSlot!)).then(()=>{
       $('remember-slot')?.focus();
     });
   });
   button('remember-slot',pair);
   button('controller-profile',profile);
   button('send-plan',()=>send(false));
   button('send-original',()=>send(true));
   button('restore',restore);
   button('reset-slot',reset);
   const jump=$('usb-jump');
   if(jump)jump.onclick=()=>{
     const panel=$<HTMLDetailsElement>('controller-panel');
     panel.open=true;panel.scrollIntoView({block:'start'});
     void run('Looking for saved flights…',scan);
   };
 }
 return {
   setSupport:(value:Support)=>{support=value;},
   jump:()=>available()?'<button id="usb-jump" class="wide">Find saved flight over USB</button>':'',
   html:()=>`<details id="controller-panel"><summary>Connected controller</summary><div id="usb-content">${body()}</div></details>`,
   bind,
 };
}
