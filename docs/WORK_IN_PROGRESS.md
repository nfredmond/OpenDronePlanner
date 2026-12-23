# OpenDronePlanner 2.1 beta handoff

Version 2.1.0-beta.1 is ready for owner review as a local candidate. It is committed on `main` and has not been pushed, tagged or published. The public release is still [2.0.0](https://github.com/nfredmond/OpenDronePlanner/releases/tag/v2.0.0).

## Current evidence

The [verification record](VERIFICATION.md) holds the test counts, public reconstructions and untested items. The Windows bundle passed its launch test. No beta installer has been built on any platform.

## Before a public beta

1. Try the Windows bundle by hand, including the native folder picker and a capture on a second drive.
2. Fly a small Mini 4 Pro site. Compare the planned interval, spacing and coverage with the saved photos.
3. Push the commits and run Checks. Start the installer workflow from a beta tag, which builds four platforms and creates a draft.
4. Inspect all four launch records and screenshots, then compare checksums before publishing.

## Known gaps

- Guided control has one successful controlled run with held-back checks. Repeat it with separately surveyed checks on a larger site before calling it more than experimental.
- A capture can be moved but not deleted inside the app.
- Receiver import has been tested with files only. Verify the export layout of the actual receiver when one is available.
- Docker on Windows does not return freed space to the drive by itself. Large sites need a roomy Docker drive.

## Findings to keep

- Windows refuses to replace a file while another thread has it open. Record reads and saves share a lock for this reason. Use `read_json` and `save_json` for capture records.
- Truncated JPEGs can keep readable GPS tags and matching import checksums. Only a full decode finds them.
- Pixel size says nothing about position. One public RTK sample had 1.5 cm pixels and a 0.79 m horizontal RMSE.
- Submission tests must not depend on the computer's free disk space.

Published 2.0 evidence remains in the verification record. Private data stays in the app data directory, added capture folders and Docker volumes named `odp-processing_*`.
