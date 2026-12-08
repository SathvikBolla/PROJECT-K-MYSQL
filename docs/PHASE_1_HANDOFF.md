# Phase 1 handoff

**Status: PARTIAL.** The independent application is implemented and verified locally. The separately referenced final master prompt was unavailable. Three city-scale road graphs and named pilot catalogues are verified for directed graph connectivity. Exact coverage against the master prompt, a final approved location catalogue, and production road maneuver parity remain open.

## Repositories and baseline

- New private repository [SathvikBolla/PROJECT-K-MYSQL](https://github.com/SathvikBolla/PROJECT-K-MYSQL), branch `main`, sole origin `https://github.com/SathvikBolla/PROJECT-K-MYSQL.git`.
- Workspace `/Users/sathvikbolla/Documents/ChatGPT/SDC_1_Project K/PROJECT-K-MYSQL`. Created with a fresh `git init -b main` outside the existing working tree.
- Reference [PROJECT-K-PS17](https://github.com/SathvikBolla/PROJECT-K-PS17), branch `feature/v12-record-heatmap-acceptance`, commit `7da20300084abb81b534f6ff55b0c63057f9603f`. The read-only local and GitHub branch SHAs matched. The original checkout and nested checkout retained their initial HEADs and status, including the pre-existing untracked nested directory. The [V12 deployment](https://project-k-v12-web-staging.onrender.com/) received public read-only requests.

## Implemented and verified

| Area | Result |
| --- | --- |
| Application | FastAPI service, liveness, MySQL readiness, OpenAPI, and same-origin landing and portal shells. [Architecture](ARCHITECTURE.md) · [API](API_CONTRACTS.md) |
| Database | MySQL 8.4.13, `project_k_mysql`, `project_k_mysql_test`, four checksum-checked migrations, dedicated credentials and transaction-owned audit and revision helpers. [Schema](DATABASE_SCHEMA.md) |
| Historical import | 200,000 rows imported and reconciled, then 0 additions on repeat. Source SHA, exact counts, date semantics, provenance and scope breakdown recorded. [Import report](DATA_IMPORT_REPORT.md) |
| Roads and locations | LA, Chicago and Fort Collins pilot areas, 119 locations, 1,195,739 road nodes and 2,380,156 directed edges. Persisted geometry and directed connectivity verified. [Geospatial evidence](GEOSPATIAL_DATA_REPORT.md) |
| Authentication | Argon2id, expiring revocable bearer sessions, role checks, append-only audit grants and private admin initialization. Tests created temporary staff only in the isolated schema. |
| Existing model | 127 frozen payload hashes verified. The 699,918-row MySQL fitted-history schema matches the inspected source layout. Populating the lookup and validating inference parity remain Phase 4 work. [ML evidence](ML_INTEGRATION_READINESS.md) |
| Tests | 27 passed, 0 failed and 0 skipped. Unified verification confirmed the operational historical counts, persisted extract geometry and model files. Chromium checked all three pages, login failures, staff session and logout at 1440 × 900 and 390 × 844. [Browser captures](browser-verification/) |
| Deployment configuration | Local Compose MySQL and separate non-root application image. The app image built successfully and imported the application as a non-root user without local credentials. |

## Corrections during verification

The first API startup on Python 3.9 failed on a Python 3.10 union annotation. The type annotations were made compatible and startup and HTTP tests passed. The initial successful historical import used per-row execution because a fixed SQL literal stopped PyMySQL from optimizing the batch. All insert values now use driver placeholders, and the isolated database suite checks a real multi-row insert and rollback through that statement. Public OSM query services returned access or node-limit errors. The offline BBBike path provided verifiable city PBFs. The first reference screenshot capture used a label locator that missed the portal controls. A second run captured both portals at the requested sizes using their rendered selects.

## Phase 2 prerequisites

Confirm the approved area and location catalogue against the master specification. Current pilots prove extraction, stable road geometry and directed reachability. Municipal coverage, access to additional candidates, and legal maneuvers require further verification. The routing design must enforce preserved turn restrictions and handle conditional access and crossing boundaries. City data and navigation evidence from the V12 audit provide the reference where live staging was intermittent. [Reference audit](REFERENCE_AUDIT.md)
