"""Bundle the native application on the target OS. No flight data is collected."""
from pathlib import Path
import subprocess
import sys
from build_support import VERSION, bundle_options, notices, protect_preview_data
ROOT=Path(__file__).resolve().parents[1]
protect_preview_data(ROOT)
if '--preview' in sys.argv and '--study' in sys.argv:
    raise SystemExit('Choose either a planner preview or a study library.')
if sys.platform=='darwin':
    # rasterio and pyproj wheels can carry different, identically named PROJ dylibs.
    # Give pyproj's private copies unique install names before dependency analysis.
    import pyproj
    package=Path(pyproj.__file__).parent
    libraries=[p for p in package.rglob('*.dylib') if not p.name.startswith('odp_pyproj_')]
    names={p.name:'odp_pyproj_'+p.name for p in libraries}
    for lib in libraries:lib.rename(lib.with_name(names[lib.name]))
    for binary in [*package.rglob('*.so'),*package.rglob('*.dylib')]:
        lines=subprocess.check_output(['otool','-L',str(binary)],text=True).splitlines()[1:]
        for line in lines:
            old=line.strip().split(' (',1)[0];base=Path(old).name
            if base in names:subprocess.run(['install_name_tool','-change',old,old.rsplit('/',1)[0]+'/'+names[base],str(binary)],check=True)
        if binary.suffix=='.dylib':subprocess.run(['install_name_tool','-id','@rpath/'+binary.name,str(binary)],check=True)
        subprocess.run(['codesign','--force','--sign','-',str(binary)],check=True)
args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--name','OpenDronePlanner','--exclude-module','PyQt6','--exclude-module','PyQt5','--collect-all','rasterio','--collect-all','pyproj','--collect-all','shapely']
if sys.platform != 'darwin':
    args+=['--collect-data','PySide6']
# On macOS the PyInstaller Qt hooks already collect WebEngine resources.
# Copying all PySide6 data also pulls in Assistant.app and creates circular
# bundle links that prevent ad hoc signature verification.
for source,dest in [('web/dist','web/dist'),('web/public/icon.svg','web/public'),('mtp_io.py','.'),('transfer.py','.'),('controller_discover.py','.'),('LICENSE','.'),('docs/THIRD_PARTY.md','docs')]:args+=['--add-data',str(ROOT/source)+':'+dest]
args+=bundle_options(ROOT/'build/desktop-resources')
if sys.platform=='win32' and '--preview' not in sys.argv and '--study' not in sys.argv:
    from build_windows_controller import build as build_wpd
    args+=['--add-binary',str(build_wpd())+':.']
if '--study' in sys.argv:
    args+=['--runtime-hook',str(ROOT/'packaging/study_bootstrap.py')]
if '--preview' in sys.argv:
    args+=['--runtime-hook',str(ROOT/'packaging/preview_bootstrap.py')]
for name in ('client.js','client.css'):
    args+=['--add-data',str(ROOT/'viewer'/name)+':viewer']
for source,dest in notices():
    args+=['--add-data',str(source)+':'+dest]
args.append(str(ROOT/'desktop.py'))
if sys.platform=='darwin':
    # Set the Finder version before PyInstaller constructs and signs the bundle.
    subprocess.run([sys.executable,'-m','PyInstaller.utils.cliutils.makespec',
                    *[v for v in args[3:] if v not in ('--noconfirm','--clean')]],cwd=ROOT,check=True)
    spec=ROOT/'OpenDronePlanner.spec'
    content=spec.read_text('utf8')
    line='app = BUNDLE(\n    coll,'
    if content.count(line)!=1:
        raise RuntimeError('Expected one PyInstaller .app bundle definition.')
    info={'CFBundleVersion':VERSION.split('-')[0], 'CFBundleGetInfoString':'OpenDronePlanner '+VERSION}
    content=content.replace(line,line+f"\n    version={VERSION.split('-')[0]!r}, info_plist={info!r},")
    spec.write_text(content,encoding='utf8')
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean',str(spec)]
subprocess.run(args,cwd=ROOT,check=True)
