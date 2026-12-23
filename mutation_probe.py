"""Require surviving controls and assertion failures in the named tests only."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def run_probes(cases):
    """Use a fresh offline copy for every edit. Errors and skipped tests cannot count as kills."""
    seen = set()
    for case, filename, original, altered, test, control in cases:
        if not control and filename not in seen:
            raise RuntimeError(f'{case} needs a surviving control for {filename}')
        with TemporaryDirectory(prefix='odp-probe-') as directory:
            scratch = Path(directory)
            for f in ROOT.glob('*.py'):
                shutil.copyfile(f, scratch / f.name)
            if filename in ('client_export.py', 'client_viewer.py', 'quantities.py'):
                (scratch / 'viewer').mkdir()
                for asset in ('client.js', 'client.css'):
                    shutil.copyfile(ROOT / 'viewer' / asset, scratch / 'viewer' / asset)
            path = scratch / filename
            source = path.read_text(encoding='utf-8')
            if original not in source or original == altered or (not control and source.count(original) != 1):
                raise RuntimeError(f'{case} needs one unambiguous edit in {filename}, found {source.count(original)}')
            source = source.replace(original, altered, 1)
            compile(source, filename, 'exec')
            path.write_text(source, encoding='utf-8')
            proc = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', test],
                                  cwd=scratch, capture_output=True, text=True, encoding='utf-8', timeout=60,
                                  env=os.environ | {'PYTHONUTF8': '1', 'ODP_DATA_DIR': str(scratch / 'synthetic')})
            evidence = proc.stderr
            survived = (proc.returncode == 0 and evidence.rstrip().endswith('OK')
                        and 'skipped=' not in evidence and 'Ran 0 tests' not in evidence)
            caught = (proc.returncode == 1 and 'FAIL: ' in evidence and 'ERROR: ' not in evidence
                      and '_FailedTest' not in evidence and 'skipped=' not in evidence)
            if not (survived if control else caught):
                raise RuntimeError(f'{case} did not give the required result\n{proc.stdout}{evidence}')
            if control:
                seen.add(filename)
            print(case, 'SURVIVED' if survived else 'CAUGHT', flush=True)
