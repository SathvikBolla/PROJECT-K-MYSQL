# Geospatial data report

The import uses three city-scale OpenStreetMap extracts published by BBBike from the **2026-12-05T00:00:00Z** snapshot. The graph and location catalogue were verified after persistence in the new MySQL database. Each listed city has **partial coverage**, with a downtown named-place catalogue and a broader bounded graph. Active locations in MySQL are pilot candidates with verified graph access. Production-wide routing certification and end-user catalogue approval remain open.

| City | Named locations | Nodes | Directed edges | One-way edges | Edges with tagged speed | Preserved restrictions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Los Angeles, CA | 40 | 649,347 | 1,280,199 | 151,833 | 279,954 | 15,092 |
| Chicago, IL | 70 | 466,977 | 941,785 | 139,995 | 66,914 | 3,181 |
| Fort Collins, CO | 9 | 79,415 | 158,172 | 12,516 | 29,576 | 240 |
| **Total** | **119** | **1,195,739** | **2,380,156** | **304,344** | **376,444** | **18,513** |

The verifier checked endpoint FKs, positive distances, actual persisted line geometry, node bounds and bidirectional reachability inside the location component. Examples checked in both directions were Go For Broke National Education Center and Sepulveda House Museum in Los Angeles, John M. Flaxman Library and Chicago Sports Museum in Chicago, and The BIPOC Alliance and City Park in Fort Collins. Their shared reachable components had 624,698, 454,802 and 77,374 nodes, respectively. Maximum snapping distances were 143.96 m, 121.99 m and 62.55 m.

## Coverage and limits

- Historic City and State come from the V12 release. Named places come from OSM public station, library, university, community centre and museum nodes. The importer selected candidates near eligible local roads within 150 m and required mutual graph reachability. Los Angeles Union Station candidates exceeded the snap threshold and the McCormick Place candidate was outside the selected reachable component.
- Bounds in [road-scopes.json](../data/road-scopes.json) clip segments by both endpoints. The input extract can narrow those bounds further. The Los Angeles source header spans 33.700 to 34.200 and −118.500 to −118.000. Chicago spans 41.643 to 42.093 and −88.006 to −87.398. Fort Collins spans 40.463 to 40.621 and −105.196 to −104.933. These bounds are `[latitude, longitude]` ranges. They contain roads outside municipal limits and can omit peripheral city roads. Other V12 cities have historical coverage only and are unsupported for native routing.
- Shared OSM node IDs preserve junctions without connecting visually intersecting grade-separated roads. Directed segments retain explicit one-way values, default motorway and roundabout direction, tags and posted speed values when numeric. Unsupported reversible or alternating ways are withheld. Direction-specific, time-conditional access, barrier tags, and OSM turn or via-way rules require routing policy in Phase 2. Restriction relation members are preserved for this work. Maneuver legality and pickup suitability require separate verification.
- Phase 2 should validate representative drives, account for turn restrictions, provide a verified location catalogue and implement viewport-bounded Canvas road drawing with SVG route overlays. Legends can reuse V12 severity semantics with the distinct visual system. Display map attribution in the viewport and use extracted geometry or a separately licensed tile service.

## Source identity

OSM data is © OpenStreetMap contributors and licensed under the Open Database License. BBBike distributes the PBFs. The downloaded inputs remain in local ignored `data/osm/`. BBBike updates the URLs in place, so a newer file can legitimately have a different digest. Use retained exact bytes to reproduce this run. If refreshing an extract for an existing city, retain its digest and use a reviewed graph update.

| File | Byte SHA-256 |
| --- | --- |
| [LosAngeles.osm.pbf](https://download.bbbike.org/osm/bbbike/LosAngeles/LosAngeles.osm.pbf) | `e469db294144fa8bfd039a49cd0cff36d39e85b081b280ff806f91721af27e85` |
| [Chicago.osm.pbf](https://download.bbbike.org/osm/bbbike/Chicago/Chicago.osm.pbf) | `b760cac2e57fdbfd98dcb9ed8ed38325ae64e245cd898349bf5664e807f2abd8` |
| [FortCollins.osm.pbf](https://download.bbbike.org/osm/bbbike/FortCollins/FortCollins.osm.pbf) | `76b976955ed6cb0e0ed55a7523474310692a0d929a7a67d79b943d6a16c5a7cb` |

See the [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright).
