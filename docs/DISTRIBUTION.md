# Desktop releases

The desktop build includes Python, Qt, the planner, the local API and geometry dependencies. Users do not need Node, Python, Git or a terminal to run an installed desktop release.

Download the installer for the computer from GitHub Releases:

- Windows x64: run the Setup EXE. It installs for the current user and creates desktop and Start menu shortcuts.
- macOS Apple Silicon or Intel: open the matching DMG and drag OpenDronePlanner to Applications.
- Ubuntu 24.04+ and compatible Debian systems: open the DEB in the package installer. The application is available in the application menu.

Releases are currently unsigned. Windows SmartScreen and macOS Gatekeeper can require explicit user approval. No signing certificate or Apple developer subscription is purchased or assumed. Check the release's SHA-256 files and download only from this repository. A clean, warning-free signed install is not claimed.

## Processing prerequisite

Planning and export run immediately. Local reconstruction also needs a working Docker installation with Linux containers. Install Docker Desktop on Windows/macOS, or Docker Engine and Compose on Linux, before starting the processing engine. Official engine images are downloaded on first use and occupy several GB. First use needs internet access.

Check Docker's memory and disk allocation. Docker Desktop can see less memory than the computer has installed. By default the reconstruction worker can use half the memory Docker reports, up to 16 GiB. You can set a different limit under **Process → Engine settings**. Keep room for WebODM, the database, other containers and your desktop. See [memory and failed runs](PROCESSING.md#memory-and-failed-runs).

CPU processing is the default. The pinned processing images target Linux x64. Apple Silicon runs them through Docker's x64 emulation; the desktop app itself is native ARM64. CUDA is optional for supported NVIDIA hardware with Docker GPU access. Apple/AMD GPUs are not CUDA devices. CPU processing remains available.

The desktop does not start at login. Close the app to stop its processing services and local ports. During an upload, active reconstruction or delivery build, finish/cancel that operation before closing. Data stays on disk. Reopening after an interrupted session reconnects to the running ODP stack when available.

## Local Windows preview

Use a separate preview to try new planner and analysis tools without changing an installed app. Run `npm run build` and `python packaging/build.py --preview` in a clean Windows checkout with the packaging requirements. Copy the complete `dist/OpenDronePlanner` folder to a writable location. Opening its executable directly creates **Preview data** beside it, independent of the working directory. Keep the whole folder to retain work. The local build is unsigned.

The preview opens with local backgrounds, controller access disabled and no processing engine. It ignores added drive settings and keeps captures in its own folder. Use **Plan → Check phone GPS scatter**, import a copy of a photo set for inspection or open **Analyze → Open practice site**. The app can still export local files. Keep trial plans and exports away from aircraft. To run a reconstruction, use the regular app.

Keep **Preview data** in its original location inside the portable folder. The preview checks for links and junctions at startup and refuses to follow redirected capture folders. If you opened the app directly in the build output, rebuilding stops to protect your work. Close the app and move the entire preview folder outside `dist` before rebuilding.

The preview and study build options are mutually exclusive. Both require a separate empty data folder for the synthetic launch test. The release collector requires explicit `false` values for both `preview` and `studyBundle` in every launch record.

## Portable study library

A separate build supports a library of guided examples. The public installers include the synthetic practice site. The example photographs and processing records for a study library stay outside this repository.

On Windows, run `npm run build` and `python packaging/build.py --study` in a clean source copy with the usual packaging requirements. Copy the **contents** of `dist/OpenDronePlanner` to `Application` and place the complete example data in the adjacent `Library` folder. Open `Application/OpenDronePlanner.exe`. The executable finds `Library` relative to itself even when launched from a different directory. Keep both folders together in a writable location. The app saves observations, browser settings and caches there.

Use a dedicated library built from materials cleared for that use. Retain image credits, licenses, site dates, original photo hashes, saved product catalogs, field sources and the exact submissions behind any control fit. Exclude engine connections, credentials, controller records and personal projects. Keep the source copy unchanged. Test on a second copy before distribution.

The `Library/study.json` manifest uses `format` set to `odp-study-1` and an array of 1 to 24 `sites`. Each site provides its capture `id`, default map `product`, `title`, `camera`, `location`, `date`, original `photos` count, `description`, interpretation `note`, `credit`, `doi` and `crop`. The four crop edges are integer pixels on the cover layer, in left, top, right, bottom order. The optional `surface` chooses an elevation layer for the cover. Each of the 1 to 12 `steps` has `title`, `detail`, `product` and `view`. Views are `map`, `relief`, `alignment`, `reference`, `photos` or `fit`. Saved comparisons also need the matching `record` ID. See the [API restrictions](API.md#study-libraries).

Run the ordinary isolated synthetic launch test on the executable. Then launch the actual study build directly. Verify the study guide, each example, the saved comparison links, the offline control photos and shutdown of its loopback port. The synthetic launch test uses a separate empty data directory and cannot prove that the example library works.

## Controller compatibility

Planning, KMZ export, capture intake and processing are cross-platform. Automatic DJI controller replacement currently uses KDE MTP on Linux and requires the system KDE/Python USB packages. Windows/macOS users export KMZ and use their controller's file-transfer workflow. No unsupported native USB implementation is claimed.

## Build and verification

The `Desktop installers` workflow builds on Windows x64, macOS Intel, macOS ARM64 and Ubuntu x64. Each runner opens the bundled root interface against isolated data. It checks the field guide, synthetic phone visits, a missing-pass rehearsal, mission persistence and area inspection. It reaches Process and Analyze, measures and reopens a line, checks a client archive with an offline viewer and verifies that the port closes after exit. A rendered 3D view adds a terrain screenshot. A platform without WebGL 2 must display the fallback. Logs, screenshots and installers are retained as build artifacts.

The tag workflow prepares a draft. Before publishing, verify the four binaries against the tag, source revision, version and expected architectures. Check `SHA256SUMS.txt`, open the native evidence ZIP and inspect each launch record and screenshot. These checks do not establish aircraft behavior, OS signing status or reconstruction performance on every platform.

Source build: install `packaging/requirements.txt`, run `npm ci`, `npm run build`, then `python packaging/build.py`. Run `python packaging/selftest.py` on the built platform. Linux packages use `packaging/linux.py`; Windows uses Inno Setup; macOS uses `hdiutil`.
