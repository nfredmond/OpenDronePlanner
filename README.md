# OpenDronePlanner

Plan an image survey, process the photographs, measure the results and give a client a map they can open offline. OpenDronePlanner is free. No account or subscription is required.

**[Open the web planner](https://opendroneplanner.vercel.app/#plan)** · [Try the field tools](https://opendroneplanner.vercel.app/#tools) · [Get the desktop beta](https://opendroneplanner.vercel.app/#downloads)

The [website](https://opendroneplanner.vercel.app/) works on a phone or computer. Sketch a site, check photo spacing and print the plan. Save in this browser or use an optional account to open the sketch elsewhere. Only **Save to account** sends your settings and any boundary coordinates to Supabase. See [web tools and privacy](docs/WEBSITE.md).

Use the desktop app for route generation, DJI files, reconstruction, ground control, measurement and client delivery. Photos, engine files and desktop projects stay on your computer. The stable 2.0.0 release predates the Analyze workspace.

## Start with what you have

| Your starting point | First steps in the beta |
|---|---|
| No photos yet | Open **Analyze → Open practice site**. Measure a pile, swipe between two dates and prepare a sample report. The yard is synthetic. |
| DJI Mini 4 Pro | In **Plan**, choose 12 MP or 48 MP. Draw a boundary and set takeoff. Check spacing, timing, target size and terrain before using **Export**. |
| Existing drone photos | In **Process**, create a capture, check the originals, then select control and camera inputs. Reconstruction runs in a dedicated WebODM stack. |
| Survey receiver | Map your grid CSV under **Ground control**, verify the frame, compare a second occupation, assign roles and mark controls in the original images. |
| Finished mapping products | Open a north-up projected GeoTIFF in **Analyze**. Measure, check, compare and deliver without Docker. |

[Illustrated field guide](docs/FIELD_GUIDE.html) · [Photo processing and analysis](docs/PROCESSING.md) · [Verification record](docs/VERIFICATION.md) · [Feature coverage](docs/FEATURES.md)

## Published downloads

Get the [2.1.0-beta.3 installers, checksums and native launch evidence](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.1.0-beta.3). The table below links to the stable 2.0.0 release.

[Published releases](https://github.com/nfredmond/OpenDronePlanner/releases) · [Installation and build guide](docs/DISTRIBUTION.md)

| Computer | Installer |
|---|---|
| Windows 10/11, x64 | [Setup EXE](https://github.com/nfredmond/OpenDronePlanner/releases/latest/download/OpenDronePlanner-Windows-x64-Setup.exe) |
| Mac, Apple Silicon | [ARM64 DMG](https://github.com/nfredmond/OpenDronePlanner/releases/latest/download/OpenDronePlanner-macOS-arm64.dmg) |
| Mac, Intel | [Intel DMG](https://github.com/nfredmond/OpenDronePlanner/releases/latest/download/OpenDronePlanner-macOS-x64.dmg) |
| Ubuntu 24.04+ / compatible Debian, x64 | [DEB package](https://github.com/nfredmond/OpenDronePlanner/releases/latest/download/OpenDronePlanner-Linux-x64.deb) |

Install the app, then open OpenDronePlanner from its shortcut or application menu. Python, Node and Git are bundled or unnecessary. The app never adds itself to login startup. Closing its window stops its local services after you finish or cancel active work.

The installers are unsigned, so Windows/macOS may require approval to open them. Planning and map analysis run locally. Reconstruction requires Docker with Linux containers. CPU is the default. NVIDIA CUDA is optional. The public beta.3 supports direct controller transfers on Linux with KDE. The beta.4 source adds [experimental Windows USB transfer](docs/DISTRIBUTION.md#controller-compatibility). All platforms support KMZ export.

![Synthetic survey and terrain profile in the native desktop app](docs/images/planning.png)

## Plan and export

- Draw polygons, rectangles, multiple areas, exclusion polygons and corridor centerlines.
- Generate survey grids, crosshatch coverage, corridor surveys and POI orbits.
- Try **Plan → Flight rehearsal**. Miss two passes over a synthetic yard, change overlap or add a perpendicular grid, then compare the results with the complete route.
- Choose [**Check survey area**](docs/PROCESSING.md#check-a-survey-area) to see where the planned camera positions may leave gaps. After capture, inspect nearby original photos and save private inspection points.
- Add, drag, reorder, duplicate, reverse and edit individual or grouped waypoints. Undo and redo edits.
- Set camera dimensions, overlap, capture spacing, speed, gimbal pitch, heading, hover time and photo/video actions.
- Choose a flight direction or use the longest boundary edge. Route survey connectors around exclusions.
- Import DJI KMZ, KML boundaries/routes, GeoJSON or portable ODP projects. Preserve the original KMZ for unchanged transfer.
- Load terrain from USGS 3DEP or a local elevation GeoTIFF. Check the terrain profile and adjust heights relative to takeoff. Use a saved site image as a visual background.
- Save missions and settings presets locally. Use **Library → Save as a new copy** to start a related mission. Importing a portable ODP project opens a new copy. Wait for the draft saved message before closing.
- Estimate distance, GSD, photo positions and flight time with takeoff/return transit. Split routes by waypoint count and a configurable battery budget.
- Export DJI KMZ, a ZIP of separate flight KMZs, GeoJSON, route KML, waypoint CSV, an ODP project or a printable field brief.
- Preview the route with a moving marker. The animation cannot predict aircraft dynamics.
- Back up and replace one DJI Fly flight slot over USB/MTP, verify the copied bytes, and restore on failure.
- Use the same planning engine through a CLI or authenticated loopback API.

## Work within your equipment’s limits

**Can a long phone average replace ground control?** No. Several readings can cluster tightly around a displaced location. Reflections, poor sky visibility and common errors can affect an entire visit. Use **Plan → Check phone GPS scatter** for scouting, compare a return visit and check a known point. Save the standalone phone logger if the browser supports location from a local file. A phone connected to a corrected receiver may display that receiver’s position. Record which instrument supplied the fix.

A Mini 4 Pro can produce detailed imagery. For a level site at 60 m, the 12 MP preset estimates 2.07 cm per pixel. A 50 cm target spans roughly 24 pixels. At 80% front overlap the nominal shot spacing is about 12.5 m. A two-second interval at 5 m/s travels 10 m. A five-second interval travels 25 m. Confirm your actual mode, timestamps and sharpness. These are planning estimates. Pixel size alone cannot tell you where a map lies on the ground.

On one small public Mini 4 Pro site, three targets left out of the adjustment had a horizontal RMSE of 2.53 m on the photo GPS map and 2.43 cm on the map with five surveyed controls. The same images produced both maps. The target IDs were inferred from their layout. See [how the targets were identified and why the result is exploratory](docs/VERIFICATION.md#two-mini-4-pro-maps-30-december-2026).

- **On a budget**, print the checkerboards, verify their size, record their IDs and tape several level spans. Use two-point lines to compare map lengths against measured spans. Allow for grid scale and slope. This checks local scale only.
- **When a job needs reliable coordinates**, work with a qualified survey professional or use an appropriate corrected receiver and field procedure. Establish the horizontal frame and heights, check a known mark and reoccupy targets. Reserve independent checkpoints before fitting.
- **With an RTK or PPK aircraft**, inspect the fix history, camera positions and uncertainties. Keep independent checkpoints. A fixed flag does not establish delivered accuracy.

See [field and regulatory sources](docs/SOURCES.md). Confirm operating authority, airspace, site permission and professional licensing for each job.

## Capture and reconstruct

![Reconstructed public Brighton Beach sample in the embedded WebODM map](docs/images/processing-map.png)

![Point cloud generated from the public sample photos](docs/images/processing-3d.png)

These historical WebODM views use [Piero Toffanin’s public Brighton Beach photos](https://github.com/pierotofy/drone_dataset_brighton_beach). See the [verification record](docs/VERIFICATION.md) for the scope of each test.

- Import photos, videos and matching SRT telemetry, ground control and field records by dropping files or selecting a folder. ODP copies originals, records SHA-256 checksums, and displays readable photo positions.
- Link a capture to the current plan or start without one. Run full photo checks. Inspect timestamps, duplicate bytes, repeated RAW and JPEG exposures, camera spacing and optional level-ground coverage. Exclude a photo with a reason and keep its original.
- Compare planned photo waypoints with recorded positions. Check for whole-second camera times or compare consecutive exposures with a matching [Phantom 4 RTK log](docs/PROCESSING.md#check-the-photo-clock).
- Separate controls, withheld checks and other references. Find checkerboards or bright rings by image contrast, verify the centers yourself and export a guided control file. This processing path is experimental.
- Choose embedded camera positions, a supplied geolocation file or supported corrected camera records. Preserve each submission’s inputs and options.
- Choose quick preview, map/elevation, detailed model or multispectral presets. Search and edit all options advertised by the running engine.
- Run the official ODX engine through a dedicated local WebODM stack. Choose CPU threads, [worker memory](docs/PROCESSING.md#memory-and-failed-runs) and optional NVIDIA CUDA. The app checks GPU access before startup. Only supported stages use CUDA.
- Open the full WebODM workspace inside the desktop app for its upstream viewers, processing controls, GCP tools, measurements and exports. Features depend on the imagery, task options and installed upstream version.
- Download actual completed orthomosaics, DSM/DTM, point clouds, textured models, camera records and engine quality reports. Outputs appear when the engine creates them.
- [Review the control fit](docs/PROCESSING.md#review-the-control-fit). Select **Inspect photos** to compare each submitted mark with the model’s projection on the original image. Use separate checkpoints to test the delivered map.
- Save an independent local copy of a finished map or elevation product. Preserve the **Private record** and large processing archives in protected storage.

## Analyze and deliver

- Inspect maps at native resolution. Add notes, trace distances and areas, read profiles and explore terrain in 3D. Move vertices or reuse a compatible outline on a new date.
- Measure above and below a fitted plane or explicit level. Compare dates on stable ground, then estimate cut and fill. Review missing data, signed differences, height sensitivity and any cost or density assumptions.
- Choose [Compare → Check alignment](docs/PROCESSING.md#compare-two-orthomosaics). Mark the same features on two orthomosaics and inspect their offsets and the distances between them. This private comparison works without survey gear.
- Compare marked targets against withheld points. Inspect signed offsets, worst errors, counts, omissions, bias and RMSE. Use a private reference comparison for uncertain points.
- Review one map and selected observations in **Deliver**. Prepare a printable report, CSV tables, a GeoPackage and checksums. Add an offline interactive viewer, a second date, difference grids or a reviewed source GeoTIFF as needed. Keep private processing archives separate.

ODP does not infer survey accuracy from completion, GPS tags or pixel size. It preserves missing evidence and distinguishes a planned route from recorded photo positions. Video, multispectral, thermal and ground-control workflows use upstream capabilities; the verification record identifies which were exercised with real data.

## Install from source on Ubuntu or KDE

Use Python 3.12 or newer, a Node.js version supported by Vite 7, npm, uv and system Qt6 WebEngine. USB integration requires KDE KIO MTP, D-Bus and PyGObject.

On Ubuntu the system packages are `python3-pyqt6.qtwebengine`, `python3-dbus`, `python3-gi`, `kio-extras` and `kdialog`. Install missing packages using your system package manager, then:

```bash
git clone https://github.com/nfredmond/OpenDronePlanner.git
cd OpenDronePlanner
./install.sh
```

The installer creates **OpenDronePlanner** and **Waypoint Transfer** desktop shortcuts. It uses a virtual environment with the system Qt bindings, installs Python geometry dependencies and builds the local web interface. It does not configure login startup.

Open the planner with its icon or `./launch-planner.sh`. The desktop window owns a loopback service on a free port. Closing the window stops that service. It refuses to close during an active USB operation.

For bundled Windows, macOS and Linux releases, use the download links above. The source installer in this section targets Ubuntu/KDE.

## First mission

1. Draw a boundary, add a takeoff point and enter your camera/flight settings. Generate the path.
2. Click or drag waypoints to refine it. Shift-drag selects a group and zooms to it. Add terrain if needed.
3. In **Export**, load the profile from a known-good DJI KMZ for your aircraft. With the beta.4 Windows or Linux/KDE build, you can also load the profile directly from a [saved controller flight](#remember-one-dji-fly-flight). Your drawn route stays in place.
4. Choose the mission completion and signal-loss actions. Resolve red validation messages and export the mission. Check the route, altitude reference, camera behavior and aircraft acceptance in DJI Fly before flying.

## Remember one DJI Fly flight

Use a dedicated waypoint flight that you can replace. Keep important flights backed up separately. This workflow needs an unlocked controller that exposes its own DJI Fly files through USB file transfer. If DJI Fly runs on a connected phone, the files may be on the phone. The Windows helper does not browse phones.

1. Connect one controller with a USB data cable. Select **File transfer**. In **Export**, select **Find saved flight over USB**. This check only reads files. If nothing appears, see [Windows connection checks](docs/DISTRIBUTION.md#windows-connection-checks).
2. If the filenames are hard to recognize, save one new waypoint flight in DJI Fly. Close the route. Select **Check again** and inspect the flight marked **New since last check**. With an empty first scan, inspect the new flight directly.
3. Compare the first point, waypoint count and route shape with DJI Fly. The north-up sketch shows the saved flight. The main map keeps your plan. Choose **Remember this flight** and confirm the storage and filename. Select **Use aircraft profile from this flight** if needed. These steps leave the controller unchanged.
4. On later visits, **Find saved flight over USB** checks for the same controller, storage, file and contents. Confirm the replacement only when the displayed flight is the one you intend to replace. Keep USB connected until verification finishes.
5. Check the actual route in DJI Fly. The thumbnail and title can still show the old flight. A verified copy proves only that the file bytes matched. The app cannot arm the aircraft or confirm acceptance by DJI Fly.

The circle marks the first point and the square marks the last. The length adds straight horizontal segments between waypoints. It excludes turns, takeoff and return. Some files have no sketch, including flights with more than one path or unclear waypoint order. If you cannot identify the saved flight, stop and check it in DJI Fly.

The separate **Waypoint Transfer** shortcut on KDE also requires a flight selected in **Export**. Dropping a KMZ opens a review. Confirm the storage, saved flight and incoming file. Cancel to leave the controller unchanged. If you used an older version that remembered only a filename, confirm your choice again in **Export**.

If DJI Fly changes the file, the planner stops. Check the controller before using **Forget saved flight choice** to select again. **Restore previous flight** checks the local backup and the destination. If recovery remains unresolved, keep the affected flight unused and preserve [the backup and transfer record](docs/DISTRIBUTION.md#controller-compatibility).

## Accuracy and compatibility boundaries

Generated KMZs use DJI WPML and preserve the imported aircraft identity. DJI's public WPML documentation primarily covers enterprise aircraft. **Structural checks and successful USB copying do not prove that a consumer aircraft will execute a generated mission correctly.** No aircraft is armed or flown by this application. Firmware-specific DJI Fly acceptance and flight behavior need controller and field verification.

Unrecognized imported actions block rewritten export until explicitly cleared. The original imported KMZ remains available for byte-preserving transfer. Supported gradual gimbal movements are retained. Edited exports are newly generated files, not lossless preservation of every vendor extension.

GSD and overlap estimates assume the camera dimensions entered by the pilot, a nadir view and level ground. Default camera dimensions are planning assumptions, not an automatically identified camera. Terrain is sampled at intervals of at most 30 m along the planned route. It is bare earth, not a tree, wire or obstacle model. Missing terrain blocks terrain-following export; it is never replaced with zero. Local DEM band 1 must contain elevations in meters. USGS coverage and source accuracy vary. Takeoff and terrain must use the same vertical reference for relative-height calculations.

Exclusion checks use straight route segments. Curved turns, takeoff/return behavior, regulatory authorization, live weather, obstacle avoidance and actual battery performance are not certified by the planner. Draw your own clearance buffers and review the actual site. Multi-area transit legs can require manual adjustment.

## Local files and privacy

- Planner missions, presets, drafts, profiles and imported DEMs: `~/.local/share/opendroneplanner/`
- Controller slot identity and verified backup receipts: `~/.local/share/waypoint-transfer/`
- These files are outside the source repository. An ODP project can contain the original imported KMZ, so treat exported projects as flight data.
- Choose **Local maps** or set `ODP_LOCAL_MAPS=1` before launch to disable online basemaps, place search and USGS lookups. The `--offline` option only disables controller access.
- Online basemaps contact OpenStreetMap, Esri or USGS. Place search sends the entered query to Nominatim. The USGS terrain button sends route coordinates to the 3DEP service. Local GeoTIFF processing stays on the computer.
- Capture media, field records, map copies and manifests live in `~/.local/share/opendroneplanner/processing/`, or in the folder shown under **New captures save to** if you choose another drive. Processing databases and generated products also live in local Docker volumes named `odp-processing_*`. Back up every location you use.
- On Windows/macOS the default data folder is also `.local/share/opendroneplanner` within your home folder. `ODP_DATA_DIR` can override it.
- The dedicated WebODM account is generated locally. Its credentials stay in local settings. Engine images download from public registries. WebODM viewers and optional upstream services may contact their map/service providers.
- ODP adds no telemetry or external AI API. Reports, interactive maps, project files and archives can reveal locations. Review each delivery before sharing.

## Development and agents

```bash
npm run build
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -B check_planner_mutations.py
.venv/bin/python -B check_mutations.py
.venv/bin/python -B check_processing_mutations.py
.venv/bin/python -B check_analysis_mutations.py

# Browser development: explicit server lifetime, no controller access
ODP_DATA_DIR=/tmp/odp-dev .venv/bin/python server.py --port 8765 --offline
```

See [API and CLI](docs/API.md), [feature coverage](docs/FEATURES.md), [verification](docs/VERIFICATION.md), and [agent instructions](AGENTS.md).

## License and acknowledgments

ODP source is MIT. OpenDronePlanner is independent of DJI, Trimble, DroneDeploy and WaypointMap. WebODM/ODX run as separate official containers under their own licenses. Bundled Qt/Python/GIS libraries retain their licenses. See [third-party notices](docs/THIRD_PARTY.md) and [sources](docs/SOURCES.md). Map data and imagery retain provider attribution and terms.
