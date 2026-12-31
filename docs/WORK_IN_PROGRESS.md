# OpenDronePlanner 2.1 beta handoff

[Version 2.1.0-beta.3](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.1.0-beta.3) is the current public prerelease. The stable release remains [2.0.0](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.0.0). The [browser planner](https://opendroneplanner.vercel.app/) is live. See [website operation](WEBSITE.md) for what runs on each device.

## Current evidence

The [verification record](VERIFICATION.md) holds the test counts, public reconstructions and untested items. The beta.3 release page carries the launch evidence for all four platforms.

## Beta.4 candidate

The [31 December build](VERIFICATION.md#desktop-beta4-candidate-31-december-2026-utc) passed review on Windows x64, Linux x64 and both Mac architectures. Windows also passed an in-place upgrade from beta.3. The candidate adds experimental Windows USB transfer, a [remembered DJI Fly flight](../README.md#remember-one-dji-fly-flight) and a separate preview of the saved route. The desktop app asks for confirmation before replacing a flight.

The [transfer tests](VERIFICATION.md#saved-dji-fly-flight-31-december-2026-utc) used simulated storage. The next check on a physical DJI RC 2 is [read-only discovery and reconnection](DISTRIBUTION.md#windows-connection-checks) with the aircraft off. Stop after the same flight reappears. Write access, recovery on hardware, DJI Fly acceptance and Mini 4 Pro execution remain unverified.

## Beta.3 checks

Beta.3 adds [missing-pass rehearsal and area review](VERIFICATION.md#survey-area-review-30-december-2026). Compare planned positions with a boundary and inspect weak locations against the original photos. The independent computation checks the software using assumed heights. It cannot establish the coverage of a real flight.

On 30 December 2026, the [two-map Iuvanum comparison](VERIFICATION.md#two-mini-4-pro-maps-30-december-2026) distinguished eight large boards visible on both maps from the eight smaller targets in the survey. Use **Compare → Check alignment** for a private comparison of map features. Keep ground checks separate.

On 29 December 2026, the Windows browser pass covered capture recovery, a two-date Change measurement, four practice targets, a reviewed client ZIP and synthetic route exports. The [verification record](VERIFICATION.md) separates these checks from installer and flight evidence. The Windows beta was reported to download and open successfully.

The pinned CPU engine confirmed removal of canceled and completed tasks on a disposable public sample. A simulated lost confirmation after a real removal left the local originals restorable. The same trial exposed a mesh slowdown on low CPU budgets. See [live removal and CPU limits](VERIFICATION.md#live-removal-and-cpu-limits).

Two Windows volumes passed synthetic moves and recovery. Three public Phantom 4 RTK sequences exposed whole-second photo clock rounding. See the [timing comparison](VERIFICATION.md#phantom-4-rtk-exposure-timing) and [Mini 4 Pro model check](VERIFICATION.md#mini-4-pro-planning-assumptions).

The [Wards Hill Quarry trial](VERIFICATION.md#wards-hill-quarry) completed with 409 photos after the requested map pixel size changed from 3 to 5 cm. The source build now compares submitted control marks with engine output and separates the fit from finished map checks. The private comparison used all 48 withheld targets. The horizontal operation's 1 m nominal accuracy and unchanged heights limit interpretation.

## Before a stable 2.1

1. The [native Windows folder picker passed](VERIFICATION.md#native-windows-checks). Confirm the library reconnects after physically removing and returning an idle removable drive.
2. Fly a small Mini 4 Pro site. Compare the planned interval, spacing and coverage with the saved photos.
3. Collect beta reports from each platform, including a reconstruction on macOS.
4. Tag the release. Inspect all four launch records and screenshots, then compare checksums before publishing the draft.

## Known gaps

- Guided control remains experimental. The Iuvanum and Wards Hill trials both used held-back targets. A separate, documented survey with compatible horizontal and height references is still needed for a defensible accuracy test.
- Receiver import has been tested with files only. Verify the export layout of the actual receiver when one is available.
- Docker on Windows does not return freed space to the drive by itself. Large sites need a roomy Docker drive.

## Findings to keep

- Listing deleted captures must never change files. A storage marker and a unique entry identify the selected copy. Keep partial erases visible and require explicit retry.
- WebODM can accept a removal before the task disappears. A missing action endpoint alone cannot confirm removal.
- Apple Silicon rounds the last digits of a projection differently. Compare computed distances in tests with a small tolerance instead of an exact zero.
- Windows refuses to replace a file while another thread has it open. Record reads and saves share a lock for this reason. Use `read_json` and `save_json` for capture records.
- Truncated JPEGs can keep readable GPS tags and matching import checksums. Only a full decode finds them.
- Pixel size says nothing about position. One public RTK sample had 1.5 cm pixels and a 0.79 m horizontal RMSE.
- Submission tests must not depend on the computer's free disk space.

Published 2.0 evidence remains in the verification record. Private data stays in the app data directory, added capture folders and Docker volumes named `odp-processing_*`.
