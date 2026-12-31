"""Local-only authenticated planning API. The desktop window owns its lifetime."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import secrets
import threading
import time
import urllib.request
import uuid

from planner import generate, review, DEFAULTS
from acquisition import CAMERAS, phone_summary
from formats import import_file, export_kmz, export_split
from terrain import apply_terrain
from processing import Processing
from atlas import Atlas
from background_maps import BackgroundMaps
import study
from app_version import VERSION
import photo_review
import capture_spacing
import exposure_log
import controller
from transfer import DATA as TRANSFER_DATA, save_json

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('ODP_DATA_DIR',str(Path.home()/'.local/share/opendroneplanner')))


class Service(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=64
    def __init__(self,port=0,offline=False,*,preview=False):
        if preview:study.check_preview_folder(DATA)
        self.study=study.load(DATA)
        self.preview=preview and not self.study
        self.token=secrets.token_urlsafe(32); self.offline=offline or bool(self.study) or self.preview; self.jobs={}; self.pool=ThreadPoolExecutor(max_workers=3)
        self.stop_event=threading.Event(); self.usb_lock=threading.Lock(); self.data_lock=threading.Lock(); self.started=time.time()
        self.controller=controller.ControllerSession(controller.transport(), TRANSFER_DATA)
        if not self.study:
            for folder in ('missions','presets','terrain','exports'): (DATA/folder).mkdir(parents=True,exist_ok=True,mode=0o700)
        super().__init__(('127.0.0.1',port),Handler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
        self.processing=Processing(DATA,study=self.study,preview=self.preview);self.native=False;self.downloads={}
        self.atlas=Atlas(self.processing)
        self.maps=BackgroundMaps(DATA,local_only=bool(self.study) or self.preview)
    def job(self,work):
        ident=uuid.uuid4().hex; future=self.pool.submit(work); self.jobs[ident]=future
        # Drop only completed old jobs; active copies must remain queryable.
        if len(self.jobs)>100:
            for k,f in list(self.jobs.items()):
                if f.done() and k!=ident: self.jobs.pop(k,None)
                if len(self.jobs)<=75: break
        return dict(job=ident)
    def usb(self,work,*,background=False):
        if self.offline: raise ValueError('Controller access is disabled in this test session.')
        if not self.usb_lock.acquire(blocking=False): raise ValueError('Controller is busy. Wait for the current operation.')
        def run():
            try:
                if self.stop_event.is_set(): raise ValueError('The planner is closing.')
                return work()
            finally: self.usb_lock.release()
        if not background: return run()
        # Reserve the device before queueing so a pending send also blocks desktop close.
        try: return self.job(run)
        except Exception:
            self.usb_lock.release()
            raise


class Handler(BaseHTTPRequestHandler):
    server: Service
    # Reuse a loopback connection across a survey's many image chunks.
    protocol_version='HTTP/1.1'
    timeout=60
    disable_nagle_algorithm=True
    def log_message(self,*args): pass
    def respond(self,value,status=200,mime='application/json'):
        data=json.dumps(value,allow_nan=False).encode() if mime=='application/json' else value
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data)))
        if status>=400 or self.server.stop_event.is_set():
            # An early refusal can leave the request body unread.
            self.send_header('Connection','close')
        self.send_header('Cross-Origin-Resource-Policy','same-origin'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        images = "'self' data: blob:" + ("" if self.server.study or self.server.preview else " https:")
        self.send_header('Content-Security-Policy',f"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src {images}; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):
            # A pan or photo change can cancel a pending preview.
            self.close_connection=True
    def authorized(self):
        if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}': return False
        origin=self.headers.get('Origin')
        return (not origin or origin==self.server.origin) and secrets.compare_digest(self.headers.get('X-ODP-Token',''),self.server.token)
    def stream_download(self,cid,kind,q):
        """Stream a saved archive or live engine output under the capture's delivery guard."""
        started=False
        try:
            with ExitStack() as stack:
                processing=self.server.processing
                stack.enter_context(processing.delivery(engine=kind=='asset'))
                if kind=='asset':
                    name=q['asset'][0]
                    source=stack.enter_context(processing.asset_response(cid,q['run'][0],name))
                    mime='application/octet-stream'
                    length=source.headers.get('Content-Length')
                    size=int(length) if length is not None else None
                else:
                    if kind=='client':
                        file=self.server.atlas.handoff(cid,q['delivery'][0]);name='client-map-review.zip'
                    else:
                        file=processing.delivery_path(cid,q['delivery'][0]);name='private-flight-record.zip'
                    source=stack.enter_context(file.open('rb'))
                    mime='application/zip'
                    size=os.fstat(source.fileno()).st_size
                if size is not None and size<0:
                    raise ValueError('Invalid download size.')
                self.send_response(200)
                self.send_header('Content-Type',mime)
                self.send_header('Content-Disposition','attachment; filename="'+name+'"')
                self.send_header('Cache-Control','no-store')
                if size is None:
                    self.send_header('Transfer-Encoding','chunked')
                else:
                    self.send_header('Content-Length',str(size))
                started=True
                self.end_headers()
                sent=0
                while chunk:=source.read(1024*1024):
                    sent+=len(chunk)
                    if size is None:
                        self.wfile.write(f'{len(chunk):x}\r\n'.encode())
                        self.wfile.write(chunk)
                        self.wfile.write(b'\r\n')
                    elif sent<=size:
                        self.wfile.write(chunk)
                    else:
                        raise ValueError('The output exceeded the declared size.')
                if size is None:
                    self.wfile.write(b'0\r\n\r\n')
                elif sent!=size:
                    raise ValueError('The output download was incomplete.')
        except Exception:
            if not started:raise
            # No second status line or JSON error inside the download. An
            # incomplete length or missing last chunk tells the client to retry.
            self.close_connection=True
    def do_GET(self):
        if self.server.stop_event.is_set():
            return self.respond({'error':'The planner is closing.'},503)
        if self.headers.get('Transfer-Encoding') or self.headers.get_all('Content-Length',[]) not in ([],['0']):
            return self.respond({'error':'Unexpected request body.'},400)
        if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}': return self.respond({'error':'Invalid host'},403)
        path=urlsplit(self.path).path
        if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none'):
            return self.respond({'error':'Cross-origin access refused'},403)
        if path=='/session.js':
            return self.respond(('window.ODP_TOKEN='+json.dumps(self.server.token)+';').encode(),mime='text/javascript')
        if path.startswith('/webodm/'):
            if not secrets.compare_digest(path.removeprefix('/webodm/'),self.server.processing.bridge) or not self.server.processing.ready: return self.respond({'error':'Start WebODM first'},403)
            self.send_response(302);self.send_header('Content-Length','0');self.send_header('Set-Cookie','sessionid='+self.server.processing.session+'; Path=/; HttpOnly; SameSite=Strict');self.send_header('Location',f'http://127.0.0.1:{self.server.processing.port}/dashboard/');self.end_headers();return
        if path.startswith('/api/'):
            ticket=parse_qs(urlsplit(self.path).query).get('ticket',[''])[0]
            grant=self.server.downloads.get(ticket)
            download_ok=path=='/api/processing/download' and grant and grant['expires']>time.time() and grant['query']==urlsplit(self.path).query.split('&ticket=')[0]
            if not self.authorized() and not download_ok: return self.respond({'error':'Session token required'},403)
            try:
                if self.server.study and path not in study.GET:
                    return self.respond({'error':study.NOTICE},403)
                if path=='/api/status':
                    result=dict(name='OpenDronePlanner',version=VERSION,root=str(ROOT),pid=os.getpid(),offline=self.server.offline,defaults=DEFAULTS,cameras=CAMERAS,maps=self.server.maps.status())
                    result['controller']='offline' if self.server.offline else controller.support()
                    if self.server.study:result['study']=self.server.study
                    if self.server.preview:result['preview']=True
                elif path=='/api/processing/status': result=self.server.processing.status()
                elif path=='/api/processing/captures': result=self.server.processing.captures()
                elif path=='/api/processing/library': result=self.server.atlas.index.library(self.server.atlas)
                elif path=='/api/processing/capture':
                    q=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
                    if self.server.study and 'product' in q:
                        result=study.for_product(self.server.atlas,q['id'][0],q['product'][0])
                    else:
                        result=self.server.processing.read(q['id'][0])
                elif path=='/api/processing/options': result=self.server.processing.options()
                elif path=='/api/processing/activity':
                    q=parse_qs(urlsplit(self.path).query);result=self.server.processing.activity(q['id'][0],q['run'][0])
                elif path=='/api/processing/log':
                    q=parse_qs(urlsplit(self.path).query);result=self.server.processing.log(q['id'][0],q['run'][0])
                elif path.startswith('/api/processing/download'):
                    q=parse_qs(urlsplit(self.path).query);cid=q['id'][0];kind=q['kind'][0]
                    if kind=='report': data=self.server.processing.report(cid);name='flight-report.html';mime='text/html'
                    elif kind=='packet': data=self.server.processing.package(cid);name='flight-delivery.zip';mime='application/zip'
                    elif kind in ('asset','prepared','client'):
                        return self.stream_download(cid,kind,q)
                    else:raise ValueError('Unknown download.')
                    self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Content-Disposition','attachment; filename="'+name+'"');self.end_headers();self.wfile.write(data);return
                elif path=='/api/library': result={kind:[{**json.loads(p.read_text()),'id':p.stem} for p in (DATA/kind).glob('*.json')] for kind in ('missions','presets')}
                elif path=='/api/draft': result=json.loads((DATA/'draft.json').read_text()) if (DATA/'draft.json').exists() else None
                elif path=='/api/profile': result=json.loads((DATA/'profile.json').read_text()) if (DATA/'profile.json').exists() else None
                elif path.startswith('/api/job/'):
                    future=self.server.jobs.get(path.rsplit('/',1)[-1])
                    if future is None: raise ValueError('Job not found.')
                    result=dict(done=future.done())
                    if future.done(): result['result']=future.result()
                else: return self.respond({'error':'Not found'},404)
                return self.respond(result)
            except Exception as e: return self.respond({'error':str(e)},400)
        asset_root=(ROOT/'web/dist').resolve()
        target=(asset_root/('index.html' if path=='/' else path.lstrip('/'))).resolve()
        if not target.is_relative_to(asset_root) or not target.is_file(): return self.respond({'error':'Not found'},404)
        return self.respond(target.read_bytes(),mime=mimetypes.guess_type(target)[0] or 'application/octet-stream')
    def refuse_local_action(self,message):
        # An unread POST body can cause Windows to reset a loopback connection
        # before the caller receives the refusal. Consume small JSON bodies only.
        lengths=self.headers.get_all('Content-Length',[])
        if (not self.headers.get('Transfer-Encoding') and len(lengths)==1
                and re.fullmatch('[0-9]{1,5}',lengths[0]) and int(lengths[0])<=65536):
            self.rfile.read(int(lengths[0]))
        return self.respond({'error':message},403)

    def do_POST(self):
        if self.server.stop_event.is_set():
            return self.respond({'error':'The planner is closing.'},503)
        if not self.authorized(): return self.respond({'error':'Session token or origin invalid'},403)
        if self.server.study and urlsplit(self.path).path not in study.POST:
            return self.refuse_local_action(study.NOTICE)
        if self.server.preview and urlsplit(self.path).path in (
                '/api/controller','/api/remember-slot','/api/controller-profile','/api/transfer','/api/restore','/api/reset-slot'):
            return self.refuse_local_action('Controller access is disabled in the local preview.')
        if self.server.preview and urlsplit(self.path).path in (
                '/api/processing/start','/api/processing/stop','/api/processing/open',
                '/api/processing/submit','/api/processing/control'):
            return self.refuse_local_action(self.server.processing.message)
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:
            return self.respond({'error':'A single content length is required.'},400)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if urlsplit(self.path).path=='/api/processing/maps/chunk':
                q=parse_qs(urlsplit(self.path).query)
                return self.respond(self.server.atlas.chunk(q['id'][0],q['upload'][0],int(q['offset'][0]),self.rfile,length))
            if urlsplit(self.path).path=='/api/processing/upload':
                q=parse_qs(urlsplit(self.path).query)
                return self.respond(self.server.processing.upload(q['id'][0],q['name'][0],int(q['offset'][0]),int(q['total'][0]),self.rfile,length))
            if not 0<length<=40*1024*1024: raise ValueError('Request must be under 40 MB.')
            body=json.loads(self.rfile.read(length)); path=urlsplit(self.path).path
            if path.startswith('/api/processing/maps/'):
                op=path.rsplit('/',1)[-1]
                if op in ('backgrounds','background-info','background'):
                    result=self.server.maps.command(self.server.atlas,op,body)
                    if op=='background':
                        return self.respond(result,mime='image/png')
                elif op in ('cache','client','copy'):
                    result=self.server.job(lambda:self.server.atlas.command(op,body))
                else:
                    result=self.server.atlas.command(op,body)
                    if op=='preview':
                        return self.respond(result,mime='image/png')
                    if op in ('relief','difference'):
                        return self.respond(result,mime='application/octet-stream')
                    if op in ('report','viewer'):
                        return self.respond(result,mime='text/html; charset=utf-8')
            elif path=='/api/processing/find-targets':
                from target_search import search
                result=search(self.server.processing,self.server.atlas,body)
            elif path in ('/api/processing/thumbnail','/api/processing/inspect-photo'):
                result=photo_review.inspect(self.server.processing,body,path.endswith('thumbnail'))
                return self.respond(result,mime='image/jpeg')
            elif path=='/api/processing/photo-review':
                result=photo_review.change(self.server.processing,body)
            elif path=='/api/processing/control-views':
                result=self.server.processing.control_views(body)
            elif path=='/api/processing/control-photo':
                data=self.server.processing.control_views(body,image=True)
                return self.respond(data,mime='image/png' if body.get('window') is not None else 'image/jpeg')
            elif path=='/api/processing/scan-photo':
                result=photo_review.scan(self.server.processing,body)
            elif path=='/api/processing/spacing':
                capture=(study.for_product(self.server.atlas,body['id'],body.get('studyProduct'))
                         if self.server.study else self.server.processing.read(body['id']))
                result=capture_spacing.review(capture,body)
            elif path=='/api/processing/exposure-log':
                result=exposure_log.review(self.server.processing,body)
            elif path in ('/api/processing/camera-preview','/api/processing/camera-export'):
                from camera_positions import preview
                export=path.endswith('camera-export')
                result=preview(self.server.processing,body,export)
                if export:
                    return self.respond(result,mime='text/plain; charset=utf-8')
            elif path.startswith('/api/processing/field/'):
                op=path.rsplit('/',1)[-1]
                result=self.server.processing.field.command(op,body)
                if op in ('photo','export'):
                    return self.respond(result,mime='image/jpeg' if op=='photo' else 'text/plain; charset=utf-8')
            elif path=='/api/processing/download-ticket':
                q=urlencode({k:str(body[k]) for k in ('id','kind','run','asset','delivery') if k in body});ticket=secrets.token_urlsafe(32)
                self.server.downloads={k:v for k,v in self.server.downloads.items() if v['expires']>time.time()}
                self.server.downloads[ticket]={'query':q,'expires':time.time()+120}
                result={'url':'/api/processing/download?'+q+'&ticket='+ticket}
            elif path=='/api/processing/delivery': result=self.server.job(lambda:self.server.processing.build_delivery(body))
            elif path=='/api/processing/import-check': result=self.server.processing.import_check(body)
            elif path=='/api/processing/storage':
                if self.server.preview and body.get('op') not in ('deleted','discard','restore','erase','upgrade'):
                    raise ValueError('This preview keeps captures in its own folder. Use the installed app to connect drives.')
                if body.get('op')=='browse':
                    if not self.server.native:raise ValueError('Enter the folder path. The folder window opens in the desktop app.')
                    result=self.server.job(lambda:self.server.processing.pick_folder(self.server.stop_event))
                elif body.get('op') in ('discard','restore','erase','upgrade'):
                    result=self.server.job(lambda:self.server.processing.bin(body,self.server.atlas.custody()))
                elif body.get('op')=='deleted':result=self.server.processing.bin(body)
                elif body.get('op')=='move':
                    result=self.server.job(lambda:self.server.processing.move(body,self.server.atlas.custody()))
                else:result=self.server.processing.storage_command(body)
            elif path=='/api/processing/create': result=self.server.processing.create(body)
            elif path=='/api/processing/notes': result=self.server.processing.notes(body)
            elif path=='/api/processing/start': result=self.server.job(lambda:self.server.processing.start(body))
            elif path=='/api/processing/stop':
                if self.server.processing.active():raise ValueError('Cancel or finish active processing before stopping the engine.')
                result=self.server.job(self.server.processing.stop)
            elif path=='/api/processing/submit': result=self.server.job(lambda:self.server.processing.submit(body))
            elif path=='/api/processing/refresh':
                result=self.server.processing.refresh(body['id'],poll=body.get('poll') is True)
            elif path=='/api/processing/control': result=self.server.processing.control(body)
            elif path=='/api/processing/open':
                if not self.server.processing.ready:raise ValueError('Start processing first.')
                url=self.server.origin+'/webodm/'+self.server.processing.bridge
                if self.server.native:self.server.processing.open_request=url
                result={'url':url,'native':self.server.native}
            elif path=='/api/draft':
                review(body['mission'])
                with self.server.data_lock: save_json(DATA/'draft.json',body['mission'])
                result=dict(saved=True)
            elif path=='/api/phone': result=phone_summary(body.get('csv'),body.get('reference'),body.get('repeat'))
            elif path in ('/api/coverage','/api/coverage/practice'):
                import site_coverage
                result=site_coverage.practice(body) if path.endswith('/practice') else site_coverage.plan(body)
            elif path=='/api/field-target':
                from target_print import layout,render
                plan=layout(body)
                if body.get('print') is True:
                    return self.respond(render(plan),mime='application/pdf')
                result=plan
            elif path=='/api/generate': result=generate(body['mission'])
            elif path=='/api/review': result=review(body['mission'])
            elif path=='/api/import':
                result=import_file(body['name'],base64.b64decode(body['data'],validate=True))
                if result.get('profile'): save_json(DATA/'profile.json',result['profile'])
            elif path=='/api/save':
                kind=body.get('kind','missions')
                if kind not in ('missions','presets'): raise ValueError('Unknown library type.')
                ident=body.get('id') or uuid.uuid4().hex
                if not ident or any(c not in 'abcdef0123456789' for c in ident): raise ValueError('Invalid mission ID.')
                value=body['value']
                if kind=='missions': review(value)
                save_json(DATA/kind/(ident+'.json'),value); result=dict(id=ident)
            elif path=='/api/archive':
                kind=body['kind']; ident=body['id']
                if kind not in ('missions','presets') or not ident or any(c not in 'abcdef0123456789' for c in ident): raise ValueError('Invalid library item.')
                original=DATA/kind/(ident+'.json'); original.rename(original.with_suffix('.archived')); result=dict(archived=True)
            elif path=='/api/terrain-file':
                data=base64.b64decode(body['data'],validate=True)
                if len(data)>28*1024*1024: raise ValueError('Crop the DEM to less than 28 MB before importing.')
                ident=hashlib.sha256(data).hexdigest(); (DATA/'terrain'/(ident+'.tif')).write_bytes(data); result=dict(id=ident)
            elif path=='/api/map-provider': result=self.server.maps.choose(body)
            elif path=='/api/terrain':
                if body['source']=='usgs':
                    self.server.maps.require_online()
                result=self.server.job(lambda:apply_terrain(body['mission'],body['source'],DATA/'terrain',self.server.stop_event))
            elif path=='/api/search':
                self.server.maps.require_online()
                query=str(body['query'])[:250]
                def search():
                    req=urllib.request.Request('https://nominatim.openstreetmap.org/search?'+urlencode(dict(q=query,format='json',limit=5)),headers={'User-Agent':f'OpenDronePlanner/{VERSION} (https://github.com/nfredmond/OpenDronePlanner)'})
                    with urllib.request.urlopen(req,timeout=20) as r: return json.load(r)
                result=self.server.job(search)
            elif path=='/api/export':
                m=body['mission']; kind=body.get('format','kmz')
                if kind=='kmz': data=export_kmz(m)
                elif kind=='split': data=export_split(m)
                else: raise ValueError('Unknown export type.')
                result=dict(data=base64.b64encode(data).decode(),extension='zip' if kind=='split' else 'kmz')
            elif path=='/api/controller':
                usb=self.server.controller
                result=self.server.usb((lambda:usb.inspect(body['slot'])) if 'slot' in body else usb.scan,background=True)
            elif path=='/api/remember-slot':
                result=self.server.usb(lambda:self.server.controller.pair(body.get('review')),background=True)
            elif path=='/api/controller-profile':
                def load_profile():
                    profile=self.server.controller.profile(body.get('review'))
                    save_json(DATA/'profile.json',profile)
                    return profile
                result=self.server.usb(load_profile,background=True)
            elif path=='/api/transfer':
                def send():
                    if not isinstance(body.get('original'),bool): raise ValueError('Choose a planned or original mission.')
                    data=(base64.b64decode(body['mission']['sourceOriginal'],validate=True)
                          if body['original'] else export_kmz(body['mission']))
                    return self.server.controller.send(body.get('review'),data)
                result=self.server.usb(send,background=True)
            elif path=='/api/restore':
                result=self.server.usb(lambda:self.server.controller.restore(body.get('backup')),background=True)
            elif path=='/api/reset-slot': result=self.server.usb(self.server.controller.reset)
            else: return self.respond({'error':'Not found'},404)
            self.respond(result)
        except Exception as e: self.respond({'error':str(e)},400)


def start(port=0,offline=False,*,preview=False):
    service=Service(port,offline,preview=preview); thread=threading.Thread(target=service.serve_forever,daemon=True); thread.start(); return service


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(); parser.add_argument('--port',type=int,default=8765); parser.add_argument('--offline',action='store_true'); args=parser.parse_args()
    service=start(args.port,args.offline); print(service.origin,flush=True)
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        service.stop_event.set(); service.shutdown(); service.server_close()
