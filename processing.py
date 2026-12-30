"""Local capture custody and an on-demand, isolated official WebODM stack."""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import html
import http.client
import io
import json
import math
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
import engine_review
import engine_budget
from transfer import read_json,save_json
import camera_positions
import control_fit
import control_photos
import imagery
import photo_bytes
import photo_review
from fieldbook import FieldBook
from storage import CID,Storage,bin_record,clear_tree,directory,shift,tidy,MARGIN,engine_space,engine_warning,free_bytes,size_text
import survey
from study import LocalStorage, StudyStorage

IMAGES={'.jpg','.jpeg','.png','.tif','.tiff','.dng'}
VIDEOS={'.mp4','.mov','.lrv','.ts'}
SIDECARS={'.srt','.mrk','.txt','.csv','.json','.geojson','.kml','.kmz','.pdf'}
PRESETS={
 'preview':{'name':'Quick preview','options':{'fast-orthophoto':True,'feature-quality':'low','pc-quality':'low','orthophoto-resolution':10}},
 'survey':{'name':'Map and elevation','options':{'dsm':True,'dtm':True,'pc-classify':True,'orthophoto-resolution':3,'dem-resolution':5}},
 'model':{'name':'Detailed 3D model','options':{'dsm':True,'mesh-octree-depth':11,'pc-quality':'high','skip-3dmodel':False}},
 'vegetation':{'name':'Multispectral / vegetation','options':{'dsm':True,'radiometric-calibration':'camera+sun'}},
 'custom':{'name':'Custom processing','options':{}}
}
WEB_IMAGE='webodm/webodm_webapp@sha256:ed7b1aa0e40f594539ea5dc6dfeb7ecedd85f13259163974528ef9a1bd78bc1f'
DB_IMAGE='webodm/webodm_db@sha256:03f18ec0089325ec2b8975ba1781277bcdc212b6d86c9de33f6409d313e90430'
CPU_IMAGE='webodm/nodeodx@sha256:80250f727dfcf8a90a0a259f0e50f8eedb0f180754243b69137e37b5608d788d'
GPU_IMAGE='webodm/nodeodx@sha256:ea25acb44e5534c8367b1e967755db51244f0c89d2db7c16f5f94097553b6648'
STATUS={10:'Queued',20:'Processing',30:'Failed',40:'Completed',50:'Canceled'}
ENGINE_SERVICES={'broker','db','node-odx-1','webapp','worker'}


class EngineError(ValueError):
    """A refused WebODM request with its HTTP status."""
    def __init__(self,code,detail):
        super().__init__(f'WebODM {code}: {detail}');self.code=code


class ReviewDeferred(Exception):
    """The next poll can retry. No output has been read."""


def pending(task):
    # WebODM can still return status 40 and the previous asset list between
    # accepting a restart and the processing worker acting on it.
    return task.get('pending_action',True) is not None or task.get('partial',False) is not False


def withhold_outputs(run,status):
    for key in ('shotRecord','engineReview','controlFit'):
        run.pop(key,None)
    run.update(status=status,assets=[],statistics=None,progress=0,processingTime=None,imagesCount=None,error=None)


def now(): return datetime.now(timezone.utc).isoformat()
def ident(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{32}',value): raise ValueError('Invalid capture identifier.')
    return value

def filename(value):
    if not isinstance(value,str) or not value or len(value)>180 or value in ('.','..') or re.search(r'[/\\\x00-\x1f\x7f";]',value): raise ValueError('Invalid file name.')
    if value.endswith((' ','.')) or re.search(r'[<>:|?*]',value) or value.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}: raise ValueError('Invalid file name.')
    return value


class Processing:
    def __init__(self,data,*,study=None,preview=False):
        self.study_mode=study is not None
        self.preview=preview
        self.engine_disabled=self.study_mode or self.preview
        self.root=Path(data)/'processing';self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.study_mode:self.storage=StudyStorage(self.root,study['sites'])
        elif self.preview:self.storage=LocalStorage(self.root)
        else:self.storage=Storage(self.root)
        self.browse=None;self.browse_lock=threading.Lock()
        self.field=FieldBook(self)
        self.lock=threading.RLock();self.engine_lock=threading.Lock();self.busy=threading.Event();self.task=''
        self.submit_lock=threading.Lock();self.delivery_lock=threading.Lock()
        self.scan_lock=threading.Lock()
        self.imports={}
        self.fit_reads={};self.camera_attempts={}
        self.ready=False;self.message='Processing is stopped. Start it when you need it.';self.token=None;self.session=None;self.mode='cpu';self.port=0
        self.bridge=secrets.token_urlsafe(32);self.compose_path=self.root/'compose.json';self.open_request=None
        self.config_path=self.root/'settings.json'
        if self.engine_disabled:
            self.config={'threads':1}
            self.message=('Local preview. Engine access is disabled. Use the installed app for reconstruction.'
                          if self.preview else 'Study library. Engine access is disabled.')
        else:
            if not self.config_path.exists(): save_json(self.config_path,{'secret':secrets.token_urlsafe(48),'user':'odp-local','password':secrets.token_urlsafe(40),'gpu':'cpu','threads':min(8,os.cpu_count() or 2)})
            self.config=json.loads(self.config_path.read_text())
        self.docker_memory=None
        self.worker=None
    def capture_path(self,cid): return self.storage.path(ident(cid))
    def read(self,cid):
        capture=read_json(self.capture_path(cid)/'capture.json')
        if not isinstance(capture,dict) or capture.get('id')!=cid:
            raise ValueError('Capture identity mismatch. Restore the original record in its own folder.')
        return capture
    def write(self,c): save_json(self.capture_path(c['id'])/'capture.json',c)
    def save_run(self,cid,run):
        with self.lock:
            latest=self.read(cid);index=next((i for i,r in enumerate(latest['runs']) if r['id']==run['id']),None)
            if index is None:latest['runs'].append(run)
            else:latest['runs'][index]=run
            self.write(latest)
    def captures(self):
        return sorted([read_json(p) for p in self.storage.records()],key=lambda c:c['created'],reverse=True)
    def create(self,body,*,practice=False):
        cid=uuid.uuid4().hex;p=self.storage.new_path(cid);(p/'media').mkdir(parents=True,mode=0o700)
        c={'id':cid,'name':str(body.get('name') or 'Flight capture')[:160],'created':now(),'mission':body.get('mission'),'files':[],'runs':[],'notes':'','client':'','operator':'','findings':'','limitations':''}
        if practice:c['practice']=True
        self.write(c);return c
    def damaged(self,cid,f):
        """A stored original that no longer has its recorded bytes. Size is checked here, content by photo inspection."""
        path=self.capture_path(cid)/'media'/f['name']
        return not path.is_file() or path.stat().st_size!=f['size'] or (f.get('inspection') or {}).get('state') in ('changed','missing')
    def storage_command(self,body):
        with self.lock:
            if body.get('op')=='forget' and (self.busy.is_set() or self.delivery_lock.locked()):
                raise ValueError('Wait for the current upload, export or move to finish before removing a folder.')
            return self.storage.command(body)
    def move(self,body,guard=None):
        """Move one capture to another connected folder. Submissions and exports wait."""
        cid=ident(body.get('id'))
        if not self.submit_lock.acquire(False):raise ValueError('Wait for the current upload to finish.')
        try:
            if not self.delivery_lock.acquire(False):raise ValueError('Wait for the current export or move to finish.')
            try:
                def note(text):self.task=text
                place,copied,warning=self.storage.move(cid,body.get('place'),guard or self.lock,note)
                result={'id':cid,'folder':str(place.parent),'copied':copied}
                if warning:result['warning']=warning
                return result
            finally:self.task='';self.delivery_lock.release()
        finally:self.submit_lock.release()
    def track_import(self, cid, key, done=False):
        """Between chunks, protect an import for 30 seconds after its last activity."""
        stamp = time.monotonic()
        self.imports = {k:v for k,v in self.imports.items() if stamp-v < 30}
        if done:
            self.imports.pop((cid,key),None)
        else:
            self.imports[cid,key] = stamp

    def bin(self,body,guard=None):
        """Serialize capture changes with submission, run control, exports and map writes."""
        op = body.get('op')
        if op == 'deleted':
            return self.storage.deleted()
        if op not in ('discard','restore','erase','upgrade'):
            raise ValueError('Unknown storage action.')
        if not self.submit_lock.acquire(False):
            raise ValueError('Wait for the current upload or run change to finish.')
        removed = []
        try:
            if not self.delivery_lock.acquire(False):
                raise ValueError('Wait for the current export or move to finish.')
            try:
                with guard or self.lock, self.storage.lock:
                    if op == 'discard':
                        cid = ident(body.get('id'))
                        if any(k[0] == cid and time.monotonic()-v < 30 for k,v in self.imports.items()):
                            raise ValueError('Finish the import or wait 30 seconds after the last upload.')
                        path = self.capture_path(cid)
                        directory(path.parent)
                        directory(path)
                        self.idle(bin_record(path, cid))
                        self.storage.discard(cid)
                    else:
                        path = self.storage.binned(body.get('place'),body.get('entry'),legacy=op == 'upgrade')
                        if op == 'upgrade':
                            self.storage.upgrade(path)
                        elif op == 'restore':
                            self.storage.restore(path)
                        else:
                            self.task = 'Erasing the capture'
                            self.erase(path, body, removed)
            finally:
                self.task = ''
                self.delivery_lock.release()
            return self.storage.deleted()
        finally:
            self.submit_lock.release()
            if removed:
                self.clear_uploads()

    def idle(self,capture):
        """Check even old completed and interrupted runs. An upstream restart can change either."""
        copies = []
        for run in capture['runs']:
            if run.get('engineRemoved') or 'task' not in run:
                continue
            if self.ready:
                if not self.stopped_task(capture,run):
                    continue
            elif run['status'] not in ('Completed','Failed','Canceled','Upload failed'):
                raise ValueError('Start the engine to check this run before deleting.')
            copies.append(run)
        return copies

    def stopped_task(self,capture,run):
        """Only an exact, settled task can be removed. A 404 means there is nothing left."""
        try:
            task = self.api(self.run_path(capture,run))
        except EngineError as error:
            if error.code == 404:
                return False
            raise
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise ValueError('Could not check the run. Check the engine and try again.') from error
        if (not isinstance(task,dict) or task.get('id') != run['task']
                or task.get('project') != run['project']):
            raise ValueError('The engine task does not match this run. Check the project and task.')
        if task.get('pending_action',True) is not None or task.get('status') not in (30,40,50):
            raise ValueError('Wait for the run to finish or cancel it. The engine has not confirmed it stopped.')
        return True

    def remove_task(self,capture,run):
        """WebODM queues removal. Keep the local record until the task actually disappears."""
        if not self.ready:
            raise ValueError('Start the engine to remove its copy.')
        project = self.api(f"projects/{run['project']}/")
        if (not isinstance(project,dict) or project.get('id') != run['project']
                or project.get('description') != 'OpenDronePlanner capture '+capture['id']):
            raise ValueError('The engine project does not identify this capture. Check the engine copy.')
        if not self.stopped_task(capture,run):
            return
        path = self.run_path(capture,run)
        # A missing action endpoint says nothing about the task itself. Only
        # a read of the exact task can confirm that the engine copy is gone.
        answer = self.api(path+'remove/',{})
        if not isinstance(answer,dict) or answer.get('success') is not True:
            raise ValueError('The engine did not accept removal. Check the run before retrying.')
        try:
            for delay in (0,.25,.5,1,2,3,3):
                time.sleep(delay)
                self.api(path)
        except EngineError as error:
            if error.code != 404:
                raise
            return
        raise ValueError('The engine has not confirmed removal. Check the run before retrying.')

    def unique_tasks(self, path, copies):
        """Do not remove a task needed by any other capture, including a recoverable one."""
        wanted = {r['task'].lower() for r in copies}
        if any(self.storage.state(p) != 'ready' for p in self.storage.load()['places']):
            raise ValueError('Reconnect all capture drives to check who uses the engine copies.')
        others = [p for _,p in self.storage.entries(strict=True) if p != path]
        for folder in self.storage.folders():
            if directory(folder):
                others.extend(p for p in folder.iterdir() if p != path and CID.fullmatch(p.name) and directory(p))
        for other in others:
            try:
                record = bin_record(other,other.name.split('.')[0])
            except (OSError,ValueError) as error:
                raise ValueError('Another capture record cannot be checked. Restore its record before removing engine copies.') from error
            if any(r.get('task','').lower() in wanted and not r.get('engineRemoved') for r in record['runs']):
                raise ValueError('Another capture also uses this engine task. Keep its engine copy.')

    def erase(self,path,body,removed):
        leave = body.get('leaveEngineCopies') is True
        try:
            capture = bin_record(path,path.name.split('.')[0])
        except (OSError,ValueError) as error:
            if not leave:
                raise ValueError('Cannot check this capture record. Restore the record or explicitly leave any Docker copies.') from error
            copies = []
        else:
            copies = self.idle(capture)
            if leave:
                copies = []
            if copies:
                if not self.ready:
                    raise ValueError('Start the engine first to remove its copies of this capture too.')
                self.unique_tasks(path,copies)

        # Check the marker again after network calls. Reserve before touching any engine output.
        self.storage.binned(body['place'],body['entry'])
        work = path if path.name.endswith('.erasing') else path.with_name(path.name+'.erasing')
        if work != path:
            shift(path,work)
        try:
            for run in copies:
                self.remove_task(capture,run)
                removed.append(run['task'])
                self.forget_task(run)
                # Never write through a pre-existing temporary file in an imported folder.
                with tempfile.NamedTemporaryFile(dir=work,mode='w',delete=False) as temp:
                    json.dump(capture,temp,indent=2)
                    temp.flush()
                    os.fsync(temp.fileno())
                Path(temp.name).replace(work/'capture.json')
        except Exception as error:
            message = f'Engine cleanup stopped. Confirmed removals: {len(removed)}. Check the runs before retrying.'
            if work != path:
                try:
                    shift(work,path)
                except ValueError:
                    message += ' The folder remains under Erase not finished.'
            raise ValueError(message) from error
        try:
            clear_tree(work)
        except (OSError,ValueError) as error:
            raise ValueError(f'Erase not finished. Confirmed engine removals: {len(removed)}. Check file permissions, links and open files, then retry in Deleted captures.') from error
        tidy(work.parent)

    def notes(self,body):
        with self.lock:
            c=self.read(body['id'])
            for key in ('name','notes','client','operator','findings','limitations'): c[key]=str(body.get(key,c.get(key,'')))[:20000]
            self.write(c);return c
    def import_check(self,body):
        """Review a whole selection before the first byte is copied. Nothing is written."""
        rows=body.get('files')
        if not isinstance(rows,list) or not 0<len(rows)<=50000:raise ValueError('Choose up to 50,000 files at a time.')
        c=self.read(body['id'])
        if c.get('practice'):raise ValueError('Create a new capture for flight media. This is the synthetic practice site.')
        saved={f['name'].casefold():f for f in c['files']}
        seen=set();repairs=[];problems=[];present=[];unsupported=[];accepted=[];required=0
        for row in rows:
            name,size=(row.get('name'),row.get('size')) if isinstance(row,dict) else (None,None)
            if not isinstance(name,str) or type(size) is not int:raise ValueError('Each file needs a name and size.')
            key=name.casefold();reason=''
            if Path(name).suffix.lower() not in IMAGES|VIDEOS|SIDECARS:
                unsupported.append(name[:180]);continue
            try:filename(name)
            except ValueError:reason='The name has characters that cannot be stored on every computer.'
            if not reason and key in seen:reason='Two selected files share this name. Import one flight folder at a time.'
            elif not reason and size<=0:reason='The file is empty.'
            elif not reason and size>64*1024**3:reason='The file is larger than 64 GB.'
            elif not reason and key in saved:
                if saved[key]['size']==size:
                    if not self.damaged(c['id'],saved[key]):present.append(name);seen.add(key);continue
                    repairs.append(name)
                else:reason='A different file with this name is already in the capture.'
            seen.add(key)
            if reason:problems.append({'name':name[:180],'reason':reason});continue
            accepted.append(name);required+=size
        place=self.capture_path(c['id']);free=free_bytes(place)
        return {'accepted':accepted,'repairs':repairs,'present':present,'unsupported':unsupported,'problems':problems,'required':required,'free':free,
            'folder':str(place.parent),'short':max(0,required+MARGIN-free),
            'message':f'These files need {size_text(required)} plus a 1 GB reserve. {place.parent} has {size_text(free)} free.'}
    def pick_folder(self,stopped):
        """The native window answers this request with its own folder dialog."""
        if not self.browse_lock.acquire(False):raise ValueError('A folder window is already open.')
        try:
            request={'done':threading.Event(),'path':''};self.browse=request
            while not request['done'].wait(.25):
                if stopped.is_set():raise ValueError('The planner is closing.')
            return {'path':request['path']}
        finally:self.browse=None;self.browse_lock.release()
    def upload(self,cid,name,offset,total,stream,length):
        filename(name)
        if Path(name).suffix.lower() not in IMAGES|VIDEOS|SIDECARS: raise ValueError('Unsupported media or sidecar format.')
        if not 0<total<=64*1024**3 or not 0<length<=8*1024**2 or offset<0 or offset+length>total: raise ValueError('Invalid upload chunk size.')
        with self.lock:
            p=self.capture_path(cid);c=self.read(cid)
            if free_bytes(p)<length+1024**3: raise ValueError('Keep at least 1 GB free. Import stopped before the disk filled.')
            key=hashlib.sha256(name.encode()).hexdigest();part=p/(key+'.upload')
            if c.get('practice'):
                raise ValueError('Create a new capture for flight media. This is the synthetic practice site.')
            known=next((f for f in c['files'] if f['name'].casefold()==name.casefold()),None)
            if known and (known['size']!=total or not self.damaged(cid,known)): raise ValueError('This name already exists in the capture. Use a new capture for another flight.')
            if offset==0:
                with part.open('wb'): pass
            if not part.exists() or part.stat().st_size!=offset: raise ValueError('Upload offset mismatch. Retry this file from the beginning.')
            remaining=length
            with part.open('ab') as dest:
                while remaining:
                    block=stream.read(min(1024*1024,remaining))
                    if not block: raise ValueError('Upload interrupted; retry the file.')
                    dest.write(block);remaining-=len(block)
                dest.flush();os.fsync(dest.fileno())
            self.track_import(cid,key,done=offset+length==total)
            if offset+length<total:return {'received':offset+length}
            if Path(name).suffix.lower() in ('.tif','.tiff'):
                try:photo_review.guard_tiff(part)
                except ValueError:
                    part.unlink(missing_ok=True)
                    raise
            with part.open('rb') as source:digest=hashlib.file_digest(source,'sha256').hexdigest()
            if known:
                if digest!=known['sha256']:
                    part.unlink(missing_ok=True)
                    raise ValueError('This file does not match the original checksum. Nothing was replaced. Look for another copy of '+known['name']+'.')
                part.replace(p/'media'/known['name']);known.pop('inspection',None)
                self.write(c);return {'received':total,'file':known,'repaired':True}
            target=p/'media'/name;part.replace(target)
            meta=self.metadata(target);entry={'name':name,'size':total,'sha256':digest,'kind':'photo' if target.suffix.lower() in IMAGES else 'video' if target.suffix.lower() in VIDEOS else 'sidecar',**meta}
            c['files'].append(entry);c['audit']=imagery.audit(c['files']);self.write(c);return {'received':total,'file':entry}
    def metadata(self,path):
        if path.suffix.lower() not in IMAGES:return {}
        return imagery.metadata(path)
    def command(self,args,timeout=120,input=None):
        if self.engine_disabled:raise ValueError(self.message)
        try:r=subprocess.run(['docker',*args],input=input,text=True,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        except FileNotFoundError:raise ValueError('Install and start Docker Desktop or Docker Engine, then retry. Planning works without Docker.')
        if r.returncode:raise ValueError((r.stderr or r.stdout)[-2500:])
        return r.stdout
    def compose(self,*args,timeout=120,input=None):return self.command(['compose','-p','odp-processing','-f',str(self.compose_path),*args],timeout,input)
    def status(self):
        budget=engine_budget.describe(self.docker_memory,self.config.get('workerMemoryGiB'),self.worker if self.ready else None)
        return {'ready':self.ready,'message':self.message,'mode':self.mode,'url':f'http://127.0.0.1:{self.port}' if self.ready else None,
                'presets':PRESETS,'freeGB':round(shutil.disk_usage(self.root).free/1024**3,1),'storage':self.storage.status(),
                'engineSpace':self.docker_space(),'platform':platform.system(),'threads':self.config['threads'],'memory':budget,
                'busy':self.busy.is_set() or self.delivery_lock.locked(),'task':self.task,'preview':self.preview}
    def compose_config(self,mode,port):
        env={'WO_BROKER':'redis://broker:6379','WO_SECRET_KEY':self.config['secret'],'WO_HOST':'127.0.0.1','WO_PORT':str(port),'WO_DEFAULT_NODES':'1','WEB_CONCURRENCY':'2'}
        web={'platform':'linux/amd64','image':WEB_IMAGE,'restart':'no','volumes':['media:/webodm/app/media'],'environment':env}
        memory=engine_budget.choose(self.docker_memory,self.config.get('workerMemoryGiB'))
        node={'platform':'linux/amd64','image':GPU_IMAGE if mode!='cpu' else CPU_IMAGE,'restart':'no','volumes':['node-data:/var/www/data'],
              'command':['--parallel_queue_processing','1','--max_concurrency',str(self.config['threads'])],
              'mem_limit':f'{memory}m','memswap_limit':f'{memory+engine_budget.SWAP_MIB}m','cpus':float(self.config['threads'])}
        # A Docker quota limits CPU time, but the mesher can still see every
        # host CPU. Limit OpenMP teams and let waiting workers yield their time.
        node['environment']={'OMP_THREAD_LIMIT':str(self.config['threads']),'OMP_WAIT_POLICY':'PASSIVE'}
        if mode=='cuda':node['gpus']='all'
        if mode=='cdi':node['devices']=['nvidia.com/gpu=all']
        return {'services':{'db':{'platform':'linux/amd64','image':DB_IMAGE,'restart':'no','volumes':['db:/var/lib/postgresql/data']},'broker':{'image':'redis:7.0.10','restart':'no'},'node-odx-1':node,
          'webapp':{**web,'ports':[f'127.0.0.1:{port}:8000'],'entrypoint':['/bin/bash','-c','/webodm/wait-for-postgres.sh db /webodm/wait-for-it.sh -t 0 broker:6379 -- /webodm/start.sh'], 'depends_on':['db','broker','node-odx-1']},
          'worker':{**web,'entrypoint':['/bin/bash','-c','/webodm/wait-for-postgres.sh db /webodm/wait-for-it.sh -t 0 broker:6379 -- /webodm/wait-for-it.sh -t 0 webapp:8000 -- /webodm/worker.sh start'],'depends_on':['webapp']}},'volumes':{'db':{},'media':{},'node-data':{}}}
    def running_services(self,*,allow_stopped=False):
        running=set(self.compose('ps','--status','running','--services').split())
        if not running and allow_stopped:
            return False
        missing=ENGINE_SERVICES-running
        if missing:
            raise ValueError('Processing services not running: '+', '.join(sorted(missing))+
                             '. Check the odp-processing project in Docker. Restore missing services and reconnect. Keep other services running while work may be active.')
        return True

    def start(self,body):
        if self.engine_disabled:raise ValueError(self.message)
        if not self.engine_lock.acquire(False):raise ValueError('The engine is already starting or stopping.')
        started_here=False
        try:
            if self.ready: return self.status()
            self.fit_reads.clear()
            self.camera_attempts.clear()
            mode=body.get('mode','cpu')
            if mode not in ('cpu','cuda'):raise ValueError('Choose CPU or CUDA.')
            self.message='Checking Docker and preparing the processing engine. First download can take several minutes.'
            self.docker_memory=engine_budget.docker_memory(self.command(['info','--format','{{.MemTotal}}']))
            if self.compose_path.exists() and self.running_services(allow_stopped=True):
                previous=json.loads(self.compose_path.read_text());self.port=int(previous['services']['webapp']['ports'][0].split(':')[1])
                node=previous['services']['node-odx-1'];self.mode='cdi' if node.get('devices') else 'cuda' if node.get('gpus') else 'cpu'
                self.authenticate()
                self.running_services()
                # Reconnecting does not recreate the node. Keep submissions
                # and the displayed thread count aligned with its quota.
                self.config['threads']=int(node.get('cpus',self.config['threads']))
                self.worker=node
                self.ready=True;self.message='Reconnected with the existing settings. Finish active runs and stop the engine before changing settings.';self.clear_uploads();return self.status()
            requested=body.get('workerMemoryGiB',self.config.get('workerMemoryGiB'))
            engine_budget.choose(self.docker_memory,requested)
            self.config['threads']=max(1,min(os.cpu_count() or 2,int(body.get('threads',self.config['threads']))))
            self.config['workerMemoryGiB']=requested
            save_json(self.config_path,self.config)
            if mode=='cuda':
                tool=self.config.get('cdiTool')
                if tool and platform.system()=='Linux':
                    executable=Path(tool)
                    if executable.name!='nvidia-ctk' or not executable.is_file():raise ValueError('The configured local NVIDIA toolkit is missing.')
                    spec=self.root/'nvidia-cdi.yaml'
                    r=subprocess.run([str(executable),'cdi','generate','--nvidia-cdi-hook-path='+str(executable.with_name('nvidia-cdi-hook')),'--output='+str(spec)],capture_output=True,text=True,timeout=30)
                    if r.returncode:raise ValueError('NVIDIA device configuration failed: '+r.stderr[-500:])
                    for args in (['sudo','-n','install','-d','-m','755','/var/run/cdi'],['sudo','-n','install','-m','644',str(spec),'/var/run/cdi/odp-nvidia.yaml']):
                        r=subprocess.run(args,capture_output=True,text=True,timeout=15)
                        if r.returncode:raise ValueError('The local NVIDIA toolkit needs administrator setup. Install the standard NVIDIA Container Toolkit or use CPU.')
                self.command(['pull',GPU_IMAGE],1800)
                failures=[]
                for flags,m in [(['--gpus','all'],'cuda'),(['--device','nvidia.com/gpu=all'],'cdi')]:
                    try:
                        self.command(['run','--rm',*flags,'--entrypoint','nvidia-smi',GPU_IMAGE,'-L']);mode=m;break
                    except ValueError as e:failures.append(str(e))
                else:raise ValueError('CUDA is unavailable in Docker. Install the NVIDIA Container Toolkit / enable WSL2 GPU support, or choose CPU. '+failures[-1])
            with socket.socket() as s:s.bind(('127.0.0.1',0));self.port=s.getsockname()[1]
            configuration=self.compose_config(mode,self.port)
            self.worker=configuration['services']['node-odx-1']
            save_json(self.compose_path,configuration);self.mode=mode
            started_here=True
            self.compose('up','-d',timeout=1800)
            self.message='WebODM is preparing its database and viewers.'
            deadline=time.monotonic()+240
            while time.monotonic()<deadline:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/',timeout=3) as r:
                        if r.status==200:break
                except Exception:time.sleep(2)
            else:raise ValueError('WebODM did not become ready. Check the engine log and Docker memory allocation.')
            self.authenticate()
            self.running_services()
            self.ready=True;self.message='WebODM and ODX are ready. '+('CPU processing.' if mode=='cpu' else 'CUDA container access confirmed. Supported stages use the GPU.')
            self.clear_uploads()
            return self.status()
        except Exception as e:
            self.message='Engine start failed: '+str(e)
            if started_here:
                # Even a fresh Compose start can resume work from retained volumes.
                # Keep the authenticated session until the activity check finishes.
                try:
                    if not self.token:raise ValueError('WebODM is not connected.')
                    self._stop_services(cleanup=False)
                except Exception:
                    self.message+=' Services may still be running. Check odp-processing in Docker and reconnect before stopping it.'
            self.ready=False;self.token=None;self.session=None;self.worker=None
            raise
        finally:self.engine_lock.release()
    def authenticate(self):
        # The local account and cookie are created inside this dedicated database only.
        script='''import json
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from rest_framework_jwt.settings import api_settings
c=json.loads(%r)
u,created=get_user_model().objects.get_or_create(username=c['user'])
u.is_superuser=True;u.is_staff=True;u.set_password(c['password']);u.save()
s=SessionStore();s['_auth_user_id']=str(u.pk);s['_auth_user_backend']='django.contrib.auth.backends.ModelBackend';s['_auth_user_hash']=u.get_session_auth_hash();s.save()
p=api_settings.JWT_PAYLOAD_HANDLER(u)
print('ODP_AUTH:'+json.dumps({'token':api_settings.JWT_ENCODE_HANDLER(p),'session':s.session_key}))
'''%json.dumps({'user':self.config['user'],'password':self.config['password']})
        out=self.compose('exec','-T','webapp','python','manage.py','shell',input=script)
        value=json.loads(next(x[9:] for x in out.splitlines() if x.startswith('ODP_AUTH:')));self.token=value['token'];self.session=value['session']
    def api(self,path,body=None,method=None,*,limit=None):
        if self.engine_disabled:raise ValueError(self.message)
        if not self.token:raise ValueError('Start processing first.')
        def decode(response):
            if limit is None:
                return json.load(response)
            raw=response.read(limit+1)
            if len(raw)>limit:
                raise ValueError('Engine log exceeds the automatic review limit.')
            return json.loads(raw)
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(f'http://127.0.0.1:{self.port}/api/'+path,data=data,method=method,headers={'Authorization':'JWT '+self.token,'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=45) as r:return decode(r)
        except urllib.error.HTTPError as e:
            if e.code==401:
                login=urllib.request.Request(f'http://127.0.0.1:{self.port}/api/token-auth/',data=json.dumps({'username':self.config['user'],'password':self.config['password']}).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(login,timeout=30) as r:self.token=json.load(r)['token']
                req.remove_header('Authorization');req.add_header('Authorization','JWT '+self.token)
                with urllib.request.urlopen(req,timeout=45) as r:return decode(r)
            detail=e.read().decode(errors='replace')[:1500]
            raise EngineError(e.code,detail)
    def docker_space(self):
        return None if self.engine_disabled else engine_space(platform.system(),Path.home(),os.environ.get('LOCALAPPDATA'))
    def options(self):return self.api('processingnodes/options/')
    def run_path(self,c,run):return f"projects/{run['project']}/tasks/{run['task']}/"
    def submit(self,body):
        if not self.submit_lock.acquire(False):raise ValueError('Another upload or run change is active.')
        try:
            if not self.ready:raise ValueError('Start processing first.')
            return self.submit_locked(body)
        finally:self.submit_lock.release()
    def submit_locked(self,body):
        if self.busy.is_set():raise ValueError('A capture is already uploading. Wait for it to finish.')
        c=self.read(body['id'])
        paired=imagery.audit(c['files'])['pairedRaw']
        if paired and body.get('pairedRaw') not in ('jpeg','both'):
            raise ValueError('Choose JPEG only or include both files for matched RAW and JPEG pairs.')
        omit=photo_review.omissions(c,body,paired)
        if body.get('controlSource')=='uploaded':
            sidecar=next((f['name'] for f in c['files'] if f['name'].casefold()=='gcp_list.txt'),'gcp_list.txt')
            photo_review.check_sidecar(self.capture_path(c['id'])/'media'/sidecar,omit)
        media=[f for f in c['files'] if f['name'] not in omit and Path(f['name']).suffix.lower() in IMAGES|VIDEOS|{'.srt'}]
        scan_warnings=photo_review.submission_warnings(media,body)
        for f in media:
            if Path(f['name']).suffix.lower() in ('.tif','.tiff'):
                photo_review.guard_tiff(self.capture_path(c['id'])/'media'/f['name'])
        if sum(f['kind']=='photo' for f in media)<2 and not any(f['kind']=='video' for f in media):raise ValueError('Import at least two photos or one video. Other records stay in the capture archive.')
        low=engine_warning(self.docker_space(),sum(f['size'] for f in media))
        if low and body.get('acceptLowSpace') is not True:raise ValueError(low+' Free space on that drive, or confirm that you want to continue.')
        preset=body.get('preset','survey')
        if preset not in PRESETS:raise ValueError('Unknown processing preset.')
        overrides=body.get('options',{})
        if not isinstance(overrides,dict):raise ValueError('Engine options must be an object.')
        opts={**PRESETS[preset]['options'],**overrides,'max-concurrency':self.config['threads']}
        if 'geo' in opts:
            raise ValueError('Select a camera position source instead of entering an engine file path.')
        positions,geo=camera_positions.resolve(self,c,body,[f for f in media if f['kind']=='photo'])
        if geo is not None:
            if 'gps-accuracy' in opts or opts.get('gps-z-offset'):
                raise ValueError('Remove gps-accuracy and gps-z-offset before using reviewed camera positions.')
            media.append(dict(name='geo.txt',kind='generated',size=len(geo),sha256=positions['sha256']))
        available=self.options();available=available.get('options',[]) if isinstance(available,dict) else available
        names={o['name'] for o in available}
        if not set(opts)<=names:raise ValueError('Options not supported by this engine: '+', '.join(sorted(set(opts)-names)))
        with self.lock:
            latest=self.read(c['id'])
            if any(latest.get(k)!=c.get(k) for k in ('files','reviewRevision','register')):
                raise ValueError('Capture inputs changed. Refresh and review the selection before processing.')
            prepared,book,generated=self.field.prepare(c,body,media,opts)
            prepared['positions']=positions
            # Keep the submission record separate from settings on a later restart.
            if self.worker:
                limit=engine_budget.configured_mib(self.worker.get('mem_limit'))
                if limit is not None:prepared['workerLimitMiB']=limit
            prepared['omittedPhotos']=list(omit.values())
            if scan_warnings:prepared['photoWarnings']=scan_warnings
        self.busy.set()
        run={'id':uuid.uuid4().hex,'created':now(),'preset':preset,'mode':self.mode,'engineImage':CPU_IMAGE if self.mode=='cpu' else GPU_IMAGE,'options':opts,'status':'Uploading','uploaded':0,'total':len(media),**prepared}
        frozen=None
        try:
            folder=self.field.freeze(c,run,book,generated)
            if geo is not None:
                (folder/'geo.txt').write_bytes(geo)
            frozen=folder
            project=self.api('projects/',{'name':c['name'],'description':'OpenDronePlanner capture '+c['id']})
            run['project']=project['id']
            task=self.api(f"projects/{project['id']}/tasks/",{'name':c['name'],'partial':True,'auto_processing_node':True,'options':[{'name':k,'value':v} for k,v in opts.items()]})
            run['task']=task['id'];self.save_run(c['id'],run)
            for f in media:
                p=(frozen if f['kind']=='generated' else self.capture_path(c['id'])/'media')/f.get('stored',f['name'])
                with p.open('rb') as source:
                    if hashlib.file_digest(source,'sha256').hexdigest()!=f['sha256']:raise ValueError('An imported file changed on disk: '+f['name'])
                self.send_file(self.run_path(c,run)+'upload/',p,f['name'])
                run['uploaded']+=1;self.save_run(c['id'],run)
            response=self.api(self.run_path(c,run)+'commit/',{})
            run['status']=STATUS.get(response.get('status'),'Queued');self.save_run(c['id'],run);return self.read(c['id'])
        except Exception as e:
            if frozen is None:
                # Nothing reached the engine. Do not record a run without its exact inputs.
                shutil.rmtree(self.capture_path(c['id'])/'run-inputs'/run['id'],ignore_errors=True)
                raise
            run['status']='Upload failed';run['error']=str(e)
            self.save_run(c['id'],run);raise
        finally:self.busy.clear()
    def send_file(self,path,file,name):
        boundary='odp'+uuid.uuid4().hex
        head=(f'--{boundary}\r\nContent-Disposition: form-data; name="images"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        tail=f'\r\n--{boundary}--\r\n'.encode();conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=180)
        try:
            conn.putrequest('POST','/api/'+path);conn.putheader('Authorization','JWT '+self.token);conn.putheader('Content-Type','multipart/form-data; boundary='+boundary);conn.putheader('Content-Length',str(len(head)+file.stat().st_size+len(tail)));conn.endheaders();conn.send(head)
            with file.open('rb') as f:
                while b:=f.read(1024*1024):conn.send(b)
            conn.send(tail);response=conn.getresponse();content=response.read()
            if response.status>=300:raise ValueError('WebODM rejected '+file.name+': '+content.decode(errors='replace')[:500])
        finally:conn.close()
    @contextmanager
    def review_asset(self,cid,rid,asset,in_delivery):
        with ExitStack() as stack:
            if not in_delivery:
                try:stack.enter_context(self.delivery())
                except ValueError as exc:raise ReviewDeferred from exc
            with self.asset_response(cid,rid,asset) as response:
                yield response

    def count_shots(self,cid,run,in_delivery=False):
        """WebODM images_count can include non-image inputs. Count reconstructed features separately."""
        record=None
        try:
            with self.review_asset(cid,run['id'],'shots.geojson',in_delivery) as resp:
                length=getattr(resp,'headers',{}).get('Content-Length')
                if length is not None and not 0<int(length)<=24*1024**2:
                    raise ValueError('Unexpected camera result length.')
                data=resp.read(24*1024**2+1)
            if len(data)>24*1024**2 or (length is not None and int(length)!=len(data)):
                raise ValueError('Incomplete or oversized camera result.')
            body=json.loads(data,object_pairs_hook=control_fit.unique_fields)
            if (body.get('type')=='FeatureCollection' and isinstance(body['features'],list)
                    and all(f.get('type')=='Feature' for f in body['features'])):
                record=dict(count=len(body['features']),sha256=hashlib.sha256(data).hexdigest(),
                            time=run.get('processingTime'))
        except engine_review.TaskChanged:
            raise
        except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError,http.client.HTTPException):
            pass
        if record is None:run.pop('shotRecord',None)
        else:run['shotRecord']=record

    def refresh_cameras(self,cid,runs,in_delivery,poll):
        """Read again on explicit review or transfer. Limit retries on unreadable files."""
        instant=time.monotonic()
        self.camera_attempts={k:t for k,t in self.camera_attempts.items() if t>instant-300}
        def last(run):return self.camera_attempts.get((cid,run['id']),0)
        remaining=4
        changed=False
        for run in sorted(reversed(runs),key=last) if poll else runs:
            if run.get('engineRemoved'):continue
            previous=run.get('shotRecord')
            key=(cid,run['id'])
            if run.get('status')!='Completed' or 'shots.geojson' not in run.get('assets',[]):
                run.pop('shotRecord',None)
                self.camera_attempts.pop(key,None)
            else:
                if poll and (previous or remaining<=0 or last(run)>instant):continue
                try:self.count_shots(cid,run,in_delivery)
                except ReviewDeferred:continue
                remaining-=1
                if run.get('shotRecord'):self.camera_attempts.pop(key,None)
                else:self.camera_attempts[key]=time.monotonic()+60
            changed |= previous!=run.get('shotRecord')
        return changed

    def refresh(self,cid,*,delivery_run=None,poll=False):
        active=('Queued','Processing','Updating')
        waiting={r['id'] for r in self.read(cid)['runs'] if r['status'] in active}
        try:c=self.refresh_runs(cid,delivery_run=delivery_run,poll=poll)
        except engine_review.TaskChanged:
            if not poll or delivery_run is not None:raise
            # The preflight persisted the invalidation. Send it to the open viewer now.
            return self.read(cid)
        if any(r['id'] in waiting and r['status'] not in active for r in c['runs']):self.clear_uploads()
        return c
    def clear_uploads(self):
        try:
            if not self.ready or self.active():return False
        except (ValueError,OSError,subprocess.TimeoutExpired,http.client.HTTPException):
            return False
        return self._remove_settled_uploads()

    def _remove_settled_uploads(self):
        """Only after checking for idle work. Chunked uploads and exports use other names."""
        try:
            self.compose('exec','-T','webapp','find','/webodm/app/media/tmp','-maxdepth','1','-type','f','-name','tmp*.upload','-mmin','+5','-delete',timeout=60)
            return True
        except (ValueError,OSError,subprocess.TimeoutExpired,http.client.HTTPException):
            # Leftovers cost space, never results. The next start tries again.
            return False
    def refresh_runs(self,cid,*,delivery_run=None,poll=False):
        with self.lock:
            c=self.read(cid)
            if not self.ready:return c
            if poll and (self.delivery_lock.locked() or self.engine_lock.locked()):
                return c
            runs=[r for r in c['runs'] if delivery_run is None or r['id']==delivery_run]
            for run in runs:
                if 'task' not in run or run.get('engineRemoved') or run['status'] in ('Uploading','Upload failed'):continue
                try:t=self.api(self.run_path(c,run))
                except EngineError as error:
                    if error.code!=404:raise
                    # Deleted in the full WebODM window. Other runs in this capture stay usable.
                    self.forget_task(run);continue
                changing=pending(t)
                completed=not changing and t.get('status')==40
                if run['status']=='Completed' and (not completed or t.get('processing_time')!=run.get('processingTime')):
                    run['upstreamChanged']=True
                if not completed or t.get('processing_time')!=run.get('processingTime'):
                    run.pop('shotRecord',None)
                    run.pop('engineReview',None)
                    run.pop('controlFit',None)
                run.update(status='Updating' if changing else STATUS.get(t.get('status'),'Queued'),
                           progress=0 if changing else t.get('running_progress',0),
                           assets=(t.get('available_assets') or []) if completed else [],
                           error=None if changing else t.get('last_error'),
                           processingTime=None if changing else t.get('processing_time'),
                           imagesCount=None if changing else t.get('images_count'),
                           statistics=t.get('statistics') if completed else None)
            # The asset resolver checks the persisted run allowlist first.
            self.write(c)
            in_delivery=delivery_run is not None
            if in_delivery:poll=False
            changed=self.refresh_cameras(cid,runs,in_delivery,poll)
            # A small, recent digest per run prevents eviction loops on long
            # histories. Review never-read runs first, then the oldest read.
            now_time=time.monotonic()
            self.fit_reads={k:v for k,v in self.fit_reads.items() if v[0]>now_time-300}
            folder=self.capture_path(cid)
            base=folder/'run-inputs'
            def order(run):
                return self.fit_reads.get(base/run['id']/'gcp_list.txt',(0,))[0]
            remaining=control_fit.POLL_READS
            def read_fit(rid,asset):
                nonlocal remaining
                if poll and remaining<=0:raise ReviewDeferred
                remaining-=1
                return self.review_asset(cid,rid,asset,in_delivery)
            for run in sorted(reversed(runs),key=order) if poll else runs:
                if run.get('engineRemoved'):continue
                previous=run.get('engineReview'),run.get('controlFit')
                if (run.get('control') or {}).get('source')=='register':
                    path=base/ident(run['id'])/'gcp_list.txt'
                    try:
                        fit=control_fit.review(run,c['files'],path,lambda asset:read_fit(run['id'],asset),
                                               recent=self.fit_reads,poll=poll,
                                               save_review=lambda *args:control_photos.save(folder,run,*args))
                    except ReviewDeferred:
                        pass  # No transfer took place. Preserve the most recent review.
                    else:
                        if fit is not None:run['controlFit']=fit
                        else:run.pop('controlFit',None)
                else:run.pop('controlFit',None)
                engine_review.review(run,lambda:self.api(self.run_path(c,run)+'output/?line=0',limit=engine_review.MAX_LOG),
                                     poll=poll)
                changed |= previous!=(run.get('engineReview'),run.get('controlFit'))
            if changed:self.write(c)
            return c

    def control_views(self,body,*,image=False):
        """A submitted point and its originals, without opening or changing the current register."""
        cid,rid=ident(body.get('id')),ident(body.get('run'))
        expected=body.get('inspection')
        point=body.get('point')
        with self.lock:
            c=self.read(cid)
            run=survey.lookup(c['runs'],rid)
            folder=self.capture_path(cid)
            views=control_photos.observations(folder,run,c['files'],point,expected)
            if not image:
                return dict(id=cid,run=rid,point=point,inspection=expected,views=views)
            name=filename(body.get('photo'))
            survey.lookup(views,name,'photo')
            f=survey.lookup(c['files'],name,'name')
            window=survey.window_bounds(body,f['width'],f['height'])
        try:
            data=survey.photo_preview(f,folder/'media'/name,window,lossless=window is not None)
        except photo_bytes.TemporaryPhotoError:
            raise
        except (OSError,ValueError):
            raise ValueError('Cannot verify the original photo. Restore the original bytes and try again.') from None
        with self.lock:
            current=self.read(cid)
            control_photos.require_review(survey.lookup(current['runs'],rid),expected)
            if survey.lookup(current['files'],name,'name')['sha256']!=f['sha256']:
                raise ValueError('The original changed. Reopen Results.')
        return data

    @staticmethod
    def forget_task(run):
        """The recorded inputs, settings and metrics stay. The engine no longer has outputs to offer."""
        run['engineRemoved']=now();run['assets']=[]
        if run['status'] in ('Queued','Processing','Updating'):run['status']='Removed'
    def control(self,body):
        if not self.submit_lock.acquire(False):
            raise ValueError('Wait for the current upload or run change to finish.')
        try:
            # Hold the same lock as a streamed output until the task and its
            # local asset list have both changed. Release it before cleanup.
            with self.delivery():
                current=self.control_locked(body)
            if current is not None:
                self.clear_uploads()
                return current
            return self.refresh(body['id'])
        finally:
            self.submit_lock.release()
    def control_locked(self,body):
        c=self.read(body['id']);run=next(r for r in c['runs'] if r['id']==body['run'])
        action=body['action']
        if action not in ('cancel','restart','remove'):raise ValueError('Unsupported task action.')
        if self.busy.is_set():raise ValueError('Wait for the current upload to finish.')
        if 'task' not in run or run.get('engineRemoved'):raise ValueError('The engine has no copy of this run.')
        if run['status']=='Updating':raise ValueError('Wait for the current engine action to finish and refresh the run.')
        if action=='remove' and run['status'] not in ('Completed','Failed','Canceled','Upload failed'):
            raise ValueError('Cancel this run or wait for it to finish before removing its engine copy.')
        if action=='remove':
            with self.lock, self.storage.lock:
                path = self.capture_path(c['id'])
                directory(path.parent)
                directory(path)
                current = bin_record(path,c['id'])
                target = survey.lookup(current['runs'],run['id'])
                if target != run or any(r is not target and r.get('task') == run['task'] for r in current['runs']):
                    raise ValueError('This task changed or is shared. Check the run before retrying.')
                self.unique_tasks(path,[run])
                self.remove_task(current,target)
                self.forget_task(target)
                self.write(current)
            return current
        self.api(self.run_path(c,run)+action+'/',{})
        if action=='restart':
            with self.lock:
                current=self.read(c['id'])
                entry=survey.lookup(current['runs'],run['id'])
                entry.setdefault('restarts',[]).append(now())
                withhold_outputs(entry,'Queued')
                self.write(current)
    def activity(self,cid,rid):
        """Read only the current task's recent output. Do not persist the sample."""
        c = self.read(cid)
        run = survey.lookup(c['runs'],rid)
        if (not self.ready or run.get('engineRemoved') or run.get('status') != 'Processing'
                or type(run.get('project')) is not int or run['project'] <= 0
                or not isinstance(run.get('task'),str) or not re.fullmatch(r'[\w-]{1,128}',run['task'],re.ASCII)):
            raise ValueError('Refresh the running task before checking its activity.')
        try:
            output = self.api(self.run_path(c,run)+f"output/?f=json&limit=-{engine_review.TAIL_LINES}",
                              limit=engine_review.MAX_TAIL)
            return engine_review.activity(output)
        except (OSError,ValueError,http.client.HTTPException):
            # Never expose a path or server response through the summary.
            return dict(lines=None,stage=None)
    def log(self,cid,rid):
        c=self.read(cid);run=next(r for r in c['runs'] if r['id']==rid)
        return self.api(self.run_path(c,run)+'output/?line=0')
    def stop(self):
        if self.engine_disabled:raise ValueError(self.message)
        if not self.engine_lock.acquire(False):raise ValueError('The engine is already starting or stopping.')
        try:
            if not self.ready:
                raise ValueError('Connect to the engine before stopping it so active work can be checked.')
            self._stop_services(cleanup=True)
            self.message='Processing stopped. Captures and results are retained.'
            return self.status()
        finally:self.engine_lock.release()

    def _stop_services(self,*,cleanup):
        """Stop or roll back a start with the engine lock already held."""
        if not self.submit_lock.acquire(False):raise ValueError('Wait for the current upload or run change to finish.')
        try:
            with self.delivery(engine=False):
                if not self.compose_path.exists():
                    raise ValueError('Missing engine configuration. Check odp-processing in Docker.')
                if cleanup:
                    self._require_idle()
                    self._remove_settled_uploads()
                # WebODM can accept work outside these locks during cleanup.
                self._require_idle()
                self.compose('stop',timeout=90)
                self.ready=False;self.token=None;self.session=None;self.worker=None
        finally:
            self.submit_lock.release()

    def pages(self,path):
        seen=set()
        while path:
            if path in seen:raise ValueError('WebODM returned a repeated results page.')
            seen.add(path);data=self.api(path)
            if isinstance(data,list):yield from data;return
            if not isinstance(data,dict) or not isinstance(data.get('results'),list):
                raise ValueError('WebODM returned an unreadable results page. Check active work before retrying.')
            yield from data['results']
            link=data.get('next')
            if not link:return
            parsed=urllib.parse.urlsplit(link)
            if parsed.netloc and parsed.netloc!=f'127.0.0.1:{self.port}':raise ValueError('Unexpected WebODM pagination host.')
            if not parsed.path.startswith('/api/'):raise ValueError('Unexpected WebODM pagination path.')
            path=parsed.path[5:]+('?' + parsed.query if parsed.query else '')
    def active(self):
        if self.busy.is_set() or self.delivery_lock.locked():return True
        return self.ready and self._upstream_active()

    def _require_idle(self):
        """Called with local uploads, deliveries and engine changes excluded."""
        if self.busy.is_set() or self._upstream_active():
            raise ValueError('Cancel or finish active processing before stopping the engine.')

    def _upstream_active(self):
        for project in self.pages('projects/'):
            tasks=self.pages(f"projects/{project['id']}/tasks/")
            if any(not t.get('partial') and (t.get('status') not in (30,40,50)
                   or t.get('pending_action') is not None) for t in tasks):return True
        return False

    @contextmanager
    def delivery(self,*,engine=True):
        """Protect the source through the last read and response write."""
        if not self.delivery_lock.acquire(False):
            raise ValueError('An export, download or capture move is already active.')
        try:
            if engine and self.engine_lock.locked():
                raise ValueError('Wait for the engine to finish starting or stopping.')
            if engine and not self.ready:
                raise ValueError('Start the engine to use this run. Saved snapshots work offline.')
            yield
        finally:
            self.delivery_lock.release()

    def asset_response(self,cid,rid,asset):
        c=self.read(cid);r=next(x for x in c['runs'] if x['id']==rid)
        if r['status']!='Completed' or asset not in r.get('assets',[]):raise ValueError('This output is not available.')
        filename(asset)
        try:
            task=self.api(self.run_path(c,r))
        except EngineError as error:
            if error.code!=404:raise
            task={}
        if (pending(task) or task.get('status')!=40 or task.get('processing_time')!=r.get('processingTime')
                or asset not in (task.get('available_assets') or [])):
            with self.lock:
                current=self.read(cid)
                entry=survey.lookup(current['runs'],rid)
                if entry.get('task')==r.get('task') and not entry.get('engineRemoved'):
                    entry['upstreamChanged']=True
                    withhold_outputs(entry,'Updating')
                    self.write(current)
            raise engine_review.TaskChanged('The engine task changed. Refresh the run before downloading this output.')
        req=urllib.request.Request(f'http://127.0.0.1:{self.port}/api/'+self.run_path(c,r)+'download/'+asset,headers={'Authorization':'JWT '+self.token})
        return urllib.request.urlopen(req,timeout=120)
    def quality_summary(self,r):
        s=r.get('statistics') or {}
        findings=engine_review.messages((r.get('engineReview') or {}).get('codes'))
        notes=('<h3>Processing review</h3><ul>'+''.join(f'<li>{html.escape(item)}</li>' for item in findings)+'</ul>'
               if findings else '')
        def metric(n,scale=1):
            if type(n) not in (int,float) or not math.isfinite(n) or n<0:
                return 'Not reported'
            if scale==1 and type(n) is int:
                return f'{n:,}'
            value=n/scale
            return f'{value:.2g}' if 0<value<.01 else f'{value:,.2f}'
        values=[
            ('Input photos',sum(f['kind']=='photo' for f in r['inputs']) if 'inputs' in r else None),
            ('Reconstructed camera features',(r.get('shotRecord') or {}).get('count')),
            ('Engine file count',r.get('imagesCount')),
            ('Dense points',(s.get('pointcloud') or {}).get('points')),
            ('Covered area, m²',s.get('area')),('Average GSD, cm',s.get('gsd')),
            ('Processing time, minutes',r.get('processingTime'),60000)]
        rows=''.join(f'<tr><th>{label}</th><td>{metric(*value)}</td></tr>' for label,*value in values)
        return notes+'<table>'+rows+'</table><p>Engine-reported metrics. GSD describes image detail. Use independent checkpoints to assess the finished map.</p>'
    def position_diagram(self,c):
        gps=[f['gps'] for f in c['files'] if f.get('gps')]
        if not gps:return '<p>No readable photo positions were recorded.</p>'
        xs=[p[0] for p in gps];ys=[p[1] for p in gps];dx=max(max(xs)-min(xs),1e-6);dy=max(max(ys)-min(ys),1e-6)
        scale=min(800/(dx*max(.01,math.cos(math.radians(sum(ys)/len(ys))))),300/dy)
        sx=scale*max(.01,math.cos(math.radians(sum(ys)/len(ys))))
        dots=''.join(f'<circle cx="{40+(p[0]-min(xs))*sx:.1f}" cy="{340-(p[1]-min(ys))*scale:.1f}" r="5" fill="#33744f"/>' for p in gps)
        return '<svg viewBox="0 0 880 380" role="img" aria-label="Recorded photo positions"><rect width="880" height="380" fill="#edf3e8"/>'+dots+'</svg><p>Recorded photo positions in EXIF. North is up. This diagram does not establish image overlap, a flown track or survey accuracy.</p>'
    def camera_record(self,run):
        """Include private reference notes only in the capture archive, never the client handoff."""
        record=run.get('positions') or {}
        label=imagery.CAMERA_SOURCES[imagery.position_source(run)]
        rows=[f'Camera input · {label}']
        if 'matched' in record:
            rows.append(f"Matched {record['matched']} of {record['total']} selected photos")
        for key,field in [('heightNote','Source and height reference'),('basis','Method'),('sha256','Camera file SHA-256')]:
            if record.get(key):
                rows.append(f'{field} · {record[key]}')
        rows.extend(record.get('warnings',[]))
        return '<p>'+'<br>'.join(html.escape(v) for v in rows)+'</p>'
    def report(self,cid):
        return self.record_html(self.read(cid))
    def record_html(self,c):
        """Build the report and its accompanying manifest from the same saved record."""
        e=lambda x:html.escape(str(x or ''));rows=''.join(f"<tr><td>{e(f['name'])}</td><td>{e(f['kind'])}</td><td>{f['size']:,}</td><td><code>{f['sha256']}</code></td></tr>" for f in c['files'])
        def scope(r):
            if 'outputArchive' not in c:return ''
            if r['id']==c['outputArchive']['run']:
                return '<strong>Selected run · Outputs in this archive</strong>'
            return '<strong>Historical record · Saved status and measurements only. This run was not refreshed for the archive.</strong>'
        runs=''.join(f"""<section>{scope(r)}<h2>{e(r.get('status'))} · {e(r.get('created'))}</h2>
            <p>Engine mode · {e(r['mode'])}. Task · {e(r.get('task'))}</p>
            <p>Control source · {e((r.get('control') or {}).get('source','Unknown'))}.
            Control file SHA-256 · {e((r.get('control') or {}).get('hash') or 'None recorded')}</p>
            {self.camera_record(r)}
            <h3>Requested engine options</h3>
            {('<p>Worker memory limit at submission · '+e(r['workerLimitMiB'])+' MiB</p>') if r.get('workerLimitMiB') else ''}
            <pre>{e(json.dumps(r.get('options'),indent=2))}</pre>
            <p>{e(r.get('executionNotes'))}</p>{self.quality_summary(r)}{control_fit.report(r)}
            <p>Recorded outputs · {e(', '.join(r.get('assets',[])) or 'None recorded')}</p>
            <p>{e(r.get('error'))}</p></section>""" for r in c['runs'])
        mission=c.get('mission') or {};pts=mission.get('points',[])
        return f'''<!doctype html><html><meta charset="utf-8"><title>{e(c['name'])} | ODP report</title><style>body{{font:15px/1.6 system-ui;max-width:1000px;margin:50px auto;color:#173732;padding:24px}}h1{{font-size:38px}}h2{{border-bottom:1px solid #ddd}}table{{border-collapse:collapse;width:100%;font-size:11px}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #ddd;overflow-wrap:anywhere}}code{{font-size:9px}}pre{{white-space:pre-wrap}}section{{break-inside:avoid}}@media print{{body{{margin:0}}}}</style><p>OPENDRONEPLANNER · FLIGHT AND PROCESSING RECORD</p><h1>{e(c['name'])}</h1><p>Prepared {e(now())}<br>Client: {e(c.get('client'))}<br>Operator: {e(c.get('operator'))}</p><h2>Field record</h2><p>{e(c.get('notes')).replace(chr(10),'<br>')}</p><p>Linked plan: {e(mission.get('name','No plan linked'))}. Planned waypoints: {len(pts)}. Imported files: {len(c['files'])}.</p><h2>Findings</h2><p>{e(c.get('findings') or 'No reviewer findings entered.').replace(chr(10),'<br>')}</p><h2>Limitations and review</h2><p>{e(c.get('limitations') or 'No independent accuracy assessment recorded.').replace(chr(10),'<br>')}</p><p>Processing completion does not establish survey accuracy. Review coordinate and vertical references, independent checkpoints, image coverage and artifacts before relying on measurements. The linked route is a plan, not proof of the actual flight. This report includes location and media metadata.</p><h2>Recorded photo positions</h2>{self.position_diagram(c)}{runs}<h2>Original media manifest</h2><table><thead><tr><th>Name</th><th>Kind</th><th>Bytes</th><th>SHA-256</th></tr></thead><tbody>{rows}</tbody></table></html>'''.encode()
    def package(self,cid):
        c=self.read(cid);buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('report.html',self.record_html(c));z.writestr('capture-manifest.json',json.dumps(c,indent=2));z.writestr('README.txt','Open report.html in a browser and print to PDF. This packet contains private flight and media metadata. Large imagery and processing outputs are downloaded separately from ODP or WebODM. Checksums identify original imported media; they do not certify positional accuracy.\n')
            if c.get('mission'):z.writestr('flight.odp.json',json.dumps(c['mission'],indent=2))
        return buf.getvalue()

    def build_delivery(self,body):
        with self.delivery():
            rid=body['run']
            c=self.refresh(body['id'],delivery_run=rid);selected=body.get('assets',[])
            if not isinstance(selected,list) or not selected:raise ValueError('Choose at least one completed output.')
            if len(selected)!=len(set(selected)):raise ValueError('Choose each output only once.')
            run=survey.lookup(c['runs'],rid)
            if run['status']!='Completed':raise ValueError('Wait for processing to complete before creating a delivery.')
            if not set(selected)<=set(run.get('assets',[])):raise ValueError('The selected output is not available.')
            did=uuid.uuid4().hex;folder=self.capture_path(c['id'])/'deliveries';folder.mkdir(exist_ok=True)
            temp=folder/(did+'.partial');final=folder/(did+'.zip');receipt=[]
            try:
                with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
                    for asset in selected:
                        filename(asset)
                        with self.asset_response(c['id'],rid,asset) as source:
                            expected=int(source.headers.get('Content-Length','0'))
                            if expected and expected+1024**3>shutil.disk_usage(folder).free:raise ValueError('Insufficient disk space for this delivery. Download outputs separately.')
                            digest=hashlib.sha256();size=0
                            with z.open('outputs/'+asset,'w',force_zip64=True) as out:
                                while chunk:=source.read(1024*1024):
                                    if shutil.disk_usage(folder).free<len(chunk)+1024**3:raise ValueError('Disk space is low. Delivery stopped without removing any results.')
                                    out.write(chunk);digest.update(chunk);size+=len(chunk)
                            if expected and size!=expected:raise ValueError('An output download was incomplete. Retry the delivery.')
                            receipt.append({'name':asset,'bytes':size,'sha256':digest.hexdigest()})
                    latest=survey.lookup(self.refresh(c['id'],delivery_run=rid)['runs'],rid)
                    if (engine_review.output_revision(run)!=engine_review.output_revision(latest) or
                            not set(selected)<=set(latest.get('assets',[]))):
                        raise ValueError('The engine task changed during download. Retry after it finishes.')
                    reviewed=(run.get('controlFit') or {}).get('sha256')
                    if reviewed and any(f['name']==control_fit.ASSET and f['sha256']!=reviewed for f in receipt):
                        raise ValueError('The control result changed during download. Refresh and retry.')
                    cameras=(run.get('shotRecord') or {}).get('sha256')
                    if cameras and any(f['name']=='shots.geojson' and f['sha256']!=cameras for f in receipt):
                        raise ValueError('The camera result changed during download. Refresh and retry.')
                    c['outputArchive']=dict(run=rid,historicalRuns=[r['id'] for r in c['runs'] if r['id']!=rid])
                    z.writestr('report.html',self.record_html(c));z.writestr('capture-manifest.json',json.dumps(c,indent=2));z.writestr('output-checksums.json',json.dumps(receipt,indent=2))
                    if c.get('mission'):z.writestr('flight.odp.json',json.dumps(c['mission'],indent=2))
                temp.replace(final)
            except Exception:
                if temp.exists():temp.unlink()
                raise
            return {'id':did,'size':final.stat().st_size,'assets':receipt}
    def delivery_path(self,cid,did):
        p=self.capture_path(cid)/'deliveries'/(ident(did)+'.zip')
        if not p.is_file():raise ValueError('Delivery not found.')
        return p
