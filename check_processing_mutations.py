"""Isolated processing and download probes. Only a failing assertion counts."""
import os
from mutation_probe import run_probes

CASES=[
 ('no-op control','Local capture custody','Local imagery custody',True),
 ('path traversal',"raise ValueError('Invalid file name.')\n    if value.endswith","return value\n    if value.endswith",False),
 ('byte checksum',"digest=hashlib.file_digest(source,'sha256').hexdigest()","digest='0'*64",False),
 ('offset ordering','part.stat().st_size!=offset','False',False),
 ('duplicate name',"if known and (known['size']!=total or not self.damaged(cid,known)): raise",'if False: raise',False),
 ('disk headroom','free_bytes(p)<length+1024**3','False',False),
 ('HTML escaping','html.escape(str(x or \'\'))',"str(x or '')",False),
 ('complete output bytes','if expected and size!=expected:', 'if False:',False),
 ('delivery asset allowlist',"if not set(selected)<=set(run.get('assets',[])):",'if False:',False),
 ('thread cap',"'--max_concurrency',str(self.config['threads'])","'--max_concurrency','1'",False),
 ('mesh thread budget',"'OMP_THREAD_LIMIT':str(self.config['threads'])","'OMP_THREAD_LIMIT':'24'",False),
 ('worker memory cap',"'mem_limit':f'{memory}m'","'mem_limit':'16g'",False),
 ('worker swap headroom',"'memswap_limit':f'{memory+engine_budget.SWAP_MIB}m'","'memswap_limit':f'{memory*2}m'",False),
 ('stop during pending action',"or t.get('pending_action') is not None","or False",False),
 ('skip final activity check',"self._require_idle()\n                self.compose('stop'", "self.compose('stop'",False),
 ('ignore unreadable task page',"raise ValueError('WebODM returned an unreadable results page. Check active work before retrying.')","return",False),
 ('accept a partial engine',"missing=ENGINE_SERVICES-running","missing=set()",False),
 ('mesh wait policy',"'OMP_WAIT_POLICY':'PASSIVE'","'OMP_WAIT_POLICY':'ACTIVE'",False),
 ('reconnected budget',"int(node.get('cpus',self.config['threads']))","int(body['threads'])",False),
 ('portable file names',"raise ValueError('Invalid file name.')\n    return value","pass\n    return value",False),
 ('CPU mode',"if mode=='cuda':node['gpus']='all'","if mode in ('cpu','cuda'):node['gpus']='all'",False),
 ('loopback only',"f'127.0.0.1:{port}:8000'","f'0.0.0.0:{port}:8000'",False),
 ('GPU probe',"else:raise ValueError('CUDA is unavailable in Docker. Install the NVIDIA Container Toolkit / enable WSL2 GPU support, or choose CPU. '+failures[-1])","else:return self.status()",False),
 ('input custody',"if hashlib.file_digest(source,'sha256').hexdigest()!=f['sha256']:","if False:",False),
 ('unsupported options','if not set(opts)<=names:','if False:',False),
 ('failed startup cleanup',"if started_here:","if False:",False),
 ('later pages',"if not link:return","return",False),
 ('pagination host',"if parsed.netloc and parsed.netloc!=f'127.0.0.1:{self.port}':","if False:",False),
 ('uploads while busy',"if not self.ready or self.active():return False","if not self.ready:return False",False),
 ('chunked uploads',"'-name','tmp*.upload'","'-name','*'",False),
 ('fresh uploads',"'-mmin','+5'","'-mmin','+0'",False),
 ('cleanup after a run',"if any(r['id'] in waiting and","if any(False and",False),
 ('full WebODM jobs',"t.get('status') not in (30,40,50)","t.get('status') not in (20,30,40,50)",False),
]

if __name__=='__main__':
    run_probes([(name,'processing.py',old,new,'test_processing',control)
                for name,old,new,control in CASES])
    download='test_server.ApiTests.test_active_download_blocks_stop_and_releases_on_completion'
    restart='test_server.ApiTests.test_restart_excludes_download_until_asset_list_is_updated'
    run_probes([
        ('download control','server.py','Stream a saved archive','Stream a local archive',download,True),
        ('unprotected stream','server.py',"stack.enter_context(processing.delivery(engine=kind=='asset'))","pass",download,False),
        ('allow disconnected assets','server.py',"processing.delivery(engine=kind=='asset')","processing.delivery(engine=False)",download,False),
        ('run change control','processing.py','Release it before cleanup.','Release it before temporary file cleanup.',restart,True),
        ('restart while streaming','processing.py','with self.delivery():\n                current=self.control_locked(body)','if True:\n                current=self.control_locked(body)',restart,False),
    ])
    run_probes([
        ('worker memory control','engine_budget.py','Docker memory limits','Local memory limits','test_processing',True),
        ('spend the entire Docker memory budget','engine_budget.py','total//2','total','test_processing',False),
        ('ignore manual worker limit','engine_budget.py','return requested*1024','return 8192','test_processing',False),
        ('leave no room for engine services','engine_budget.py','requested*1024 >= total','requested*1024 > total','test_processing',False),
        ('treat a boolean as a memory limit','engine_budget.py','type(requested) is not int','not isinstance(requested,int)','test_processing',False),
        ('activity control','engine_review.py','Only fixed labels','Only approved labels',
         'test_engine_review.ActivityTests',True),
        ('oldest activity first','engine_review.py','for line in reversed(lines):','for line in lines:',
         'test_engine_review.ActivityTests',False),
        ('expose unknown stage name','engine_review.py','STAGES.get(marker[1])','STAGES.get(marker[1],marker[1])',
         'test_engine_review.ActivityTests',False),
        ('trust a truncated activity tail','engine_review.py','len(lines) != min(count, TAIL_LINES)','False',
         'test_engine_review.ActivityTests',False),
        ('activity endpoint control','processing.py',"Do not persist the sample.","Never save this sample.",
         'test_engine_review.ActivityAPI',True),
        ('check removed task activity','processing.py',"or run.get('engineRemoved') or run.get('status') != 'Processing'",
         "or run.get('status') != 'Processing'",'test_engine_review.ActivityAPI',False),
        ('unbounded log activity','processing.py','limit=engine_review.MAX_TAIL','limit=None',
         'test_engine_review.ActivityAPI',False),
    ])
    fit='test_control_fit.FitTests'
    run_probes([
        ('fit control','control_fit.py','reported control observations','returned control marks',fit,True),
        ('ignore control file hash','control_fit.py',"digest!=control['hash']","False",fit,False),
        ('ignore frozen submission','control_fit.py',"if any(saved[k]!=run[k] for k in ('id','inputs','control')):",'if False:',fit,False),
        ('ignore marked photo identity','control_fit.py',"selected[photo]!=image['sha256']","False",fit,False),
        ('allow shifted marks','control_fit.py','>PIXEL_TOLERANCE','>1',fit,False),
        ('ignore incomplete fit','control_fit.py','if wrong or extra:', 'if False:',fit,False),
        ('duplicate control accepted','control_fit.py',' or point in reported:',':',fit,False),
        ('RMS omits east error','control_fit.py','math.hypot(east,north)','abs(north)',fit,False),
        ('measure height in width pixels','control_fit.py','(b-y)*h','(b-y)*w',fit,False),
        ('allow incomplete transfer','control_fit.py','int(length)!=len(data)','False',fit,False),
        ('use unbounded fit result','control_fit.py','if len(data)>MAX_BYTES or (length','if (length',fit,False),
        ('reuse stale engine report','control_fit.py','if poll and recent is not None','if recent is not None',fit,False),
        ('never expire automatic fit reads','control_fit.py','time.monotonic()<expires and stamp==identity','stamp==identity',fit,False),
        ('review guard control','processing.py','The next poll can retry.','A future poll can retry.',fit,True),
        ('restore pending outputs','processing.py','changing=pending(t)','changing=False',
         fit+'.test_pending_restart_and_partial_tasks_never_restore_old_outputs',False),
        ('contact engine during transfer','processing.py','if poll and (self.delivery_lock.locked() or self.engine_lock.locked()):',
         'if False:',fit+'.test_download_contention_defers_poll_instead_of_erasing_review',False),
        ('turn contention into a failed read','processing.py','except ValueError as exc:raise ReviewDeferred from exc',
         'except ValueError:raise',fit+'.test_download_contention_defers_poll_instead_of_erasing_review',False),
        ('unlimited automatic reads','processing.py','if poll and remaining<=0:raise ReviewDeferred',
         'if False:raise ReviewDeferred',fit+'.test_many_runs_share_a_bounded_fair_poll_budget_including_failures',False),
        ('ignore changed archive evidence','processing.py','engine_review.output_revision(run)!=engine_review.output_revision(latest)',
         'False',fit+'.test_changed_evidence_blocks_map_and_archive_without_exposing_digest',False),
        ('ignore changed control bytes','processing.py','if reviewed and any(', 'if False and any(',
         fit+'.test_archived_control_bytes_must_match_both_review_reads',False),
        ('map evidence control','atlas.py','source,revision = run_info()', 'source,revision = (run_info())',fit,True),
        ('save map after evidence changes','atlas.py','if (source,revision) != run_info():','if source != run_info()[0]:',
         fit+'.test_changed_evidence_blocks_map_and_archive_without_exposing_digest',False),
    ])
    places='test_storage.PlaceTests'
    imports='test_storage.ImportTests'
    moves='test_storage.MoveTests'
    deletes='test_storage.DeleteTests'
    run_probes([
        ('storage control','storage.py','Folders that hold captures','Folders for captures',places,True),
        ('disconnected fallback','storage.py',"            if self.state(place) != 'ready':\n                raise ValueError('New captures","            if self.state(place) != 'ready':\n                return self.default/cid\n                raise ValueError('New captures",places,False),
        ('storage identity','storage.py',"if self.mark(path) == place['id']:","if path.is_dir():",places,False),
        ('ambiguous copy','storage.py','if len(found) > 1:','if False:',places,False),
        ('overlapping folder','storage.py','if folder.is_relative_to(other) or other.is_relative_to(folder):','if False:',places,False),
        ('occupied folder','storage.py','if folder.exists() and any(folder.iterdir()):','if False:',places,False),
        ('engine copies','storage.py',"if space is None or space['free'] >= 2*size+5*MARGIN:","if space is None or space['free'] >= size+5*MARGIN:",'test_storage.EngineSpaceTests',False),
        ('late save','storage.py',"            raise ValueError('This capture is not in a listed storage folder. Add its folder again to open it.')","            return self.default/cid",places,False),
        ('connected twin','storage.py',"if twin and self.state(twin) == 'ready' and","if False and",places,False),
        ('index control','capture_index.py','Small navigation records','Short navigation records',places,True),
        ('cached duplicate','capture_index.py',"if copies[cid] > 1:","if False:",places,False),
        ('move control','storage.py','Size and time of every regular file','Size and date of every regular file',moves,True),
        ('unverified move','storage.py',"if hashlib.file_digest(reader, 'sha256').digest() != digest.digest():","if False:",moves,False),
        ('stale move','storage.py',"changed = [name for name, row in last.items() if first.get(name) != row]","changed = []",moves,False),
        ('changed drive during move','storage.py','if current.get(key) != path or not os.path.samestat(expected, plain(path)):',
         'if not os.path.samestat(expected, plain(path)):',moves,False),
        ('changed staging bytes','storage.py','listing(folder, copied_dirs) != verified','listing(folder, copied_dirs).keys() != verified.keys()',moves,False),
        ('destroy unexpected file','storage.py','if listing(work).keys() - started:', 'if False:',moves,False),
        ('remove source after destination loss','storage.py','check_move_copy(target, verified, last, last_dirs)','pass',moves,False),
        ('silent leftovers','storage.py','            clear_tree(old)','            pass',moves,False),
        ('half move','storage.py',"        shift(target, work)","        pass",moves+'.test_blocked_switch_puts_everything_back',False),
        ('delete control','storage.py','Bind consent','Tie consent',deletes,True),
        ('restore over a capture','storage.py',"if any(os.path.lexists(folder/cid) for folder in self.folders()):","if False:",deletes,False),
        ('wrong drive','storage.py',"or copies[0][0] != place","",deletes,False),
        ('stale confirmation','storage.py',"or copies[0][1].name != entry","",deletes,False),
        ('lost retry','storage.py',"erasing=bool(retry)","erasing=False",deletes,False),
        ('trust wrong record','storage.py',"or doc.get('id') != cid","",deletes,False),
        ('upload custody control','atlas.py','return self.begin_locked(body)','return (self.begin_locked(body))',deletes,True),
        ('unlocked map initialization','atlas.py','with self.custody():\n            return self.begin_locked(body)','with self.lock:\n            return self.begin_locked(body)',deletes,False),
        ('import control','processing.py','Local capture custody','Local imagery custody',imports,True),
        ('delete processing control','processing.py','Serialize capture changes','Coordinate capture changes',deletes,True),
        ('orphaned engine copy','processing.py',"if not self.ready:\n                    raise ValueError('Start the engine first","if False:\n                    raise ValueError('Start the engine first",deletes,False),
        ('unknown task','processing.py',"task.get('status') not in (30,40,50)","task.get('status') not in (None,30,40,50)",deletes,False),
        ('ignore active import','processing.py',"if any(k[0] == cid and","if any(False and",deletes,False),
        ('remove shared task','processing.py',"self.unique_tasks(path,copies)","pass",deletes,False),
        ('accept pending operation','processing.py',"if task.get('pending_action',True) is not None or task.get('status')",
         "if task.get('status')",deletes,False),
        ('wrong engine identity','processing.py',"or task.get('id') != run['task']","",deletes,False),
        ('ambiguous outcome','processing.py',"answer.get('success') is not True","False",deletes,False),
        ('trust missing removal endpoint','processing.py',"        answer = self.api(path+'remove/',{})",
         "        try:answer = self.api(path+'remove/',{})\n        except EngineError as error:\n            if error.code == 404:return\n            raise",
         deletes,False),
        ('skip task disappearance','processing.py',"for delay in (0,.25,.5,1,2,3,3):","return\n            for delay in ():",deletes,False),
        ('repair checksum','processing.py',"if digest!=known['sha256']:","if False:",imports,False),
        ('missing original','processing.py',"return not path.is_file() or path.stat().st_size!=f['size'] or","return",imports,False),
        ('removed task','processing.py',"if error.code!=404:raise\n                    # Deleted","raise\n                    # Deleted",'test_processing',False),
        ('unfrozen run','processing.py',"            if frozen is None:\n","            if False:\n",'test_processing',False),
        ('low engine drive','processing.py',"if low and body.get('acceptLowSpace') is not True:","if low and not body.get('acceptLowSpace'):",'test_storage.EngineSpaceTests',False),
        ('selection total','processing.py','accepted.append(name);required+=size','accepted.append(name);required=max(required,size)',imports,False),
        ('import reserve','processing.py','max(0,required+MARGIN-free)','max(0,required-free)',imports,False),
        ('changed original','processing.py',"if saved[key]['size']==size:",'if True:',imports,False),
        ('capture drive','processing.py','free=free_bytes(place)','free=free_bytes(self.root)',imports,False),
    ])
    ticket='test_server.ApiTests.test_processing_download_ticket_is_scoped_and_expires'
    resources='test_server.ApiTests.test_mac_bundle_resource_symlinks'
    server=[
        ('download control','Local-only authenticated','Loopback authenticated',ticket,True),
        ('ticket query scope',"grant['query']==urlsplit(self.path).query.split('&ticket=')[0]",'True',ticket,False),
        ('ticket expiration',"grant['expires']>time.time()",'True',ticket,False),
        ('ticket identity',"self.server.downloads.get(ticket)","next(iter(self.server.downloads.values()),None)",ticket,False),
    ]
    if os.name=='nt':
        print('packaged resources SKIPPED on Windows, use Linux for the symlink check')
    else:
        server.extend([
            ('resource control','Local-only authenticated','Loopback authenticated',resources,True),
            ('packaged resources',"target.is_relative_to(asset_root)","target.is_relative_to(ROOT/'web/dist')",resources,False),
        ])
    run_probes([(name,'server.py',old,new,test,control) for name,old,new,test,control in server])
