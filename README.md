# Project K MySQL

Independent road-safety application with a public Citizen Portal and login-free Government Portal. The Citizen Portal uses configurable OSRM routing across its historical city catalogue, with Leaflet map tiles, route-specific historical severity and navigation simulation. Three native pilot graphs remain available offline. The Government Portal covers the full historical dataset with spatial and severity analysis plus accident and location management. [Phase 3 handoff](docs/PHASE_3_HANDOFF.md)

## Local setup

Use Python 3.9 or later and Docker with the Compose plugin. On macOS or Windows, launch Docker Desktop first. These commands use a shell such as Bash or Zsh. Windows users can run them in WSL.

```sh
git clone https://github.com/SathvikBolla/PROJECT-K-MYSQL.git
cd PROJECT-K-MYSQL
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m scripts.init_local_env
docker compose up -d mysql
```

The environment initializer writes independent, random local credentials into `.env` with mode 0600. Check `docker compose logs mysql` for the initial MySQL startup. Once ready, bootstrap the two schemas, migrate the operational schema, apply the public SELECT grants, and start the server.

```sh
python -m scripts.bootstrap_database
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8018
```

Open [Project K](http://127.0.0.1:8018/), [Government Portal](http://127.0.0.1:8018/government), [Swagger](http://127.0.0.1:8018/docs) or [readiness](http://127.0.0.1:8018/api/v1/ready). Both portals open directly. For online routing, search and details on the map, configure the approved providers before starting Uvicorn. [Provider configuration](docs/DEPLOYMENT_GUIDE.md#online-provider-configuration)

## Load approved data

Get the exact V12 inputs from the authorized sources in [historical reconciliation](docs/DATA_IMPORT_REPORT.md) and [geospatial coverage](docs/GEOSPATIAL_DATA_REPORT.md). An existing checkout can export the pinned SQLite file with `git show <commit>:data/historical/historical.sqlite3` into this project's ignored data directory. Import the historical dataset before the roads, since the city scopes originate in that dataset.

```sh
python -m scripts.import_history \
  --csv /path/to/US_Accidents_Last_200k.csv \
  --snapshot /path/to/V12/data/historical/historical.sqlite3 \
  --report data/historical-import.json
```

The data report names the precise source SHA-256 used in this run. With those same PBF files already placed under `data/osm/`, run the following commands.

```sh
python -m scripts.import_roads los-angeles data/osm/LosAngeles.osm.pbf \
  --sha256 e469db294144fa8bfd039a49cd0cff36d39e85b081b280ff806f91721af27e85 --report data/los-angeles-roads.json
python -m scripts.import_roads chicago data/osm/Chicago.osm.pbf \
  --sha256 b760cac2e57fdbfd98dcb9ed8ed38325ae64e245cd898349bf5664e807f2abd8 --report data/chicago-roads.json
python -m scripts.import_roads fort-collins data/osm/FortCollins.osm.pbf \
  --sha256 76b976955ed6cb0e0ed55a7523474310692a0d929a7a67d79b943d6a16c5a7cb --report data/fort-collins-roads.json
```

See the geospatial report for BBBike download links, snapshot identity and refresh behavior.

## Prepare the Citizen pilot catalogue

Existing Phase 2 databases already contain the additive routing and barrier tables. On a new installation, migrate and configure runtime grants after loading the road extracts. The enrichment and catalogue proof commands use the retained local PBFs and the verified Phase 1 candidate file.

```sh
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
python -m scripts.import_barriers data/osm
python -m scripts.validate_route_locations --save --report data/phase2-catalogue-validation.json
```

The offline profile supports Los Angeles, Chicago and Fort Collins. With online providers configured, select a historical city and search for two genuine places. [Citizen workflow](docs/CITIZEN_PORTAL.md) · [Restoration verification](docs/ROUTING_MAPPING_RESTORATION_REPORT.md)

## Start the isolated Government CRUD demo

Once the operational data and roads are installed, run from a fresh shell with the project virtual environment active.

```sh
python -m scripts.migrate
python -m scripts.setup_government_demo
set -a
source .env.phase3-demo
set +a
python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8019
```

Open the [Government demo](http://127.0.0.1:8019/government) and [Citizen demo](http://127.0.0.1:8019/citizen) at the same origin to see revision synchronization. The setup script keeps the demo in a separate MySQL schema and writes its credentials to an ignored file. Use a separate shell for the read-only instance and for verification.

## Run regression and data verification

```sh
python -m scripts.verify_phase3 \
  --historical-snapshot /path/to/V12/data/historical/historical.sqlite3 \
  --historical-csv /path/to/US_Accidents_Last_200k.csv \
  --road-pbfs data/osm --model-artifacts /path/to/V12/data/artifacts
```

The tests read the operational pilot and history without mutating it. Effectful checks write only to the isolated demo or dedicated test schema. For an existing compatible Chromium binary, set `PK_BROWSER_EXECUTABLE`. To save populated captures and scenario evidence, set `PK_PHASE3_SCREENSHOTS` and `PK_PHASE3_EVIDENCE`.

## Optional verified severity prediction

Phase 4 reuses the existing frozen Random Forest + K-Means release. The Government form can request an optional prediction while recorded severity remains manually controlled. Public and default startup keep the model disabled.

Use Python 3.13 and the versions in `requirements-ml.txt` to run the model. For artifact verification, frozen-history import, original reference replay, unified regression and a model-enabled loopback demo, follow the [Phase 4 handoff](docs/PHASE_4_HANDOFF.md). [Model API](docs/ML_INPUT_SCHEMA.md) · [Parity results](docs/ML_PARITY_REPORT.md)

## Government write policy

`PK_WRITE_MODE=disabled` is the default. Both portals, analytics and management reads open directly. The backend denies anonymous mutation and the ordinary runtime reader lacks accident and location write privileges. A trusted deployment can use `PK_WRITE_MODE=private-network`, exact HTTPS origin and explicit private CIDR ranges with separate writer credentials and a dedicated listener. [Government write policy](docs/GOVERNMENT_WRITE_POLICY.md)

Run the read-only route benchmark with `python -m scripts.benchmark_citizen --output data/phase2-benchmark.json`. Set `PK_PHASE2_SCREENSHOTS` to save populated pilot browser captures and interaction timings.

Production needs independent MySQL credentials, the database CA, and HTTPS. Build the runtime image with `docker build -t project-k-mysql .`. See [architecture](docs/ARCHITECTURE.md), [schema](docs/DATABASE_SCHEMA.md) and [API contracts](docs/API_CONTRACTS.md).


## Final release

Use [the deployment guide](docs/DEPLOYMENT_GUIDE.md) for the public and protected Docker build targets, fresh installation and TLS evidence. [Final acceptance](docs/FINAL_ACCEPTANCE_MATRIX.md) records the test scope and open geographic and hosted requirements. [Demonstration steps](docs/DEMONSTRATION_GUIDE.md) use genuine routes and an isolated writable dataset.
