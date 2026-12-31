"""Run all portable test modules before bundling. KDE integration runs in Linux Checks."""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    kde = {'test_drop'}
    tests = sorted(f.stem for f in root.glob('test_*.py') if f.stem not in kde)
    if not {'test_atlas', 'test_processing', 'test_planner', 'test_server', 'test_transfer',
            'test_mtp', 'test_controller'} <= set(tests):
        raise RuntimeError('Incomplete checkout for desktop tests.')
    subprocess.run([sys.executable, '-B', '-m', 'unittest', *tests], cwd=root, check=True)
    subprocess.run([sys.executable,'-B',str(root/'packaging/check_artifacts.py')],cwd=root,check=True)
