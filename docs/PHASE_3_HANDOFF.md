# Phase 3 handoff

The Government Portal has three sections, covering historical spatial analysis, severity analysis and dataset management. Both portals open directly. Government analytics use the full historical inventory regardless of native routing coverage. Accident and location edits require an enabled loopback demo or trusted private deployment.

## Start the local demo

Use a fresh shell in this repository, with local MySQL running and the approved history and road data installed.

```sh
source .venv/bin/activate
python -m scripts.migrate
python -m scripts.setup_government_demo
set -a
source .env.phase3-demo
set +a
python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8019
```

Open [Government](http://127.0.0.1:8019/government) and [Citizen](http://127.0.0.1:8019/citizen) at the same origin. Demo credentials are in the ignored mode-0600 file. The operational instance at [port 8018](http://127.0.0.1:8018/) starts with writes disabled and works without writer credentials. Migration 007 is additive and preserves legacy audit references.

## Verify an installation

Run from a fresh shell with the ordinary project environment and Chromium available.

```sh
python -m scripts.verify_phase3 \
  --historical-snapshot /path/to/V12/data/historical/historical.sqlite3 \
  --historical-csv /path/to/US_Accidents_Last_200k.csv \
  --road-pbfs data/osm --model-artifacts /path/to/V12/data/artifacts
```

The unified run passed 76 tests in 69.42 seconds, followed by operational source and model verification. The suite exercises actual FastAPI, MySQL and Chromium. Operational reads verify exact source CSV payloads against all original MySQL rows, the pinned SQLite snapshot offline, PBF checksums, location inventory, and 127 frozen ML payload hashes. CRUD tests use the isolated demo. The test administrator cleans up only specific fixture writes and restores one original row in the **demo copy** after testing provenance. The app's writer cannot perform administrative cleanup.

## Verified behavior and evidence

- Government analytics cover 49 state/DC codes, 9,265 named state–city pairs and seven unassigned observations. The operational distribution is S1 132,253, S2 37,480, S3 30,267 and Unknown 0.
- The browser checked Density, Severity and Combined, independent severity toggles, map pan and zoom, aggregate inspection, chart rendering, and table search, pagination and details. The nonpilot Miami selection has 3,100 observations. Both breakpoints exercise demo CRUD and cross-portal updates. [Desktop and mobile captures](browser-verification/phase-3/)
- Chicago scenario evidence shows a create adding one S3 to both routes, a severity change moving that count into S2, a coordinate change removing it from the first corridor while it remains in the alternate, and soft deletion restoring both routes and Government analytics to baseline. A validated location is inserted into the Citizen dropdown, renamed and withdrawn upon deactivation. [Raw measured counts, revisions and timings](PHASE_3_VERIFICATION.json)
- Tested rollback on audit failure, real concurrent optimistic conflicts, safe replay, writer grants, public denial, loopback Origin checks, and private-policy enforcement using controlled peers against real MySQL. Actual production private ingress and HTTPS/MySQL TLS remain unverified. [Write policy](GOVERNMENT_WRITE_POLICY.md)
- Phase 2's historical source rows, three road graphs and 112 selectable locations remain intact. The Government basemap comes from Natural Earth and is independent of Citizen graphs. [Heatmap engine](HEATMAP_ENGINE.md)

## Performance

The JSON report contains measured wall times and response sizes on local macOS with Docker MySQL. It separates cold and cached spatial responses and includes end-to-end Chromium interaction timings, mutation round trips, indexed MySQL query plans and Uvicorn RSS. These are local measurements under sequential test load. [Measured results](PHASE_3_VERIFICATION.json)

## Phase 4 prerequisites

The frozen `Hybrid_RF_KMeans_S20_W2_Adjusted` release is unchanged. Government uses manually entered recorded severity. Before enabling model integration, obtain `Final_Model/Final_Reference_Predictions.npz` or a verified equivalent, reproduce the original runtime and preprocessing, verify the exact 159-feature order and 30,000-row predictions, and reconcile the frozen temporal lookup in MySQL. Historical CRUD does not rebuild the model. [Model readiness](ML_INTEGRATION_READINESS.md)

The separate master specification and full-geography Citizen routing approval remain outstanding. Phase 3 uses the self-contained scope. Government analytics have full historical reach, while Citizen routes remain bounded to the three pilot areas.
