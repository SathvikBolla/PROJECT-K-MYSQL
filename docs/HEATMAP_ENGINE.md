# Government heatmap engine

The API filters active records by state, stable MySQL city ID, unassigned status, local occurrence date, recorded severity and optional provenance. The spatial request adds a WGS84 viewport. MySQL uses the stored scope or geographic index and streams projected fields into Python. The server aggregates a Web Mercator grid at zoom + 4, coarsening it until the estimated viewport has at most 8,000 cells. The browser receives at most 900 populated cells, sorted by total with a stable grid tie-break.

Each cell has a geographic center, class counts, total, approximate local width and density per square kilometre. The width accounts for latitude. The viewport total includes every matching point in the query. The represented total counts points in transmitted cells, with a partial coverage indicator when capped. The severity endpoint independently computes the exact counts and bounding box for the full selection.

| Mode | Rendering |
| --- | --- |
| Density | Draws a half-resolution radial kernel from scaled cell density and interpolates from cyan through yellow and orange to red. Normalization is local to the viewport, so colors across separate views have no common absolute scale. |
| Severity | Draws independently selectable class portions of each cell. The palette is S1 `#27a879`, S2 `#e5aa35`, S3 `#e26069`, and Unknown `#74869a`. The aggregate inspector keeps all counts available. |
| Combined | Smoothly shifts emphasis from density to the severity layers between map zoom 10 and 14. The legend and per-class visibility controls remain available. |

The fixed Canvas data overlay shares the configured Leaflet Web Mercator camera with Citizen. For offline context the Government basemap uses generalized 1:10m Natural Earth North American roads, administrative boundaries, coastline and lakes. It is a same-origin, deterministic gzip asset with the upstream source SHA-256 values embedded in the JSON. Regenerate it with `python -m scripts.build_government_basemap data/natural-earth frontend/assets/government-basemap.json.gz` with the official archives in the input directory. It provides regional context and generalized highways rather than street-level detail. The projected heatmap remains available with a visible notice if the contextual asset fails. [Natural Earth public-domain terms](https://www.naturalearthdata.com/about/terms-of-use/) · [Roads source](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/roads/).

The derived in-memory cache holds 32 spatial results keyed by revision, filters, viewport and zoom. Each request verifies its expected revision in the same MySQL read snapshot used for aggregation. HTTP responses use `no-store`.

Leaflet requests only the tiles needed for the visible viewport. The density gradient, severity toggles and zoom-weighted combined mode still use the server's quantitative MySQL cell results. OSRM is outside this path. [Provider configuration](DEPLOYMENT_GUIDE.md#online-provider-configuration)
