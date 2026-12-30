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
    def test_local_preview_root_and_empty_test_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = str(root/'Synthetic Preview/OpenDronePlanner.exe')
            # Exercise a non-canonical spelling even on machines where the
            # temporary directory has no aliases (e.g. /var or RUNNER~1).
            original = str(root/'Synthetic alias'/'..'/'Synthetic original data')
            hook = HOOK.with_name('preview_bootstrap.py')
            for args in ([exe], [exe,'--offline','--self-test','test.json']):
                with (patch.object(sys,'executable',exe), patch.object(sys,'argv',args),
                      patch.dict(os.environ,ODP_LOCAL_MAPS='0',ODP_STUDY='1',ODP_DATA_DIR=original)):
                    runpy.run_path(str(hook))
                    if '--self-test' in args:
                        # The caller owns this setting. The hook must leave it untouched.
                        self.assertEqual(os.environ['ODP_DATA_DIR'], original)
                    else:
                        expected = root.resolve()/'Synthetic Preview'/'Preview data'
                        self.assertEqual(Path(os.environ['ODP_DATA_DIR']), expected)
                    self.assertEqual(os.environ['ODP_PREVIEW'],'1')
                    self.assertEqual(os.environ['ODP_LOCAL_MAPS'],'1')
                    self.assertNotIn('ODP_STUDY',os.environ)
            self.assertEqual(list(root.iterdir()),[])

    def test_direct_and_synthetic_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = str(root/'Portable study/Application/OpenDronePlanner.exe')
            data = str(root/'Synthetic test data')
            with (patch.object(sys,'executable',exe), patch.object(sys,'argv',[exe]),
                  patch.dict(os.environ,ODP_STUDY='0',ODP_LOCAL_MAPS='0',ODP_DATA_DIR=data,ODP_PREVIEW='1')):
                runpy.run_path(str(HOOK))
                self.assertNotIn('ODP_PREVIEW',os.environ)
                self.assertEqual(os.environ['ODP_STUDY_BUILD'],'1')
                self.assertEqual(Path(os.environ['ODP_DATA_DIR']),(root/'Portable study/Library').resolve())
                self.assertEqual(os.environ['ODP_LOCAL_MAPS'],'1')
                self.assertEqual(os.environ['ODP_STUDY'],'1')
            with (patch.object(sys,'executable',exe), patch.object(sys,'argv',[exe,'--offline','--self-test','check.json']),
                  patch.dict(os.environ,ODP_STUDY='1',ODP_DATA_DIR=data,ODP_LOCAL_MAPS='1')):
                runpy.run_path(str(HOOK))
                self.assertNotIn('ODP_STUDY',os.environ)
                self.assertEqual(os.environ['ODP_STUDY_BUILD'],'1')
                self.assertEqual(os.environ['ODP_DATA_DIR'],data)
                self.assertEqual(os.environ['ODP_LOCAL_MAPS'],'1')
            self.assertEqual(list(root.iterdir()),[])
