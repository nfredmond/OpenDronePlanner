import './site.css';
import { $, type Api } from '../../web/src/workspace';
import { icon } from '../../web/src/icons';
import { accountChanged, message, notice, openAccount, sheet, showPrivacy } from './ui.ts';
import { rehearse } from './rehearsal.ts';
import { phoneVisit } from './visits.ts';

declare const __BETA_VERSION__:string;
const beta='v'+__BETA_VERSION__;
const releases='https://github.com/nfredmond/OpenDronePlanner/releases';
function installerLinks(){
  $('release-label').textContent='Desktop '+__BETA_VERSION__;
  $<HTMLAnchorElement>('notes').href=releases+'/tag/'+beta;
  const base=releases+'/download/'+beta+'/';
  $<HTMLAnchorElement>('hashes').href=base+'SHA256SUMS.txt';
  $<HTMLAnchorElement>('evidence').href=base+'native-launch-evidence.zip';
  const win='<path fill="currentColor" d="m1 4 9-1v8H1zm11-1.25 11-1.5V11H12zM1 13h9v8l-9-1zm11 0h11v9.75l-11-1.5z"/>';
  const mac='<path fill="currentColor" d="M15 4c1-1.2 1.5-2.5 1.4-4-1.6.1-3 .9-4 2.1C11.5 3.2 11 4.4 11 5.8c1.6.1 3-.6 4-1.8ZM20.8 8.3c-2.2-3-5.3-2.9-6.8-2.2-.9.3-1.8.8-2.5.8-1.3 0-2.5-1.1-4.5-.9C3 6.4 1 10.1 1.6 14.1c.7 4.7 4.1 9.9 6.6 9.3 1.1-.2 2-1 3.6-1s2.9.9 4.1.9c2.1 0 4.6-3.7 5.6-6.5-4.4-1.5-4.9-6-.7-8.5Z"/>';
  const linux='<g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="1.5" y="3.5" width="21" height="17" rx="2"/><path d="m6 9 3 3-3 3m6 0h5"/></g>';
  const packages=[
    ['Windows','Windows 10 or 11 · x64 · EXE','Windows-x64-Setup.exe',win],
    ['Mac · Apple silicon','M-series · ARM64 · DMG','macOS-arm64.dmg',mac],
    ['Mac · Intel','Intel processor · x64 · DMG','macOS-x64.dmg',mac],
    ['Linux','Ubuntu 24.04+ or compatible Debian · x64 · DEB','Linux-x64.deb',linux],
  ];
  $('packages').innerHTML=packages.map(([name,spec,file,svg])=>`<a class="package" href="${base}OpenDronePlanner-${file}">
    <svg viewBox="0 0 24 24" aria-hidden="true">${svg}</svg><span><b>${name}</b><small>${spec}</small></span>${icon('export',20)}</a>`).join('');
}
function comparison(){
  const range=$<HTMLInputElement>('split');
  function update(){
    const value=range.valueAsNumber;
    $('relief').style.setProperty('--split',value+'%');
    range.setAttribute('aria-valuetext',`${value}% aerial, ${100-value}% elevation`);
  }
  range.oninput=update;
  document.querySelectorAll<HTMLButtonElement>('[data-split]').forEach(btn=>btn.onclick=()=>{
    range.value=range.value===btn.dataset.split?'58':btn.dataset.split!;update();
  });
  update();
}
async function yardImage(){
  const response=await fetch('/synthetic-yard.jpg');
  if(!response.ok)throw Error('Could not load the synthetic example. Please try again.');
  const bytes=new Uint8Array(await response.arrayBuffer());
  let raw='';
  for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(raw);
}
const local:Api=async<T>(path:string,body?:unknown)=>{
  if(path==='phone'){
    return phoneVisit(body as Parameters<typeof phoneVisit>[0]) as T;
  }
  if(path==='coverage/practice'){
    const p=body as Parameters<typeof rehearse>[0];
    return rehearse(p,p.image?await yardImage():'') as T;
  }
  throw Error('Only the local field tools are available in the browser.');
};
async function tool(which:string){
  if(which==='privacy')return showPrivacy();
  if(which==='measure')return (await import('./measure.ts')).openMeasurement();
  if(which==='phone'){
    const {phoneDialog}=await import('../../web/src/phone');
    if($('visit-run'))return;
    phoneDialog((title,html)=>{
      const dialog=sheet(title,html,'scout');
      const link=document.createElement('a');
      link.href='/logger.html';link.target='_blank';link.rel='noopener';link.textContent='Open phone logger in a new tab ↗';
      dialog.querySelector('.phone-scout details')!.before(link);
    },local);
  }
  if(which==='practice'){
    const {flightPractice}=await import('../../web/src/coverage_review');
    if(!$('coverage-dialog'))flightPractice(local);
  }
}
function nav(){
  const menu=$('menu');
  const dismiss=()=>menu.setAttribute('aria-expanded','false');
  menu.onclick=()=>menu.setAttribute('aria-expanded',String(menu.getAttribute('aria-expanded')!=='true'));
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&menu.getAttribute('aria-expanded')==='true'){dismiss();menu.focus();}
  });
  document.addEventListener('click',e=>{
    const target=e.target as Element;
    if(!menu.contains(target))dismiss();
    const action=target.closest<HTMLElement>('[data-action]')?.dataset.action;
    if(action)void tool(action).catch(error=>notice(message(error),true));
  });
  $('account').onclick=()=>openAccount();
  window.addEventListener('odp-expired',()=>accountChanged(true));
  accountChanged();
}
let studio:Promise<typeof import('./studio')>|undefined;
async function route(){
  const route=location.hash.slice(1), show=route==='plan';
  if(route==='content')return;
  if(document.querySelector('dialog[open]'))document.querySelectorAll<HTMLDialogElement>('dialog[open]').forEach(d=>{
    if(!d.hasAttribute('aria-busy'))d.close();
  });
  if(show){
    studio??=import('./studio');
    try{(await studio).mount();}
    catch(e){studio=undefined;notice(message(e),true);return;}
    if(location.hash!=='#plan')return;
  }
  $('landing').hidden=$('footer').hidden=show;
  $('studio').hidden=!show;
  document.body.classList.toggle('planning',show);
  const planner=$('nav-planner');
  if(show)planner.setAttribute('aria-current','page');else planner.removeAttribute('aria-current');
  document.title=show?'Survey planner | OpenDronePlanner':'OpenDronePlanner | Free drone mapping and flight planning';
  if(route==='phone'||route==='practice'||route==='measure'){
    $('tools').scrollIntoView();
    history.replaceState(null,'','#tools');
    await tool(route);return;
  }
  if(!show&&(route==='tools'||route==='downloads'))$(route).scrollIntoView();
  else window.scrollTo(0,0);
}
document.querySelectorAll<HTMLElement>('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon!,19));
installerLinks();comparison();nav();
window.addEventListener('hashchange',()=>void route().catch(e=>notice(message(e),true)));
window.addEventListener('odp-library',async()=>{
  if(location.hash!=='#plan') {
    history.pushState(null,'','#plan');
    await route();
  }
  (await studio)?.openLibrary('account');
});
void route().catch(e=>notice(message(e),true));
