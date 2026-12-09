# Targeted acceptance correction verification

This correction starts from `b1284cced98ce11b20fd35a435162e61d0bdbcf6` in the independent Project K MySQL repository. `v1.0.0-local.1` remains the original stable local release. The master acceptance matrix tracks complete local behavior separately from V12 visual fidelity, broad geographic coverage and hosted infrastructure. [Final acceptance matrix](FINAL_ACCEPTANCE_MATRIX.md)

## API response validation

Eight success contracts publish explicit schemas and validate the actual response in FastAPI. Nested models cover coordinate and bounds arrays, road items, route geometry and maneuvers, history status and summaries, observations and pagination, inference readiness and class mapping, and prediction score arrays. The Citizen, ML and Government CRUD OpenAPI operations also document their existing HTTP error envelopes.

| Endpoint | Response model |
| --- | --- |
| GET `/api/v1/catalog/states` | `CatalogStates` |
| GET `/api/v1/catalog/cities` | `CatalogCities` |
| GET `/api/v1/catalog/locations` | `CatalogLocations` |
| POST `/api/v1/routes/compare` | `RouteComparison` |
| GET `/api/v1/routes/{route_id}/observations` | `RouteObservations` |
| GET `/api/v1/map/roads` | `RoadGeometry` |
| GET `/api/v1/ml/model` | `ModelStatus` |
| POST `/api/v1/ml/predict` | `ModelPrediction` |

The tests check actual OpenAPI references, coordinate array lengths and ranges, historical status alternatives, probability length and bounds, and the existing HTTP 422 error shape. Negative tests make handlers return a malformed nested coordinate or an invalid model status. FastAPI raises a response validation failure before serving either as a success. The browser and API integration suites exercise actual MySQL-backed payloads. [API contracts](API_CONTRACTS.md) · [Response models](../backend/api/response_models.py) · [Tests](../tests/test_response_models.py)

## Swagger CRUD

Chromium opened the actual development `/docs` UI on a protected loopback server, expanded each operation and clicked **Try it out** and **Execute**. The test used two labelled QA fixtures in `project_k_mysql_demo`. The code verifies responses in the Swagger page and reconciles each successful mutation with its MySQL record, entity version, matching dataset revision, and append-only audit event with previous and updated values. The isolated fixture teardown removes the two test records and their test audit/revision rows after verification. [Swagger test](../tests/test_swagger_crud.py)

| Sequence | Result | Browser evidence |
| --- | --- | --- |
| Accident POST, list/detail GET | 201, 200, 200. Created S1 with version 1 and confirmed it appeared in MySQL-backed reads. | [POST](browser-verification/targeted-corrections/swagger/01-post-accidents.png) · [List](browser-verification/targeted-corrections/swagger/02-get-accidents.png) · [Detail](browser-verification/targeted-corrections/swagger/03-get-accidents-detail.png) |
| Accident PUT and PATCH | 200 each. Full replace changed S1 to S2 at version 2. Patch changed it to S3 at version 3. | [PUT](browser-verification/targeted-corrections/swagger/04-put-accidents-detail.png) · [PATCH](browser-verification/targeted-corrections/swagger/05-patch-accidents-detail.png) |
| Accident DELETE and subsequent GET | 200 then 404. The row remained in MySQL with a deletion timestamp and version 4. | [DELETE](browser-verification/targeted-corrections/swagger/06-delete-accidents-detail.png) · [Inactive detail](browser-verification/targeted-corrections/swagger/07-get-accidents-detail.png) |
| Location POST, list/detail GET | 201, 200, 200. Created and inspected an active location at version 1. | [POST](browser-verification/targeted-corrections/swagger/08-post-locations.png) · [List](browser-verification/targeted-corrections/swagger/09-get-locations.png) · [Detail](browser-verification/targeted-corrections/swagger/10-get-locations-detail.png) |
| Location PATCH, DELETE and subsequent GET | 200, 200, 404. Rename advanced to version 2 and deactivation persisted at version 3. | [PATCH](browser-verification/targeted-corrections/swagger/11-patch-locations-detail.png) · [DELETE](browser-verification/targeted-corrections/swagger/12-delete-locations-detail.png) · [Inactive detail](browser-verification/targeted-corrections/swagger/13-get-locations-detail.png) |
| Read-only profile | All seven mutation methods returned 403 `dataset_writes_disabled`. Audit status and dataset revision were unchanged. | [Accident denial](browser-verification/targeted-corrections/swagger/14-post-accidents.png) · [Location denial](browser-verification/targeted-corrections/swagger/20-delete-locations-detail.png) |

The complete transaction and denial sequence, versions, revisions and actor kind are in the [Swagger verification receipt](browser-verification/targeted-corrections/swagger/swagger-results.json). Both Swagger profiles ran on loopback demonstration services. The read-only service used the demo reader and explicitly disabled writes. The existing full regression suite separately checks the default public runtime's MySQL grants. Swagger's standard CDN assets were available during the browser run.

## Playback and speech

Controlled-clock tests exercise the actual navigation module in Chromium. The test supplies a three-segment, two-turn polyline and compares positions and progress with explicit expected values. Samples at 0, 60, 120, 240, 360, 420 and 480 metres cover starts, midpoints, transitions and arrival. Pause and resume preserve the coordinate and progress after a five-second clock advance while paused.

An advisory at 300 metres is absent at 119.88 metres travelled and requested at exactly 120 metres, when it is 180 metres ahead. The following frame leaves the alert count at one. Tests also cover stale verification and a pending request from an earlier playback state. The navigation correction marks warnings as emitted only after the current playback has verified them. Pausing or resetting invalidates pending requests so an old request cannot emit speech or suppress an eligible warning after resume. [Precision and speech tests](../tests/test_navigation_precision.py)

Chromium intercepted calls to the browser's native speech object and confirmed construction of a real `SpeechSynthesisUtterance` with the advisory text. Disabled speech produced no call. Stop and reset cancelled queued speech, and a browser without speech support continued to display visual advisories. Headless Chromium provided no audible playback evidence.

### Manual audio verification

1. Use a desktop browser with system speech voices and audible output enabled. In Citizen, compare Chicago's North/Clybourn to Quincy around noon local time.
2. Select a route with historical observations, enable **Speak historical advisories**, then start. Confirm audio accompanies a newly displayed historical advisory.
3. Stop or reset during an utterance and confirm it ends. Restart with speech disabled and confirm advisories are visible without audio.

## Visual comparison

The live V12 Citizen and Government pages were inspected at both viewport sizes. Chicago route cards loaded for both Citizen sizes. The Government Chicago dashboard showed 3,037 observations on desktop and on the mobile retry, with Combined mode selected. The pinned archived captures provided additional reference context. The Citizen live V12 pair uses the original historical reference coordinates. The native before/after captures use the same validated North/Clybourn to Quincy pair and the same Chicago Combined heatmap. [Reference audit](REFERENCE_AUDIT.md) · [V12 staging](https://project-k-v12-web-staging.onrender.com/)

| Portal | View | Before | After |
| --- | --- | --- | --- |
| Citizen | 1440 × 900 | [Viewport](browser-verification/targeted-corrections/before/citizen-1440.png) · [Full page](browser-verification/targeted-corrections/before/citizen-1440-full.png) | [Viewport](browser-verification/targeted-corrections/after/citizen-1440.png) · [Full page](browser-verification/targeted-corrections/after/citizen-1440-full.png) |
| Citizen | 390 × 844 | [Viewport](browser-verification/targeted-corrections/before/citizen-390.png) · [Map](browser-verification/targeted-corrections/before/citizen-390-map.png) | [Viewport](browser-verification/targeted-corrections/after/citizen-390.png) · [Map](browser-verification/targeted-corrections/after/citizen-390-map.png) |
| Government | 1440 × 900 | [Viewport](browser-verification/targeted-corrections/before/government-1440.png) · [Full page](browser-verification/targeted-corrections/before/government-1440-full.png) | [Viewport](browser-verification/targeted-corrections/after/government-1440.png) · [Full page](browser-verification/targeted-corrections/after/government-1440-full.png) |
| Government | 390 × 844 | [Viewport](browser-verification/targeted-corrections/before/government-390.png) · [Map](browser-verification/targeted-corrections/before/government-390-map.png) | [Viewport](browser-verification/targeted-corrections/after/government-390.png) · [Map](browser-verification/targeted-corrections/after/government-390-map.png) |

On desktop, the Government chart now sits beside the map. The Citizen map remains map-dominant while the form and navigation controls are more compact. At 390 px, measured Citizen map height grew from 350 to 412 px and Government grew from 352 to 414 px. Route cards have a stronger selected state and clearer distance and time. The map tools align to the top-right, and shaded legend groups remain visible below the maps. Road label contrast and spacing improved using the existing OpenStreetMap names. The existing Natural Earth highways, water and boundaries are easier to distinguish.

Remaining differences include the top navigation and visual styling, native Canvas rendering and the absence of V12's detailed building, park and minor street tile context. The corrected scope keeps the original route and severity palettes, uses the existing attributed OpenStreetMap and Natural Earth data, and remains geographically bounded. Criterion 5 remains partial. [Final visual comparison](FINAL_IMPLEMENTATION_REPORT.md#visual-comparison)

## Regression and integrity

The complete pytest run finished with **96 passed, 0 failed, 0 skipped** in **121.02 seconds**. This includes all 88 existing tests and eight targeted tests. Chromium checked both login-free portals, public write denial, protected MySQL updates, cross-portal refresh, and responsive behavior. The run emitted one existing Starlette/AnyIO deprecation warning. The Phase 5 fresh Docker report is used only for the earlier fresh installation and local TLS evidence. Runtime corrections are exercised by the new local API and browser runs.

| Integrity check | Verified result |
| --- | --- |
| Historical source and operational MySQL | All 200,000 CSV payloads, IDs and lifecycle fields matched. The pinned SQLite snapshot also matched imported geography, original severity and split. Counts remained 132,253 S1, 37,480 S2 and 30,267 S3. |
| Pilot road extracts | All three pinned PBF hashes, bounds, import provenance and expected graph counts verified. The stored graphs contain 1,195,739 nodes, 2,380,156 directed edges and 18,513 stored restrictions. |
| Routing catalogue | 112 live eligible locations remained available, with 38 in Los Angeles, 65 in Chicago and nine in Fort Collins. |
| Model artifacts and fitted history | All 127 original payload hashes matched. Both the operational and isolated demo MySQL lookups matched 699,918 rows with identical per-level digests and combined SHA-256 `85be21c200e885791e97158537c1a7bfbcec7121e0afbe612c6024ecd5e25d58`. |
| Model startup and canonical holdout | Startup returned cluster 5 and S3 (original severity 4), with zero probability difference. All 30,000 canonical IDs matched, with zero mismatches across 159 features, cluster assignments, both severity scales and 90,000 probability values. |

The integrity checks used the existing pinned history, graph and model assets. Demo writes were isolated and MySQL remained the only runtime database. [Data and model verifier](../scripts/verify_phase5.py) · [Parity methodology](ML_PARITY_REPORT.md)

## Remaining requirements

Independent hosting, hosted TLS and live private ingress remain unverified. Broader Citizen routing and final catalogue approval remain open. The original predictions NPZ remains unavailable. The approved reference replay remains the basis for numerical parity. Headless verification cannot establish actual spoken audio. The stable tag is retained, and no new patch tag is created while visual fidelity remains partial under the master acceptance matrix.
