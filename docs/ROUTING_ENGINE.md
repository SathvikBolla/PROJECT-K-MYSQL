# Citizen routing

## Online routing

When configured, OSRM is the default provider. Its car profile computes directions and enforces the road network it serves. Project K requests two alternatives, full GeoJSON, genuine steps and two snapped waypoints with a 200 m snap limit. The validated response may contain one, two or three distinct geometries. An absent route is reported distinctly from an unavailable or paced provider. OSRM uses its own estimated speeds. Departure time and live traffic do not affect the configured service.

Route IDs bind the provider endpoint and profile, input coordinates and complete road geometry. A separate bounded route cache holds unchanged geometry for 30 minutes so a dataset revision can refresh evidence without repeating the provider call while that entry remains cached. Route validation bounds response bytes, coordinates, metrics, instructions and snaps. The evidence service checks full geometry in overlapping indexed windows in a MySQL read snapshot. It matches 50 m corridors and keeps stable observation IDs and cumulative distances across windows. If the evidence work limit is reached the route remains usable and its evidence is partial.

An outage may fall back to native routing when configured, with two still-active native catalogue IDs and a valid pilot departure. The API and route notes identify the actual provider. Pilot routing can also be chosen explicitly. Outside eligible pilots the app reports the provider failure. [Provider settings](DEPLOYMENT_GUIDE.md#online-provider-configuration) · [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)

## Native pilot routing

## Coverage and stored data

The app routes within downtown pilot windows contained inside the existing Los Angeles, Chicago, and Fort Collins extracts. The windows include the Phase 1 provisional catalogue and a margin for alternatives. They do not represent municipal boundaries. Both endpoints of every loaded edge must lie inside the selected window. MySQL remains the only persistent application store.

Migration 005 adds OSM node barrier tags and a source digest ledger. The additive importer reads each retained PBF after checking SHA-256 and joins barrier IDs to persisted nodes. It enriched 7,156 Los Angeles, 2,278 Chicago and 176 Fort Collins nodes and verified a no-op rerun. Migration 006 records observed two-way reachability from each exposed location to a pilot anchor. Source IDs, coordinates, snap node and snap distances are taken from Phase 1 and checked again against the saved provisional catalogue. Proofs bind the graph digest and snap data. Changing that input removes the public location until revalidation.

| Pilot | Routing bounds at south, west, north, east | Provisional candidates | Selectable |
| --- | --- | ---: | ---: |
| Los Angeles | `34.013, -118.292, 34.090, -118.209` | 38 | 38 |
| Chicago | `41.839, -87.675, 41.928, -87.594` | 68 | 65 |
| Fort Collins | `40.525, -105.117, 40.612, -105.035` | 9 | 9 |

Three Chicago candidates failed bounded round-trip validation. They were IIT Institute of Design, McCormick Bridgehouse & Chicago River Museum, and the separately identified McCormick Place North Pick-up/Drop-off candidate. The four Phase 1 review locations and three unsupported source nodes remain excluded. Similar names may refer to distinct stable OSM nodes. The exposed list is provisional and tested for a representative departure. Each comparison checks its own requested time and endpoint compatibility.

## Search and maneuvers

Python uses A* with great-circle distance as its lower bound and directed persisted edge distances as weights. Search state includes the road node and active maneuver prefixes. Search returns a timeout/unavailable state if its 100,000-state primary or 2.7-second search budget is exceeded. The bounded Yen-style spur search samples up to 24 branch points and caps secondary searches. Alternatives can share at most 82% of the shorter path's undirected segment distance and are bounded to 1.85× the primary distance or primary plus 500 m, whichever is greater. Search can return one, two or three routes.

Routes serialize the ordered original two-endpoint segments, in longitude/latitude order. Distance uses stored edge lengths verified against those segments. Estimates divide edge length by valid posted speed or a conservative class-based assumption, capped at 130 km/h. Geometry, names, bearings and changes in roundabout membership inform maneuver steps. Unnamed roads carry null names. The hash-derived route ID includes the frozen graph digest, endpoints and directed edge identities.

## Passenger-car restrictions

- Directed edges, implicit motorway/roundabout direction, passenger-car overrides, vehicle and directional access, and gate/vehicle barrier rules apply before search. Public gate access requires explicit permission where gating is present.
- Prohibited and mandatory turns, U-turns, multi-from/to relations, and ordered via-way sequences match persisted directed edges. If a relevant member is missing, an affected approach is withheld when continuation cannot be resolved. Known exceptions are interpreted for the passenger-car profile. Turn-on-red restrictions are treated as fully prohibited turns, since signal state is unavailable.
- Departure is interpreted in the city's IANA timezone. An offset is required for ambiguous local times. The two-hour horizon conservatively applies access restrictions and direction closures that could become active anywhere during the bounded trip. Conditional speeds use the lowest applicable supported speed. The planner does not wait for an opening, add conditional reverse edges absent from the source graph, or predict arrival traffic.
- Weekdays, weekday ranges, clock windows and overnight periods are supported. Conditions depending on calendars, occupancy, traffic signals, weather or other unsupported expressions are treated as potentially active. Unknown access/direction values or unresolvable maneuver rules withhold affected movement. Tags outside the passenger-car profile, detailed lane guidance, legal curbside pickup and dynamic road closures are outside this certification.
- The cache holds two bounded graphs per process, keyed by extract digest and extent. Database graph reads use indexed endpoint filters and a cold-load limit. Route comparisons have a two-request concurrency limit. The map returns up to 2,000 polylines and 12,000 vertices per viewport.

[Source restriction inventory](PILOT_ROUTING_INVENTORY.json) · [OpenStreetMap turn restrictions](https://wiki.openstreetmap.org/wiki/Relation:restriction) · [Conditional restrictions](https://wiki.openstreetmap.org/wiki/Conditional_restrictions)
