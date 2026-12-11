# Citizen Portal

Open `/citizen` directly or from the landing page. MySQL supplies the complete historical catalogue of 49 state/DC codes and 9,265 named cities. The location and routing provider decide whether a journey can be routed. City selection alone does not verify provider coverage.

## Plan a journey

Choose the state and city. Select stored places where present, or enter the name of a street, station, university or landmark and explicitly select **Search places online** when configured. Confirm the returned name, address, coordinate and provenance, then assign a pickup or destination. The map centers on the assigned geography. Search results are temporary and are never published to the Government catalogue.

**Find routes** uses OSRM first when configured. Set **Offline pilot routing** to use the preserved native graph and local departure rules in the three supported pilot areas. Online routing uses its configured road profile without live traffic or departure timing. A provider outage, an unavailable place and a returned no-route result have distinct messages. Exact endpoint eligibility and configuration govern automatic fallback. [Routing engine](ROUTING_ENGINE.md)

## Compare and simulate

Leaflet provides the detailed background where an approved tile provider is enabled. A geographically aligned Canvas overlay preserves alternative lines, map/card selection, pickup and destination, historical observation markers, accessible popups and simulation. Map failure keeps those overlays and any available local context visible.

Each route has its own MySQL-backed severity distribution and paginated observations within 50 metres. Zero is a historical match count. Partial evidence is labelled. Navigation uses the full line and normalized instructions, interpolates time and distance, and displays eligible advisories at the 180 m along-route boundary. Stale evidence stops and refreshes playback. [Historical proximity](HISTORICAL_PROXIMITY.md) · [Restoration evidence](ROUTING_MAPPING_RESTORATION_REPORT.md)
