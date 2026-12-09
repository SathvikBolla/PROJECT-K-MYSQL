# Project K final implementation report

The independent Project K MySQL application delivers the two login-free portals, full historical Government analytics, bounded native Citizen routes, protected record management, and optional verified predictions. The final overall status is **PARTIAL** because independent hosting, the exact master document and broad geographic acceptance remain open. The local functional scope and both container profiles passed verification.

## System delivered

- **Citizen.** Native Python routing uses the three preserved directed OSM graphs and applies trip time, restrictions and barriers. Route geometry drives map overlays, durations, maneuvers and simulation. Each route independently displays observations within 50 metres. The original severity values 2, 3 and 4 map to S1, S2 and S3, with Unknown kept separate.
- **Government.** The three sections cover spatial analytics, class distributions and dataset management for the complete historical inventory. The basemap and projected aggregate cells support nonpilot cities. Advanced analysis modules remain outside the phase scope.
- **Updates.** Record/version checks, soft deletion, location eligibility changes, dataset revision, and append-only audit commit together. Read-side revision checks and browser notices withdraw older evidence and refresh both portals.
- **Inference.** The original fitted forest and K-Means produce optional suggestions in the existing form. The active dataset and frozen fitted-history tables remain independently governed. The shipped reference stamp records the independently replayed parity result.
- **Deployment and security.** Separate Python 3.12 public and 3.13 protected targets run as non-root. Default public reads use a SELECT-only account. A local protected worker checks loopback and Origin and has one active prediction slot with a bounded request window. Deployment setup provisions independent credentials.

[Architecture and data flow](ARCHITECTURE.md) · [SQL schema and ER diagram](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md) · [Frozen model parity](ML_PARITY_REPORT.md)

## Verified scope

The historical inventory retained all 200,000 original payloads and counts of 132,253 S1, 37,480 S2, 30,267 S3 and zero Unknown. The three pilot graphs retained 1,195,739 nodes and 2,380,156 edges. Their 112 selectable locations are an engineering catalogue, with 38 in Los Angeles, 65 in Chicago and 9 in Fort Collins.

All 127 model payload hashes and 699,918 fitted-history rows per provisioned model schema reconciled. The independent pinned 30,000-row replay matched the MySQL results on every engineered value, raw probability, cluster and weighted label. Startup returns cluster 5 and S3/original severity 4. The recorded held-out accuracy is 74.5467% and S3 recall is 50.9846%. These are measured classification results for the frozen release.

## Visual comparison

Compared the populated portals to the archived V12 reference and existing audit. Route and severity colors, map emphasis, interactive legends, filters, severity charts and responsive stacking are retained. The current shell is simpler and maps are native Canvas. At wider scales the Government map uses generalized Natural Earth data. Citizen maps show the available OSM roads and close-zoom major names. Building, park and street detail differs from the original Leaflet tile views. The tablet route layout gives the map more room, management tables expose a keyboard-focusable scrolling region, and the mobile editor keeps the date field full-width and close control in view.

## Measured verification

The final reports include the complete CRUD revision matrix, API timing, route search and evidence timing, model and routing concurrent load, local TLS, browser captures and actual fresh-import and container timings. Hosted ingress was outside the available infrastructure. In mixed loopback runs, the median route response was 452 ms and prediction 270 ms. Single warm predictor requests had a 53 ms median. MySQL plans used the geographic and city-scope accident indexes and the primary fitted-history index. The measured Mac app RSS was 507 MiB after the combined workload. A separate Linux container experiment with the model and three graphs loaded reached 528 MiB process RSS and 468 MiB reported container memory. [Final evidence](PHASE_5_VERIFICATION.json) · [Visual captures](browser-verification/phase-5/) · [Acceptance matrix](FINAL_ACCEPTANCE_MATRIX.md)
