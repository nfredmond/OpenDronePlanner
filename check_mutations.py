"""Exercise meaningful failures against isolated source copies; never contact USB."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from mutation_probe import run_probes

root = Path(__file__).resolve().parent
source = (root / 'transfer.py').read_text()
changes = {
    'baseline': (None, None),
    'comment only': ('# Recheck after backup', '# Check again after backup'),
    'skip validation': ('    if len(data) > MAX_FILE:', "    return Mission(1, '68', 'noAction')\n    if len(data) > MAX_FILE:"),
    'ignore aircraft mismatch': ('if previous.aircraft != mission.aircraft or previous.sub != mission.sub:', 'if False:'),
    'accept unreviewed transfers': ('    if not selection:',
                                    '    if not selection: selection = saved_selection(data_dir)\n    if False:'),
    'change local file after approval': ('if source_sha256 is not None and digest(incoming) != source_sha256:', 'if False:'),
    'restore a different receipt': ('if not receipt_id or path.parent.name != receipt_id:', 'if False:'),
    'ignore exact storage': ("and self.storage_id == remembered.get('storage_id')", ''),
    'ignore simultaneous transfer': (('msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)' if sys.platform == 'win32'
                                      else 'fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)'), 'pass'),
    'skip durable backup': ('os.fsync(output.fileno())', 'pass'),
    'ignore controller edit': ('if backend.read(slot) != original:', 'if False:'),
    'ignore corrupt readback': ('if actual != incoming:', 'if False:'),
    'skip restoration': ("warning = backend.compare_write(slot, current, original, transaction=receipt['transaction'],",
                         "warning = None if True else backend.compare_write(slot, current, original, transaction=receipt['transaction'],"),
    'ignore changed flight on restore': ("if digest(current) != receipt['sha256']:", 'if False:'),
    'ignore remembered content': ("if 'sha256' in remembered and digest(original) != remembered['sha256']:", 'if False:'),
    'ignore recovery pending': ("if receipt.get('status') in ('writing', 'recovery_needed'):", 'if False:'),
    'ignore backup checksum': ("if digest(expected) != receipt['original_sha256']:", 'if False:'),
}
report = {}
for name, (before, after) in changes.items():
    changed = source if before is None else source.replace(before, after)
    assert before is None or changed != source, name
    with tempfile.TemporaryDirectory(prefix='waypoint-mutation-') as directory:
        scratch = Path(directory)
        (scratch / 'transfer.py').write_text(changed)
        (scratch / 'test_transfer.py').write_text((root / 'test_transfer.py').read_text())
        process = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-q', 'test_transfer.py'],
                                 cwd=scratch, capture_output=True, text=True, timeout=20)
        report[name] = {'survived': process.returncode == 0,
                        'evidence': process.stderr[-2500:]}
        print(name, 'SURVIVED' if process.returncode == 0 else 'CAUGHT')
        if name in ('baseline', 'comment only'):
            assert process.returncode == 0, process.stderr
        else:
            assert process.returncode != 0 and 'FAIL:' in process.stderr, process.stderr
(root / 'evidence').mkdir(exist_ok=True)
(root / 'evidence/mutations.json').write_text(json.dumps(report, indent=2) + '\n')

usb = 'test_controller.ControllerTests.'
kde = 'test_mtp.StagingTests.'
run_probes([
    ('selection control', 'controller.py', 'Desktop controller setup', 'Local controller setup',
     usb+'test_never_guess_or_reuse_a_superseded_review', True),
    ('accept superseded choice', 'controller.py', 'or review != self.review', '',
     usb+'test_never_guess_or_reuse_a_superseded_review', False),
    ('accept changed placeholder', 'controller.py', 'if digest(content) != selection.sha256:', 'if False:',
     usb+'test_cannot_pair_a_different_file_after_preview', False),
    ('recovery control', 'transfer.py', 'An interrupted write takes priority', 'Recovery comes first',
     usb+'test_interrupted_write_cannot_overwrite_unrecognized_bytes', True),
    ('offer a backup from another volume', 'transfer.py',
     "{**receipt['slot'], 'sha256': receipt['sha256']}",
     "{**receipt['slot'], 'storage_id': selection.slot.storage_id, 'sha256': receipt['sha256']}",
     usb+'test_reconnect_keeps_identical_flights_and_their_backups_on_separate_storage', False),
    ('overwrite unknown file', 'transfer.py', "if digest(current) != receipt['sha256'] and not (repair and current == original):",
     'if False:', usb+'test_interrupted_write_cannot_overwrite_unrecognized_bytes', False),
    ('skip displaced copy proof', 'transfer.py', "current = backend.read(slot, proof=receipt['transaction'])",
     'current = original', usb+'test_rejection_or_disappearance_without_proof_never_recreates_flight', False),
    ('staging control', 'mtp_io.py', 'A verified replacement', 'The verified flight',
     kde+'test_edit_during_upload_blocks_rename', True),
    ('skip comparison after upload', 'mtp_io.py', 'key = verify(source, checksum)', 'key = entry(source)',
     kde+'test_edit_during_upload_blocks_rename', False),
    ('misclassify uncertain rename', 'mtp_io.py', 'if not attempted:', 'if True:',
     kde+'test_rename_error_still_requires_recovery', False),
    ('assume refused rename left old bytes', 'mtp_io.py', 'if verify(remote, checksum) == key and entry(rollback) is None:',
     'if True:', kde+'test_refused_original_rename_requires_proof_of_unchanged_bytes', False),
    ('lock recovery before connection', 'mtp_io.py', "raise UnchangedFlight('The controller could not be opened",
     "raise TransferError('The controller could not be opened",
     kde+'test_refused_connection_or_listing_is_a_pre_write_rejection', False),
    ('Windows control', 'windows_controller.py', 'Bounded calls', 'Local calls',
     usb+'test_invalid_and_ambiguous_discovery_and_helper_responses', True),
    ('accept empty confirmation', 'windows_controller.py', "if outcome != b'OK':", 'if False:',
     usb+'test_invalid_and_ambiguous_discovery_and_helper_responses', False),
])
