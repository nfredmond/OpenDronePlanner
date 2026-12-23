"""Exercise the actual desktop bundle against a disposable synthetic project."""
import argparse
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import tempfile
from build_support import check_version

ROOT=Path(__file__).resolve().parents[1]
if platform.system()=='Darwin':
    EXE=ROOT/'dist/OpenDronePlanner.app/Contents/MacOS/OpenDronePlanner'
else:
    EXE=ROOT/'dist/OpenDronePlanner'/('OpenDronePlanner.exe' if os.name=='nt' else 'OpenDronePlanner')


def check(exe,output):
    with tempfile.TemporaryDirectory(prefix='odp-bundle-test-') as tmp:
        temp=Path(tmp)
        evidence=temp/'evidence'
        evidence.mkdir()
        report=evidence/('launch-'+platform.system()+'.json')
        result=subprocess.run([str(exe.resolve()),'--offline','--self-test',str(report)],timeout=135,
                              env={**os.environ,'ODP_DATA_DIR':str(temp/'data'),'ODP_LOCAL_MAPS':'1'})
        if not report.is_file():
            raise RuntimeError(f'No launch evidence from the bundle. Exit code {result.returncode}.')
        d=json.loads(report.read_text(encoding='utf8'))
        if os.environ.get('GITHUB_ACTIONS')=='true':
            d['revision']=os.environ['GITHUB_SHA']
        with socket.socket() as s:
            s.settimeout(3)
            d['portClosed']=s.connect_ex(('127.0.0.1',d['port']))!=0
        expected={'process','map','profile','handoff'}
        if d['ui'].get('webgl2'):
            expected.add('terrain')
        screenshots=[report.with_name(report.stem+('' if k=='map' else '-'+k)+'.png') for k in sorted(expected)]
        d['passed']=bool(d['passed'] and result.returncode==0 and d['portClosed'] and d.get('version')==check_version()
            and set(d['screenshots'])==expected and all(p.is_file() and p.stat().st_size>5000 for p in screenshots)
            and all(d['ui'].get(k) for k in ('plan','process','analyze','measure','reopen','export')))
        output.mkdir(parents=True,exist_ok=True)
        for source in screenshots:
            if source.exists():
                (output/source.name).write_bytes(source.read_bytes())
        summary=json.dumps(d,indent=2)
        (output/report.name).write_text(summary,encoding='utf8')
        print(summary,flush=True)
        if not d['passed']:
            raise RuntimeError('Bundled launch failed at '+d['stage'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,default=EXE)
    parser.add_argument('--evidence-dir',type=Path,default=ROOT/'release')
    args=parser.parse_args()
    check(args.executable,args.evidence_dir)
