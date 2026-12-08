# API contracts

All routes below use the `/api/v1` prefix. JSON errors use `{code, message, requestId}`. Government responses use `Cache-Control: no-store`. Authenticated requests send an `Authorization: Bearer <token>` header. Normal error codes include `401` for invalid credentials or a missing, expired or revoked session, `403` for permission denial, `422` for constraint validation, `429` for sign-in rate limits and `503` for unavailable MySQL.

## Implemented

| Method and path | Access | Success response |
| --- | --- | --- |
| GET `/health` | Public | `{status: "ok"}` |
| GET `/ready` | Public | `{status: "ready"}` when the migration ledger is available and current |
| GET `/openapi.json` | Public | Live OpenAPI document |
| POST `/government/auth/login` | Public, rate-limited | Accepts `{username, password}`, returns `{access_token, token_type, expires_in, user}` |
| GET `/government/auth/session` | Staff session | `{username, role, permissions}` |
| POST `/government/auth/logout` | Staff session | HTTP 204 after revocation |
| GET `/government/dataset-revision` | Viewer and above | `{revision: number or null}` |
| GET `/government/audit-status` | Administrator | `{latest_entry: number or null}` |

`/docs` provides Swagger UI in development. Role values are `viewer`, `editor` and `administrator`. Permissions are cumulative with `government:read`, then `accidents:write`, then `government:admin`.

## Planned contracts

These paths describe Phase 2 through Phase 4. The server currently exposes only the implemented operations above.

| Phase | Proposed method and path | Access | Inputs and outputs |
| --- | --- | --- | --- |
| 2 | GET `/catalog/states`, `/catalog/cities`, `/catalog/locations` | Public | Query by state, city and cursor. Return IDs, labels, coordinates and coverage status. Historical city inventory and road coverage are independent. |
| 2 | POST `/routes/compare` | Public | Accept origin and destination IDs. Return alternatives with GeoJSON linework in longitude/latitude order, distance in metres, estimated travel time when supported, maneuvers, recorded severity counts and dataset revision. Use 422 for unsupported locations or no route. |
| 2 | GET `/routes/{id}/observations` | Public | Query by revision, corridor width, cursor and limit. Return route-specific historical observations, coverage and S1/S2/S3/Unknown totals. |
| 3 | GET `/government/spatial` | Viewer and above | Query city, bounds, zoom, severity and date. Return aggregate cells with density, recorded severity distribution, revision and coverage metadata. |
| 3 | GET, POST `/government/accidents` | Viewer reads, Editor and above creates | Cursor or validated accident fields. Return stable ID, origin, normalized and original severity, coordinates, occurrence and entity version. |
| 3 | PATCH, DELETE `/government/accidents/{id}` | Editor and above | Require an expected version, return 409 on conflict. Writes and soft deletions commit with the audit event and dataset revision. |
| 3 | GET `/government/audit-logs` | Administrator | Return cursor-paged append-only events. |
| 4 | GET `/ml/model`, POST `/ml/predict` | Staff permission to be confirmed from the master specification | Use the approved frozen release. Return model version, class mapping, raw class probabilities where approved and adjusted class decision. Return 503 until parity gates pass. |

Future list responses use bounded cursor pagination and stable sorting. WGS84 coordinates are validated at the request boundary and in storage. Keep source dates, exact related city/state identity and the historical provenance of each observation.
