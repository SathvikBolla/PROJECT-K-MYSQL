# Project K final implementation report

Project K provides two login-free portals, protected Government management, OSRM-based online routes and a native offline fallback, Leaflet mapping and optional verified predictions. Master acceptance remains **PARTIAL** for V12 visual fidelity. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md) · [Final acceptance matrix](FINAL_ACCEPTANCE_MATRIX.md)

## System delivered

- **Citizen.** The Citizen catalogue includes 183,321 source-backed localities across all 50 states and DC, alongside preserved legacy names. Both dropdowns automatically offer saved places, exact historical coordinates and Census road points. Optional searches and map picks supplement those choices. OSRM returns genuine routes beyond the three offline pilots. [Automatic location evidence](AUTOMATIC_LOCATION_DROPDOWNS.md) Separate MySQL evidence independently matches active historical observations within 50 metres. Leaflet displays detailed background tiles, and route geometry drives navigation, advisories and severity charts.
- **Government.** Spatial Dashboard, Severity Analysis and Dataset Management cover the complete historical inventory. Independently projected Canvas heatmaps overlay Leaflet street tiles or the Natural Earth fallback. The five excluded modules remain absent.
- **Dataset updates.** Version-checked writes and soft deletion commit with the dataset revision and append-only audit. Revision checks and browser notices expire stale evidence and refresh both portals.
- **Inference.** The fitted Random Forest and K-Means provide optional suggestions in the existing form. Active data and the frozen fitted-history lookup have separate permissions and lifecycles. Predicted severity remains separate from manually recorded severity.
- **Deployment and security.** The non-root Python 3.12 public and 3.13 protected profiles use separate credentials. The public database account is SELECT-only and public mutation requests are denied by default. Protected requests are checked on the server against the configured direct-peer and Origin boundary. The local protected worker also bounds inference concurrency and request rates. The audit records an anonymous actor kind under the updated policy. Legacy staff references remain for historical compatibility.

[Architecture and data flow](ARCHITECTURE.md) · [SQL schema and ER diagram](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md) · [Government write policy](GOVERNMENT_WRITE_POLICY.md)

## Verified scope

The historical inventory retained all 200,000 original payloads, with 132,253 S1, 37,480 S2, 30,267 S3 and zero Unknown. Government analytics spans 49 state/DC codes and 9,265 named state–city pairs, plus seven observations without an assigned city. The three pilot graphs retained 1,195,739 nodes and 2,380,156 edges. The provisional catalogue has 112 selectable locations, with 38 in Los Angeles, 65 in Chicago and 9 in Fort Collins. [Release verification](PHASE_5_VERIFICATION.json)

All 127 model payload hashes and 699,918 fitted-history rows per provisioned model schema reconciled. The approved independent replay of the pinned reference on 30,000 cases matched all engineered values, raw probabilities, clusters and weighted labels. The startup fixture returns cluster 5 and S3/original severity 4. The frozen model's recorded held-out accuracy is 74.5467% and its S3 recall is 50.9846%. [Model parity report](ML_PARITY_REPORT.md)

## Visual comparison

The current local launchers use detailed USGS tiles below the route and Government data overlays. OpenStreetMap Standard remains a configurable background. Government places its chart beside the map on desktop and stacks the two on mobile. [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)

The page shell, chart and map control treatment and heatmap style remain distinct from V12. OpenStreetMap details depend on the installed tile provider and available connection. [Reference audit](REFERENCE_AUDIT.md) · [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)

## Master-spec reconciliation

The complete supplied master file was available in Downloads during this review. The repository-relative path named in the request contains no copy. The traceability document records the exact source hash. Statements about the file's absence in the earlier release evidence describe availability at that checkpoint. The newer login-free and write-protection instructions supersede earlier requirements for staff sign-in, roles, sessions and individually attributed Government edits. The comparable Government CRUD API prefix, catalogue-ID based routing requests and in-process Python inference service meet their respective architecture or contract purposes. [Source and precedence](REQUIREMENTS_TRACEABILITY.md#source-and-precedence) · [Requirement updates](REQUIREMENT_UPDATES.md)

- **Closed verification gaps.** All eight Citizen and model success responses use strict nested Pydantic models and publish their schemas in OpenAPI. Government accident and location CRUD passed actual Swagger Try it out with MySQL audit and revision reconciliation. The read-only profile rejected all seven writes. Independent navigation assertions cover interpolation, arrival, stale evidence and the inclusive 180 m lookahead. [API contracts](API_CONTRACTS.md) · [Targeted verification](TARGETED_CORRECTION_VERIFICATION.md)
- **Visual fidelity and audio.** V12 visual fidelity remains partial. Chromium verified how the application calls and cancels speech, together with disabled and unsupported fallbacks. Audible playback requires a manual check. [Visual comparison](#visual-comparison) · [Manual audio procedure](TARGETED_CORRECTION_VERIFICATION.md#manual-audio-verification)
- **Hosting and geography.** Previous local Docker installation, HTTPS, MySQL TLS and restart checks remain recorded. Independent hosting and actual production private ingress are still unverified. Catalogue-wide eligibility and five individually tested live paths are recorded separately. The offline fallback retains the existing three native envelopes. [Deployment guide](DEPLOYMENT_GUIDE.md) · [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)
- **Original prediction archive.** The exact reference NPZ remains unavailable. The approved independent replay satisfied the numerical parity gate for the frozen release. [Model parity report](ML_PARITY_REPORT.md)

## Measured verification

The nationwide report records the updated suite, live routes, screenshots and MySQL integrity checks. It separates catalogue-wide eligibility from roads checked in Chromium. The earlier Phase 5 deployment test remains the evidence for fresh Docker, local certificate verification and restart testing. [Nationwide report](CITIZEN_NATIONWIDE_COVERAGE.md) · [Original Phase 5 verification](PHASE_5_VERIFICATION.json)

In the original Phase 5 mixed loopback runs, the median route response was 452 ms and the median prediction response was 270 ms. Single warm prediction requests had a 53 ms median. MySQL plans used the geographic and city-scope accident indexes and the primary fitted-history index. The measured Mac app RSS was 507 MiB after the combined workload. A separate Linux container experiment reached 528 MiB process RSS and 468 MiB reported container memory after exercising the model and all three pilots. Those workload samples do not imply three graphs were simultaneously cached. The in-process routing cache holds at most two graph entries per worker. [Phase 5 verification](PHASE_5_VERIFICATION.json) · [Graph cache](../backend/routing/store.py)
