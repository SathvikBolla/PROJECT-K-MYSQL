# Project K architecture

FastAPI serves a public landing page and two login-free portals from the same origin. The browser uses HTML, CSS, vanilla JavaScript, Canvas and SVG. MySQL 8.4 is the only runtime database. Separate least-privilege identities handle public reads, protected changes and offline migrations.

```mermaid
flowchart LR
    C[Citizen Portal] -->|same-origin JSON| A[FastAPI]
    G[Government Portal] -->|same-origin JSON| A
    A --> R[Python route search and evidence]
    A --> Q[Government summaries and viewport cells]
    A --> W[Origin and direct-peer checks]
    W --> T[CRUD transaction]
    W --> M[Fitted RF and K-Means inference]
    R --> DB[(MySQL 8.4)]
    Q --> DB
    T --> DB
    M --> F[Immutable fitted history in MySQL]
    O[Verified CSV, PBF and offline SQLite sources] --> I[Python migration scripts]
    I --> DB
    I --> F
```

## Citizen data flow

The browser selects an active location with a verified road snap and directed reachability. Python loads a bounded graph from the pinned PBF import in MySQL. Route search applies direction, access, barriers, turn restrictions and the departure time, then returns genuinely distinct alternatives when present. The browser uses each route's geometry, distance, elapsed time and maneuvers for interactive playback. [Routing engine](ROUTING_ENGINE.md)

Candidate historical observations come from indexed coordinate bounds. A geometric projection then matches each observation within 50 metres of a route independently. The same record may legitimately match alternatives. Each route carries its own ID, severity summary, evidence pages and revision. The app identifies empty, unavailable and unsupported states. [Historical proximity](HISTORICAL_PROXIMITY.md)

## Government data flow

State and city filters query the complete historical inventory. SQL produces grouped severity totals. The spatial endpoint reads a bounded viewport and returns projected cells with counts and densities. Canvas renders Density, Severity or zoom-dependent Combined overlays above the regional Natural Earth basemap. SVG draws the filtered severity distribution. [Heatmap engine](HEATMAP_ENGINE.md)

A protected accident or location change commits validation, versioning, record changes, the dataset revision and an append-only audit event in a single transaction. Source keys and payloads are immutable. Public reads filter soft-deleted and inactive records. Shared revision checks and a browser BroadcastChannel refresh the views. Navigation stops or refreshes when evidence becomes stale. [Dataset management](DATASET_MANAGEMENT.md) · [Synchronization](DATASET_SYNCHRONIZATION.md)

## Frozen inference and deployment

The optional prediction lane loads the verified original Random Forest + K-Means once in the protected worker. Its fitted-history reads use a separate immutable MySQL table and check strict microsecond eligibility. Predictions remain separate from recorded severity and dataset revisions. Public deployments start in read-only mode with the model disabled. [ML integration](ML_INTEGRATION.md) · [Deployment guide](DEPLOYMENT_GUIDE.md)

FastAPI exposes liveness, database readiness and versioned OpenAPI. The security boundary checks the direct TCP peer and exact Origin using proxy-free Uvicorn. Requests have bounded bodies, query windows, release caches and concurrency. The public account has table-scoped SELECT grants. The protected writer can append audit events and modify permitted columns. [Database ER and constraints](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md)
