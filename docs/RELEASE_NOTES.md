# OpenDronePlanner 2.1.0-beta.4

## New in beta.4

**Export → Find saved flight over USB** helps you choose a dedicated DJI Fly flight once. The planner can read its aircraft profile and find the same file on later visits. Compare the first point and waypoint count with DJI Fly. A north-up sketch shows the saved route when the point order is clear. Confirm the storage and file you want to remember. Checking and remembering leave the controller unchanged.

For each send, review the destination and confirm the replacement. The planner saves a private backup, verifies the staged KMZ and reads the result back. If DJI Fly changed the remembered file, the planner stops. See [controller setup and recovery](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/DISTRIBUTION.md#controller-compatibility).

Windows USB support is experimental. An empty scan reports whether Windows could find the device, storage, waypoint folder or matching KMZ. Confirmation dialogs show the full filename. The separate Linux **Waypoint Transfer** shortcut also requires a remembered flight and confirmation.

**Fit route** leaves room for the map controls and the coverage legend. Resize the window or switch coverage on to keep the whole route in view. If you pan or zoom to inspect a detail, the planner keeps your chosen view until you use **Fit route** again.

Tests used simulated storage. Check the actual route, heights, actions and aircraft settings in DJI Fly before takeoff. A successful copy cannot confirm aircraft acceptance.

## Mapping and analysis

This beta adds the work between a reconstruction and a client delivery. You can check a map against surveyed points, measure it, compare dates and hand over a report that opens offline. The app is free, runs on your computer and needs no account.

**Try it without a drone.** Open **Plan → Flight rehearsal** and see what happens when you miss two passes. Then open **Analyze → Open practice site** to measure the synthetic stockpile yard and compare two dates. Docker is only needed for reconstruction.

## New in beta.3

- **Flight rehearsal.** Change camera resolution, overlap, height and the number of missed passes. Compare the complete grid with the simulated flight. Add a second grid to see how the weak areas change.
- **Area coverage.** Choose **Check survey area** on a route. After capture, compare the plan with recorded camera positions or draw a temporary outline. Open the original images around a weak spot and save private inspection points. Repeated positions count once. Small camera tilts reduce the modeled area.
- **Phone scouting.** Try two simulated visits in **Plan → Check phone GPS scatter**. Move the slider to see why a longer average can still miss the mark. The planner checks target IDs and recording times in the logger's CSV files.
- **Field studies.** A separate example library can open the original photos, maps and control reviews for a saved run. It keeps study measurements separate from ordinary projects. The sample files are separate from the installers.
- **Map alignment.** In **Analyze → Compare**, choose two orthomosaics and select **Check alignment**. Inspect the same fixed features on both images, review their offsets and see whether lengths differ. Reopen the private record from either map. The app leaves both grids unchanged.
- **Capture recovery.** Delete moves a capture out of the library. Restore brings it back. Erase is permanent. Check the folder, dates and ID before confirming. An interrupted erase stays visible for retry. The app checks for active and shared engine tasks before removing copies.
- **Photo spacing.** Compare planned photo locations with nearby recorded positions and check estimated views of each target. A warning explains whole-second camera times. With a supported Phantom 4 RTK log, compare the recorded exposure intervals for the same photos.
- **Moving captures.** The app checks the new copy before removing the old one. It preserves files from earlier interrupted moves and warns if cleanup could not finish.
- **Processing.** The mesh step now respects the selected CPU budget. Set a worker memory limit or use automatic sizing based on Docker's memory. Reconnecting keeps the running engine's settings. Finish active work and restart the engine to apply a change.
- **Results.** Check the most recent processing step and log count when the progress bar appears to pause. Open or hide a private log snapshot for each run.
- **Control fit.** For runs using a survey register, compare the engine's reported marks with the submission. Choose **Inspect photos** to see the submitted mark and the model's projection on the verified original. A saved review works offline. Missing or conflicting records suppress the averages. Test the finished map separately in **Analyze → Checks**.
- **Survey checks.** Compare conflicting coordinate and height references side by side. Import stops if copied reference details use a different EPSG code from the GeoTIFF.
- **Find targets.** Look for checkerboards or bright rings in original photos and orthomosaics. Verify the ID, mark the center and review the optional refinement. Restore your manual pick at any time before locking a check. The 1:1 view now works on small images too.
- **Measurements.** Volume results show the main quantity first. A height-error scenario is optional. Change explains how to try a threshold on the practice site. The Checks tool points out missing observations.
- **Reports and maps.** Nearby observation numbers can move apart without moving their outlines. Delivery includes only the reviewed selection.
- **Planning and export.** The map suggests the next step after drawing a boundary. Export explains when the route exceeds the waypoint limit or battery estimate. Project and route files remain available without a DJI profile.

## New in 2.1

- **Analyze.** Open a projected GeoTIFF to measure distance, area, profiles, stockpile volume and change between dates. View terrain in 3D. Compare maps with a slider or lay a drawing over the site.
- **Ground control.** Import receiver files, print numbered targets and mark them in the original photos. Reserve some points to check the finished map. Guided control is experimental.
- **Flight planning for mapping.** Use Mini 4 Pro or survey camera presets to estimate pixel size, photo spacing, blur and coverage. Plan a return flight over a saved map.
- **Phone scouting.** Log phone positions, compare visits and see how far the average misses a known point. The app never treats these positions as survey control.
- **Photo review.** Find damaged, duplicate or poorly placed photos before a long run. Exclude a photo without deleting it.
- **Client delivery.** Build a reviewed ZIP with a report, an optional offline map, measurements and GIS files. US units are available.
- **Storage.** Save captures on another drive, move them later, restore a lost original by checksum and remove finished runs from Docker. Temporary upload copies are cleared automatically.
- **Field guide.** Open illustrated lessons inside the app or print them.

## Accuracy

On one small public Mini 4 Pro site, three targets held out of the adjustment had a horizontal RMSE of 2.53 m on the photo GPS map and 2.43 cm on a map with five surveyed controls. The target identities were inferred from their layout and the height reference remains unresolved. Treat this as an exploratory comparison. Keep independent checks on every job that needs coordinates. See the [verification record](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/VERIFICATION.md#two-mini-4-pro-maps-30-december-2026).

## Installation

Windows users run `OpenDronePlanner-Windows-x64-Setup.exe`. Mac users open the DMG for Apple Silicon or Intel and drag the app to Applications. On Ubuntu 24.04 or later, open `OpenDronePlanner-Linux-x64.deb`. The app does not start at login.

These builds are unsigned, so Windows SmartScreen or macOS Gatekeeper may ask for approval. Reconstruction needs Docker with Linux containers. The first start downloads several GB. A CPU is enough. NVIDIA CUDA is optional and speeds up supported stages. Allow plenty of free space on the drive that holds Docker's data.

## Limits

- Back up your captures before trying the beta.
- Direct controller transfer requires compatible Windows USB storage or Linux with KDE. macOS users can export a KMZ.
- Planned coverage and flight timing are estimates. No aircraft was flown to test this beta.
- The app imports receiver files. It does not connect to a receiver, process raw GNSS data or certify a survey.

See [installation](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/DISTRIBUTION.md) and [processing](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/PROCESSING.md). `SHA256SUMS.txt` identifies the installer files. `native-launch-evidence.zip` holds the launch records and screenshots for each platform.
