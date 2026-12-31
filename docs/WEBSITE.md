# Browser planner and downloads

[OpenDronePlanner](https://opendroneplanner.vercel.app/) works without an account. The free [desktop installers](https://opendroneplanner.vercel.app/#downloads) add aircraft files, local photogrammetry, control checks and delivery.

## Start in a browser

1. Open the [survey planner](https://opendroneplanner.vercel.app/#plan). Enter dimensions or use **Draw on map** to enter coordinates. **Import outline** accepts one WGS 84 GeoJSON polygon, with longitude first and a closed outer ring. Use the desktop planner for holes, exclusions, corridors or sites beyond the 5 km limit.
2. Pick a camera mode and estimate height over level ground. Inspect the frame, photo spacing, overlap, target size and motion. Timed capture and stop-and-shoot waypoints have different timing requirements. The browser omits turns, transit, hovering, takeoff and return.
3. Use **Export** to print the estimates or download a web backup. Reopen a `.odp-web.json` backup with **Saved drafts → Open draft file**.
4. With a geographic outline, choose **Download desktop project**. Open the `.odp.json` copy in the desktop planner. It contains a boundary and settings. Set takeoff, check the height reference and terrain, and generate the route. Connecting turns around complex boundaries can take the route past the desktop waypoint limit. Split it if needed. Check the aircraft profile and route independently in DJI Fly.

Try [flight rehearsal](https://opendroneplanner.vercel.app/#practice), [two-date measurements](https://opendroneplanner.vercel.app/#measure) or [phone scatter](https://opendroneplanner.vercel.app/#phone). These exercises run in the browser. The [phone logger](https://opendroneplanner.vercel.app/logger.html) requires HTTPS and permission. Save the CSV before leaving the page. Phone readings can share a position error even after a long average. Use them for scouting.

## Saving and privacy

- **This device** uses IndexedDB in this browser profile. Other people with access to the profile can open the sketches. Clearing site data can remove them. Keep a separate backup.
- **Account** uses a username and password. Choose a unique password of at least 12 characters and store it securely. There is no email recovery. Reloading or closing the tab ends sign-in in that tab. Only **Save to account** sends the draft name, settings, dimensions and any exact boundary to Supabase in the western US. Each account has 50 draft slots. If another device changed the same sketch, open the latest copy or save a new one.
- Delete individual online drafts under **Saved drafts**. Account deletion requires a fresh password check and removes that account and its sketches. Downloaded files, local copies and provider backups have separate lifetimes.
- Vercel serves the site and receives normal request metadata. **Load street map** requests tiles from OpenStreetMap and discloses the area in view. The logger has a separate policy preventing outgoing data connections. Device location services may use network signals. Keep private site data off shared computers.
- The website does not expose the desktop service, controller, engine, photos, phone files or local projects. Web and desktop copies do not synchronize automatically.

## Build and check

Use Node 22.18 or newer and the desktop Python environment. From the root, run the following commands. On Windows use `.venv\Scripts\python.exe`.

```sh
npm ci
npm run build
npm run site:build
npm run site:test
.venv/bin/python -B -m unittest discover -s website/tests -p '*_parity.py' -v
```

An unconfigured build supports device saves and file exports. For a hosted build, set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` together in the build process. These values are public. Never provide a database password, service role or admin key to the frontend. Set `ODP_PRODUCTION=1` for this project's production build to reject the wrong destination.

The dedicated Supabase project uses the migration in `website/supabase/migrations`. Apply it before enabling the signup hook in `website/supabase/config.toml`. Verify the linked project before any change. The hook restricts signup to internal, non-deliverable username aliases. Row-level security isolates owners and database rules bound the schema, slots and revisions. `website/tests/hosted_accounts.py` is a separate opt-in test for the project operator. It creates and removes disposable synthetic accounts and should never be run against another application.

## Publish the static site

`website/vite.config.ts` pins the published installer version separately from development builds. Change it only after checking all six release assets. Run the build again and inspect `website/build/manifest.json`. Deploy the listed files from `website/dist` to the dedicated OpenDronePlanner project in Vercel, including the generated `vercel.json` routing and header configuration. The repository root, Supabase CLI directories and private application data are never deployment inputs.

Use the production alias to check the release links, file hashes, account workflow and logger permissions. The configuration file itself is consumed by Vercel. All other files should match their manifest hashes. A GitHub push runs the credential-free tests. Publishing the verified static files is a separate action.
