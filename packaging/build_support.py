"""Prepare native icons, version information and notices with the existing build tools."""
from importlib.metadata import distribution
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_version import VERSION


def protect_preview_data(root):
    """PyInstaller replaces an old distribution before collecting the next build."""
    for folder in (root/'dist/OpenDronePlanner', root/'dist/OpenDronePlanner.app/Contents/MacOS'):
        try:
            (folder/'Preview data').lstat()
        except FileNotFoundError:
            continue
        raise ValueError(f'Saved preview data in {folder}. Move the whole preview folder to a safe location before rebuilding.')


def check_version(tag=None):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-(?:beta|rc)\.\d+)?', VERSION):
        raise ValueError('Use a three-part release version or a numbered beta or rc.')
    manifest = json.loads((ROOT/'package.json').read_text('utf8'))
    lock = json.loads((ROOT/'package-lock.json').read_text('utf8'))
    for file in (manifest, lock, lock['packages']['']):
        if file['version'] != VERSION:
            raise ValueError('Align app_version.py, package.json and package-lock.json.')
    if tag and tag != 'v'+VERSION:
        raise ValueError(f'Expected tag v{VERSION}. The artifact version must match the tag.')
    return VERSION


def icon(folder, kind):
    from PIL import Image
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    icon = QSvgRenderer(str(ROOT/'web/public/icon.svg'))
    if not icon.isValid():
        raise ValueError('The app icon could not be loaded.')
    output = QImage(1024, 1024, QImage.Format.Format_RGBA8888)
    output.fill(0)
    painter = QPainter(output)
    try:
        icon.render(painter)
    finally:
        painter.end()
    mono = Image.frombytes('RGBA', (1024,1024), bytes(output.bits()))
    target = folder/('OpenDronePlanner.'+kind)
    if kind == 'ico':
        mono.save(target, sizes=[(n,n) for n in (16,20,24,32,40,48,64,96,128,256)])
    elif kind == 'icns':
        mono.save(target)
    else:
        raise ValueError('Choose the icon format for the target platform.')
    return str(target)


def windows_info(folder):
    version = tuple(map(int,VERSION.split('-')[0].split('.'))) + (0,)
    fields = dict(CompanyName='OpenDronePlanner contributors',
                  FileDescription='OpenDronePlanner desktop mapping',
                  FileVersion=VERSION, InternalName='OpenDronePlanner',
                  OriginalFilename='OpenDronePlanner.exe',
                  ProductName='OpenDronePlanner', ProductVersion=VERSION)
    strings = ',\n'.join(f'StringStruct({k!r},{v!r})' for k,v in fields.items())
    spec = f"""VSVersionInfo(
      ffi=FixedFileInfo(filevers={version},prodvers={version},mask=63,
          flags={2 if '-' in VERSION else 0},OS=0x40004,fileType=1,subtype=0,date=(0,0)),
      kids=[StringFileInfo([StringTable('040904B0', [{strings}])]),
            VarFileInfo([VarStruct('Translation',[1033,1200])])])
    """
    path = folder/'windows-version.txt'
    path.write_text(spec.strip()+'\n', encoding='utf8')
    return str(path)


def bundle_options(folder):
    folder.mkdir(parents=True, exist_ok=True)
    check_version()
    if sys.platform == 'win32':
        return ['--icon', icon(folder, 'ico'), '--version-file', windows_info(folder)]
    if sys.platform == 'darwin':
        return ['--icon', icon(folder, 'icns'), '--osx-bundle-identifier', 'org.opendroneplanner.desktop']
    return []


def notices():
    """Use installed wheel notices and exclude developer paths, caches, projects and settings."""
    yield ROOT/'node_modules/leaflet/LICENSE', 'notices/leaflet'
    for filename in ('GPL-3.0.txt','LGPL-3.0.txt'):
        yield ROOT/'packaging/licenses'/filename, 'notices/qt'
    for package in ('affine','certifi','Pillow','pyparsing','PyInstaller','packaging'):
        dist = distribution(package)
        for file in dist.files or ():
            if len(file.parts)>=3 and file.parts[0].endswith('.dist-info') and file.parts[1]=='licenses':
                yield Path(file.locate()), str(Path('notices')/package/Path(*file.parts[2:]).parent)
    bases = [Path(sys.base_prefix), Path(sys.base_prefix)/'lib'/f'python{sys.version_info.major}.{sys.version_info.minor}']
    python = next((loc/'LICENSE.txt' for loc in bases if (loc/'LICENSE.txt').is_file()), None)
    if python:
        yield python, 'notices/python'
