# API contracts

All routes below use the `/api/v1` prefix. JSON errors use `{code, message, requestId}`. Government responses use `Cache-Control: no-store`. Both portals and ordinary read endpoints are available directly. Normal error codes include `403` for a denied Government write request, `422` for constraint validation and `503` for unavailable MySQL.

## Implemented

| Method and path | Access | Success response |
| --- | --- | --- |
| GET `/health` | Public | `{status: "ok"}` |
| GET `/ready` | Public | `{status: "ready"}` when the migration ledger is available and current |
| GET `/openapi.json` | Public | Live OpenAPI document |
| GET `/government/dataset-revision` | Public | `{revision: number or null}` |
| GET `/government/audit-status` | Public aggregate status | `{latest_entry: number or null}` |

`/docs` provides Swagger UI in development. Government mutation requests are denied with `dataset_writes_disabled` by default. [Deployment policy](GOVERNMENT_WRITE_POLICY.md)

## Planned contracts

These paths describe Phase 2 through Phase 4. The server currently exposes only the implemented operations above.

| Phase | Proposed method and path | Access | Inputs and outputs |
| --- | --- | --- | --- |
| 2 | GET `/catalog/states`, `/catalog/cities`, `/catalog/locations` | Public | Query by state, city and cursor. Return IDs, labels, coordinates and coverage status. Historical city inventory and road coverage are independent. |
| 2 | POST `/routes/compare` | Public | Accept origin and destination IDs. Return alternatives with GeoJSON linework in longitude/latitude order, distance in metres, estimated travel time when supported, maneuvers, recorded severity counts and dataset revision. Use 422 for unsupported locations or no route. |
| 2 | GET `/routes/{id}/observations` | Public | Query by revision, corridor width, cursor and limit. Return route-specific historical observations, coverage and S1/S2/S3/Unknown totals. |
| 3 | GET `/government/spatial` | Public | Query city, bounds, zoom, severity and date. Return aggregate cells with density, recorded severity distribution, revision and coverage metadata. |
| 3 | GET, POST `/government/accidents` | Public reads, configured private or local writes | Cursor or validated accident fields. Return stable ID, origin, normalized and original severity, coordinates, occurrence and entity version. |
| 3 | PATCH, DELETE `/government/accidents/{id}` | Configured private or local writes | Require an expected version, return 409 on conflict. Writes and soft deletions commit with the audit event and dataset revision. |
| 3 | GET, POST `/government/locations` | Public reads, configured private or local writes | Page or create places with stable IDs and provenance. |
| 3 | PATCH, DELETE `/government/locations/{id}` | Configured private or local writes | Versioned update or soft delete with a revision and audit entry. |
| 3 | GET `/government/audit-logs` | Private operational access, design pending | Return cursor-paged append-only events. |
| 4 | GET `/ml/model`, POST `/ml/predict` | Phase 4 exposure policy pending | Use the approved frozen release. Return model version, class mapping, raw class probabilities where approved and adjusted class decision. Return 503 until parity gates pass. |

Future list responses use bounded cursor pagination and stable sorting. WGS84 coordinates are validated at the request boundary and in storage. Keep source dates, exact related city/state identity and the historical provenance of each observation.
