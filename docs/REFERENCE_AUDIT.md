# V12 reference audit

The reference was [PROJECT-K-PS17 at 7da20300084abb81b534f6ff55b0c63057f9603f](https://github.com/SathvikBolla/PROJECT-K-PS17/tree/7da20300084abb81b534f6ff55b0c63057f9603f), branch `feature/v12-record-heatmap-acceptance`. GitHub's read-only branch query and the local reference agreed. Source files were read via Git objects without a checkout. The existing `frontend` checkout and nested detached checkout were inspected with Git's optional locks disabled. Their baseline states were one untracked nested checkout and a clean nested working tree.

The [V12 website](https://project-k-v12-web-staging.onrender.com/) redirects to `/citizen`. `/stakeholders` presents the two portal choices. The Citizen map uses a light surface, zoom controls, distinct route and severity colors, historical record controls and stacked sections on narrow screens. The Government staging portal serves public evaluation and shows filters, spatial modes, legends and the severity chart area. The new Government Portal is accessible directly under the revised login-free requirement.

## Live and archived evidence

Chromium captured [live views of both portals and the stakeholder page](reference-screenshots/) at 1440 × 900 and 390 × 844. Both Citizen layouts loaded 49 state options plus the placeholder and opened the California city list. The desktop pickup lookup timed out on the first run. A desktop retry returned 50 Los Angeles reference points and one OSRM route card for the selected pair, with a reported distance of 11 km and travel time of 10.8 minutes. Its historical corridor was still loading at capture. The mobile lookup returned options and accepted two Los Angeles reference points. The Government selector was unavailable in the initial captures. A desktop retry loaded Los Angeles and showed 4,179 accident records and the Severity Distribution section. Density, Severity and Combined were activated and captured on the live dashboard. The mobile populated state and Citizen navigation playback were inspected through the pinned source and archived QA captures.

Files beginning `archived-` come from the designated Git commit. These show populated route cards, route-colored geometry and observations, mobile layouts, severity modes and navigation. The original captures retain their own dimensions. Review [Citizen routes](reference-screenshots/archived-citizen-complete.jpg), [mobile navigation](reference-screenshots/archived-navigation-mobile.jpg) and [Government heatmap](reference-screenshots/archived-government-heatmap.jpg).

## Components and contracts

| Reference inspected | Findings |
| --- | --- |
| `RouteExplorer.jsx` | State, city and historical pickup/destination selection, comparison cards, selected-route observation panels and corridor-width control. |
| `CitizenRouteMap.jsx` and `SpatialObservations.jsx` | React Leaflet map, route lines, selected-route directions, record severity markers and paginated evidence. Observed colors use green `#27a879`, amber `#e5aa35`, red `#e26069` and gray `#74869a`. |
| `SeverityDistribution.jsx` | Recorded severity donut and legend values from aggregates. |
| `GovernmentSeverityMap.jsx` and `ControlledHeatmapLayer.jsx` | Density, severity and combined layers, zoom-dependent strength, aggregate-cell inspection, legends and unavailable severity handling. |
| `NavigationSimulation.jsx` | Selected route playback, maneuver progress and nearby historical observation warnings. |
| `mapProviders.js` and `routeComparison.js` | Remote OSRM alternatives, route geometry normalization and bounded/paged corridor calls. Alternative colors are `#1676c4`, `#7954b3` and `#b95d17`. There was no portable native road graph in the branch. |
| `backend/inference.py`, `model_storage.py` and `release.py` | FastAPI with pinned SQLite source artifacts, frozen RF chain and release hashes. The fitted model runtime verifies serialized artifacts and the frozen indexed lookup. |
| `docs/SEVERITY_MAPPING.md` and `docs/ML_TEAM_COMPARISON_HANDOFF.md` | Keep recorded scale 2/3/4 separate from model class scale 1/2/3, and preserve the approved RF release. Comparative models are outside the Phase 1 runtime. |
| `contracts/openapi.v12.yaml` | Reference contract describes health, ML options and predictions, corridor and city-wide spatial analytics plus evaluation routes. The new versioned contracts live in [API_CONTRACTS.md](API_CONTRACTS.md). |

The reference uses React/Vite, Leaflet and OSRM on the frontend, FastAPI on the backend, and pinned SQLite snapshots for historical and fitted-history data. The reference catalog ranks distinct historical points by observation frequency and gives them coordinate labels. It is evidence of historical incident location, with no independent pickup verification. The source snapshot and CSV have 200,000 stable source IDs across 49 state/DC codes. See [historical reconciliation](DATA_IMPORT_REPORT.md).

Preserve selection, alternative differentiation, recorded severity, route-specific evidence, playback, Government spatial modes and responsive layouts through the approved stack. The new foundation excludes legacy Government resource allocation, priorities, cluster evaluation, RF explanation pages and comparative model modules from its runtime. The separate final master prompt was unavailable in the supplied attachment and inspected local material. The final list of product exclusions and master-only fields remains open for cross-checking.
