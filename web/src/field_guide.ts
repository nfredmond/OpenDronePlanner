import manual from '../../docs/FIELD_GUIDE.html?raw';
import {icon} from './icons';
import {download,esc,options} from './workspace';
import './field_guide.css';

function currentTopic(){
 const mode=document.getElementById('app')?.dataset.workflow;
 if(mode==='fly')return 'export';
 if(mode==='process'){
   if(document.getElementById('field-layout'))return 'receiver';
   if(document.getElementById('spacing-review'))return 'spacing';
   return document.querySelector('[data-stage=control][aria-pressed=true]')?'control':'process';
 }
 if(mode==='analyze'){
   if(document.getElementById('ship-review'))return 'handoff';
   if(document.getElementById('check-reviewer'))return 'delivery';
   return document.getElementById('map-product')?'analysis':'start';
 }
 return 'capture';
}

export function openFieldGuide(){
 // The printable guide is static, bundled with the application. Never insert
 // project HTML here or send a site location to an external help service.
 const doc=new DOMParser().parseFromString(manual,'text/html');
 const sheets=Array.from(doc.querySelectorAll<HTMLElement>('section.guide-sheet'));
 const dialog=document.createElement('dialog');
 dialog.className='field-guide';
 dialog.setAttribute('aria-labelledby','guide-title');
 const names:[string,string][]=sheets.map((sheet,index)=>[sheet.id,`${String(index+1).padStart(2,'0')}  ${sheet.dataset.title}`]);
 dialog.innerHTML=`<header>${icon('book',20)}<h2 id="guide-title">Field guide</h2>
   <button id="guide-save" title="Save all pages for offline reading or printing">${icon('export',15)}Save HTML</button>
   <button id="guide-close" aria-label="Close field guide">${icon('close',19)}</button></header>
   <div class="guide-body"><nav aria-label="Field guide topics">${sheets.map((s,i)=>`<button data-guide-for="${s.id}"><span>${String(i+1).padStart(2,'0')}</span>${esc(s.dataset.title)}</button>`).join('')}</nav>
   <select aria-label="Field guide topic" id="guide-topic">${options(names)}</select>
   <article tabindex="0" aria-labelledby="guide-heading"></article></div>
   <footer><button id="guide-back">${icon('arrow',15)}Previous</button><span role="status"></span>
   <button id="guide-next">Next${icon('arrow',15)}</button></footer>`;
 const el=<T extends HTMLElement=HTMLButtonElement>(selector:string)=>dialog.querySelector<T>(selector)!;
 const panel=el<HTMLElement>('article'),select=el<HTMLSelectElement>('#guide-topic');
 const topics=dialog.querySelectorAll<HTMLButtonElement>('[data-guide-for]');
 const previous=el('#guide-back'),next=el('#guide-next');
 let at=0;
 function show(id:string){
   at=Math.max(0,sheets.findIndex(s=>s.id===id));
   const sheet=sheets[at].cloneNode(true) as HTMLElement;
   sheet.removeAttribute('id');
   sheet.querySelector('h2')!.id='guide-heading';
   // Keep the in-app reader entirely offline, even in the native web view.
   const sources=sheet.querySelectorAll('a');
   for(const link of sources)link.replaceWith(document.createTextNode(link.textContent||''));
   if(sources.length){
     const note=document.createElement('p');
     note.textContent='Save the HTML guide to open the source links in a browser.';
     sheet.append(note);
   }
   panel.replaceChildren(sheet);
   panel.scrollTop=0;
   select.value=sheets[at].id;
   topics.forEach((b,i)=>i===at?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'));
   if(dialog.open)topics[at].scrollIntoView({block:'nearest'});
   previous.disabled=!at;next.disabled=at===sheets.length-1;
   el('footer span').textContent=`${at+1} of ${sheets.length}`;
 }
 for(const b of topics)b.onclick=()=>show(b.dataset.guideFor!);
 select.onchange=()=>show(select.value);
 const turn=(step:number)=>{
   if(!sheets[at+step])return;
   show(sheets[at+step].id);
   if(document.activeElement===document.body||!dialog.contains(document.activeElement))panel.focus();
 };
 previous.onclick=()=>turn(-1);
 next.onclick=()=>turn(1);
 dialog.onkeydown=e=>{
   if(e.target===select||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey)return;
   if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
     e.preventDefault();turn(e.key==='ArrowRight'?1:-1);
   }
 };
 el('#guide-save').onclick=()=>download('OpenDronePlanner-field-guide.html',manual,'text/html;charset=utf-8');
 el('#guide-close').onclick=()=>dialog.close();
 dialog.onclose=()=>dialog.remove();
 dialog.append(doc.querySelector('style[data-guide]')!);
 document.body.append(dialog);
 show(currentTopic());
 dialog.showModal();
 panel.focus({preventScroll:true});
}
