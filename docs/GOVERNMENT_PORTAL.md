# Government Portal

Open [/government](http://127.0.0.1:8018/government) directly. The three sections share the active MySQL dataset with Citizen routing.

| Section | Function |
| --- | --- |
| Historical Spatial Dashboard | Choose a state and city, or include all cities and unassigned observations in the state. Select **Load City** to fit the viewport. Date and recorded-severity filters update the dashboard and chart together. |
| Severity Analysis | Counts, percentages, and a native SVG donut show the complete filtered selection. The chart shows recorded traffic impact. |
| Accident Dataset Management | Search, filter, sort, page, and inspect accident and location records. Dedicated local-demo and private-network deployments expose versioned edits. |

The historical baseline contains 200,000 observations across 49 state/DC codes and 9,265 named state–city pairs. Seven observations have an unassigned city and remain in their state totals. The Government map works for nonpilot cities such as Miami. Government analytics covers the same history regardless of the online Citizen provider or offline pilot availability.

Imported severity 2 maps to S1 Low, 3 to S2 Moderate and 4 to S3 High. Other original values map to Unknown. The dataset currently has zero Unknown observations. A Government entry records a manually supplied severity. Route evidence shows observations within 50 metres of a route and can include incidents on parallel roads.

The map supports pointer and keyboard pan, zoom, fit, reset, and inspection. The keyboard cell list offers the same counts and coordinates as the pointer popup. On mobile the dashboard stacks and the dataset table scrolls inside its own region.

See [Heatmap engine](HEATMAP_ENGINE.md), [Dataset management](DATASET_MANAGEMENT.md), and [Phase 3 handoff](PHASE_3_HANDOFF.md).

## Street context and heatmap layers

With a configured tile provider, Leaflet displays street context beneath the density, severity and combined Canvas layers. Both use the same Web Mercator view, keeping the cells aligned during pan and zoom. The Natural Earth basemap remains the fallback when tiles fail. Government analytics, write authorization, dataset revisions and prediction remain independent of OSRM. [Heatmap engine](HEATMAP_ENGINE.md) · [Restoration report](ROUTING_MAPPING_RESTORATION_REPORT.md)
