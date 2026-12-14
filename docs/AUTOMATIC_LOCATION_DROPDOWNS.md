# Automatic Citizen pickup and destination choices

Selecting a city loads both dropdowns from the same MySQL catalogue. Each starts with an empty selection so the user chooses the endpoints. Place search and map pins are optional.

This document records the nationwide import baseline. The follow-up audit of the 465 localities with fewer than two options and the reviewed supplement are documented separately. [Citizen road-choice gap audit](CITIZEN_ROAD_GAPS.md)

## Cause and V12 reference

The previous Citizen form called the geography endpoint without historical mode. That response contained active saved locations only. The separate checkbox triggered a second request for historical coordinates. Cities without saved places therefore started with empty dropdowns, even when their accident history contained exact positions.

V12 loaded its location catalogue on every state and city change, grouped observations by the exact source latitude and longitude, ordered by frequency and coordinate, and reused the resulting list in both controls. Its route explorer posted the selected geographic coordinates and cleared selections on a scope change. Project K reproduces that flow against MySQL and adds identified road points in areas with little or no history. [V12 handoff](https://github.com/SathvikBolla/PROJECT-K-PS17/blob/feature/v12-record-heatmap-acceptance/docs/CITIZEN_LOCATION_CATALOGUE_HANDOFF.md) · [V12 location service](https://github.com/SathvikBolla/PROJECT-K-PS17/blob/feature/v12-record-heatmap-acceptance/frontend/src/services/locationCatalogue.js) · [V12 controls](https://github.com/SathvikBolla/PROJECT-K-PS17/blob/feature/v12-record-heatmap-acceptance/frontend/src/components/DatasetLocationSelect.jsx) · [V12 backend](https://github.com/SathvikBolla/PROJECT-K-PS17/blob/feature/v12-record-heatmap-acceptance/backend/history_sqlite.py) · [V12 journey workflow](https://github.com/SathvikBolla/PROJECT-K-PS17/blob/feature/v12-record-heatmap-acceptance/frontend/src/pages/RouteExplorer.jsx)

## Sources and validation

| Source | How a choice is obtained |
| --- | --- |
| Active MySQL saved place | Original name, coordinates, numeric ID and origin metadata. Changes still flow through Government dataset revisions. |
| Historical MySQL observation | Exact unrounded coordinates from active original observations, grouped within the selected state and linked city identities. Up to 50 distinct points ranked by frequency and coordinate. They are labelled **Historical reference point**. |
| Mapped road point | An original vertex from a public US Census 2025 TIGER/Line secondary road or local street. The label includes the mapped road name where the archive supplies one. Its source gives the archive and Census linear feature ID. |

Mapped road points are prioritized inside an available Census place or subdivision boundary. Where boundaries are absent or provide few candidates, the importer uses real road vertices within 2.2 km of the locality point and labels them as nearby. The coordinate grid selects existing vertices and preserves their numerical values. It favors choices separated by about 75 m and stores up to 18 mapped road points per locality. The import excludes primary limited-access, private, pedestrian, ramp and trail classes outside the two selected TIGER road types. TIGER road classification describes the source geometry. The driving provider verifies road snapping and connectivity for the actual chosen pair. [TIGER/Line data](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html) · [Road classification](https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2025/TGRSHP2025_TechDoc_Ch4.pdf) · [Census boundaries](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.2025.html)

The default endpoint deduplicates exact coordinate pairs across sources, preferring a saved identity, then historical provenance for a coincident point. Both dropdowns receive the first page. **Load more locations** retrieves the next page where available. The server resolves saved, historical and mapped identifiers against the selected city and state before routing. The browser cancels in-flight choices and pages on a city change. The historical ID includes the true coordinate pair and selected city. Road IDs use the state and original road coordinates. Date and time controls and the older offline fallback remain available.

The road data is downloaded and processed in batches outside the browser. Migration 009 adds the road-point catalogue, per-locality choices and archive hashes to MySQL. The application reads these tables with existing SELECT-only credentials. A geography import does not reach a public geocoder or a routing service. Public OSRM receives only individually requested journeys. [Provider policy](https://routing.openstreetmap.de/about.html)

## Provision the data

This is a one-time application setup step for operators. The current local public and demo databases use the installed data. An existing deployment with the geography already imported can run the following from the repository root.

```sh
python -m pip install -r requirements-geography.txt
python -m scripts.fetch_citizen_road_sources --local-streets
python -m scripts.import_citizen_roads --demo
python -m scripts.audit_citizen_locations --report data/automatic-coverage.json
```

The downloader caches the official ZIPs under the ignored `data/us-road-points` directory. Keep the cached files for subsequent deployments and traceability. The importer verifies each ZIP can be opened and records the SHA-256 of every road-source archive per state. Omit `--demo` when provisioning only the ordinary schema. A state import replaces only that state's derived road choices within a transaction. The source data and original road-network graphs are separate.

## Browser and OSRM verification

Desktop and mobile Chromium selected state, city and two dropdown choices and successfully opened Leaflet routes and historical evidence. The browser used no place search, map selection, coordinate entry or reference checkbox for these journeys. Coordinate identity was checked against the API response before and after the route request. Candidate pairs and the additional city cohort were sampled with a fixed seed. [Raw journeys and browser evidence](browser-verification/automatic-location-dropdowns/live-journeys.json)

## Final coverage audit

The operational and demo MySQL audits matched. They include all 51 state/DC scopes, all 3,144 county street archives and 51 state secondary-road archives.

| Measure | Result |
| --- | ---: |
| Selectable localities | 183,488 |
| Localities with at least one choice | 183,038 |
| Localities with at least two distinct choices | 183,023 |
| Localities with at least ten choices | 182,895 |
| Localities with fewer than two choices | 465 |
| City-and-point choices after exact deduplication | 3,363,755 |
| Distinct coordinate pairs across all cities | 3,226,762 |

450 localities have zero choices and 15 have one. Those entries have insufficient saved, historical or suitable road data in the selected locality or its nearby search radius. The portal displays the available choices and a short explanation in those cases. The audit measures candidate availability. Live routing depends on the endpoint pair and the driving provider. [Operational audit](browser-verification/automatic-location-dropdowns/coverage-public.json) · [Demo audit](browser-verification/automatic-location-dropdowns/coverage-demo.json)

## Live route receipts

Six representative localities and three additional seeded state/city selections returned live FOSSGIS OSRM routes. All 18 chosen coordinates matched the original observation or an exact TIGER/Line source vertex. Desktop and mobile Chromium displayed their Leaflet maps and historical-evidence panels.

| Locality | Choices | Pickup latitude, longitude | Destination latitude, longitude | Verified route lengths |
| --- | ---: | --- | --- | --- |
| [Burlington, VT](browser-verification/automatic-location-dropdowns/vt-390.jpg) | 19 | Historical reference point (44.448320, -73.209220) | S Winooski Ave (44.477161, -73.211047) | 3,410.0 m |
| [Hilo, HI](browser-verification/automatic-location-dropdowns/hi-390.jpg) | 18 | Kamehameha Ave (19.723709, -155.084712) | Ululani St (19.72009, -155.08729) | 673.1 m |
| [Washington, DC](browser-verification/automatic-location-dropdowns/dc-390.jpg) | 68 | W Executive Ave NW (38.89639, -77.037989) | Ellipse Rd NW (38.894031, -77.034633) | 1,622.3 m |
| [Portland, OR](browser-verification/automatic-location-dropdowns/or-1440.jpg) | 68 | Historical reference point (45.580470, -122.543580) | SW Pine St (45.522395, -122.676807) | 23,537.3 m / 26,988.7 m |
| [Medora, ND](browser-verification/automatic-location-dropdowns/nd-1440.jpg) | 18 | Third St (46.911545, -103.524863) | 4th St (46.915741, -103.523053) | 1,084.8 m |
| [Ann Arbor, MI](browser-verification/automatic-location-dropdowns/mi-1440.jpg) | 68 | Cambridge Rd (42.271505, -83.724531) | Baldwin Ave (42.268718, -83.727141) | 466.2 m |
| [Pottawattamie Park, IN](browser-verification/automatic-location-dropdowns/in-1440.jpg) | 18 | N Marquette Trl (41.71939, -86.868969) | N Roeske Trl (41.720874, -86.865356) | 521.1 m |
| [Harriman, TN](browser-verification/automatic-location-dropdowns/tn-390.jpg) | 22 | Clinton St (35.932638, -84.550499) | W Carter Ave (35.933645, -84.554007) | 457.6 m |
| [Seattle, WA](browser-verification/automatic-location-dropdowns/wa-1440.jpg) | 68 | 4th Ave (47.607513, -122.334215) | 6th Ave (47.605587, -122.329388) | 768.2 m |

[Mobile dropdown screenshot](browser-verification/automatic-location-dropdowns/vt-390-dropdowns.jpg) · [Raw journey receipts](browser-verification/automatic-location-dropdowns/live-journeys.json) · [Source-coordinate checks](browser-verification/automatic-location-dropdowns/source-coordinate-checks.json)

## Regression and preserved data

All 126 tests passed, including the stale city request, fixed-size pages, exact ID scoping, ordinary route workflow, offline fallback, login-free access, protected writes and Government synchronization. The 200,000 original rows retained 132,253 S1, 37,480 S2, 30,267 S3 and zero Unknown. The complete operational road graphs retained 1,195,739 nodes and 2,380,156 edges. All 127 model artifact hashes and the 699,918 frozen rows in each schema matched. The 30,000-case parity replay returned zero differences. The verification reused the previous fresh Docker and TLS baseline. [Integrity receipt](browser-verification/automatic-location-dropdowns/integrity.json)
