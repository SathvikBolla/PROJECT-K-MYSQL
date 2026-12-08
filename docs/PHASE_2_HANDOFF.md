# Phase 2 handoff

**Overall PARTIAL.** The Citizen Portal passed functional verification for the declared pilot scope. Full geographic acceptance and exact master-spec reconciliation remain open. Phase 3 has not started.

The implementation continues `9577b657027ff3e4bb4e9ef19d98ab878187a688` in the private, independent [PROJECT-K-MYSQL repository](https://github.com/SathvikBolla/PROJECT-K-MYSQL). The original reference received no writes. Both portals remain login-free. Government dataset modification remains disabled by default.

## Installed scope and integrity

- All 200,000 historical source records remain intact, with 132,253 S1, 37,480 S2, 30,267 S3 and zero Unknown. The unified verifier compared each source ID, exact geography, severity and split. The Government historical inventory remains available in full.
- All 1,195,739 road nodes and 2,380,156 directed edges remain in MySQL. Two additive migrations add barrier provenance and observed routing eligibility. No road graph or accident snapshot reimport was needed.
- Of 115 provisional candidates, 112 passed two-way routing to a pilot anchor at a representative departure. Los Angeles has 38, Chicago 65 and Fort Collins 9. Three Chicago candidates remain withheld. The Phase 1 review and unsupported candidates remain excluded. See [routing coverage](ROUTING_ENGINE.md).
- The frozen release and its 127 artifact hashes match the baseline. Model inference remains Phase 4 work.

## Representative route comparisons

The following are estimated routes for a passenger car departing at 12:00 local time on December 9, 2026. The full benchmark evaluated 12 origin/destination comparisons, two pairs in each city and both directions, and replayed 25 returned lines through the installed directed graph. Geometry is independently compared using spherical distance and path replay reuses the same documented legality policy. Matrix order is S1/S2/S3/Unknown.

| City and pair | Route distances and estimated durations | Severity results in route order |
| --- | --- | --- |
| Los Angeles, Chinatown to Pershing Square | 2,311.93 m / 225.6 s, 2,315.47 m / 210.8 s, 2,563.94 m / 274.2 s | Each 1/0/0/0 (100/0/0/0%) |
| Chicago, North/Clybourn to Quincy | 6,288.84 m / 616.8 s, 6,311.54 m / 635.0 s | 4/6/0/0 (40/60/0/0%), 7/7/0/0 (50/50/0/0%) |
| Fort Collins, Mountain & Howes to City Park | 2,091.33 m / 215.1 s, 2,180.67 m / 255.5 s | Each 0/0/0/0 (0/0/0/0%) |

## Verification and performance

| Measurement | Observed |
| --- | --- |
| Earlier Phase 1 regression suite | 45 passed before implementation |
| Complete updated suite | 68 passed, 0 failed, 0 skipped |
| Cold first comparison LA / Chicago / Fort Collins | 2.390 s / 2.195 s / 1.802 s |
| Cold graph stage LA / Chicago / Fort Collins | 2.246 s / 1.836 s / 1.385 s |
| Warm compare API observed range | 112–326 ms |
| Primary and alternative search stage | 3.5–324.1 ms |
| Historical evidence stage | 15.0–70.1 ms |
| Observation page | 11.64–18.96 ms |
| Capped full pilot viewport basemaps | 280,208–327,274 bytes |
| Browser zoom through response and two frames | 263–378 ms |
| Browser keyboard pan through response and two frames | 231–297 ms |
| Peak benchmark process RSS | 243.98 MiB |

Timeout behavior was exercised using a forced primary deadline in the deterministic graph suite. The 12 benchmark comparisons completed. Browser verification used live MySQL at 1440 × 900 and 390 × 844 in each pilot. Chicago exercised map route selection, markers, popup, filtering, all playback controls, historical advisories and arrival. The non-root runtime image loaded the City timezone definitions and kept Government writes disabled. [Browser screenshots](browser-verification/phase-2/) · [Sample data and timings](PHASE_2_BENCHMARK.json)

The first new regression run identified an outdated no-form assertion from Phase 1. The revised test checks for account forms and credential inputs while allowing the Citizen journey form. Visual inspection found a pagination control visible after its last page due to a shared display rule. The hidden state now takes precedence, with a browser assertion. The initial road display also stopped midway through many streets at the segment cap. The basemap now groups genuine contiguous segments first and applies bounded polyline and vertex caps.

## Continuity

[Citizen workflow](CITIZEN_PORTAL.md) · [Routing and access policy](ROUTING_ENGINE.md) · [Historical corridor and revision behavior](HISTORICAL_PROXIMITY.md) · [API](API_CONTRACTS.md) · [Requirement updates](REQUIREMENT_UPDATES.md)

The original master file was unavailable. All three pilot scopes passed the implemented conservative route policy at representative times. Approval of the provisional catalogue, pickup suitability, coverage beyond the pilot windows and full field legality remain open. State and city scope for Government analytics must continue to follow the full MySQL historical inventory. Phase 3 can reuse the map, chart, and revision-aware evidence components when separately authorized.
