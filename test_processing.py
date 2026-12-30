"""Actual custody and packaging checks, with Docker mocked only at its boundary."""
import hashlib,io,json,tempfile,unittest,zipfile
import engine_budget
from pathlib import Path
from unittest.mock import patch
from processing import Processing,filename,ident,EngineError

ALL_SERVICES='broker\ndb\nnode-odx-1\nwebapp\nworker\n'

class CaptureTests(unittest.TestCase):
 def setUp(self):
  # Results must not depend on free space on the computer that runs the tests.
  engine=patch('processing.engine_space',return_value=None);engine.start();self.addCleanup(engine.stop)
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Processing(Path(self.tmp.name));self.c=self.p.create({'name':'Public test capture','mission':{'name':'Synthetic flight','points':[]}});self.id=self.c['id']
 def upload(self,name='photo.jpg',data=b'original image bytes'):
  return self.p.upload(self.id,name,0,len(data),io.BytesIO(data),len(data))
 def test_chunked_original_and_manifest(self):
  self.p.upload(self.id,'photo.jpg',0,6,io.BytesIO(b'abc'),3)
  self.assertEqual(self.p.read(self.id)['files'],[])
  result=self.p.upload(self.id,'photo.jpg',3,6,io.BytesIO(b'def'),3)
  self.assertEqual(result['file']['sha256'],hashlib.sha256(b'abcdef').hexdigest())
  self.assertEqual((self.p.capture_path(self.id)/'media/photo.jpg').read_bytes(),b'abcdef')
  self.assertEqual(self.p.captures()[0]['mission']['name'],'Synthetic flight')
 def test_reject_path_size_offset_and_duplicate(self):
  for bad in ['CON.jpg','a:b.jpg','trailing.jpg.'] + ['../a.jpg','a\\b.jpg','a\n.jpg','a".jpg']:
   with self.assertRaisesRegex(ValueError,'file name'):filename(bad)
   with self.assertRaisesRegex(ValueError,'file name'):self.upload(bad)
  with self.assertRaises(ValueError):self.p.read('../secret')
  with self.assertRaisesRegex(ValueError,'size'):self.p.upload(self.id,'x.jpg',0,2,io.BytesIO(b'abc'),3)
  with self.assertRaisesRegex(ValueError,'offset'):self.p.upload(self.id,'x.jpg',1,3,io.BytesIO(b'bc'),2)
  self.p.upload(self.id,'x.jpg',0,6,io.BytesIO(b'abc'),3)
  with self.assertRaisesRegex(ValueError,'offset'):self.p.upload(self.id,'x.jpg',2,6,io.BytesIO(b'de'),2)
  self.upload()
  with self.assertRaisesRegex(ValueError,'already exists'):self.upload('PHOTO.JPG',b'changed')
  self.assertEqual((self.p.capture_path(self.id)/'media/photo.jpg').read_bytes(),b'original image bytes')
 def test_disk_headroom_and_partial_input(self):
  with patch('processing.shutil.disk_usage',return_value=type('Usage',(),{'free':100})()):
   with self.assertRaisesRegex(ValueError,'1 GB'):self.upload()
  with self.assertRaisesRegex(ValueError,'interrupted'):self.p.upload(self.id,'a.jpg',0,10,io.BytesIO(b'abc'),10)
  self.assertEqual(self.p.read(self.id)['files'],[])
 def test_report_escape_and_delivery_contents(self):
  self.upload();self.p.notes({'id':self.id,'findings':'<script>alert(1)</script>','client':'A & B'})
  report=self.p.report(self.id).decode();self.assertNotIn('<script>',report);self.assertIn('&lt;script&gt;',report);self.assertIn('A &amp; B',report)
  with zipfile.ZipFile(io.BytesIO(self.p.package(self.id))) as z:
   self.assertEqual(set(z.namelist()),{'report.html','capture-manifest.json','flight.odp.json','README.txt'})
   self.assertEqual(json.loads(z.read('capture-manifest.json'))['files'][0]['sha256'],hashlib.sha256(b'original image bytes').hexdigest())
 def test_portable_cpu_and_explicit_cuda(self):
  self.p.config['threads']=4
  cpu=self.p.compose_config('cpu',8888);gpu=self.p.compose_config('cuda',8888)
  self.assertEqual(cpu['services']['node-odx-1']['command'],['--parallel_queue_processing','1','--max_concurrency','4'])
  self.assertNotIn('gpus',cpu['services']['node-odx-1']);self.assertEqual(gpu['services']['node-odx-1']['gpus'],'all')
  self.assertEqual(cpu['services']['webapp']['ports'],['127.0.0.1:8888:8000'])
  self.assertTrue(all(v['restart']=='no' for v in cpu['services'].values()))
 def test_mesh_uses_the_selected_cpu_budget(self):
  for threads in (1,3,8):
   self.p.config['threads']=threads
   for mode in ('cpu','cuda','cdi'):
    with self.subTest(threads=threads,mode=mode):
     services=self.p.compose_config(mode,8888)['services']
     node=services['node-odx-1']
     self.assertEqual(node['cpus'],threads)
     self.assertEqual(node['command'][-1],str(threads))
     env=node.get('environment',{})
     self.assertEqual(env.get('OMP_THREAD_LIMIT'),str(threads))
     self.assertEqual(env.get('OMP_WAIT_POLICY'),'PASSIVE')
     self.assertNotIn('OMP_THREAD_LIMIT',services['webapp']['environment'])
 def test_worker_memory_uses_docker_total_and_bounds_swap(self):
  for raw,limit in [('unknown',8192),('',8192),('0',8192),(str(8*1024**3),4096),
                    ('16719503360',7972),(str(96*1024**3),16384)]:
   self.p.docker_memory=engine_budget.docker_memory(raw)
   for mode in ('cpu','cuda','cdi'):
    with self.subTest(raw=raw,mode=mode):
     services=self.p.compose_config(mode,8888)['services']
     node=services['node-odx-1']
     self.assertEqual(node['mem_limit'],f'{limit}m')
     self.assertEqual(node['memswap_limit'],f'{limit+512}m')
     self.assertNotIn('mem_limit',services['webapp'])
     self.assertNotIn('mem_limit',services['db'])
  self.p.config['workerMemoryGiB']=36
  node=self.p.compose_config('cpu',8888)['services']['node-odx-1']
  self.assertEqual(node['mem_limit'],'36864m')
  self.assertEqual(node['memswap_limit'],'37376m')
 def test_memory_validation_precedes_a_new_start(self):
  before=self.p.config_path.read_bytes()
  for bad in (0,-1,'8',1.5,True,10**12,16,17):
   with self.subTest(bad=bad),patch.object(self.p,'command',return_value=str(16*1024**3)),patch.object(self.p,'compose',side_effect=AssertionError('Invalid request reached Compose')) as compose:
    with self.assertRaisesRegex(ValueError,'GiB'):self.p.start(dict(workerMemoryGiB=bad))
    compose.assert_not_called()
    self.assertEqual(self.p.config_path.read_bytes(),before)
    self.assertFalse(self.p.engine_lock.locked())
 def test_new_start_and_reconnect_report_actual_worker_memory(self):
  with patch.object(self.p,'command',return_value=str(16*1024**3)) as cmd,patch.object(self.p,'compose') as compose,patch.object(self.p,'authenticate'),patch.object(self.p,'clear_uploads'),patch('processing.urllib.request.urlopen') as endpoint:
   endpoint.return_value.__enter__.return_value.status=200
   for requested,limit in [(6,6144),(None,8192)]:
    self.p.ready=False
    compose.side_effect=([''] if self.p.compose_path.exists() else [])+['',ALL_SERVICES]
    started=self.p.start(dict(workerMemoryGiB=requested,threads=2))
    cmd.assert_called_with(['info','--format','{{.MemTotal}}'])
    self.assertEqual(started['memory'],dict(totalMiB=16384,requestedGiB=requested,limitMiB=limit,swapMiB=512))
    self.assertEqual(json.loads(self.p.config_path.read_text())['workerMemoryGiB'],requested)
    self.assertEqual(json.loads(self.p.compose_path.read_text())['services']['node-odx-1']['mem_limit'],f'{limit}m')
   previous=json.loads(self.p.compose_path.read_bytes())
   node=previous['services']['node-odx-1']
   node['mem_limit']='16g'
   node.pop('memswap_limit')
   self.p.compose_path.write_text(json.dumps(previous))
   self.p.ready=False
   compose.side_effect=None
   compose.return_value=ALL_SERVICES
   status=self.p.start(dict(workerMemoryGiB=3,threads=1))
   self.assertEqual(status['threads'],started['threads'])
   self.assertEqual(status['memory'],dict(totalMiB=16384,requestedGiB=None,limitMiB=16384,swapMiB=None))
   self.assertNotIn('WO_SECRET_KEY',json.dumps(status))
   self.assertEqual(json.loads(self.p.compose_path.read_text()),previous)
   self.assertEqual(engine_budget.configured_mib(3221225472),3072)
   self.assertIsNone(engine_budget.configured_mib('unknown'))
 def test_reconnection_keeps_the_running_node_budget(self):
  self.p.config['threads']=3
  self.p.compose_path.write_text(json.dumps(self.p.compose_config('cpu',8888)))
  self.p.config['threads']=6  # A prior reconnect could save a request that was never applied.
  with patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',return_value=ALL_SERVICES),patch.object(self.p,'authenticate'),patch.object(self.p,'clear_uploads'):
   status=self.p.start({'mode':'cuda','threads':1})
  self.assertEqual(status['mode'],'cpu')
  self.assertEqual(status['threads'],3)
  self.assertEqual(self.p.config['threads'],3)
 def test_reconnect_refuses_partial_services_without_touching_existing_stack(self):
  self.p.compose_path.write_text(json.dumps(self.p.compose_config('cpu',8888)))
  original=self.p.compose_path.read_bytes(),self.p.config_path.read_bytes()
  for missing in ALL_SERVICES.split():
   partial=ALL_SERVICES.replace(missing+'\n','')
   with self.subTest(missing=missing),patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',return_value=partial) as compose,patch.object(self.p,'authenticate') as auth:
    with self.assertRaisesRegex(ValueError,missing):self.p.start(dict(threads=1))
    self.assertFalse(self.p.ready or self.p.engine_lock.locked())
    self.assertIsNone(self.p.status()['memory']['limitMiB'])
    compose.assert_called_once_with('ps','--status','running','--services')
    auth.assert_not_called()
    self.assertEqual((self.p.compose_path.read_bytes(),self.p.config_path.read_bytes()),original)
 def test_service_loss_during_authentication(self):
  def auth():self.p.token='synthetic';self.p.session='synthetic'
  for existing in (False,True):
   replies=([ALL_SERVICES] if existing else [''])+['db\nbroker\nworker\nwebapp\n']+([] if existing else [''])
   with self.subTest(existing=existing),patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',side_effect=replies) as compose,patch.object(self.p,'authenticate',side_effect=auth),patch.object(self.p,'clear_uploads'),patch.object(self.p,'api',return_value=[]) as api,patch('processing.urllib.request.urlopen') as endpoint:
    endpoint.return_value.__enter__.return_value.status=200
    with self.assertRaisesRegex(ValueError,'node-odx-1'):self.p.start({})
    self.assertFalse(self.p.ready or self.p.engine_lock.locked() or self.p.token or self.p.session)
    self.assertEqual([call.args[0] for call in compose.call_args_list],['ps','ps'] if existing else ['up','ps','stop'])
    self.assertEqual(api.call_count,0 if existing else 1)
 def test_startup_rollback_preserves_resumed_or_unverifiable_work(self):
  def auth():self.p.token='synthetic';self.p.session='synthetic'
  for tasks in ([{'status':20}],[{'status':40,'pending_action':1}],EngineError(503,'Unavailable'),{}):
   self.p.compose_path.unlink(missing_ok=True)
   calls=[]
   def api(path):
    calls.append((path,self.p.token,self.p.engine_lock.locked(),self.p.delivery_lock.locked(),self.p.submit_lock.locked()))
    if path=='projects/':return [{'id':77}]
    if isinstance(tasks,Exception):raise tasks
    return tasks
   with self.subTest(tasks=tasks),patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',return_value='webapp') as compose,patch.object(self.p,'authenticate',side_effect=auth),patch.object(self.p,'api',side_effect=api),patch.object(self.p,'clear_uploads'),patch('processing.urllib.request.urlopen') as endpoint:
    endpoint.return_value.__enter__.return_value.status=200
    with self.assertRaisesRegex(ValueError,'node-odx-1'):self.p.start({})
    self.assertEqual([call.args[0] for call in compose.call_args_list],['up','ps'])
    self.assertEqual(calls,[(path,'synthetic',True,True,True) for path in ('projects/','projects/77/tasks/')])
    self.assertIn('may still be running',self.p.message)
    self.assertFalse(self.p.ready or self.p.token or self.p.session)
    self.assertFalse(self.p.engine_lock.locked() or self.p.submit_lock.locked() or self.p.delivery_lock.locked())
 def test_failed_gpu_probe_does_not_claim_ready(self):
  def command(args,*a,**kw):
   if args[0]=='run':raise ValueError('No GPU runtime')
   return ''
  with patch.object(self.p,'command',side_effect=command):
   with self.assertRaisesRegex(ValueError,'CUDA is unavailable'):self.p.start({'mode':'cuda'})
  self.assertFalse(self.p.ready);self.assertFalse(self.p.engine_lock.locked())
 def test_integrity_blocks_webodm_commit(self):
  self.upload('1.jpg');self.upload('2.jpg');self.p.ready=True
  (self.p.capture_path(self.id)/'media/2.jpg').write_bytes(b'changed')
  def api(path,body=None):
   if path=='projects/':return {'id':1}
   if path=='projects/1/tasks/':return {'id':'task'}
   self.fail('Commit reached despite changed file')
  with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]),patch.object(self.p,'api',side_effect=api),patch.object(self.p,'send_file') as send:
   with self.assertRaisesRegex(ValueError,'changed on disk'):self.p.submit({'id':self.id,'preset':'custom'})
  self.assertEqual(send.call_count,1);self.assertEqual(self.p.read(self.id)['runs'][0]['status'],'Upload failed');self.assertFalse(self.p.busy.is_set())
 def engine_run(self):
  c=self.p.read(self.id);c['runs']=[dict(id=k*32,project=1,task=k,status='Completed',assets=['orthophoto.tif'],processingTime=5,mode='cpu',created='now',options={}) for k in 'ab'];self.p.write(c);self.p.ready=True
 def test_task_deleted_in_webodm_keeps_other_runs_usable(self):
  self.engine_run()
  def api(path,body=None,**kw):
   if path.endswith('/a/'):raise EngineError(404,'Not found.')
   return {'status':40,'pending_action':None,'processing_time':5,'available_assets':['orthophoto.tif','dsm.tif']}
  with patch.object(self.p,'api',side_effect=api):
   try:first,second=self.p.refresh(self.id)['runs']
   except EngineError as error:self.fail('One deleted task blocked the capture: '+str(error))
  self.assertEqual((first['status'],first['assets'],bool(first['engineRemoved'])),('Completed',[],True))
  self.assertEqual(second['assets'],['orthophoto.tif','dsm.tif']);self.assertNotIn('engineRemoved',second)
  with patch.object(self.p,'api',side_effect=EngineError(500,'Busy.')),self.assertRaisesRegex(ValueError,'500'):self.p.refresh(self.id)
 def test_remove_engine_copy_keeps_the_record(self):
  self.engine_run();calls=[]
  def api(path,body=None):
   calls.append(path)
   if path=='projects/1/':return dict(id=1,description='OpenDronePlanner capture '+self.id)
   if path.endswith('remove/'):return {'success':True}
   if len(calls)>3:raise EngineError(404,'gone')
   return dict(id='a',project=1,status=40,pending_action=None)
  with patch.object(self.p,'api',side_effect=api),patch.object(self.p,'clear_uploads') as clear:
   run=self.p.control(dict(id=self.id,run='a'*32,action='remove'))['runs'][0];clear.assert_called_once()
   self.assertEqual(calls,['projects/1/','projects/1/tasks/a/','projects/1/tasks/a/remove/','projects/1/tasks/a/']);self.assertEqual((run['status'],run['assets'],run['processingTime']),('Completed',[],5))
   with self.assertRaisesRegex(ValueError,'no copy'):self.p.control(dict(id=self.id,run='a'*32,action='restart'))
   c=self.p.read(self.id);c['runs'][1]['status']='Processing';self.p.write(c)
   with self.assertRaisesRegex(ValueError,'Cancel this run'):self.p.control(dict(id=self.id,run='b'*32,action='remove'))
  self.assertEqual(len(calls),4)
 def test_leftover_uploads_clear_only_when_idle_and_settled(self):
  with patch.object(self.p,'compose',return_value='') as compose,patch.object(self.p,'active',return_value=False) as active:
   self.assertFalse(self.p.clear_uploads());compose.assert_not_called()
   self.p.ready=True;self.assertTrue(self.p.clear_uploads())
   args=compose.call_args.args;self.assertEqual(args[:5],('exec','-T','webapp','find','/webodm/app/media/tmp'))
   for flag,value in (('-maxdepth','1'),('-type','f'),('-name','tmp*.upload'),('-mmin','+5')):self.assertEqual(args[args.index(flag)+1:][:1],(value,))
   self.assertEqual(args[-1],'-delete')
   active.return_value=True;compose.reset_mock();self.assertFalse(self.p.clear_uploads());compose.assert_not_called()
   active.return_value=False;compose.side_effect=ValueError('Synthetic engine failure');self.assertFalse(self.p.clear_uploads())
 def test_uploads_clear_once_when_a_run_finishes_and_before_the_stack_stops(self):
  self.engine_run();c=self.p.read(self.id);c['runs'][0]['status']='Processing';c['runs'][1]['status']='Completed';self.p.write(c)
  state={'status':20,'pending_action':None,'processing_time':5,'available_assets':[]}
  with patch.object(self.p,'clear_uploads') as clear,patch.object(self.p,'api',side_effect=lambda path,*a,**kw:dict(state) if path.endswith('/a/') else {'status':40,'pending_action':None,'processing_time':5,'available_assets':[]} if path.endswith('/b/') else ''):
   self.p.refresh(self.id);self.assertEqual(clear.call_count,0)
   state['status']=40;self.p.refresh(self.id);self.assertEqual(clear.call_count,1)
   self.p.refresh(self.id);self.assertEqual(clear.call_count,1)
  order=[];self.p.compose_path.write_text('{}')
  with patch.object(self.p,'api',side_effect=lambda path:order.append('check') or []),patch.object(self.p,'compose',side_effect=lambda *a,**kw:order.append(a[0])):self.p.stop()
  self.assertEqual(order,['check','exec','check','stop'])
 def test_stop_needs_connection_and_settled_engine_tasks(self):
  self.p.compose_path.write_text('{}')
  with patch.object(self.p,'compose') as compose,patch.object(self.p,'clear_uploads'):
   with self.assertRaisesRegex(ValueError,'Connect'):self.p.stop()
   self.p.ready=True
   for task in [dict(status=40,pending_action=3),dict(status=20),dict(status=90),{}]:
    with patch.object(self.p,'api',side_effect=lambda path:[{'id':77}] if path=='projects/' else [task]),self.assertRaisesRegex(ValueError,'active'):
     self.p.stop()
   with self.p.engine_lock,self.assertRaisesRegex(ValueError,'starting or stopping'):self.p.stop()
   with self.p.submit_lock,self.assertRaisesRegex(ValueError,'upload'):self.p.stop()
   with self.p.delivery_lock,self.assertRaisesRegex(ValueError,'active'):self.p.stop()
   with self.p.engine_lock,self.assertRaisesRegex(ValueError,'starting or stopping'):self.p.build_delivery({})
   self.p.busy.set()
   with self.assertRaisesRegex(ValueError,'active'):self.p.stop()
   self.p.busy.clear()
   self.assertTrue(self.p.ready)
   self.assertFalse(self.p.engine_lock.locked() or self.p.submit_lock.locked() or self.p.delivery_lock.locked())
   compose.assert_not_called()
 def test_stop_requires_a_fresh_idle_result_after_cleanup(self):
  self.p.compose_path.write_text('{}');self.p.ready=True
  for result,reason in [([dict(status=20)],'active'),([dict(status=40,pending_action=2)],'active'),
                        (EngineError(503,'Unavailable'),'503'),({},'unreadable'),([{}],'active')]:
   with self.subTest(result=result),patch.object(self.p,'api',side_effect=[[],[{'id':77}],result]),patch.object(self.p,'compose') as compose:
    self.p.ready=True
    with self.assertRaisesRegex(ValueError,reason):self.p.stop()
    self.assertEqual([call.args[0] for call in compose.call_args_list],['exec'])
    self.assertTrue(self.p.ready)
    self.assertFalse(self.p.engine_lock.locked() or self.p.submit_lock.locked() or self.p.delivery_lock.locked())
 def test_cleanup_failure_can_still_stop_a_verified_idle_stack(self):
  self.p.compose_path.write_text('{}');self.p.ready=True
  def compose(*args,**kwargs):
   self.assertTrue(self.p.engine_lock.locked() and self.p.submit_lock.locked() and self.p.delivery_lock.locked())
   if args[0]=='exec':raise ValueError('Synthetic cleanup failure')
   self.assertEqual(args,('stop',))
  with patch.object(self.p,'api',return_value=[]) as api,patch.object(self.p,'compose',side_effect=compose) as commands:
   self.assertFalse(self.p.stop()['ready'])
   self.assertEqual(api.call_count,2)
   self.assertEqual(commands.call_count,2)
  self.assertFalse(self.p.engine_lock.locked() or self.p.submit_lock.locked() or self.p.delivery_lock.locked())
 def test_shutdown_failure_releases_locks_and_keeps_session(self):
  self.p.compose_path.write_text('{}');self.p.ready=True
  def fail(*args,**kwargs):
   self.assertTrue(self.p.engine_lock.locked() and self.p.submit_lock.locked() and self.p.delivery_lock.locked())
   raise ValueError('Synthetic stop failure')
  with patch.object(self.p,'api',return_value=[]),patch.object(self.p,'_remove_settled_uploads'),patch.object(self.p,'compose',side_effect=fail):
   with self.assertRaisesRegex(ValueError,'Synthetic stop failure'):self.p.stop()
  self.assertTrue(self.p.ready)
  self.assertFalse(self.p.engine_lock.locked() or self.p.submit_lock.locked() or self.p.delivery_lock.locked())
 def test_submission_records_worker_limit_separately_from_current_settings(self):
  for name in ('1.jpg','2.jpg'):
   data=('Synthetic input '+name).encode()
   self.assertEqual(self.upload(name,data)['file']['sha256'],hashlib.sha256(data).hexdigest())
  self.p.ready=True
  self.p.worker={'mem_limit':'7972m'}
  def api(path,body=None):
   self.assertTrue(self.p.submit_lock.locked())
   if path=='projects/':return {'id':1}
   if path=='projects/1/tasks/':return {'id':'synthetic'}
   self.assertTrue(path.endswith('/commit/'))
   return {'status':10}
  with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]),patch.object(self.p,'api',side_effect=api),patch.object(self.p,'send_file'):
   run=self.p.submit({'id':self.id,'preset':'custom'})['runs'][0]
  self.p.worker={'mem_limit':'16g'}
  self.assertEqual(run['workerLimitMiB'],7972)
  self.assertIn('Worker memory limit at submission · 7972 MiB',self.p.report(self.id).decode())
  self.assertEqual(self.p.status()['memory']['limitMiB'],16384)
  self.assertFalse(self.p.submit_lock.locked())
 def test_submission_that_never_reached_the_engine_leaves_no_run(self):
  self.upload('1.jpg');self.upload('2.jpg');self.p.ready=True
  def full(c,run,book,generated):
   (self.p.capture_path(self.id)/'run-inputs'/run['id']).mkdir(parents=True);raise OSError('Synthetic full disk')
  with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]),patch.object(self.p,'api',side_effect=AssertionError('Reached the engine')),patch.object(self.p.field,'freeze',side_effect=full):
   with self.assertRaisesRegex(OSError,'full disk'):self.p.submit({'id':self.id,'preset':'custom'})
  self.assertEqual(self.p.read(self.id)['runs'],[]);self.assertEqual(list((self.p.capture_path(self.id)/'run-inputs').iterdir()),[]);self.assertFalse(self.p.busy.is_set());self.assertFalse(self.p.submit_lock.locked())
 def test_unsupported_options_block_submission(self):
  self.upload('1.jpg');self.upload('2.jpg');self.p.ready=True
  with patch.object(self.p,'options',return_value=[{'name':'max-concurrency'}]),patch.object(self.p,'api',side_effect=AssertionError('Unreviewed options reached the engine')) as api:
   with self.assertRaisesRegex(ValueError,'not supported'):self.p.submit({'id':self.id,'preset':'custom','options':{'invented':True}})
   api.assert_not_called()
 def test_full_delivery_verifies_output_bytes(self):
  with self.assertRaisesRegex(ValueError,'Start the engine'):self.p.build_delivery({})
  self.p.ready=True
  c=self.p.read(self.id);c['runs']=[{'id':'run','status':'Completed','assets':['orthophoto.tif'],'mode':'cpu','created':'now','options':{}}];self.p.write(c)
  class Response(io.BytesIO):
   headers={'Content-Length':'6'}
  with patch.object(self.p,'refresh',return_value=c),patch.object(self.p,'asset_response',return_value=Response(b'raster')):
   result=self.p.build_delivery({'id':self.id,'run':'run','assets':['orthophoto.tif']})
  with zipfile.ZipFile(self.p.delivery_path(self.id,result['id'])) as z:
   self.assertEqual(z.read('outputs/orthophoto.tif'),b'raster');checks=json.loads(z.read('output-checksums.json'));self.assertEqual(checks[0]['sha256'],hashlib.sha256(b'raster').hexdigest())
  with patch.object(self.p,'refresh',return_value=c),patch.object(self.p,'asset_response',return_value=Response(b'bad')):
   with self.assertRaisesRegex(ValueError,'incomplete'):self.p.build_delivery({'id':self.id,'run':'run','assets':['orthophoto.tif']})
  self.assertFalse(self.p.delivery_lock.locked());self.assertEqual(list((self.p.root/'deliveries').glob('*.partial')),[])
  with patch.object(self.p,'refresh',return_value=c),patch.object(self.p,'asset_response',return_value=Response(b'raster')) as download:
   with self.assertRaisesRegex(ValueError,'not available'):self.p.build_delivery({'id':self.id,'run':'run','assets':['secret.txt']})
   download.assert_not_called()

 def test_active_includes_jobs_created_in_full_webodm(self):
  self.p.ready=True
  with patch.object(self.p,'api',side_effect=[[{'id':77}],[{'partial':False,'status':20}]]):self.assertTrue(self.p.active())
  with patch.object(self.p,'api',side_effect=[[{'id':77}],[{'partial':True,'status':None},{'partial':False,'status':40}]]):self.assertFalse(self.p.active())

 def test_unauthenticated_start_failure_leaves_services_untouched(self):
  with patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',side_effect=[ValueError('startup failure'),'']) as compose:
   with self.assertRaisesRegex(ValueError,'startup failure'):self.p.start({'mode':'cpu'})
   self.assertEqual([call.args[0] for call in compose.call_args_list],['up'])
   self.assertIn('may still be running',self.p.message)
  with patch.object(self.p,'command',return_value=''),patch.object(self.p,'compose',return_value=ALL_SERVICES) as compose,patch.object(self.p,'authenticate',side_effect=ValueError('existing unavailable')):
   with self.assertRaisesRegex(ValueError,'existing unavailable'):self.p.start({'mode':'cpu'})
   self.assertEqual(compose.call_count,1)

 def test_active_checks_later_pages_and_rejects_external_pagination(self):
  self.p.ready=True;self.p.port=9000
  responses={'projects/':{'results':[{'id':1}],'next':'http://127.0.0.1:9000/api/projects/?page=2'},'projects/1/tasks/':[], 'projects/?page=2':{'results':[{'id':2}],'next':None}, 'projects/2/tasks/':{'results':[{'status':40}],'next':'/api/projects/2/tasks/?page=2'}, 'projects/2/tasks/?page=2':{'results':[{'status':20,'partial':False}],'next':None}}
  with patch.object(self.p,'api',side_effect=lambda path:responses[path]):self.assertTrue(self.p.active())
  with patch.object(self.p,'api',return_value={'results':[],'next':'https://example.org/api/projects/?page=2'}):
   with self.assertRaisesRegex(ValueError,'pagination host'):self.p.active()

if __name__=='__main__':unittest.main()
