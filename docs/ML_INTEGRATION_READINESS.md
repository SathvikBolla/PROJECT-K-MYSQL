# ML integration readiness

Phase 4 passed startup and held-out parity using the independently replayed pinned runtime. Verified inference is available in the explicit local demo and remains disabled by default. [Phase 4 handoff](PHASE_4_HANDOFF.md) · [Parity report](ML_PARITY_REPORT.md)

The approved release is `Hybrid_RF_KMeans_S20_W2_Adjusted`, ID `rf-kmeans`, version `rf-s20-w2-adjusted-7d1e7c9fa0bd`. Reference source is V12 commit `7da20300084abb81b534f6ff55b0c63057f9603f`.

## Verified artifacts

The optimized manifest matched the reference SHA-256 `543050ab42f5809cdb61b464dd18e8aacc3addd50c82efd1a70d543f3d61b837`. The verifier checked **127 payloads** by SHA-256, including the 120 estimator shards, `bundle-metadata.joblib`, `forest-shell.joblib`, `fitted-history.sqlite3` and four preprocessing CSVs for numerical parameters, Boolean parameters, category vocabulary and encoded feature order. Static inspection of the hash-verified metadata shows decision multipliers **1.0, 1.25, 1.25** for internal classes **1, 2, 3**. These map to original dataset severities **2, 3, 4**. The adjusted decision is the argmax of raw forest class probabilities multiplied by the frozen weights.

During Phase 1–3 inspection, the verified branch contained the optimized release. The original monolithic `Project_K_RF_KMeans_Final_Bundle.joblib` and `Final_Model/Final_Reference_Predictions.npz` were absent from the branch and inspected local release directories. The monolithic package is optional if optimized-release parity holds. Full row-level parity requires the reference NPZ or a verified equivalent. Initial verification used hashes and static byte inspection. Phase 4 preserved the original model bytes and satisfied the alternate parity gate without the archived NPZ.

## Frozen lookup

The verified SQLite file has 699,918 rows across City, County, Location, Location_Fine and Street. Its columns are `level, key, available, count, total, high_count, ordinal`. No duplicate composite key was found. The source query selects the most recent observation with `available < request_timestamp` in microseconds, then the highest ordinal on ties. MySQL migration 002 preserves byte-exact keys and signed timestamps. Phase 4 migrated and reconciled all 699,918 rows without recomputing statistics. Tests compare original lookups against MySQL. [Migration](ML_FROZEN_HISTORY_MIGRATION.md)

## Reproducible acquisition and parity

From an authorized checkout of [the pinned V12 commit](https://github.com/SathvikBolla/PROJECT-K-PS17/tree/7da20300084abb81b534f6ff55b0c63057f9603f), keep the intact `data/artifacts/` directory outside the application image and run `python -m scripts.verify_model /path/to/V12/data/artifacts`.

The verified replay used the frozen runtime with NumPy 2.3.5, pandas 2.3.3, SciPy 1.16.3, scikit-learn 1.7.2 and joblib 1.5.2 from the inspected V12 lock. The retained transform preserves fitted clipping, scaling, imputation, category order, missingness, historical aggregates, road type and fitted K-Means one-hot features. Verification compared the exact 159-column order and values, startup fixture, raw class probabilities, clusters, weighted decisions and original class labels. Missing and unseen inputs were exercised. [Input schema](ML_INPUT_SCHEMA.md)
