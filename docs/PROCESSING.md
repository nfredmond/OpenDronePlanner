# From a photo survey to a client map

You can practice, measure a finished GeoTIFF and prepare a report without installing Docker. Open **Analyze** and choose **Open practice site** to start with two dates at a synthetic stockpile yard. Select **West pile** to inspect the fitted base or **Compare** to swipe between dates. Use **Field guide** anywhere in the app for the [illustrated walkthrough](FIELD_GUIDE.html).

## Before the flight

Decide what a client needs to know and what would count as a usable result. A progress photo, a local length, a stockpile estimate and a map for construction have different requirements. Agree on the site boundary, deliverables, coordinate system, units, height reference, accuracy checks and who is authorized to provide the service. Record the limits before seeing results. Check applicable flight rules, land access and professional licensing. See [primary sources](SOURCES.md).

### With a Mini 4 Pro

1. Select the resolution and check the actual saved image size. Set a level-ground survey height and enter overlap, trigger interval and shutter assumptions. Choose enough overlap for the scene, including turns, relief and edge coverage. Give low-texture and complex scenes additional views.
2. Check the estimated speed against the capture interval. The distance between timed exposures is approximately ground speed times interval. For example, 5 m/s for five seconds gives 25 m. If the planner allows only 12.5 m between photos, slow down or change the acquisition method. A second pass cannot recover every blurred or obstructed view.
3. Print targets at actual size and measure the ruler on the paper. Use a matte, flat, secure surface. Record the target IDs, center definition, visibility and site notes. Photograph the placement. Distribute targets across the perimeter, interior and changes in elevation. Reserve checks before fitting.
4. Look for obstacles and steep slopes. Compare takeoff-relative heights to terrain. Check the actual aircraft profile, camera mode and mission in DJI Fly. Imported identity and valid XML alone cannot establish flight behavior.
5. After landing, inspect original photos before leaving. Check exposure, motion, timestamps, missing strips, visible targets and obstructions. A 48 MP image can have more pixels and a longer interval. The six-second median in the first seven Iuvanum images is one observed sequence, not a camera minimum.

### Check a survey area

1. Try **Plan → Flight rehearsal**. The synthetic yard starts at 32 m with two missing passes. Switch between **Full grid** and **Simulated flight**. Add a perpendicular grid. Watch the percentage below the selected minimum and the number of distinct positions. Reset returns to the original example. The example has no geographic coordinates and cannot change your plan.
2. Generate a route for an area or corridor. In **Route**, choose **Check survey area**. Adjust the minimum and select an area to see one of its weakest samples. Choose a waypoint to see its circle. **Locate** returns to that sample on the planning map. Regenerate the route after changing spacing or the drawing.
3. After capture, open **Process → Media → Photo spacing**. Choose a camera group, enter the height above local ground and confirm the diagonal field of view. **Estimate views** draws the full rectangles, including corners and repeat frames. **Check linked area** compares central views with the linked route when possible. **Draw review area** checks a temporary polygon without a plan. Select at least three corners and choose **Check drawing**.
4. Select a sample and open its original photos. When the model has zero central views, the nearest frames are offered for context. **Save inspection points** writes a private GeoJSON of approximate sample positions for up to 40 areas. Do not use these positions for navigation or ground control.

The area check counts a circle inside each downward frame. It shrinks circles for small recorded camera tilts and merges horizontal centers within 1 cm, keeping the largest circle. A tight group of positions can still give poor viewing geometry. The default of three is a starting point for inspection. It does not guarantee image matching or accuracy.

The reported percentages describe sample locations on a grid. A small gap can land between samples. If a narrow strip or small island cannot be represented, draw a smaller area to review separately. Plan and photo results use different sources for positions, heights and camera settings. Check those assumptions and inspect the original photos before deciding whether to revisit.

### How far can a phone take you?

A long average can reduce random scatter. It cannot reliably remove a shared offset caused by reflections, satellite geometry, receiver behavior or location fusion. Successive phone positions can repeat. A small circle around their mean says little about the position of the circle itself.

Use **Plan → Check phone GPS scatter**. Save the standalone logger to a phone if its browser permits location in a local file. Grant location access only for the visit. Keep the phone still at the same defined point. Export the fixes. If the browser refuses, use a trusted location logger and a CSV with `latitude,longitude` in decimal degrees. Repeat under different conditions. Transfer the files privately and compare both visits with an independently known point in the same reference system. The 95th percentile is a radius around the visit mean. It is **not a 95% confidence bound for ground position**. A standard browser location reading contains no raw carrier-phase observations.

**Try the synthetic example in the source build.** Move the slider under **Running mean** to inspect the first fix and the average after ten minutes. The 601 simulated readings have a 95% scatter radius of 0.27 m. Their mean is 2.39 m from the known point. The second visit's mean is just 0.11 m from the first. Both visits share a simulated bias. These numbers illustrate how averaging works and say nothing about a particular phone.

For your own visits, keep the same target ID, including leading zeros. Load the earlier CSV first. Use **Compare a return visit or known position** for the second file, the known point or both, then choose **Measure scatter**. The planner uses the logger's timestamps to check the order and show the longest recording gap. A ten-minute file may contain long pauses. Each recorded fix has equal weight. When the file only has latitude and longitude, the chart uses fix count and the app cannot verify duration or target identity.

Export each CSV as UTF-8 so the target IDs survive the transfer. When you replace the first visit, check that any known coordinates and return file still belong to that mark. Choose **Clear comparison** to start fresh. For each visit, compare the number of distinct positions with the number of readings. The phone can repeat the same position for some time.

Without a known point, the chart shows how far the average moved from the first fix. A flat trace can still be far from the target. For local scale, measure several separate horizontal spans between clearly visible marks. Use **Analyze → Line** with exactly two vertices and a taped distance. Allow for slope, projection scale and the physical measurement. Good agreement cannot establish translation, orientation, elevation or absolute accuracy across the site.

A public Mini 4 Pro sample shows the difference. From photo GPS alone, the map kept its local shape to about 1.6 cm but was about 4 percent too large, 2.5 m out of position horizontally and 16.6 m different in height. Taping a 10 m span would have revealed roughly 40 cm of that scale error. It would not have revealed the shift. With five surveyed boards as control, three held-back boards differed by 2.5 cm horizontally and 2.6 cm in height on the finished map. The site is small and was photographed in fine detail. See the [verification record](VERIFICATION.md) for its limits.

When absolute position matters, obtain control through a qualified survey professional or a suitable receiver and verified survey procedure. A phone can operate a corrected rover. Record the device actually providing the coordinates. In the [Bowers Drones example at 40:06](https://www.youtube.com/watch?v=F6MuOdLmFS0&t=2406s), the operator averages a fixed rover solution. Copying the elapsed time on an internal phone receiver does not reproduce that measurement.

## Keep the originals

Open **Process → Without a plan** for existing imagery or **From current plan** for a linked copy. Use **Edit details** to give each flight a distinct name and client. A capture is one set of original files and its runs. Save the private record before changing workspaces.

- Choose files or a folder in **Media**. ODP copies and hashes originals. Filenames must be unique even on a case-insensitive disk. Use a new capture for another flight with repeated names. Keep the original storage card and an independent backup.
- ODP checks the whole selection before it copies anything. It compares the total size with free space on the drive that holds the capture and keeps 1 GB in reserve. If an import stops, choose the same files again. Files already saved with the same name and size are skipped. That match does not compare contents, so a different file with the same name and size would be skipped too.
- Use **New captures save to** at the bottom of the capture library to put new captures on another folder or drive. Existing captures stay where they are.
- Add camera TIFFs here. Add a completed orthomosaic, elevation grid or georeferenced drawing in **Analyze**. Matching SRT sidecars can accompany MP4, MOV, LRV or TS video. Other field records stay private.
- Run the full photo check. A thumbnail or readable EXIF can survive a damaged image. Review missing positions, unreadable frames, suspected duplicates, RAW/JPEG pairs, camera changes, outliers and low texture. Inspect sharpness at full detail. Exclude a bad frame with a reason. Restore it when resolved. A checksum only identifies the bytes.
- Use **Photo spacing** to inspect time and distance breaks in each camera group. Choose an explicit height **above ground** and diagonal field of view to model footprints from eligible near-nadir photos. Click an area to see possible views and inspect originals. Camera offsets, yaw, tree cover, terrain and actual optics can all change coverage. The display cannot establish image matches or usable overlap.

### Check the photo clock

Look for the whole-second warning under **Media → Photo spacing**. If a camera writes only whole seconds, a steady 2.5-second interval can appear as alternating 2- and 3-second gaps. Either value can be the median. The mean includes pauses and turns. Inspect the images on both sides of a gap before deciding to refly.

For an original **Phantom 4 RTK** sequence, copy the matching `_Timestamp.MRK` file with the JPEGs. Choose the camera group, open **Check exposure timing**, select the log with the same filename prefix and choose **Check timing**. This experimental check uses the layout of the [Wards Hill Quarry sample](VERIFICATION.md#phantom-4-rtk-exposure-timing). It needs no connection to a receiver. Mini 4 Pro photos can use the regular spacing review without a log.

Compare the two medians for the same adjacent exposures. A missing or excluded photo breaks the sequence. The speed estimate uses the direct distance between recorded positions, so turns can make it low. Check unmatched numbers, raw RTK flags and long gaps against the originals. A match means the two records agree. It cannot establish a fixed solution or ground accuracy. The log stays in the capture and does not change the reconstruction.

### Comparison with the flight plan

Use **From current plan** when creating the capture. In **Media → Photo spacing**, choose the camera group and expand **Compare planned photo positions**. Select **Compare positions**. The app uses the plan saved with this capture, including its original waypoint numbers. Timer-only plans have no explicit photo locations to compare.

Review the largest distances first. Select a waypoint to see the planned position and nearest photo GPS on the map. Select a filename to inspect the image. Enter a distance in meters to narrow the list. A photo can be nearest to several waypoints. A large distance can reflect a GPS offset, another flight, a turn or a missing photo. Check timestamps and image content before deciding to refly. Even identical median spacing can hide gaps.

For a plan with target pins, open **Estimate coverage on level ground**, enter the assumed height above the ground and check the lens angle. **Estimate views** lists the pins with the fewest modeled views first. Select a pin to inspect possible photos. A zero means no eligible footprint covers that approximate pin under these assumptions. Verify height, camera angle, location and actual visibility. The comparison does not select photos for processing or create control marks.

### Target inspection

Open an unrotated photo in **Media → Inspect originals → Find targets**. You can search before you have survey coordinates. Choose a pattern and zoom in. Use **Measure width on photo** to select two opposite edges.

- **Checkerboard** looks for four alternating sectors on a square or round target. Exclude any blank margin.
- **Bright ring** looks for a complete light ring with a dark circular center and a darker background. Measure straight across the outside diameter.

The ruler measures image pixels. Use a width from 10 to 500 pixels for photos at a similar scale. If a large image exceeds the search limit, zoom in and choose **Visible area**. For an orthomosaic, open **Analyze → Checks** and enter the width in centimeters. Search results are temporary.

## Bring in survey records

Use **Ground control** in the correct capture. Preserve the receiver export, antenna and correction record, control descriptions, site calibration, adjustment report and field notes separately.

| What you have | How to bring it in |
|---|---|
| Header row | Select the header layout. Confirm each suggested source column. |
| Trimble-style grid export | Choose the exact headerless order, point name then E/N or N/E, then elevation and optional code. |
| Custom controller layout | Choose manual mapping. Identify point name, easting, northing and any height, quality and description columns. |
| Repeat occupation | Load the second file into the return-visit comparison and review the signed differences. Keep the original register. |
| Geographic coordinates, localized ground or an unknown projection | First resolve the projected grid with the survey lead. Changing an EPSG label does not transform coordinates. |

Use UTF-8, decimal points and one delimiter, comma, semicolon or tab. Enter the missing height marker exactly as the controller exported it. Zero can be a measured elevation. Never replace missing heights with zero. Use unique point IDs, preserving case and leading zeros across visits. Import reduced target coordinates. Pole height is recorded as evidence. ODP does not subtract it from an elevation.

**Frame** means the projected EPSG grid, units, datum realization and coordinate epoch. Choose meters, international feet or US survey feet as appropriate. Specify the actual height type and unit separately, including the benchmark or ellipsoid and geoid or leveling method as needed. Unknown reference information can remain unknown. Resolve datum conversions, geoid corrections and ground-to-grid factors with appropriate survey tools. The app never estimates them from a visual alignment.

- **Control** goes into the adjustment if you choose guided control.
- **Check** stays out of fitting, tuning and camera adjustments. Use points with separately established coordinates and documented field history.
- **Reference** supports private exploration. Use it for uncertain target identity, control history or public examples where independence is unclear.

Check a known mark before and after work. Reoccupy points with a fresh setup and an independent initialization where the procedure calls for it. Review receiver quality, pole setup, centering, correction age and obstruction notes. Return differences are second minus first. Missing points, unsuitable solutions and unknown heights remain visible. A repeated bias can affect both visits. Keep this comparison separate from map accuracy.

### Mark controls in the originals

Select a control and inspect the original photographs. A nearby camera is only a starting point. Use **Find targets** to look for a checkerboard or a bright ring. Open **Less distinct patterns** for additional matches. Roof corners, paving and other circular objects can look similar. The finder can also miss real targets.

Selecting a thumbnail only moves the view. Confirm the ID from field notes and inspect the surrounding features. Mark the crossing or dark center yourself. Skip occluded targets.

**Refine checkerboard** and **Refine ring** can suggest a center within six original pixels of your pick. Inspect it at high zoom. Choose **Restore manual pick** to undo it. The ring tests covered outside diameters from 10 to 90 pixels. Use a manual mark when the target is larger, distorted, incomplete or near missing cells. The private record retains the initial pixel and the shift for an assisted pick.

Use the same process for withheld points in **Analyze → Checks**. Never move a mark toward the surveyed position. The client checkpoint table identifies the method reported by the operator and the shift calculated from the two picks. A small shift describes image selection only and cannot establish ground accuracy.

The guided exporter requires at least five distributed controls with a nondegenerate footprint, measured heights and three distinct image hashes per control. This is an input check. The right number and distribution for the job depend on terrain, accuracy needs and geometry. Export the generated `gcp_list.txt` for review or select the register for a new run. The app snapshots the input list, roles and marks. An uploaded `gcp_list.txt` is a separate path and requires its own review.

## Reconstruct on your computer

Start Docker with Linux containers. In **Process**, start the local engine. First use downloads several GB. Use CPU first. CUDA requires a working NVIDIA device in Docker. The app checks device access and only supported stages use it. Apple Silicon uses the x64 Linux images through emulation. See [distribution](DISTRIBUTION.md) for prerequisites and limitations.

Choose a CPU budget that leaves room for your other work. The setting limits the processing node's CPU time and the size of its OpenMP worker groups. Other services and helper threads still run. Reconnecting keeps the existing engine settings. To apply a new budget, finish or cancel active work, stop the engine and start it again.

If the app reports missing services, open the **odp-processing** project in Docker. Check for active work and start the missing services listed in the message. Leave running services and volumes in place. Choose **Start engine** again to reconnect.

1. In **Reconstruction**, choose the active images and whether to keep both files in a RAW/JPEG pair. Verify every exclusion.
2. Choose the ground control source, including an explicit choice to use none. Inspect camera positions separately. **Embedded** is the normal Mini 4 Pro path.
3. For a corrected aircraft, review the solution history and camera center reference. An optional `geo.txt` or camera CSV replaces camera position inputs. Match each selected still once by exact filename. Verify time synchronization, lever arms, datum, reference height and uncertainty. Keep the original receiver record.
4. Pick a preset. **Quick preview** helps inspect coverage. **Map and elevation** requests an orthomosaic, surface, terrain and classified point cloud. **Detailed 3D model** and **Multispectral / vegetation** have separate requirements. Search the options from the running node and record overrides.
5. Start the run. In **Results**, review warnings, the log, reconstructed camera records, product inventory and the engine quality report. Compare actual images with the planned site. Inspect seams, surfaces, edge gaps, blur, misalignment and target fit. A completed task can still have missing cameras or poor control.
6. Open full WebODM for its point cloud, textured model and specialist tools. Availability depends on inputs, engine and options. Save independent local product copies through **Analyze** before a restart. Starting another submission creates another run. Restarting an existing engine task can change its upstream products.

While a run is processing, **Results** shows the engine percentage, the last recognized step and the time the app checked the log. The count can grow while the percentage stays still. Some steps take minutes between messages. If the step is unknown or the count stops changing, open **Processing log** on that run. Choose **Refresh log** for a new snapshot. Logs can contain private paths and photo names. Hide them before sharing your screen.

Camera CSV fields are shown below. Coordinates are WGS 84 longitude and latitude in decimal degrees. Heights and positive horizontal and vertical uncertainties are meters. Accepted solution labels are `fixed`, `rtk fixed` and `ppk fixed`. Use the label from a verified record. Do not turn aircraft or phone estimates into fixed observations.

```csv
filename,longitude,latitude,altitude_m,horizontal_m,vertical_m,solution
```

The experimental Autel XT705 path reads supported original JPEGs. It checks the position tags against EXIF and uses uncertainty weights derived from the reported standard deviations. Its raw flag value is not independent evidence of a fixed solution. See the [public-data comparison](VERIFICATION.md) before using the adapter.

### Review the control fit

For a completed run that used the register, open **Results → Control fit**. The app compares the engine's observations with the marks submitted for that run. Later edits to the register do not change those marks.

- **Horizontal RMSE** summarizes the distances between the reconstructed and supplied controls in the local east and north plane. **Vertical RMSE** summarizes their height differences. Both are in millimeters. In the table, positive **Up** means the reconstructed point is higher.
- **Reprojection RMS** summarizes how far the projected points fell from the marks in the original photos. Expand the table to see the largest gap for each control, in pixels. Start with the first row. Check the photo, point identity and placement. A large gap alone does not establish which observation is wrong.
- If marks are missing, duplicated or different, the app withholds the averages. Check the listed IDs, original photos, processing log and engine control GeoJSON. For an unreadable result, reconnect and choose **Refresh status**. An uploaded control file needs manual review because it can contain different point roles.

Select **Inspect photos** beside a control. The photo with the largest gap opens first. The turquoise cross shows the submitted mark. The gold circle shows where the reconstruction projects the control back onto that photo. **Target** shows the surrounding image. **Pixel zoom** enlarges the gap without moving either marker. Turn off **Show marks** to see the underlying pixels. Use **Next** to compare other views of the same target. A projection outside the photo is flagged and stays outside the image.

This is a private, read-only review of one run. It uses the original files and the marks saved at submission. Later edits in **Ground control** do not change it. To make a correction, check the target identity in several views, edit the register and submit a new run. The app never moves a mark to the projected position for you.

The review works offline once the app saves a matching control result. For an older run, connect to the engine and choose **Refresh status** before removing its engine copy. If a photo cannot be verified, restore the original file. A missing or damaged local review can be rebuilt from the engine while that task is available.

An interrupted status check closes the open photo. Check the run in **Results** before reopening it. To review a photo larger than 64 MiB, keep space for a temporary copy plus 1 GiB free on the system temporary drive. The app releases the copy when it finishes reading the image. If the app cannot prepare this copy, check free space and folder access before retrying. A temporary storage error leaves the previous photo check in place.

Keep the entire capture folder with your backup. The app uses the survey register saved at submission to verify the marked photos and reproduce the control file. If those records disagree, restore the complete submitted records from a trusted backup. Editing the current register cannot repair a past submission.

The engine does not identify every observation it kept in the fit. Even a close fit can coexist with errors on the map. At [Wards Hill](VERIFICATION.md#wards-hill-quarry), the seven controls fit within 1 mm horizontal RMSE in the reconstruction. Positions read from the finished orthomosaic at those same controls differed by about 5 cm. The coordinate transformation also had a larger stated uncertainty.

Check withheld points in **Analyze → Checks** using compatible horizontal and height references. Keep the **Private record** with the original images. The fit table names photos. A new saved map carries any control warning into the reviewed handoff without including that table.

### Memory and failed runs

Open **Process** and select the button showing CPU or CUDA and the thread count. **Worker RAM** limits one reconstruction worker. Docker may have less memory than the computer, and its total includes memory other services are using.

- Leave the field blank for **Auto**. Each new start uses half of Docker's reported memory, up to 16 GiB. If Docker returns no usable total, the automatic limit is 8 GiB.
- To set a limit, enter a whole number of GiB below Docker's total. Leave space for the database, WebODM and other work. A computer with ample memory can use a manual limit above 16 GiB. The setting does not change Docker Desktop or allocate extra physical memory.
- After starting, open the settings again to see the configured limit. Reconnecting keeps the existing worker. Finish active work, stop the engine and start it again to change the limit. New runs record the limit at submission. An older run or a later restart can have used a different limit.

If **Results** reports insufficient memory, open **Review memory settings**. Check what else is using memory and try fewer CPU threads. A large map can still exceed the limit during texturing. For a coarser map, increase **Map · cm/px** under **Reconstruction** and submit a new run. This changes the target pixel size. Check whether the result will still resolve your smallest targets and meet the job's requirements.

**Restart run** keeps the existing task settings and may replace outputs. Save the products you need first. Keep the originals and the previous run while checking a new result.

**Updating** means the engine has not confirmed a settled task state. A restart can still show old files in WebODM. Wait for a fresh list in Results before downloading. If the task, camera record, control review or recognized log warnings change during a map or archive transfer, the app discards the unfinished copy. Choose **Refresh status** to reread the log and check the run again.

The private archive in **Results** checks the selected run. Other runs in its report are labeled **Historical record**. They show the status and measurements saved at the time of the last review. Use **Refresh status** to check those runs against the engine.

Finish one download before starting another. A map snapshot, private archive or output download can take several minutes. Wait for the transfer to finish before moving the capture or closing the app. If a transfer fails, discard the partial file and retry. You can still open saved maps in **Analyze** when the engine is off.

## Analyze a saved map

Open a saved result or choose **Add GeoTIFF**. Use a self-contained, north-up projected EPSG GeoTIFF with square cells. Use grayscale or RGB imagery and single-band DSM or DTM products. Choose the acquisition date. Verify the declared frame against the file and field record. Use a georeferenced plan as an overlay for visual review. The app measures on a captured product.

### Match the map to the survey

Under **Datum, epoch and elevation units**, use **Copy reference details** only when the source named below the button also describes the new map. The app checks the grid embedded in the GeoTIFF. If it differs, **Clear copied details** and enter the references documented for the map. Leave unresolved information blank or unknown.

In **Checks**, compare the map and register values shown for each conflict. For example, EPSG:25830 and EPSG:32630 both use UTM zone 30N, but one is based on ETRS89 and the other on WGS 84. Check the original survey record and the processing report. When a transformation is needed, transform a copy in GIS with a documented operation appropriate to the datum, epoch and required accuracy. Keep both originals. Editing a label cannot correct a position.

If only the heights disagree, open the orthomosaic for horizontal checks. Expand **Why surfaces are unavailable** to see which height type, datum, geoid, units or other details require review. Known units can be converted. A change of vertical datum requires separate work.

A DSM can include objects, stockpiles and vegetation. A DTM depends on ground classification and interpolation. Check the actual contents and the site before treating a grid as bare earth. A surface with known elevation units but an unknown datum can be viewed in 3D. Quantitative height tools require the height reference as well.

| Tool | What the number means |
|---|---|
| Note | A point in the projected grid, with an optional height from the cell containing the point. |
| Line | Horizontal grid distance and end-to-end grid azimuth. An optional profile uses up to 1,001 samples. Grade uses endpoint rise over horizontal path length. |
| Area | Planimetric polygon area. Any elevation summary uses valid cell centers inside the outline. |
| Volume | Height above and below a constant level or a plane fitted by least squares to distinct toe cells. Review the sample count and fit error. A hidden base is still an assumption. |
| Change | Later surface minus earlier surface. Positive change is gain or fill, negative change is loss or cut. Both magnitudes and signed net are reported. |
| Compare | Swipe between maps, blend a drawing or bring in a verified comparison copy from another capture. Check dates, permission and alignment. |
| Checks | Compare actual mapped centers or surface heights to withheld checks. Use the separate private reference mode for other points. |

Use **Observations** to locate a saved item or reuse its outline on a compatible date. Moving vertices creates a new measurement when saved. The previous observation remains intact. Archive a superseded measurement to remove it from the current list. Restore the supporting stable patch before restoring any dependent changes.

### Compare two orthomosaics

In the source build, use **Compare → Check alignment** before interpreting a shift between maps. Try it on the two illustrated maps in the practice yard. No engine or survey register is needed.

1. Open the first orthomosaic as the active map **A**. Choose a second orthomosaic as overlay **B**. For a different capture, use **Use another flight**. Check the map names, dates and coordinate references. Two unspecified epochs can match in the app even when the field references differ.
2. Pick a fixed, well-defined feature such as the corner of a painted stripe on pavement. Avoid shadows, vegetation and objects that could move. Make a separate pick on each image. If the first click zooms in, click again after the detail loads. The arrow keys move the pointer and Enter places the mark.
3. Enter a recognizable name. Check each center and any optional checkerboard or ring refinement. **Add feature** repeats the process. Spread the marks across the site and include long spans. Use the feature list to review or remove pairs before saving.
4. Select **Save comparison**. Choose a feature in the results table to inspect both original locations. Reopen the saved result through **Observations** on either map. The recorded A and B stay in their original order. **Private JSON** contains locations, source identities and the original picks. Store it with the field records. Client reports exclude it.

An east offset of +0.30 m means the feature lies 30 cm farther east in A. A single pair gives one local offset. Horizontal RMS combines the squared east and north differences across all pairs. Equal offsets can coexist with identical lengths.

If someone saves another observation while you are marking, the app checks whether the source records still match. Review the retained picks before saving again. If the maps changed or the library is unavailable, keep a copy with **Private draft JSON**. It records both map identities and the picks for manual recovery.

Two or more features also give distances between marks. A 10.20 m span in A and a 10.00 m span in B give a +2% change. Reversing the layers changes the denominator. Short spans amplify picking errors. Spans that share a point also share its errors. The app reports the observed differences without shifting, rotating or rescaling either map.

Both maps can agree and still lie in the wrong place. To evaluate position on the ground, use independent checkpoints with a documented survey reference. The [Mini 4 Pro example](VERIFICATION.md#two-mini-4-pro-maps-30-december-2026) shows both comparisons and their limits.

### Volumes and repeat surveys

1. Choose the appropriate surface for the observation date. Inspect the toe and avoid vehicles, standing water and vegetation. For absolute volume, use a defensible base and record how it was chosen.
2. For change, use two distinct, overlapping surfaces of the same type in a common frame with a declared realization and compatible heights. Check registration in several unchanged areas. Save an unchanged patch outside the change polygon with at least four fully covered cells.
3. Set a defensible minimum difference from independent evidence and the job's requirements. Investigate if the stable patch RMS exceeds it. Never raise a threshold merely to get past a warning. The app does not subtract an estimated alignment shift.
4. Inspect the signed change map, missing cells, sampled area and sensitivity. For each later cell center strictly inside the polygon, ODP uses the containing earlier cell. It applies the band scale, offset and height units. Masks and missing values remain absent. It sums only differences exceeding the threshold in magnitude. The exported difference TIFF contains the **raw signed differences before thresholding** in meters.
5. Check the net result and separate gain and loss. **Height error to test** is optional. It multiplies an assumed height offset by the sampled area to show how much the volume would shift. It is a scenario, not a confidence interval. Reports say when it was not tested. Density and unit price apply to positive volume. Document material state, density source, currency and scope. US equivalents use international feet, acres, cubic yards and short tons. Native survey coordinates keep their own units.

### Evaluate the delivered surface

Open **Checks** on the original product. For each withheld ID, mark the visible center or record why it is missing. Declare independence only if the points stayed out of adjustment and tuning. For a height check the app samples at the **surveyed XY**, even when the corresponding image target is obscured. Verify each point represents the intended surface. Reference heights and surface heights need compatible definitions.

Signed offsets are map minus reference. The horizontal root mean square error is the square root of the mean of squared east plus squared north offsets. Vertical RMSE uses signed height offsets squared. Bias is the signed mean. The app keeps separate sample counts, maximum error and omissions. Per-point limits flag observations without removing them from the statistics. These results include reference and identification error. They cannot establish a whole-site accuracy class from a few convenient points.

Use **private references** for exploratory offsets without an independence declaration. Such records stay out of client checkpoint selections. If observations influenced an adjustment, obtain a fresh set of withheld points for evaluation.

## Prepare a client delivery

1. Select the final map. Open **Deliver**. Include only the measurements and check record the client needs. Keep supporting stable areas with change quantities. Read all warning text.
2. Write a title, findings and limitations in terms the recipient can use. Include date, intended use, known gaps, assumptions, evidence and excluded uses. Confirm the client, map and site.
3. Review the file list. The HTML report and JSON record carry the selected results. Measurements can add CSV and a GeoPackage. Profiles and checkpoints have separate tables. Optional components include an offline interactive viewer, an earlier view, signed difference grids and the original GeoTIFF. Inspect the TIFF and embedded tags before including it.
4. Preview the report, then build the reviewed ZIP. Extract it to a separate folder, verify checksums, open the report, test the viewer without networking and check any geospatial files in GIS. Print the HTML report to PDF if needed. The viewer is a bounded presentation of the selected observations. Use source products for further measurements.

Locations, image content, point IDs, entered text, reviewer details and selected file metadata can identify a site or organization. Review all files before sending them. ODP never sends a delivery. The **Private record** report, audit packet, engine logs and archives in **Results** can contain original filenames, locations and a linked flight plan. Keep those under access control.

## Storage and recovery

### Capture folders and drives

Open **New captures save to** in **Process**. Choose a folder, then select **Use this folder**. ODP creates `OpenDronePlanner captures` inside it with a small marker file. Keep the marker with the captures. The app uses it to recognize the library if the drive letter changes, and to avoid writing to a different drive at the same path. To reopen a library, add its folder again.

Captures on a disconnected drive are hidden until it returns. If the chosen folder is missing, ODP will not create new captures anywhere else. **Remove from list** changes only the list. It leaves every file in place. Use a library from one computer at a time. A backup copy of a connected library cannot be added beside it.

To move a capture, open **Media**, choose a folder under **Move this capture to** and select **Move capture**. Between drives, ODP copies each file, reads it back and compares checksums. It removes the earlier copy last. If a file is in use, the space is short or a comparison fails, the original stays where it was. Keep the drive connected until the app reports the new location.

If the app reports that files may remain, the new folder is active. If it reports **Move incomplete**, keep both folders and check the paths in the message before reopening the capture. Reconnect any missing drive. A previous move can leave files in `.odp-moving` on the destination or `.odp-moved` on the source. The app stops before reusing that folder. Back it up outside the library and verify the originals, maps and project records before clearing it.

To delete a capture, open **Media** and select **Delete capture**. This moves the capture to **Deleted captures** on the same drive. It still uses space. Finish any import first. After an abandoned upload, wait 30 seconds. If the app cannot confirm a run has stopped, start the engine and check the run.

Open **Deleted captures** in **Process**. Check the folder, dates and ID. Choose **Restore** to put the capture back or **Erase** to remove it permanently. Back up anything you need first. When the engine is running, the app checks the recorded tasks before removing their Docker copies. Reconnect all listed drives so it can check for shared tasks. If the engine is stopped or the record is unreadable, the confirmation warns that Docker copies may stay behind.

If the app finds a folder from an older test build, choose **Identify older folder** to give that copy a unique ID. The original deletion date stays unknown. Check the folder by hand if the record cannot be read.

WebODM can take time to remove a run. The app checks the project and task, then waits for the task to disappear. If engine cleanup fails, some outputs may already be gone. Check the runs before trying again. If you see **Erase not finished**, the capture may be incomplete. Close open files and check permissions and links. Choose **Retry erase** to finish. Opening the list never erases files.

If an original is lost or damaged, choose the same file again in **Media**. ODP restores it only when the bytes match the checksum recorded at import.

Reconstruction also uses the drive that holds Docker's data. On Windows that is normally the system drive, even when captures are elsewhere. WebODM and the processing node each keep a copy of the selected files there, and working files need more. ODP asks you to confirm when free space is less than two copies plus 5 GB. That is a warning level. It does not predict how much a reconstruction will use.

Each run also leaves photos and outputs inside Docker. Save the maps you need in **Analyze** or download them, then use **Remove engine copy** in **Results**. The originals, settings and saved maps remain in the capture. ODP also clears WebODM's temporary upload copies when nothing is processing. Docker can reuse the space for later runs. On Windows the drive may not show more free space, because Docker's disk file keeps its size.

The app owns Compose project `odp-processing`. Its worker accepts one task at a time. Large sites may need a different processing configuration. Allow space for media copies, Docker volumes, intermediate products, analysis snapshots and exports. Keep at least one independent backup.

- Back up the complete ODP data directory, any added capture folders and the dedicated Docker volumes in a consistent stopped state. Keep settings and generated credentials private. A delivery ZIP is not a recoverable project backup.
- After an interrupted session, start the engine to reconnect. Check tasks created in full WebODM as well. Finish or cancel active jobs before stopping services. Never delete volumes to resolve a startup error.
- Close the desktop normally. No ODP login service is installed. The separate browser development server requires an explicit stop.
- `--offline` disables physical controller operations. `ODP_LOCAL_MAPS=1` locks the planner to local maps. Neither setting disables Docker, upstream downloads or all external WebODM services.
