import {$,esc,options,PixelView,type XY} from './workspace';
import {describe,overlap,toPixel,tools,type Catalog,type MeasureKind,type Observation,type Product} from './map_types';
import {icon} from './icons';

type Draft={points:XY[];source?:string};
type Step='drawing'|'select'|'move'|'insert';
const shape=(kind:string)=>kind==='line'||kind==='point'?kind:'outline';

function compatibleRows(doc:Catalog,p:Product,kind:MeasureKind){
 return doc.measurements.filter(row=>{
   if(row.archived||shape(row.kind)!==shape(kind))return false;
   const q=doc.products.find(item=>item.id===row.product.id);
   if(!q||q.sha256!==row.product.sha256||(q.source.type==='example')!==(p.source.type==='example'))return false;
   if(p.id!==q.id&&(!p.frame.realization||!overlap(p,q)))return false;
   return row.coordinates.every(pos=>{
     const [u,v]=toPixel(p,pos);
     return u>=-1e-7&&v>=-1e-7&&u<=p.width+1e-7&&v<=p.height+1e-7;
   });
 });
}

/** A draft never edits a saved result. The server checks the source and compares the vertices again. */
export class ShapeEditor{
 private draft:Draft={points:[]};
 private history:Draft[]=[];
 private forward:Draft[]=[];
 private index=0;
 private step:Step='drawing';
 private choices:Observation[];
 constructor(private host:HTMLElement,doc:Catalog,private product:Product,private kind:MeasureKind,
             private view:PixelView,private change:(points:XY[],highlight:XY|undefined,edited:boolean)=>void,
             private message:(text:string)=>void,private blocked:()=>boolean){
   this.choices=compatibleRows(doc,product,kind);
   const names:[string,string][]=this.choices.map(r=>[r.id,`${r.title} · ${tools[r.kind]} · ${describe(r.product)}`]);
   host.innerHTML=`<div class="studio-actions">
     <button id="vertex-undo" title="Undo shape edit (Ctrl+Z)">${icon('undo',14)}Undo</button>
     <button id="vertex-redo" title="Redo shape edit (Ctrl+Shift+Z)">Redo</button>
     ${kind!=='point'?'<button id="vertex-edit" aria-pressed="false">Edit</button>':''}
     <button id="vertex-reset">Clear</button></div>
     <div id="vertex-controls" hidden>
     <div class="vertex-nav"><button id="vertex-prev" aria-label="Previous vertex">←</button>
       <span id="vertex-number" aria-live="polite"></span><button id="vertex-next" aria-label="Next vertex">→</button></div>
     <div class="studio-actions"><button id="vertex-move">Move</button>
       <button id="vertex-insert">Insert after</button><button id="vertex-remove">Remove</button></div>
     <small id="vertex-hint" role="status"></small></div>
     <div id="shape-credit" hidden></div>
     ${names.length?`<details id="shape-options"><summary>Use a saved ${shape(kind)}</summary>
       <label>Observation<select id="shape-source">${options(names)}</select></label>
       <small>Copies only the shape. Check its alignment and enter fresh assumptions.</small>
       <button id="shape-use">Load shape</button></details>`:''}`;
   const on=(id:string,fn:()=>void)=>{if($(id))$(id).onclick=()=>{if(!this.blocked())fn();};};
   on('vertex-undo',()=>this.undo(false));
   on('vertex-redo',()=>this.undo(true));
   on('vertex-edit',()=>{this.step=this.step==='drawing'?'select':'drawing';this.update();});
   on('vertex-reset',()=>this.set({points:[]}));
   on('vertex-prev',()=>this.select(this.index-1));
   on('vertex-next',()=>this.select(this.index+1));
   on('vertex-move',()=>this.prepare('move'));
   on('vertex-insert',()=>this.prepare('insert'));
   on('vertex-remove',()=>this.remove());
   on('shape-use',()=>this.use($<HTMLSelectElement>('shape-source').value));
   this.update();
 }
 get source(){return this.draft.source;}
 get pending(){return this.step==='move'||this.step==='insert';}
 use(id:string){
   const row=this.choices.find(r=>r.id===id);
   if(!row)return;
   const p=this.product;
   const points=row.coordinates.map(coord=>{
     const [x,y]=toPixel(p,coord);
     return [Math.max(0,Math.min(p.width,x)),Math.max(0,Math.min(p.height,y))] as XY;
   });
   this.set({points,source:row.id});
   $<HTMLDetailsElement>('shape-options').open=false;
   $<HTMLSelectElement>('shape-source').value=id;
   const x=points.map(v=>v[0]),y=points.map(v=>v[1]);
   const w=Math.max(...x)-Math.min(...x),h=Math.max(...y)-Math.min(...y);
   this.view.focus([Math.min(...x)+w/2,Math.min(...y)+h/2],
     Math.min(10,.72*this.view.size[0]/(w||1),.72*this.view.size[1]/(h||1)));
 }
 private set(next:Draft){
   this.history.push(this.draft);
   if(this.history.length>500)this.history.shift();
   this.forward=[];
   this.draft=next.points.length?next:{points:[]};
   this.index=Math.max(0,next.points.length-1);
   this.step='drawing';
   this.update(true);
 }
 private undo(redo:boolean){
   const draft=(redo?this.forward:this.history).pop();
   if(!draft)return;
   (redo?this.history:this.forward).push(this.draft);
   this.draft=draft;
   this.index=Math.max(0,draft.points.length-1);
   this.step='drawing';
   this.update(true);
 }
 private remove(){
   const points=this.draft.points.slice(),i=this.index;
   points.splice(i,1);this.set({...this.draft,points});
   if(points.length)this.select(Math.min(i,points.length-1));
 }
 private prepare(step:Step){
   this.step=step;this.update();
   this.view.cursorAt(this.draft.points[this.index]);
 }
 private select(index:number){
   const n=this.draft.points.length;
   this.index=(index+n)%n;
   this.step='select';this.update();
 }
 pick(pos:XY){
   const points=this.draft.points.slice();
   if(this.step==='select'){
     let best=18,at=-1;
     points.forEach((p,i)=>{
       const d=Math.hypot(pos[0]-p[0],pos[1]-p[1])*this.view.zoom;
       if(d<best){best=d;at=i;}
     });
     if(at>=0)this.select(at);
     else this.message('Choose a vertex or use the arrows in Edit. Choose Done to continue drawing.');
     return;
   }
   if(points.length===500&&this.step!=='move'){this.message('Each measurement supports up to 500 vertices.');return;}
   if(this.pending){
     const i=this.index+(this.step==='insert'?1:0);
     points.splice(i,this.step==='move'?1:0,pos);
     this.set({...this.draft,points});this.select(i);return;
   }
   if(this.kind==='point')this.set({points:[pos],source:this.source});
   else this.set({...this.draft,points:[...points,pos]});
 }
 key(event:KeyboardEvent){
   const mod=event.ctrlKey||event.metaKey,key=event.key.toLowerCase();
   if(mod&&(key==='z'||key==='y'))this.undo(key==='y'||event.shiftKey);
   else if(key==='delete'&&this.step==='select')this.remove();
   else if(key==='backspace')this.undo(false);
   else if(key==='escape'){
     if(this.step==='drawing'){
       if(this.draft.points.length)this.set({points:[]});
     }else{this.step=this.pending?'select':'drawing';this.update();}
   }else return;
   event.preventDefault();event.stopPropagation();
 }
 private update(edited=false){
   this.message('');
   const {points,source}=this.draft,edit=this.step!=='drawing';
   const disable=(id:string,value:boolean)=>{$<HTMLButtonElement>(id).disabled=value;};
   disable('vertex-undo',!this.history.length);
   disable('vertex-redo',!this.forward.length);
   disable('vertex-reset',!points.length);
   if($('vertex-edit')){
     disable('vertex-edit',!points.length);
     $('vertex-edit').setAttribute('aria-pressed',String(edit));
     $('vertex-edit').textContent=edit?'Done':'Edit';
   }
   $('vertex-controls').hidden=!edit;
   if(edit){
     $('vertex-number').textContent=`Vertex ${this.index+1} of ${points.length}`;
     $('vertex-move').setAttribute('aria-pressed',String(this.step==='move'));
     $('vertex-insert').setAttribute('aria-pressed',String(this.step==='insert'));
     disable('vertex-insert',points.length>=500);
     $('vertex-hint').textContent=this.pending?
       (this.step==='move'?'Move this vertex. ':'Add a vertex after this one. ')+'Click the map or use arrow keys and Enter. Esc cancels.':
       'Click a vertex or use the arrows above. Choose Done to resume drawing.';
   }
   const origin=this.choices.find(r=>r.id===source);
   $('shape-credit').hidden=!origin;
   if(origin)$('shape-credit').innerHTML=`<small>Shape from <b>${esc(origin.title)}</b> · ${esc(describe(origin.product))}. Verify alignment on this map.</small>`;
   this.change(points,edit?points[this.index]:undefined,edited);
 }
}
