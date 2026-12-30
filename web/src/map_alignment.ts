/** Inspect coincident features without registering either image or using survey coordinates. */
import {binary,cross,download,esc,numberText as n,PixelView,type Api,type XY} from './workspace';
import {type Alignment,type AlignmentMark,type Catalog,type Product} from './map_types';
import {layerTitle,report} from './alignment_report';
import {icon} from './icons';
import './map_alignment.css';

const sides=['a','b'] as const;
type Side=typeof sides[number];
type Feature={label:string;a?:AlignmentMark;b?:AlignmentMark};
type Saved={observation:Alignment;revision:string;catalog?:Catalog};
const message=(e:unknown)=>e instanceof Error?e.message:String(e);
const complete=(r:Feature)=>!!(r.a&&r.b&&r.label.trim());
const color={a:'#61f5e7',b:'#ffd261'};

function pane(side:Side,p:Product,reading:boolean){
 return `<section data-side="${side}" aria-label="Map ${side.toUpperCase()}">
  ${layerTitle(side.toUpperCase(),p)}
  <div class="pixel-view"></div>
  <div class="align-mark"><small></small><button data-center>Go to mark</button></div>
  ${reading?'':`<div class="align-refine"><button data-board>Refine checkerboard</button>
    <button data-ring>Refine ring</button><button data-clear>Clear</button></div>`}
  <p class="align-error" role="alert"></p></section>`;
}

export function alignmentDialog(api:Api,doc:Catalog,a:Product,b:Product,trigger:HTMLButtonElement,
                                onSaved:(r:Saved)=>void,saved?:Alignment){
 const dialog=document.createElement('dialog');
 dialog.className='studio map-alignment';
 dialog.setAttribute('aria-labelledby','align-title');
 document.body.append(dialog);
 const find=<T extends HTMLElement=HTMLElement>(s:string)=>dialog.querySelector<T>(s)!;
 const button=(s:string)=>find<HTMLButtonElement>(s);
 const products={a,b};
 const {id}=doc;
 let catalog=doc;
 const views=new Map<Side,PixelView>();
 let saving=false,dirty=false,index=0;
 let pairs:Feature[]=saved?.pairs||[{label:'Feature 1'}];
 const current=()=>pairs[index];
 function dispose(){
   views.forEach(view=>view.destroy());views.clear();
 }
 function dismiss(){
   if(!saving&&(!dirty||window.confirm('Discard this unsaved comparison? Both maps will stay unchanged.')))dialog.close();
 }
 dialog.oncancel=e=>{e.preventDefault();dismiss();};
 dialog.onclose=()=>{
   dispose();dialog.remove();
   if(trigger.isConnected)trigger.focus({preventScroll:true});
 };
 function render(heading:string,body:string,foot:string){
   dispose();
   dialog.innerHTML=`<header class="align-header">
     <div><small>PRIVATE · ${saved?'SAVED ALIGNMENT':'MAP COMPARISON'}</small>
       <h2 id="align-title" tabindex="-1">${esc(heading)}</h2></div>
     <button data-close aria-label="Close alignment">${icon('close',18)}</button></header>
     <div class="align-body">${body}</div>
     <footer class="align-footer">${foot}</footer>`;
   button('[data-close]').onclick=dismiss;
   if(!dialog.open)dialog.showModal();
   dialog.scrollTop=0;find('h2').focus({preventScroll:true});
 }
 function results(){
   const row=saved!;
   render(row.title,report(row),`<small>Saved locally · ${new Date(row.created).toLocaleString()}</small>
    <button data-json>${icon('export')}Private JSON</button>
    <button class="primary" data-review>Inspect marks${icon('arrow')}</button>`);
   button('[data-json]').onclick=()=>download('private-alignment-'+row.id.slice(0,8)+'.json',JSON.stringify(row,null,2),'application/json');
   button('[data-review]').onclick=inspect;
   dialog.querySelectorAll<HTMLButtonElement>('[data-inspect]').forEach(btn=>{
     const i=Number(btn.dataset.inspect),mark=find(`[data-vector="${i}"]`);
     const show=(on:boolean)=>{mark.classList.toggle('highlight',on);if(on)mark.parentNode?.appendChild(mark);};
     btn.onclick=()=>{index=i;inspect();};
     btn.onfocus=btn.onpointerenter=()=>show(true);
     btn.onblur=btn.onpointerleave=()=>show(false);
   });
 }
 const pending=new Map<Side,symbol>();
 function inspect(){
   const reading=!!saved;
   const fields=reading?'':`<label>Feature name<input data-name maxlength="60" autocomplete="off"></label>
     <button data-remove>Remove</button><button data-add>${icon('plus',15)}Add feature</button>`;
   render(reading?'Inspect marks':'Check alignment',
     `<div class="align-nav">
      <label>Shared feature<select data-feature></select></label>
      <div><button data-prev aria-label="Previous feature">${icon('arrow')}</button>
       <button data-next aria-label="Next feature">${icon('arrow')}</button></div>${fields}
       <label class="check"><input type="checkbox" data-marks checked>Show marks</label>
     </div>
     <p class="align-help" role="status"></p>
     <div class="align-panes">${pane('a',a,reading)}${pane('b',b,reading)}</div>
     ${reading?'':'<small>Optional refinement uses nearby image contrast. Check each suggested center before saving.</small>'}`,
     reading?`<small>Saved picks · read only</small><button data-back>Back to results</button>`:
      `<label>Comparison title<input maxlength="100" data-title value="Map alignment"></label>
       <button data-draft hidden>Private draft JSON</button>
       <div><small data-progress></small><small>Private · excluded from client reports</small></div>
       <button data-save class="primary">Save comparison</button>`);
   const select=find<HTMLSelectElement>('[data-feature]'),name=find<HTMLInputElement>('[data-name]');
   const marks=find<HTMLInputElement>('[data-marks]'),title=find<HTMLInputElement>('[data-title]');
   const help=find('.align-help');
   function note(text:string,error=false){
     help.textContent=text;help.classList.toggle('align-error',error);
   }
   function update(){
     const r=current();
     select.replaceChildren(...pairs.map((p,i)=>new Option(
       (i+1)+'. '+(p.label.trim()||'Unnamed')+' · '+(p.a&&p.b?'Both marked':p.a?'A only':p.b?'B only':'Unmarked'),String(i))));
     select.selectedIndex=index;
     button('[data-prev]').disabled=index===0;
     button('[data-next]').disabled=index===pairs.length-1;
     if(reading)return;
     button('[data-add]').disabled=pairs.length>=32||!complete(r);
     button('[data-remove]').disabled=pairs.length===1;
     const ready=pairs.filter(complete).length;
     find('[data-progress]').textContent=ready+' / '+pairs.length+' paired';
     button('[data-save]').disabled=saving||pending.size>0||!title.value.trim()||ready!==pairs.length||views.size!==2;
   }
   function paneElement<T extends HTMLElement=HTMLElement>(side:Side,s:string){
     return find<T>(`[data-side="${side}"] ${s}`);
   }
   function markStatus(side:Side){
     const p=current()[side],busy=pending.has(side);
     const item=(s:string)=>paneElement<HTMLButtonElement>(side,s);
     const method=p?.initialPixel?(p.pattern==='ring'||p.pickMethod==='ring-assisted'?'Ring':'Checkerboard')+' · '+n(p.shiftPx,2)+' px shift':'Manual';
     paneElement(side,'.align-mark small').textContent=busy?'Checking nearby pixels…':p?
       `${method} · X ${n(p.pixel[0],2)} · Y ${n(p.pixel[1],2)}`:'Choose a visible point';
     item('[data-center]').disabled=!p||!views.has(side);
     if(!reading){
       item('[data-clear]').disabled=!p;
       item('[data-board]').disabled=item('[data-ring]').disabled=!p||busy||!views.has(side);
       item('[data-board]').textContent=p?.initialPixel?'Restore first pick':'Refine checkerboard';
       item('[data-ring]').hidden=!!p?.initialPixel;
     }
     views.get(side)?.paint();
     update();
   }
   function focusMark(side:Side){
     const p=current()[side],view=views.get(side);
     if(!view)return;
     if(p)view.focus(p.pixel,Math.max(2,Math.min(6,view.size[0]/84,view.size[1]/80)));
     else view.fit();
   }
   function switchFeature(i:number){
     index=i;pending.clear();
     if(reading){
       const p=saved!.pairs[i];
       note(`A minus B · East ${n(p.eastM,3)} m · North ${n(p.northM,3)} m · Offset ${n(p.distanceM,3)} m`);
     }else{
       name.value=current().label;
       note('Pick the same fixed point on both maps. Click an overview to zoom in, then click again on the sharp image. Add a second feature to compare lengths.');
     }
     for(const side of sides){
       paneElement(side,'.align-error').textContent='';
       markStatus(side);focusMark(side);
     }
   }
   function setMark(side:Side,p?:AlignmentMark){
     if(saving||reading)return;
     dirty=true;pending.delete(side);current()[side]=p;
     paneElement(side,'.align-error').textContent='';
     marks.checked=true;views.forEach(v=>v.paint());
     note(current().a&&current().b?'Both marks are set. Check the centers, then add another feature or save.':
       'Mark this feature on both maps. Click a new location to replace a mark.');
     markStatus(side);
   }
   async function refine(side:Side,pattern:'checkerboard'|'ring'){
     const pick=current()[side];
     if(!pick||pending.has(side)||saving||reading)return;
     if(pick.initialPixel){setMark(side,{pixel:pick.initialPixel});return;}
     const ticket=Symbol();
     pending.set(side,ticket);
     const error=paneElement(side,'.align-error');error.textContent='';markStatus(side);
     const active=()=>dialog.open&&pending.get(side)===ticket&&current()[side]===pick;
     try{
       const result=await api<{pixel:XY;shiftPx:number}>('processing/maps/refine',
         {id,revision:catalog.revision,product:products[side].id,pixel:pick.pixel,pattern});
       if(active())setMark(side,{pixel:result.pixel,initialPixel:pick.pixel,pattern,shiftPx:result.shiftPx});
     }catch(e){
       if(active()){pending.delete(side);markStatus(side);error.textContent=message(e);}
     }
   }
   function openPane(side:Side){
     const layer=products[side],host=paneElement(side,'.pixel-view');
     const error=paneElement(side,'.align-error');
     const view=new PixelView(host,layer.width,layer.height,async(window,signal)=>{
       const request={id,product:layer.id,sha256:layer.sha256};
       if(!window){
         const verified=await api<{sha256:string}>('processing/maps/verify',request);
         if(verified.sha256!==layer.sha256)throw Error('The map changed. Reopen the workspace.');
       }
       return binary('maps/preview',{...request,window},signal);
     },'Map '+side.toUpperCase()+', '+layer.name,reading);
     views.set(side,view);
     view.onerror=e=>{
       if(views.get(side)!==view||!dialog.open)return;
       view.destroy();views.delete(side);pending.delete(side);
       error.textContent='';
       host.innerHTML=`<span role="alert">${esc(message(e))}</span><button data-retry>Retry map ${side.toUpperCase()}</button>`;
       paneElement(side,'[data-retry]').onclick=()=>{openPane(side);markStatus(side);focusMark(side);};
       markStatus(side);
     };
     view.draw=ctx=>{
       if(!view.loaded||!marks.checked)return;
       pairs.forEach((r,i)=>{
         if(r[side]&&i!==index){
           const [x,y]=view.screen(r[side]!.pixel);
           ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.fillStyle=color[side];ctx.fill();
           ctx.strokeStyle='#0e2330';ctx.lineWidth=1.5;ctx.stroke();
         }
       });
       const p=current()[side];
       if(p)cross(ctx,...view.screen(p.pixel),String(index+1),color[side]);
     };
     paneElement(side,'[data-center]').onclick=()=>focusMark(side);
     if(reading)return;
     view.pick=p=>{
       if(saving||views.get(side)!==view)return;
       const [x,y]=view.screen(p);
       if(x<0||y<0||x>=view.size[0]||y>=view.size[1])return;
       if(!view.nativeAt(p)){
         view.focus(p,Math.max(2,view.zoom,Math.max(...view.size)/1800));
         note('Zoomed in. Wait for the detailed image, then click the center. Arrow keys move the cursor. Enter places the mark.');
         return;
       }
       setMark(side,{pixel:p});
     };
     paneElement(side,'[data-board]').onclick=()=>void refine(side,'checkerboard');
     paneElement(side,'[data-ring]').onclick=()=>void refine(side,'ring');
     paneElement(side,'[data-clear]').onclick=()=>setMark(side);
   }
   sides.forEach(openPane);
   marks.onchange=()=>views.forEach(v=>v.paint());
   select.onchange=()=>switchFeature(select.selectedIndex);
   button('[data-prev]').onclick=()=>switchFeature(index-1);
   button('[data-next]').onclick=()=>switchFeature(index+1);
   switchFeature(index);
   if(reading){
     button('[data-back]').onclick=()=>{
       results();button(`[data-inspect="${index}"]`).focus();
     };
     return;
   }
   title.oninput=()=>{dirty=true;update();};
   name.oninput=()=>{dirty=true;current().label=name.value;update();};
   button('[data-add]').onclick=()=>{
     let k=pairs.length+1;
     while(pairs.some(p=>p.label==='Feature '+k))k++;
     pairs.push({label:'Feature '+k});dirty=true;
     switchFeature(pairs.length-1);name.select();
   };
   button('[data-remove]').onclick=()=>{
     if(!window.confirm('Remove this feature and both of its marks?'))return;
     pairs.splice(index,1);dirty=true;switchFeature(Math.min(index,pairs.length-1));
   };
   const draft=()=>({id,product:a.id,comparison:b.id,title:title.value,pairs});
   const backup=button('[data-draft]');
   backup.onclick=()=>download('private-alignment-draft.json',JSON.stringify({
     ...draft(),status:'Unsaved picks only',maps:[a,b].map(p=>({id:p.id,name:p.name,sha256:p.sha256}))
   },null,2),'application/json');
   let attempt:{requestId:string;content:string}|undefined;
   function finish(response:Saved){
     dirty=false;saving=false;
     saved=response.observation;pairs=saved.pairs;
     onSaved({...response,catalog});results();
   }
   button('[data-save]').onclick=async()=>{
     if(saving||pending.size||!pairs.every(complete))return;
     const content=JSON.stringify(draft());
     if(attempt?.content!==content)attempt={content,requestId:crypto.randomUUID().replaceAll('-','')};
     const {requestId}=attempt;
     saving=true;update();
     find('.align-body').inert=true;backup.disabled=title.disabled=button('[data-close]').disabled=true;
     const status=find('[data-progress]');
     status.textContent='Verifying both maps…';
     let response:Saved;
     try{
       response=await api<Saved>('processing/maps/alignment',{...draft(),requestId,revision:catalog.revision});
     }catch(e){
       // A lost response can arrive after the write. Reconcile the receipt before
       // allowing another save. Never rebase image coordinates on a different grid.
       status.textContent='Checking saved records…';
       let reason=message(e);
       const latest=await api<Catalog>('processing/maps/read',{id}).catch(()=>null);
       if(!latest||latest.id!==id){
         reason+=' Save status unknown. Keep the draft open and retry when the library is available.';
       }else if([a,b].some(p=>JSON.stringify(latest.products.find(q=>q.id===p.id))!==JSON.stringify(p))){
         reason='A source map changed. Keep a private copy of your picks. Restore the original maps before retrying.';
       }else{
         const receipt=latest.alignments?.find(r=>r.requestId===requestId&&r.product.id===a.id&&r.comparison.id===b.id);
         if(receipt){
           catalog=latest;
           finish({observation:receipt,revision:latest.revision});
           return;
         }
         if(latest.revision!==catalog.revision){
           catalog=latest;
           reason='Other observations changed. Both map records still match. Your picks are intact. Review and save again.';
         }
       }
       saving=false;find('.align-body').inert=false;backup.disabled=title.disabled=button('[data-close]').disabled=false;
       backup.hidden=false;
       update();note(reason,true);help.scrollIntoView({block:'nearest'});
       return;
     }
     finish(response);
   };
 }
 if(saved)results();else inspect();
}
