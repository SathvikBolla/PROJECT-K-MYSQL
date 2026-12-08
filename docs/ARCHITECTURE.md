# Architecture

Project K serves a public landing page and exactly two portals. The Citizen Portal is public. The Government Portal uses staff accounts. FastAPI serves the HTML, CSS, vanilla JavaScript and versioned JSON APIs from one origin. JavaScript uses Fetch and holds bearer tokens in tab memory. The application persists data in MySQL 8.4 using parameterized PyMySQL queries.

```mermaid
flowchart LR
    Browser["Landing · Citizen Portal · Government Portal"]
    API["FastAPI · /api/v1"]
    DB["MySQL 8.4 · project_k_mysql"]
    Import["Offline Python import and migration tools"]
    Sources["Pinned V12 CSV and snapshot · OSM PBF"]
    Browser -->|"HTML, CSS and JSON over HTTPS"| API
    API -->|"Parameterized SQL and InnoDB transactions"| DB
    Sources --> Import --> DB
```

- `backend/main.py` serves static pages, HTTP error envelopes, request IDs, liveness, readiness and OpenAPI.
- `backend/api/government.py` handles staff sessions and authorization dependencies. `backend/security/auth.py` handles password verification, token hashing and expiration. Roles are fetched from MySQL on every protected request.
- `backend/database/connection.py` opens a bounded-timeout connection per synchronous transaction and closes it after commit or rollback. A distinct migration account runs checksum-checked SQL migrations under a named lock.
- `backend/services/revisions.py` writes revisions and audit entries through a caller-owned transaction. The future accident-write flow can update a record and advance its version, create a revision, and add an audit row in one commit. The Phase 1 runtime account has read, session and audit-append privileges.
- `scripts/` holds operational commands. Historical snapshot and fitted lookup SQLite reads are immutable, offline inspection only. Raw data, road extracts and pickle artifacts are outside the runtime image.
- `Dockerfile` packages the application as a non-root process. Place the production app behind HTTPS, set `PK_ENV=production`, adopt rate limiting at the reverse proxy for multiple workers, and supply the database CA through `PK_DB_TLS_CA`. Set trusted proxy addresses explicitly. The Docker Compose database is local development infrastructure.

## Dependencies

| Package | Use |
| --- | --- |
| FastAPI | Typed HTTP endpoints, automatic OpenAPI and static mounting |
| Uvicorn | ASGI server |
| PyMySQL with RSA support | MySQL 8.4 driver and local server authentication |
| argon2-cffi | Argon2id password hashing |
| python-dotenv | Local environment configuration |
| pytest and HTTPX | Isolated integration and HTTP checks |
| Playwright and Chromium | Development-only browser checks |
| pyosmium (PyPI `osmium`) | Offline PBF ingestion |

## Feature boundaries

Phase 1 exposes shell pages, session management, protected dataset revision and administrative audit status. Route comparison, accident spatial analytics, management and model inference are specified in [API contracts](API_CONTRACTS.md). Navigation and maps will use Canvas and SVG with the new MySQL-backed graph. Government charts and maps use recorded severity without treating historical evidence as a prediction.
