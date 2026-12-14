# Nationwide Citizen routing

This report records the nationwide city and routing checkpoint. The later release automatically fills both location dropdowns from saved, historical and mapped road data. [Automatic location verification](AUTOMATIC_LOCATION_DROPDOWNS.md)

The Citizen Portal now accepts a valid pickup and destination in any selectable US locality. Driving coverage is determined by the configured routing service. The ordinary form presents locality names, searches and map selection. Native road-network status, prior test status and accident counts play no part in online eligibility.

## Catalogue installed in MySQL

| Source or inventory | Count per local schema |
| --- | ---: |
| US states and Washington, DC | 51 |
| Census Gazetteer place entries | 32,058 |
| Additional active Census municipalities and towns from county subdivisions | 13,031 |
| Additional USGS GNIS populated places | 138,232 |
| Total source-backed cities, towns and populated places | **183,321** |
| Historical city IDs preserved in their original table | 9,265 |
| Historical IDs linked to a source-backed place | 9,098 |
| Additional legacy names with unresolved catalogue matches | 167 |
| Total local Citizen dropdown choices | **183,488** |

The 2025 Census Gazetteer supplies state and place identifiers, including Census-designated places and active local governments recorded as county subdivisions. USGS GNIS adds smaller communities. Source records keep their Census or GNIS IDs. Census records with a matching GNIS populated-place point retain both sources, including the GNIS ID, where that point supplies map centering. This covers communities whose Census representative point includes a large water area. Same-state name normalization and proximity reconcile duplicates. The GNIS import consolidates same-name records within 120 m in the same county and skips vacated, historical-only and non-US records. Same-name places in different states and genuinely distinct places in one state have separate identifiers. [Census Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2025.html) · [USGS GNIS downloads](https://www.usgs.gov/us-board-on-geographic-names/download-gnis-data)

Migration 008 adds tables for state geography, place identities and links to the historical city IDs. The importer links a historical name only where the normalized name and same-state historical coordinates support the match. Ambiguous or absent links preserve the original city ID and spelling as a legacy selection with historical provenance. Government records and foreign keys remain in the original tables. Existing saved places are available through linked city IDs. Provider-returned places, map pins and historical reference points never become permanent Government location entries during a Citizen search. [SQL schema](DATABASE_SCHEMA.md) · [MySQL integrity receipt](browser-verification/nationwide-routing/schema-integrity.json)

### Source snapshots

The importer checks the following SHA-256 values. It reads the archives from `data/us-geography/` by default or a supplied `--directory`. Keep the verified archives for reproducibility because the GNIS download URL can publish a newer snapshot.

| File | SHA-256 |
| --- | --- |
| Census 2025 national state Gazetteer | `5c0bb56f4824af366538d73bffd229e790d301356624302eeca24d09cf27ba30` |
| Census 2025 national place Gazetteer | `49644173a453469d9bd77fb7a493b027f87567e209edaf2078aac7543ac2ee29` |
| Census 2025 national county-subdivision Gazetteer | `5e498edbf27e2426ec6661415851ea42c6a635f3cc3a2b79eccc2c3c19b2892e` |
| USGS GNIS Populated Places national text | `31c835c0512e4f1079f5ae6218aefa948743c61832dc5a21c656c9d2b71e9599` |

## Endpoint and provider behavior

Candidates can come from saved places, explicit name or address searches, map pins, or the optional historical reference points restored from the V12 workflow. The browser leaves both endpoint fields empty until a choice is made. A city omitted from the downloadable sources can enter the same workflow after explicit lookup confirms its name and state. Search results retain attribution and are scoped to their selected city. The application makes no bulk public geocoder requests. [Citizen workflow](CITIZEN_PORTAL.md)

OSRM supplies genuine road geometry, maneuvers and up to three distinct alternatives when available. A returned geometry must join both road snaps. OSRM requests limit each snap to 200 m, with a one-metre numeric tolerance in the validator. The optional secondary OSRM service must be independently configured. The native fallback uses separately checked saved endpoints on the retained Los Angeles, Chicago and Fort Collins graphs. Leaflet draws USGS National Map tiles in the ordinary local launchers. The configured provider can still return disconnected roads, excessive snaps, rate limits or an outage. Road profiles and estimates depend on the provider, and actual driving conditions can differ. [FOSSGIS service policy](https://routing.openstreetmap.de/about.html) · [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) · [USGS service catalogue](https://apps.nationalmap.gov/services/)

## Live Chromium journeys

Each journey below reached FOSSGIS OSRM through the portal and loaded actual USGS map tiles. The desktop session changed from Oregon to North Dakota. The mobile session changed from Vermont to Texas and selected the second Houston route. Navigation started in all five cases. Medora had no linked historical city and no saved places. The named search attempted during development returned no result for the first Medora landmark, and the two map selections worked. Chicago exposed an actual historical marker popup. [Per-journey JSON receipt](browser-verification/nationwide-routing/live-browser.json)

| City | Endpoints | Road routes | Historical matches per route | Evidence |
| --- | --- | --- | --- | --- |
| Portland, OR | City Hall to Union Station | One, 2,055.5 m | 0 | [Desktop, port 8018](browser-verification/nationwide-routing/or-1440.jpg) |
| Medora, ND | Two map pins | One, 3,668.3 m | 0 | [Desktop, port 8018](browser-verification/nationwide-routing/nd-1440.jpg) |
| Burlington, VT | City Hall to Union Station | One, 518.5 m | 0 | [Mobile, port 8019](browser-verification/nationwide-routing/vt-390.jpg) |
| Houston, TX | City Hall to Toyota Center | Two, 1,970.9 m and 2,068.3 m | 0, 0 | [Mobile map](browser-verification/nationwide-routing/tx-390.jpg) · [Comparison and navigation, port 8019](browser-verification/nationwide-routing/tx-390-comparison.jpg) |
| Chicago, IL | North/Clybourn to Quincy | One, 4,542.5 m | 2 S1 | [Desktop, port 8018](browser-verification/nationwide-routing/il-1440.jpg) |

## Automated verification and data integrity

The full regression suite passed **122 tests**. Tests query the actual catalogue in MySQL for every state and compare every source-backed ID with its state options. Each of those 183,321 IDs enters the journey handler and reaches a controlled provider through the map-selection path. The suite covers same-name cities, city lookup, a rural town with no saved or historical points, a large snap, real no-route semantics, provider failure and fallback, and historical evidence availability. Desktop, mobile and tablet Chromium tests use controlled provider and tile fixtures for repeatability. Their coverage is separate from the live journeys above.

The two local schemas each contain the 200,000 original historical rows with 132,253 S1, 37,480 S2, 30,267 S3 and zero Unknown. The operational schema retains all three original graphs, 1,195,739 road nodes, 2,380,156 directed edges, and 119 named saved locations including 112 with native routing proofs. The demo retains its original smaller road slices. The protected writer policy, optimistic concurrency, append-only audit, dataset revisions, history synchronization, Government heatmaps and Swagger response contracts passed regression. [Schema integrity receipt](browser-verification/nationwide-routing/schema-integrity.json) · [Automated geography checks](../tests/test_us_geography.py) · [Chromium workflow tests](../tests/test_leaflet_browser.py)

All 127 pinned Random Forest and K-Means artifact hashes passed. The 30,000-case independent reference comparison matched all 159 engineered feature columns, cluster assignments, severity labels and 90,000 probabilities exactly. The frozen fitted-history tables each contain 699,918 rows with the same ordered SHA-256 `85be21c200e885791e97158537c1a7bfbcec7121e0afbe612c6024ecd5e25d58`. [Frozen release and parity method](ML_PARITY_REPORT.md)

The verification command reused the previously completed fresh Docker, TLS and restart report. This change was exercised locally on both provisioned MySQL schemas and both listener profiles. [Original Phase 5 deployment verification](PHASE_5_VERIFICATION.json)

## Start the application

From a provisioned checkout with Python 3.12 or later and the project environment active, run the following. Use Python 3.13 and the pinned ML dependencies when enabling the verified model.

```sh
docker compose up -d mysql
python -m scripts.import_us_geography
python -m scripts.serve_local public
```

In another shell, use the protected demo profile. Its initializer keeps an existing demo and provisions only the isolated demo where necessary.

```sh
python -m scripts.setup_government_demo
python -m scripts.import_us_geography --demo
python -m scripts.serve_local demo
```

Both profiles start with routing, search and map defaults. The ordinary port 8018 profile is read-only. The demo port 8019 accepts protected same-origin loopback writes against its separate schema. To enable the installed model in that profile, append `--artifacts /path/to/approved/artifacts` to its launcher command. [Deployment and provider settings](DEPLOYMENT_GUIDE.md)
