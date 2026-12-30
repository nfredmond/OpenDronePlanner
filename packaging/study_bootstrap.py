"""PyInstaller hook for a separate, portable study build, including a direct EXE launch."""
import os
from pathlib import Path
import sys

# The standard launch test has its own empty library, verified in desktop.py.
if '--self-test' in sys.argv:
    os.environ.pop('ODP_STUDY', None)
else:
    folder = Path(sys.executable).resolve().parents[1] / 'Library'
    os.environ.update(ODP_DATA_DIR=str(folder), ODP_STUDY='1', ODP_LOCAL_MAPS='1')
