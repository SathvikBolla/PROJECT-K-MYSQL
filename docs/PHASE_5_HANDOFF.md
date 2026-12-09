# Phase 5 handoff

**Overall status is PARTIAL.** The verified scope is the independent local application and both Docker profiles. Hosted deployment, final nationwide routing geography and exact master-spec reconciliation remain open.

| Readiness area | Status | Scope |
| --- | --- | --- |
| Local college demonstration | READY | Both portals, protected isolated edits, shared revisions and verified predictions |
| Full-feature protected deployment | READY WITH LIMITATIONS | Native loopback and isolated Docker loopback verified. Actual private ingress requires validation on the destination network. |
| Public read-only hosted deployment | READY WITH LIMITATIONS | Non-root image, least-privilege MySQL, local HTTPS, certificate-verified MySQL TLS and restart recovery verified. A hosted service awaits authorized infrastructure. |
| Full geographic coverage | NOT READY | Three bounded routing pilots. Wider catalogue approval and verified road imports are open. Government analytics cover the full historical inventory. |
| Original master-spec reconciliation | NOT READY | The exact master file remains unavailable. All 20 supplied embedded criteria are covered. |

Start a profile with the [deployment guide](DEPLOYMENT_GUIDE.md). The [demonstration guide](DEMONSTRATION_GUIDE.md) exercises the shared local origin. The [implementation report](FINAL_IMPLEMENTATION_REPORT.md) summarizes the data, security and model evidence.

The `v1.0.0-local.1` checkpoint covers local native and Linux ARM64 container acceptance. The final run passed 88 tests in 96.12 seconds, then completed the source, road, canonical model and fresh-container checks.

## Unified acceptance

After the exact datasets, model artifacts and independent Phase 4 reference have been provisioned, run:

```sh
python -m scripts.verify_phase5 \
  --artifacts /path/to/approved/artifacts \
  --historical-csv /path/to/US_Accidents_Last_200k.csv \
  --historical-snapshot /path/to/V12/historical.sqlite3 \
  --road-pbfs data/osm --test-csv data/phase4/canonical-test.csv \
  --reference data/phase4/independent-reference.npz \
  --reference-report data/phase4/independent-reference.json \
  --history-report data/phase4/import-operational.json \
  --report data/phase5-parity.json
```

The command runs the complete regression suite, rechecks operational data and roads, repeats independent MySQL parity, and provisions a fresh isolated Docker environment by default. Use `--verified-deployment-report` with a just-completed `scripts.verify_deployment` run when avoiding another lengthy import of identical pinned assets. See the [Phase 4 replay procedure](PHASE_4_HANDOFF.md#reproduce-independent-reference-and-parity) for creating the reference inputs.

For browser captures set `PK_SCREENSHOTS`, `PK_PHASE2_SCREENSHOTS`, `PK_PHASE3_SCREENSHOTS`, `PK_PHASE4_SCREENSHOTS`, and `PK_PHASE5_SCREENSHOTS` to writable destinations. For a current Chicago CRUD scenario JSON set `PK_PHASE3_EVIDENCE`. [Actual final report](PHASE_5_VERIFICATION.json)
