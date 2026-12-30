# Sources and interpretation

The following records informed the December 2026 beta. Sources were consulted on 22 and 23 December 2026. Check current equipment documentation, site conditions, controller software and applicable law before field work. A link to a specification does not establish that a particular setup passed a test. See [Verification](VERIFICATION.md) for evidence.

## Field methods

- DJI lists a diagonal field of view, supported pixel dimensions and timed still modes for the [Mini 4 Pro](https://www.dji.com/mini-4-pro/specs). The shortest listed timed intervals are 2 seconds for 12 MP and 5 seconds for 48 MP. The [Matrice 4 series specifications](https://enterprise.dji.com/matrice-4-series/specs) distinguish the 4E wide mapping camera from other lenses. ODP's level-ground projection is an estimate. Verify timing against saved photos.
- [GPS.gov on GPS accuracy](https://www.gps.gov/gps-accuracy) describes receiver effects, surroundings, signal blockage and reflections. The [Android raw GNSS documentation](https://developer.android.com/develop/sensors-and-location/sensors/gnss) describes device-dependent raw measurements. The browser logger uses reported locations. It does not process raw carrier phase or compute precise point positioning.
- [NOAA NGS OPUS](https://geodesy.noaa.gov/OPUS/about.jsp) describes survey observation files, antenna identification and processing requirements. A phone CSV cannot be uploaded as equivalent survey observations. Review the [NGS real-time guidelines](https://geodesy.noaa.gov/PUBS_LIB/NGSRealTimeUserGuidelines.v1.1.pdf) for field methods, including checks and repeat occupations.
- [Trimble Access General Survey User Guide 2026.20](https://help.fieldsystems.trimble.com/trimble-access-pdfs/2026.20/en/TA_General_Survey.pdf), revision A, November 2026, discusses independent occupations, grid file order, missing elevations and configurable exports. See also the official [import formats](https://help.fieldsystems.trimble.com/trimble-access/latest/en/job-import-file-formats.htm) and [export formats](https://help.fieldsystems.trimble.com/trimble-access/latest/en/job-export-file-formats.htm). ODP reads delimited text. It does not connect to a Trimble receiver or decode a native job database.
- The OpenDroneMap documentation covers [flight planning](https://docs.opendronemap.org/flying/), [ground control](https://docs.opendronemap.org/gcp/) and [map accuracy](https://docs.opendronemap.org/map-accuracy/). Implementation details also depend on the pinned [ODX](https://github.com/WebODM/ODX) engine. Five controls and three images per control are ODP's guided input minimums, not a survey standard.
- [NIST SP 811, 2008 edition](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication811e2008.pdf) documents unit conversions. International feet use 0.3048 m. Files in a legacy US survey foot grid use 1200/3937 m per survey foot. Do not change an existing project's EPSG definition to change display units.

## Work and licensing in the United States

The FAA describes [commercial operations](https://www.faa.gov/uas/commercial_operators), [remote pilot certification and recurrent training](https://www.faa.gov/uas/commercial_operators/become_a_drone_pilot), [registration](https://www.faa.gov/uas/getting_started/register_drone) and [Remote ID](https://www.faa.gov/uas/getting_started/remote_id). Check the actual aircraft configuration, airspace authorization and operation. A lightweight aircraft or free software does not confer authority to perform a commercial flight.

The California Board's [Professional Land Surveyors' Act](https://www.bpelsg.ca.gov/laws/pls_act.pdf), January 2026, includes aerial methods in section 8726(a)(2) and addresses photogrammetric surveying in sections 8775 through 8775.2. Check the [current laws](https://www.bpelsg.ca.gov/laws/index.shtml) and consult a qualified professional about the specific scope before offering regulated services. Flight authority and professional practice are separate questions. Other jurisdictions differ.

## Workflow reference and public surveys

The [Bowers Drones walkthrough](https://www.youtube.com/watch?v=F6MuOdLmFS0) of 15 December 2026 informed workflow design. The fixed rover average at [40:06](https://www.youtube.com/watch?v=F6MuOdLmFS0&t=2406s), point spreadsheet at 55:31, obstructed control at 1:02:56, date comparison at 1:14:09, cut and fill at 1:15:51 and drawing overlay at 1:18:47 are examples. They provide no performance guarantee for ODP. See the [design review](PHOTOGRAMMETRY_PLAN.md).

| Public source | Purpose |
|---|---|
| [EuroSDR RPAS benchmark datasets](https://doi.org/10.5281/zenodo.10059050), J. P. Mills, M. V. Peppa, A. Alma'Amari, L. Davidson, J. Goodyear and N. T. Penna, 19 October 2023, CC BY 4.0. Accessed 29 December 2026. | Wards Hill Quarry, UK. Phase 2 Phantom 4 RTK imagery, exposure logs and flight notes from 25 August 2021, the published coordinate workbook and Phase 3 control list. See [Verification](VERIFICATION.md) for selection, checks and exclusions. |
| [Iuvanum](https://doi.org/10.5281/zenodo.16902954), Massimiliano Pepe, Ahmed Dewedar and Donato Palombo, 19 August 2025, CC BY 4.0 | DJI Mini 4 Pro originals and a separate GNSS record. Preserve uncertainty about target identities, heights and control history. |
| [Helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht), OpenDroneMap public repository, GPL-3.0 | Autel EVO II Pro RTK originals and Emlid Reach RS2 NTRIP targets. Used for reader, reconstruction and private comparison tests. |
| [COPR](https://github.com/OpenDroneMap/odm_data_copr), Michele M. Tobias and Alex Mandel, CC BY-SA 4.0 | Guided ground control, withheld points and incomplete camera reconstruction. |
| [Brighton Beach](https://github.com/pierotofy/drone_dataset_brighton_beach), Piero Toffanin | Historical 2.0 CPU and CUDA verification. |

Public research imagery and survey files are kept outside the app bundle. The practice yard and its measurements are synthetic. See [third-party notices](THIRD_PARTY.md) for desktop library and engine licensing.

## Historical planner references

The September 2026 planner work used the following sources.

- [WaypointMap test editor](https://test.waypointmap.com/Home/Editor): observed UI, drawing, generation, advanced controls and export workflow.
- [WaypointMap premium description](https://test.waypointmap.com/Home/Premium): advertised premium capabilities. No paid source, installer or access restriction was bypassed.
- [DJI WPML reference source](https://github.com/dji-sdk/Cloud-API-Doc/tree/master/docs/en/60.api-reference/00.dji-wpml): waypoint structure, action groups, height references, mission configuration. Its enterprise support tables do not establish consumer DJI Fly compatibility.
- [Leaflet reference](https://leafletjs.com/reference): map layers, markers, drawing primitives and box selection bounds. Leaflet is BSD-2-Clause.
- [Shapely](https://shapely.readthedocs.io/): planar geometry, clipping, validity and coverage. BSD-3-Clause; GEOS has its own LGPL license.
- [pyproj](https://pyproj4.github.io/pyproj/stable/): geographic/projected transforms and geodesic distances. MIT, with PROJ dependencies.
- [rasterio](https://rasterio.readthedocs.io/): raster CRS, bounds, nodata and sample access. BSD-3-Clause, with GDAL and other bundled dependency licenses.
- [Qt for Python/PyQt licensing](https://www.riverbankcomputing.com/software/pyqt/): system PyQt6/Qt WebEngine dependencies retain GPL/commercial and Qt licensing. ODP source is MIT; distributing a packaged Qt/PyQt runtime requires following those dependencies' licenses. The Linux source installer uses system packages. The bundled desktop build uses PySide6.
- [USGS 3DEP service](https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer): live source, vertical datum, sample resolution, and bare-earth elevation description.
- [Esri Get Samples](https://developers.arcgis.com/rest/services-reference/enterprise/get-samples/): multipoint elevation query, returned sample identities and coordinates. ODP validates identity, coordinates, datum and completeness before applying elevations.
- [USGS elevation accuracy](https://www.usgs.gov/faqs/how-accurate-elevation-data-elevation-point-query-service): elevation estimates differ from survey control and vary by source.
- [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/), [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/), [OSM attribution](https://www.openstreetmap.org/copyright): interactive use with visible attribution; no offline bulk tile scraping.
- [KDE MTP implementation](https://github.com/KDE/kio-extras/blob/master/mtp/kiod_module/mtpstorage.cpp): shared KDE MTP operations, asynchronous copy signals, staging and rename.

The planner sends no data to an AI service. There are no commercial API keys. Public map/elevation/search services have availability and usage constraints; local raster terrain remains usable without their availability.
