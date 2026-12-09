# Frozen Random Forest + K-Means integration

The approved model is `Hybrid_RF_KMeans_S20_W2_Adjusted`, ID `rf-kmeans`, version `rf-s20-w2-adjusted-7d1e7c9fa0bd`. The optimized release restores the original 120 estimators in order and preserves the fitted 159-column forest input, K-Means model, preprocessing and decision weights. The application multiplies raw probabilities in internal class order 1, 2, 3 by 1.0, 1.25 and 1.25 before choosing the maximum. Those scores are decision weights. Internal classes map to original severities 2, 3, 4 and display labels S1, S2, S3.

The inference transform comes from the pinned original source. The adaptations inject the MySQL lookup, restore only approved shards, and validate ordered features and metadata. [Input schema](ML_INPUT_SCHEMA.md) · [Parity results](ML_PARITY_REPORT.md)

## Availability

The application starts with `PK_ML_ENABLED=0`. Set it to `1` only on an explicitly protected instance with the independently verified lookup and an approved artifact directory. The Government portal and Citizen portal open directly in either configuration. Model status is separate from application readiness.

An eligible status or prediction request loads the model once in each process. The loader verifies the packaged parity evidence, runtime dependency versions, artifact hashes, full published lookup digest and exact startup fixture. Failure leaves inference unavailable for that process. Set `PK_ML_ARTIFACTS` on the server. Requests have no artifact or model selection. Use one worker on the writable demo to avoid duplicate model memory. The ordinary read-only instance does not load the model. The service permits one concurrent prediction per worker and returns HTTP 429 if busy.

Live inference reads the frozen lookup exclusively through MySQL. The runtime artifact directory may omit `fitted-history.sqlite3`. Keep trusted static model files read-only where practical. The approved manifest pins the original bundle SHA-256 and the ordered optimized shards. The large original monolithic bundle is unnecessary.

## Recorded severity and predictions

Government management can request a suggestion from original imported fields or from supplied source inputs for a manual record. The result identifies its source and model version. Recorded severity remains under the operator’s control, and saving is independent of model readiness. The prediction endpoint has no writes, audit events, dataset revisions, or effect on historical distributions, markers, advisories and heatmaps. It predicts traffic-impact severity. Its probabilities correspond to the three fitted severity classes for the submitted observation.

## Local runtime

Use Python 3.13 with `requirements.txt` and `requirements-ml.txt`. Development and browser tools are in `requirements-dev.txt`. The model-disabled application retains its existing Python 3.9+ runtime and dependency set. See the [handoff](PHASE_4_HANDOFF.md) for startup and verification.
