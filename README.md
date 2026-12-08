# Project K MySQL

Independent road-safety application with a public Citizen Portal and authenticated Government Portal. Phase 1 delivers the local foundation, historical data and three verified pilot road extracts. [Phase 1 handoff](docs/PHASE_1_HANDOFF.md)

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

The environment initializer writes independent, random local credentials into `.env` with mode 0600. Check `docker compose logs mysql` for the initial MySQL startup. Once ready, bootstrap the two schemas, migrate the operational schema, apply the runtime grants and create your own administrator.

```sh
python -m scripts.bootstrap_database
python -m scripts.migrate
python -m scripts.bootstrap_database --runtime-grants
python -m scripts.create_admin project-k-admin
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8018
```

Open [Project K](http://127.0.0.1:8018/), [Government sign-in](http://127.0.0.1:8018/government), [Swagger](http://127.0.0.1:8018/docs) or [readiness](http://127.0.0.1:8018/api/v1/ready). The administrator command asks for a password privately. The application stores a password hash.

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

## Verify Phase 1

```sh
python -m scripts.verify_phase1
python -m scripts.verify_phase1 --verify-installed-data --model-artifacts /path/to/V12/data/artifacts
```

The suite migrates the separate `project_k_mysql_test` database and uses it for all test writes. Full verification reads the operational MySQL schema and hashes external model files without opening the serialized estimators. For an existing compatible Chromium binary, set `PK_BROWSER_EXECUTABLE`. Set `PK_SCREENSHOTS` to save browser test captures to a chosen directory.

Production deployment requires a separately managed MySQL instance, its CA certificate, dedicated credentials, HTTPS and trusted proxy configuration. Build the runtime image using `docker build -t project-k-mysql .`. See [architecture](docs/ARCHITECTURE.md), [schema](docs/DATABASE_SCHEMA.md) and [API contracts](docs/API_CONTRACTS.md).
