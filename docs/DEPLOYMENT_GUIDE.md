# Project K deployment guide

The independent application is served by two verified build targets. Both start in the read-only profile unless the protected instance is explicitly configured. The verified Docker architecture is Linux ARM64 on Docker Desktop for macOS ARM64. Host development was verified on macOS ARM64. Other architectures and provider plans are unverified.

| Profile | Image target | Python | Runtime |
| --- | --- | --- | --- |
| Public read-only | `public` | 3.12 | Both portals, navigation, Government analytics and record inspection. Model packages and artifacts are unnecessary. |
| Protected demo | `protected` | 3.13 | Same read scopes plus accident and location CRUD and optional verified predictions. Loopback for a local demo or an explicitly configured trusted private listener. |

## Exact data and dependency acquisition

1. Check out the independent repository. Create a separate Python 3.13 environment and install `requirements-dev.txt` and `requirements-ml.txt`. PyYAML 6.0.3 is needed only when executing the isolated original reference module. Install Chromium for browser acceptance.
2. Obtain the pinned historical CSV and V12 SQLite snapshot described in the [import report](DATA_IMPORT_REPORT.md). Obtain the three exact BBBike/OSM PBFs listed in the [road-source inventory](GEOSPATIAL_DATA_REPORT.md), retaining attribution. Use verified cached bytes when available. SHA-256 verification rejects current extracts that differ from the approved snapshots.
3. Obtain the approved optimized `data/artifacts/` directory from the authorized V12 release at the [pinned commit](https://github.com/SathvikBolla/PROJECT-K-PS17/tree/7da20300084abb81b534f6ff55b0c63057f9603f). Verify all payloads using `python -m scripts.verify_model /path/to/artifacts`. The frozen SQLite file is used offline for importing. A runtime mount can contain only the manifest, verified sharded model and preprocessing CSVs.
4. Initialize MySQL and install history, roads, barriers, location proofs and the fitted lookup using the [README](../README.md#local-setup) and [frozen lookup instructions](PHASE_4_HANDOFF.md#prepare-the-model-enabled-environment). The bootstrap and import commands reconcile existing releases. A conflicting checksum or an incomplete release is rejected.

## Install the ordinary local profiles

From the repository root, after provisioning the history and roads:

```sh
python -m scripts.import_us_geography
python -m pip install -r requirements-geography.txt
python -m scripts.fetch_citizen_road_sources --local-streets
python -m scripts.import_citizen_roads
python -m scripts.serve_local public
```

Use a fresh shell with Python 3.13 and its ML dependencies for the writable demo:

```sh
python -m scripts.setup_government_demo
python -m scripts.import_fitted_history /path/to/approved/artifacts --demo
python -m scripts.import_us_geography --demo
python -m scripts.import_citizen_roads --demo
python -m scripts.serve_local demo --artifacts /path/to/approved/artifacts
```

Both demo portals use the same origin and the separate `project_k_mysql_demo` schema. Keep the generated mode-0600 environment file private. The bounded demo copies approved records and pilot envelopes once and preserves an existing demo database on reruns.

## Deploy the public container

```sh
docker build --target public -t project-k-mysql:public .
docker build --target protected -t project-k-mysql:protected .
```

Provision a separately authorized MySQL service on a private network with persistent storage. Use an administrative connection to apply migrations and import the exact snapshots. Provision the app account with table-scoped SELECT grants, including SELECT on the audit status table. The local grant helper can apply these grants to the local MySQL host. Apply an equivalent reviewed grant set for hosted MySQL.

Create a mode-0600 env file outside the image with `PK_ENV=production`, `PK_WRITE_MODE=disabled`, `PK_ML_ENABLED=0`, `PK_DB_HOST`, `PK_DB_PORT`, `PK_DB_NAME=project_k_mysql`, `PK_DB_USER`, `PK_DB_PASSWORD`, and `PK_DB_TLS_CA=/run/db-ca/ca.pem`. Set the hostname to a SAN on the MySQL server certificate. Keep the migrator, root and writer credentials on separate administrative surfaces.

The example below uses Uvicorn TLS directly. A production edge proxy serving the public read-only profile is also supported through the same application boundary. Provide real certificates, a private Docker network reaching MySQL, and a listener permitted by the hosting operator.

```sh
docker run --name project-k-public --network project-k-private \
  --env-file /secure/project-k-public.env \
  --mount type=bind,source=/secure/mysql-ca,target=/run/db-ca,readonly \
  --mount type=bind,source=/secure/https,target=/run/https,readonly \
  --publish 443:8000 project-k-mysql:public \
  uvicorn backend.main:app --no-proxy-headers --host 0.0.0.0 --port 8000 \
  --ssl-certfile=/run/https/cert.pem --ssl-keyfile=/run/https/key.pem
```

Mount certificates with read permission for UID 10001. Monitor `/api/v1/health` and `/api/v1/ready` separately. Check HTTPS and MySQL TLS identity, persistence, connection recovery and public write denial in the actual hosted environment before claiming hosted readiness.

## Run the protected image on isolated loopback

The local container profile binds Uvicorn to **container loopback** and publishes no port. This preserves the same direct-peer and Origin checks under Docker Desktop NAT. Use the native loopback profile above for an interactive host browser demonstration. An actual private HTTPS deployment needs a separate private listener with verified CIDRs, certs and source-peer handling.

The demo env file for the container uses the dedicated demo reader and writer, the internal MySQL hostname and CA, `PK_ENV=development`, `PK_WRITE_MODE=local-demo`, `PK_WRITE_ORIGIN=http://127.0.0.1:8000`, `PK_ML_ENABLED=1` and `PK_ML_ARTIFACTS=/frozen`.

```sh
docker run --name project-k-protected --network project-k-private \
  --env-file /secure/project-k-demo.env \
  --mount type=bind,source=/secure/mysql-ca,target=/run/db-ca,readonly \
  --mount type=bind,source=/secure/verified-runtime-model,target=/frozen,readonly \
  project-k-mysql:protected \
  uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8000
docker exec project-k-protected python -c \
  'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/api/v1/ml/model").status)'
```

For model status use `/api/v1/ml/model`. Keep one model worker per instance. After exercising the model and all three pilot graphs, the Mac demo reached a sampled 507 MiB RSS and the Linux ARM64 protected worker reached 528 MiB RSS. Docker reported 468 MiB of container memory for that Linux sample. Start resource planning with at least 1 GiB for a single protected app worker and additional headroom for concurrent traffic. Size MySQL separately for the imported data and its buffer pool. Validate the chosen provider with the combined workload before accepting a plan. [Measured workload](PHASE_5_VERIFICATION.json)

## Reproduce the isolated deployment acceptance

Run from the provisioned developer environment with Docker, OpenSSL and the exact source paths. The verifier creates a new Venv, Docker network, MySQL volume, CA and credentials. It imports onto that isolated volume and removes only its generated resources when done.

```sh
python -m scripts.verify_deployment \
  --historical-csv /path/to/US_Accidents_Last_200k.csv \
  --historical-snapshot /path/to/V12/historical.sqlite3 \
  --road-pbfs data/osm --artifacts /path/to/approved/artifacts \
  --report data/phase5-fresh.json
```

The local test uses certificate-verified HTTPS and MySQL TLS. Hosted deployment requires separate authorized infrastructure, resources and a testable network boundary. [Acceptance status](FINAL_ACCEPTANCE_MATRIX.md)

## Online provider configuration

For the local demonstration use `python -m scripts.serve_local public` on port 8018 and `python -m scripts.serve_local demo` on port 8019. Import the city catalogue and mapped choices with the ordinary local profile commands above. [Automatic location data](AUTOMATIC_LOCATION_DROPDOWNS.md) The launcher keeps the public profile read-only and loads the isolated demo's protected policy and credentials on loopback. Add `--artifacts /path/to/approved/artifacts` to enable the verified model on the protected profile with Python 3.13. Add `--offline` for a deliberate outbound-service-free demo.

The local launcher defaults to FOSSGIS OSRM driving, Nominatim explicit search and USGS The National Map tiles. Operators can override the defaults in the base ignored `.env` or through environment variables. For direct Uvicorn and containers, configure the services explicitly. Use equivalent table-level SELECT grants on the `citizen_geography_*` and `citizen_road_*` tables in hosted MySQL.

```sh
export PK_OSRM_URL=https://routing.openstreetmap.de/routed-car
export PK_OSRM_PROFILE=driving
export PK_PLACE_SEARCH_URL=https://nominatim.openstreetmap.org
export PK_TILE_URL='https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}'
```

- FOSSGIS allows one start per second at most and prohibits heavy use. Public Nominatim accepts deliberate low-volume searches with identification and caching. City filtering is local, and the places search runs on explicit submission. [FOSSGIS policy](https://routing.openstreetmap.de/about.html) · [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/)
- The two local listeners share a per-service request budget. For sustained or multi-host use, configure services that authorize the expected combined traffic. Keep one worker for the in-memory place selections and route evidence, or use a deployment design that keeps those requests on the same worker.
- `PK_OSRM_FALLBACK_URL` accepts one independently operated OSRM-compatible driving service. An alias of the primary public service cannot serve as its backup. Change `PK_OFFLINE_FALLBACK` to `0` if the native fallback is unwanted. Provider timeouts, pacing, capacity and caching remain configurable and bounded.
- Browser tiles use the configured source and attribution. Use `PK_TILE_CREDIT` and `PK_TILE_CREDIT_URL` with replacement providers. The USGS service supplies public-domain base tiles. OpenStreetMap Standard tiles are an alternative when authorized by its policy. Keep the map input and provider configuration independent of Government write access. [USGS National Map services](https://apps.nationalmap.gov/services/) · [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/)
- Routing sends two endpoint coordinates. Search sends explicitly entered text with city and state as applicable. Tile requests expose the viewed map area to the configured map provider. Use public locations when demonstrating the service.
