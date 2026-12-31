"""Synthetic desktop acceptance through the bundled root page and Qt download manager."""
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import sys
import zipfile

from qt_compat import QTimer
from app_version import VERSION
from launch_contract import complete, frame_matches, screenshots, verify_viewer

# Wait on the actual UI state. A slow graphics context or first-time raster load
# must not turn a pair of timed button clicks into false launch evidence.
SCRIPT=r"""
(() => {
 const state=window.odpLaunch={stage:'root',ui:{},snapshot:null};
 class LaunchError extends Error {}
 const select=s=>document.querySelector(s);
 const delay=t=>new Promise(done=>setTimeout(done,t));
 async function until(test,detail) {
   for(let i=0;i<160;i++){if(test())return;await delay(125);}
   throw new LaunchError(detail?'Timed out waiting for '+detail():'Timed out');
 }
 const available=s=>until(()=>select(s)&&!select(s).disabled);
 async function click(s){await available(s);select(s).click();await delay(70);}
 function routeObstruction(){
   const top=Math.max(...['#map-help','#coverage-key','.map-tools'].map(s=>select(s).getBoundingClientRect().bottom));
   const bottom=select('.map-bottom-tools').getBoundingClientRect().top;
   for(const s of ['.wp-pin.start','.wp-pin.finish','.home-pin']){
     const pin=select('#map '+s),r=pin?.getBoundingClientRect();
     if(!r||!r.width||!r.height)return s+' to appear';
     if(r.top<top||r.bottom>bottom)
       return s+' to clear the controls (pin '+[r.top,r.bottom].map(Math.round)+' range '+[top,bottom].map(Math.round)+')';
     const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
     if(!pin.contains(hit))return s+' to be reachable (hit '+(hit?.id||hit?.classList.value||hit?.tagName||'nothing')+')';
   }
   return '';
 }
 async function waitForRoute(check){
   let reason;
   await until(()=>!(reason=check()),()=>reason+' at '+innerWidth+'x'+innerHeight);
 }
 // WebEngine can report the new DOM while Qt still displays the previous
 // frame. Sample solid areas of the actual results, without adding test marks.
 function sample(el, area='center'){
   if(!el)return null;
   const r=el.getBoundingClientRect(), css=getComputedStyle(el);
   const underline=area==='underline';
   const color=(underline?css.borderBottomColor:css.backgroundColor).match(/^rgb\((\d+), (\d+), (\d+)\)$/);
   if(!color||!r.width||!r.height||css.visibility!=='visible')return null;
   const y=underline?r.bottom-parseFloat(css.borderBottomWidth)/2:r.top+(area==='pin'?5:r.height/2);
   return [(r.left+(area==='inset'?5:r.width/2))/innerWidth,y/innerHeight,
           ...color.slice(1).map(Number)];
 }
 async function shot(name){
   const previous=state.stage;
   state.stage=name+' screenshot';
   await document.fonts.ready;
   // Let Chromium submit the completed view, including any work enqueued
   // during the first frame, before checking Qt's copy of the pixels.
   await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
   await delay(400);
   if(name==='phone'){
     await until(()=>{
       state.samples=[sample(select('.visit-offset'),'inset'),sample(select('.visit-plot svg'),'inset')];
       return state.samples.every(Boolean);
     });
   }else if(name==='mission'){
     // Route appears twice. The first visit can be painted before the
     // totals and fitted map. Both ends must be visible above the controls.
     await waitForRoute(()=>{
       const start=select('#map .wp-pin.start:not(.compact)');
       const finish=select('#map .wp-pin.finish:not(.compact)');
       if(start?.textContent!=='1')return 'numbered start';
       if(!finish)return 'numbered finish';
       if(select('.leaflet-zoom-anim'))return 'zoom to finish';
       if(!select('[data-draft=saved]'))return 'saved draft';
       if(finish.textContent!==select('#stats .stat:nth-child(3) b')?.textContent)return 'matching waypoint count';
       const obstruction=routeObstruction();
       if(obstruction)return obstruction;
       state.samples=[sample(select('.tabs [data-tab=points].active'),'underline'),
                      sample(select('#review-coverage'),'inset'),sample(start,'pin'),sample(finish,'pin')];
       const missing=state.samples.indexOf(null);
       return missing<0?'':['Route tab','area review button','start color','finish color'][missing];
     });
   }else if(name==='rehearsal'||name==='coverage'){
     await until(()=>{
       state.samples=Array.from(document.querySelectorAll('#cv-legend i'),el=>sample(el));
       return state.samples.length===4&&state.samples.every(Boolean);
     });
   }else{
     state.samples=[];
   }
   state.snapshot=name;
   await until(()=>!state.snapshot);
   state.stage=previous;
 }
 async function run() {
   await available('#generate');
   const res=await fetch('/api/status',{headers:{'X-ODP-Token':window.ODP_TOKEN}});
   const status=await res.json();
   if(!res.ok||!status.offline||location.pathname!=='/')throw new LaunchError('Unexpected service');
   state.pid=status.pid;state.root=status.root;state.version=status.version;state.ui.plan=!!select('#map');
   state.stage='guide';
   await click('#help');await available('#guide-topic');
   state.ui.guide=select('dialog.field-guide')?.open&&select('#guide-topic').options.length>=13&&
       select('#guide-topic').value==='capture'&&!!select('#guide-heading')?.textContent.trim();
   await click('[data-guide-for="coverage"]');
   if(!select('#guide-heading').textContent.includes('missing pass')||!select('dialog.field-guide article svg'))
     throw new LaunchError('Missing coverage guide');
   await click('#guide-close');await until(()=>!select('#guide-topic'));
   state.stage='phone';
   await click('#phone-scout');await click('#visit-example');await available('#visit-sample');
   const slider=select('#visit-sample'),reading=()=>select('#visit-reading b').textContent;
   const meters=value=>value.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+' m';
   const initial=reading();
   const end=slider.valueAsNumber;
   if(!select('.visit-offset')||!select('.visit-return')||end<2||select('#visit-csv').value)
     throw new LaunchError('Synthetic phone visits unavailable');
   slider.value='0';slider.dispatchEvent(new Event('input',{bubbles:true}));
   if(initial!==meters(2.39)||reading()!==meters(2.52)||!select('#visit-back').disabled)
     throw new LaunchError('Unexpected first or last running distance');
   await click('#visit-next');
   if(slider.valueAsNumber!==1)throw new LaunchError('Running mean step failed');
   slider.value=String(end-1);slider.dispatchEvent(new Event('input',{bubbles:true}));
   await click('#visit-next');
   state.ui.phone=slider.valueAsNumber===end&&initial===reading();
   await shot('phone');
   await click('#dialog-close');await until(()=>!select('#dialog').open);
   state.stage='rehearsal';
   const read=async path=>{
     const r=await fetch('/api/'+path,{headers:{'X-ODP-Token':window.ODP_TOKEN}});
     if(!r.ok)throw new LaunchError('Mission read failed');
     return r.json();
   };
   const untouched=JSON.stringify(await read('draft'));
   const coverageReady=()=>until(()=>select('#coverage-dialog[aria-busy="false"] #cv-summary strong')
      &&select('#cv-map canvas')?.width>100&&select('#cv-map canvas')?.height>100);
   const below=()=>select('#cv-summary strong').textContent;
   const simulated=12.2.toLocaleString(undefined,{minimumFractionDigits:1,maximumFractionDigits:1})+'%';
   await click('#flight-practice');await coverageReady();
   if(below()!==simulated||select('#cv-geojson')||select('[data-locate]')||!select('[data-spot]'))
     throw new LaunchError('Unexpected simulated gaps or geographic outputs');
   await shot('rehearsal');
   await click('#cv-before');
   if(below()!=='0%')throw new LaunchError('Full grid comparison failed');
   await click('#cv-current');await click('#cv-cross');await coverageReady();
   if(below()!=='0%'||!select('#cv-cross').checked)throw new LaunchError('Second grid did not cover the synthetic gap');
   const minimum=select('#cv-minimum');
   minimum.value='20';minimum.dispatchEvent(new Event('input',{bubbles:true}));
   await coverageReady();
   await click('#cv-reset');await coverageReady();
   if(below()!==simulated||minimum.value!=='3'||select('#cv-cross').checked)
     throw new LaunchError('Rehearsal reset failed');
   await click('#cv-close');await until(()=>!select('#coverage-dialog'));
   state.ui.rehearsal=JSON.stringify(await read('draft'))===untouched;
   // Exercise the real planning actions before accepting any bundled analysis tools.
   state.stage='mission';
   const label='Synthetic survey · Do not fly';
   const name=select('#mission-name');
   name.value=label;
   name.dispatchEvent(new Event('change',{bubbles:true}));
   const map=select('#map'),bounds=map.getBoundingClientRect();
   const place=(dx,dy)=>map.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,
       clientX:bounds.left+bounds.width/2+dx,clientY:bounds.top+bounds.height/2+dy}));
   await click('[data-tool=rectangle]');place(-20,-13);place(20,13);
   await click('[data-tool=home]');place(-26,17);
   await click('#generate');
   const count=()=>Number(select('#stats .stat:nth-child(3) b')?.textContent);
   await until(()=>count()>1&&!!select('#profile polyline')&&select('#stats')?.textContent.includes('cm/px'));
   await waitForRoute(routeObstruction);
   await click('[data-tab=library]');await click('#save-library');
   await available('[data-load]');
   await until(()=>!!select('[data-draft=saved]'));
   const original=(await read('library')).missions[0],draft=await read('draft');
   if(!original||draft?.id!==original.id||draft?.name!==label||!draft.home||draft.shapes.length!==1||
      draft.points.length!==count()||JSON.stringify(original.points)!==JSON.stringify(draft.points))
       throw new LaunchError('Mission persistence failed');
   await click('#copy-library');
   await until(()=>document.querySelectorAll('[data-load]').length===2&&name.value!==label);
   await click('#undo');
   await until(()=>name.value===label&&!!select('[data-draft=saved]'));
   if((await read('draft')).id!==original.id||select('#toast:not(.hidden)'))
     throw new LaunchError('Original mission or confirmation did not reset after undo');
   await click('[data-tab=points]');
   state.ui.mission=true;
   await shot('mission');
   state.stage='coverage';
   const savedDraft=JSON.stringify(await read('draft'));
   await click('#coverage');
   await waitForRoute(()=>select('#coverage-details')?.offsetHeight?routeObstruction():'coverage details');
   await click('#coverage');await click('#fit');await waitForRoute(routeObstruction);
   await click('#review-coverage');await coverageReady();
   if(select('#cv-title').textContent!=='Planned coverage'||select('#cv-before')||select('#cv-camera'))
     throw new LaunchError('Unexpected planned coverage layer');
   const threshold=select('#cv-minimum');
   threshold.value='20';threshold.dispatchEvent(new Event('input',{bubbles:true}));
   await coverageReady();
   await click('[data-spot]');
   if(!select('[data-locate]')||!select('#cv-geojson')||select('#cv-sample').hidden)
     throw new LaunchError('Area inspection failed');
   await shot('coverage');
   await click('[data-locate]');await available('.coverage-pin');await click('.leaflet-popup-close-button');
   await until(()=>!select('.coverage-pin'));
   state.ui.coverage=JSON.stringify(await read('draft'))===savedDraft;
   await click('[data-tab=review]');await available('#export-project');
   for(const id of ['controller','send-plan','restore','reset-slot']){
     if(!!select('#'+id)===!!status.preview)throw new LaunchError('Unexpected controller controls');
   }
   state.stage='process';
   await click('[data-workflow=process]');await available('#capture-unlinked');
   state.ui.process=!!select('#processing-workspace');
   if(status.preview){
     await available('.processing-engine[aria-label="Local preview"]');
     if(select('#engine-start')||select('#storage-add'))throw new LaunchError('Preview access changed');
   }
   await shot('process');
   state.stage='practice';
   await click('[data-workflow=analyze]');await click('#map-example');
   const ready=()=>select('#map-viewport .pixel-status')?.textContent.includes('%');
   await until(ready);
   state.ui.analyze=document.querySelectorAll('[data-observation]').length===4;
   await shot('map');
   state.stage='terrain';
   await click('#map-3d');
   const rendered=()=>select('#relief-detail')?.textContent.includes('Preview grid')&&
       select('#map-location')?.textContent.includes('Heading');
   await until(()=>rendered()||select('#relief-state')?.textContent.includes('needs WebGL 2'));
   state.ui.webgl2=!!rendered();
   if(state.ui.webgl2)await shot('terrain');
   await click('#relief-flat');
   state.stage='measure';
   await click('[data-map-tool=line]');
   await available('#obs-name');
   const canvas=select('#map-viewport canvas');
   canvas.focus();
   const key=key=>canvas.dispatchEvent(new KeyboardEvent('keydown',{key,shiftKey:true,cancelable:true}));
   // At 10 pixels per shifted arrow and 0.1 m per cell, the span is 40 m.
   for(let i=0;i<20;i++)key('ArrowLeft');
   key('Enter');
   for(let i=0;i<40;i++)key('ArrowRight');
   key('Enter');
   select('#obs-name').value='Synthetic desktop span';
   select('#obs-tape').value='40';
   await click('#obs-save');await available('#map-locate');
   state.ui.measure=!!select('.elev-chart svg');
   state.stage='reopen';
   await click('[data-workflow=process]');await available('#capture-unlinked');
   await click('[data-workflow=analyze]');
   await until(ready);
   const saved=Array.from(document.querySelectorAll('[data-observation]'))
       .find(b=>b.textContent.includes('Synthetic desktop span'));
   saved.click();
   await available('#map-locate');
   state.ui.reopen=!!select('.elev-chart svg');
   await shot('profile');
   state.stage='handoff';
   await click('#map-deliver');await click('#ship-all');await click('#ship-viewer');
   await available('#ship-earlier');
   const earlier=select('#ship-earlier');
   earlier.value=Array.from(earlier.options).find(opt=>opt.textContent.includes('2026-03-16')).value;
   for(const type of ['input','change'])earlier.dispatchEvent(new Event(type,{bubbles:true}));
   await click('#ship-earlier-ack');await click('#ship-review');
   await available('#ship-interactive');
   await available('#ship-zip');
   await shot('handoff');
   await click('#ship-zip');
   state.stage='download';
   await until(()=>select('#analysis-message')?.textContent.includes('ZIP prepared'));
   state.stage='complete';
 }
 run().catch(e=>{state.error=e instanceof LaunchError?e.message:'Unexpected UI exception';});
})();
"""


def verify_archive(path):
    with zipfile.ZipFile(path) as package:
        contents={'report.html','measurements.csv','map-record.json','profiles.csv','observations.gpkg',
                  'interactive-map.html','SHA256SUMS.txt'}
        if sorted(package.namelist())!=sorted(contents) or package.testzip():
            return False
        hashes={name:h for h,name in (v.split('  ') for v in package.read('SHA256SUMS.txt').decode().splitlines())}
        if set(hashes)!=contents-{'SHA256SUMS.txt'}:
            return False
        if any(hashlib.sha256(package.read(name)).hexdigest()!=d for name,d in hashes.items()):
            return False
        packet=json.loads(package.read('map-record.json'))
        if (not packet['training'] or len(packet['measurements'])!=5
                or not verify_viewer(packet,package.read('interactive-map.html'))):
            return False
        result=next(r for r in packet['measurements'] if r['title']=='Synthetic desktop span')['result']
        return (math.isclose(result['lengthM'],40,abs_tol=.001) and result['tapeM']==40
                and len(result['profile'])>1)


class LaunchCheck:
    def __init__(self,app,window,service,root,data,output):
        self.app,self.window,self.service=app,window,service
        self.root,self.data,self.output=root,data,output
        self.download=data/'synthetic-desktop-export.zip'
        self.done=False
        self.state={'stage':'load','ui':{}}
        self.screens=[]
        self.retries=0
        window.profile.downloadRequested.disconnect(window.download)
        window.profile.downloadRequested.connect(self.accept)
        window.page.loadFinished.connect(self.loaded)
        QTimer.singleShot(100000,lambda:self.finish('Launch timed out'))

    def accept(self,item):
        url=item.url()
        if (url.scheme()!='http' or url.host()!='127.0.0.1' or url.port()!=self.service.server_port or
                url.path()!='/api/processing/download' or item.downloadFileName()!='client-map-review.zip' or
                self.download.exists()):
            item.cancel()
            self.finish('Unexpected download')
            return
        item.setDownloadDirectory(str(self.data))
        item.setDownloadFileName(self.download.name)
        item.accept()

    def loaded(self,ok):
        if self.done:return
        if not ok:
            self.finish('Page failed to load')
            return
        self.window.page.runJavaScript(SCRIPT)
        self.wait()

    def wait(self):
        if self.done:return
        self.window.page.runJavaScript('JSON.stringify(window.odpLaunch||null)',self.advance)

    def advance(self,value):
        if self.done:return
        try:
            state=json.loads(value or 'null')
            if state:
                self.state=state
                if state.get('error'):
                    self.finish(state['error'])
                    return
                if name:=state.get('snapshot'):
                    if name not in screenshots({'webgl2':True}):
                        self.finish('Unknown screenshot')
                        return
                    if (state['pid']!=os.getpid() or Path(state['root']).resolve()!=self.root.resolve()
                            or self.service.socket.getsockname()!=('127.0.0.1',self.service.server_port)):
                        self.finish('Service identity mismatch')
                        return
                    target=self.output.with_name(self.output.stem+('' if name=='map' else '-'+name)+'.png')
                    frame=self.window.grab()
                    view=self.window.view
                    origin=view.mapTo(self.window,view.rect().topLeft())
                    if not frame_matches(name,state.get('samples'),frame.toImage(),
                                         (origin.x(),origin.y(),view.width(),view.height())):
                        self.retries+=1
                        if self.retries>=60:
                            self.finish('The native screenshot did not show the requested '+name+' results')
                            return
                        view.update()
                        QTimer.singleShot(135,self.wait)
                        return
                    self.retries=0
                    if not frame.save(str(target)):
                        self.finish('Failed to save screenshot')
                        return
                    self.screens.append(name)
                    self.window.page.runJavaScript('window.odpLaunch.snapshot=null')
                if state.get('stage')=='complete' and self.download.is_file():
                    state['ui']['painted']=all(s in self.screens for s in ('phone','rehearsal','mission','coverage'))
                    state['ui']['export']=verify_archive(self.download)
                    state['ui']['viewer']=state['ui']['export']
                    self.finish('' if state['ui']['export'] else 'Synthetic export contents or measurements differ')
                    return
        except Exception as e:
            self.finish('Evidence verification failed: '+type(e).__name__)
            return
        QTimer.singleShot(135,self.wait)

    def finish(self,error=''):
        if self.done:return
        self.done=True
        if error:
            # Diagnostic only. The release collector rejects failed launches.
            self.window.grab().save(str(self.output.with_name(self.output.stem+'-failure.png')))
        ui=self.state['ui']
        passed=(not error and self.state.get('version')==VERSION and complete(ui)
                and sorted(self.screens)==sorted(screenshots(ui)))
        report=dict(passed=passed,port=self.service.server_port,platform=sys.platform,ui=ui,version=VERSION,
                    preview=self.service.preview,studyBundle=os.environ.get('ODP_STUDY_BUILD')=='1',
                    machine=platform.machine().lower(),
                    screenshots=self.screens,stage=self.state['stage'],error=error)
        self.output.write_text(json.dumps(report,indent=2),encoding='utf8')
        self.window.close()
        self.app.exit(0 if passed else 1)
