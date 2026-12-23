# OpenDronePlanner 2.1 beta

This beta adds the work between a reconstruction and a client delivery. You can check a map against surveyed points, measure it, compare dates and hand over a report that opens offline. The app is free, runs on your computer and needs no account.

**Try it without a drone.** Open **Analyze** and choose **Open practice site** for a synthetic stockpile yard with two dates. Docker is only needed for reconstruction.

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

On one small public Mini 4 Pro sample, a map made from photo GPS alone was 2.5 m out horizontally and about 4 percent too large. With five surveyed boards as control, three held-back boards differed by 2.5 cm horizontally and 2.6 cm in height. This is an exploratory result on a site photographed in fine detail. Your results depend on the flight, the control and the site. Keep independent checks on every job that needs coordinates. See the [verification record](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/VERIFICATION.md).

## Installation

Windows users run `OpenDronePlanner-Windows-x64-Setup.exe`. Mac users open the DMG for Apple Silicon or Intel and drag the app to Applications. On Ubuntu 24.04 or later, open `OpenDronePlanner-Linux-x64.deb`. The app does not start at login.

These builds are unsigned, so Windows SmartScreen or macOS Gatekeeper may ask for approval. Reconstruction needs Docker with Linux containers. The first start downloads several GB. A CPU is enough. NVIDIA CUDA is optional and speeds up supported stages. Allow plenty of free space on the drive that holds Docker's data.

## Limits

- Back up your captures before trying the beta.
- Automatic controller transfer works on Linux with KDE. Windows and Mac users export KMZ.
- Planned coverage and flight timing are estimates. No aircraft was flown to test this beta.
- The app imports receiver files. It does not connect to a receiver, process raw GNSS data or certify a survey.

See [installation](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/DISTRIBUTION.md) and [processing](https://github.com/nfredmond/OpenDronePlanner/blob/main/docs/PROCESSING.md). `SHA256SUMS.txt` identifies the installer files. `native-launch-evidence.zip` holds the launch records and screenshots for each platform.
