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
from launch_contract import complete, screenshots as required_screens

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
        env={**os.environ,'ODP_DATA_DIR':str(temp/'data'),'ODP_LOCAL_MAPS':'1'}
        if platform.system()=='Darwin':
            # Hosted Mac runners can leave the synthetic window behind another app.
            flags=env.get('QTWEBENGINE_CHROMIUM_FLAGS','').split()
            for flag in ('--disable-background-timer-throttling','--disable-renderer-backgrounding',
                         '--disable-backgrounding-occluded-windows'):
                if flag not in flags:flags.append(flag)
            env['QTWEBENGINE_CHROMIUM_FLAGS']=' '.join(flags)
        result=subprocess.run([str(exe.resolve()),'--offline','--self-test',str(report)],timeout=135,env=env)
        if not report.is_file():
            raise RuntimeError(f'No launch evidence from the bundle. Exit code {result.returncode}.')
        d=json.loads(report.read_text(encoding='utf8'))
        if os.name == 'nt' and not d.get('preview') and not d.get('studyBundle'):
            helper = exe.resolve().parent / '_internal/odp-wpd.exe'
            result_usb = subprocess.check_output([str(helper), 'self-test'], stdin=subprocess.DEVNULL,
                                                 creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
            if result_usb != b'PASS':
                raise RuntimeError('The packaged Windows helper failed its synthetic test.')
            d['syntheticWindowsHelper'] = True
        if os.environ.get('GITHUB_ACTIONS')=='true':
            d['revision']=os.environ['GITHUB_SHA']
        with socket.socket() as s:
            s.settimeout(3)
            d['portClosed']=s.connect_ex(('127.0.0.1',d['port']))!=0
        expected=required_screens(d['ui'])
        screenshots=[report.with_name(report.stem+('' if k=='map' else '-'+k)+'.png') for k in sorted(expected)]
        d['passed']=bool(d['passed'] and result.returncode==0 and d['portClosed'] and d.get('version')==check_version()
            and sorted(d['screenshots'])==sorted(expected) and all(p.is_file() and p.stat().st_size>5000 for p in screenshots)
            and complete(d['ui']) and d.get('stage')=='complete' and not d.get('error'))
        output.mkdir(parents=True,exist_ok=True)
        # Preserve the last synthetic frame for diagnosis only. It must never
        # satisfy a missing required screenshot or enter the release archive.
        if not d['passed']:
            screenshots.append(report.with_name(report.stem+'-failure.png'))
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
