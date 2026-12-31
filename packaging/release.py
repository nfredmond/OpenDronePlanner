"""Collect only installers and matching native launch records for this version and commit."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from build_support import check_version
from launch_contract import complete, screenshots

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {
    'Windows-x64': ('-Setup.exe', 'Windows', 'win32', 'amd64'),
    'macOS-arm64': ('.dmg', 'Darwin', 'darwin', 'arm64'),
    'macOS-x64': ('.dmg', 'Darwin', 'darwin', 'x86_64'),
    'Linux-x64': ('.deb', 'Linux', 'linux', 'x86_64'),
}


def validate(directory, version, revision):
    installers, evidence = [], []
    if not re.fullmatch('[a-fA-F0-9]{40}',revision):
        raise ValueError('A full source revision is required.')
    for target,(ext,system,platform,machine) in PLATFORMS.items():
        prefix = 'OpenDronePlanner-'+target
        folder = directory/prefix
        binary = folder/(prefix+ext)
        report = folder/f'launch-{system}.json'
        if not binary.is_file() or not binary.stat().st_size or not report.is_file():
            raise ValueError(f'Missing installer or native launch report for {target}.')
        record = json.loads(report.read_text('utf8'))
        if (record.get('version') != version or record.get('revision') != revision
                or record.get('platform') != platform or record.get('machine') != machine):
            raise ValueError(f'Source, version or architecture mismatch for {target}.')
        ui = record['ui']
        if target == 'Windows-x64' and record.get('syntheticWindowsHelper') is not True:
            raise ValueError('The packaged Windows controller helper was not verified.')
        if record.get('preview') is not False:
            raise ValueError(f'A local preview or unidentified build cannot be released for {target}.')
        if record.get('studyBundle') is not False:
            raise ValueError(f'A study bundle or unidentified build cannot be released for {target}.')
        if (record.get('passed') is not True or record.get('portClosed') is not True
                or record.get('stage') != 'complete' or record.get('error')
                or not complete(ui)):
            raise ValueError(f'Incomplete desktop checks for {target}.')
        screens = screenshots(ui)
        if sorted(record['screenshots']) != sorted(screens):
            raise ValueError(f'Missing screen evidence for {target}.')
        installers.append(binary)
        evidence.append(report)
        for screen in sorted(screens):
            image = folder/(report.stem+('' if screen=='map' else '-'+screen)+'.png')
            if not image.is_file() or image.stat().st_size<=5000:
                raise ValueError(f'Missing image for {target} {screen}.')
            with image.open('rb') as stream:
                if stream.read(8)!=b'\x89PNG\r\n\x1a\n':
                    raise ValueError(f'Invalid image for {target} {screen}.')
            evidence.append(image)
    return installers, evidence


def collect(directory, output, version, revision):
    installers, evidence = validate(directory, version, revision)
    if output.exists():
        raise ValueError('Use a new output folder to avoid including stale assets.')
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        folder = Path(staging)/'review'
        folder.mkdir()
        for installer in installers:
            shutil.copy2(installer, folder/installer.name)
        with zipfile.ZipFile(folder/'native-launch-evidence.zip','w',zipfile.ZIP_DEFLATED) as z:
            for path in evidence:
                z.write(path, path.relative_to(directory))
        checks = []
        for path in sorted(folder.iterdir()):
            with path.open('rb') as stream:
                checks.append(hashlib.file_digest(stream,'sha256').hexdigest()+'  '+path.name)
        (folder/'SHA256SUMS.txt').write_text('\n'.join(checks)+'\n', encoding='utf8')
        folder.rename(output)


if __name__=='__main__':
    collect(ROOT/'release-assets', ROOT/'published', check_version(os.environ['RELEASE_TAG']), os.environ['GITHUB_SHA'])
