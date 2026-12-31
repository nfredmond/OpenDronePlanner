# Verification record

## Desktop beta.4 candidate, 31 December 2026 UTC

The [four installer jobs](https://github.com/nfredmond/OpenDronePlanner/actions/runs/52936276043) and [GitHub checks](https://github.com/nfredmond/OpenDronePlanner/actions/runs/52936275905) passed at [`538b04f`](https://github.com/nfredmond/OpenDronePlanner/commit/538b04fade19984d1d08fac18d15cc4979d9186d). This was a build from `main`. The [public prerelease](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.1.0-beta.3) remains beta.3. All 26 files on the [live site](https://opendroneplanner.vercel.app/) matched the production manifest. Its download links still point to beta.3.

All eight installer and launch archives matched GitHub's SHA-256 digests. Review covered all 33 native screenshots. Each app opened the planner, reached Process and Analyze, measured and reopened a 40 m line on the practice map, checked a client export and closed its local port.

- **Windows x64.** Setup upgraded beta.3 in place. The installed executable, registry entry, desktop and Start menu shortcuts and bundled USB helper passed their checks. The installed app passed with WebGL 2 and again with graphics acceleration disabled. Both runs passed again after four unused JavaScript and CSS files from older builds were archived outside the installation.
- **Linux x64.** The bundled app and a second launch from the extracted Debian package passed. The executable architecture and package version matched the build.
- **macOS Intel and Apple silicon.** Both disk images passed integrity checks. Each app passed its initial launch and a second launch from a read-only mount. Both architectures and versions matched. Apple silicon rendered the 3D view with WebGL 2.

An earlier launch showed that the altitude profile could move the toolbar over an endpoint after the map fitted the route. Anchoring the toolbar to the map left all 250 synthetic waypoint coordinates unchanged. The test reopened the saved mission, then checked route fitting and coverage at 13 window sizes. The takeoff, first and last markers stayed clear. Switching coverage on preserved manual zoom. In the mission library, using **Undo** to return from a new copy to the original cleared the message about saving the copy. Repeating **Undo** and **Redo** left both saved missions intact.

The Windows desktop suite ran 390 tests with one platform-specific skip. All seven packaging tests passed. Linux ran 396 tests with one skip, plus 11 website tests and eight browser and desktop comparison tests. The Python mutation tests caught 288 deliberate faults on Windows and 289 on Linux. All 57 Windows and 58 Linux controls passed.

## Saved DJI Fly flight, 31 December 2026 UTC

The beta.4 source adds an experimental Windows transfer path. Verification used synthetic files, simulated storage and an isolated local API. No physical controller or aircraft was accessed. The public beta.3 installers predate this change.

On Windows x64, the compiled helper passed its in-memory tests. A Python request containing binary data also passed through the compiled parser, simulated replacement and listing. The test does not call Windows Portable Devices. Driver identity properties, access to Android application storage, filename changes, disconnect behavior on real hardware and DJI Fly acceptance remain unverified.

The Qt test opened the root interface with a synthetic plan and checked the service root, PID and port closure. It identified a second saved flight, canceled a selection, remembered the second flight, imported its aircraft profile without changing the route, canceled a send and then confirmed a send and restore. The first flight stayed unchanged. The second matched the initial KMZ after restoration. Both local copies stayed outside the checkout.

Regression cases cover stale selections, changed controllers and storage, missing files, rejected writes, unrelated edits, interrupted renames, recovery after reconnect, cleanup warnings and a submodel declared only in the template. A missing flight requires both a pending receipt and a verified displaced copy for the same transaction. A leftover from a completed send cannot authorize a new restore.

The KDE shortcut now requires a confirmed flight choice before replacing a file and checks the selected backup before restoring it. After two simulated rename refusals and a restart, the planner could restore the original or forget the choice with the backup intact. If the planner cannot verify that the file stayed in place after a refused rename, recovery remains pending.

At the candidate revision, the transfer subset of the Windows Python tests caught 24 deliberate faults and passed six controls. Separate tests of the compiled Windows helper caught seven faults and passed two controls. To repeat the simulated Qt check, install the desktop packaging dependencies, run `npm run build`, then run `python packaging/check_controller_ui.py`. The Windows package self-test also runs the bundled helper in synthetic mode.

### Reconnection and backup selection

Eight separate Windows processes opened the same isolated app data through the local API. Of three simulated flights, two had identical KMZ files under the same filename on different storage devices. The planner remembered the chosen location across restarts. It made no writes when that flight was missing or had changed. Two successive restores recovered the first plan and then the original file byte for byte. The other two flights stayed unchanged and every service closed its port.

The synthetic Mini 4 Pro plans used the 12 MP and 48 MP camera presets. Their 66 and 36 waypoints respectively matched both the template and executable documents in the transferred archives. A separate XML check compared point order, coordinates, relative heights, speeds, gimbal angles, photo actions, finish and signal-loss settings. This checks the exported instructions only.

A follow-up regression test also switched the remembered choice to an identical copy on the other storage device. The planner offered no backup for that copy. The expanded Windows desktop suite ran 391 tests with one skip. All seven packaging tests passed. The transfer tests caught 25 faults, including a change that ignored storage identity when choosing a backup. All six controls passed.

## Desktop beta.3 and web planner, 31 December 2026 UTC

The [tagged build](https://github.com/nfredmond/OpenDronePlanner/actions/runs/52869341469) produced the [four beta.3 installers](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.1.0-beta.3) from `bb553d8b788e23c4fa67fbabff252b0c4356727a`. Windows x64, Linux x64 and both Mac architectures passed native startup, measurement, export and port closure. The Intel Mac disk-image tool reported a busy resource once. Its retry on the same revision succeeded. All six downloads matched their GitHub digests. The four installers and launch archive also matched `SHA256SUMS.txt`. Both disk images and the Debian archive passed integrity checks.

Review covered all 33 images in the launch archive. The Apple Silicon runner captured the phone and rehearsal views before painting had finished. A [second check](https://github.com/nfredmond/OpenDronePlanner/actions/runs/52893911584) verified the same disk image and launched its app three times from a read-only mount. All three runs passed. The second and third captured the completed views. The first two rendered 3D. The third ran with GPU acceleration disabled and showed the fallback.

On Windows, the verified installer upgraded beta.2 in place. The registry, executable version and two shortcuts matched. The installed application opened with isolated synthetic data, completed all 13 checks including WebGL 2, and closed its port. The Linux package and Intel Mac disk image received archive and bundled-app checks. They were not installed on clean machines. No aircraft or controller was used.

The [web planner](https://opendroneplanner.vercel.app/#plan) exported 36 synthetic outlines and camera combinations through the real desktop importer and generator. Counts agreed and corresponding modeled positions were within 0.00001 m in the local projection. This is agreement between calculations, not field accuracy. The west pile example gained 1,205.27 m³ across 1,812.8 m² in the synthetic yard. The site also passed comparisons of 15 rehearsal settings and 25 phone visits with the desktop and rejected 91 invalid cases.

Public checks covered 320, 390, 710 and 1,366 pixel layouts, device saves, printing, two separate sign-in sessions, an edit conflict, a simulated expired session, account removal and a phone CSV recorded with simulated location readings. The account service started empty and returned to zero test users, sessions and drafts. No real phone, mailbox, survey record or customer data was used.

## Survey area review, 30 December 2026

**Flight rehearsal** used a synthetic 120 by 74 m yard with 63,360 sample locations. The Mini 4 Pro 12 MP example at 32 m, 78% front overlap and 68% side overlap had 108 planned exposures. Omitting the two middle passes left 72 exposures. Of the sampled locations, 7,720 had fewer than three central views, including 3,284 with zero. The complete grid and the two-direction example with those same passes missing each had zero locations below three. The example has no geographic position.

In a separate test, merging camera centers within 1 cm kept 104 distinct positions from 108 rounded crosshatch records. This eliminated 1,128 false threshold changes. A camera pitched at −88° with zero roll at 60 m reduced the central circle to a radius of 28.73 m for that test lens. A 100 m Mini 4 Pro 48 MP case used the shorter realized spacing of 37 m for a 5 s interval, giving 7.40 m/s. A thin extension of a test boundary and another separated from the nearest samples by an exclusion both required a smaller review area.

An independent calculation used WGS 84 geodesics and direct distances to each circle. It matched all 194,880 grid counts on copies of two public photo sets. Each test rectangle extended 5% beyond the camera positions on each side. The following heights and diagonal fields of view were **assumptions** for checking the computation.

| Photos | Assumed height and view | Included positions | Samples | Below three | Zero views |
|---|---|---:|---:|---:|---:|
| Iuvanum, Mini 4 Pro | 20 m, 82.1° | 36 | 94,080 | 6,783 | 2,930 |
| Wards Hill, Phantom 4 RTK | 60 m, 84° | 409 | 100,800 | 46,222 | 43,833 |

The Wards Hill model omitted 21 frames and reduced 366 circles for tilt. The test bounds are arbitrary. These numbers cannot establish actual coverage, matching, obstacle clearance or map accuracy.

Browser checks verified the local service and its shutdown. They covered widths of 320, 390, 710, 830, 1,280 and 1,366 pixels, English and Spanish number formats, keyboard inspection, changing grids and cameras, reset, locating a sample, opening original photos and exporting inspection points. The mission draft, photo selection and file checksums stayed unchanged. The two public site copies opened the expected original photos at four widths and kept all 13 study records unchanged. The illustrated guide printed to 13 pages on both Letter and A4.

The Windows desktop suite ran 332 tests with one macOS resource-link skip. Four assembly tests passed. The planner, processing and analysis mutation runs caught 26, 130 and 106 changes respectively, with 2, 22 and 27 passing controls. The Linux checks cover transfer separately. No real controller, aircraft or new flight was used in this review.

## Windows planner preview, 30 December 2026

Isolated browser checks opened the local preview and regular planner through the root page at widths of 1,366, 830, 390 and 320 pixels. Each check verified the service root, listening process and port closure. Both interfaces showed the synthetic running distance changing from 2.52 m to 2.39 m and opened the practice map with four observations. The preview omitted controller actions, engine startup, Docker setup and added drives. The regular planner retained those controls. The checks made no external requests and did not operate a controller or processing engine.

Synthetic Windows junctions redirected the data root, the captures folder or an individual capture. The preview rejected the redirected paths and left the outside test files unchanged. A separate assembly test checked that a saved preview project blocks a rebuild. The release collector rejected preview and study records. Two groups of refused API requests passed 12 consecutive runs each after the service began reading small requests before returning an error.

The Windows suite ran 320 tests. One macOS resource-link test required privileges unavailable on the Windows test machine and was skipped. Linux-specific transfer tests run separately in GitHub checks. These results do not establish aircraft behavior or survey accuracy.

## Phone scouting, 30 December 2026

In the source build, two synthetic ten-minute visits contain 601 readings each. The first mean differed by 2.39 m from the known point while the 95th percentile of distances from that mean was 0.27 m. The two means differed by 0.11 m. Both visits include an intentional shared offset. These values illustrate a measurement issue. They do not characterize any phone or receiver.

An isolated browser downloaded the standalone logger and opened it as a local file. With simulated location callbacks, it retained three of eight readings. The others had repeated or older timestamps, an invalid latitude or a missing numeric coordinate. The exported CSV reopened in the planner with its original target ID, a 66-second duration and a 64-second gap. A callback after stopping did not change the record. No external logger request was observed.

At widths of 1,366, 830, 390 and 320 pixels, the planner exercised the running mean, a known point, a return visit and plain coordinate pairs with no clock. It rejected mixed IDs, conflicting visits and a repeated file. Tests covered 50,000 fixes, offset time zones and a visit spanning midnight. The API left the isolated data directory unchanged. The planner tests caught seven deliberate changes to the phone checks and calculations. The unchanged phone control passed.

An independent review found that a changed first visit could keep an earlier reference, failed imports could erase pasted readings and some legacy encodings could merge distinct target names. It also identified missing return-visit diagnostics. The revised dialog passed all four widths with the comparison controls closed during a target change. Failed replacements preserved the pasted CSV, two different accented IDs remained distinct in UTF-8 and invalid bytes stopped the import. The return view showed the longest gap and warned when all coordinates repeated.

These checks used simulated inputs. No physical phone, receiver, aircraft or controller was used.

## Offline field studies, 30 December 2026

A separate Windows library combined the public [Iuvanum](#two-mini-4-pro-maps-30-december-2026) and [Wards Hill](#wards-hill-quarry) examples below. The copy retained 466 original photos, three completed submissions, six GeoTIFFs, six private reference comparisons and one map alignment. The study registers contain references only. The original analysis records and the real-time processing connections were kept separate.

The service verified each copied product and reopened both control reviews. At all 104 submitted marks, lossless crops from the authenticated photo endpoint matched separate reads from the original photos. The six reference diagrams returned the expected point counts. The two height layers for Iuvanum retain an unknown height reference.

At widths of 1,366, 830, 390 and 320 pixels, browser checks opened both 3D surfaces, the saved alignment, map targets at native resolution, control photos and images excluded from the quarry run. A 240-pixel horizontal line on the 1 cm Iuvanum grid measured 2.40 m and reopened after changing workspaces. No external requests or page errors were observed. The original photo, control, product and reference records stayed unchanged. The test ports closed.

An independent review identified two ways to mix records between runs. The original view used the capture's current photo selection and showed all control fits for the site. The updated view requires the selected map's saved submission, labels its run and checks the original photo records. In the Mini study, map A showed no control fit and map B showed five controls. Opening the site again selected map A. A synthetic three-run test also distinguished a paired RAW omission from the current selection and rejected a mismatched input size, hash, omission list or run time.

Windows ran 310 tests with one skip and the three platform exclusions described under [capture recovery](#capture-recovery). The analysis mutation suite caught 84 faults and retained all 24 controls. These results cover software and the saved examples. No new flight or independent field survey took place.

The separate Windows study executable built from `23da5b0` passed its synthetic launch test, including WebGL 2, measurement, reopening, viewer and export. Direct and launcher starts on a test copy reached both sites, all six layers and the two sets of submitted marks. Both closed their local ports and released their locks. The 4,859 entries in the initial checksum file matched the assembled library. A missing default layer produced an error and a synthetic timing log did not expose the unavailable timing action in study mode.

## Two Mini 4 Pro maps, 30 December 2026

The same 36 downward photos of the [Iuvanum theater](https://doi.org/10.5281/zenodo.16902954) produced two 1 cm orthomosaics. The survey by Pepe, Dewedar and Palombo (2025, CC BY 4.0) included an eight-point coordinate file. This source-build replay used the saved outputs of the [December 23 reconstructions](#mini-4-pro-positions-with-and-without-control). It involved no new flight or adjustment.

### Shared features on the two maps

Eight large checkerboards appeared on both orthomosaics. Their layout did not match the survey file under any of the 40,320 assignments. The selected centers were kept as corresponding image features, labeled Board 1 to Board 8. They have no assigned survey coordinates.

**Check alignment** compared the photo GPS map (A) with the map fitted to five controls (B). A lay farther east and north at all eight marks. Mean offsets were +1.737 m east and +1.942 m north. Horizontal RMS was 2.636 m and the largest offset was 3.145 m.

All 28 distances between features were longer in A, by 3.788% to 4.463% relative to B. The median was +4.186%. The longest span on B measured 24.274 m there and 25.265 m on A. Several spans share each board. They do not represent 28 independent observations.

### Small targets and the survey file

The survey targets were smaller checkerboards on white. After inspecting the reference pattern, an experimental image search looked across both maps for two opposed dark sectors. The midpoint of their intensity centers provided each pick. The selected centers were recorded before assigning IDs. The five fitted locations were also compared with crops of the original photos.

All 40,320 assignments were ranked separately on each map by the differences between interpoint distances and the survey layout. A common scale was allowed only for matching. The best RMS length differences were 0.019 m and 0.023 m. The next choices gave 1.023 m and 0.984 m. The comparison below uses the original grid coordinates with no fitted transformation.

| Horizontal difference from the published survey | Photo GPS only | Five surveyed controls |
|---|---:|---:|
| Three targets withheld from the fit, RMSE | 2.530 m | 0.0243 m |
| Largest difference among those three | 2.580 m | 0.0307 m |
| Five locations used as control on B, RMSE | 2.532 m | 0.0276 m |
| Median span difference across all eight small targets | +4.109% | −0.010% |

T8, T13 and T16 stayed out of the reconstruction control file. Their coordinates helped identify the layout. This was an exploratory comparison with a known reference pattern. All points share one survey source and the three withheld points lie among the controls. A common survey error could remain hidden. The site is small and unusually detailed. These figures cannot predict a different flight's accuracy.

The app saved four private reference records and no formal checkpoint results in this replay. The earlier 2.5 cm map measurement used separate picks. The new comparison did not evaluate height because the survey height reference remains unresolved.

### Alignment software checks

Separate Rasterio and NumPy calculations agreed with the authenticated API within 0.00000001 m on the signed offsets of the 16 small target picks and eight large feature pairs. All 28 large-board spans and their percentages matched. With the marks hidden, 70 displayed RGB samples from the two maps matched the source pixels after a keyboard pan.

At 1,366, 830, 390 and 320 pixels, the local interface opened the saved comparison from both map orders, allowed native-resolution picking, preserved a canceled dismissal and reopened each new comparison. The desktop-width check verified the private JSON, delayed refinement, failed image and retry, and rejection of a simulated stale save. Another check held the save response open while Escape was pressed. The app saved one record. The product list, survey summary, private references, measurements and checks stayed unchanged. No external requests or page errors were observed.

Synthetic tests covered unequal origins and resolutions, US survey feet, missing pixels, duplicate marks, sign reversal, span denominators, changed map bytes and private records passed to client delivery. The frontend built successfully. Windows ran 295 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 319 with one Windows-only skip. The four mutation suites caught 229 deliberate faults and retained all 46 unchanged controls.

An independent review found that changing a GeoTIFF between hashing and decoding could supply different pixels. It also found that an alpha mask could hide a target from the viewer while leaving it visible to refinement. The corrected reader checks the bytes it passes to the decoder against block digests derived from the verified file. A test replaced both map roles in turn, keeping the same length and modification time. Neither comparison was saved. Both refinement methods rejected a hidden target. On seven public GeoTIFFs, values and masks in 35 windows agreed with separate reads.

A second interface test saved another measurement during a comparison. The app checked both map records, kept the picks and accepted the next save with the current revision. When the response was dropped after a successful save, the app found the private receipt and opened the result without duplicating it. The four-width test passed again. Windows ran 301 tests with one skip and the same three exclusions. The analysis suite caught 74 faults and retained 22 unchanged controls.

## Control fit and delivered maps, 29 December 2026

### Wards Hill Quarry

The [EuroSDR benchmark](https://doi.org/10.5281/zenodo.10059050) by Mills and colleagues (2023, CC BY 4.0) includes a Phantom 4 RTK survey of Wards Hill Quarry, UK, on 25 August 2021. The source build processed 409 near-nadir photos from sequence `100_0004`. The selection excluded 21 tilted views. Seven control IDs agreed with the Phase 3 list. GF8 was omitted because the source records disagreed. The engine received 69 marks on those seven controls. A1 through F8, 48 other targets, stayed out of the control file.

A [3 cm request failed during texturing](#worker-memory-and-recovery). A new submission changed only the requested orthophoto resolution to 5 cm. The original hashes, control file, selected views, embedded camera positions and settings otherwise matched. Both requests used a 5 cm DSM, medium feature quality, 8,000 minimum features, low point cloud quality and no textured 3D model output. The CPU worker used three threads, a 7,972 MiB memory limit and 512 MiB of additional swap allowance.

WebODM reported 44 minutes 16 seconds for the completed run. It reconstructed 409 cameras and 5,991,699 dense points. Reported coverage was 188,569 m² and average image GSD was 1.74 cm. Analyze saved a 10,969 × 10,373 orthomosaic and a 10,969 × 10,371 surface. One successful run does not establish a memory requirement for another site.

| Evidence from the completed run | Points | Horizontal RMSE | Vertical RMSE |
|---|---:|---:|---:|
| Internal fit in the engine control file | 7 fitted | 0.54 mm | 3.17 mm |
| Differences on the finished orthomosaic and DSM | Same 7 fitted | 4.80 cm | 9.93 cm |
| Differences on the finished orthomosaic and DSM | 48 withheld | 5.54 cm | 15.40 cm |

**These are exploratory differences.** The published ETRS89 coordinates used UTM zone 30N (EPSG:25830) and GRS80 ellipsoidal heights. The delivered grids declare WGS 84 / UTM zone 30N (EPSG:32630). The app refused the original register against those grids. The comparison used copies with a documented horizontal transformation. PROJ reported 1 m nominal accuracy for `ETRS89 to WGS 84 (1)`. The published heights were retained without a vertical transformation. This procedure cannot establish centimeter agreement between datums, survey accuracy or expected aircraft performance.

**Control fit.** The engine GeoJSON listed all seven IDs and 69 photo marks. Each name matched exactly. The largest difference from a submitted pixel was below 0.000001 px. The image reprojection RMS was 0.172 px. The largest gap was 0.465 px at GC6. The engine PDF rounded its control error to 0.00 m. In the pinned CPU image, OpenSfM's `stats.py` computes triangulated minus supplied control in local east, north and up meters. The image coordinates are fractions of width and height. ODX can omit controls with no error, and its exported list does not distinguish the solver's retained marks or point roles.

**Map measurements.** The review used 55 shuffled five-meter patches with varying offsets. Ring centers were picked without displayed IDs or reference locations and locked before computing differences. Heights came from the DSM cells at transformed reference positions. All 48 withheld targets yielded both readings. The largest horizontal difference was 8.69 cm. The largest absolute height difference was 32.19 cm. Mean map minus reference height was −8.20 cm. An alternate brightness centroid gave 5.38 cm horizontal RMSE. It did not replace the locked picks.

Independent Rasterio cell reads and NumPy calculations agreed with every app difference and summary to within 0.00000001 m. This checks the arithmetic only. The app used **private reference comparisons** on separate copies. It created no formal checkpoint or client record.

**Separate incomplete run.** The earlier 3 cm task retained a camera solution but no finished map. Ring search found 262 of 336 selected photo windows, with three to seven views per withheld point. Triangulating these views before and after the engine's coordinate export gave horizontal RMSE of 1.16 and 5.48 cm and vertical RMSE of 9.51 and 9.35 cm, respectively. The two horizontal solutions differed by 5.03 cm RMS. This comparison illustrates why a model statistic cannot substitute for checking the delivered files. It does not isolate a cause for the completed run's differences.

### Control fit software checks

In an isolated profile, a replay of the verified engine GeoJSON reproduced the seven controls and 69 observations. Synthetic variants covered a changed mark, missing output, unreadable response, damaged input, uploaded control and no control. At 1,366, 390 and 320 pixels the browser loaded both application and Leaflet scripts, kept the expanded table and its scroll position during a poll, and downloaded the private record while disconnected. No page overflow, external requests or script errors were observed. Tests also changed the asset without changing its duration and checked that only approved warnings crossed into a client report.

The production frontend built successfully. A local Windows bundle launched offscreen from a folder with spaces, opened the planner, guide, Process and Analyze, measured and reopened the practice site, verified the viewer and export, and closed its port. WebGL 2 was unavailable in this offscreen test. No installer was published from this build.

After a print layout adjustment, the private report kept the seven control rows, explanation and summary together on Letter and A4. Windows ran 258 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 282 with one Windows-only skip. All four mutation suites detected 189 deliberate faults and retained 37 unchanged controls.

### Pending engine actions and transfers

The pinned WebODM task API records a pending restart before its worker resets the completion state. A synthetic replay returned the previous completed status and assets with that flag still set. The app showed **Updating**, hid the old outputs, cleared the fit and refused a map snapshot and private archive. When a control result changed during transfer but retained the same duration and warning codes, the new checks rejected both copies. A separate test changed only the bytes inside an archive. No partial archive remained.

A 33-run synthetic capture mixed successful and failed reads. Twelve consecutive automatic polls made exactly 33 control file requests, with at most four per poll. The next poll after expiry retried four. The browser replay at 1,366, 390 and 320 pixels also checked that an updating run did not expose the previous metrics or active controls.

On the completed Wards Hill task, the live CPU engine returned the same 69 observations and seven controls. The control file, camera records and quality PDF in a new private archive matched earlier downloads. A poll during a paused orthomosaic download preserved the previous control review. A new read followed the download. The map matched its earlier hash. Original submission inputs, field revision and map catalog revision stayed unchanged. The five dedicated services stopped after the idle check. No live restart was requested.

After these changes the frontend built successfully. Windows ran 264 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 288 tests with one Windows-only skip. All 39 unchanged controls passed. Assertions caught 108 deliberate faults in processing, 58 in analysis, 19 in planning and 11 in transfer, for a total of 196.

An additional synthetic test made the engine report a restart only during the final camera or control file check. The first copy of the optional file was unreadable. Both the map and private archive were rejected, and the saved status changed to **Updating**. Other tests changed the camera count while keeping the same task duration, replaced only the camera bytes inside a ZIP and exercised 33 unreadable camera files. A two-run archive identified the selected run in the manifest and labeled the other run as history in the report.

The additional checks passed in 98 targeted Windows tests and 294 Linux tests, with one skip on each platform. The processing mutation suite detected 116 faults and retained 20 unchanged controls. The isolated Wards Hill replay used the verified 409-feature camera file and 69 observations. The browser retained the review during polling and offline at all three widths.

### Original photos in control review

With the engine disconnected, the authenticated API returned all 69 matched Wards Hill observations, ordered by image gap within each of seven controls. Independent calculations using the verified GeoJSON, submitted coordinates and original image dimensions agreed to within 0.00000001 pixel. All 69 native 71 × 71 RGB windows matched separate crops from the original photos byte for byte. The capture and frozen submission files stayed unchanged.

At 1,366, 830, 390 and 320 pixels, the browser opened the largest gap for GC6 (0.465 px, rounded). At 40× zoom the test compared 75 samples from the canvas with the original image and located the turquoise cross and gold circle independently. The checks covered hidden marks, keyboard panning, successive photo changes, polling, offline access, a simulated missing photo and a simulated change of run evidence. A new review invalidated the open image. The test recorded no page errors, overflow in the reviewed controls, edits to survey marks or external requests.

The frontend production build passed. Windows ran 277 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 301 with one Windows-only skip. The four mutation suites detected 213 deliberate faults and retained 44 unchanged controls.

### Photo identity and log warnings

Synthetic tests replaced a PNG with another of the same dimensions and byte count between verification and decoding. The overview and native crop returned the verified pixels. The next request rejected the changed original. Another test replaced the photo and updated all three records of its hash. The earlier inspection became unavailable. The test images use uncompressed PNG data so the byte counts agree across platforms.

A simulated log replacement kept the task duration unchanged but added a warning about an unreadable image. An explicit refresh found the warning. A new map and private archive included the warning without the filename. A change during either transfer stopped the copy. A separate test introduced a pending restart during a poll and confirmed that the returned capture no longer offered the old review.

The Wards Hill browser replay passed again at 1,366, 830, 390 and 320 pixels. At 320 pixels a simulated failed poll removed the open image and the reviewer could reopen it. Windows ran 283 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 307 with one Windows-only skip. All 45 unchanged controls passed. The four mutation suites caught 218 deliberate faults.

A follow-up found that a refresh could accept changed photo hashes when the capture, run and submission had all been edited together. The new check reproduced the control file from the separately frozen register on all four guided submissions in the two public studies. It matched all 35 reported marks on the completed Iuvanum run and all 69 at Wards Hill. Synthetic changes to the frozen register, original identity or generated control file prevented a new review. Both review endpoints accepted an intact earlier inspection after simulated engine removal and refused it after a mark changed.

Tests also simulated low space and unavailable temporary storage without changing a valid inspection. A small compressed TIFF remained in memory even when the decoder requested a file descriptor. The four-width browser replay passed with the frozen quarry register. Windows ran 288 tests with one skip and the three platform exclusions under [capture recovery](#capture-recovery). Linux ran 312 with one Windows-only skip. The four mutation suites detected 222 deliberate faults and retained 45 unchanged controls.

### Native Windows checks

On an isolated Windows desktop, the source app opened the Windows shell folder chooser twice. Cancel left the path empty. Selecting a temporary folder with spaces returned it to the app. The new storage marker and first synthetic capture were verified under that folder. No physical drive was removed.

The local Windows bundle from the first control fit check also ran on the native Windows graphics backend. All six recorded views were inspected, including the WebGL 2 terrain view. The synthetic mission, field guide, practice measurement, reopened map, offline viewer and export checks passed and the service port closed.

## Capture recovery and practice workflow, 29 December 2026

These checks used local source builds, temporary data folders and synthetic files or identified public samples. They do not cover a new installer or a new flight.

### Bright ring targets

Tests used the seven reviewed yellow-ring controls at [Wards Hill Quarry](https://doi.org/10.5281/zenodo.10059050), from the EuroSDR benchmark by Mills and colleagues (CC BY 4.0). Their 69 image marks had already been reviewed for the reconstruction. Searching each entire 5,472 × 3,648 photo at a nominal 18-pixel outside diameter returned a candidate within two pixels of the earlier center in all 69 views. The median distance to that center was 0.051 pixels and the maximum was 0.262. Search returned a median of four candidates per photo and a maximum of eight. The other candidates were not classified.

Local refinement from deliberately offset clicks also found the 69 centers. Its median difference from the earlier image picks was 0.048 pixels and the maximum was 0.265. These comparisons use the same image content and controls used to develop the technique. They test image picking only. The withheld points did not set any thresholds.

Synthetic rings tested center refinement at nine diameters from 10 to 90 pixels and search at selected widths through 500 pixels. Tests rejected incomplete and eccentric rings, plain dots, low contrast, missing cells, stale revisions and altered originals. The saved map center retained its half-pixel offset from original-photo coordinates.

An additional 90-pixel ring with its hole displaced by three pixels moved a correct click toward the hole. Photo and map refinement now decline that suggestion. A green ring on a blue background exposed different brightness calculations. The search and both refinement paths now agree on the synthetic target. Repeating the 69 public control views gave the same counts and center differences at the precision shown above. The checkpoint report identifies assisted picks as operator-reported. A delayed error appeared only when the original observation was still selected.

At widths of 1,366, 390 and 320 pixels the offline interface passed ruler, search, restore, clear, save and reopen checks. Delayed refinement responses could not replace another photo or a new pick. The 1:1 button originally left a small image at 232 percent. After correction the 32-pixel ruler test read 32.0 at 100 percent. Each synthetic handoff retained the method, shift and omission, excluded the initial pixel and passed checksum verification. Both Letter and A4 field guides had 12 pages. Page 10 was inspected in both formats.

The production frontend built successfully. Windows passed 229 tests with the bundle symlink skip and the same three unavailable modules listed under capture recovery. Linux passed 253 with one Windows-only skip. The four mutation suites detected 163 deliberate faults and retained 33 unchanged controls.

### Phantom 4 RTK exposure timing

The [EuroSDR RPAS benchmark](https://doi.org/10.5281/zenodo.10059050) by Mills and colleagues (2023, CC BY 4.0) includes three Phantom 4 RTK sequences from Wards Hill Quarry on 25 August 2021. The timing check used all 500 JPEGs and the three matching MRK files, including tilted images. This selection differs from the reconstruction.

| Sequence | Matched photos | Adjacent pairs | GPS event median | EXIF median |
|---|---:|---:|---:|---:|
| 100_0004 | 430 | 429 | 2.498048 s | 2 s |
| 100_0005 | 38 | 37 | 2.499907 s | 3 s |
| 100_0006 | 32 | 31 | 2.497897 s | 2 s |

All photo timestamps had whole-second precision. Independent differences of consecutive log times reproduced all three medians. The first sequence gave a median horizontal speed of 4.305 m/s from photo positions and event times. The paired horizontal positions agreed within 4 mm. Both files can share the same positioning error. This verifies pairing on one camera layout only.

After a local upload timeout, reselecting the originals resumed the import. An independent readback matched all 503 source hashes. Each comparison left the capture unchanged. The browser pass checked all three logs at 1,366, 390 and 320 pixels without overflow, external requests or script errors. Both Letter and A4 field guides printed to 12 pages with a footer on each. The photo review page was inspected in both sizes.

The timing build passed 216 tests on Windows with one bundle symlink skip and the same three unavailable modules listed below. Linux passed 240 and skipped the Windows open-file test. All four mutation suites caught 151 deliberate faults and retained 30 unchanged controls. The production frontend built successfully.

### Mini 4 Pro planning assumptions

The two [Iuvanum runs](#mini-4-pro-positions-with-and-without-control) used the same 36 downward 8,064 × 6,048 photos. Back-projecting opposite image corners through each fitted Brown camera model gave diagonal angles of 86.31° and 85.64°. The Mini 4 Pro planning preset uses 82.1°. At a hypothetical 60 m above level ground, the fitted models give centerline footprint depths of 67.3 m and 66.6 m, compared with 62.7 m in the preset. These estimates depend on the fitted models and the scene. The preset is unchanged.

All 36 photos reported zero horizontal speed at exposure. Their whole-second intervals ranged from 6 to 37 seconds with a median of 8 seconds. They cannot establish the camera's sustained interval on a moving flight.

### Coordinate reference checks

Synthetic tests used ETRS89 and WGS 84 maps in the same UTM zone. At 1,366, 390 and 320 pixels the browser showed the two codes and grid names, a different realization and epoch, and a separate height conflict. The map import refused the mismatched copied reference. After clearing those details, each saved map retained its embedded EPSG code and original SHA-256. The register stayed unchanged. No checkpoints or private comparisons were recorded.

API tests also covered a simulated engine download with a mismatched reference, two unknown heights, a different local benchmark and known feet versus meters. The first three cases blocked the affected operation. The last converted a synthetic 60 ft surface cell to 18.288 m before computing the height difference.

### Windows moves between drives

Two separate Windows volumes held a synthetic 53-photo capture and its record. With the engine disconnected, the authenticated API moved the capture between volumes, deleted and restored it at the destination, then moved it back. All 54 hashes matched at each check. The same sequence preserved a read-only original without leaving a hidden copy. Two further trials with existing `.odp-moving` and `.odp-moved` data stopped before changing the earlier files. Automated tests also simulated a failed destination check, failed rollback and incomplete cleanup.

An offscreen Qt test selected a folder through the desktop dialog and created a capture there. The Windows shell dialog and physically disconnecting a drive still need hands-on checks.

### Capture recovery

At `c6a48bd`, 188 tests passed on Windows and the macOS bundle symlink check was skipped. Three modules could not load in that environment because PyQt6, D-Bus and fcntl were unavailable. Linux passed 212 tests including those modules and skipped the Windows-only open-file test. All four mutation suites passed with surviving controls. The frontend build passed.

- Real Windows junctions at the deleted folder, capture and entry boundaries left external files intact. A read-only original was erased. An open original prevented the folder reservation before any request to remove engine data.
- In the browser, a synthetic original returned after restore. Erasing its second deleted copy left a separate capture with the same name intact. Declining the unsaved-edit prompt preserved the other report. An unreadable record showed an unknown Docker count. A nested junction interrupted erase and left a retry button. After removing the test junction, retry completed. An older folder was identified and restored without inventing a deletion date.
- Automated tests covered stale confirmations, changed drive markers, uploads between chunks, restart conflicts, shared tasks, unavailable records, failed cleanup and recovery after a service restart. Engine responses were simulated. No physical drive was unplugged.
- WebODM queues a removal request. The [upstream task API](https://github.com/OpenDroneMap/WebODM/blob/master/app/api/tasks.py) was inspected on 29 December 2026. Follow-up `2d6d0dd` distinguishes a missing removal endpoint from a missing task.

### Live removal and CPU limits

The pinned CPU engine ran three disposable previews of the same ten [Wards Hill Quarry photos](https://doi.org/10.5281/zenodo.10059050) on Windows with Docker Desktop. These tests used the authenticated local API. The first run was canceled during meshing. Two later runs completed with all ten cameras.

- The app checked the project description, task ID, project ID and pending status for a canceled task and a completed task. Each removal returned success, followed by a still-readable task with pending action 2. Only a later HTTP 404 on that task confirmed removal. All ten original hashes still matched after each removal.
- During permanent erase of the disposable capture, a test hook simulated a lost response after the engine accepted removal of the last completed task. The app stopped the erase. The capture was restorable, with all ten hashes intact. A refresh confirmed the engine task was gone. A new deletion and permanent erase then completed. A physical network outage was not tested.
- With a quota of three CPUs, the original mesher used 26 threads on this 24-logical-processor machine. It was still meshing after seven minutes. The revised node limits OpenMP teams and requests passive waiting. Two complete previews then took 120 and 111 seconds including upload. The comparison used a busy machine and one small sample.
- In an isolated test on a synthetic surface of 25,600 oriented points, the original mesher exceeded a 75-second test limit. The thread limit alone, passive waiting alone and both settings together finished in 4.4, 7.4 and 4.2 seconds respectively. Each completed result had 70,000 vertices and 139,714 faces. Interior vertical RMSE against the test surface was 0.00212 m in all three. This checks the mesher on known geometry only.

### Worker memory and recovery

The first [Wards Hill Quarry](https://doi.org/10.5281/zenodo.10059050) trial used 409 near-nadir photos, seven controls and a requested 3 cm map. All five local services exited while the last reported step was texturing. The initial cause is unknown. Before recovery, a separate archive was checked against the 409 original hashes and the exact control file. It included a single reconstruction with 409 cameras, the filtered point cloud and the mesh.

Docker reported 15,944 MiB on this Windows computer. After a new engine start, Docker inspection confirmed a 7,972 MiB worker limit and an 8,484 MiB combined memory and swap limit. The existing task resumed and WebODM returned `Not enough memory`. The worker's Linux memory counters recorded one out-of-memory kill. An isolated run of the texturing step with one thread, global seam leveling off and a 6,800 MiB limit exited with code 137 during texture patch generation.

In a synthetic session at widths of 1,366, 390 and 320 pixels, the browser rejected fractional and zero limits, the service rejected a limit above the reported total and the settings stayed visible after a tab change. Six starts and stops using a simulated Docker interface alternated between 6 GiB and automatic sizing. Disconnected task controls were disabled. The log replay passed again at all three widths.

The frontend built successfully. Windows passed 237 tests with one bundle symlink skip and the three unavailable modules listed under capture recovery. Linux passed 261 with one Windows-only skip. All four mutation suites detected 171 deliberate faults and retained 34 unchanged controls. The tests include pending task actions, a download starting during shutdown, a failed stop and reconnecting to an older worker configuration.

### Reconnect, downloads and shutdown

A review found three gaps. One running service could appear to be a complete engine. An individual output could stream without blocking shutdown. A WebODM task could start during temporary file cleanup and the stop command could still run.

Synthetic tests removed each of the five required services in turn and simulated a service exiting during authentication. A partial existing stack received no start or stop command. The shutdown tests introduced new work, a pending action, an unreadable task page and a service error after an initial idle response. Each prevented shutdown. A failed cleanup alone still allowed a verified idle engine to stop.

An authenticated loopback download paused midstream. A second transfer and an engine stop were refused until the stream completed. Interrupted fixed-length and chunked transfers ended without a second HTTP response in the file. Saved client and private archives remained available offline. The simulated engine and log replay passed again at 1,366, 390 and 320 pixels. Output buttons disabled after shutdown and saved maps remained accessible.

The frontend built successfully. Windows ran 245 tests with one skip and the same three excluded modules. Linux ran 269 with one skip. The four mutation suites detected 176 deliberate faults and retained 35 unchanged controls.

Follow-up tests covered a service exiting after authentication on a new start with persistent volumes. Active, pending and unverified tasks prevented rollback. Only a successful idle check allowed a stop. A restart paused during its upstream request blocked an output transfer. A paused transfer blocked a restart. Afterward the old output was unavailable. Windows ran 247 tests and Linux ran 271, each with the same skip and platform exclusions as above. The four mutation suites detected 177 faults and retained 36 unchanged controls.

The live CPU stack started and reconnected with all five services and the same three-thread, 7,972 MiB worker. During an orthomosaic download, a second HTTP request was refused and the first transfer finished. The 170,880,834-byte orthomosaic and 119,794,745-byte DSM matched their saved SHA-256 values. The camera locations matched the earlier digest. The camera model, ground control file and quality PDF also downloaded. Both the original survey revision and the map catalog revision were unchanged. The app stopped all five services after checking for idle work.

### Processing activity

At Wards Hill, the engine estimate stayed at 3.825 percent across feature detection and matching. The processing log distinguished those steps. The source of the pinned WebODM image was checked for the JSON output format, negative tail limit and full line count.

The same run held at 21.0375 percent across depth estimation and repeated consistency passes. Replaying the log confirmed that the count restarts for each pass. The app displays that count separately from the overall progress estimate.

The CPU image reported `mvs_texturing` after meshing. Both this stage name and `odm_texturing` now display as texturing. The engine review unit tests isolate temporary upload cleanup, so finishing a synthetic task never needs a running Docker service.

In an isolated capture, replaying successive 80-line samples from that log identified feature detection, matching, camera reconstruction and lens correction. The browser replay used synthetic tasks and the real log format. At 1,366, 390 and 320 pixels, a queued task stayed separate from the running task. Opening a multiline log showed plain text only in the selected run. A status refresh kept the snapshot and scroll position. Simulated disconnection, recovery, unavailable log and a delayed reply after switching projects were checked on desktop. No raw log appeared in the capture record.

### Practice site and delivery

The browser pass started at the root page of the offline test service. Its reported checkout and process ID matched the listening process. The updated interface and report are in `3276a8e`.

- Drawing around the east pile and applying a 0.12 m threshold to the synthetic April and March surfaces gave a net loss of 496.74 m³. Leaving the height-error scenario blank worked. Leaving the required threshold blank focused that input.
- All four orange-ringed targets were marked and refined. The April comparison returned 0.049 m horizontal and 0.052 m vertical sample RMSE. The example uses intentionally offset fictional coordinates. These numbers test the calculation and display only.
- The reviewed ZIP held 11 files. The archive passed its integrity check and all 10 listed SHA-256 values matched. The report preview, date comparison and selected Change result opened. Two nearby labels were readable separately in the report, Analyze and the offline HTML viewer. The project geometry stayed unchanged.
- A synthetic 72-waypoint plan was saved locally. DJI export stayed unavailable until a synthetic profile was loaded. The KMZ passed structural validation and reopened with 72 waypoints. The project and CSV counts matched. A second 253-waypoint route exceeded the 99-point setting. The split archive contained three structurally valid KMZs with 99, 99 and 57 waypoints and matching shared endpoints. Neither DJI Fly nor an aircraft was tested.

## Photogrammetry beta, 23 December 2026

These checks cover version 2.1.0-beta.2 before release. The [release page](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.1.0-beta.2) carries the launch record and screenshots from the tagged build on each platform in `native-launch-evidence.zip`.

### Mini 4 Pro positions with and without control

Control reduced the position error on this public sample from meters to a few centimeters. Both runs used the same 36 downward photos of the [Iuvanum theater](https://doi.org/10.5281/zenodo.16902954) (Pepe, Dewedar and Palombo, CC BY 4.0), taken with a DJI Mini 4 Pro on 8 May 2025. Each ran through the app on the CPU with the same quality settings and reconstructed all 36 cameras. The second run used five surveyed boards as control. T8, T13 and T16 were assigned to checks and left out of the engine file before processing.

| Difference from the published survey | Photo GPS only | Five boards as control |
|---|---|---|
| Control boards, RMSE | Not used in the fit. 2.54 m horizontal, 16.63 m height | 0.4 cm horizontal, 0.5 cm height |
| Held-back boards, RMSE | 2.53 m horizontal, 16.65 m height | 1.7 cm horizontal, 2.2 cm height |
| Held-back boards read from the finished map | Not measured | 2.5 cm horizontal, 2.6 cm height |
| Average image detail | 0.32 cm per pixel | 0.31 cm per pixel |

The first two rows locate each board from its marks in 4 to 21 photos and the solved cameras. The third row uses the app's **Checks** tool on the 1 cm orthomosaic and 3 cm surface. A separate calculation from the GeoTIFFs gave the same differences. The largest held-back errors on the map were 3.2 cm horizontal and 3.5 cm in height.

Without control, the map was about 4 percent too large. Distances between boards were 3.8 to 4.4 percent longer than in the controlled run. After a best-fit shift, rotation and scale, 1.6 cm horizontal and 1.4 cm height RMSE remained. The local shape was good. The position and scale were not.

These figures describe one small site and should not be quoted as Mini 4 Pro accuracy.

- The eight boards span about 14 m. The three checks sit among the controls. All coordinates come from one RTK file, so a shared survey error would not appear.
- The photos are much more detailed than a typical site flight. Expect larger errors from greater height.
- The published height reference is unresolved. Part of the 16.6 m offset without control may be a difference between height systems.
- The publisher describes 15 targets. The file contains eight T points. Board identities were matched to the survey by their geometry, including the three checks, before the controlled run. The result is exploratory.
- The app declined to refine T16 and one view of T15. Those centers were marked manually.

### Other public reconstructions

| Sample | Inputs | Result |
|---|---|---|
| [COPR](https://github.com/OpenDroneMap/odm_data_copr) | 41 photos, six controls, four withheld | 38 cameras reconstructed. Two withheld targets were identifiable, with 2.57 m horizontal RMSE. Published heights are all zero, so height was not assessed. |
| [Helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht), embedded positions | 176 Autel RTK photos, no control | All cameras reconstructed. Five targets gave 0.79 m horizontal RMSE at 1.5 cm per pixel. |
| Helenenschacht, experimental Autel weights | Same photos, reported uncertainties supplied | Five targets gave 18.2 cm horizontal RMSE, 28.4 cm worst. This full run used the exported camera file with the engine directly. A 33-photo run confirmed the path through the app. |

The Helenenschacht targets were withheld from the engine but examined after each run, so the later comparison is exploratory. Their published longitude and latitude differ from the published grid by up to 3.6 cm. The height reference is unknown. An earlier local copy held 11 truncated JPEGs with readable GPS tags. The app's full photo check now finds exactly those files and passes the 176 complete originals.

### Software checks

- The Linux suite passes in all 27 test modules, 190 tests. On Windows, 24 modules pass. The other three cover Linux controller transfer and cannot load there.
- 118 deliberate faults were caught by failed assertions. 26 unchanged controls survived.
- A browser run on synthetic data covered low disk space, an interrupted and resumed import, an unconfirmed upload, restoring a lost original, dropped folders, moving a capture both ways, a removed engine copy and a disconnected folder. Layouts were inspected from 320 to 1,512 pixels wide.
- Saving a capture record while another thread read it failed 118 of 119 times on Windows. With a shared lock, 197 of 197 saves succeeded with no read errors.
- Removing the engine copies of six test runs freed space inside Docker. The capture records and saved maps remained.
- WebODM keeps a temporary copy of each uploaded photo for a day. The app now clears settled copies when a run finishes, a run is removed, or the engine starts or stops. It cleared 487 real leftovers totaling 9.9 GB and left the finished run intact.
- The Windows bundle opened from a folder with spaces in its name. It completed the practice measurement, the field guide and the two-date client export, then closed its port. All six recorded views were inspected.

### Untested in this beta

- No aircraft was flown and no controller was connected. The timing, blur and coverage tools remain estimates until compared with a real flight.
- The phone logger has run with simulated locations only.
- The move between drives was tested with a simulated second drive. The browser test moved captures between folders on one disk.
- The release build opens the bundled app on each platform. It does not run the installers on clean computers or reconstruct photos on macOS. The native folder picker was not clicked.
- No Trimble or other receiver has been connected. Import was tested with files.
- Very large sites, thermal, multispectral and video reconstruction have not been validated.

## Software checks, 2.0

- TypeScript strict compilation and production bundle built locally.
- Forty-one Python tests exercise geometry, archive import/export, the local API, staged MTP replacement and native drop-copy behavior. All fixtures are synthetic and no regression test touches physical USB hardware.
- Planner/API mutation probes include an unchanged comment control that survives, plus failed variants for exclusion routing, crosshatch, orbit radius, edited exclusion crossings, split continuity, altitude ceiling, end-action consistency, unknown imported actions, XML declarations, GeoJSON exclusions, terrain math, missing terrain, API token, host validation, persistent draft and disabled controller access.
- The original transfer mutation probes retain checks for validation, aircraft identity, remembered slot/storage, transfer locking, durable backup, concurrent device edits, corrupt readback, restoration, unresolved recovery and backup checksums.
- npm production dependency audit reported no known vulnerabilities at the time of checking.

## Observed interfaces

- Inspected WaypointMap's test editor through the user's open browser tab. Drew a temporary research rectangle, opened advanced controls, generated a route and inspected the export workflow. Reset the temporary research geometry afterward.
- Entered ODP through its root page in Chrome. Drew a synthetic survey rectangle and takeoff point, generated 98 waypoints, changed the first waypoint's height, saved the mission and saw it in the library. Loaded a synthetic aircraft profile through the file chooser while retaining the drawn route.
- The restarted Chrome test page was subsequently blocked by the automation inspector. No browser security setting was changed to bypass it. Native Qt desktop inspection continued.
- The native ODP window rendered correctly. Its real file chooser imported the synthetic survey project with USGS terrain, and the map showed its 98 points and relative flight/ground profile.
- Live USGS 3DEP batch sampling returned all 98 route elevations and the takeoff elevation in approximately 4.5 seconds for the synthetic survey. The service reported NAVD88 and 1 m source resolution. This proves query and mapping behavior at that location, not universal coverage or survey accuracy.

The installed desktop and export checks are recorded below.

## Boundaries of this evidence

The transport was previously exercised against a connected DJI controller, including backup restoration, replacement and independent byte readback. That work preceded this planner extension. No synthetic/generated QA flight has been installed on a physical controller, and no aircraft has been flown during planner development.

Unit tests do not establish DJI Fly firmware acceptance, camera timing in flight, battery performance, airspace authorization, obstacle clearance or terrain survey accuracy. Unknown imported actions remain explicit blockers for rewritten export. The original input remains available for unchanged transfer.

Test screenshots, real flight data, device identifiers and backup receipts are intentionally excluded from the public source history. Public screenshots contain explicitly labeled synthetic planning examples or identified public sample reconstruction outputs.

## Native export and lifecycle checks

The native **Export DJI KMZ** button opened a save dialog and wrote a 98-waypoint synthetic mission. Independent archive parsing confirmed 98 executable points, the intended `goHome` end action, and no structural review errors. The flight/ground profile retained real USGS sample provenance in the ODP project; the KMZ carries the resulting takeoff-relative heights.

Closing the first native test window through its normal close action ended its process and released its port. The browser development service is separate and is stopped explicitly after testing.

## Narrow layout and installation

The native window was inspected at approximately 390 CSS pixels wide, both with the map visible and with the planning panel open. This caught and fixed header overlap and map controls appearing above the sidebar. The final narrow screenshots show reachable planning controls and a separate map view.

The installer was exercised in the clean OpenDronePlanner checkout. It created its own virtual environment, built the frontend and installed both desktop shortcuts. The original local development history is preserved separately; public history starts from the audited source export.

Saved-project identity is covered by a regression and mutation probe, preventing a reopened draft from losing the saved-library identity.

The installed desktop icon was launched and its listening process was matched to the clean OpenDronePlanner checkout through `/api/status` and the process working directory. Closing that window released its exact port; reopening the icon restored the saved draft. No ODP or Waypoint Transfer entry was found in the user's login autostart configuration. Small imported routes now fit at higher display zoom, with basemap tiles enlarged only beyond their native resolution.

## Processing upgrade, 2026-09-06

The native Qt app imported the public Brighton Beach dataset through its real folder chooser: 18 original JPEGs, 61.9 MB, with GPS metadata read from every photo. Source: https://github.com/pierotofy/drone_dataset_brighton_beach . This is an external public software-test dataset, not a user flight. Three unrelated license/metadata text files entered the test capture during an earlier incorrect folder selection; they were retained as sidecars and not submitted to reconstruction. The intake error exposed a stale UI file list, which was fixed along with duplicate-name preflight handling.

The first complete CPU run processed all 18 images and returned orthophoto.tif, dsm.tif, dtm.tif, georeferenced_model.laz, textured_model.zip, textured_model.glb, cameras.json, shots.geojson, report.pdf and all.zip. Its engine quality report states 18/18 reconstructed images, 1,472,297 dense points and 1.59 cm average GSD. These are engine-reported metrics, not an independent accuracy assessment. The run was unintentionally capped at one CPU thread by a NodeODX startup argument; the argument was corrected and a regression/mutation probe added. Do not use this run as a fair CPU/GPU speed comparison.

The completed orthomosaic was opened through the embedded WebODM dashboard's View Map control and appeared over the basemap. The separate bundled Linux application opened its real planning interface, and closing it released port 38987. The source window also displayed the generated point cloud in WebODM. Closing it normally stopped all five ODP containers and released both its app and WebODM ports, while retaining the capture and results.

CUDA device access was tested inside the official GPU image using Docker CDI. It reported the RTX 4070 Ti SUPER, driver 595.84 and 16,376 MiB. The same 18-photo capture then completed using the GPU image and eight CPU threads. Engine logs identify NVIDIA detection, SM 8.9 and CUDA-enabled OpenMVS depth estimation. WebODM recorded 237,537 ms, 18 processed images, 1,168,831 dense points and 1.5933 cm GSD. The output set includes the orthomosaic, DSM, DTM, point cloud, textured model, camera records and quality PDF. This is an actual reconstruction, not only a device probe. Different point counts are engine results, not an accuracy ranking. This computer uses a user-local NVIDIA toolkit and refreshes its CDI specification only when CUDA is requested; no ODP boot/login startup is added.

All four initial installer builds succeeded, then explicit launch checks exposed missing Linux runtime libraries, colliding macOS geospatial libraries and macOS bundle resource symlinks. The corrected build at commit 2edcac9 passed real bundled-app launch checks on all four native CI platforms in run 34074302500. Each root interface opened Process and closed its port on exit. Final tagged assets are rebuilt from the release source. Build success alone is not listed as a working installer.


The complete Python suite has 55 tests. Deliberate processing mutations caught path and Windows filename rejection, input checksums, chunk offsets, duplicates, disk headroom, report escaping, truncated output downloads, output allowlists, CPU thread limits, CPU/GPU separation, loopback binding, failed GPU probes, unsupported options, failed-start cleanup, jobs on later API pages, and scoped/expiring download tickets. No-op controls survived. The first offset fixture and portable-filename fixture were too weak; mutation testing exposed them and the fixtures were corrected. Planner and controller mutation checks also passed with surviving no-op controls.

These tests mock Docker at the boundary. They cannot prove reconstruction quality, USB behavior on other operating systems, all NVIDIA generations, or video/multispectral/thermal/GCP processing. Those upstream workflows are accessible but have not been validated here with representative real data. Linux CPU and CUDA photo reconstructions provide the narrower live evidence described above.


The final native Results journey exposed a five-second scroll reset during polling. Results now preserves scroll, selected output checkboxes and the open log. Before/after native screenshots across multiple polls show the selected point-cloud output and scroll position retained while the new CPU run advances. Attempting normal close during that run displayed the active-processing guard and left the engine running.

The Results delivery button opened the native save dialog and wrote a 58,952,623-byte ZIP of real CUDA-run outputs. It contains orthophoto.tif, georeferenced_model.laz, dtm.tif, dsm.tif, report.pdf, ODP report, capture manifest and output checksums. ZIP CRCs and all five SHA-256 checks matched independent reads. Rasterio opened the three rasters with EPSG:32615; orthomosaic 4180×3378 with four bands, DSM/DTM 2507×2026. The capture has no linked private flight. Report findings and limitations saved through the UI. At 390 CSS pixels, the processing library, engine controls, report form and tabs remain readable and reachable.

The 390px report journey reached both delivery buttons. The printable-report button saved HTML through the native file dialog; Qt/Chromium rendered it and printed a five-page PDF. All pages were inspected, including findings, limitations, recorded photo positions, per-run metrics/options, and the complete original-media checksum table. This is a printable processing record; it is not an independently certified survey report.

A final CPU run with the corrected eight-thread limit also completed all 18 photos and the full output set. WebODM recorded 429,087 ms and 1,410,427 dense points. This run proves the corrected CPU configuration works; these few sequential runs are not a controlled performance or accuracy benchmark. The tagged-source Checks workflow passed.

The full WebODM tab reopened all three completed runs after engine restart. The latest CPU orthomosaic and textured 3D model rendered in its native viewers. Engine option search found orthophoto-resolution and Add populated the editable options. The final app console contained the Qt rendering-backend fallback notice and upstream viewer initialization messages; no application JavaScript errors were observed in this journey.


## Final release acceptance

Release v2.0.0 uses application source 6ad68b4. Installer workflow [34075631306](https://github.com/nfredmond/OpenDronePlanner/actions/runs/34075631306) completed successfully on Linux x64, Windows x64, macOS ARM64 and macOS Intel. All four actual bundled launch reports say plan=true and process=true; their screenshots were inspected. The checks verify that app ports close. The release contains native launch evidence, four platform installers and SHA-256 checksums. Each checksum matched GitHub's uploaded-asset digest. Tagged-source CI Checks also passed.

The installed Plasma desktop icon was clicked directly. It launched version 2.0.0 from the intended checkout with ordinary controller access enabled, restored the existing mission, and retained all three completed sample runs. The processing engine remained stopped until requested. There were zero ODP entries in user autostart or persistent user-systemd configuration. The previous full engine close stopped all five owned services and released app port 45633 and WebODM port 42425. These runtime port numbers are evidence only; future launches choose free ports.

Installer launch evidence is narrower than clean-computer end-to-end reconstruction on every platform. The free unsigned Windows/macOS installers can show operating-system approval prompts. Docker setup is separate. No Windows/macOS automatic controller transfer or universal aircraft/firmware compatibility is claimed.
