# Citizen Portal

Open [Citizen Portal](http://127.0.0.1:8018/citizen) from the landing page or directly. Choose a state, choose a city, set the pickup and destination, and select **Find Routes**. The same workflow runs in the [protected local demo](http://127.0.0.1:8019/citizen).

## Choose a city and two locations

The MySQL catalogue includes all 50 states and Washington, DC. The city filter finds names and recorded aliases. Where a name is shared within a state, the choice includes distinguishing locality or jurisdiction information. **Find city by name** can check an exact name with the configured geocoder if the downloaded catalogue omits it.

Both fields load the same automatic choices after city selection. Use **Pickup location** and **Destination location** to select two distinct points. Sources include saved places, labelled historical reference points from exact observation coordinates and named or unnamed mapped road points from Census road lines. **Load more locations** opens further choices where available.

Optional street and address searches return temporary matches. Use **Choose pickup on map** or **Choose destination on map** to select a point by clicking or tapping. Keyboard users can pan or zoom the focused map and use **Use map center**. The representative city center positions the map and leaves both selections empty. [Automatic location sources and validation](AUTOMATIC_LOCATION_DROPDOWNS.md)

## Find, compare and simulate routes

The configured OSRM service checks road connectivity and endpoint access for any eligible selection. An independent configured OSRM endpoint can take over if the primary fails. The retained native service can take over for a pair of eligible saved locations in one of its three existing road graphs. The portal selects the provider automatically. When a request fails, the form distinguishes an unavailable service, a missing driving-road snap and a provider response with no route. [Routing engine](ROUTING_ENGINE.md)

Leaflet draws the map below the route overlay. Use the route cards to switch between genuine alternatives when available. Each route has an independent MySQL severity distribution and its own observations within 50 metres. A zero match count and unavailable evidence have separate states. Driving estimates use the provider's profile and speeds. Navigation simulation follows the full route and plays eligible historical advisories within its 180-metre lookahead. [Historical proximity](HISTORICAL_PROXIMITY.md)

The local launcher sets routing, search and map defaults for both ports. Public service availability, road connectivity, map coverage, and source completeness vary. [Nationwide verification](CITIZEN_NATIONWIDE_COVERAGE.md)
