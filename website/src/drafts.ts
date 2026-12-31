import { $, download, esc } from '../../web/src/workspace';
import { icon } from '../../web/src/icons';
import { backup, desktopDraft, fromFile, type Plan } from './survey.ts';
import { type Entry, type Origin, type Store, erase, list, locationOf, save, username } from './library.ts';
import { ask, lock, message, notice, openAccount, sheet } from './ui.ts';

export type Editor={
  read:()=>Plan;
  replace:(p:Plan,source:Origin|null)=>Promise<boolean>;
  saved:(p:Plan,source:Origin)=>void;
  deleted:(source:Origin)=>void;
  origin:()=>Origin|null;
};
function owner(store:Store){return store==='device'?'This device':username()?'Account · '+username():'Account';}
const title=(store:Store)=>store==='device'?'Save on this device':'Save to account';
function sourceInfo(store:Store,p:Plan){
  if(store==='device')return 'This browser profile can open the draft, even after you sign out. Download a file to keep a separate backup.';
  return 'Supabase will store the draft name, dimensions and camera settings'+(p.boundary.length?
    ' and your exact boundary coordinates. Only save sites you have permission to store online.':'. This sketch has no geographic coordinates.');
}
function fileName(p:Plan){return p.name.replace(/[^\p{L}\p{N} _-]/gu,'').trim().slice(0,60)||'Survey';}
export async function readFile(file:File){
  if(file.size>256000)throw Error('Choose a file under 256 KB.');
  return new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
}
function exportWeb(p:Plan){download(fileName(p)+'.odp-web.json',backup(p),'application/json');}

export function saveDialog(editor:Editor,store?:Store){
  let plan:Plan;
  try{plan=editor.read();}catch(e){notice(message(e),true);return;}
  let original=editor.origin();
  let where=store??original?.store??'device';
  const dialog=sheet('Save draft',`<p class="draft-label">${esc(plan.name)}</p>
    <div class="segments"><button data-to="device">This device</button><button data-to="account">Account</button></div>
    <div id="destination"></div><p role="alert" class="error"></p>`);
  const fail=(reason:string)=>dialog.querySelector('.error')!.textContent=reason;
  function render(){
    const update=original?.store===where;
    fail('');
    dialog.querySelectorAll<HTMLButtonElement>('[data-to]').forEach(btn=>{
      btn.setAttribute('aria-pressed',String(btn.dataset.to===where));
      btn.onclick=()=>{where=btn.dataset.to as Store;render();};
    });
    const block=$('destination');
    if(where==='account'&&!username()){
      block.innerHTML=`<p>Sign in to save on one device and open on another. Nothing is uploaded until you choose Save to account.</p>
        <button id="use-account" class="primary wide">Sign in or create account</button>`;
      $('use-account').onclick=()=>openAccount(render);
      return;
    }
    block.innerHTML=`<p>${esc(sourceInfo(where,plan))}</p>
      <div class="actions">${update?'<button id="save-copy">Save a new copy</button>':''}
      <button id="commit-draft" class="primary">${title(where)}</button></div>`;
    $('commit-draft').onclick=()=>void commit(update?original:null);
    if(update)$('save-copy').onclick=()=>void commit(null);
  }
  async function commit(prev:Origin|null){
    lock(dialog,true);fail('');
    try{
      const result=await save(where,prev,plan);
      editor.saved(result.plan,locationOf(result,where));
      dialog.close();
      notice('Saved to '+owner(where)+'.');
    }catch(e){
      if(where==='account'&&!username()){
        original=editor.origin();
        render();
      }
      fail(message(e));
    }
    finally{lock(dialog,false);}
  }
  render();
}
export function libraryDialog(editor:Editor,store?:Store){
  let where=store??editor.origin()?.store??'device';
  const dialog=sheet('Saved drafts',`<div class="segments"><button data-list="device">This device</button><button data-list="account">Account</button></div>
    <p id="list-tip"></p><div id="draft-list" aria-live="polite"></div><p class="error" role="alert"></p>
    <div class="actions"><button id="import-web">Open draft file…</button><input type="file" hidden id="draft-in" accept=".json"></div>`,'files-sheet');
  const area=$('draft-list'),tip=$('list-tip');
  const fail=(reason:string)=>dialog.querySelector('.error')!.textContent=reason;
  let generation=0;
  function ready(){
    tip.textContent='Sign in to open your saved account drafts.';
    area.innerHTML='<button class="primary wide">Sign in or create account</button>';
    area.querySelector('button')!.onclick=()=>openAccount(()=>void render());
  }
  async function render(){
    const request=++generation;fail('');
    dialog.querySelectorAll<HTMLButtonElement>('[data-list]').forEach(btn=>{
      btn.setAttribute('aria-pressed',String(btn.dataset.list===where));
      btn.onclick=()=>{where=btn.dataset.list as Store;void render();};
    });
    if(where==='account'&&!username()){ready();return;}
    area.textContent='Opening drafts…';
    tip.textContent=where==='device'?'Available in this browser profile. Download a file before clearing browser data.':'Available to '+username()+' on any device. Saving a change updates that draft online.';
    try{
      const {items,unreadable}=await list(where);
      if(!dialog.open||request!==generation)return;
      area.textContent=items.length?'':'No drafts here yet. Use Save in the planner to keep a sketch.';
      if(unreadable)fail('Some drafts use a format this version cannot read. They remain in the library.');
      for(const row of items)renderRow(row,where);
    }catch(e){
      if(!dialog.open||request!==generation)return;
      area.replaceChildren();
      if(where==='account'&&!username())ready();
      fail(message(e));
    }
  }
  function renderRow(row:Entry,store:Store){
    const block=document.createElement('div'), p=row.plan;
    const origin=locationOf(row,store);
    const shape=p.boundary.length?`${p.boundary.length} corners`:`${p.width} × ${p.depth} m`;
    block.className='draft-item';
    block.innerHTML=`<button class="open-file"><b>${esc(p.name)}</b><small>${esc(shape)} · ${esc(new Date(row.updated_at).toLocaleString())}</small></button>
      <button class="get-file" aria-label="Download copy of ${esc(p.name)}">${icon('export')}</button>
      <button class="del-file" aria-label="Delete ${esc(p.name)}">Delete</button>`;
    block.querySelector<HTMLButtonElement>('.open-file')!.onclick=async()=>{
      if(await editor.replace(p,origin))dialog.close();
    };
    block.querySelector<HTMLButtonElement>('.get-file')!.onclick=()=>exportWeb(p);
    block.querySelector<HTMLButtonElement>('.del-file')!.onclick=async()=>{
      if(!await ask('Delete this draft?',`Remove “${p.name}” from ${owner(store)}? Any downloaded copies will remain.`,'Delete draft',true))return;
      lock(dialog,true);
      try{await erase(origin);editor.deleted(origin);await render();}
      catch(e){
        if(store==='account'&&!username())ready();
        fail(message(e));
      }finally{lock(dialog,false);}
    };
    area.append(block);
  }
  const picker=$<HTMLInputElement>('draft-in');
  $('import-web').onclick=()=>picker.click();
  picker.onchange=async()=>{
    const file=picker.files?.[0];picker.value='';
    if(!file)return;
    try{
      const p=fromFile(await readFile(file));
      if(dialog.open&&await editor.replace(p,null))dialog.close();
    }catch(e){fail(message(e));}
  };
  void render();
}

export function exportDialog(editor:Editor,print:()=>void){
  let p:Plan;
  try{p=editor.read();}catch(e){notice(message(e),true);return;}
  const dialog=sheet('Export a sketch',`
    <p><b>${esc(p.name)}</b>${p.boundary.length?' includes private geographic coordinates.':' has dimensions only.'}</p>
    <button id="out-file" class="wide primary">${icon('export')} Download web draft</button>
    <p>Keep a private backup. Reopen it here with Saved drafts → Open draft file.</p>
    <button id="out-desktop" class="wide" ${p.boundary.length?'':'disabled'}>${icon('plan')} Download desktop project</button>
    <p>${p.boundary.length?'Open the .odp.json file in Plan on desktop. It contains a boundary and settings with no waypoints. Set takeoff and verify terrain, profile and route. Connecting turns can require splitting complex sites at the 10,000 waypoint limit.':'For a desktop project, draw a geographic boundary or import an outline first.'}</p>
    <button id="out-print" class="wide">${icon('records')} Print or save PDF</button>
    <p>Print the diagram, assumptions and estimates for planning.</p>
    <div class="error" role="alert"></div>`,'export-sheet');
  $('out-file').onclick=()=>exportWeb(p);
  $('out-desktop').onclick=()=>{
    try{
      download(fileName(p)+'.odp.json',JSON.stringify(desktopDraft(p),null,2),'application/json');
    }catch(e){dialog.querySelector('.error')!.textContent=message(e);}
  };
  $('out-print').onclick=()=>{dialog.close();print();};
}
