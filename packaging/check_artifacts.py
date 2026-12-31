"""Synthetic assembly tests only. Never emit release material or platform acceptance evidence."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from build_support import check_version, protect_preview_data
from launch_contract import frame_matches
from release import collect, PLATFORMS, validate
from selftest import check


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='odp-synthetic-assembly-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inputs = self.root/'test-data'
        self.version = check_version()
        self.rev = 'a'*40
        for name,(ext,system,platform,machine) in PLATFORMS.items():
            folder = self.inputs/('OpenDronePlanner-'+name)
            folder.mkdir(parents=True)
            (folder/(folder.name+ext)).write_bytes(b'SYNTHETIC ASSEMBLY TEST')
            record = dict(version=self.version, revision=self.rev, platform=platform, machine=machine,
                          passed=True, portClosed=True, stage='complete', synthetic=True, preview=False, studyBundle=False,
                          syntheticWindowsHelper=platform=='win32',
                          ui=dict(plan=True,guide=True,phone=True,rehearsal=True,mission=True,coverage=True,
                                  process=True,analyze=True,measure=True,reopen=True,
                                  export=True,viewer=True,painted=True,webgl2=False),
                          screenshots=['phone','rehearsal','mission','coverage','process','map','profile','handoff'])
            report=folder/f'launch-{system}.json'
            report.write_text(json.dumps(record))
            for part in ['','-phone','-rehearsal','-mission','-coverage','-process','-profile','-handoff']:
                (folder/(report.stem+part+'.png')).write_bytes(b'\x89PNG\r\n\x1a\n'+b'SYNTHETIC'*600)
            (folder/'launch-private.txt').write_bytes(b'EXCLUDE')
            self.record,self.report = record,report

    def test_native_frame_must_show_the_completed_results(self):
        from PySide6.QtGui import QImage, QColor
        viewport = (4, 2, 100, 80)
        samples = [[.1, .5, 201, 60, 38], [.2, .5, 255, 188, 64],
                   [.3, .5, 33, 172, 161], [.4, .5, 17, 104, 135]]
        for density in (1, 1.25, 2):
            image = QImage(240, 180, QImage.Format.Format_RGB32)
            image.setDevicePixelRatio(density)
            image.fill(QColor('#18394a'))
            for name, probes in [('phone', samples[:2]), ('mission', samples),
                                 ('rehearsal', samples), ('coverage', samples)]:
                self.assertFalse(frame_matches(name, probes, image, viewport))
            for x, y, *color in samples:
                image.setPixelColor(round((4+x*100)*density), round((2+y*80)*density), QColor(*color))
            self.assertTrue(frame_matches('phone', samples[:2], image, viewport))
            self.assertTrue(frame_matches('mission', samples, image, viewport))
            self.assertFalse(frame_matches('mission', samples[:3], image, viewport))
            # The route can still be fitting, or the map hint can obscure a pin.
            for pin in (2, 3):
                unfinished = samples.copy()
                unfinished[pin] = [.6, .5, 34, 87, 144]
                self.assertFalse(frame_matches('mission', unfinished, image, viewport))
            self.assertTrue(frame_matches('rehearsal', samples, image, viewport))
            self.assertFalse(frame_matches('coverage', samples[:-1], image, viewport))
            self.assertFalse(frame_matches('coverage', [], image, viewport))
            self.assertFalse(frame_matches('coverage', samples, image, (0, 0, 100, 80)))

    def test_failed_launch_keeps_diagnostic_separate(self):
        def fail(command, **kwargs):
            report = Path(command[-1])
            failed = self.record | dict(passed=False, stage='mission screenshot', error='Timed out',
                                        preview=True, port=12345, screenshots=['phone'])
            report.write_text(json.dumps(failed))
            report.with_name(report.stem+'-failure.png').write_bytes(b'SYNTHETIC FRAME')
            report.with_name(report.stem+'-other.png').write_bytes(b'EXCLUDE')

        output = self.root/'diagnostics'
        with patch('selftest.subprocess.run', side_effect=fail), patch('selftest.socket.socket'), \
                patch('builtins.print'), self.assertRaisesRegex(RuntimeError,'mission screenshot'):
            check(self.root/'synthetic-app',output)
        report, = output.glob('launch-*.json')
        saved = json.loads(report.read_text())
        self.assertFalse(saved['passed'])
        self.assertEqual(saved['screenshots'], ['phone'])
        self.assertEqual([p.name for p in output.glob('*.png')], [report.stem+'-failure.png'])
        self.assertEqual(report.with_name(report.stem+'-failure.png').read_bytes(), b'SYNTHETIC FRAME')

    def test_windows_helper_check_is_required(self):
        report = self.inputs/'OpenDronePlanner-Windows-x64/launch-Windows.json'
        record = json.loads(report.read_text())
        record.pop('syntheticWindowsHelper')
        report.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,'Windows controller helper'):
            validate(self.inputs,self.version,self.rev)

    def test_rebuild_preserves_preview_projects(self):
        for relative in ('dist/OpenDronePlanner', 'dist/OpenDronePlanner.app/Contents/MacOS'):
            with self.subTest(folder=relative):
                root = self.root/relative.split('/')[-1]
                protect_preview_data(root)
                data = root/relative/'Preview data'
                saved = data/'missions'/'synthetic.json'
                saved.parent.mkdir(parents=True)
                saved.write_bytes(b'{"name":"Synthetic preview project"}')
                with self.assertRaisesRegex(ValueError, 'Saved preview data'):
                    protect_preview_data(root)
                self.assertEqual(saved.read_bytes(), b'{"name":"Synthetic preview project"}')

    def test_checked_assets_only(self):
        out = self.root/'scratch'
        self.report.with_name(self.report.stem+'-failure.png').write_bytes(b'DIAGNOSTIC ONLY')
        collect(self.inputs,out,self.version,self.rev)
        lines=(out/'SHA256SUMS.txt').read_text().splitlines()
        self.assertEqual(len(lines),5)
        for entry in lines:
            digest,name=entry.split('  ')
            self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),digest)
        with zipfile.ZipFile(out/'native-launch-evidence.zip') as z:
            self.assertEqual(len(z.namelist()),36)
            self.assertFalse(any('private' in name or 'failure' in name for name in z.namelist()))
            self.assertIsNone(z.testzip())
        with self.assertRaisesRegex(ValueError,'stale'):
            collect(self.inputs,out,self.version,self.rev)

    def test_block_preview_and_incomplete_phone_check(self):
        for key,error in (('preview','preview'),('studyBundle','study bundle')):
            for marker in (True, None, 0):
                self.report.write_text(json.dumps(self.record|{key:marker}))
                with self.assertRaisesRegex(ValueError,error):
                    validate(self.inputs,self.version,self.rev)
        self.record['ui']['phone']=False
        self.report.write_text(json.dumps(self.record))
        with self.assertRaisesRegex(ValueError,'Incomplete desktop checks'):
            validate(self.inputs,self.version,self.rev)

    def test_mismatched_artifacts_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'tag'):check_version('v0.0.0-wrong')
        for patch in (dict(version='old'),dict(machine='wrong'),dict(portClosed=False),dict(stage='failed'),
                      dict(ui=self.record['ui']|dict(webgl2=True)),dict(revision='b'*40),
                      dict(ui=self.record['ui']|dict(guide=False)),dict(ui=self.record['ui']|dict(viewer=False)),
                      dict(ui=self.record['ui']|dict(painted=False)),
                      dict(ui=self.record['ui']|dict(rehearsal=False)),dict(ui=self.record['ui']|dict(coverage=False)),
                      dict(ui=self.record['ui']|dict(webgl2=None)),dict(ui=self.record['ui']|dict(mission=False)),
                      dict(ui=self.record['ui']|dict(export=False))):
            self.report.write_text(json.dumps(self.record|patch))
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(self.inputs, self.version, self.rev)
        self.report.write_text(json.dumps(self.record))
        self.report.with_suffix('.png').unlink()
        with self.assertRaisesRegex(ValueError,'Missing image'):
            validate(self.inputs,self.version,self.rev)


if __name__=='__main__':
    unittest.main()
