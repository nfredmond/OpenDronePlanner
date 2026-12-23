# Photogrammetry workspace

Implementation plan, 22 December 2026. Baseline `2fc10e5`.

Give a Mini 4 Pro owner and a survey crew the same path from a flight brief to a map a client can evaluate. Someone bringing finished maps from another processor should be able to measure and report on them without Docker. Keep the free, local desktop app, original interface design, and embedded WebODM 3D and specialist tools. Use existing libraries. Do not publish, touch hardware or change independent installations.

## Review decisions

Four independent advisers reviewed the initial plan. Opus and Neon identified product identity, reference systems, photo orientation, upload size and private handoffs as risks. Astra and Fable also called for frozen holdouts and observable tests. The three phases below have separate software checks. A live control run is a separate acceptance item. Keep unproven control processing experimental.

1. Help the pilot plan coverage, inspect the photos and understand phone scatter. A long average can leave the entire cluster displaced. Offer a tape check for scale. Distinguish timed flight, stop-and-shoot and oblique assumptions.
2. Freeze control roles and observations for each submission. Require an explicit control source if a sidecar or register exists. Record filenames, hashes, reference metadata, and exactly which controls went to the engine. Block unsupported image orientations. Never infer a fixed position from camera model or receiver brand.
3. Cache separate product copies from files or completed runs. Use native projected coordinates and full-resolution data for measurement. Associate results with immutable product hashes, including the comparison surface. Treat a new run as a new product. Expose omitted checks, coverage, and limits before sharing.

The [Bowers Drones walkthrough](https://www.youtube.com/watch?v=F6MuOdLmFS0) (15 December 2026) illustrates a workflow. Its three-minute average uses a fixed rover solution (40:06). The spreadsheet step (55:31), obstructed targets (1:02:56), repeat-date slider (1:14:09), cut/fill convention (1:15:51), plan overlay (1:18:47) and two-point caveat (1:22:31) motivate column mapping, explicit photo exclusions, visual comparison, a signed change convention, drawing alignment and sample counts. The video is not an accuracy specification.

Accept explicit grid units in meters, international feet or US survey feet where the CRS supports them. Treat ground coordinates, unstated datums and assumed vertical shifts as unresolved. Require compatible declared vertical references and units for height work. No silent reprojection, geoid conversion or point fitting in the measurement path. Keep a separate route for unknown external control history.

## Interface

Use a left-aligned instrument panel and a large map. A narrow vertical list of captures and one active tool leave room for fine crosshair placement. The map, target and profile should stay visible together. Use a compact system sans with tabular figures, marine ink (#112f40), deep teal (#00695e), mist (#eff5f6), white (#ffffff), amber (#a44d09) for review and blue (#235db4) for checks. Use symbols and words alongside color.

```
Plan flight     Export     Process       Analyze
Capture list | Media   Control   Reconstruction   Results   Report
             | Product and date    | Layers and tools
             | Map or photo        | Current observation
             | Scale and profile   | Result and limits
```

Use a working example and a direct map import in place of a generic welcome dashboard. On small screens, stack the inspector below the map. Stop background refresh from replacing active editing tools.

## Acquisition

- Put a camera and quality calculation in Plan. Offer estimated Mini 4 Pro modes and editable custom survey camera geometry, without setting an aircraft identity. Show target pixel size, implied height, swath, photo spacing, speed limit from trigger interval and blur estimate from shutter time. Make assumptions visible. Reconcile edits with actual route settings, terrain, individual points and the field brief.
- Give the crew a target layout and printable field checklist. Keep phone scouting separate from surveyed targets. Import repeated phone fixes, show center, dispersion and excursions, warn about systematic error, and offer a practical return-visit and receiver workflow. No automatic promotion to control, centimeter promise or inference of height datum.
- Review imported photos for missing positions, camera consistency, duplicates and other actionable capture gaps. Distinguish EXIF and predicted coverage from observations.

## Control and checks

- Add a capture-level register for control, withheld checks and references. Import a documented CSV from a field controller, validate IDs, roles, method, horizontal CRS, vertical reference, units and uncertainty. Support a practical projected metric workflow first. Reject ambiguous or incompatible data. Preserve missing values.
- Mark surveyed controls across original photos in a zoomable, pixel-aware view. Validate dimensions, camera orientation handling, photo identity, point geometry and observations. Export a real ODM control file or use it explicitly in a new processing run. Keep uploaded sidecars immutable and handle conflicts. Record exactly what was supplied to each run.
- Compare independently surveyed check coordinates with map observations for a specific product. Report signed residuals, horizontal and vertical counts, bias, RMSE and worst errors, including omitted or incomplete checks. Never mix fit residuals, phone fixes or changed control into independent checks. Preserve dated evidence and show limitations. No certification or standards claims from a handful of points.

## Map analysis and delivery

- Open local or completed engine GeoTIFFs in an interactive map with a bounded preview. Offer distance, area, annotations, profiles, elevation statistics, cut and fill against an explicit base, and repeat survey comparison where references and grid support it. Preserve nodata and show area actually sampled. Record input hashes, coordinate references, assumptions and methods. Keep results separate from raw media and out of later reconstruction inputs.
- Connect review to the printable report and downloadable records with a reproducible table of checks, measurement geometry and product provenance. Provide a client-facing export with explicit contents and a separate private audit packet. Never expose session data.
- Design around the map, with a compact workflow bar, accessible tools, a focused detail pane and progressive disclosure. Include useful empty states and first-run examples marked synthetic. Preserve old projects, active job protection, selection and scroll during polling. Test narrow and native desktop sizes.

## Acceptance

1. Use primary sources for camera assumptions, phone accuracy limits, ground control format and field advice. Document measured versus estimated values and untested hardware.
2. Prove the math with known geometry, bad inputs, missing cells, misaligned surfaces, reused control IDs, changing runs, pixel coordinates, stale evidence and export contents. Test through authenticated loopback endpoints. Retain existing custody and controller protections.
3. Run production build, full unit suite and mutation runners with surviving no-op controls. Exercise the real root interface with isolated data, inspect renders, open exports and verify service shutdown. Use labeled synthetic fixtures and identified public sample data only. Test a bundled build on available hardware.
4. Record unverified paths including real survey control, firmware and platforms. Public release remains separate and needs tagged binaries, checksums and reviewed launch evidence on all four platforms.
