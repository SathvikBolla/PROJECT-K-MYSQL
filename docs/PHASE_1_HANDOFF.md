# Phase 1 handoff

**Revised status: PARTIAL.** The login-free foundation is verified. The final master prompt was unavailable for reconciliation. The three proposed pilot areas are ready for Phase 2 engineering when authorized. Full geographic readiness and catalogue approval remain open.

## Checkpoints and isolation

- Private [SathvikBolla/PROJECT-K-MYSQL](https://github.com/SathvikBolla/PROJECT-K-MYSQL), branch `main`, sole origin `https://github.com/SathvikBolla/PROJECT-K-MYSQL.git`.
- Workspace `/Users/sathvikbolla/Documents/ChatGPT/SDC_1_Project K/PROJECT-K-MYSQL`. The corrections continue the independent root commit `d01aff63c8ad80937d906c548dbb8d072de83a0a`.
- The [V12 source reference](https://github.com/SathvikBolla/PROJECT-K-PS17/tree/7da20300084abb81b534f6ff55b0c63057f9603f) is branch `feature/v12-record-heatmap-acceptance`. Original checkouts retained their baseline commits and status. V12 deployment configuration was outside the change.

## Revised foundation

| Area | Result |
| --- | --- |
| Application | FastAPI readiness, health and OpenAPI. The landing page and both portals open without login. Government dataset and aggregate audit status are public reads. |
| Database | MySQL 8.4.13 with four existing migrations, distinct runtime and test credentials, parameterized SQL, and InnoDB transactions. The legacy staff tables remain for intact historical references. Runtime grants exclude them. [Schema](DATABASE_SCHEMA.md) |
| Government writes | Default deny in the backend. Loopback local demo and explicit trusted private-network policies verified. CRUD handlers, writer grants and the legacy Government accident constraint upgrade are Phase 3 work. [Write policy](GOVERNMENT_WRITE_POLICY.md) |
| Anonymous provenance | Audit events record system, anonymous local demo, or anonymous private-network actor kind with a null staff ID. Revision and audit share the mutation transaction. |
| Historical data | 200,000 observations across 49 state/DC codes, 9,265 named city/state pairs, and five state-only groups. All rows, original severities, splits and geography match the pinned snapshot. All areas remain available for Government analytics. [Import report](DATA_IMPORT_REPORT.md) |
| Road data | 1,195,739 nodes and 2,380,156 directed edges across Los Angeles, Chicago and Fort Collins. Existing PBFs and stored graphs were verified without reimport. |
| Named places | 115 recommended, four saved locations requiring review, and three unsupported source candidates. Verified OSM identity, exact location, snap and graph connectivity. [Catalogue and constraints](GEOSPATIAL_DATA_REPORT.md#revised-pilot-catalogue) |
| Frozen model | 127 hashes verified, including 120 estimator shards. The 699,918-row lookup source and model pins remain intact. The missing reference predictions NPZ and MySQL lookup population are Phase 4 parity work. [ML readiness](ML_INTEGRATION_READINESS.md) |
| Tests | 45 passed, zero failed or skipped. HTTP, isolated MySQL, write-boundary tests and Chromium at 1440 × 900 and 390 × 844. Added read-only checks against original historical and PBF sources. [Screenshots](browser-verification/) |

## Phase 2 boundaries

Use the 115 recommended places across the three pilot areas as the proposed engineering scope. Catalogue approval, curbside evaluation and confirmed master-spec coverage are pending. Routing must enforce maneuver restrictions, vehicle and time-based access, node barriers and extract boundaries. The frozen ML release has no dependency on pilot routing. Phase 2 implementation remains separately authorized. [Requirement traceability](REQUIREMENTS_TRACEABILITY.md)
