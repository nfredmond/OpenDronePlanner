"""Build the small Windows Portable Devices helper with the installed x64 SDK."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / 'build/desktop-resources/odp-wpd.exe'


def compiler():
    """Use installed VS Build Tools. No installer, downloads or persistent environment changes."""
    vswhere = Path(os.environ['ProgramFiles(x86)']) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    if not vswhere.is_file():
        raise RuntimeError('A Windows build needs Visual Studio C++ Build Tools and the Windows SDK.')
    install = subprocess.check_output([str(vswhere), '-latest', '-products', '*', '-requires',
                                       'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                                       '-property', 'installationPath', '-utf8'], encoding='utf-8').strip()
    setup = Path(install) / 'VC/Auxiliary/Build/vcvars64.bat'
    if not install or not setup.is_file():
        raise RuntimeError('The installed x64 Visual C++ compiler was not found.')
    # Capture the environment in a child. Only the fixed toolchain setup runs through cmd.
    result = subprocess.check_output(
        r'cmd.exe /d /u /c call .\vcvars64.bat >nul && set',
        executable=str(Path(os.environ['SystemRoot']) / 'System32/cmd.exe'),
        cwd=setup.parent, encoding='utf-16-le',
        env={**os.environ, 'PATH': str(vswhere.parent) + os.pathsep + os.environ['PATH']})
    config = {k.upper(): v for k, _, v in (line.partition('=') for line in result.splitlines()) if k}
    cl = shutil.which('cl.exe', path=config.get('PATH', ''))
    if not cl or config.get('VSCMD_ARG_TGT_ARCH') != 'x64':
        raise RuntimeError('An x64 Visual C++ build environment is required.')
    return cl, config


def check_frame(target):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from dataclasses import asdict
    from windows_controller import Slot, _encode
    slot = Slot('DJI synthetic', 'synthetic', 'Synthetic storage',
                '00000000-0000-0000-0000-111111111111', 'volume')
    frame = _encode(slot, b'old', b'a\0b\r\n', '00000000-0000-0000-0000-222222222222')
    listing = subprocess.check_output([str(target), 'test-frame'], input=frame, timeout=30)
    if json.loads(listing) != [asdict(slot)]:
        raise RuntimeError('Synthetic desktop and WPD wire formats did not agree.')


def build():
    cl, env = compiler()
    BINARY.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix='odp-wpd-') as folder:
        target = Path(folder) / BINARY.name
        subprocess.run([cl, '/nologo', '/std:c++17', '/EHsc', '/O2', '/MT', '/utf-8', '/W4', '/WX',
                        '/DUNICODE', '/D_UNICODE', '/DNOMINMAX', '/permissive-', '/guard:cf',
                        str(ROOT / 'windows/wpd/controller.cpp'), '/Fe:' + str(target),
                        '/link', '/DYNAMICBASE', '/NXCOMPAT', '/guard:cf'],
                       cwd=folder, env=env, check=True)
        result = subprocess.check_output([str(target), 'self-test'], stdin=subprocess.DEVNULL, timeout=30)
        if result != b'PASS':
            raise RuntimeError('The synthetic WPD transfer check failed.')
        check_frame(target)
        shutil.copy2(target, BINARY)
    print('Built the x64 controller helper and passed synthetic storage checks.')
    return BINARY


if __name__ == '__main__':
    build()
