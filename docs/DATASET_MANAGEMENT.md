# Dataset management

Both portals and all ordinary reads open without a user account. The default deployment exposes the same search, filters, table and details with a read-only status. The local demonstration uses its own MySQL schema seeded from the installed historical dataset and bounded road graphs. [Write policy](GOVERNMENT_WRITE_POLICY.md)

## Accidents

Create requires a state, assigned city in that state, WGS84 coordinates, description and recorded severity S1, S2 or S3. Occurrence is an optional local date/time. Street and source reference are optional. The server assigns a stable numeric ID, UUID source identity, Government provenance, timestamps and version 1. The create request UUID supports retries. A replay returns the existing record and changing the payload for the same key returns 409.

Searching accepts bounded literal substrings or record IDs. Filters cover geography, recorded severity, source and dates. Results use stable sorting and pages of up to 100 items. Dates use inclusive local calendar days. A date filter omits records without a recorded occurrence. The UI distinguishes imported records, modified historical records and Government entries.

The UI sends only changed fields on edit. The API also supports full replacement of the editable values. Original raw severity, source payload, source timezone, weather, and legacy attribution stay intact. Manual edits retain the original source identity. State and city membership is checked by ID and foreign key. Coordinate ranges are validated and municipal polygon membership is unverified.

Deletion requires confirmation and the current integer version. It stores a deletion timestamp, records the actor and advances the version. The record disappears from active reads and analytics. It and its audit events remain in MySQL. A stale version returns 409 and the form keeps the proposed values.

## Locations

Use **Location catalogue** within Dataset Management to add, inspect, edit, or deactivate a named place. Only valid, active places with a current graph-bound routing proof enter Citizen dropdowns. In the pilot envelope the server considers nearby driveable nodes within 100 m and checks directed reachability both ways to a validated anchor under the routing policy. Unsupported cities and failed proofs are shown in management. Inactive places are withdrawn after a revision refresh. A metadata-only edit preserves a valid snap.

## Audit

An audit event stores the entity ID, action, time, before/after values, actor kind and committed revision. The runtime writer may append audit events. The public API exposes aggregate audit status. Local demo and trusted network writes are attributed to anonymous actor kinds and the legacy staff ID stays null.
