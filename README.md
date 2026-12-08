# Project K MySQL

Independent road-safety application with a public Citizen Portal and login-free Government Portal. The Citizen Portal provides native route comparisons, historical severity, and navigation simulation across three pilot areas. [Phase 1 handoff](docs/PHASE_1_HANDOFF.md)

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

The environment initializer writes independent, random local credentials into `.env` with mode 0600. Check `docker compose logs mysql` for the initial MySQL startup. Once ready, bootstrap the two schemas, migrate the operational schema, apply the read and audit grants, and start the server.

```sh
python -m scripts.bootstrap_database
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8018
```

Open [Project K](http://127.0.0.1:8018/), [Government Portal](http://127.0.0.1:8018/government), [Swagger](http://127.0.0.1:8018/docs) or [readiness](http://127.0.0.1:8018/api/v1/ready). Both portals open directly. Cities outside the three pilots retain their historical catalogue coverage.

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

Open [Citizen](http://127.0.0.1:8018/citizen) and select Los Angeles, Chicago, or Fort Collins. For scope, verification and remaining work see the [Phase 2 handoff](docs/PHASE_2_HANDOFF.md).

## Run regression and data verification

```sh
python -m scripts.verify_phase1
python -m scripts.verify_phase1 --verify-installed-data --historical-snapshot /path/to/V12/data/historical/historical.sqlite3 \
  --road-pbfs data/osm --model-artifacts /path/to/V12/data/artifacts
```

The full browser suite reads the installed pilot catalogue. It migrates the separate `project_k_mysql_test` database and uses it for all test writes. Full verification reads the operational MySQL schema and hashes external model files without opening the serialized estimators. For an existing compatible Chromium binary, set `PK_BROWSER_EXECUTABLE`. Set `PK_SCREENSHOTS` to save browser test captures to a chosen directory.

## Government write policy

The dashboard and both portals are public. `PK_WRITE_MODE=disabled` is the default. The backend denies Government mutation requests, and Phase 1 has no CRUD handlers. To prepare a loopback-only instance for the Phase 3 local demonstration, start it with these settings.

```sh
PK_WRITE_MODE=local-demo PK_WRITE_ORIGIN=http://127.0.0.1:8018 \
  python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8018
```

For a future private writer, configure `PK_WRITE_MODE=private-network`, an exact HTTPS `PK_WRITE_ORIGIN`, and explicit `PK_TRUSTED_WRITE_NETWORKS`. Separate the private listener from public ingress. See [Government write policy](docs/GOVERNMENT_WRITE_POLICY.md) for the deployment requirements and Phase 3 permissions.

Run the read-only route benchmark with `python -m scripts.benchmark_citizen --output data/phase2-benchmark.json`. Set `PK_PHASE2_SCREENSHOTS` to save populated pilot browser captures and interaction timings.

Production needs independent MySQL credentials, the database CA, and HTTPS. Build the runtime image with `docker build -t project-k-mysql .`. See [architecture](docs/ARCHITECTURE.md), [schema](docs/DATABASE_SCHEMA.md) and [API contracts](docs/API_CONTRACTS.md).
