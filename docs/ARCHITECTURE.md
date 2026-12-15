# Project K architecture

FastAPI serves a public landing page and two login-free portals from the same origin. The browser uses HTML, CSS, vanilla JavaScript, Canvas and SVG. MySQL 8.4 is the only runtime database. Separate least-privilege identities handle public reads, protected changes and offline migrations.

```mermaid
flowchart LR
    C[Citizen Portal] -->|same-origin JSON| A[FastAPI]
    G[Government Portal] -->|same-origin JSON| A
    A --> R[Python route search and evidence]
    A --> Q[Government summaries and viewport cells]
    A --> W[Editor session, CSRF or private-peer checks]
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

The Citizen browser reads the 50-state and DC catalogue from dedicated MySQL geography tables. The original historical city keys stay in the Government and accident schema. The Citizen API validates saved locations, explicit geocoder results, optional historical reference points and map coordinates, then automatically submits the pair to the configured driving provider. Full route geometry, snaps and maneuvers are validated before querying the independent MySQL evidence service. The native Python fallback applies local timing and restrictions to eligible saved endpoints on its existing PBF graphs. [Routing engine](ROUTING_ENGINE.md)

Candidate historical observations come from bounded, indexed coordinate windows along the unsimplified route geometry. A geometric projection then matches each observation within 50 metres of a route independently. The same record may legitimately match alternatives. Each route carries its own ID, severity summary, evidence pages and revision. The app identifies empty, unavailable and unsupported states. [Historical proximity](HISTORICAL_PROXIMITY.md)

## Government data flow

State and city filters query the complete historical inventory. SQL produces grouped severity totals. The spatial endpoint reads a bounded viewport and returns projected cells with counts and densities. Canvas renders Density, Severity or zoom-dependent Combined overlays above the regional Natural Earth basemap. SVG draws the filtered severity distribution. [Heatmap engine](HEATMAP_ENGINE.md)

A protected accident or location change commits validation, versioning, record changes, the dataset revision and an append-only audit event in a single transaction. Source keys and payloads are immutable. Public reads filter soft-deleted and inactive records. Shared revision checks and a browser BroadcastChannel refresh the views. Navigation stops or refreshes when evidence becomes stale. [Dataset management](DATASET_MANAGEMENT.md) · [Synchronization](DATASET_SYNCHRONIZATION.md)

## Frozen inference and deployment

The optional prediction lane loads the verified original Random Forest + K-Means once in the protected worker. Its fitted-history reads use a separate immutable MySQL table and check strict microsecond eligibility. Predictions remain separate from recorded severity and dataset revisions. The ngrok port 8018 profile serves both public portals from the isolated demo MySQL reader account. Its separate demo writer account is usable only with an authenticated editor session; prediction uses the same session. The operational historical schema remains separate. [ML integration](ML_INTEGRATION.md) · [ngrok guide](NGROK_DEPLOYMENT_GUIDE.md)

FastAPI exposes liveness, database readiness and versioned OpenAPI in local development; the ngrok profile hides API documentation. The ngrok editor boundary checks a server-side, expiring session, exact HTTPS Origin and CSRF token for mutations and prediction. The local demo and private-network profiles retain their direct-peer rules. Requests have bounded bodies, query windows, release caches and concurrency. The public reader has table-scoped SELECT grants. The protected writer can append audit events and modify permitted columns. [Database ER and constraints](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md)

## Map rendering

Citizen and Government use pinned Leaflet 1.9.4 for the configured raster layer. The interactive Canvas overlays share Leaflet's Web Mercator camera and continue to render routes, markers and heatmaps when tiles are offline. Government data and map modes use MySQL spatial cells independently of the routing service. Native OSM roads and the existing Natural Earth asset provide local context for the offline profiles. [Heatmap engine](HEATMAP_ENGINE.md)
