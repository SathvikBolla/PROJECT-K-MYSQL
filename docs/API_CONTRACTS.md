# API contracts

All routes below use the `/api/v1` prefix. JSON errors use `{code, message, requestId}`. Government responses use `Cache-Control: no-store`. Both portals and ordinary read endpoints are available directly. Citizen and model responses are also sent with `Cache-Control: no-store`. Normal error codes include `403` for a denied Government write request, `422` for constraint validation and `503` for unavailable MySQL.

## Implemented

| Method and path | Access | Success response |
| --- | --- | --- |
| GET `/health` | Public | `{status: "ok"}` |
| GET `/ready` | Public | `{status: "ready"}` when the migration ledger is available and current |
| GET `/openapi.json` | Local development only | Live OpenAPI document; hidden on the ngrok tunnel |
| GET `/government/dataset-revision` | Public | `{revision: number or null}` |
| GET `/government/audit-status` | Public aggregate status | `{latest_entry: number or null}` |

`/docs` provides Swagger UI in development; the ngrok tunnel hides Swagger and OpenAPI. Government mutation requests are denied with `dataset_writes_disabled` by default. [Deployment policy](GOVERNMENT_WRITE_POLICY.md)

## Public editor session on ngrok

| Method and path | Request | Result |
| --- | --- | --- |
| GET `/editor/session` | Same-origin session cookie if present | `{available, authenticated, csrf_token, expires_at}`; token and expiry are null without a live session, and `available` is false outside the editor profile |
| POST `/editor/login` | JSON `{password}` with exact configured HTTPS `Origin` | HTTP 200, session status, and a `Secure`, `HttpOnly`, `SameSite=Strict` host-only cookie |
| POST `/editor/logout` | Live cookie, exact `Origin`, and `X-CSRF-Token` | HTTP 200, clears server session and cookie |

The password stays in a user-owned private file outside Git. Sessions expire one hour after sign-in, remain in one worker's memory, and are removed on logout or server restart. Eight failed attempts within five minutes pause sign-in. Authenticated Government writes and `POST /ml/predict` require the session cookie, exact HTTPS Origin and matching `X-CSRF-Token`; anonymous and cross-origin attempts return HTTP 403. The frontend sends the CSRF token only in memory. `GET /government/write-capability` reflects the current session. Public reads need no editor session.

## Citizen Portal

| Method and path | Query or body | OpenAPI 200 schema |
| --- | --- | --- |
| GET `/catalog/states` | None | `CatalogStates` contains state/DC codes and names, historical city counts and pilot city counts. |
| GET `/catalog/cities` | `state`, `cursor`, `limit` (maximum 250) | `CatalogCities` contains stable city IDs, historical catalogue flags, routing status and nullable `next_cursor`. |
| GET `/catalog/locations` | `city_id` | `CatalogLocations` contains proven locations, names/context labels, source IDs, coordinates, snap coordinates/distance, and nullable timezone and current city local time. |
| POST `/routes/compare` | JSON `{city_id, origin_id, destination_id, departure}`, up to 2048 bytes | `RouteComparison` contains status, coverage, departure, endpoints, limitations, revision, timings, and up to three routes with GeoJSON LineStrings, distance, duration, maneuvers, cumulative measures and historical evidence. |
| GET `/routes/{id}/observations` | `revision`, `cursor`, `limit` (maximum 200) | `RouteObservations` contains route ID, revision, evidence status, nullable total, typed public observations and nullable `next_cursor`. |
| GET `/map/roads` | `city_id`, `south`, `west`, `north`, `east`, `detail` (0–2) | `RoadGeometry` contains bounded road display polylines, truncation and attribution. Each item retains `[minor, [[longitude, latitude], ...], name]` with a nullable name. |

FastAPI validates these success responses before serialization. OpenAPI describes the existing JSON error envelope for the documented Citizen, model and Government CRUD error codes. Status, nullable fields and pagination retain their existing wire forms. A route's historical summary uses `matched` or `zero` with numeric counts, or `partial` or `unavailable` with null totals, counts, percentages and observations per kilometre.

Compare accepts an ISO local time or an ISO offset timestamp. JSON uses longitude before latitude. A native route with no matching observations is distinguishable from absent evidence. The native API requires a pair of locations with stored routing proofs for the same offline graph. HTTP 422 denotes invalid inputs or unsupported endpoints, 409 means the dataset revision changed, 404 can signal an evicted comparison, 429 signals route saturation, and 413 guards request size.

## Government Portal

| Method and path | Request | Result |
| --- | --- | --- |
| GET `/government/severity` | State, city ID or unassigned, date range, severity, origin and optional revision | Exact filtered total, per-class counts/percentages, unassigned total, bounding box and revision |
| GET `/government/spatial` | Same filters, south/west/north/east and zoom 3–19 | Projected aggregate cells, true viewport count, represented count, grid level, coverage and revision |
| GET `/government/write-capability` | Current session or local/private peer policy | `{enabled, mode}` |
| GET `/government/accidents` | Same filters, search, sort, limit and offset | Active accident page and next offset |
| GET `/government/accidents/{id}` | Stable numeric ID | Active record, recorded and original severity, provenance and version |
| POST `/government/accidents` | Accident fields, create request UUID and optional source reference | HTTP 201, committed revision, item and replay indicator |
| PUT, PATCH `/government/accidents/{id}` | Complete or partial editable fields and `expected_version` | Updated record and revision |
| DELETE `/government/accidents/{id}` | JSON `{expected_version}` | Soft-deleted record and revision |
| GET `/government/locations` | State, city ID, search, sort, limit and offset | Active location page, provenance, routing evidence and version |
| GET `/government/locations/{id}` | Stable numeric ID | Active record and routing assessment |
| POST `/government/locations` | State, city ID, name, coordinates and create request UUID | HTTP 201, committed revision, item and replay indicator |
| PATCH, DELETE `/government/locations/{id}` | Partial editable fields or deactivation, plus `expected_version` | Updated or inactive location and revision |

Government GET endpoints are public. Writes require an enabled policy and separate database credentials. The ngrok editor policy requires a live session, exact HTTPS Origin and CSRF token; the other enabled profiles use their documented peer rules. JSON bodies are bounded to 16 KiB. List pages allow 1–100 items and offsets up to 200,000. Search accepts a literal substring up to 100 characters. Sort values are `newest`, `oldest` or `date`, with a stable ID tie-break. Geography filters use exact state/city pairs, and `start` and `end` are inclusive ISO dates. `unassigned=true` requires a state and is mutually exclusive with `city_id`.

Invalid versions, stale revisions and reuse of a create UUID with different data return HTTP 409. Inactive or missing records return 404. Unsupported payloads return 422 and large payloads return 413. Dataset mutations and mutable reads use `Cache-Control: no-store`. The public audit endpoint returns aggregate status. See [Write policy](GOVERNMENT_WRITE_POLICY.md).

## Optional frozen model

| Method and path | Access | Result |
| --- | --- | --- |
| GET `/ml/model` | Public, read-only | `ModelStatus` contains pinned identity, separate readiness and verification status, required inputs, class order and severity mapping. |
| POST `/ml/predict` | Authenticated ngrok editor, local demo or trusted private peer | `ModelPrediction` contains the input source, model identity, recorded severity when known, distinct predicted labels, three raw probabilities and weighted scores in the pinned class order, cluster and limitations. |

Prediction is limited to one active request per worker, 32 requests per ten seconds per enabled worker, and 8 KiB per body. HTTP 403 indicates that the applicable session or local/private boundary denied access, 422 indicates invalid or insufficient inputs, 429 indicates an active prediction, and 503 indicates unverified or unavailable model resources. Responses use `no-store`. Model status may initialize the optional resource on an eligible request. Prediction does not mutate the dataset, audit records or revision. [Input schema](ML_INPUT_SCHEMA.md)

See [targeted verification](TARGETED_CORRECTION_VERIFICATION.md) for the generated-schema checks, deliberate malformed-response tests and protected Swagger evidence.

## Online Citizen routing and map configuration

| Method and path | Request | Result |
| --- | --- | --- |
| GET `/routing/config` | None | Available online/search configuration, offline fallback indication and public tile template and attribution. Server-side route/search URLs and credentials are excluded. |
| GET `/routing/geography/states` | None | The 50 states and DC. |
| GET `/routing/geography/cities` | `state` | State-scoped choices, stable namespaced IDs, provenance, coordinates for map centering and historical aliases. |
| GET `/routing/geography/find-city` | `state`, explicit `q` | Same-state, exact-name city/place results from the configured geocoder when a city is missing from the local list. The returned IDs are temporary. |
| GET `/routing/geography/locations` | `geography_id`, `offset` and `limit` (maximum 100), optional historical-only compatibility mode | Automatically populated, deduplicated saved, historical and mapped road points. Each has selected state and city, original coordinates and provenance. Includes map center, `total`, nullable `next_offset` and optional native basemap ID. |
| GET `/routing/places` | `geography_id` and explicit `q` of 2–100 characters. Legacy callers can send `city_id`. | Geocoder matches with address, origin, coordinates and a transient ID. Returns `location_unavailable` for an empty set. |
| POST `/routing/journey` | `geography_id`, `origin`, `destination`, optional native `departure` | Automatically chosen driving provider, geometry, maneuvers and route-specific evidence. Each endpoint is `{"kind":"place","id":...}` or `{"kind":"map","latitude":...,"longitude":...}`. |
| POST `/routing/compare` | Legacy `city_id`, `origin_id`, `destination_id`, optional `departure` | Compatibility response with the same provider attribution, road snaps and route evidence. |

The native compare and road-display endpoints remain available. Location IDs are resolved within the selected city. Online routes accept active saved IDs, stable city-scoped historical and road IDs, temporary search IDs, or numerical map coordinates. Native fallback requires independently validated saved locations. A provider response of `no_route` has an empty route list. HTTP 422 covers invalid coordinates or an excessive road snap, 429 covers pacing and capacity, and 503 signifies an unavailable routing service after applicable fallback. Explicit search can also return 502 or 504 for invalid upstream data or timeout. The same JSON error envelope and revision-scoped observation endpoint are shared. [Routing engine](ROUTING_ENGINE.md)
