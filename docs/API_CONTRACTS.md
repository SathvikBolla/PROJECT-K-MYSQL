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

## Citizen Portal

| Method and path | Query or body | Result |
| --- | --- | --- |
| GET `/catalog/states` | None | State/DC codes and names, historical city counts and pilot city counts. |
| GET `/catalog/cities` | `state`, `cursor`, `limit` (maximum 250) | Stable city IDs, historical catalogue flag, and `partial` or `unavailable` routing. |
| GET `/catalog/locations` | `city_id` | Proven locations, name/context label, OSM identity, location and snap coordinates, distance, city timezone and current city local time. |
| POST `/routes/compare` | JSON `{city_id, origin_id, destination_id, departure}`, up to 2048 bytes | Route status, coverage, departure, endpoints, limitations, revision, timings, and up to three GeoJSON LineStrings with distance, duration, maneuvers, cumulative measures, evidence and advisory groups. |
| GET `/routes/{id}/observations` | `revision`, `cursor`, `limit` (maximum 200) | Stable route/revision, evidence status, full total and bounded page of public observations. |
| GET `/map/roads` | `city_id`, `south`, `west`, `north`, `east`, `detail` (0–2) | Bounded road display polylines, road class, optional name and attribution. |

Compare accepts an ISO local time or an ISO offset timestamp. JSON uses longitude before latitude. A native route with no matching observations is distinguishable from absent evidence. A known city outside the pilot has no selectable routing locations. HTTP 422 denotes invalid inputs or unsupported endpoints, 409 means the dataset revision changed, 404 can signal an evicted comparison, 429 signals route saturation, and 413 guards request size.

## Planned contracts

These paths describe Phase 3 and Phase 4. The server currently exposes only the implemented operations above.

| Phase | Proposed method and path | Access | Inputs and outputs |
| --- | --- | --- | --- |
| 3 | GET `/government/spatial` | Public | Query city, bounds, zoom, severity and date. Return aggregate cells with density, recorded severity distribution, revision and coverage metadata. |
| 3 | GET, POST `/government/accidents` | Public reads, configured private or local writes | Cursor or validated accident fields. Return stable ID, origin, normalized and original severity, coordinates, occurrence and entity version. |
| 3 | PATCH, DELETE `/government/accidents/{id}` | Configured private or local writes | Require an expected version, return 409 on conflict. Writes and soft deletions commit with the audit event and dataset revision. |
| 3 | GET, POST `/government/locations` | Public reads, configured private or local writes | Page or create places with stable IDs and provenance. |
| 3 | PATCH, DELETE `/government/locations/{id}` | Configured private or local writes | Versioned update or soft delete with a revision and audit entry. |
| 3 | GET `/government/audit-logs` | Private operational access, design pending | Return cursor-paged append-only events. |
| 4 | GET `/ml/model`, POST `/ml/predict` | Phase 4 exposure policy pending | Use the approved frozen release. Return model version, class mapping, raw class probabilities where approved and adjusted class decision. Return 503 until parity gates pass. |

Future list responses use bounded cursor pagination and stable sorting. WGS84 coordinates are validated at the request boundary and in storage. Keep source dates, exact related city/state identity and the historical provenance of each observation.
