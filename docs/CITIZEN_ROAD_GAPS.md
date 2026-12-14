# Citizen road-choice gap audit

The baseline is commit `94891677e24f5f7c28e0df92849e0e8900bdd2f9`. Both local MySQL schemas contained 183,488 selectable localities. Of these, 183,023 offered at least two distinct automatic endpoints, 450 offered zero and 15 offered one.

The [465-locality audit](browser-verification/citizen-road-gaps/localities.csv) records the original count, stable ID, exact source latitude and longitude, geographic authority, the constraint found in the original import, the follow-up finding and the post-import count. The [supplement and evidence](browser-verification/citizen-road-gaps/supplement.json) includes exact published road vertices, archive and feature identifiers, nearest inspected road evidence by class and source digests. Coordinate arrays in the supplement use longitude followed by latitude.

## Verified coverage

Both MySQL schemas returned identical nationwide counts and identical endpoint lists for all 465 original gaps.

| Measure | Before | After |
| --- | ---: | ---: |
| Selectable localities | 183,488 | 183,488 |
| Localities with at least one automatic choice | 183,038 | 183,060 |
| Localities with at least two distinct choices | 183,023 | 183,048 |
| Localities with at least ten choices | 182,895 | 182,916 |
| Localities with fewer than two choices | 465 | 440 |
| Locality-to-coordinate choices | 3,363,755 | 3,363,988 |
| Distinct automatic coordinates | 3,226,762 | 3,226,995 |

The supplement adds 233 choices across 25 localities in 15 states. Of the 440 remaining localities, 428 have zero choices and 12 have one. The original Census review found no road line within 2.2 km at 278 sites, only omitted road classes at 171 sites, and source-vertex or selection limits at 16 sites. The follow-up review found no local mapped road or path geometry for 96 remaining sites, only excluded or restricted classes for 125, no sufficiently supported locality connection for 195, and too few distinct connected vertices for three. The other 21 have individual access findings. [Operational MySQL audit](browser-verification/citizen-road-gaps/coverage-public.json) · [Protected demo MySQL audit](browser-verification/citizen-road-gaps/coverage-demo.json) · [All 465 locality outcomes](browser-verification/citizen-road-gaps/localities.csv)

Ten catalogue entries have documented limits that rule out ordinary public motor routing at the site. Two further entries are documented former settlements. Examples include Little Diomede's foot connections, Elfin Cove's boardwalks, Fort Jefferson's boat or seaplane access and Puʻuwai's permission-only access. Other unresolved entries lack sufficient evidence for two eligible choices. Doghouse Junction is a documented public truck trail with ordinary-car OSRM snap failures. Cowden Place retains its original choice after the three trial points failed to snap. [Independent access evidence](browser-verification/citizen-road-gaps/access-evidence.json)

## Live Chromium and regression verification

Chromium verified a real OSRM route for every recovered locality using only the State, City, Pickup and Destination dropdowns. The desktop and mobile runs checked exact source coordinates, route geometry, Leaflet, the historical severity display and navigation simulation. Typical journeys included the following.

| Locality | Automatic choices | Pickup latitude, longitude | Destination latitude, longitude | Live road distance |
| --- | ---: | --- | --- | ---: |
| [Hounsfield, NY](browser-verification/citizen-road-gaps/town-3604535782-1440.jpg) | 10 | 43.941412, -76.109207 | 43.942678, -76.11312 | 426.6 m |
| [Bryan Landing, SC](browser-verification/citizen-road-gaps/gnis-1231093-390.jpg) | 10 | 32.178073, -80.825156 | 32.176239, -80.827984 | 920.5 m / 940.7 m |
| [Candle, AK](browser-verification/citizen-road-gaps/gnis-1412708-1440.jpg) | 10 | 65.9143803, -161.9267553 | 65.9116453, -161.9237216 | 431.4 m |
| [Judkins, TX](browser-verification/citizen-road-gaps/gnis-1378504-1440.jpg) | 5 | 31.717338, -102.632001 | 31.718881, -102.629419 | 298.6 m |
| [Grovont, WY](browser-verification/citizen-road-gaps/gnis-1597064-390.jpg) | 11 | 43.6355467, -110.6638081 | 43.6326594, -110.6638439 | 320.9 m |
| [Babcock Ranch, FL](browser-verification/citizen-road-gaps/gnis-2833183-1440.jpg) | 8 | 26.8575064, -81.7250597 | 26.8575188, -81.7288022 | 371.8 m |

Babcock Ranch's initial trial succeeded technically but used interior roads outside the officially designated public approach. The final recorded journey uses the published Ecotour access road. The route log preserves both the initial access review and the successful test of the replacement. [All browser receipts](browser-verification/citizen-road-gaps/live-journeys.json)

All 129 automated tests passed, including the original 126 and three targeted checks. Both schemas retained 200,000 original accident observations, the original severity totals, all three installed pilot graphs and 699,918 frozen model lookup rows with the same SHA-256. All 127 model artifact hashes matched and the 30,000-case model replay had zero probability differences. The final verification reused the earlier fresh Docker and TLS acceptance evidence. [MySQL integrity](browser-verification/citizen-road-gaps/verification.json) · [Regression and model receipt](browser-verification/citizen-road-gaps/regression.json)

## Road acquisition

The nationwide Census materialization selected S1200 secondary roads and S1400 local roads, reduced source vertices in geographic grid cells, separated selected vertices by 75 metres and admitted points beyond an administrative boundary only within 2.2 km of the locality reference. These rules can leave a locality with no choices when the only source line is a service road or trail, when a road's published vertices lie outside the radius, or when the locality reference is away from inhabited land.

The targeted rescan reads only the previously downloaded county roads and state primary and secondary road archives that intersect the remaining localities. Following the baseline, S1200 and S1400 serve as public-road candidates. S1100 primary roads, S1500 vehicle trails, S1640 frontage roads and S1730 alleys require coincident OSM geometry, matching names and compatible car access before a Census vertex is eligible. Ramps, private service roads, pedestrian paths and unverified trails cannot supply supplementary choices. For OSM, explicit vehicle-access restrictions, seasonality, unsuitable surfaces and barriers affect selection. [Census road classifications](https://www2.census.gov/geo/pdfs/reference/mtfccs2025.pdf), [Overture access rules](https://docs.overturemaps.org/guides/transportation/roads/)

The inspection window extends approximately 6.5 km for source evidence. An ordinary named point needs road geometry within 500 metres, or a closely associated road with the same place name within 1.5 km. Candidate endpoints must belong to one eligible mapped component. The ordinary 2.2 km endpoint limit stays in effect except for that verified named-road component, which can extend to 3.5 km, or actual vertices inside the Census locality boundary, which can extend to 6 km. Hounsfield uses a documented mainland reference inside the same municipality. Its original Census coordinates remain in the catalogue. Endpoints outside the verified locality boundary display **Nearby mapped road point**.

Geofabrik supplied the Alaska and Hawaii OSM extracts with replication timestamp `2026-12-13T21:20:59Z`. The other reviewed localities used spatial subsets of the Overture Maps transportation release `2026-11-18.0`. Only segments with OpenStreetMap source provenance were eligible. Supplementary OSM-derived coordinates and accompanying OSM-derived evidence are available under the Open Database License, with attribution to OpenStreetMap contributors. The Overture release and Geofabrik extracts can be retrieved independently of either operational application profile. [Geofabrik US downloads](https://download.geofabrik.de/north-america/us.html), [Overture release catalogue](https://stac.overturemaps.org/2026-11-18.0/catalog.json), [OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)

## Restore the verified supplement

Once the baseline geographic and road catalogues are provisioned in both local MySQL schemas, apply the reviewed manifest. The command verifies each affected locality's stable identity and coordinates. It adds exact vertices and their locality assignments in one transaction across both schemas and can be rerun. A future rebuild of the original nationwide Census imports should be followed by this supplement command.

```sh
.venv-phase4/bin/python -m scripts.resolve_citizen_road_gaps apply \
  docs/browser-verification/citizen-road-gaps/supplement.json
.venv-phase4/bin/python -m scripts.audit_citizen_locations \
  --report /tmp/citizen-public-coverage.json --gaps /tmp/citizen-public-gaps.json
.venv-phase4/bin/python -m scripts.audit_citizen_locations --demo \
  --report /tmp/citizen-demo-coverage.json --gaps /tmp/citizen-demo-gaps.json
```

To regenerate the data review, run `scripts.resolve_citizen_road_gaps scan --help` for the cached Census and Geofabrik inputs and `scripts.fetch_gap_road_segments --help` for the pinned Overture index. The scanner uses the geography dependencies and the existing development Osmium package. The optional Overture fetcher uses PyArrow and Requests. The runtime loads the reviewed additions from MySQL.

## Access review

The [independent access evidence](browser-verification/citizen-road-gaps/access-evidence.json) identifies cases such as Elfin Cove's boardwalks, Fort Jefferson's boat or seaplane access, and Angel Island's restrictions on private motor vehicles. It also records former settlement sites and places with insufficient evidence about the public use of a mapped facility road. OSRM makes the live decision for each selected journey. Catalogue coverage counts distinct real origin and destination choices, and does not guarantee a route between every possible pair.
