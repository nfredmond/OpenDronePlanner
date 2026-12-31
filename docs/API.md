# Local API and command-line tools

Run these commands from the checkout to work with mission files without starting the desktop.

```bash
.venv/bin/python cli.py import input.kmz -o mission.json
.venv/bin/python cli.py review mission.json
.venv/bin/python cli.py generate mission.json -o generated.json
.venv/bin/python cli.py export generated.json -o flight.kmz
.venv/bin/python cli.py split generated.json -o flights.zip
```

These commands never access USB. `generate` uses the project's shapes and settings. `export` uses its executable points and blocks red review errors.

## Project format

`version: 1`, `name`, `mode` (`survey`, `corridor`, `orbit`, `manual`), `settings`, `shapes`, `points`, `home`, `profile`, `heightMode`. Coordinates are `[longitude, latitude]`, WGS84 degrees. Distances, speeds and elevations are meters and meters/second internally, regardless of display units.

Shapes use `kind: area | exclusion | corridor | poi` and `coords`. Waypoints use `lon`, `lat`, `alt` relative to takeoff, `speed`, `gimbal`, `heading` or null for follow-route, `action: none | takePhoto | startRecord | stopRecord`, `hover`, `ground` or null, and optional `gimbalEnd`. `profile` comes from a known-good DJI mission; do not guess a consumer aircraft identifier. Local library IDs belong to the current computer. Importing a portable mission removes its old library ID. `sourceOriginal`, when present, is the base64 original KMZ and may contain private flight data.

## HTTP service

The desktop binds only `127.0.0.1` on a dynamically assigned port. For development, use a separate data folder and a fixed port.

```bash
ODP_DATA_DIR=/tmp/odp-dev .venv/bin/python server.py --port 8765 --offline
```

GET `/session.js` from the same origin supplies a token for this service session. API requests require `X-ODP-Token`, the correct Host header and matching Origin when supplied. Cross-origin browser resource requests are rejected. Do not publish the token or expose the service beyond loopback.

| Endpoint | Method | Body/result |
|---|---|---|
| `/api/status` | GET | App version, root, PID, defaults, camera presets, maps mode and controller offline flag |
| `/api/library` | GET | Local missions and presets |
| `/api/profile` | GET | Last imported aircraft profile |
| `/api/draft` | GET/POST | Read current draft; write `{mission}` |
| `/api/import` | POST | `{name, data}` base64 KMZ/KML/JSON; returns project |
| `/api/generate` | POST | `{mission}`; returns generated project |
| `/api/review` | POST | `{mission}`; returns errors, warnings and estimates |
| `/api/save` | POST | `{kind: missions or presets, id?, value}`; returns ID |
| `/api/archive` | POST | `{kind, id}`; retains an `.archived` file locally |
| `/api/terrain-file` | POST | `{data}` base64 GeoTIFF; returns content ID |
| `/api/terrain` | POST | `{mission, source: usgs or terrain ID}`; returns job |
| `/api/search` | POST | `{query}`; Nominatim search job |
| `/api/export` | POST | `{mission, format: kmz or split}`; base64 data |
| `/api/job/{id}` | GET | `{done, result?}`; failed jobs return an error |
| `/api/controller` | POST | Read-only job. Send `{}` to scan or `{slot}` to inspect a result from the current scan |
| `/api/remember-slot` | POST | `{review}` checks the selected file again and saves the choice on this computer |
| `/api/controller-profile` | POST | `{review}` reads the paired file, saves its aircraft profile locally and returns that profile |
| `/api/transfer` | POST | `{review, mission, original: boolean}` backs up and replaces the paired flight after confirmation |
| `/api/restore` | POST | `{backup}` restores the specific previous flight displayed for review |
| `/api/reset-slot` | POST | Archives the remembered slot choice |

`--offline` blocks every controller operation. Terrain and controller work run in background workers and expose pollable jobs. No shell command or arbitrary-path execution endpoint exists.

Confirm the root and PID from `/api/status` against the process listening on the selected port. POST requests need a single Content-Length. Send JSON objects up to 40 MiB unless a route specifies a binary body. A background operation returns `{job}`. Poll `/api/job/{id}` until `done`, then use `result`. Treat HTTP errors and their `error` field as failures. A completed upload job can still have an active reconstruction upstream.

### Controller jobs in beta.4

The status field `controller` reports `windows`, `kde`, `unsupported`, `missing` or `offline`. This describes the local software. Discovery runs only on request. All controller calls except reset return a job. A pending operation reserves USB access until it finishes.

1. Scan and read the returned `state`. In `choose`, inspect a flight using the opaque `slots[].id` as `slot`. The `added` hint compares two nonempty scans of the same controller. It never selects a target.
2. In `review`, check the saved flight's first point, waypoint count, route shape and identity with the pilot. On confirmation, submit `detail.review` to the remember endpoint. The app stores the controller, storage, folder and current file digest locally. A successful later scan returns `ready` and a fresh review identifier. A missing or changed flight blocks sending.
3. In `ready`, request the aircraft profile if needed. Obtain explicit approval for the particular replacement. Use the review identifier and the reviewed mission. Setting `original` to true sends the unchanged imported KMZ. A transfer invalidates the review. Scan again to see the new state. A cleanup warning can accompany a verified copy.
4. A `recovery` result blocks new transfers. For a confirmed restore use the exact `backup.id` displayed by the current scan. The backup and controller are checked again. Preserve both copies if recovery fails. Reset forgets only the selected flight and refuses to clear an unfinished transfer.

After an empty Windows scan, optional `emptyReason` reports the last step reached. Values are `no-device`, `no-storage`, `no-folder` and `no-flight`. A hidden folder and an absent one can look identical. Keep the original `state` and treat a failed scan as unknown. Each scan invalidates earlier review IDs. An empty scan leaves the remembered choice intact.

`detail.sketch` is optional. For one executable path of 2 to 1,000 points indexed in order from zero, `eastNorthM` contains east and north offsets in meters from the first waypoint. Each offset uses its WGS84 geodesic distance and azimuth from that point. `lengthM` sums the horizontal distances between consecutive points. The sketch is null for ambiguous paths, coincident points or a waypoint more than 100 km from the first. It is an identification aid. It omits altitude, curves, camera actions and aircraft behavior.

The API accepts no caller-specified USB paths. Device serials and persistent storage IDs stay in the backend. Treat local review results and receipts as private. The first point and sketch can reveal the flight location. A successful readback establishes byte identity only.

### Local preview

The optional Windows preview reports `preview: true` and `offline: true` in `GET /api/status`. It fixes the background to local maps and uses an isolated data folder. The processing status also returns `preview: true`. Controller discovery, transfer, restore and slot reset requests return HTTP 403 before invoking controller operations. Starting, stopping or opening WebODM, submitting a reconstruction and controlling jobs also return HTTP 403. Storage requests to add, browse, choose, move to or forget other folders are unavailable. Normal capture import, phone checks and local map analysis remain available.

### Study libraries

A separate data directory with a valid `study.json` opens in study mode. Setting `ODP_STUDY=1` also requires that file. An absent or invalid required file stops startup. Keep the example library separate from regular projects. The service refuses a study folder containing processing settings, connected drive settings or a Compose definition.

In this mode, `GET /api/status` includes `study.sites`. The service forces offline controller mode and local backgrounds. The root page still obtains its session token in the usual way. The only other available API reads are `GET /api/processing/library` and `GET /api/processing/capture?id=…`. Both use the capture IDs in the manifest. The service ignores added drives.

For a study's photo or control view, use `GET /api/processing/capture?id=…&product=…`. The returned `studyProduct` identifies the selected layer. `studyLayers` lists the available choices. The response contains one completed run and the photo selection derived from its original submission. It checks the submitted names, sizes and digests against the original records and keeps recorded omission reasons. An original outside the input list stays excluded. A product without a matching submission cannot supply this view. For `spacing`, send `studyProduct` and the corresponding `reviewRevision` along with the usual file count. A request for a different layer requires a fresh selection.

POST requests under `/api/processing/` are limited to the following operations.

| Purpose | Operations |
|---|---|
| Inspect originals and submitted marks | `thumbnail`, `inspect-photo`, `spacing`, `find-targets`, `control-views`, `control-photo` |
| Inspect saved products | `maps/read`, `maps/preview`, `maps/verify`, `maps/relief`, `maps/probe`, `maps/difference`, `maps/refine`, `maps/reference-residuals` |
| Work in the local catalog | `maps/measure`, `maps/archive`, `maps/restore`, `maps/alignment`, `maps/references` |

Other API routes return HTTP 403. The study interface can save local observations and download private comparison JSON. It cannot publish a client report, change the photo selection, modify the control register or run a reconstruction.

## Field planning

| Endpoint | POST body and response |
|---|---|
| `/api/map-provider` | `{provider}` with `street`, `satellite`, `topo` or `local`. Setting `ODP_LOCAL_MAPS=1` at launch locks the planner to local mode, including search and terrain. |
| `/api/phone` | `{csv, repeat?, reference?}`. Use a header with `latitude,longitude` in decimal degrees and 2 to 50,000 chronological fixes per CSV string. Optional `reference` holds independently known WGS 84 `latitude` and `longitude`. See [phone visits](#phone-visits). |
| `/api/field-target` | `{marks, widthCm, paper, outline?, print?}`. Supply 1 to 100 unique IDs, a 10 to 400 cm pattern and `letter`, `a4` or `shop`. Returns a sheet layout, or application/pdf when `print` is true. |
| `/api/coverage/practice` | `{camera?, height?, front?, side?, missed?, crosshatch?, minimum?, image?}`. A synthetic yard in local meters. Camera keys are `mini12` (default), `mini48` and `m4e`. The defaults are 32 m, 78% front, 68% side, two missed passes and a single grid. |
| `/api/coverage` | `{mission, minimum?}`. Check the mission's current area and corridor union, minus exclusions, using explicit downward photo positions. Returns a read-only [coverage grid](#coverage-grids). |

### Coverage grids

The default `minimum` is three distinct positions per sample. Choose an integer from 1 to 20. The threshold is for inspection. It does not establish successful matching, visibility or accuracy.

- `model` is `practice`, `plan` or `photos`. `grid` reports `columns`, `rows`, `left`, `top`, `cellM`, `areaM2`, `samples` and boundary rings in local meters. A sample at zero-based `row, column` has east coordinate `left + (column + 0.5) * cellM` and north coordinate `top - (row + 0.5) * cellM`. Geographic sites use the planner's WGS 84 azimuthal equidistant projection about the first drawing coordinate. The longest edge has 320 cells. Very small or unresolved features can require a smaller review area.
- `current` and optional `baseline` each have `counts`, base64 little-endian unsigned 16-bit samples in north-to-south row order, west to east. `65535` means outside. `empty` and `below` count samples inside the boundary with zero and fewer than the minimum, respectively. `peak` is the maximum. `lost` and `gained` count threshold crossings between the baseline and current layer on that same grid.
- `views` contains `[east, north, radius, label]` with a one-based waypoint or synthetic frame number, or a photo filename. The model keeps the widest central circle for centers within `mergeM` (0.01 m). `repeated` counts merged shots. `omitted` counts ineligible planned photo actions. A plan requires relative heights, downward gimbals and known local ground when using terrain. Timed triggers have no listed locations. The ordinary plan review counts distinct centers for `targetViews` and reports the original eligible shot count in `nadirPhotos`.
- `regions` counts edge-connected groups below the minimum. `spots` holds up to 40, largest first. Each includes `samples`, `empty`, `views` at one of the weakest samples, `row` and `column`. Only geographic models include an approximate `location` in longitude, latitude. These positions are private inspection aids. Keep them out of control, navigation and flight files.
- For practice, use heights from 15 to 100 m, front overlap from 50 to 90 percent, side overlap from 45 to 90 percent and `missed` of 0, 1 or 2. `crosshatch` adds perpendicular passes. Missed passes affect the first direction only. `baseline` uses all passes. `practice` includes the extent, pass endpoints, assumed frame size, GSD in cm/px, shortest step in meters, camera interval in seconds and corresponding speed in m/s. Set `image: true` for a base64 JPEG illustration. The example has no geographic origin.

### Phone visits

Each file represents a stationary occupation of one mark. Include the logger's `target` and `time_utc` columns when available. Each named column needs a value in every row. Target IDs are case-sensitive and preserve leading zeros. Times must increase strictly. Supply ISO dates with seconds and a time zone, for example `2026-01-10T10:20:30.125Z` or `2026-01-10T02:20:30.125-08:00`.

When both files have IDs, they must match. With two clocks the return visit must start after the first ends. Identical coordinate sequences require both clocks to establish that the observations are separate. Missing IDs or clocks remain null. Where available, `timing` gives `firstUtc`, `lastUtc`, `elapsedSeconds` and `longestGapSeconds`. The optional `repeat` object includes the second visit's ID, timing and `gapSeconds` between visits.

Offsets and radii are in meters. Each `running` entry represents the mean of the first `count` readings with equal weight per reading. It includes `elapsedSeconds` when known, `fromFirstM` from the first fix, `shift` from the final mean and, only with a reference, `distance` from that point. The series includes the first and last fix and selected intermediate counts. Device accuracy estimates do not weight readings. The service retains no visit file and always reports `role: "scouting"` and `accuracy: null`.

## Captures and jobs

All paths below start with `/api/processing/`. All calls require authentication. POST is the default unless labeled GET. Use `{}` for empty POST bodies. IDs refer to the active data directory. Never log session headers, download URLs, raw capture requests or the WebODM login bridge.

| Route | Request and result |
|---|---|
| GET `library` | A compact capture index with client, operator, plan name, counts, camera dates, map dates and run summaries. An unavailable count identifies unreadable records. A null map count identifies an unreadable map catalog. This display cache is never a source for measurements. |
| GET `capture?id=…` | One private capture record including original metadata, audit findings, exclusions, register summary and runs. |
| GET `captures` | All private capture records for existing integrations. Prefer the index and one selected record for large libraries. |
| `create` | `{name, mission?}` creates a capture, optionally with a frozen mission snapshot. |
| `notes` | `{id, name?, client?, operator?, notes?, findings?, limitations?}` updates the private record. |
| `import-check` | `{id, files: [{name, size}]}` reviews a whole selection without writing. Returns `accepted`, `present` (same name and size already saved), `repairs` (accepted files whose stored original is missing or damaged), `unsupported`, `problems` with reasons, `required` and `free` bytes, and `short`, the additional bytes needed including the 1 GB reserve. Upload only when `problems` is empty and `short` is 0. |
| `storage` | `{op, path?, place?}`. `add` creates or reconnects a capture folder at an absolute `path` and uses it for new captures. `choose` and `forget` take a `place` ID from `status`, or `default` for `choose`. `forget` leaves files in place and is refused during an upload, export or move. `move` takes a capture `id` and a `place`. It returns a job with the new `folder` and `copied`. Between drives, every copied file is read back and compared before the earlier copy is removed. `browse` returns a job and opens a folder window in the desktop app only. `discard` takes a capture `id` and moves it to `.odp-deleted` in the same storage folder. `restore` and `erase` require both `place` and `entry` from the current `deleted` list. Treat these as opaque. A restore followed by another discard creates a new entry. All three changes return jobs with the remaining deleted captures. `deleted` lists them directly and never removes files. Each row includes `id`, `place`, `entry`, `folder`, `deleted` (UTC or null), `legacy`, `erasing`, `name`, optional `created` and nullable `size` (bytes), `files` and `engineRuns`. A null count means unknown. |
| `upload?id=…&name=…&offset=…&total=…` | URL-encode names. Send raw bytes in order, up to 8 MiB per chunk and 64 GiB per file. The first offset is 0. Check `received` after every call. The final response includes `file` and SHA-256. Never reuse a filename within a capture. The exception is a missing or damaged original. The same name and size are then accepted only when the bytes match the recorded SHA-256, and the response includes `repaired`. |
| `scan-photo` | `{id, name, sha256}` checks a single original. Read the stored scan status. Serialize requests. Unsupported formats can remain unverified. |
| `thumbnail` and `inspect-photo` | `{id, name, window?}` returns JPEG pixels for review. For inspection, use integer `[left, top, right, bottom]` edges in the orientation-corrected image. Use `field/photo` for control. |
| `photo-review` | `{id, name, sha256, reviewRevision?, action, reason?}`. Use `exclude` with a reason or `include` to restore. Remove active control marks before exclusion. Preserve the returned selection revision. |
| `spacing` | `{id, files, reviewRevision?, group?, model?, site?, comparePlan?}`. Supply the total file count, including sidecars. Choose a returned camera group key. Optional `model: {agl, diagonal}` uses assumed height above ground in meters and diagonal field of view in degrees for a level-ground preview. Set `comparePlan: true` to compare the selected group's GPS positions with the capture's saved photo waypoints. Add `site` to request a [coverage grid](#coverage-grids). |
| `exposure-log` | `{id, files, reviewRevision?, group?, file}`. Use the same selection as `spacing` and the exact filename of an imported Phantom 4 RTK timestamp log. Read-only and experimental. |
| `find-targets` | `{id, photo, targetPx, window?, pattern?}` or `{id, product, revision, targetPx, window?, pattern?}`. Choose `checkerboard` (default) or `ring` for a bright annulus with a dark center. Estimate the pattern width or outside diameter in native pixels, from 10 to 500. Returns up to 24 `candidates` with a pixel-edge navigation center and JPEG thumbnail. `clearerCount` counts the cleaner patterns at the start. `limited` indicates the final list was truncated. Search uses no point coordinates, assigns no identities and saves no marks. |
| GET `status` | Ready state, CPU/CUDA mode, threads, `memory`, presets, `storage` folders with their state and free bytes, and `engineSpace` for the drive that holds Docker's data. A null `engineSpace` means unknown. |
| `start` and `stop` | `{mode, threads, workerMemoryGiB?}` with `cpu` or `cuda`, or `{}` to stop a connected engine. Both return jobs. Active work, pending actions, transfers and an inconclusive WebODM check prevent shutdown. |
| `open` | Opens the full WebODM desktop tab or provides a private local browser bridge. |
| GET `options` | Options advertised by the active engine. |
| `submit` | Creates a job to verify and submit the selected inputs. See below. |
| `refresh` | `{id, poll?}` synchronizes run state, progress, results, camera counts and guided control fit when available. Only set `poll: true` for automatic status updates. |
| `control` | `{id, run, action}` with `cancel`, `restart` or `remove`. Preserve a copy of needed products first. `remove` deletes a finished run's task and outputs from WebODM and the processing node. The run keeps its inputs, settings and metrics, gains `engineRemoved` and lists no `assets`. `refresh` records the same state for a task deleted in the full WebODM window. |
| GET `log?id=…&run=…` | Processing output for one task. Treat as private. |
| GET `activity?id=…&run=…` | Read a running task's latest log summary. Returns `{stage, lines}` with a fixed label for the most recent recognized step and the total log line count. A null stage means the step is unknown. Both are null if the log is unavailable or malformed. |
| `delivery` | `{id, run, assets}` creates a **private** processing archive in a background job. Choose each available output once. In the archive manifest, `outputArchive.run` identifies the selected run. The other IDs in `outputArchive.historicalRuns` are saved records that were not rechecked. |
| `download-ticket` | `{id, kind, run?, asset?, delivery?}` returns an exact GET URL valid for 120 seconds. Keep the query unchanged. |

Download kinds `report` and `packet` contain private processing records. `asset` needs a run and output name. `prepared` uses the private delivery ID. Only `client` uses a reviewed map handoff from `maps/client` with its matching capture and delivery ID.

An `asset` stream, `maps/cache` or new `delivery` needs a connected engine. Existing `prepared` and `client` files are available offline. Wait for each transfer to finish before starting another, moving a capture or stopping the engine. A failure after headers closes the connection. Discard the partial download and retry if the declared length or chunked response is incomplete.

When WebODM reports a pending action, a partial task or omits the pending-action field, `refresh` shows `Updating` and withholds prior outputs and statistics. Wait for a settled state and a new asset list. Each live download checks that the task is still complete and the requested asset remains available. A changed task during an optional file check also stops the transfer. Map and private archive transfers compare the run, camera record and control review before and after download. A change discards the partial copy. The archive also compares the downloaded bytes of reviewed camera and control GeoJSON files with their recorded SHA-256 values.

An explicit refresh rereads `shots.geojson` when listed. `shotRecord.count` counts camera features. Unreadable, incomplete or oversized files (over 24 MiB) leave the count unknown and add `cameraUnknown`. Polls reuse a successful count while the task and duration are unchanged. They request at most four unchecked or failed camera files per poll, with a 60-second retry delay after failures.

An explicit refresh also rereads the processing log for completed tasks. Map snapshots and private archives recheck the selected run's log before and after transfer. A change in the recognized warnings stops the transfer even if the processing time stays the same. An automatic poll can reuse the last log assessment. Only fixed warning codes and messages appear in the map review.

On startup the app checks that Compose lists `broker`, `db`, `node-odx-1`, `webapp` and `worker` as running. A partial existing stack blocks reconnect. It stays untouched. If a new start fails, a stop requires an authenticated idle check. Retained volumes can resume work even on a new start. The check reports service presence and successful authentication at connection time. It cannot guarantee that later requests will succeed.

### Worker memory

On a new start, omit `workerMemoryGiB` to keep the saved setting. Pass `null` for automatic sizing or a positive integer in GiB below the Docker total when known. The automatic limit is half the reported memory rounded down to MiB, up to 16 GiB, or 8 GiB without a usable total. The Compose swap setting allows up to 512 MiB beyond that limit where supported. No host or Docker Desktop setting changes.

The `memory` object contains `totalMiB` from the last Docker check, `requestedGiB` for the next start and the connected worker's `limitMiB` and `swapMiB` from Compose. Null means unknown or disconnected, except that `requestedGiB: null` means automatic. These are configured limits. They do not measure free memory or actual use. Reconnecting ignores new startup requests. A new run includes `workerLimitMiB` when the limit at submission is known. The field stays unchanged after a restart.

### Run activity

Call `refresh` for task state and the engine's progress estimate. Only query `activity` for a connected task in the `Processing` state. The server requests the last 80 lines as JSON and limits the response to 128 KiB. It saves no samples in the capture. When available, `depthMaps` counts maps in one OpenMVS pass and may start over. Step labels and line counts provide context only. Log growth cannot predict time remaining. An unchanged count does not establish a stall.

### Capture moves

After a successful move between volumes, check the result for an optional `warning`. A warning means the new location is active but cleanup of the earlier folder could not be confirmed. Show the warning and its path. Verify the destination before clearing any remaining copy. A retry will never clear an existing `.odp-moving` or `.odp-moved` entry for that move.

An incomplete switch or failed destination check returns an error with recovery locations. Keep those copies. When both drives still match and the earlier copy is intact, the service can return it to its original location and retain the unverified destination in `.odp-moving`.

### Deleted captures

An older pre-release folder has `legacy: true`. Confirm `upgrade` with `place` and `entry` to give the folder a unique identifier. This job returns the updated list. It preserves an incomplete erase and leaves the deletion date unknown. If the older record cannot be identified, recover the files by hand.

Refresh the list after an error. Never substitute another drive or entry. An `erasing` entry allows only a new, explicitly confirmed `erase`. A failed engine cleanup can leave some outputs removed even if the local folder is still restorable. Verify the remaining runs.

Discard waits for imports, including up to 30 seconds between chunks. Discard and erase check recorded tasks with the running engine. An unanswered check or unknown status blocks the operation. A missing task (HTTP 404) is treated as gone. With the engine stopped, queued, processing and uploading records block deletion.

Permanent erase normally removes engine copies first. Both `erase` and `control` with `action: "remove"` verify the project description, task identity and pending actions. WebODM queues the removal. The app waits for the task to disappear before recording `engineRemoved`. If that check times out, inspect the run before retrying. Reconnect all listed drives and resolve shared task references before removing engine copies. With the engine stopped and copies recorded, or if the record cannot be verified, erase requires explicit `leaveEngineCopies: true` to erase only local files. This option never authorizes removing a Docker task.

### Photo position comparison

With a `model` and `site: {minimum?, outline?}`, `spacing` returns `site` instead of the rectangular `model` preview. Without `outline` it uses the linked boundary and includes a plan baseline when eligible shots exist. An explicit `outline` is a temporary polygon of longitude, latitude pairs with no plan baseline. A study also needs its selected `studyProduct` and matching `reviewRevision`.

For each eligible upright frame, the model subtracts the sum of absolute pitch deviation from nadir and absolute roll from the smaller optical half-angle. The radius is the assumed AGL times the tangent of the remaining angle. `reduced` counts circles reduced for tilt. `tiltExcluded` counts frames without a positive angle. `ineligible` counts all omitted frames in that group, including those with missing orientation or position. `decoded` counts fully decoded eligible shots before merging repeated centers. A group with no eligible circle returns an error.

`spacing` returns `comparison` only on request. It needs a linked plan with explicit `takePhoto` waypoints and at least one eligible geotagged photo in the group. The limit is 5,000 photo waypoints and 5,000 geotagged photos. Coordinates use longitude, latitude. All distances use WGS 84 surface geodesics in meters.

- `rows` lists each photo waypoint by one-based route number, farthest first. Each row gives the planned `position`, closest photo `name`, distance `meters` and number of waypoints using that same nearest photo (`uses`). Ties use the first filename in lexical order. `medianM` is the median nearest distance.
- `positioned` counts geotagged photos, `positions` counts distinct coordinate pairs and `distinct` counts filenames selected at least once. One photo can be closest to several waypoints. This is a proximity review, with no assignment of actual exposures.
- `spacingM` and `pairs` describe consecutive photo waypoints. A transit waypoint breaks the sequence. Top-level `meters` and `located` describe consecutive recorded photos with positions and comparable timestamps. A median with no pairs is null.

### Exposure timing

In `spacing`, `wholeSeconds` counts readable timestamps without a subsecond tag. `seconds` and `meanSeconds` are the median and arithmetic mean of comparable photo intervals, including pauses. Tied times break the sequence. Both values are null without a timed pair.

`exposure-log` checks a tab-separated ASCII sidecar up to 4 MiB against its recorded size and SHA-256. The supported layout is the Phantom 4 RTK (`FC6310R`) format in the [EuroSDR benchmark](https://doi.org/10.5281/zenodo.10059050). For example, `100_0004_Timestamp.MRK` pairs with `100_0004_0001.JPG` by prefix and exposure number. The selected group uses the exclusions and file warnings from `spacing`. Run a photo check first. The comparison reads saved photo metadata and rechecks only the log bytes.

- Event numbers and GPS week plus seconds must increase. Paired records must agree on the raw RTK flag and be within 0.05 m horizontally and 0.05 m in recorded height. These are file-pairing tolerances. Shared errors can be much larger.
- The photo clock may repeat but cannot run backward. Log minus photo time may vary by up to 1.1 s. Allow up to 15 hours of absolute difference with an unknown camera time zone, or two minutes after applying a consistent declared offset. This allows for different clock conventions. The app uses elapsed GPS time and does not set a UTC timestamp.
- `photos` counts selected JPEGs with the prefix. `matched` counts their matches among `events`. `pairs` requires consecutive matched numbers. The medians `seconds` (log), `cameraSeconds` (photo clock) and `speedMps` (horizontal geodesic distance divided by log interval) are null without such a pair. `wholeSeconds` and `flags` describe the matched photos.
- `withoutPhoto` and `withoutEvent` count unmatched entries. `missingPhotos` and `missingEvents` show up to five examples each. `absent` counts numbers missing from both records between the first and last observed numbers. With at least four pairs, `alertCount` counts log intervals at least 1.8 times the median. `alerts` lists the longest 100 at most.

No log coordinates, corrections or antenna offsets are applied. The MRK stays out of engine inputs.

### Reconstruction inputs

Use `{id, preset, options, reviewRevision?, pairedRaw?, controlSource, revision?, cameraInput}`. Presets are `preview`, `survey`, `model`, `vegetation` and `custom`. The configured thread count sets maximum concurrency. A paired RAW/JPEG capture needs `pairedRaw` set to `jpeg` or `both`. Use the current `reviewRevision` for photo selections. Inspect warnings before setting `acceptReadWarnings`. If Docker's drive has less than two copies of the inputs plus 5 GB free, `submit` is refused unless `acceptLowSpace` is `true`. A changed or missing selected original still blocks submission.

Choose `controlSource` explicitly as `none`, `uploaded` for the original `gcp_list.txt` or `register` for guided control. Supply the current field register `revision` whenever one exists. Keep camera overrides separate. Use `cameraInput: {source: "embedded"}` for the original camera positions. Do not pass file paths as engine options.

For camera overrides, call `camera-preview` with the capture ID, selection fields and `cameraInput`. Its `source` can be `uploaded` for `geo.txt`, `csv` with a capture `file` name, or experimental `autel` for eligible XT705 originals. Include `heightNote` describing the reference. Review the returned rows and warnings. Include the returned `review` and `confirmed: true` inside `cameraInput` for `camera-export` or `submit`. Export returns the exact text for the engine. Changes to inputs require a fresh review. A camera CSV must cover the selected stills once each. See the [processing guide](PROCESSING.md) for column order.

### Reported control fit

A completed guided run can contain `controlFit`. The reader verifies the saved submission and frozen `register.json`, including its survey identity, mark revision and photo hashes. It regenerates `gcp_list.txt` from those marks and requires an exact match with the submitted file. It uses the original dimensions and requires unrotated images. It matches the engine's `ground_control_points.geojson` by point ID, exact photo name and marked position within 0.01 native pixel. The register has a 32 MiB read limit. The submission record, control file and result each have a 16 MiB read limit.

An explicit `refresh` and a map or archive transfer recheck the result even when the task duration is unchanged. Automatic polls read at most four control assets per request, prioritizing unchecked runs and then older reads. A result or failed read can be reused for 60 seconds. During a transfer, polling preserves the saved assessment and retries afterward. A restart clears the assessment. The last recorded review stays available offline and after engine copy removal.

| `controlFit.state` | Meaning |
|---|---|
| `matched` | Every submitted mark has one corresponding observation. `metrics.horizontalM` and `verticalM` are root mean square residuals over controls. `reprojectionPx` is the root mean square image gap over observations. `rows` gives `point`, `marks`, `horizontalM`, signed `upM`, largest gap `maxPx` and its `photo`, in descending gap order. |
| `mismatch` | Missing, changed, extra or duplicate entries. `affected` contains only known submitted IDs. No metrics or rows. |
| `notReported` | The engine did not list the result. |
| `inputUnavailable` | The saved control file or submission records could not be verified. |
| `unavailable` | The result could not be read completely or interpreted. |

Both `matched` and `mismatch` include the asset `sha256`, submitted `points` and `marks`, recognized distinct controls `reported`, matching marks `matched` and additional or duplicate records `extra`. An unlisted point counts once without inspecting its photos. Runs with external or no control omit `controlFit`. A missing review is unknown. The engine result does not establish solver inlier status or map accuracy. New map snapshots can carry `controlMismatch` or `controlUnknown` in `source.engineFindings`. Keep IDs, original filenames, fit details and the raw asset private.

For a matched run, a private copy of the verified result can be saved in `control-reviews` under the capture. The app keeps at most one file per run, up to 16 MiB. Low disk space or an unavailable cache leaves the summary usable. A saved review includes `controlFit.inspection`. Pass this opaque revision rather than the register revision. Both calls below work offline and recheck the run, frozen input and saved result. Neither call reads or changes the current register.

| Route | Request and result |
|---|---|
| `control-views` | `{id,run,inspection,point}` returns the same identifiers and `views`, highest `gapPx` first. Each entry includes `photo`, `width`, `height` and the coordinate pairs `submitted`, `annotated` and `projected`. The image gap uses the engine annotation and projection. |
| `control-photo` | Send the same fields with the exact `photo` from that point and an optional integer `window` of left, top, right and bottom edges. Returns a JPEG overview or a PNG window, at most 2,000 pixels on the longer side. The reader checks the original hash, dimensions and orientation. |

All three pairs use native image coordinates. The center of the upper left pixel is `[0,0]`. Only the image viewer adds half a pixel when drawing them on a canvas with an edge origin. A projection can fall outside the image. Never move it to the nearest edge.

New inspection revisions include the frozen input manifest, including the original photo hashes. An older offline review can still open after the frozen register, submission and cached result pass verification. If a poll detects a pending task during a camera or control read, it returns the updated capture. Discard the old view on a revision change, missing assessment or failed poll. The decoder reads the same bytes that passed verification. Photos above 64 MiB use a temporary file on the system temporary drive, with a 1 GiB reserve. If the temporary copy cannot be prepared, `scan-photo` reports an error and leaves the prior inspection unchanged.

## Ground control

Routes use `field/` after the processing prefix. Pass capture `id` on every call. Field `revision`, capture `reviewRevision`, map `revision` and delivery `review` are different values. Refresh the relevant record after an edit.

1. Send `field/columns` a UTF-8 `csv` string and `layout`. Use `header`, headerless `en` or `ne`, or `manual` for numbered columns. Comma, semicolon and tab delimiters are supported with decimal points, up to 2,000 points and 4 million characters.
2. Send `field/preview` the same fields, `mapping` from field keys to column names, `frame`, `method` and optional `solution`, `roles` by exact ID, `nullHeight`, `receiver`, `antenna`, `correction`, `occupation`, `revisit` and `source`. Map `id`, `x` and `y`. Optional keys are `z`, `role`, `method`, `solution`, `horizontal`, `vertSigma`, `occupation`, `pole`, `correction` and `description`. Review all roles, positions and warnings.
3. Repeat the payload for `field/import` with `preview` equal to the candidate's ID and the prior `revision` if replacing a book. `field/read` returns `book` and `summary`. Saving the same register restores its observations.
4. For `field/revisit`, send the second file with its mapping, frame and method, the first book's `revision` and optional `horizontalM` and `verticalM` limits. The response is a read-only, private comparison. It does not fit, average or replace points.
5. Call `field/photos` with `point` and `revision` for candidate originals. `field/photo` takes `photo` and optional `window` and returns a JPEG. `field/refine` takes `photo`, `pixel: [x,y]` and optional `pattern` for a suggested center.
6. `field/mark` accepts `{id, revision, point, photo, action, x?, y?, initialPixel?, pattern?}`. Use `place`, `exclude` or `remove`. **Original-photo integer coordinates are pixel centers**, starting at the upper left. Use the returned book revision for the next edit. Only controls can be marked for submission.
7. `field/export` takes `id` and `revision`. It returns plain text for guided ODM control. A submission also checks the selected photo set. Keep uploaded and generated files distinct.

A frame contains projected `epsg`, horizontal `unit`, optional `realization` and coordinate `epoch`, `vertical`, `zUnit`, `verticalName` and `geoid`. Units are `m`, `ft` or `us-ft`. The horizontal unit must match the CRS. Height type is `unknown`, `ellipsoid`, `orthometric` or `local`. Known heights need a unit and named reference. Orthometric heights also need the geoid or leveling method. Elevation units can be known when the height type is unknown. Leave missing data empty.

Methods are `rtk`, `ppk`, `total-station`, `static`, `survey-record` and `example`. Roles are `control`, `check` and `reference`. The last is the default. RTK or PPK control and checks require explicit fixed solutions. Never invent a solution, frame or independence declaration.

## Map catalog and measurements

Routes below use `/api/processing/maps/` and POST. Except for `example` and `backgrounds`, include the capture `id`. Use `product` for the active map's ID. Send the current map `revision` with edits, review and delivery.

For `begin` or `cache`, an optional `frame.epsg` is a required match against the embedded GeoTIFF code when supplied. Include it when reusing reference details. A mismatch stops the import before a snapshot is saved. The app never assigns a different grid to the raster.

When a register exists, `read` includes its `crsName` and `frameIssues`. The latter maps product IDs to the conflicting fields among `epsg`, `unit`, `realization`, `epoch`, `vertical`, `verticalName`, `geoid` and `zUnit`. Elevation fields are checked only for surfaces. Two known elevation units can differ because each is converted to meters. Plans and comparison copies are excluded. The absence of a conflict does not establish an independent survey, valid coverage or a successful check. No checkpoint coordinates are included in this summary.

| Route | Request and result |
|---|---|
| `example` | `{}` creates the labeled synthetic yard. Returns capture `id` and primary `product`. |
| `read` | Returns products, measurements, checks, private references and alignments when present, register summary, warnings, quantity conversions and revision. |
| `begin` | `{id, name, date?, kind, frame, size}` starts a GeoTIFF import and returns `upload`. Use an ISO acquisition date and kind `ortho`, `dsm`, `dtm` or `plan`. |
| `chunk?id=…&upload=…&offset=…` | Sequential raw bytes with the media chunk and file limits. Check `received`. |
| `finish` and `cancel` | `{id, upload}` inspects and saves a complete product or cancels staging. |
| `cache` | `{id, run, asset, name, date?, frame}`. Job to save a snapshot of `orthophoto.tif`, `dsm.tif` or `dtm.tif` from completed results. |
| `verify` | Checks the saved `product` against its stored size and digest. |
| `related` and `copy` | Get compatible originals in other captures for `product`. Copy by job using `layers: [{review, name}]` from one capture. Set `otherClient` only after checking any difference in client names and permission. |
| `preview` | Returns a PNG of `product`, optionally clipped by integer-edge `window`. Optional `sha256` must match the catalog identity. Use `verify` to hash the saved file. |
| `relief` | Returns a bounded surface mesh for display. Two little-endian unsigned 32-bit dimensions precede row-major little-endian float32 meter values with NaN gaps. |
| `probe` | `{id, product, surface, pixels: [[x,y]]}` samples the original height cell. Missing values stay null. |
| `refine` | `{id, product, revision, pixel, pattern?}` requests a checkerboard crossing or ring center near a map observation. Verify it visually. |
| `backgrounds` | Lists eligible local planning images. |
| `background-info` and `background` | In local map mode, supply `product` and `sha256`. The first returns geographic bounds. For PNG display, include `bounds: [west,south,east,north]` inside them and integer `width` and `height` up to 2,048. |
| `measure` | Saves a new observation using the fields below. Returns `observation` and the new map `revision`. |
| `alignment` | Saves a private comparison of two orthomosaics. Returns `observation` and the new map `revision`. |
| `difference` | For a saved volume or change `observation` on `product`, returns five little-endian float64 values for grid bounds and color span followed by a display PNG. |
| `archive` and `restore` | Pass `observation`. Archive dependent changes before their stable area and restore in the opposite order. |

**Map pixels use continuous edge coordinates.** The upper left cell center is `[0.5,0.5]`. Convert display locations to original resolution before calling these routes. Never treat a preview pixel as a native cell. All distances and entered quantities use SI units unless a field explicitly declares otherwise. Source grid coordinates retain their CRS units.

For `measure` send `{id, revision, product, kind, title, pixels, description?, severity?, surface?, baseline?, shapeSource?}`. Use 1 to 500 vertices. Severity is `note`, `review` or `urgent`. A `shapeSource` is a prior observation ID for a compatible reused or edited shape.

- `point`, `line` and `area` can use a compatible `surface`. A two-vertex line accepts `tapeM`.
- `volume` needs a surface and `baseMode` of `boundary` or `constant`. For constant level supply `baseM`.
- `stable` needs a surface and an earlier `baseline` of the same type. `change` also needs the matching `stable` observation ID and a positive `thresholdM`.
- Both volume kinds accept an optional `biasM`, a height error to test. It returns `sensitivityM3`. Leave it out and neither value is recorded. Optional `material`, `density` in kg/m³ and `cost` in USD/m³ apply to the positive volume.

### Private alignment

Send `{id, revision, product, comparison, title, pairs}`. The active orthomosaic `product` is A and `comparison` is B. Both must have different file hashes, overlapping extents and matching horizontal frames. Each of 1 to 32 pairs has a unique `label` and two marks, `a` and `b`, each with its own native `pixel: [x,y]`. Optional `initialPixel` and `pattern` follow the refinement convention below. Pick visible cells at least one native pixel apart within each image.

The result appears in `read.alignments`. Each mark retains its native grid coordinates. Each pair reports `eastM`, `northM` and `distanceM` from B to A. The `summary` includes mean signed offsets, horizontal RMS and the largest distance. The `spans` array lists each pair of features in descending order of B length with `aM`, `bM`, `differenceM` and `differencePct` equal to 100 × (A − B) / B. With one feature the array is empty and all three percentage statistics are null. The operation does not fit a transformation. Alignment IDs cannot substitute for measurements or checkpoints in client delivery.

An optional `requestId` of 32 lowercase hexadecimal characters identifies one save attempt. After a lost response, read the catalog and check the private alignments for that receipt. A repeat with the same ID cannot create a second record. After another edit, review the latest product identities before resubmitting with the new revision.

### Survey evidence

Both refinement routes default to `pattern: "checkerboard"`. Use `pattern: "ring"` for a bright ring with a dark center. A successful response contains `pixel` and `shiftPx` and leaves the record unchanged. To accept it, include the same `pattern` and the original `initialPixel` in the photo mark or map pick. The server derives the shift, rejects a displacement over six pixels (with 0.001 pixel tolerance), and records `checkerboard-assisted` or `ring-assisted`. Omit `initialPixel` for a manual pick. These are operator-reported methods. The original pick stays private. The method and shift can appear in a reviewed checkpoint export.

`check` and `references` take `{id, revision, product, surface?, register, reviewer, picks}`. Use the current book ID for `register`. Include one row per point of the chosen role. On an orthomosaic use `{id, pixel: [x,y]}` or `{id, reason}` if the target cannot be located. Height-only checks on a surface use `{id}`. Elevations come from the cell at the surveyed XY. Results describe map minus reference, with separate horizontal and vertical counts.

- `check` requires `withheld: true` for genuine held-out points. Optional `limits` accepts `horizontalM` and `verticalM` at millimeter resolution. Use `residuals` with `product` and `checks` set to the returned observation ID for a diagram.
- `references` is exploratory and private. Omit `withheld` and `limits`. Use `reference-residuals` with `product` and `reference` set to that observation ID. A reference record cannot be passed off as a check in a client packet.

### Reviewed delivery

1. POST `contents` with `{id, revision, product, measurements, checks?, brief}`. List the selected observation IDs, including supporting stable areas. The brief requires `title` and `limitations`. Optional fields are `author`, `client` and `findings`.
2. Include any `includeUS`, `includeViewer`, `includeDifferences` or `includeMap` choices in the same request. An earlier `comparison` requires the viewer and explicit `comparisonReviewed`. Review embedded tags before confirming `metadataReviewed` for an original TIFF.
3. Read `files`, `warnings` and `training`. Confirm the content with the intended reviewer. Repeat the exact selection with its returned `review` digest for **each** of `report`, `viewer` and `client`. The first two return HTML. The last creates a ZIP by background job. Re-review any changed inputs.
4. Use `download-ticket` under the processing prefix with `{id, kind: "client", delivery}`. Open the extracted files and verify `SHA256SUMS.txt` before handing them over. No API operation sends the package to another person.

For methods, storage and interpretation see [Processing and analysis](PROCESSING.md). For software and live-data evidence see [Verification](VERIFICATION.md).
