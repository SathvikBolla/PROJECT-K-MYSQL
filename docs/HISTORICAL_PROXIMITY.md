# Historical proximity

The 50 m corridor uses active historical observations linked to the installed dataset. SQL uses the latitude-longitude index for a padded aggregate bounding box and filters soft-deleted rows. No city-label restriction is applied. Python bins padded route segments in a geographic grid and computes a precise distance only for candidate segments near each observation.

Each segment uses a mean Earth radius of 6,371,008.8 m. Haversine angular distance and bearings define cross-track and along-track distances on a great circle. If the along-track projection falls outside the finite segment, the nearest endpoint is used. The window also includes poleward segment extrema. The qualifying distance is the minimum across segments. Every route separately deduplicates by stable MySQL accident ID and orders observations by along-route position, then ID.

The recorded classes are S1 Low (source 2), S2 Moderate (source 3), S3 High (source 4), and Unknown for unmapped values. Counts and per-kilometre values describe the complete route set. Class filters and pagination only change the displayed markers. Percentages are rounded independently and may sum to 99.99% or 100.01%.

Comparison reads a consistent MySQL revision for all routes. Status is `matched`, `zero`, `partial` when the 20,000-candidate bound is exceeded, or `unavailable` for missing historical data or evidence-query failure. Incomplete results carry null counts. A bounded process-local cache stores the evidence for up to 96 route/revision keys. Observation reads check the current revision and return HTTP 409 after it changes. Expired comparisons can be regenerated. Operational MySQL data is not changed by comparison requests.

Public observations include recorded class, original severity, coordinates, date and source timezone when available, bounded description, street, city, state, source name, and distance from and along the route. Original payloads and credentials are excluded. The data establishes historical proximity only. The separate simulation lookahead is 180 m along the road route.
