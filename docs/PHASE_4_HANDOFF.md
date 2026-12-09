# Phase 4 handoff

The existing Random Forest + K-Means model matched the original startup fixture and the independent 30,000-row pinned-reference replay. Both model tables were reconciled in operational and demo MySQL. The default public instance is model-disabled. The dedicated loopback demo can serve verified predictions inside the existing Government form.

## Prepare the model-enabled environment

Keep the existing virtual environment for the model-disabled instance. Create a separate Python 3.13 environment. PyYAML is used by the offline original contract loader.

```sh
python3.13 -m venv .venv-phase4
source .venv-phase4/bin/activate
python -m pip install -r requirements-dev.txt -r requirements-ml.txt PyYAML==6.0.3
python -m playwright install chromium
export PK_MODEL_ASSETS=/path/to/approved/V12/data/artifacts
python -m scripts.verify_model "$PK_MODEL_ASSETS"
python -m scripts.migrate
python -m scripts.import_fitted_history "$PK_MODEL_ASSETS"
python -m scripts.setup_government_demo
python -m scripts.import_fitted_history "$PK_MODEL_ASSETS" --demo
```

The original PBFs, accident rows and model files remain in their existing locations. The optimized pins and the separately held fitted SQLite source are required for migration and offline verification. The runtime directory needs only the 126 approved transform and estimator payloads and their manifest. [Impact and permissions](ML_FROZEN_HISTORY_MIGRATION.md)

## Reproduce independent reference and parity

Use an authorized local checkout of the original repository. These commands copy pinned files into the independent checkout's ignored verification directory. Keep both working environments separate from the reference repository.

```sh
export PK_V12_REPO=/path/to/PROJECT-K-PS17
export PK_SOURCE_CSV=/path/to/US_Accidents_Last_200k.csv
export PK_SOURCE_SNAPSHOT=/path/to/V12/data/historical/historical.sqlite3
export PK_PHASE4_DATA=data/phase4
mkdir -p "$PK_PHASE4_DATA/reference"
git -C "$PK_V12_REPO" archive 7da20300084abb81b534f6ff55b0c63057f9603f \
  backend/inference.py backend/model_storage.py backend/release.py backend/b8_model_pin.py \
  contracts/openapi.shared.proposed.yaml contracts/openapi.v12.yaml data/startup-parity.json \
  | tar -x -C "$PK_PHASE4_DATA/reference"
git -C "$PK_V12_REPO" show \
  2cecd1307e4d9177016f4e0eb4b419b614cde76a:data/historical/Project_K_Test_Raw.csv \
  > "$PK_PHASE4_DATA/canonical-test.csv"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m scripts.replay_ml_reference \
  --reference "$PK_PHASE4_DATA/reference" --artifacts "$PK_MODEL_ASSETS" \
  --source-csv "$PK_SOURCE_CSV" --snapshot "$PK_SOURCE_SNAPSHOT" \
  --test-csv "$PK_PHASE4_DATA/canonical-test.csv" \
  --output "$PK_PHASE4_DATA/independent-reference.npz" \
  --summary "$PK_PHASE4_DATA/independent-reference.json"
python -m scripts.import_fitted_history "$PK_MODEL_ASSETS" > "$PK_PHASE4_DATA/import-operational.json"
python -m scripts.verify_phase4 \
  --historical-csv "$PK_SOURCE_CSV" --historical-snapshot "$PK_SOURCE_SNAPSHOT" --road-pbfs data/osm \
  --artifacts "$PK_MODEL_ASSETS" --test-csv "$PK_PHASE4_DATA/canonical-test.csv" \
  --reference "$PK_PHASE4_DATA/independent-reference.npz" \
  --reference-report "$PK_PHASE4_DATA/independent-reference.json" \
  --history-report "$PK_PHASE4_DATA/import-operational.json" \
  --report "$PK_PHASE4_DATA/mysql-parity.json"
```

The unified run passed 85 tests in 87.42 seconds and repeated the complete numerical comparison and operational integrity verification. The frozen output contains row-level model data and stays in the ignored directory. Choose a new output path to replay again. The unified command runs all tests and repeats operational data and model integrity checks, startup inference and canonical MySQL parity. Set `PK_BROWSER_EXECUTABLE` for an existing Chromium installation and `PK_PHASE4_SCREENSHOTS` to capture Chrome results. [Measured results](PHASE_4_VERIFICATION.json)

## Run the model-enabled demo

In a fresh shell with the Python 3.13 environment active:

```sh
set -a
source .env.phase3-demo
set +a
PK_ML_ENABLED=1 PK_ML_ARTIFACTS="$PK_MODEL_ASSETS" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8019
```

Open the [Government demo](http://127.0.0.1:8019/government), then choose Dataset Management and edit an imported accident. Expand **Optional severity prediction**. The same local origin serves [Citizen](http://127.0.0.1:8019/citizen).

## Run the default model-disabled instance

In an ordinary shell without the demo environment:

```sh
PK_ML_ENABLED=0 PK_WRITE_MODE=disabled \
  python -m uvicorn backend.main:app --no-proxy-headers --host 127.0.0.1 --port 8018
```

Public startup, historical analytics and routing do not depend on the optional model. The exact archived NPZ is still absent. The independently replayed pinned reference satisfies the alternate acceptance gate. Production private HTTPS ingress is outside the local verification, and phase work stopped after Phase 4.
