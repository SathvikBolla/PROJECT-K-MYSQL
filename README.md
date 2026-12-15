# Project K MySQL

Independent road-safety application with login-free Citizen and Government Portals. The Citizen Portal supports 50 US states and Washington, DC, with automatic driving routes, Leaflet maps, route-specific historical evidence and navigation simulation. The Government Portal uses the complete original historical dataset and preserves protected accident and location management. [Citizen coverage and verification](docs/CITIZEN_NATIONWIDE_COVERAGE.md)

## Local setup

Use Python 3.12 or later and Docker with the Compose plugin. On macOS or Windows, launch Docker Desktop first. These commands use a shell such as Bash or Zsh. Windows users can run them in WSL.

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

The environment initializer writes independent, random local credentials into `.env` with mode 0600. Check `docker compose logs mysql` for the initial MySQL startup. Once ready, bootstrap the two schemas, migrate the operational schema, apply the public SELECT grants, and prepare the data imports below.

```sh
python -m scripts.bootstrap_database
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
```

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

## Preserve or prepare offline routing

Existing Phase 2 databases already contain the additive routing and barrier tables. On a new installation, migrate and configure runtime grants after loading the road extracts. The enrichment and catalogue proof commands use the retained local PBFs and the verified Phase 1 candidate file.

```sh
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
python -m scripts.import_barriers data/osm
python -m scripts.validate_route_locations --save --report data/phase2-catalogue-validation.json
```

The offline engine retains its Los Angeles, Chicago and Fort Collins road graphs. Online routes work independently of the offline data.

## Import the US city catalogue and start the Citizen Portal

The geography importer reads pinned Census and USGS archives. It creates separate geography records, associates historical cities where verified and leaves the original accident foreign keys in place. Run it after historical import so aliases and saved places can be linked. Existing installations can run the importer directly.

```sh
python -m scripts.import_us_geography
python -m pip install -r requirements-geography.txt
python -m scripts.fetch_citizen_road_sources --local-streets
python -m scripts.import_citizen_roads
python -m scripts.resolve_citizen_road_gaps apply --profile public docs/browser-verification/citizen-road-gaps/supplement.json
python -m scripts.serve_local public
```

Open [Project K](http://127.0.0.1:8018/), the [Citizen Portal](http://127.0.0.1:8018/citizen), the [Government Portal](http://127.0.0.1:8018/government) or [Swagger](http://127.0.0.1:8018/docs). In the Citizen Portal, select a state and city, choose two automatically populated locations, then select **Find Routes**. Search and map pins provide additional choices. The launcher supplies the local provider defaults. [Provider configuration](docs/DEPLOYMENT_GUIDE.md#online-provider-configuration)

## Start the isolated Government CRUD demo

Once the operational data and roads are installed, run from a fresh shell with the project virtual environment active.

```sh
python -m scripts.setup_government_demo
python -m scripts.import_us_geography --demo
python -m scripts.import_citizen_roads --demo
python -m scripts.resolve_citizen_road_gaps apply docs/browser-verification/citizen-road-gaps/supplement.json
python -m scripts.serve_local demo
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

`PK_WRITE_MODE=disabled` is the default. Both portals, analytics and management reads open directly. The backend denies anonymous mutation and the ordinary runtime reader lacks accident and location write privileges. The ngrok editor profile uses a private password, HTTPS session cookie and CSRF token to authorize Government changes and ML prediction against the isolated demo schema. A separate trusted deployment can also use `PK_WRITE_MODE=private-network` with a narrow private ingress. [Government write policy](docs/GOVERNMENT_WRITE_POLICY.md)

Run the read-only route benchmark with `python -m scripts.benchmark_citizen --output data/phase2-benchmark.json`. Set `PK_PHASE2_SCREENSHOTS` to save populated pilot browser captures and interaction timings.

Production needs independent MySQL credentials, the database CA, and HTTPS. Build the runtime image with `docker build -t project-k-mysql .`. See [architecture](docs/ARCHITECTURE.md), [schema](docs/DATABASE_SCHEMA.md) and [API contracts](docs/API_CONTRACTS.md).


## Final release

Use [the deployment guide](docs/DEPLOYMENT_GUIDE.md) for the public and protected Docker build targets, fresh installation and TLS evidence. [Final acceptance](docs/FINAL_ACCEPTANCE_MATRIX.md) records the test scope and open geographic and hosted requirements. [Demonstration steps](docs/DEMONSTRATION_GUIDE.md) use genuine routes and an isolated writable dataset.

Use `./start_project.sh`, `./status_project.sh`, and `./stop_project.sh` from the repository root to run the public ngrok deployment with protected editor access on the Mac. The [ngrok Free deployment guide](docs/NGROK_DEPLOYMENT_GUIDE.md) covers private editor setup, sign-in, security checks and the separately protected local demonstration.
