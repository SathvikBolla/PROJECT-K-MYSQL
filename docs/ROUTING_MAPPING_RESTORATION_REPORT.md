# Routing and mapping restoration verification

**Restoration status PASS for the verified local scope.** The original master matrix remains **19 PASS, 1 PARTIAL** because the V12 visual shell and rendering treatment differ. This checkpoint retains the independent repository and `v1.0.0-local.1` release tag. [Acceptance matrix](FINAL_ACCEPTANCE_MATRIX.md)

## Stack and providers

The frontend remains HTML5, CSS3 and vanilla JavaScript with Fetch, Canvas and SVG. The pinned Leaflet 1.9.4 JavaScript and CSS are loaded directly without a build step. FastAPI on Python calls OSRM and the explicit place search adapter through HTTPX. MySQL is the only runtime database. The optional protected prediction uses the original verified Random Forest and K-Means artifacts.

The local demonstration uses FOSSGIS OSRM car routing, Nominatim-compatible explicit place search and standard OpenStreetMap raster tiles. FastAPI sends a named User-Agent. Public route and search adapters each have one in-flight request, one new start per second at most and a host-local shared budget across the two listeners. Automated provider tests use controlled fixtures. The live route checks were limited to the named, documented journeys below. Tile tests also used fixtures except for ordinary final viewport captures. [FOSSGIS policy](https://routing.openstreetmap.de/about.html) · [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) · [Tile policy](https://operations.osmfoundation.org/policies/tiles/) · [Leaflet hashes](https://leafletjs.com/download)

## Selection and live route coverage

The 49 state/DC codes and 9,265 named cities were reconciled on both local listeners. Every named city can serve as a geographical search context. An online route depends on a genuine endpoint pair and the provider's actual coverage. Place searches are user-triggered, constrained by MySQL city and state, and return a temporary source-linked result. The 112 proven permanent pilot locations remain available. Search results never become permanent catalogue entries.

The live OSRM checks accepted `alternatives=2`, full GeoJSON, genuine steps, and bounded snaps. They used the explicitly named landmarks and stations below, with exact OSM or catalogue source IDs and coordinates in the accompanying receipt. Each route cell shows distance, estimated duration and counts ordered S1/S2/S3/Unknown. Every row used **OSRM · FOSSGIS**. Chromium rendered every captured live geometry. Chicago and San Francisco were also viewed with real raster tiles. [Live route receipt](browser-verification/routing-restoration/live-routes.json) · [Browser receipt](browser-verification/routing-restoration/browser-results.json)

| State and city | Actual pickup and destination | Endpoints | Routes | Each route, distance / duration / class counts | Browser verification |
| --- | --- | --- | ---: | --- | --- |
| AZ · Phoenix | Phoenix City Hall → Phoenix Convention Center | OSM via Nominatim | 1 | 1,083.9 m / 177.7 s / 1/0/0/0 | Captured geometry and controlled tiles |
| CA · Los Angeles | Pershing Square → 7th Street/Metro Center | Verified MySQL locations | 2 | 1,022.0 m / 83.2 s / 0/0/0/0<br>1,038.6 m / 91.6 s / 1/0/0/0 | Captured geometry and controlled tiles |
| CA · San Francisco | Ferry Building → San Francisco City Hall | OSM via Nominatim | 2 | 4,254.8 m / 543.3 s / 0/0/1/0<br>4,392.1 m / 575.3 s / 2/0/0/0 | Live tiles and captured geometry |
| CO · Fort Collins | City Park → Mountain & Howes | Verified MySQL locations | 1 | 2,193.4 m / 260.5 s / 0/0/0/0 | Captured geometry and controlled tiles |
| FL · Miami | Adrienne Arsht Center → Bayfront Park | OSM via Nominatim | 1 | 2,249.4 m / 293.6 s / 3/1/1/0 | Captured geometry and controlled tiles |
| IL · Chicago | North/Clybourn → Quincy | Verified MySQL locations | 1 | 4,542.5 m / 412.9 s / 2/0/0/0 | Live tiles and captured geometry |
| MA · Boston | Boston City Hall → South Station | OSM via Nominatim | 2 | 2,126.7 m / 329.0 s / 3/0/1/0<br>2,233.3 m / 338.4 s / 3/0/1/0 | Captured geometry and controlled tiles |
| NY · New York | Grand Central Terminal → 34th Street–Penn Station | OSM via Nominatim | 2 | 2,319.7 m / 289.1 s / 0/0/0/0<br>2,319.5 m / 314.4 s / 1/0/0/0 | Captured geometry and controlled tiles |
| TX · Houston | Houston City Hall → Toyota Center | OSM via Nominatim | 2 | 1,970.9 m / 231.3 s / 0/0/0/0<br>2,068.3 m / 231.7 s / 0/0/0/0 | Captured geometry and controlled tiles |
| WA · Seattle | Westlake → Seattle City Hall | OSM via Nominatim | 2 | 1,302.9 m / 183.6 s / 5/0/2/0<br>1,516.8 m / 210.3 s / 5/1/2/0 | Captured geometry and controlled tiles |

Miami's first proposed MiamiCentral search returned no city-verified result. The second pair succeeded. The checks establish individual journeys, including both single-route responses and routes with zero matching historical observations. The OSRM road profile uses estimated speeds, with no departure-dependent restrictions or live traffic support in the configured service.

## Historical evidence, navigation and Government CRUD

Native and OSRM polylines use the original 50 m spherical segment match and stable record deduplication. Indexed windows reuse the entire validated route and preserve the cumulative along-route coordinate. Evidence remains partial when an explicit query, candidate or geometry budget is exceeded. Routes remain available in that state. The route cache expires after 30 minutes or bounded eviction. Subsequent revisions recalculate evidence against cached geometry while it remains present. [Routing engine](ROUTING_ENGINE.md) · [Automated provider and evidence tests](../tests/test_online_routing.py)

The isolated Chicago MySQL scenario reused the precise captured OSRM line. The route kept two S1 observations at baseline, then gained one S3 fixture. Changing that fixture to S2 moved one class count without changing the total. Moving it outside the route corridor removed its route contribution and kept the city total at 3,038. Soft deletion returned the city total to 3,037. The route ID and geometry were identical throughout, an old revision was rejected, and the scenario made zero outbound route requests. Existing full-suite browser tests cover cross-tab Government-to-Citizen refresh, audit and CRUD, including Swagger. [OSRM CRUD receipt](browser-verification/routing-restoration/live-crud.json)

Chromium exercised playback on normalized online geometry at all three viewports through deterministic browser fixtures. Existing controlled-clock tests still verify 180 m advisory timing, pause/resume, duplicate suppression and stale evidence. Audible speech retains the manual verification boundary. Offline outage fallback and native pilot geometry remain verified independently. [Browser tests](../tests/test_leaflet_browser.py) · [Speech verification](TARGETED_CORRECTION_VERIFICATION.md#manual-audio-verification)

The Leaflet map and screen-aligned Canvas overlays share Web Mercator. Government density, independent severity layers and zoom-dependent Combined mode still use actual MySQL cell aggregates and do not call OSRM. Tile errors preserve maps with available native road or Natural Earth context and keep analytical overlays usable.

## Validation and protected access

The pre-change suite passed 96 tests in 117.96 seconds. The final suite passed **115 tests, zero failures and zero skips** in **122.29 seconds**, with one existing Starlette/AnyIO deprecation warning. The expanded tests include alternatives, no-route, malformed geometry, invalid metrics, source/snap validation, duplicate alternatives, upstream timeout/429/outage, request pacing, eligibility and Leaflet at desktop, mobile and tablet.

Both ports served both login-free portals and passed MySQL readiness. Port 8018 used disabled writes and denied a Government POST. Port 8019 allowed the protected demo policy and the verified model startup fixture. Provider base URLs are server configuration. Clients submit scoped place IDs, and outbound redirects are disabled. The app bounds response bytes, elapsed upstream work, concurrency, cache entries and body sizes. Outbound payloads contain routing coordinates or the explicit place query and geographical context. [Listener receipt](browser-verification/routing-restoration/listeners.json) · [API contracts](API_CONTRACTS.md)

Operational checks matched **200,000 original records**, including CSV payloads, source IDs, lifecycle and pinned source geography, with **132,253 S1**, **37,480 S2**, **30,267 S3** and **0 Unknown**. The three original extracts retained **1,195,739 nodes**, **2,380,156 directed edges** and the **112 active proven locations**. The check verified all **127 artifact hashes**, **120 estimators** and **159 features**. The operational and protected demo fitted-history digests matched all **699,918 rows per schema**. Startup matched cluster 5 and original severity 4. The approved replay matched all **30,000 records** with zero feature, class or group mismatches and zero probability difference. The fresh Docker and TLS checks cited by the unified verifier are prior release evidence. [Reconciliation verifier](../scripts/verify_phase5.py) · [Model parity methodology](ML_PARITY_REPORT.md)

## Performance

| Measurement | Observed |
| --- | --- |
| Live OSRM, including outbound HTTP and validation | 802.3 ms median, 557.3–2,145.0 ms range |
| Live place search, including outbound HTTP and validation | 840.0 ms median, 529.8–1,329.1 ms range |
| Complete live comparison against local MySQL | 864.8 ms median, 598.5–2,197.1 ms range |
| Local historical evidence calculation in live comparisons | 20.9 ms median, 18.4–64.0 ms range |
| Chromium Chicago route request through ready cards, cached geometry | 116.2 ms median, 110.7–119.6 ms range |
| Additional wait for visible Citizen tiles after route cards | 12.0 ms median, 6.2–859.4 ms range |
| Government navigation, city load and Combined interaction | 601.5 ms median, 587.0–1,083.4 ms range |
| Offline Chicago comparison | 1,490.2 ms, observed cold graph load |
| Sampled listener RSS | 71.9 MiB public, 426.1 MiB model-ready protected |
| Protected peak RSS after model, native comparison and online-revision scenario | 525.2 MiB |

These are local and limited live samples. The browser measurements depend on viewport and browser tile cache state. The live provider measurements include provider latency, while evidence time and cached browser scenarios capture local work.

## Visual comparison

The before views ran from the archived `de9e46c` checkpoint. The after views use Chicago live OSRM geometry and Combined Government analytics over actual Leaflet street tiles. All captures have exact requested viewport dimensions. The V12 source and archived staging captures show the corresponding OSM background, road and layer styling. Building detail, parks, street labels and water are visible again with the configured map service. The current top navigation, chart typography and quantitative heatmap overlays have their own styling. [Pinned reference audit](REFERENCE_AUDIT.md) · [Nonpilot San Francisco map](browser-verification/routing-restoration/after/san-francisco-1440.jpg)

| Viewport | Citizen | Government |
| --- | --- | --- |
| 1440 × 900 | [Before](browser-verification/routing-restoration/before/citizen-1440.jpg) · [After](browser-verification/routing-restoration/after/citizen-1440.jpg) | [Before](browser-verification/routing-restoration/before/government-1440.jpg) · [After](browser-verification/routing-restoration/after/government-1440.jpg) |
| 390 × 844 | [Before](browser-verification/routing-restoration/before/citizen-390.jpg) · [After](browser-verification/routing-restoration/after/citizen-390.jpg) | [Before](browser-verification/routing-restoration/before/government-390.jpg) · [After](browser-verification/routing-restoration/after/government-390.jpg) |
| 768 × 1024 | [Before](browser-verification/routing-restoration/before/citizen-768.jpg) · [After](browser-verification/routing-restoration/after/citizen-768.jpg) | [Before](browser-verification/routing-restoration/before/government-768.jpg) · [After](browser-verification/routing-restoration/after/government-768.jpg) |

## Exact local startup

Use the existing populated MySQL server and the separate protected demo schema. Activate the Python 3.13 environment at the repository root and set provider options independently in each terminal.

```sh
source .venv-phase4/bin/activate
export PK_OSRM_URL=https://routing.openstreetmap.de/routed-car
export PK_OSRM_PROFILE=driving
export PK_PLACE_SEARCH_URL=https://nominatim.openstreetmap.org
export PK_TILE_URL='https://tile.openstreetmap.org/{z}/{x}/{y}.png'
```

Read-only on port 8018.

```sh
PK_ENV=development PK_WRITE_MODE=disabled PK_ML_ENABLED=0 \
  python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8018
```

Protected on port 8019, after configuring the demo env and locating the verified frozen artifacts.

```sh
set -a
source .env.phase3-demo
set +a
PK_ML_ENABLED=1 PK_ML_ARTIFACTS=/path/to/verified/V12/data/artifacts \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8019
```

Use the read-only instance for browsing. Use the protected loopback profile for demonstration mutations. Remove the three optional provider URLs for a no-internet native pilot demonstration. [Deployment configuration](DEPLOYMENT_GUIDE.md#online-provider-configuration) · [Demo walkthrough](DEMONSTRATION_GUIDE.md)

## Remaining limitations

Provider coverage remains unverified outside the named samples. The public endpoints are best-effort and intended for low-volume use. Separate production hosts require a coordinated provider policy and budget. Wider routing availability depends on genuine endpoints, and offshore or unsupported routes return bounded failures. Hosted HTTPS, independent hosting and actual private ingress were outside this iteration. The original archived prediction NPZ remains unavailable, with the approved independent replay continuing to satisfy numerical parity.
