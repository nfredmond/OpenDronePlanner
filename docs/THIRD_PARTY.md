# Third-party software

ODP source is MIT licensed. This does not relicense the libraries shipped with it. The desktop build dynamically loads PySide6, Shiboken and Qt. The free build uses the open source editions. Retain the notices and library licenses on redistribution. Users may replace these libraries with compatible modified versions and debug such modifications as permitted by the applicable licenses.

The bundle includes GNU [LGPL 3](https://www.gnu.org/licenses/lgpl-3.0.txt) and [GPL 3](https://www.gnu.org/licenses/gpl-3.0.txt) texts in `notices/qt`. The pinned Qt for Python build is 6.11.2. Consult the [Qt for Python sources](https://code.qt.io/cgit/pyside/pyside-setup.git/), [Qt modules](https://code.qt.io/cgit/qt/), [Qt source archive](https://download.qt.io/archive/qt/), [Qt licensing](https://doc.qt.io/qt-6/licensing.html) and [Qt WebEngine third-party licenses](https://doc.qt.io/qt-6/qtwebengine-licensing.html) for the matching source code and exceptions. Qt WebEngine incorporates Chromium under multiple licenses. The source installer for Linux uses system Qt bindings under their own terms.

Leaflet is BSD-2-Clause. Shapely is BSD-3-Clause, rasterio BSD-3-Clause, pyproj MIT, Pillow MIT-CMU, NumPy BSD-3-Clause, PROJ MIT and GDAL MIT-style. See the distributions' LICENSE files for dependencies and exceptions. The desktop build includes the installed Leaflet license, available Python and wheel notices, and the PyInstaller copyright and bootloader exception. Binary distributions can include additional GDAL, GEOS, PROJ, image, compression, compiler runtime and TLS components.

Before redistribution, verify notices and corresponding source availability for the exact platform artifacts, including Qt and Chromium, and the applicable redistribution conditions. This file is an inventory and carries no certification of compliance.

WebODM, NodeODX and ODX run as separate, unmodified official containers downloaded when processing is requested. They are AGPL-3.0 software, not ODP-authored engines. Their source, license, contributor and trademark notices remain available at https://github.com/WebODM/WebODM , https://github.com/WebODM/NodeODX , and https://github.com/WebODM/ODX . ODP does not remove attribution or provide access to paid hosted engines. Optional NVIDIA runtime components retain NVIDIA's terms.

Map data and imagery retain provider attribution and terms. Downloadable reports contain user data and should be reviewed before sharing.
