# Final acceptance matrix

The exact master specification has been reconciled against the implementation and recorded evidence at `v1.0.0-local.1`. Master acceptance is **PARTIAL**. The documented local functional scope passed, including protected CRUD and the approved numerical model parity check. The latest login-free, deployment write-protection and repository isolation instructions govern the assessment. [Source provenance and requirement traceability](REQUIREMENTS_TRACEABILITY.md) · [Recorded verification](PHASE_5_VERIFICATION.json)

## Master section 15

| # | Criterion | Status | Evidence or boundary |
| ---: | --- | --- | --- |
| 1 | Both portals work end to end | PASS | Fresh Chromium sessions at desktop, mobile and tablet, with actual FastAPI and MySQL. Citizen routing is bounded to the three pilots. Government analytics covers the full historical inventory. |
| 2 | HTML, CSS and vanilla JavaScript frontend | PASS | Static frontend, native Canvas and SVG, and stack compliance checks. |
| 3 | Python and FastAPI backend | PASS | FastAPI application and automated backend integration tests. |
| 4 | MySQL is the only runtime database | PASS | Runtime database readiness and grant checks, plus live inference using MySQL. SQLite use is confined to offline migration and reference verification. |
| 5 | Maps and core UI closely reproduce relevant V12 appearance | PARTIAL | Route and severity colors, interactive legends, charts and map emphasis carry through. The native basemaps provide less geographical detail and the page shell differs. [Visual comparison](FINAL_IMPLEMENTATION_REPORT.md#visual-comparison) |
| 6 | Alternative routes and route selection | PASS | Six desktop/mobile pilot cases and a one-route tablet case. The route benchmark covers geometry and alternative results. [Routing benchmark](PHASE_2_BENCHMARK.json) |
| 7 | S1/S2/S3 historical markers near available routes | PASS | Selected-route browser markers and popups, MySQL coordinates, 50 m matching and cross-portal CRUD scenarios. |
| 8 | Per-route severity distributions | PASS | Verified counts, shares and observations per kilometre from each route's matches, including zero observations. |
| 9 | Navigation simulation | PASS | Core route playback, start/pause/resume/stop/reset, advisory appearance and stale-evidence handling passed. Optional audio and the precision of playback checks are tracked separately below. |
| 10 | Government density, severity and combined heatmaps | PASS | Populated Miami and Chicago browser checks, layer controls and MySQL reconciliation. |
| 11 | Government accident create, read, update and delete | PASS | Protected browser and API operations against MySQL, input validation, soft deletion, optimistic versions and restart persistence. |
| 12 | Secure, persistent MySQL CRUD | PASS | Read and write grants, atomic revision and audit, restart persistence and rollback on audit failure. |
| 13 | Edits update relevant maps, heatmaps and statistics | PASS | Chicago create, severity change, coordinate move and deletion refreshed Government datasets and Citizen route results. |
| 14 | Unauthorized parties cannot modify accident data | PASS | Public write requests return 403 and public MySQL grants are SELECT-only. The protected path checks its deployment boundary. The updated policy supersedes portal sign-in. |
| 15 | Immutable audit trail | PASS | Protected writer may append. Runtime roles cannot alter or delete entries. Transactions capture actor kind, revision and before/after values as applicable. |
| 16 | Existing fitted model reused only after compatibility and parity verification | PASS | 127 payloads and 699,918 fitted-history rows per provisioned schema reconciled. Exact numerical parity against the approved pinned independent replay on 30,000 cases. |
| 17 | Recorded and predicted severity remain separate | PASS | Actual S1 prediction left the manually selected S3 intact in the browser. Manual save and prediction independence were verified. |
| 18 | Five excluded Government modules remain absent | PASS | The portal has only its three approved sections. The regression suite checks the allowed surface. |
| 19 | Functional, integration, security, geographical and visual tests | PARTIAL | The recorded suite passed all 88 tests. The exact master calls for more precise simulation position assertions and independent Swagger/OpenAPI testing. Existing coverage and the unverified details are documented below. |
| 20 | Installation instructions, SQL schema, API documentation and implementation report | PASS | The requested documents are present. The separate FastAPI response schema gap under §10 remains open. [README](../README.md) · [SQL schema](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md) · [Implementation report](FINAL_IMPLEMENTATION_REPORT.md) |

## Additional requirements and verification boundaries

| Requirement | Status | Evidence or boundary |
| --- | --- | --- |
| Exact master specification review | COMPLETE | All 15 sections and 20 acceptance criteria are reconciled. The traceability document identifies the exact supplied file and checksum. [Traceability](REQUIREMENTS_TRACEABILITY.md) |
| Login-free Citizen and Government portals | PASS | Fresh browser and API checks used no credentials. The API publishes no portal authentication scheme. [Requirement updates](REQUIREMENT_UPDATES.md) |
| Individual Government authentication and attribution | SUPERSEDED | The later write policy uses deployment-level authorization and records anonymous actor kinds. Legacy user tables remain for historical references. [Write policy](GOVERNMENT_WRITE_POLICY.md) · [Database schema](DATABASE_SCHEMA.md) |
| Live V12 reference inspection (§2) | PARTIAL | Desktop and mobile screenshots, pinned source and a written audit are available. Populated mobile Government and Citizen playback were inspected through pinned source and archived captures. The timing of each reference interaction before the first implementation changes is unverified. [Reference audit](REFERENCE_AUDIT.md) |
| Independent repository | PASS | Implementation and release evidence belong to the private `PROJECT-K-MYSQL` repository. The original repository and deployment were treated as read-only references. [Reference audit](REFERENCE_AUDIT.md) |
| Independent hosted deployment | BLOCKED | No authorized independent hosted environment with suitable MySQL was available. Hosted service, persistent hosted MySQL, production HTTPS and actual private ingress remain unverified. [Deployment guide](DEPLOYMENT_GUIDE.md) |
| Accident and location synchronization | PASS | Real browser and MySQL checks cover CRUD, route and dashboard refresh, and location rename and deactivation. [Synchronization](DATASET_SYNCHRONIZATION.md) |
| Supported routing geography | PASS | Los Angeles, Chicago and Fort Collins supply 112 validated selectable locations. Clear unsupported-route behavior satisfies §4.2. [Routing engine](ROUTING_ENGINE.md) |
| Full geographic routing and final catalogue approval | PARTIAL | Wider graph coverage remains unavailable. The three-pilot catalogue remains provisional. Government historical analytics independently covers the full historical inventory. [Citizen Portal](CITIZEN_PORTAL.md) |
| Complete Government historical inventory | PASS | 200,000 observations, 49 state/DC codes, 9,265 named state–city pairs and seven unassigned-city observations. [Release verification](PHASE_5_VERIFICATION.json) |
| Archived original prediction NPZ | BLOCKED | The original file is unavailable. The independent numerical replay satisfies the approved parity gate under criterion 16. [Parity report](ML_PARITY_REPORT.md) |
| Citizen and ML response validation (§10) | PARTIAL | FastAPI input validation and tested output behavior are present. Citizen and ML handlers lack explicit FastAPI response models for their returned dictionaries, leaving runtime output validation and generated response schemas incomplete. Government responses declare models. [Citizen API](../backend/api/citizen.py) · [Model API](../backend/api/ml.py) · [Government API](../backend/api/government.py) |
| Independent CRUD checks through Swagger (§6.6) | PARTIAL | The comparable Government REST endpoints are independently tested through HTTP and TestClient. Swagger and OpenAPI are checked. The release evidence does not show CRUD transactions executed in Swagger's UI. [Foundation tests](../tests/test_foundation.py) · [Government tests](../tests/test_government.py) |
| Optional audible navigation alerts (§4.7) | UNVERIFIED | The optional speech control is present and its availability was checked. Audible output was not established. [Navigation code](../frontend/js/navigation.js) · [Tablet test](../tests/test_phase5.py) |
| Detailed playback position checks (§13) | PARTIAL | Tests cover playback state, distance progress and advisory appearance. The evidence does not independently check vehicle coordinates along relevant segments or the exact simulated position when an advisory triggers. [Citizen browser tests](../tests/test_citizen_browser.py) |
| Fresh installation and local security verification | PASS | Fresh dependencies, isolated MySQL data, seven migrations, both container profiles, restart persistence, certificate-verified local HTTPS and MySQL TLS, and rejection of the wrong certificate authority. [Release verification](PHASE_5_VERIFICATION.json) |
