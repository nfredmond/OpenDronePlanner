"""Run a local planner preview with its own writable data next to the executable."""
import os
from pathlib import Path
import sys

os.environ.pop('ODP_STUDY', None)
os.environ.update(ODP_PREVIEW='1', ODP_LOCAL_MAPS='1')
# desktop.py independently requires an empty, explicit folder for the launch test.
if '--self-test' not in sys.argv:
    os.environ['ODP_DATA_DIR'] = str(Path(sys.executable).resolve().parent/'Preview data')
