# MySQL schema

MySQL 8.4 exclusively stores runtime data. Local Compose exposes `127.0.0.1:33306`. Operational data lives in `project_k_mysql`, with isolated fixtures in `project_k_mysql_test`. The SQL ledger validates each migration's SHA-256. MySQL DDL auto-commits, so each table-creation statement uses `IF NOT EXISTS` and seed changes are repeatable. DML writers use InnoDB transactions. See the [migration files](../database/migrations/).

```mermaid
erDiagram
    CITIZEN_GEOGRAPHY_STATES ||--o{ CITIZEN_GEOGRAPHIES : contains
    CITIZEN_GEOGRAPHIES ||--o{ CITIZEN_GEOGRAPHY_LINKS : cited_by
    CITIES ||--o| CITIZEN_GEOGRAPHY_LINKS : reconciled_through
    CITIZEN_GEOGRAPHY_STATES ||--o{ CITIZEN_ROAD_POINTS : supplies
    CITIZEN_ROAD_POINTS ||--o{ CITIZEN_ROAD_CHOICES : offered_as
    STATES ||--o{ CITIES : contains
    STATES ||--o{ ACCIDENTS : scopes
    CITIES o|--o{ ACCIDENTS : scopes
    CITIES ||--o{ LOCATIONS : lists
    CITIES ||--o| ROAD_EXTRACTS : has
    ROAD_EXTRACTS ||--o{ ROAD_NODES : contains
    ROAD_EXTRACTS ||--o{ ROAD_RESTRICTIONS : preserves
    ROAD_NODES ||--o{ ROAD_EDGES : starts
    ROAD_NODES ||--o{ ROAD_EDGES : ends
    ROAD_NODES o|--o{ LOCATIONS : snaps
    SEVERITY_CATEGORIES ||--o{ ACCIDENTS : classifies
    GOVERNMENT_ROLES ||--o{ GOVERNMENT_USERS : grants
    GOVERNMENT_USERS ||--o{ GOVERNMENT_SESSIONS : authenticates
    GOVERNMENT_USERS o|--o{ AUDIT_LOGS : acts
    GOVERNMENT_USERS o|--o{ DATASET_REVISIONS : acts
    DATASET_REVISIONS ||--o{ ACCIDENTS : records
    DATASET_REVISIONS o|--o{ AUDIT_LOGS : logs
    ML_MODEL_VERSIONS ||--o{ ML_FITTED_HISTORY : owns
```

| Table | Key and purpose |
| --- | --- |
| `states`, `cities` | Postal state code and exact source city spelling. Cities are unique within a state. |
| `citizen_geography_states`, `citizen_geographies` | Independent 50-state and DC navigation catalogue with namespaced source identifiers, coordinates and provenance. |
| `citizen_geography_links` | At most one source-backed place for an original historical city ID. Composite foreign keys enforce the same state in both tables. Operational and demo readers have SELECT access. [Source inventory](CITIZEN_NATIONWIDE_COVERAGE.md) |
| `citizen_road_points`, `citizen_road_choices`, `citizen_road_imports` | Source road vertices and archive hashes for the automatic Citizen lists. Each assignment relates a stable geographic selection to a point in its state. Existing runtime database accounts receive SELECT only. [Road catalogue and audit](AUTOMATIC_LOCATION_DROPDOWNS.md) |
| `accidents` | Source namespace and source ID make repeat imports identifiable. The composite city and state FK blocks mismatches. Records support nullable city, original severity, range-checked start and end coordinates, event dates and source timezone, description, roads and weather, provenance JSON, update version and soft deletion. The raw CSV payload preserves all 46 input columns. |
| `severity_categories` | S1 Low, S2 Moderate, S3 High and Unknown. Raw values 2, 3 and 4 map to S1, S2 and S3. |
| `locations` | Named active location with immutable source ID, city, coordinates and optional matching road node and snap distance. |
| `road_extracts` | One staged graph per city, with a digest, revision and input bounds. |
| `road_nodes`, `road_edges` | Extract ID and OSM IDs anchor stable segment identity and both references. Edge indexes cover both directions. The geometry column is a MySQL `LINESTRING` with longitude as X and latitude as Y. Node and accident composite coordinate indexes support bounding-box filters. |
| `road_restrictions` | Source OSM relation ID, members and restriction tags. Used by the Citizen planner to enforce maneuvers. |
| `road_node_barriers`, `road_barrier_imports` | Retained OSM barrier tags keyed to existing nodes, with source hash and import count. |
| `routing_location_checks` | Stable location, graph/input digests, observed anchor and time for pilot reachability. |
| `government_users`, `government_roles`, `government_sessions` | Legacy staff identities, role codes and historical session storage retained by the original migrations. The runtime account has no table grants for these tables. |
| `audit_logs`, `dataset_revisions` | Append-only import and change history, including any legacy session events, and ordered data revisions. The public runtime account has SELECT-only grants. The protected writer has INSERT on audit entries and lacks audit update and delete privileges. |
| `ml_model_versions`, `ml_fitted_history` | Frozen artifact identity and byte-exact lookup keys plus signed integer timestamps, tie-break ordinal and statistics. Key order supports searching backward by availability and ordinal. Phase 4 published and reconciled 699,918 immutable fitted rows in each installed local schema. The reader has SELECT-only access and the writer has no model table grants. [Frozen lookup](ML_FROZEN_HISTORY_MIGRATION.md) |
| `schema_migrations` | Applied filenames and contents digests. |

Future accident updates should bind `WHERE id = ? AND version = ?` using driver placeholders, increment the version in SQL and inspect affected rows. Write the revision and audit entry through the same cursor and transaction as the update. The historical import writes one revision for the release in the same transaction as the batch and accounting results.

## Login-free attribution

Existing staff tables and foreign keys preserve legacy history. Migration [007](../database/migrations/007_government_mutations.sql) replaces the legacy Government creation check with explicit anonymous/system attribution or the retained legacy FK. It leaves the historical source-payload check, original severity, spatial constraints and state/city composite key intact. The first six migration files stay unchanged.

The migration adds accident change actor, source reference, idempotency UUID and hash, and active ID and date indexes. Locations gain version, change actor, deactivation time, linked dataset revision and create idempotency fields. A single InnoDB lock row serializes application mutations so committed revision IDs reflect publication order. Row changes, their dataset revision and the append-only audit are written together. The writer uses column-scoped UPDATE and has no hard-delete grant. [Write policy](GOVERNMENT_WRITE_POLICY.md)
