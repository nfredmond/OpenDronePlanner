# Feature coverage

## Photogrammetry beta

| Work | Available in ODP | Limits to keep in mind |
|---|---|---|
| Prepare a Mini 4 Pro or mapping camera | 12 MP and 48 MP presets, Matrice 4E wide camera, custom geometry, spacing, overlap, blur and target estimates | Planning assumptions require verification against saved images. No automatic flight or firmware validation. |
| Rehearse a flight | Compare missed passes, overlap, height, resolution and a second grid over the synthetic yard. | The example has no geographic coordinates or aircraft commands. |
| Inspect weak areas | Compare a boundary or corridor with planned photo positions and a selected camera group. Draw temporary areas, inspect originals and save private GeoJSON points. | The grid samples central circles. Points mark approximate inspection locations. Visibility, actual matching and flight safety require separate checks. |
| Place and identify targets | Numbered vector checkerboards, tiled or full-size PDFs and a blank field register | Check physical scale and placement. Print visibility is site-specific. |
| Use a phone | Standalone visit logger, scatter plot, return visits and known-point offsets. The planner checks target IDs and times and shows how the running mean changes. | Scouting only. Missing IDs and timestamps prevent those checks. No raw GNSS processing or automatic promotion to control. |
| Explore field studies | The source build opens a separate offline library with saved reconstructions, guided comparisons and the original photos behind each run. | Requires a prepared [study library](DISTRIBUTION.md#portable-study-library). Example photos stay outside the software repository and regular installers. |
| Review an actual capture | Original checksums, full frame checks, RAW pairs, camera tags, positions, date gaps, modeled footprints and exclusion reasons | Timed exposures and assumed coverage do not establish matches. |
| Check exposure timing | Whole-second warnings and a comparison of adjacent photo and GPS event intervals | Experimental log support covers the tested Phantom 4 RTK MRK layout. It does not correct camera positions. |
| Bring corrected positions | Mapped survey records, headerless controller layouts, explicit units, named height references, return comparison and per-image overrides | File exchange only. No live receiver driver, network correction subscription, geoid conversion or PPK solver. |
| Mark a control | Original photo windows, checkerboard or bright ring search, optional center refinement and skipped marks | The operator identifies each target. Guided control and the Autel XT705 adapter remain experimental. |
| Reconstruct | Local WebODM and ODX with CPU or supported CUDA stages, selectable settings, logs and results | Docker is separate. See [verified samples](VERIFICATION.md). |
| Review control fit | Open each control’s original photos in order of image gap. Compare the submitted mark and model projection at native resolution. | Matched guided runs only. The private review works offline after the result is saved. Test the finished map with separate checkpoints. |
| Inspect site products | Independent GeoTIFF copies, native detail windows, swipe, plan blend, 3D terrain, draped imagery and visual contours | Measurement uses the projected raster. Full textured models and point clouds open in WebODM. |
| Record quantities | Notes, lines, taped spans, profiles, area, fitted or level bases, volumes, material estimates, reusable shapes and archives | Grid lengths and sampled areas. Missing cells, assumed bases and bias affect the outcome. |
| Review repeat flights | Separate date snapshots, stable-ground check, thresholds, signed changes and difference grids | Requires matching frames. No automatic horizontal or vertical adjustment. |
| Compare two orthomosaics | Mark 1 to 32 shared features, inspect signed offsets and compare every span in a private record. | Two maps can share the same errors. The comparison cannot establish ground accuracy. |
| Check positions | Withheld ID history, signed differences, residual diagram, separate sample sizes, limits, RMSE and omissions | Private reference comparisons remain separate. Neither is automatic certification. |
| Deliver | Reviewed report, offline interactive HTML, selected CSV files, GeoPackage, optional rasters, US equivalents and SHA-256 | Explicit local files. Users control review, distribution, permission and retention. |

ODP is a local desktop application. The embedded WebODM server is dedicated to local reconstruction. This version does not provide a hosted customer portal, multi-user permissions, payment processing or real-time collaboration. See the [field workflow](PROCESSING.md) and [release notes](RELEASE_NOTES.md).

## Historical mission-planning comparison

Observed in the signed-in test editor and public premium description on 2026-09-06. Premium controls were disabled in the source service; their labels and public descriptions establish advertised behavior, not hands-on verification of its implementation. No paid software or private source was copied.

| Observed capability | ODP implementation |
|---|---|
| Polygon / rectangle / multiple areas | Map drawing tools; editable boundary handles |
| POI and orbit | POI tool and Orbit mission pattern |
| Manual waypoint placement/editing | Waypoint tool and Route editor |
| Undo / redo / group selection | History, Ctrl-click, Select all, Shift-drag group/zoom |
| Location search; map/satellite | Nominatim search, coordinates, OSM/Esri/USGS basemaps |
| Simple quality / overlap | Explicit front and side overlap, photo density and camera assumptions |
| Altitude, speed, metric/imperial | Plan settings and per-point editing; meters internally |
| Leg spacing; auto and custom direction | Overlap spacing or override, longest-edge or chosen angle |
| Reverse / straight legs | Route reversal and straight-stop turn setting |
| Camera gimbal and per-point photo/video actions | Global generation defaults and grouped/per-point edits |
| Generate every point | Dense photo positions derived from front overlap |
| Nadir reference windows | Optional middle-of-leg nadir window; no GPS accuracy claim |
| KML / KMZ import | Boundaries and executable DJI waypoints; unknown actions block rewritten export |
| Terrain-aware altitude | USGS or local raster, ≤30 m route sampling, relative-takeoff conversion and profile |
| Save/load mission | Local library, autosaved draft, portable ODP project |
| Save presets | Local named settings presets |
| Mission time and splitting | Point limit plus battery budget, shared split endpoints, home transit estimates |
| End action; KMZ download | Explicit finish/lost-signal policy in both template and executable XML |
| Saved DJI Fly flight | Beta.4 shows a route sketch when possible, remembers one confirmed flight, checks its identity and contents, backs it up and verifies each replacement. Windows USB is experimental. Linux uses KDE MTP. Macs export KMZ. |
| API access | Local CLI and authenticated loopback API |

ODP also adds corridors, exclusion routing/checks, route animation, GeoJSON/CSV/KML exports and a printable field brief. The original website's linked photogrammetry, point-cloud-editing and airspace websites are separate products, not built-in editor functions. ODP does not claim to replace those independent services.

Aircraft profiles come from DJI KMZ files opened locally or read from the selected controller flight. Software verification and actual DJI Fly acceptance are recorded separately in VERIFICATION.md.
