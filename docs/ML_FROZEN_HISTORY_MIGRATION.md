# Frozen historical lookup migration

The original fitted lookup is published in the existing `ml_model_versions` and `ml_fitted_history` tables. No schema alteration is needed. The signed source timestamps are microseconds and the ordinal is preserved exactly. The 200,000 mutable operational accidents belong to a separate table and dataset revision sequence.

The importer verifies the pinned manifest and all 127 payloads before opening the original fitted SQLite source with `mode=ro&immutable=1`. It writes InnoDB batches of 2,000 rows in one transaction under a schema-scoped import lock. The model version row and lookup publish only after full counts, sums and ordered digests match. Reruns reconcile the installed release and perform zero inserts. A mismatched or partial release is rejected. No earlier migration file changes.

Digest serialization is ordered by binary level and key, descending integer timestamp, then descending ordinal. Each row encodes two big-endian unsigned 16-bit string lengths, the exact UTF-8 level and key bytes, and five signed 64-bit big-endian integers: timestamp, ordinal, count, total and high count. The same serializer independently streams both engines.

| Level | Rows | SHA-256 |
| --- | ---: | --- |
| City | 139,980 | `a3ef4f36c58d942ecd57beb41025c83f0b20cf762afdd4f01a72162cae9e6e0c` |
| County | 139,987 | `36e2691848c84cbf79f32f6371cdc7442296cff393fcfd35819c0c54bb729f9f` |
| Location | 139,987 | `82fa8c2e5845ee2c6779e8859d48530b99d4610cd8965d61416802e92b536413` |
| Location_Fine | 139,987 | `34eca1866d5b487bd6306755d29c0650e4a4b0dac1b2f7bae4bb12eb4f913fc6` |
| Street | 139,977 | `eccf63c877e617119b7a2552a8187a4b3f3a9d334d7cfa49809092cfb7bbb4a6` |
| All | **699,918** | `85be21c200e885791e97158537c1a7bfbcec7121e0afbe612c6024ecd5e25d58` |

One MySQL read-only snapshot covers the five levels for each inference batch. The indexed lateral query matches exact binary key bytes and selects `available < request_timestamp`, ordered by newest timestamp and then highest ordinal. A miss yields zero count, total and high count before applying the fitted smoothing. Tests use both engines to verify equality exclusion, one-microsecond cutoffs, tied timestamps, all levels, case-sensitive keys and missing keys.

The operational and demo readers have table-scoped `SELECT` grants only for the two model tables. The demo writer has no access to those tables. The dedicated migrator publishes the operational release. The local `--demo` option is explicitly limited to the local Docker database and uses its administrator connection. [Measured migration and reconciliation](PHASE_4_VERIFICATION.json)
