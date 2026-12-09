# Final acceptance matrix

Phase 5 uses the 20 supplied embedded criteria. The exact `PROJECT_K_FINAL_CODEX_MASTER_PROMPT.md` was absent from the supplied attachments, project folders and pinned reference. The updated login-free policy and explicit user instructions take precedence. [Requirement traceability](REQUIREMENTS_TRACEABILITY.md)

| # | Criterion | Status | Evidence |
| ---: | --- | --- | --- |
| 1 | Both portals work end to end | PASS | Fresh Chromium sessions at desktop, mobile and tablet, independent API and real MySQL verification |
| 2 | HTML, CSS and vanilla JavaScript frontend | PASS | Static frontend files, Canvas/SVG, dependency compliance test |
| 3 | Python and FastAPI backend | PASS | FastAPI OpenAPI and the backend integration suite |
| 4 | MySQL is the only runtime database | PASS | Runtime source guard, MySQL database readiness, live inference without SQLite, offline-only reads in migration and replay scripts |
| 5 | Relevant V12 visual appearance | PARTIAL | Populated comparisons preserve map emphasis, legends, severity and route colors. Native basemaps are less detailed and the shell differs. [Visual evidence](browser-verification/phase-5/) |
| 6 | Alternatives and route selection | PASS | Six desktop/mobile pilot route cases and a one-route tablet case. Geometry and alternative evidence independently checked. |
| 7 | Historical markers near routes | PASS | Actual 50 m observations, selected-route popups and S3/S2 CRUD scenario |
| 8 | Per-route severity distributions | PASS | Class counts, shares and observations/km verified against each route's matches, including zero observations |
| 9 | Navigation simulation | PASS | Road-coordinate playback, start/pause/resume/stop/reset, advisories and stale-evidence stop. The browser exposes voice controls when speech synthesis exists. |
| 10 | Density, Severity and Combined heatmaps | PASS | Populated Miami and Chicago browser tests, independent layer controls and database reconciliation |
| 11 | Accident create/read/update/delete | PASS | Real browser and MySQL tests with app restart, validation, soft deletion and optimistic versions |
| 12 | Secure, persistent MySQL CRUD | PASS | Atomic revision and audit transactions, grant checks, restart persistence and rollback on audit failure |
| 13 | Edits update affected analytics | PASS | Chicago create, severity change, coordinate move, and deletion across both routes and Government views |
| 14 | Updated deployment write policy | PASS | Public API returns 403, public MySQL privileges are SELECT-only, protected boundary checks exact Origin and direct peer. Production private ingress is separate below. |
| 15 | Immutable audit trail | PASS | Public account cannot append or alter it, protected writer can append and cannot update or delete it, rollback tested |
| 16 | Frozen approved ML reuse and parity | PASS | Verified 127 payloads, 699,918 lookup rows and zero differences against the independent pinned 30,000-record replay |
| 17 | Recorded and predicted severity separated | PASS | Browser retained operator S3 during actual S1 suggestion. Manual save and CRUD-independent inference verified. |
| 18 | Five excluded analytical modules absent | PASS | Exactly three Government sections. Portal and route contract tests cover the allowed surface. |
| 19 | Functional, integration, security, geographic and visual tests pass | PASS | Unified regression and integrity run, populated screenshots, bounded pilot tests and fresh Docker smoke |
| 20 | Installation, schema, API and implementation report complete | PASS | [README](../README.md), [deployment](DEPLOYMENT_GUIDE.md), [database ER](DATABASE_SCHEMA.md), [API](API_CONTRACTS.md), [report](FINAL_IMPLEMENTATION_REPORT.md) |

## Explicit final scope

| Requirement | Status | Evidence or boundary |
| --- | --- | --- |
| Login-free Citizen and Government | PASS | Fresh Chromium and API checks, with zero published authentication schemes |
| Independent repository | PASS | Sole private origin and unchanged original reference checkout and deployment |
| Independent hosted deployment | BLOCKED | No authorized independent hosting environment with suitable MySQL and resources was available |
| Accident and location synchronization | PASS | Actual browser CRUD, route and dashboard refresh, location rename and deactivation, and independent MySQL scenario results |
| Supported routing geography | PASS | Bounded Los Angeles, Chicago and Fort Collins graphs, 112 validated locations, explicit unsupported behavior |
| Full geographic coverage and final catalogue approval | PARTIAL | Broader native routing is unavailable and the catalogue remains provisional |
| Complete Government historical inventory | PASS | 200,000 records, 49 state/DC codes, 9,265 named state–city pairs and seven unassigned-city observations |
| Exact model migration parity | PASS | Independently replayed pinned runtime, maximum and mean probability differences both zero. The exact original NPZ remains unavailable. |
| Public write and model protection | PASS | Runtime grant verification and effectful method-denial tests |
| Fresh installation | PASS | Isolated Venv, separate MySQL volume, imported pinned assets, seven migration checks, both container profiles and persistence on restart |
| Local HTTPS and MySQL TLS | PASS | Certificate-verified public HTTPS, MySQL TLS cipher and rejected mismatched certificate trust. Production TLS and private ingress await hosted verification. |
| Original master document | BLOCKED | Exact file remains unavailable. All 20 embedded criteria are accounted for here. |

[Machine-readable verification and workload evidence](PHASE_5_VERIFICATION.json)
