# Final acceptance matrix

The matrix uses the latest nationwide Citizen coverage and mapping requirements alongside the original 20 master criteria. The original master remains **PARTIAL** for V12 visual fidelity. Separate coverage and hosting limits are below. [Traceability](REQUIREMENTS_TRACEABILITY.md) · [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)

## Master section 15

| # | Criterion | Status | Evidence or boundary |
| ---: | --- | --- | --- |
| 1 | Both portals work end to end | PASS | Browser runs cover online Citizen routes, offline pilots and Government analytics, with login-free public access and a separately protected local demo. |
| 2 | HTML, CSS and vanilla JavaScript frontend | PASS | Vanilla ES modules, Canvas/SVG and pinned Leaflet, enabled by the revised stack. |
| 3 | Python and FastAPI backend | PASS | FastAPI application and automated backend integration tests. |
| 4 | MySQL is the only runtime database | PASS | Runtime database readiness and grant checks, plus live inference using MySQL. SQLite use is confined to offline migration and reference verification. |
| 5 | Maps and core UI closely reproduce relevant V12 appearance | PARTIAL | Detailed tiles restore the original map context. The shell, controls and Canvas data overlays remain distinct. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md) |
| 6 | Alternative routes and route selection | PASS | Individual live OSRM checks returned one or two genuine routes. Chromium verified route selection with captured provider geometry. Native pilot alternatives remain tested. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md) |
| 7 | S1/S2/S3 historical markers near available routes | PASS | Full provider geometry passes the existing indexed 50 m corridor and per-route matching logic. Browser and MySQL integration cover observed evidence. |
| 8 | Per-route severity distributions | PASS | Verified counts, shares and observations per kilometre from each route's matches, including zero observations. |
| 9 | Navigation simulation | PASS | Controlled-clock tests cover coordinates, cumulative distance, stale evidence and 180 m advisories. Chromium verified playback with normalized OSRM geometry. |
| 10 | Government density, severity and combined heatmaps | PASS | Leaflet and georeferenced quantitative overlays render across viewport sizes, with Natural Earth fallback independent of OSRM. [Heatmap engine](HEATMAP_ENGINE.md) |
| 11 | Government accident create, read, update and delete | PASS | Actual Swagger Try it out and protected portal tests exercised all operations against the isolated demo, including replace, patch and soft deletion. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| 12 | Secure, persistent MySQL CRUD | PASS | Read and write grants, atomic revision and audit, restart persistence and rollback on audit failure. |
| 13 | Edits update relevant maps, heatmaps and statistics | PASS | Captured live Chicago OSRM geometry refreshed across create, severity, coordinate move and deletion, without an external routing request. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md) |
| 14 | Unauthorized parties cannot modify accident data | PASS | All seven Government mutations returned 403 through the read-only profile, with unchanged audit and revision. The public MySQL account retains SELECT-only grants. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| 15 | Immutable audit trail | PASS | Protected writer may append. Runtime roles cannot alter or delete entries. Transactions capture actor kind, revision and before/after values as applicable. |
| 16 | Existing fitted model reused only after compatibility and parity verification | PASS | 127 payloads and 699,918 fitted-history rows per provisioned schema reconciled. Exact numerical parity against the approved pinned independent replay on 30,000 cases. |
| 17 | Recorded and predicted severity remain separate | PASS | Actual S1 prediction left the manually selected S3 intact in the browser. Manual save and prediction independence were verified. |
| 18 | Five excluded Government modules remain absent | PASS | The portal has only its three approved sections. The regression suite checks the allowed surface. |
| 19 | Functional, integration, security, geographical and visual tests | PASS | The original and new tests passed, with separately recorded provider fixtures, live samples and browser comparison scope. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md) |
| 20 | Installation instructions, SQL schema, API documentation and implementation report | PASS | Includes the typed Citizen and ML OpenAPI contracts and the targeted verification record. [README](../README.md) · [SQL schema](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md) · [Implementation report](FINAL_IMPLEMENTATION_REPORT.md) |

## Additional requirements and verification boundaries

| Requirement | Status | Evidence or boundary |
| --- | --- | --- |
| Exact master specification review | COMPLETE | All 15 sections and 20 acceptance criteria are reconciled. The traceability document identifies the exact supplied file and checksum. [Traceability](REQUIREMENTS_TRACEABILITY.md) |
| Login-free Citizen and Government portals | PASS | Fresh browser and API checks used no credentials. The API publishes no portal authentication scheme. [Requirement updates](REQUIREMENT_UPDATES.md) |
| Individual Government authentication and attribution | SUPERSEDED | The later write policy uses deployment-level authorization and records anonymous actor kinds. Legacy user tables remain for historical references. [Write policy](GOVERNMENT_WRITE_POLICY.md) · [Database schema](DATABASE_SCHEMA.md) |
| Live V12 reference inspection (§2) | PARTIAL | The original reference audit and captures remain. The targeted live review populated Chicago route cards and the Government dashboard at both sizes. The timing of the initial reference inspection relative to early implementation remains unverified. [Reference audit](REFERENCE_AUDIT.md) · [Targeted correction verification](TARGETED_CORRECTION_VERIFICATION.md) |
| Independent repository | PASS | Implementation and release evidence belong to the private `PROJECT-K-MYSQL` repository. The original repository and deployment were treated as read-only references. [Reference audit](REFERENCE_AUDIT.md) |
| Independent hosted deployment | BLOCKED | No authorized independent hosted environment with suitable MySQL was available. Hosted service, persistent hosted MySQL, production HTTPS and actual private ingress remain unverified. [Deployment guide](DEPLOYMENT_GUIDE.md) |
| Accident and location synchronization | PASS | Real browser and MySQL checks cover CRUD, route and dashboard refresh, and location rename and deactivation. [Synchronization](DATASET_SYNCHRONIZATION.md) |
| Nationwide online eligibility | PASS | Actual MySQL returned 51 state/DC codes and 183,321 source-backed places. Controlled provider tests cover every source-backed ID and the browser offers search or map selection when saved places are absent. [Nationwide report](CITIZEN_NATIONWIDE_COVERAGE.md) |
| Automatic pickup and destination choices | VERIFIED WITH COVERAGE BOUNDARIES | City selection loads saved places, exact historical positions, and Census road points into both dropdowns. The coverage audit reports places with insufficient choices. Actual browser journeys routed without place search or map selection. [Automatic location evidence](AUTOMATIC_LOCATION_DROPDOWNS.md) |
| Individually checked routing geography | PASS | Five recorded live Chromium journeys on the current checkpoint. Three native offline graphs and 112 proven offline choices remain available. [Nationwide report](CITIZEN_NATIONWIDE_COVERAGE.md) |
| Individually verified online road coverage | SAMPLED | Five current live journeys establish actual routes only for their tested endpoint pairs. Provider coverage, connectivity and availability vary. [Nationwide report](CITIZEN_NATIONWIDE_COVERAGE.md) |
| Complete Government historical inventory | PASS | 200,000 observations, 49 state/DC codes, 9,265 named state–city pairs and seven unassigned-city observations. [Release verification](PHASE_5_VERIFICATION.json) |
| Archived original prediction NPZ | BLOCKED | The original file is unavailable. The independent numerical replay satisfies the approved parity gate under criterion 16. [Parity report](ML_PARITY_REPORT.md) |
| Citizen and ML response validation (§10) | PASS | All eight success schemas are explicit, and OpenAPI describes the existing error envelope. Runtime tests reject malformed nested route coordinates and invalid model status values. [Response model tests](../tests/test_response_models.py) · [API contracts](API_CONTRACTS.md) |
| Independent CRUD checks through Swagger (§6.6) | PASS | 13 protected operations including inactive read checks, plus seven public denials. Demo MySQL confirms versions, audit history and dataset revisions. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| Optional navigation speech (§4.7) | PARTIAL | Native speech request/cancel behavior and visual-only fallback passed. Actual audible output requires a manual check. [Speech procedure](TARGETED_CORRECTION_VERIFICATION.md#manual-audio-verification) |
| Detailed playback position checks (§13) | PASS | Controlled-clock and independently calculated assertions include the exact inclusive 180 m advisory boundary and rejection of stale playback evidence. [Precision tests](../tests/test_navigation_precision.py) |
| Fresh installation and local security verification | PASS at the original local release | Fresh dependencies, isolated MySQL, seven migrations, both container profiles, restart persistence and local HTTPS/MySQL TLS were previously verified. Targeted correction regression reused that deployment record. [Original release verification](PHASE_5_VERIFICATION.json) |
