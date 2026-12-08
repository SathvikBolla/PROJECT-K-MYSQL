# Requirements traceability

The separate **PROJECT K — FINAL CODEX MASTER PROMPT** was referenced in both instructions. The supplied material contained the Phase 1 brief and the Phase 1 final corrections. This matrix traces those two sources, with the final corrections taking precedence. Requirements present only in the master prompt remain blocked for reconciliation.

| Requirement | Classification | Implementation or evidence |
| --- | --- | --- |
| Independent private repository and clean history | Implemented and verified | `SathvikBolla/PROJECT-K-MYSQL`, `main`. The prior independent checkpoint was `d01aff63c8ad80937d906c548dbb8d072de83a0a`. |
| Strictly read-only V12 reference and original deployment | Implemented and verified | Reference checkout baseline and local artifact checks. [Reference audit](REFERENCE_AUDIT.md) |
| Two responsive portals, approved stack and same-origin APIs | Implemented and verified | Static HTML, CSS and JavaScript with FastAPI and MySQL. HTTP and Chromium checks exercise both portals. |
| Staff accounts, mandatory Government credentials, bearer sessions and staff initialization | Changed by the latest user instruction | Both portals and their ordinary reads open directly. Legacy schema and historic audit references are retained. [Write policy](GOVERNMENT_WRITE_POLICY.md) |
| Public Government mutation protection | Implemented and verified | Default-deny backend guard and table-scoped grants. Integration tests cover accident and location mutation paths in public configuration. |
| Explicit login-free local demo and protected private write policy | Implemented and verified | Loopback/Origin and private-CIDR/HTTPS-Origin checks, including denied peers and a test-only handler for allowed requests. |
| End-to-end deployment of a private writer | Scheduled for a later phase | Phase 3 will add actual effectful handlers, writer grants and private ingress verification. |
| Independent MySQL, validated migrations, schema constraints and transaction protection | Implemented and verified | Four original migrations, integrity and rollback checks. No schema reset was required. [Database schema](DATABASE_SCHEMA.md) |
| Historical provenance, exact original severity mapping, full coverage and idempotent import | Implemented and verified | 200,000 persisted records, all source IDs and geography reconciled, checksums and exact class totals. [Import report](DATA_IMPORT_REPORT.md) |
| Import report, scope counts and historical corpus available for Government analytics | Implemented and verified | Full data remains present for all 49 state/DC codes. Government spatial analytics are still scheduled separately. |
| Preserve and verify three pilot graphs | Implemented and verified | Source checksums, node and edge counts, persisted geometry and mutual reachability verified. No reimport. |
| Provisional named-place catalogue | Implemented and verified | Exact PBF provenance and nearest eligible nodes verified. All 119 persisted locations classified. [Catalogue](PROVISIONAL_LOCATION_CATALOGUE.csv) |
| Confirm the final catalogue and complete geographic scope | Blocked | Product approval and the master scope are outstanding. Three bounded areas have been implemented for the authorized pilot. |
| Inventory of OSM turn restrictions, conditional access, barriers and scope boundaries | Implemented and verified | Read-only inventory of actual installed graph and original PBFs. [Routing coverage and constraints](GEOSPATIAL_DATA_REPORT.md) |
| Native routing, alternatives, route-specific severity and Canvas/SVG navigation | Implemented and verified | Bounded pilots with 112 selectable locations, native route comparisons, complete corridor evidence, and browser-tested playback. [Citizen Portal](CITIZEN_PORTAL.md) |
| Government spatial dashboard and accident/location CRUD | Scheduled for a later phase | Phase 3, across the whole historical dataset. [API contracts](API_CONTRACTS.md) |
| Audit and dataset revision utilities, anonymous attribution, accident version and soft deletion foundation | Implemented and verified | Tested in one isolated transaction. The legacy Government accident creation constraint has a Phase 3 upgrade requirement. |
| Frozen fitted-history schema and verified RF artifact preservation | Implemented and verified | Read-only model manifest and 127 payload hash checks. [ML readiness](ML_INTEGRATION_READINESS.md) |
| Full model compatibility, MySQL fitted-history population and inference parity | Scheduled for a later phase | Phase 4. The reference NPZ or verified equivalent is still required for full row-level parity. |
| Runtime deployment container | Implemented and verified | Non-root image built and smoke-tested with Government writes disabled. |
| End-to-end production HTTPS and MySQL TLS configuration | Implemented but not verified | Configuration hooks exist. Verification was local and used Docker MySQL. No new hosted deployment was requested. |
| Requirements unique to the separate master prompt | Blocked | Awaiting the master prompt. The corrections can be verified independently. |
