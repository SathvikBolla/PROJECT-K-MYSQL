# Final acceptance matrix

The 20 master criteria below incorporate the targeted acceptance corrections after `v1.0.0-local.1`. Master acceptance remains **PARTIAL** for V12 visual fidelity. The local functional scope has been verified under the latest login-free, protected-write and independent repository requirements. [Source provenance and requirement traceability](REQUIREMENTS_TRACEABILITY.md) · [Targeted correction verification](TARGETED_CORRECTION_VERIFICATION.md)

## Master section 15

| # | Criterion | Status | Evidence or boundary |
| ---: | --- | --- | --- |
| 1 | Both portals work end to end | PASS | Fresh Chromium sessions at desktop, mobile and tablet, with actual FastAPI and MySQL. Citizen routing is bounded to the three pilots. Government analytics covers the full historical inventory. |
| 2 | HTML, CSS and vanilla JavaScript frontend | PASS | Static frontend, native Canvas and SVG, and stack compliance checks. |
| 3 | Python and FastAPI backend | PASS | FastAPI application and automated backend integration tests. |
| 4 | MySQL is the only runtime database | PASS | Runtime database readiness and grant checks, plus live inference using MySQL. SQLite use is confined to offline migration and reference verification. |
| 5 | Maps and core UI closely reproduce relevant V12 appearance | PARTIAL | The desktop heatmap and severity chart now sit side by side. Both portals refine map controls, spacing and legends, while the shell and basemap detail still differ from V12. [Visual comparison](FINAL_IMPLEMENTATION_REPORT.md#visual-comparison) |
| 6 | Alternative routes and route selection | PASS | Six desktop/mobile pilot cases and a one-route tablet case. The route benchmark covers geometry and alternative results. [Routing benchmark](PHASE_2_BENCHMARK.json) |
| 7 | S1/S2/S3 historical markers near available routes | PASS | Selected-route browser markers and popups, MySQL coordinates, 50 m matching and cross-portal CRUD scenarios. |
| 8 | Per-route severity distributions | PASS | Verified counts, shares and observations per kilometre from each route's matches, including zero observations. |
| 9 | Navigation simulation | PASS | Controlled-clock tests cover exact coordinates, distances, turns, pause/resume, arrival, advisory position and stale-evidence rejection. Audible speech is tracked separately below. [Precision tests](../tests/test_navigation_precision.py) |
| 10 | Government density, severity and combined heatmaps | PASS | Populated Miami and Chicago browser checks, layer controls and MySQL reconciliation. |
| 11 | Government accident create, read, update and delete | PASS | Actual Swagger Try it out and protected portal tests exercised all operations against the isolated demo, including replace, patch and soft deletion. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| 12 | Secure, persistent MySQL CRUD | PASS | Read and write grants, atomic revision and audit, restart persistence and rollback on audit failure. |
| 13 | Edits update relevant maps, heatmaps and statistics | PASS | Chicago create, severity change, coordinate move and deletion refreshed Government datasets and Citizen route results. |
| 14 | Unauthorized parties cannot modify accident data | PASS | All seven Government mutations returned 403 through the read-only profile, with unchanged audit and revision. The public MySQL account retains SELECT-only grants. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| 15 | Immutable audit trail | PASS | Protected writer may append. Runtime roles cannot alter or delete entries. Transactions capture actor kind, revision and before/after values as applicable. |
| 16 | Existing fitted model reused only after compatibility and parity verification | PASS | 127 payloads and 699,918 fitted-history rows per provisioned schema reconciled. Exact numerical parity against the approved pinned independent replay on 30,000 cases. |
| 17 | Recorded and predicted severity remain separate | PASS | Actual S1 prediction left the manually selected S3 intact in the browser. Manual save and prediction independence were verified. |
| 18 | Five excluded Government modules remain absent | PASS | The portal has only its three approved sections. The regression suite checks the allowed surface. |
| 19 | Functional, integration, security, geographical and visual tests | PASS | All 96 tests passed, with zero failures or skips. Browser comparisons at 1440 × 900 and 390 × 844 record the remaining visual differences under criterion 5. [Targeted correction verification](TARGETED_CORRECTION_VERIFICATION.md) |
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
| Supported routing geography | PASS | Los Angeles, Chicago and Fort Collins supply 112 validated selectable locations. Clear unsupported-route behavior satisfies §4.2. [Routing engine](ROUTING_ENGINE.md) |
| Full geographic routing and final catalogue approval | PARTIAL | Wider graph coverage remains unavailable. The three-pilot catalogue remains provisional. Government historical analytics independently covers the full historical inventory. [Citizen Portal](CITIZEN_PORTAL.md) |
| Complete Government historical inventory | PASS | 200,000 observations, 49 state/DC codes, 9,265 named state–city pairs and seven unassigned-city observations. [Release verification](PHASE_5_VERIFICATION.json) |
| Archived original prediction NPZ | BLOCKED | The original file is unavailable. The independent numerical replay satisfies the approved parity gate under criterion 16. [Parity report](ML_PARITY_REPORT.md) |
| Citizen and ML response validation (§10) | PASS | All eight success schemas are explicit, and OpenAPI describes the existing error envelope. Runtime tests reject malformed nested route coordinates and invalid model status values. [Response model tests](../tests/test_response_models.py) · [API contracts](API_CONTRACTS.md) |
| Independent CRUD checks through Swagger (§6.6) | PASS | 13 protected operations including inactive read checks, plus seven public denials. Demo MySQL confirms versions, audit history and dataset revisions. [Swagger evidence](TARGETED_CORRECTION_VERIFICATION.md#swagger-crud) |
| Optional navigation speech (§4.7) | PARTIAL | Native speech request/cancel behavior and visual-only fallback passed. Actual audible output requires a manual check. [Speech procedure](TARGETED_CORRECTION_VERIFICATION.md#manual-audio-verification) |
| Detailed playback position checks (§13) | PASS | Controlled-clock and independently calculated assertions include the exact inclusive 180 m advisory boundary and rejection of stale playback evidence. [Precision tests](../tests/test_navigation_precision.py) |
| Fresh installation and local security verification | PASS at the original local release | Fresh dependencies, isolated MySQL, seven migrations, both container profiles, restart persistence and local HTTPS/MySQL TLS were previously verified. Targeted correction regression reused that deployment record. [Original release verification](PHASE_5_VERIFICATION.json) |
