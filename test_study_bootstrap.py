"""Exercise the portable launch hook against synthetic paths without opening a desktop."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

HOOK = Path(__file__).resolve().parent/'packaging/study_bootstrap.py'


class StudyHookTests(unittest.TestCase):
    def test_direct_and_synthetic_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = str(root/'Portable study/Application/OpenDronePlanner.exe')
            data = str(root/'Synthetic test data')
            with (patch.object(sys,'executable',exe), patch.object(sys,'argv',[exe]),
                  patch.dict(os.environ,ODP_STUDY='0',ODP_LOCAL_MAPS='0',ODP_DATA_DIR=data)):
                runpy.run_path(str(HOOK))
                self.assertEqual(Path(os.environ['ODP_DATA_DIR']),(root/'Portable study/Library').resolve())
                self.assertEqual(os.environ['ODP_LOCAL_MAPS'],'1')
                self.assertEqual(os.environ['ODP_STUDY'],'1')
            with (patch.object(sys,'executable',exe), patch.object(sys,'argv',[exe,'--offline','--self-test','check.json']),
                  patch.dict(os.environ,ODP_STUDY='1',ODP_DATA_DIR=data,ODP_LOCAL_MAPS='1')):
                runpy.run_path(str(HOOK))
                self.assertNotIn('ODP_STUDY',os.environ)
                self.assertEqual(os.environ['ODP_DATA_DIR'],data)
                self.assertEqual(os.environ['ODP_LOCAL_MAPS'],'1')
            self.assertEqual(list(root.iterdir()),[])
