"""Isolated processing and download probes. Only a failing assertion counts."""
import os
from mutation_probe import run_probes

CASES=[
 ('no-op control','Local capture custody','Local imagery custody',True),
 ('path traversal',"raise ValueError('Invalid file name.')\n    if value.endswith","return value\n    if value.endswith",False),
 ('byte checksum',"digest=hashlib.file_digest(source,'sha256').hexdigest()","digest='0'*64",False),
 ('offset ordering','part.stat().st_size!=offset','False',False),
 ('duplicate name',"any(f['name'].casefold()==name.casefold() for f in c['files'])",'False',False),
 ('disk headroom','shutil.disk_usage(self.root).free<length+1024**3','False',False),
 ('HTML escaping','html.escape(str(x or \'\'))',"str(x or '')",False),
 ('complete output bytes','if expected and size!=expected:', 'if False:',False),
 ('delivery asset allowlist',"if not set(selected)<=set(run.get('assets',[])):",'if False:',False),
 ('thread cap',"'--max_concurrency',str(self.config['threads'])","'--max_concurrency','1'",False),
 ('portable file names',"raise ValueError('Invalid file name.')\n    return value","pass\n    return value",False),
 ('CPU mode',"if mode=='cuda':node['gpus']='all'","if mode in ('cpu','cuda'):node['gpus']='all'",False),
 ('loopback only',"f'127.0.0.1:{port}:8000'","f'0.0.0.0:{port}:8000'",False),
 ('GPU probe',"else:raise ValueError('CUDA is unavailable in Docker. Install the NVIDIA Container Toolkit / enable WSL2 GPU support, or choose CPU. '+failures[-1])","else:return self.status()",False),
 ('input custody',"if hashlib.file_digest(source,'sha256').hexdigest()!=f['sha256']:","if False:",False),
 ('unsupported options','if not set(opts)<=names:','if False:',False),
 ('failed startup cleanup',"if started_here:","if False:",False),
 ('later pages',"if not link:return","return",False),
 ('pagination host',"if parsed.netloc and parsed.netloc!=f'127.0.0.1:{self.port}':","if False:",False),
 ('full WebODM jobs',"t.get('status') in (None,10,20)","t.get('status') in (None,10)",False),
]

if __name__=='__main__':
    run_probes([(name,'processing.py',old,new,'test_processing',control)
                for name,old,new,control in CASES])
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
